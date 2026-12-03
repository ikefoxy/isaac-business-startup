# BYU ByteBack — functional MVP

Turn community tech waste into educational opportunity for Provo-area college students. The marketplace and four-step donation app connect donors and students. Browse a compact feature panel and shared device cards, then use the catalog sidebar or mobile drawer to narrow the inventory. Personal donor notes and custom reward choices connect the two sides of the process.

**Independent academic project; not affiliated with, sponsored by, or endorsed by Brigham Young University.**

## Run it

Requires Python 3.10+ and a modern browser. No package installation or build step is required.

```sh
python3 server.py
```

On Windows, use `py server.py`. Open **http://localhost:4173/app.html** for the app or **http://localhost:4173/** for the storefront. VS Code's **Terminal → Run Task → Preview BYU ByteBack on localhost** runs the same server.

If port 4173 is already occupied, use another port:

```sh
PORT=4174 PUBLIC_URL=http://localhost:4174 python3 server.py
```

On Windows, set `PORT` and `PUBLIC_URL` in `.env` instead. Use the exact `PUBLIC_URL` hostname in your browser (localhost and 127.0.0.1 are different origins).

The full app needs `server.py`. Live Server, `python -m http.server`, opening an HTML file directly, and GitHub Pages can display the storefront and sample recommendations but cannot run accounts, orders, or shipping. The app explains this if its backend is unavailable.

## What works

- **Magic-link accounts:** 15-minute, single-use links; hashed tokens; 24-hour HttpOnly sessions; CSRF and same-origin checks; sign-out and per-account order access.
- **Device selection:** visual laptop/desktop/tablet selector, condition checklist, charger option, battery-safety confirmation, 10-device basket, removal, data-wipe pledge, and estimated device-weight impact.
- **Handoff:** drop-off or shipping selection, return-address format validation, package dimensions and weight, and optional notes. EasyPost verifies addresses before live label creation.
- **Shipping labels:** printable mock labels in local demo mode; configurable EasyPost USPS/FedEx rating and label purchasing in live mode. An organizer-defined spending ceiling applies. Carrier test labels are identified as test postage.
- **Tracking:** saved activity timeline with dashboard refresh every 15 seconds. Carrier data is retrieved at most once per minute per active shipment. Carrier transit status and organizer-verified refurbishment progress remain separate.
- **Management:** saved orders, edit notes/address before processing, cancel eligible orders, QR drop-off/pickup passes, printable summaries, unique receipts, and share prompts.
- **Email:** automatic order/action receipts in a test inbox; STARTTLS SMTP delivery when live mode is configured. Failed delivery is visible and can be retried.
- **Storefront:** ByteBack uses a green-and-lime palette, a custom device mark, serif display headings and locally hosted Manrope interface text. A search-led header keeps Provo pickup, My ByteBack and Donate visible. A single short feature panel leads to six sample listings. Windows, MacBooks, Linux, budget and tablet shortcuts open filtered catalog URLs. Cards consistently show device type, OS, RAM, storage, price and local pickup.

- **Student flow:** searchable device catalog with a desktop sidebar, mobile filter drawer, active filter chips, and combinable device type, brand, OS, RAM, storage, CPU, graphics and budget filters, sorting by price or memory, shareable filter URLs, student eligibility acknowledgement, reservation, pickup pass, cancellation/restocking, and organizer-confirmed collection. Listed prices are due at pickup; no online payment processing.
- **Custom donor reward:** choose a personal $20 ByteBack credit or a $20 code to give to a friend. One code is issued per collected device, never just for submitting a donation. Personal codes work only for the donor; gift codes work for another student. Codes apply up to $20 to a priced reservation, have no cash value or remaining balance, are held during reservation, restored on cancellation, and used on collection. Demo credits are explicitly labeled.
- **Personal touches:** optional first name and a note to the next student, with an explicit notice that these appear in the catalog. Donors receive a named welcome and a reward email after collection. No fabricated testimonials or campus partnerships.
- **Organizer workflow:** configured organizer accounts can advance verified processing stages. A donation reaching “Ready for student” adds its devices to the catalog. Before publishing, the organizer enters verified specifications and a whole-dollar pickup price from $0 to $500; $0 makes the device free. Legacy API callers without listing details retain the free default. All devices in a donation must be collected before the donation is complete.

