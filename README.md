# Andhra Online Store

Online store for Andhra snacks, pickles and daily essentials, built from
*SRS v2.2 (Consolidated)*.

**Stack:** Python 3.12+ · Django 5.2 LTS · PostgreSQL (SQLite works for quick local runs) ·
server-rendered templates with plain CSS and a little vanilla JS · Razorpay for payments ·
any SMTP transactional email provider.

## Run it locally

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

For production copy `.env.example` to `.env`, set `DEBUG=false`, a PostgreSQL `DATABASE_URL`,
SMTP settings and Razorpay keys, then `collectstatic` and run `gunicorn config.wsgi`.
Point the Razorpay webhook at `/webhooks/razorpay/` with events `payment.captured`,
`payment.failed` and `order.paid`.

## Apps

| App | What it holds |
| --- | --- |
| `core` | Site settings (all business placeholders are configurable), holidays and working-day clock, stock locations, audit log, roles |
| `locations` | PIN code register, PIN groups, delivery slots, notify-me sign-ups, PIN history |
| `catalog` | Categories (GST rate, HSN, perishable default), products, pack sizes, images, availability matrix with PIN prices, stock batches and movements, reviews. `catalog/services.py` is the single serviceability and pricing engine |
| `accounts` | Customer and staff users (email or phone), OTP login, addresses, favourites |
| `orders` | Cart, coupons, checkout, orders and line-level GST, payment attempts, webhooks, cancellation and return requests, invoices, emails |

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

### Part 2 (SRS pages 10-18): next session
* **B2** Order lifecycle screens: admin confirm or cancel, stock reduced once on confirm, refunds through the gateway, packed, assigned, dispatched, delivered, failed, rescheduled, returned.
* **B3, B4.8-B4.11** Priority engine and order map with clustering, filters, side panel, route building by PIN, area or selection, sequencing, manual reorder, printable route sheet and PDF, navigation links, address geocoding and accuracy flags.
* **B4.1-B4.7, B4.12-B4.15** Custom back-office dashboard, PIN register tools (CSV upload, copy settings, Inactive flags open orders), availability matrix grid, product and inventory screens with low-stock and near-expiry alerts, order management and exports, notify-list sends when a PIN turns Active, customer management with access logging, banners and campaigns, reports.
* **B5** Delivery staff mobile screens.
* **C1-C4** Compliance pages finalised, encrypted backups and hosting, performance checks, the full acceptance test pass, and Section 13 open items wired in as settings.

Until part 2, the Django admin at `/backoffice/` lets staff manage PIN codes, products, stock,
coupons and orders.
