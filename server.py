"""ByteBack MVP. Python standard library only; run: python3 server.py."""
import base64
from collections import deque
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import smtplib
import sqlite3
import ssl
import time
import threading
import urllib.error
import urllib.request
from contextlib import closing, contextmanager
from email.message import EmailMessage
from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
import recovery

ROOT = Path(__file__).resolve().parent
DEMO_CATALOG = {p['id']: p for p in json.loads((ROOT / 'catalog-data.json').read_text())}
# Small, dependency-free .env reader. Environment variables take precedence.
if (ROOT / '.env').exists():
    for line in (ROOT / '.env').read_text().splitlines():
        if line.strip() and not line.lstrip().startswith('#') and '=' in line:
            key, value = line.split('=', 1)
            os.environ.setdefault(key.strip(), value.strip().strip('\"').strip("'"))
DEMO = os.getenv('BYTEBACK_MODE', 'demo') == 'demo'
PORT = int(os.getenv('PORT', '4173'))
ORIGIN = os.getenv('PUBLIC_URL', f'http://localhost:{PORT}').rstrip('/')
DB = os.getenv('BYTEBACK_DB', str(ROOT / '.data' / 'byteback.sqlite3'))
ADMINS = {v.strip().lower() for v in os.getenv('ADMIN_EMAILS', '').split(',') if v.strip()}
STAGES = ['Submitted', 'Received', 'Data wiped', 'Refurbished', 'Ready for student', 'Collected']
TYPES = {'Laptop': 2, 'Desktop': 7, 'Tablet': .5}
DROP = os.getenv('DROPOFF_DESCRIPTION', 'Demo campus drop-off · Provo (no physical collection location is operating)')
BACKUP_INTERVAL = max(0, int(os.getenv('BYTEBACK_BACKUP_INTERVAL_SECONDS', '3600')))
BACKUP_KEEP = max(1, int(os.getenv('BYTEBACK_BACKUP_KEEP', '7')))
BACKUP_LOCK = threading.Lock()
BACKUP_ACTIVE = False
BACKUP_ERROR = None
STARTED_AT = time.time()
METRICS_LOCK = threading.Lock()
METRICS = {'requests': 0, 'errors': 0, 'total_ms': 0.0}
RECENT_REQUESTS = deque(maxlen=20)