Device selection and reward preference are saved in localStorage; addresses and login tokens are not. The current step, return address, and optional personal note are kept in this tab’s sessionStorage so a refresh does not erase an unfinished donation. The draft resets after successful submission. Submitted orders, sessions, inventory, rewards, and receipt copies are stored server-side in SQLite under `.data/`. Restarting the server preserves them. No account data or credentials are committed to Git or exposed by the static file server.

## A five-minute classroom walkthrough

1. Open **Donate a device**. Add a fictional laptop, confirm its battery is safe, and continue.
2. Choose drop-off or shipping. For shipping, enter a fictional US address and package measurements.
3. Choose whether to keep your $20 thank-you or give it to a friend. Optionally add your first name and a note to the next student. Review, accept the data-wipe pledge, and sign in with a fictional email address. Click **Open demo sign-in link** in the dialog, then confirm the donation.
4. View its QR pass or generate/print a **test** shipping label. Open **My ByteBack**, then expand **Email & receipts** to see the automatic receipt. Reload to demonstrate persistence.
5. Expand **Classroom demo controls** to simulate receiving, verified erasure, and refurbishment. At the final step, add verified specifications and a pickup price, then publish to the catalog. These controls are intentionally visible only in local demo mode; live status changes require an organizer account.
6. Sign out and sign in with a second fictional email. Open **Find a computer**, locate the donated model, and reserve it. Confirm collection with the test control.
7. Sign back into the donor account. The collected donation now shows a $20 reward code under **Your rewards**. Try it on a priced reservation from the donor account for a personal code, or from a different account for a gift code. A second browser context can demonstrate dashboard polling.
8. To test cancellation, reserve another device and cancel before collection; it returns to the catalog. To test email retries, use **Resend receipt**.

**Demo mode is local-only, binds to 127.0.0.1, and never sends external email or buys postage.** The demo sign-in link is visible to the person requesting it, so fictional email addresses are not verified identities in this mode. Do not expose the demo server publicly or enter sensitive personal information. No real drop-off location, available hardware, partner reward, physical data wipe, or refurbishment service is claimed.

## Connect real services

Copy `.env.example` to `.env` and fill the commented settings. Do not put secrets in frontend JavaScript or commit `.env`.

For real email and account ownership verification, set `BYTEBACK_MODE=live`, an HTTPS `PUBLIC_URL`, the SMTP host/user/password/from address, `ADMIN_EMAILS`, and a confirmed `DROPOFF_DESCRIPTION`. Live startup requires these settings. SMTP uses port 587 with STARTTLS by default. Run behind an HTTPS reverse proxy; the bundled HTTP server is a small local/pilot implementation, not a production hosting platform.

Use a **separate `BYTEBACK_DB`** for live operation so test orders and identities are not carried over. Sample inventory is only seeded and shown in demo mode. Real inventory is created through organizer-verified donations. Log in as an email listed in `ADMIN_EMAILS` to access **Organizer workspace**.

For postage, configure `EASYPOST_API_KEY`, a real receiving address in `SHIP_TO_JSON`, and `MAX_LABEL_USD`. Use an EasyPost test key first; production keys spend real money from the organizer’s shipping account. Shipping remains disabled without a key. The app verifies the sender address, obtains USPS/FedEx rates, selects the lowest USD rate within the limit, and stores the shipment ID before purchasing. Retrying an interrupted request retrieves the existing shipment rather than creating another. Once a carrier shipment exists, editing/cancellation requires organizer handling outside the app; carrier refunds/voiding are not implemented.

