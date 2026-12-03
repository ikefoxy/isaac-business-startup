# ByteBack marketplace refresh - December 2, 2026

Updated the existing HTML/JavaScript/Python prototype in place. All nine original sample devices, prices, local pickup, accounts, reward rules and the four-step donation workflow remain. No new framework or external services were added.

## What changed

- **Shared design:** custom ByteBack device mark, green/lime palette, Georgia display headings, self-hosted Manrope interface type, device/pickup/filter icons, consistent cards, controls, focus rings and dialogs.
- **Homepage:** search is the widest desktop header control. Provo pickup, My ByteBack and Donate stay visible; mobile search has its own row. A single compact feature panel replaces the carousel, and six actual sample listings follow it. Category shortcuts use catalog filter URLs, including Tablets.
- **Catalog:** desktop sidebar and mobile modal drawer; maximum price, OS, brand, device type, RAM and storage filters. Existing processor/graphics links still work. Active filter chips are removable; results have counts, clear-all, pagination, price sorting and a no-results reset button.
- **Data:** sample device type is now explicit; RAM/storage values and all prices are unchanged. Existing databases migrate to typed/indexed device-type and storage columns. Organizer-listed devices retain inspection data; missing specifications remain unknown. Filtering works across inventory before pagination, with a static sample-data fallback.
- **Details:** consistent **View device** links, prominent price/specs/local pickup, sample inspection/charger details and explicit unknown labels. **Reserve for local pickup** is primary; demo notices remain on details, sign-in and reservation review.
- **Donations:** preparation checklist appears before device entry; sign-in requirement is stated upfront. Four steps remain; erasure authorization stays on Review. Reward wording is **up to $20 off a ByteBack computer after a student collects your device**. Device, handoff and reward choices are persisted before sign-in; signing in returns to Review rather than submitting automatically.
- **Navigation:** filters and sorting use history entries; Back restores them. Local assets disable caching, versioned navigation avoids older cached app documents, and demo sign-in keeps the current query/context.

## Actual browser walkthroughs

Used the connected Chrome browser on localhost, at its normal 1186px desktop width and a 375 x 812 mobile viewport. Also checked narrow layouts at 320 x 812. These are prototype checks, not customer research or real transactions.

| Path | Desktop result | Mobile result |
| --- | --- | --- |
| Windows laptop under $200 | Windows shortcut + $200 maximum returned HP EliteBook ($179) and Surface Laptop Go ($189). | Drawer price filter worked; adding 16 GB RAM and 512 GB storage narrowed results to the $179 HP. |
| Tablet listing | Tablets shortcut opened the iPad: Tablet, iPadOS, 3 GB RAM, 32 GB storage, $59, Provo pickup and sample inspection details. | Same iPad details opened and fit the viewport; sample battery/charger details were present. |
| Demo reservation | Keyboard opened the HP and its primary reserve action; fictional demo sign-in returned to that HP's reservation review with its $179 total. | Primary reserve action reached the labeled demo reservation review; the dialog fit without horizontal scrolling. |
| Donation to Review | Added a sample laptop with charger, selected local drop-off and gift reward, reached Review, then signed in. Device, charger, handoff, reward and authorization remained. | Added a sample laptop, selected local drop-off and personal reward, reached Review and signed in. Returned to Review with device, handoff and reward intact. |

Additional checks:

- Back from device/reservation restored Windows, price and device-type filters on desktop; mobile also restored RAM and storage.
- Price-high-to-low showed $189 before $179.
- A nonexistent search showed zero results and **Reset filters** restored all nine devices.
- Keyboard Enter activated device, reserve, drawer, reset and donation controls. Drawer Tab/Shift+Tab wrapped between its first/last controls; Escape closed it and returned focus to Filters.
- No horizontal document overflow was measured on desktop catalog/Review, 375px catalog/details/Review, or 320px homepage/catalog/handoff/Review. Detail and reservation dialogs fit their own widths.
- Temporary QA devices were removed from the draft; the pre-existing sample draft was retained. Final reservation/donation confirmation was not submitted.

## Automated checks

- `npm run check`: ESLint and required formatting checks.
- `.venv/bin/ruff check .`: Python checks.
- `python3 -m unittest discover -s tests -q`: 25 backend tests, including combined type/RAM/storage filters, price sorting and serving the new stylesheet.
- `npm run test:catalog`: six catalog tests, including exact tablet/RAM/storage matches and unknown inspection labels.

Screenshots: `output/marketplace-refresh/screenshots/`.

The GitHub Pages version supports sample browsing and donation drafts. Accounts and server-backed reservation review require `python3 server.py`; no real payment, shipment, erasure or pickup was tested.