@contextmanager
def connect():
    db = sqlite3.connect(DB, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def init_db():
    Path(DB).parent.mkdir(parents=True, exist_ok=True)
    with connect() as db:
        db.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS links (hash TEXT PRIMARY KEY, email TEXT, expires REAL);
        CREATE TABLE IF NOT EXISTS sessions (hash TEXT PRIMARY KEY, email TEXT, expires REAL, csrf TEXT);
        CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY, email TEXT, kind TEXT, status TEXT, data TEXT, created REAL, request_key TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS inventory (id TEXT PRIMARY KEY, name TEXT, specs TEXT, price INTEGER, source TEXT, state TEXT);
        CREATE TABLE IF NOT EXISTS messages (id TEXT PRIMARY KEY, email TEXT, subject TEXT, body TEXT, status TEXT, created REAL);
        CREATE TABLE IF NOT EXISTS throttles (key TEXT PRIMARY KEY, count INTEGER, expires REAL);
        CREATE TABLE IF NOT EXISTS rewards (code TEXT PRIMARY KEY, email TEXT, choice TEXT, amount INTEGER, state TEXT, source TEXT UNIQUE, reservation TEXT, created REAL);
        ''')
        db.executescript("""
        CREATE TABLE IF NOT EXISTS inventory_metadata (
          id TEXT PRIMARY KEY REFERENCES inventory(id) ON DELETE CASCADE,
          brand TEXT, os TEXT, cpu TEXT, gpu TEXT, ram INTEGER, data TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_inventory_state_price ON inventory(state, price, id);
        CREATE INDEX IF NOT EXISTS idx_metadata_brand ON inventory_metadata(brand);
        CREATE INDEX IF NOT EXISTS idx_metadata_os ON inventory_metadata(os);
        CREATE INDEX IF NOT EXISTS idx_metadata_cpu ON inventory_metadata(cpu);
        CREATE INDEX IF NOT EXISTS idx_metadata_gpu ON inventory_metadata(gpu);
        CREATE INDEX IF NOT EXISTS idx_orders_email_created ON orders(email, created);
        CREATE INDEX IF NOT EXISTS idx_messages_email_created ON messages(email, created);
        """)
        columns = {row['name'] for row in db.execute('PRAGMA table_info(inventory_metadata)')}
        for name, kind in [('device_type', 'TEXT'), ('storage', 'INTEGER')]:
            if name not in columns:
                db.execute('ALTER TABLE inventory_metadata ADD COLUMN ' + name + ' ' + kind)
        db.execute('CREATE INDEX IF NOT EXISTS idx_metadata_type ON inventory_metadata(device_type)')
        db.execute('CREATE INDEX IF NOT EXISTS idx_metadata_ram ON inventory_metadata(ram)')
        db.execute('CREATE INDEX IF NOT EXISTS idx_metadata_storage ON inventory_metadata(storage)')
        if DEMO:
            for item in DEMO_CATALOG.values():
                db.execute('INSERT INTO inventory VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,specs=excluded.specs,price=excluded.price',
                           (item['id'], item['name'], item['specs'], item['price'], 'Demo inventory', 'available'))
                put_metadata(db, item['id'], catalog_attributes(item))
        # Backfill existing pilot listings once; subsequent requests use indexed columns.
        rows = db.execute('SELECT i.* FROM inventory i LEFT JOIN inventory_metadata m ON i.id=m.id WHERE m.id IS NULL').fetchall()
        for row in rows:
            donor = db.execute('SELECT data FROM orders WHERE id=?', (row['source'],)).fetchone()
            donor_data = json.loads(donor['data']) if donor else None
            inspection = None
            if donor_data:
                index = int(row['id'].rsplit('-', 1)[1])
                listings = donor_data.get('listings', [])
                inspection = listings[index].get('inspection', {}) if index < len(listings) else {}
            put_metadata(db, row['id'], catalog_attributes(dict(row), donor_data, inspection))
        # Upgrade older metadata without replacing organizer-entered inspection data.
        for row in db.execute('SELECT i.*, m.data AS metadata_json FROM inventory i JOIN inventory_metadata m ON m.id=i.id WHERE m.device_type IS NULL OR m.storage IS NULL').fetchall():
            donor = db.execute('SELECT data FROM orders WHERE id=?', (row['source'],)).fetchone()
            donor_data = json.loads(donor['data']) if donor else None
            attrs = catalog_attributes(dict(row), donor_data)
            attrs.update(json.loads(row['metadata_json']))
            put_metadata(db, row['id'], attrs)




def catalog_attributes(item, donor=None, inspection=None):
    if item['id'] in DEMO_CATALOG:
        return {k: v for k, v in DEMO_CATALOG[item['id']].items() if k not in ['id', 'price', 'name', 'specs']}
    text = (item['name'] + ' ' + item['specs']).lower()
    attrs = {'brand': next((b for b in ['Apple','Dell','Lenovo','HP','ASUS','Acer','Microsoft'] if re.search(r'\b'+b.lower()+r'\b', text)), 'Other')}
    if 'thinkpad' in text:
        attrs['brand'] = 'Lenovo'
    for key, choices in {
        'os': [('macOS',['macos']),('Windows',['windows']),('Linux',['linux','ubuntu','mint']),('iPadOS',['ipados'])],
        'cpu': [('AMD',['ryzen','amd cpu']),('Intel',['intel','core i']),('Apple silicon',['apple m1','apple m2','apple m3','apple m4'])],
        'gpu': [('NVIDIA',['nvidia','geforce','rtx']),('AMD',['radeon']),('Intel',['intel graphics','intel uhd','iris']),('Apple',['apple gpu'])]
    }.items():
        attrs[key] = next((label for label, terms in choices if any(term in text for term in terms)), '')
    ram = re.search(r'(\d+)\s*gb\s*ram', text)
    storage = re.search(r'(\d+)\s*(gb|tb)\s*(?:ssd|hdd|storage)', text)
    kind = 'Tablet' if any(term in text for term in ['ipad', 'tablet']) else 'Desktop' if 'desktop' in text else 'Laptop' if any(term in text for term in ['laptop', 'thinkpad', 'macbook', 'elitebook', 'latitude', 'swift', 'zephyrus']) else 'Unknown'
    if donor:
        index = int(item['id'].rsplit('-', 1)[1])
        devices = donor.get('devices', [])
        if index < len(devices):
            kind = devices[index]['type']
    attrs.update({'type': kind, 'storage': int(storage.group(1)) * (1024 if storage.group(2) == 'tb' else 1) if storage else 0,
                  'ram': int(ram.group(1)) if ram else 0, 'photo': '', 'inspection': inspection or {}})
    if donor:
        attrs.update({'student_note': donor.get('student_note', ''), 'donor_name': donor.get('first_name', '') or 'A fellow student'})
    return attrs


def put_metadata(db, item_id, attrs):
    db.execute('INSERT OR REPLACE INTO inventory_metadata (id,brand,os,cpu,gpu,ram,data,device_type,storage) VALUES (?,?,?,?,?,?,?,?,?)',
               (item_id, attrs.get('brand', 'Other'), attrs.get('os', ''), attrs.get('cpu', ''), attrs.get('gpu', ''), attrs.get('ram', 0), json.dumps(attrs), attrs.get('type', 'Unknown'), attrs.get('storage', 0)))


def catalog_page(url):
    params = parse_qs(urlsplit(url).query, keep_blank_values=True)
    value = lambda key, default='': params.get(key, [default])[0]
    try:
        limit, page = int(value('limit', '6')), int(value('page', '1'))
        budget = int(value('budget')) if value('budget') else None
    except ValueError:
        raise APIError('Use whole numbers for page, limit and budget.')
    require(1 <= limit <= 48 and 1 <= page <= 1000000, 'Page must be positive and limit must be from 1 to 48.')
    require(budget is None or 0 <= budget <= 1000000, 'Use a valid budget.')
    sort = value('sort', 'default')
    require(sort in ['default', 'low', 'high', 'ram'], 'Choose a valid sort order.')
    fields = {'brand': 'm.brand', 'os': 'm.os', 'cpu': 'm.cpu', 'gpu': 'm.gpu', 'type': 'm.device_type', 'ram': 'm.ram', 'storage': 'm.storage'}

    def where(exclude=None):
        clauses, arguments = ["i.state='available'", "(? OR i.id NOT LIKE 'demo-%')"], [DEMO]
        for key, column in fields.items():
            if key != exclude and value(key):
                require(len(value(key)) <= 80, 'Filter value is too long.')
                clauses.append(column + '=?')
                arguments.append(value(key))
        if value('item'):
            clauses.append('i.id=?')
            arguments.append(value('item')[:100])
        if budget is not None and exclude != 'budget':
            clauses.append('i.price<=?')
            arguments.append(budget)
        if value('q').strip():
            q = value('q').strip().lower()[:100].replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
            clauses.append("LOWER(i.name || ' ' || i.specs || ' ' || m.brand || ' ' || m.os || ' ' || m.cpu || ' ' || m.gpu) LIKE ? ESCAPE '\\'")
            arguments.append('%' + q + '%')
        return ' AND '.join(clauses), arguments

    join = ' FROM inventory i JOIN inventory_metadata m ON i.id=m.id WHERE '
    condition, arguments = where()
    ordering = {'default': 'i.price ASC, i.id ASC', 'low': 'i.price ASC, i.id ASC', 'high': 'i.price DESC, i.id ASC', 'ram': 'm.ram DESC, i.id ASC'}[sort]
    with connect() as db:
        total = db.execute('SELECT COUNT(*)' + join + condition, arguments).fetchone()[0]
        pages = max(1, (total + limit - 1) // limit)
        page = min(page, pages)
        rows = db.execute('SELECT i.*, m.data AS metadata_json' + join + condition + ' ORDER BY ' + ordering + ' LIMIT ? OFFSET ?', arguments + [limit, (page-1)*limit]).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item.update(json.loads(item.pop('metadata_json')))
            items.append(item)
        facets = {}
        for key, column in fields.items():
            condition, arguments = where(exclude=key)
            facets[key] = [row[0] for row in db.execute('SELECT DISTINCT ' + column + join + condition + ' ORDER BY ' + column, arguments) if row[0]]
        condition, arguments = where(exclude='budget')
        minimum = db.execute('SELECT MIN(i.price)' + join + condition, arguments).fetchone()[0]
        facets['budget'] = [n for n in [100, 200, 300, 500] if minimum is not None and minimum <= n]
    return {'items': items, 'page': page, 'page_size': limit, 'total': total, 'total_pages': pages, 'facets': facets}


def readiness():
    try:
        with closing(sqlite3.connect(Path(DB).resolve().as_uri() + '?mode=ro', uri=True, timeout=1)) as db:
            db.execute('SELECT 1 FROM inventory LIMIT 1').fetchone()
        return {'status': 'ready', 'database': 'connected'}
    except sqlite3.Error:
        return {'status': 'not_ready', 'database': 'unavailable'}


def backup_directory():
    return Path(os.getenv('BYTEBACK_BACKUP_DIR', str(Path(DB).parent / 'backups')))


def backup_once():
    global BACKUP_ERROR
    with BACKUP_LOCK:
        try:
            result = recovery.create_backup(DB, backup_directory(), BACKUP_KEEP)
            BACKUP_ERROR = None
            return result
        except Exception as error:
            BACKUP_ERROR = type(error).__name__
            raise


def start_backup_worker():
    global BACKUP_ACTIVE
    stop = threading.Event()
    if BACKUP_INTERVAL <= 0:
        return stop
    BACKUP_ACTIVE = True

    def run():
        global BACKUP_ACTIVE
        try:
            while not stop.is_set():
                try:
                    backup_once()
                except Exception:
                    pass  # Sanitized failure is visible in the operator dashboard.
                stop.wait(BACKUP_INTERVAL)
        finally:
            BACKUP_ACTIVE = False
    threading.Thread(target=run, name='byteback-backups', daemon=True).start()
    return stop


def record_request(path, status, elapsed, request_id):
    safe_path = path if path in ['/api/config', '/api/catalog', '/api/health', '/api/ops', '/api/ops/backup', '/api/orders', '/api/me', '/api/messages', '/api/rewards', '/api/logout', '/api/auth/request', '/api/auth/verify', '/api/reservation-quote', '/api/admin/orders'] else '/api/other'
    row = {'route': safe_path, 'status': status, 'duration_ms': round(elapsed, 2), 'request_id': request_id, 'at': time.time()}
    with METRICS_LOCK:
        METRICS['requests'] += 1
        METRICS['errors'] += int(status >= 500)
        METRICS['total_ms'] += elapsed
        RECENT_REQUESTS.appendleft(row)
    if os.getenv('BYTEBACK_LOG_REQUESTS', '0' if DEMO else '1') == '1':
        print(json.dumps(row), flush=True)


def operations_snapshot():
    with METRICS_LOCK:
        metrics = {**METRICS, 'average_ms': round(METRICS['total_ms']/max(1, METRICS['requests']), 2)}
        recent = list(RECENT_REQUESTS)[:6]
    return {'health': readiness(), 'uptime_seconds': int(time.time()-STARTED_AT), 'metrics': metrics, 'recent_requests': recent,
            'backups': {'automatic': BACKUP_ACTIVE, 'interval_seconds': BACKUP_INTERVAL, 'keep': BACKUP_KEEP, 'last_error': BACKUP_ERROR, 'history': recovery.list_backups(backup_directory())[:BACKUP_KEEP]}}


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def uid(prefix):
    return prefix + '-' + secrets.token_hex(6).upper()


def require(condition, message, status=400):
    if not condition:
        raise APIError(message, status)


class APIError(Exception):
    def __init__(self, message, status=400):
        self.status = status
        super().__init__(message)


def mail(email, subject, body):
    message_id = uid('MAIL')
    status = 'preview' if DEMO else 'pending'
    with connect() as db:
        db.execute('INSERT INTO messages VALUES (?,?,?,?,?,?)', (message_id, email, subject, body, status, time.time()))
    if not DEMO:
        try:
            msg = EmailMessage()
            msg['From'] = os.environ['SMTP_FROM']
            msg['To'] = email
            msg['Subject'] = subject
            msg.set_content(body)
            with smtplib.SMTP(os.environ['SMTP_HOST'], int(os.getenv('SMTP_PORT', '587')), timeout=15) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                smtp.login(os.environ['SMTP_USER'], os.environ['SMTP_PASSWORD'])
                smtp.send_message(msg)
            status = 'sent'
        except (OSError, smtplib.SMTPException, KeyError):
            status = 'failed'
        with connect() as db:
            db.execute('UPDATE messages SET status=? WHERE id=?', (status, message_id))
    return status


def reservation_quote(db, user, item, code):
    require(item, 'This computer was just reserved. Please choose another.', 409)
    require(item['source'] not in [r[0] for r in db.execute('SELECT id FROM orders WHERE email=?', (user['email'],))], 'Choose a computer donated by someone else.')
    code = str(code or '').strip().upper()
    discount = 0
    if code:
        reward = db.execute("SELECT * FROM rewards WHERE code=? AND state='available'", (code,)).fetchone()
        require(reward and (reward['email'] == user['email'] if reward['choice'] == 'keep' else reward['email'] != user['email']), 'This reward code is not available for this account.')
        require(item['price'] > 0, 'This computer is already free. Save your reward for a priced computer.')
        discount = min(reward['amount'], item['price'])
    return {'original_price': item['price'], 'discount': discount, 'price': item['price'] - discount, 'reward_code': code}


def listing_inspection(listing, device):
    condition = listing.get('condition', 'Not recorded')
    require(condition in ['Excellent', 'Good', 'Fair', 'Not recorded'], 'Choose a valid inspected condition.')
    battery = listing.get('battery_health')
    require(battery is None or (type(battery) is int and 0 <= battery <= 100), 'Battery health must be a whole percentage from 0 to 100, or left blank.')
    desktop = device['type'] == 'Desktop'
    require(not desktop or battery is None, 'Leave battery health blank for desktops.')
    return {'condition': condition, 'notes': str(listing.get('condition_notes', '')).strip()[:350],
            'battery_health': battery, 'battery_status': 'Not applicable (desktop)' if desktop else 'Not measured' if battery is None else 'Measured capacity vs. design capacity',
            'accessories': str(listing.get('accessories', '')).strip()[:500] or 'Not recorded'}


def receipt(order):
    d = order['data']
    items = ', '.join(x['model'] for x in d.get('devices', [])) or d.get('item_name', '')
    return (f"ByteBack {'DEMO — no physical fulfillment' if DEMO else 'order receipt'}\n\n"
            f"Receipt: {order['id']}\nStatus: {order['status']}\nDevices: {items}\n"
            f"Method: {d.get('method', 'Campus pickup')}\n"
            f"Location: {DROP}\n"
            f"Original price: ${d.get('original_price', d.get('price', 0))}\n"
            f"Amount due at pickup: ${d.get('price', 0)}\n"
            f"ByteBack reward applied: ${d.get('discount', 0)}\n"
            f"Pickup pass: {d.get('pass', 'Not applicable')}\n"
            f"Shipping label: {d.get('label_url', 'Available in your dashboard after generation')}\n\n"
            f"View your order: {ORIGIN}/app.html#orders\n"
            "This is an order acknowledgement, not a tax deduction receipt. No payment was collected online.")


def unpack(row):
    result = dict(row)
    result['data'] = json.loads(result['data'])
    result.pop('request_key', None)
    return result


def save_order(db, order):
    db.execute('UPDATE orders SET status=?,data=? WHERE id=?', (order['status'], json.dumps(order['data']), order['id']))


def history(order, text):
    order['data'].setdefault('history', []).append({'status': text, 'at': time.time()})


def provider(path, data=None):
    key = os.getenv('EASYPOST_API_KEY', '')
    require(key, 'Shipping is not configured. Contact the project organizer or choose drop-off.', 503)
    auth = base64.b64encode((key + ':').encode()).decode()
    req = urllib.request.Request('https://api.easypost.com/v2/' + path,
                                 data=json.dumps(data).encode() if data is not None else None,
                                 headers={'Authorization': 'Basic ' + auth, 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return json.load(response)
    except (urllib.error.URLError, TimeoutError):
        raise APIError('The shipping service could not complete this request. Your order is saved; retry from its dashboard.', 502)


def valid_address(value):
    require(isinstance(value, dict), 'Enter a shipping address.')
    clean = {}
    for key in ['name', 'street1', 'street2', 'city', 'state', 'zip']:
        clean[key] = str(value.get(key, '')).strip()[:150]
    require(all(clean[k] for k in ['name', 'street1', 'city', 'state', 'zip']), 'Complete all required address fields.')
    clean['state'] = clean['state'].upper()
    require(clean['state'] in 'AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC'.split(), 'Select a valid US state.')
    require(re.fullmatch(r'\d{5}(-\d{4})?', clean['zip']), 'Enter a valid US ZIP code.')
    clean['country'] = 'US'
    return clean


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, format, *args):
        # Never log authentication tokens or personal data in request URLs.
        pass

    def end_headers(self):
        if not urlsplit(getattr(self, 'path', '')).path.startswith('/api/'):
            self.send_header('Cache-Control', 'no-store')
        if getattr(self, 'request_id', None):
            self.send_header('X-Request-ID', self.request_id)
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: https://*.easypost.com; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'")
        super().end_headers()

    def send_json(self, obj, status=200, cookie=None):
        self.request_status = status
        if status >= 400 and getattr(self, 'request_id', None):
            obj = {**obj, 'request_id': self.request_id}
        raw = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        if cookie:
            self.send_header('Set-Cookie', cookie)
        self.end_headers()
        self.wfile.write(raw)

    def session(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get('Cookie', ''))
            token = cookies['byteback'].value if 'byteback' in cookies else ''
        except Exception:
            token = ''
        with connect() as db:
            row = db.execute('SELECT * FROM sessions WHERE hash=? AND expires>?', (digest(token), time.time())).fetchone()
        require(row, 'Sign in to continue.', 401)
        return dict(row)

    def rate_limit(self, key, limit=8):
        with connect() as db:
            db.execute('DELETE FROM throttles WHERE expires<?', (time.time(),))
            row = db.execute('SELECT count FROM throttles WHERE key=?', (key,)).fetchone()
            require(not row or row['count'] < limit, 'Too many attempts. Please try again in 15 minutes.', 429)
            db.execute('INSERT INTO throttles VALUES (?,1,?) ON CONFLICT(key) DO UPDATE SET count=count+1', (key, time.time() + 900))

    def do_GET(self):
        path = urlsplit(self.path).path
        if path.startswith('/api/'):
            return self.dispatch('GET', path)
        allowed = {'/', '/index.html', '/app.html', '/styles.css', '/brand.css', '/byteback.css', '/store.css', '/store.js', '/shop.js', '/catalog-data.json', '/image-credits.html', '/playbook.html', '/playbook.css', '/playbook.js', '/script.js', '/app.css', '/app.js', '/qr.js'}
        # Explicit allowlist: never serve .env, SQLite, source files, or .git.
        if path not in allowed and path not in {'/assets/' + p.name for p in (ROOT / 'assets').iterdir() if p.is_file()}:
            return self.send_error(404)
        super().do_GET()

    def do_HEAD(self):
        path = urlsplit(self.path).path
        allowed = {'/', '/index.html', '/app.html', '/styles.css', '/brand.css', '/byteback.css', '/store.css', '/store.js', '/shop.js', '/catalog-data.json', '/image-credits.html', '/playbook.html', '/playbook.css', '/playbook.js', '/script.js', '/app.css', '/app.js', '/qr.js'}
        if path not in allowed and path not in {'/assets/' + p.name for p in (ROOT / 'assets').iterdir() if p.is_file()}:
            return self.send_error(404)
        super().do_HEAD()

    def do_POST(self):
        self.dispatch('POST', urlsplit(self.path).path)

    def dispatch(self, method, path):
        self.request_id = uid('REQ')
        self.request_status = 200
        started = time.monotonic()
        try:
            data = {}
            if method == 'POST':
                require(self.headers.get('Origin') == ORIGIN, 'Unrecognized request origin.', 403)
                size = int(self.headers.get('Content-Length', 0))
                require(0 < size <= 65536, 'Request is too large or empty.', 413)
                data = json.loads(self.rfile.read(size))
                require(isinstance(data, dict), 'Invalid request.')
            result = self.api(method, path, data)
            if result is not None:
                self.send_json(result)
        except (BrokenPipeError, ConnectionResetError):
            self.request_status = 499  # Client cancelled; not a server failure.
        except APIError as error:
            self.send_json({'error': str(error)}, error.status)
        except (ValueError, TypeError, KeyError):
            self.send_json({'error': 'Invalid request fields.'}, 400)
        except Exception as error:
            print('Request failed:', type(error).__name__, flush=True)
            self.send_json({'error': 'Something went wrong. Your saved orders are still available. Please retry.'}, 500)
        finally:
            record_request(path, self.request_status, (time.monotonic()-started)*1000, self.request_id)

    def api(self, method, path, data):
        if method == 'GET' and path == '/api/config':
            return {'demo': DEMO, 'dropoff': DROP, 'stages': STAGES, 'shipping': DEMO or bool(os.getenv('EASYPOST_API_KEY'))}
        if method == 'GET' and path == '/api/catalog':
            return catalog_page(self.path)
        if method == 'GET' and path == '/api/health':
            health = readiness()
            self.send_json(health, 200 if health['status'] == 'ready' else 503)
            return None
        if method == 'POST' and path == '/api/auth/request':
            self.rate_limit('login-ip:' + self.client_address[0], 30)
            email = str(data.get('email', '')).strip().lower()
            require(len(email) <= 254 and re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email), 'Enter a valid email address.')
            self.rate_limit('login-email:' + digest(email))
            token = secrets.token_urlsafe(32)
            with connect() as db:
                db.execute('DELETE FROM links WHERE email=? OR expires<?', (email, time.time()))
                db.execute('INSERT INTO links VALUES (?,?,?)', (digest(token), email, time.time() + 900))
            link = ORIGIN + '/app.html#verify=' + token
            status = mail(email, 'Your ByteBack sign-in link', f'Sign in: {link}\n\nThis link expires in 15 minutes and can be used once. Ignore it if you did not request it.')
            require(status != 'failed', 'Email delivery failed. Please contact the organizer or retry later.', 503)
            return {'message': 'Your sign-in link is ready in the local preview.' if DEMO else 'Check your email for a sign-in link.', 'demo_link': link if DEMO else None}
        if method == 'POST' and path == '/api/auth/verify':
            self.rate_limit('verify:' + self.client_address[0], 40)
            with connect() as db:
                db.execute('BEGIN IMMEDIATE')
                row = db.execute('SELECT * FROM links WHERE hash=? AND expires>?', (digest(str(data.get('token', ''))), time.time())).fetchone()
                require(row, 'This link has expired or has already been used. Request a new link.', 401)
                db.execute('DELETE FROM links WHERE hash=?', (row['hash'],))
                token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
                db.execute('INSERT INTO sessions VALUES (?,?,?,?)', (digest(token), row['email'], time.time() + 86400, csrf))
            self.send_json({'email': row['email'], 'csrf': csrf, 'admin': row['email'] in ADMINS}, cookie=self.cookie(token))
            return None
        user = self.session()
        if method == 'POST':
            require(hmac.compare_digest(self.headers.get('X-CSRF-Token', ''), user['csrf']), 'Refresh the page and try again.', 403)
        if path in ['/api/ops', '/api/ops/backup']:
            require(DEMO or user['email'] in ADMINS, 'Organizer access required.', 403)
            if path == '/api/ops' and method == 'GET':
                return operations_snapshot()
            if path == '/api/ops/backup' and method == 'POST':
                return {'backup': backup_once()}
            raise APIError('Not found.', 404)
        if path == '/api/me' and method == 'GET':
            return {'email': user['email'], 'csrf': user['csrf'], 'admin': user['email'] in ADMINS}
        if path == '/api/logout' and method == 'POST':
            with connect() as db:
                db.execute('DELETE FROM sessions WHERE hash=?', (user['hash'],))
            self.send_json({'ok': True}, cookie=self.cookie('', 0))
            return None
        if path == '/api/messages' and method == 'GET':
            with connect() as db:
                return {'messages': [dict(r) for r in db.execute("SELECT * FROM messages WHERE email=? AND subject != 'Your ByteBack sign-in link' ORDER BY created DESC", (user['email'],))]}
        if path == '/api/rewards' and method == 'GET':
            with connect() as db:
                return {'rewards': [dict(r) for r in db.execute('SELECT * FROM rewards WHERE email=? ORDER BY created DESC', (user['email'],))]}
        if path == '/api/reservation-quote' and method == 'POST':
            with connect() as db:
                item = db.execute("SELECT * FROM inventory WHERE id=? AND state='available' AND (? OR id NOT LIKE 'demo-%')", (str(data.get('item_id', '')), DEMO)).fetchone()
                return reservation_quote(db, user, item, data.get('reward_code', ''))
        if path == '/api/orders' and method == 'GET':
            with connect() as db:
                return {'orders': [unpack(r) for r in db.execute('SELECT * FROM orders WHERE email=? ORDER BY created DESC', (user['email'],))]}
        if path == '/api/admin/orders' and method == 'GET':
            require(user['email'] in ADMINS, 'Organizer access required.', 403)
            with connect() as db:
                return {'orders': [unpack(r) for r in db.execute('SELECT * FROM orders ORDER BY created DESC')]}
        if path == '/api/orders' and method == 'POST':
            return self.create_order(user, data)
        match = re.fullmatch(r'/api/orders/(BB-[A-F0-9]{12})/([a-z]+)', path)
        require(match and method == 'POST', 'Not found.', 404)
        order_id, action = match.groups()
        reward_notice = None
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM orders WHERE id=?', (order_id,)).fetchone()
            require(row and (row['email'] == user['email'] or user['email'] in ADMINS), 'Order not found.', 404)
            order = unpack(row)
            d = order['data']
            if action == 'cancel':
                require(order['status'] in ['Submitted', 'Reserved'], 'This order can no longer be cancelled online.')
                require(not d.get('shipment_id'), 'A shipping label has been requested. Contact the organizer to void postage before cancellation.')
                order['status'] = 'Cancelled'
                history(order, 'Cancelled')
                if order['kind'] == 'reservation':
                    db.execute("UPDATE inventory SET state='available' WHERE id=?", (d['item_id'],))
                    db.execute("UPDATE rewards SET state='available', reservation=NULL WHERE reservation=? AND state='held'", (order_id,))
            elif action == 'edit':
                require(order['status'] in ['Submitted', 'Reserved'] and not d.get('shipment_id'), 'Editing closes when processing or shipping begins.')
                d['notes'] = str(data.get('notes', '')).strip()[:1000]
                if d.get('method') == 'shipping':
                    d['address'] = valid_address(data.get('address'))
                history(order, 'Details updated')
            elif action == 'advance':
                require(DEMO or user['email'] in ADMINS, 'Only the organizer can update processing status.', 403)
                require(order['status'] not in ['Cancelled', 'Collected'], 'This order is closed.')
                if order['kind'] == 'donation':
                    require(order['status'] != 'Ready for student', 'A student must reserve and collect the computer to complete this donation.')
                    order['status'] = STAGES[STAGES.index(order['status']) + 1]
                    if order['status'] == 'Ready for student':
                        listings = data.get('listings', [{} for _ in d['devices']])
                        require(isinstance(listings, list) and len(listings) == len(d['devices']), 'Add listing details for each device.')
                        verified_listings = []
                        for i, device in enumerate(d['devices']):
                            listing = listings[i]
                            require(isinstance(listing, dict), 'Check the listing details.')
                            price = listing.get('price', 0)
                            require(type(price) is int and 0 <= price <= 500, 'Enter a whole-dollar student price from $0 to $500.')
                            specs = str(listing.get('specs', '')).strip()[:300] or device['type'] + ' · Refurbished · Inspected and data wiped'
                            verified_listings.append({'inspection': listing_inspection(listing, device)})
                            db.execute('INSERT OR IGNORE INTO inventory VALUES (?,?,?,?,?,?)',
                                       (order_id + '-' + str(i), device['model'], specs, price, order_id, 'available'))
                            item_id = order_id + '-' + str(i)
                            put_metadata(db, item_id, catalog_attributes({'id': item_id, 'name': device['model'], 'specs': specs}, d, verified_listings[-1]['inspection']))
                        d['listings'] = verified_listings
                else:
                    order['status'] = 'Collected'
                    db.execute("UPDATE rewards SET state='used' WHERE reservation=? AND state='held'", (order_id,))
                    db.execute("UPDATE inventory SET state='collected' WHERE id=?", (d['item_id'],))
                    item = db.execute('SELECT * FROM inventory WHERE id=?', (d['item_id'],)).fetchone()
                    donor = db.execute('SELECT * FROM orders WHERE id=?', (item['source'],)).fetchone()
                    if donor:
                        donor = unpack(donor)
                        donor['data']['points'] = donor['data'].get('points', 0) + 100
                        code = uid('THANKS')
                        choice = donor['data'].get('reward_choice', 'keep')
                        db.execute('INSERT OR IGNORE INTO rewards VALUES (?,?,?,?,?,?,?,?)',
                                   (code, donor['email'], choice, 20, 'available', d['item_id'], None, time.time()))
                        reward_notice = (donor['email'], 'Your ByteBack thank-you is ready',
                                         f"{'Demo reward — testing only. ' if DEMO else ''}A student collected your {item['name']}. Thank you for passing it along.\n\nYour reward code: {code}\nUp to $20 off one ByteBack computer. {'Share this code with a friend.' if choice == 'gift' else 'Use it from your donor account.'} No cash value; unused value is not carried over.\n\n{ORIGIN}/app.html#orders")
                        remaining = db.execute("SELECT count(*) FROM inventory WHERE source=? AND state!='collected'", (donor['id'],)).fetchone()[0]
                        if not remaining:
                            donor['status'] = 'Collected'
                        history(donor, 'A student collected a device · Your $20 ByteBack thank-you is ready')
                        save_order(db, donor)
                history(order, order['status'])
            elif action == 'label':
                require(order['kind'] == 'donation' and d['method'] == 'shipping' and order['status'] == 'Submitted', 'Shipping labels are only available for unprocessed shipping donations.')
                if not d.get('label_url'):
                    if DEMO:
                        d['label_url'] = 'demo'
                        d['tracking'] = 'DEMO-' + order_id
                        d['carrier_status'] = 'pre_transit'
                    else:
                        # Persist shipment ID before buying. Retrying retrieves the same shipment,
                        # so an ambiguous purchase timeout cannot create a second label.
                        if not d.get('shipment_id'):
                            destination = json.loads(os.getenv('SHIP_TO_JSON', '{}'))
                            require(destination.get('street1'), 'The organizer must configure a receiving address.', 503)
                            verified = provider('addresses', {'address': d['address'], 'verify': ['delivery']})
                            require(verified.get('verifications', {}).get('delivery', {}).get('success'), 'The carrier could not verify this address. Edit it and try again.')
                            shipment = provider('shipments', {'shipment': {'from_address': {'id': verified['id']}, 'to_address': destination, 'parcel': d['parcel'], 'options': {'label_format': 'PDF'}}})
                            d['shipment_id'] = shipment['id']
                            save_order(db, order)
                            db.commit()
                        shipment = provider('shipments/' + d['shipment_id'])
                        if not shipment.get('postage_label'):
                            rates = [r for r in shipment.get('rates', []) if r['carrier'] in ['USPS', 'FedEx'] and r.get('currency') == 'USD']
                            require(rates, 'No USPS or FedEx service is available for this package.')
                            rate = min(rates, key=lambda r: float(r['rate']))
                            require(float(rate['rate']) <= float(os.getenv('MAX_LABEL_USD', '25')), 'Postage exceeds the organizer’s spending limit. Contact the organizer.')
                            shipment = provider('shipments/' + d['shipment_id'] + '/buy', {'rate': {'id': rate['id']}})
                        d['label_url'] = shipment['postage_label']['label_url']
                        d['label_mode'] = shipment.get('mode', 'test')
                        d['tracking'] = shipment.get('tracking_code', '')
                        d['tracker_id'] = shipment.get('tracker', {}).get('id')
                        d['carrier_status'] = shipment.get('tracker', {}).get('status', 'pre_transit')
                    history(order, 'Shipping label generated')
            elif action == 'track':
                if d.get('tracker_id') and not DEMO and time.time() - d.get('last_sync', 0) > 60:
                    tracker = provider('trackers/' + d['tracker_id'])
                    d['carrier_status'] = tracker['status']
                    d['last_sync'] = time.time()
            elif action != 'receipt':
                raise APIError('Unknown action.', 404)
            save_order(db, order)
        if action != 'track':
            email_status = mail(order['email'], 'ByteBack ' + action + ' · ' + order_id, receipt(order))
        else:
            email_status = None
        if reward_notice:
            mail(*reward_notice)
        return {'order': order, 'email_status': email_status}

    def create_order(self, user, data):
        key = str(data.get('request_key', ''))
        require(re.fullmatch(r'[a-zA-Z0-9-]{10,100}', key), 'Missing submission identifier. Refresh and try again.')
        key = user['email'] + ':' + key
        kind = data.get('kind')
        require(kind in ['donation', 'reservation'], 'Select an order type.')
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            existing = db.execute('SELECT * FROM orders WHERE request_key=?', (key,)).fetchone()
            if existing:
                return {'order': unpack(existing), 'email_status': 'already created'}
            d = {'notes': str(data.get('notes', ''))[:1000], 'history': [], 'points': 0}
            order_id = uid('BB')
            if kind == 'donation':
                devices = data.get('devices')
                require(isinstance(devices, list) and 1 <= len(devices) <= 10, 'Add between 1 and 10 devices.')
                clean = []
                for device in devices:
                    require(device.get('type') in TYPES and device.get('condition') in ['Working', 'Needs repair', 'Not powering on'], 'Select device type and condition.')
                    model = str(device.get('model', '')).strip()
                    require(2 <= len(model) <= 100, 'Enter a model name (2–100 characters).')
                    require(device.get('safe') is True, 'Devices with damaged or swollen batteries cannot be accepted.')
                    clean.append({'type': device['type'], 'model': model, 'condition': device['condition'], 'charger': bool(device.get('charger')), 'safe': True})
                require(data.get('pledge') is True, 'Accept the backup, account removal, and data wipe pledge.')
                method = data.get('method')
                require(method in ['dropoff', 'shipping'], 'Select a delivery method.')
                d.update({'devices': clean, 'method': method, 'pledge': True, 'pass': uid('DROP')})
                choice = data.get('reward_choice', 'keep')
                require(choice in ['keep', 'gift'], 'Choose whether to keep or give your thank-you reward.')
                d.update({'reward_choice': choice, 'first_name': str(data.get('first_name', '')).strip()[:40],
                          'student_note': str(data.get('student_note', '')).strip()[:240]})
                if method == 'shipping':
                    d['address'] = valid_address(data.get('address'))
                    parcel = data.get('parcel', {})
                    d['parcel'] = {k: float(parcel.get(k, 0)) for k in ['length', 'width', 'height', 'weight']}
                    require(all(0 < v <= 108 for k, v in d['parcel'].items() if k != 'weight') and 0 < d['parcel']['weight'] <= 1120, 'Enter package dimensions (1–108 inches) and weight (1–1120 ounces).')
                status = 'Submitted'
            else:
                item = db.execute("SELECT * FROM inventory WHERE id=? AND state='available' AND (? OR id NOT LIKE 'demo-%')", (str(data.get('item_id', '')), DEMO)).fetchone()
                quote = reservation_quote(db, user, item, data.get('reward_code', ''))
                require(data.get('student') is True, 'Confirm you are a Provo-area college student.')
                if 'quoted_price' in data:
                    require(type(data['quoted_price']) is int and data['quoted_price'] == quote['price'], 'Your price or reward changed. Close this dialog and check your total again.', 409)
                d.update({'item_id': item['id'], 'item_name': item['name'], 'pass': uid('PICK'), 'method': 'Campus pickup', **quote})
                if quote['reward_code']:
                    db.execute("UPDATE rewards SET state='held', reservation=? WHERE code=?", (order_id, quote['reward_code']))
                db.execute("UPDATE inventory SET state='reserved' WHERE id=?", (item['id'],))
                status = 'Reserved'
            order = {'id': order_id, 'email': user['email'], 'kind': kind, 'status': status, 'data': d, 'created': time.time()}
            history(order, status)
            db.execute('INSERT INTO orders VALUES (?,?,?,?,?,?,?)', (order['id'], user['email'], kind, status, json.dumps(d), order['created'], key))
        return {'order': order, 'email_status': mail(user['email'], 'ByteBack receipt · ' + order['id'], receipt(order))}

    def cookie(self, token, age=86400):
        return f'byteback={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={age}' + ('; Secure' if ORIGIN.startswith('https://') else '')


if __name__ == '__main__':
    if not DEMO:
        missing = [key for key in ['SMTP_HOST', 'SMTP_FROM', 'SMTP_USER', 'SMTP_PASSWORD', 'ADMIN_EMAILS', 'DROPOFF_DESCRIPTION'] if not os.getenv(key)]
        if missing or not ORIGIN.startswith('https://'):
            raise SystemExit('Live mode requires HTTPS PUBLIC_URL and: ' + ', '.join(missing))
    init_db()
    host = '127.0.0.1' if DEMO else os.getenv('HOST', '127.0.0.1')
    stop_backups = start_backup_worker()
    print(f'ByteBack: {ORIGIN}/app.html — {"LOCAL DEMO" if DEMO else "LIVE"}', flush=True)
    http = ThreadingHTTPServer((host, PORT), Handler)
    try:
        http.serve_forever()
    finally:
        stop_backups.set()
        http.server_close()