Integration reference: [EasyPost shipments](https://docs.easypost.com/docs/shipments), [carrier trackers](https://docs.easypost.com/docs/trackers). Carrier events are polled rather than delivered through webhooks. No paid postage or real SMTP delivery was exercised during local verification; those require service credentials and a sandbox acceptance test.

Email receipts acknowledge orders, not charitable contributions. Tax-deduction receipts, SMS, campus maps, cash payouts, payment collection, courier pickup, partial-batch rejection/recycling, and shipping refund administration are outside this MVP. There are no invented tax valuations or campus partnerships. Inventory reservations persist until collection or cancellation; automatic expiry is not implemented.

## Verification

Run the independent HTTP/SQLite tests:

```sh
python3 -m unittest discover -s tests -v
node --check app.js
node --check shop.js
node --check store.js
```

The 24 backend tests cover storefront metadata, reservation persistence across catalog reseeding, single-use authentication, unauthorized access, CSRF, origin validation, private-file protection, invalid donations/addresses, idempotent submissions, competing reservations, cancellation/restocking, order editing, mock labels and receipts, live role enforcement, and the full donation → catalog → reservation → collection → donor-reward lifecycle, personal/gift-code access, discount application, cancellation restoration, and organizer pricing. Tests use a temporary database and never alter your app data.

Browser checks exercised featured slides, purpose recommendations, homepage search, combined catalog filters, empty results, persistent filter/sort URLs, product deep links, sign-in to reservation, donation, cancellation, reload persistence, QR rendering, and screen widths of 320, 375, 768, and 1440 pixels. The new desktop/mobile homepage, filtered catalog, and blue donation screen had no automated WCAG 2 A/AA or WCAG 2.1 AA violations. Automated checks do not constitute accessibility certification.

## Files

- `index.html`, `store.css`, `store.js`, `shop.js`, `brand.css`: blue storefront, shared product cards/filters, featured carousel, recommendation rail, and shared visual system. `styles.css` and `script.js` are retained legacy assets; the new homepage does not load them.
- `app.html`, `app.css`, `app.js`: functional app, donation wizard, catalog, dashboard, dialogs, and print layouts.
- `server.py`: dependency-free HTTP backend, SQLite persistence, authentication, SMTP, and EasyPost adapter.
- `.env.example`: local/live configuration template.
- `tests/test_server.py`: isolated backend integration tests.
- `qr.js`: vendored qrcode-generator 1.4.4, MIT licensed (see `assets/QR-LICENSE.txt`). QR codes contain the pass identifier only, never account credentials.
- `catalog-data.json`: sample product metadata used by the demo backend and static homepage fallback. Live inventory is still populated by verified donations.
- `assets/`: locally hosted reference photos, original artwork, favicon, social card, self-hosted Manrope font and licenses. `image-credits.html` and `assets/image-credits.json` record image authors, source URLs, and licenses. Photos illustrate models; they do not prove sample specifications or physical inventory.

Keep `.data/` backed up if preserving pilot orders. To reset a disposable local demo, stop the server, move `.data/byteback.sqlite3` and any matching WAL/SHM files aside, and restart. Use a new `BYTEBACK_DB` path for a fresh test without deleting anything.

## Engineering playbook

Open **http://localhost:4173/playbook.html** after starting `python3 server.py`. The storefront footer also links to the handbook. It covers all nine employee-playbook assignment areas, uses a clickable winding roadmap with nine stops, short actions, expandable commands, saved completion progress, a visible personal Kanban board with task creation, and prominent VS Code download links. The new 1774 × 887 hero is an AI-created concept image; the small supplied photos are no longer used in this guide. It can be printed or saved as PDF with all nine stages. The standalone static page also works on GitHub Pages.

Development tooling is optional for running the app, but required for contributing:

```sh
npm ci
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
git config core.hooksPath .githooks
npm run check
.venv/bin/ruff check .
python3 -m unittest discover -s tests -v
```

On Windows, use Git Bash for the hook, `py` for Python, and `.venv/Scripts/python` and `.venv/Scripts/ruff.exe` for virtual environment tools. ESLint checks the current app, shop, store, and playbook scripts. Prettier checks the new playbook and tooling files; legacy storefront formatting is not part of that initial gate. Ruff checks selected Python syntax/correctness rules. GitHub workflows repeat checks and tests, audit npm dependencies, and define CodeQL scanning. These remote workflows run only after the files are pushed. A repository administrator must activate branch protection (one independent review, required quality/tests checks, resolved conversations, no force pushes) and confirm scanning availability. No remote settings are claimed to be configured.

Assignment page: **https://ikefoxy.github.io/isaac-business-startup/playbook.html**. GitHub Pages publishes from `main` / root. Open the link, enter an optional first name, click **Take my seat**, then choose **New-hire playbook** to explore all nine stages. **Kanban board** and **Team feedback** each have their own screen. No login or installation is needed to read the guide. See [the assignment checklist](assignment-checklist.md).

### Participant feedback and first-day demo

The October 9 feedback from Jared, Joe, Katrina, and Cory is archived in [docs/participant-feedback-2026-10-09.md](participant-feedback-2026-10-09.md) with the four published GitHub issue links. The separate Team feedback screen links directly to these real tasks. Their requested improvements are now implemented; see the October 29 implementation notes below.

The playbook’s computer simulation accepts an optional first name, animates a short boot sequence, and opens workspace shortcuts. The name is kept in memory for the visit; no authentication, network request, or account creation occurs. Skip and replay controls are available; reduced-motion preference bypasses the sequence. The exact setup commands and all nine assignment categories remain in the guide.

### Interactive ByteBack desktop

Open `playbook.html` for the first-day simulation: enter an optional first name, watch the illustrated teammate type during startup, then use the real roadmap and Kanban inside the computer. The new-hire playbook and Kanban have separate app screens on desktop and mobile. The wallpaper remains visible around translucent app panels. Participant feedback has a third, independent screen with its real GitHub issue links. All nine stages keep exact setup/configuration details in expandable panels. Names are not saved; a session flag remembers the simulated sign-in. Roadmap completion and personal task status remain in local storage, separate from the four real participant-feedback GitHub issues. Reduced-motion skips startup animation, and printing includes all nine stages with their details.

## Participant feedback implemented — October 29, 2026

- Jared: click a product image, title or **View details** to see battery health, condition, wear notes and included accessories. Demo values are labeled as sample inspection data. Organizer publication records actual inspection fields; missing legacy measurements remain unknown.
- Joe: donation step one explains exactly how to add and save each device; reservation sign-in names the selected computer and returns to its confirmation dialog. The catalog has less space above results, with existing filters retained.
- Katrina: the reservation dialog, confirmation, dashboard and receipts show original price, applied reward and amount due at pickup. **Apply reward** validates the code on the server before confirmation. Confirmation checks the displayed total again; changed codes require reapplying.
- Cory: a visible home-page guide and expandable donation guide explain who can donate, preparation/handoff, and inspection. Existing separate shopping and donation paths are retained.

The static GitHub Pages preview supports browsing sample product details and reading/drafting the donation steps. Accounts, server-verified reward totals, orders and organizer publication require `python3 server.py`. The local app is **http://localhost:4173/** (store) and **http://localhost:4173/app.html#catalog** (catalog). No credentials or local order data are committed.

Verification: 18 HTTP/SQLite tests, including quote permissions, invalid/held rewards, capped/free pricing, changed-total rejection, inspection persistence and unknown legacy fields. Browser checks cover product details, reservation sign-in return, a $179 − $20 = $159 reservation, donation guidance, and responsive layouts.

### Catalog and mobile cleanup — October 29

The catalog uses short labels and availability-aware filters. Every enabled filter combination has matching available inventory; incompatible options are disabled rather than returning unrelated devices. Text searches can still return no matches. `npm run test:catalog` checks option coverage, combined filters, searches, product links, and unavailable inventory. CI runs these checks alongside the existing backend suite.

The donation overview has three short cards with separate number badges and headings. Cards stack on phones; catalog filters use two columns. Browser checks verified 320px and 375px layouts without horizontal overflow.

## Tech maturity improvements — November 12, 2026

- **Level 3 - Defined:** a documented catalog API standardizes indexed SQL filtering and six-device catalog pages; API responses are capped at 48 devices, and filters use full-inventory facets. Homepage recommendations request a bounded featured set. Static previews page the sample collection locally.
- **Level 4 - Managed:** `/api/health` reports real database readiness (503 on failure); the authenticated Operations workspace shows per-process API counts, failures, response times and sanitized request IDs. Live access requires an organizer account; signed-in local demo accounts can try the operator workspace.
- **Level 2 - Repeatable:** online SQLite snapshots run on startup and hourly while the server runs, keep seven verified copies by default, and can be triggered from Operations. Each snapshot passes integrity checks and a non-destructive restore drill with row-count verification. Backup files are private and are never served by HTTP.

See [the implementation notes and recovery runbook](tech-maturity-2026-11-12.md) for exact settings, restore commands and pilot limitations. Open **http://localhost:4173/app.html#operations**, sign in with a fictional address in local demo mode, and view Service health / Backups & recovery. GitHub Pages cannot run these Python operations; use the local server.

## Marketplace refresh - December 2, 2026

See [the changes and walkthrough evidence](marketplace-refresh-2026-12-02.md). The new inventory metadata columns migrate automatically on startup without replacing orders or inspection records.
