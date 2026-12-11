# Andhra Online Store

Online store for Andhra snacks, pickles and daily essentials, built from
*SRS v2.2 (Consolidated)*.

**Stack:** Python 3.12+ · Django 5.2 LTS · PostgreSQL (SQLite works for quick local runs) ·
server-rendered templates with plain CSS and a little vanilla JS · Razorpay for payments ·
any SMTP transactional email provider.

## Run it on Windows

You need [Python 3.12 or newer](https://www.python.org/downloads/windows/) (tick
"Add python.exe to PATH" in the installer) and [Git for Windows](https://git-scm.com/download/win).
No database server is needed: a local SQLite file is used until you set `DATABASE_URL`.

**Easiest:** double-click `setup-windows.bat` once, then `run-windows.bat` whenever you want to
start the site. The setup asks for a password, which becomes the password for
`admin@example.com` and every demo staff login.

**Or in PowerShell**, from the project folder:

```powershell
git clone https://github.com/yaswanth-12/andhra-online-store.git
cd andhra-online-store
powershell -ExecutionPolicy Bypass -File scripts\windows\setup.ps1     # once
powershell -ExecutionPolicy Bypass -File scripts\windows\run.ps1       # every time
```

Then open http://localhost:8000 (store) and http://localhost:8000/staff/ (back office).

| Script | What it does |
| --- | --- |
| `scripts\windows\setup.ps1` | Creates `.venv`, installs packages, writes a local `.env`, creates the database, loads demo data. `-SkipDemo` for an empty store, `-AdminPassword` to skip the prompt. Safe to run again. |
| `scripts\windows\run.ps1` | Starts the site. `-Port 8080` for another port, `-Jobs` to also expire unpaid orders and refresh priorities in the background, `-Waitress` to serve with waitress instead of the development server. |
| `scripts\windows\test.ps1` | Runs the automated tests (`test.ps1 tests.test_backoffice` for one file). |
| `scripts\windows\jobs.ps1` | The periodic jobs on their own. `-Once` runs them one time, for Windows Task Scheduler. |

`-ExecutionPolicy Bypass` lets these scripts run without changing Windows' policy for other
scripts. To run other manage.py commands, call the environment's Python directly, for example
`.venv\Scripts\python.exe manage.py createsuperuser` (this avoids the execution policy that blocks
`Activate.ps1` on a fresh Windows install).

For hosting, use Linux or Docker Desktop on Windows with `docker compose up -d --build`
(see [docs/DEPLOY.md](docs/DEPLOY.md)). The `.gitattributes` file keeps the container scripts
in Unix line endings, so a Windows checkout still builds correctly.

## Run it locally (macOS and Linux)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
ADMIN_PASSWORD=choose-one .venv/bin/python manage.py seed_demo   # demo catalogue, PINs, roles, admin
.venv/bin/python manage.py runserver
```

* Store: http://localhost:8000 (try PIN 500081 = active with slots, 520010 = Vijayawada pricing,
  500072 = Coming Soon, 500008 = Inactive, 500034 = Gongura not deliverable)
* Back office: http://localhost:8000/backoffice/ (admin@example.com)
* Emails and phone OTP codes print to the server console in development.
* Payments use a built-in **test gateway** (`PAYMENT_GATEWAY=mock`) that sends a signed webhook,
  so the whole A4 flow can be tried without keys. Test coupons: `WELCOME10`, `FLAT50`, `PICKLE3`.
* Tests: `.venv/bin/python manage.py test tests`
* Cron (every 5 minutes): `manage.py expire_pending_orders`

* Demo orders for the back office (test gateway only): `.venv/bin/python manage.py seed_demo_orders`

Production setup, backups and restore are in [docs/DEPLOY.md](docs/DEPLOY.md).

## Back office

Staff sign in at `/staff/` (the custom back office). The Django admin at `/backoffice/` stays
available for records that do not need a custom screen (products and prices, coupons, banners,
recipes, settings, holidays, staff and roles, audit log); the staff menu links to those pages.

`seed_demo` creates one account per role, all with `ADMIN_PASSWORD`:

| Role | Login | Sees |
| --- | --- | --- |
| Store Admin | admin@example.com | everything |
| Order Manager | orders@example.com | dashboard, orders, map, routes, refunds |
| Product Manager | products@example.com | PIN codes, availability, inventory, products, banners |
| Accountant | accounts@example.com | dashboard, orders (read), reports and CSV exports |
| Customer Support | support@example.com | orders, customers, cancellation and return requests |
| Delivery Staff | ravi.driver@example.com, lakshmi.driver@example.com | only "My deliveries" (mobile) |

Scheduled jobs (`deploy/scheduler.sh` runs them in Docker; use cron elsewhere):

| When | Command | Why |
| --- | --- | --- |
| every 5 minutes | `manage.py expire_pending_orders` | unpaid orders expire (A4) |
| hourly | `manage.py refresh_priorities` | priority changes as due dates approach (B4.8) |
| daily 02:30 IST | `deploy/backup.sh` | encrypted database and media backup (C3) |

## Map tiles

The order map, route pages and order detail use Leaflet with a background chosen in
**Back office > Settings > Maps and routes > Map background**. Every option keeps the provider's
required credit line in the corner of the map.

| Option | Key | Notes |
| --- | --- | --- |
| OpenStreetMap standard (default) | none | Free for light use under the [tile usage policy](https://operations.osmfoundation.org/policies/tiles/). The site sends its origin as the Referer, which that policy requires. |
| CARTO Voyager or Positron | free key | Free up to about 1 million tiles a month for commercial use. Get a key at [carto.com/basemaps](https://carto.com/basemaps/). |
| MapTiler Streets | key | [maptiler.com](https://www.maptiler.com/cloud/), free tier then usage-based. |
| Esri World Street Map | none for development | Needs an ArcGIS account for production use. |
| Custom | optional | Any Leaflet URL template, e.g. Stadia, Thunderforest or a self-hosted tile server. |

To use a keyed provider:

1. Put the key in `.env` as `MAP_TILES_API_KEY=...` and restart the server. The key never goes in the database.
2. In Settings choose the provider. For Custom, fill in the tile URL (write `{key}` where the key goes,
   e.g. `https://tile.thunderforest.com/atlas/{z}/{x}/{y}.png?apikey={key}`) and the attribution the provider asks for.
3. If the key is missing, the map falls back to OpenStreetMap and logs a warning in the browser console.

Google Maps tiles are not built in: Google's Map Tiles API needs a session token created on the
server before tiles can be requested, so it is not a plain URL template. It can be added later if
Google is chosen for open item 8.
Google can still be used for address lookup (`geocoder = google`, `GOOGLE_MAPS_API_KEY`).
If a privacy extension strips Referer headers, add an exception for `tile.openstreetmap.org`
or pick another background.

## Apps

| App | What it holds |
| --- | --- |
| `core` | Site settings (all business placeholders are configurable), holidays and working-day clock, stock locations, audit log, roles |
| `locations` | PIN code register, PIN groups, delivery slots, notify-me sign-ups, PIN history |
| `catalog` | Categories (GST rate, HSN, perishable default), products, pack sizes, images, availability matrix with PIN prices, stock batches and movements, reviews. `catalog/services.py` is the single serviceability and pricing engine |
| `accounts` | Customer and staff users (email or phone), OTP login, addresses, favourites |
| `orders` | Cart, coupons, checkout, orders and line-level GST, payment attempts, webhooks, refunds, cancellation and return requests, invoices, emails. `orders/lifecycle.py` holds every allowed status change (B2) |
| `logistics` | Priority engine (B4.8), geocoding and accuracy flags (B4.11), routes and stops, sequencing, navigation links, route sheet PDF |
| `content` | Banners and campaigns, recipes and blog (`/recipes/`) |
| `backoffice` | The staff screens at `/staff/` and per-role access |

## SRS coverage

### Part 1 (SRS pages 1-9): done
* **A1** Guest checkout and registered customers.
* **A2** Customer journey flowchart end to end: PIN entry, status check, browse with
  "Available in my PIN code", Not deliverable label, cart re-check and flagging, checkout with
  login or guest, address PIN mismatch confirmation, serviceability re-check, gateway, success or retry.
* **A3.1-A3.3** PIN prompt on first visit, PIN in session and profile, header change updates every
  price, Coming Soon / Inactive / unknown PIN handling, notify-me list with consent, de-duplication
  and unsubscribe links.
* **A3.4-A3.5** Six categories, search, filters (category, price, pack size, spice level, dietary
  tags), product pages with gallery incl. lifestyle image, ingredients, allergens, FSSAI number from
  settings, shelf life, storage, stock status, reviews and related products.
* **A3.6-A3.8 / A4** Cart with GST and delivery totals, coupons (percent, flat, buy-X-get-Y),
  slots, express option, online-only payment, card data never stored, orders confirmed only by a
  verified webhook with matching amount, invalid or mismatched webhooks flagged for review,
  idempotent replays, pending orders expire, retry with re-check.
* **A3.9-A3.10** OTP login (email, phone via console until an SMS provider is chosen), password
  login, profile, multiple addresses, order history and status timeline, GST invoice, cancellation
  and return requests within configurable windows, reorder, favourites; confirmation email
  (dispatch, delivery and refund email templates are ready and fire on those status changes).
* **A3.11-A3.12** Brand palette as CSS variables, Playfair Display + Mulish, defined hover,
  disabled, error and Not deliverable states, mobile first, WCAG 2.1 AA contrast and keyboard support.
* **B1** Six role groups (`manage.py setup_roles`) and an audit log of every back-office change.
* Foundations used by part 2: full data model for stock batches, order lifecycle, priority, due
  date, assigned staff, geocode fields; working-day clock; stock deduct/restore exactly once.

### Part 2 (SRS pages 10-18): done
* **B1** Role-based menus and per-screen permission checks; customer record views are written to the audit log.
* **B2** Order lifecycle with only the allowed moves: admin confirm (stock deducted once, due date
  set) or cancel, packed, assigned (staff or courier), dispatched, delivered, failed (reason
  required), rescheduled, returned. Cancel and return restore stock once and refund through
  Razorpay's refund API (or the test gateway). Packing slip and invoice print views.
* **B3 / B4.8** Priority engine (Urgent, High, Normal) from due date in working days, perishables,
  express and customer requests; recalculated on change and hourly, with every change audited.
* **B4.1-B4.7** Dashboard (today and month, revenue chart, top products, low stock, near expiry,
  by city and PIN). PIN register with slots, CSV upload, copy settings between PINs; a PIN going
  Inactive flags its open orders, going Active offers (or auto-sends) the launch email to the
  notify list with an unsubscribe link. Availability grid by PIN group or PIN (click to cycle).
  Inventory with batch receive, adjust, low-stock and near-expiry alerts.
* **B4.9-B4.11** Order map with clustering, priority colours, filters, side panel, assign and add
  to route; route building by PIN, drawn area or selection; slot windows and urgent stops first,
  then nearest neighbour; manual reorder; printable route sheet and PDF with a schematic map;
  Google Maps navigation links split into legs. Addresses are geocoded and flagged when not
  found, too far from the PIN centre or in another PIN; staff can drag the pin to correct it.
* **B4.12-B4.15** Order list with search, filters, live refresh and CSV export; customers with
  order history; banners and campaigns, recipes; reports (sales by product, category, PIN, area and city,
  delivery outcomes and failure reasons, GST by rate with CGST, SGST and IGST, refunds, repeat
  purchases, inventory valuation, demand by PIN) with CSV export.
* **B5** Delivery staff mobile screen: today's stops in route order, call and navigate buttons,
  delivered or failed with reason, optional note.
* **C1** FSSAI number and GSTIN come from settings and show on product pages and invoices;
  privacy policy, terms and notify-me consent pages. `manage.py check --deploy` warns while the
  test gateway or console email is still switched on.
* **C2** All listed data is stored, including PIN history and the audit log.
* **C3** HTTPS (HSTS, secure cookies, SSL redirect), hashed passwords, CSRF and role checks,
  encrypted backups with `age` (tested restore), Docker and Caddy setup sized for the stated volume.
* **C4** 57 automated tests cover the acceptance criteria (`manage.py test tests`).

### Waiting on business input (SRS section 13)
Everything below is a setting, so no code change is needed when the answers arrive.

| Open item | Where to set it |
| --- | --- |
| Launch PIN codes, delivery method, cut-off, working days | Back office > PIN codes, Settings, Holidays |
| Perishable list and express charge | Category "perishable" flag, Settings |
| Map background (8) | Settings > Maps and routes > Map background; see "Map tiles" below |
| Address lookup (8) | Settings > geocoder: `centroid` (default, no cost), `nominatim` (free, low volume), `google` (needs `GOOGLE_MAPS_API_KEY`) |
| Store address for routes | Settings > store latitude and longitude |
| Brand assets (10, 11) | `static/img/`, colours in `static/css/site.css` `:root` |
| FSSAI and GST (12) | Settings, then switch `PAYMENT_GATEWAY=razorpay` |
| Visitor estimate (9) | Sizing notes in docs/DEPLOY.md |
| SMS provider | `SMS_BACKEND` (console until chosen) |
