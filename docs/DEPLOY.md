# Deploying the Andhra Online Store

## Sizing (SRS C3)

The SRS plans for about 5 orders a day (10 at peak) and under 1,500 customers in year one.
That is a light load. One small virtual server (2 vCPU, 2 to 4 GB RAM) runs everything below,
with room for festival browsing spikes. Revisit when the monthly visitor estimate (open item 9) arrives.
Usage-based options that fit the cost model: a small VM on any cloud, a managed PostgreSQL
(optional), a transactional email provider on a pay-per-email plan, and object storage for
off-site backups.

## Option A: one server with Docker Compose

```bash
git clone https://github.com/yaswanth-12/andhra-online-store.git && cd andhra-online-store
cp .env.example .env        # fill it in, see below
docker compose up -d --build
docker compose exec web python manage.py seed_demo    # only for a demo; skip in production
docker compose exec web python manage.py createsuperuser
```

* `caddy` gets and renews the HTTPS certificate for `DOMAIN` automatically. Point the domain's
  DNS A record at the server and open ports 80 and 443 first.
* `web` runs migrations and `setup_roles` on start, then gunicorn.
* `scheduler` runs the periodic jobs (expire unpaid orders, refresh priorities, nightly backup).
* Backups land in `./backups` on the host (and in `BACKUP_S3_URI` if set).

Updating: `git pull && docker compose up -d --build`.

## Option B: any Python host (PaaS or plain VM)

```bash
pip install -r requirements.txt
python manage.py migrate && python manage.py setup_roles && python manage.py collectstatic --noinput
gunicorn config.wsgi --bind 0.0.0.0:8000 --workers 3
```

Put it behind HTTPS (the platform's TLS, Caddy or nginx) that sets `X-Forwarded-Proto`, and add cron:

```cron
*/5 * * * *  cd /srv/app && .venv/bin/python manage.py expire_pending_orders
0 * * * *    cd /srv/app && .venv/bin/python manage.py refresh_priorities
30 2 * * *   cd /srv/app && sh deploy/backup.sh     # server clock in IST, else adjust
```

Uploaded media lives in `MEDIA_ROOT` and is served by the proxy at `/media/`.

## The `.env` file

| Setting | Notes |
| --- | --- |
| `DEBUG=false`, `SECRET_KEY` | Generate the key: `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `SITE_URL` | Your domain, with `https://` for the last two |
| `DATABASE_URL` | PostgreSQL. With Compose: `postgres://andhra:<POSTGRES_PASSWORD>@db:5432/andhra` |
| `EMAIL_*` | Any SMTP transactional provider (about 15 to 20 emails a day at planned volume) |
| `PAYMENT_GATEWAY`, `RAZORPAY_*` | Keep `mock` until FSSAI and GST are in place (SRS C1). Then `razorpay` with live keys |
| `BACKUP_AGE_RECIPIENT` | Public key for backup encryption, see below |

Run `python manage.py check --deploy` after filling it in. It warns while the test gateway or
console email is still on.

## Razorpay

1. Dashboard > Account and Settings > API keys: copy the key id and secret into `.env`.
2. Dashboard > Webhooks: URL `https://<domain>/webhooks/razorpay/`, events `payment.captured`,
   `payment.failed`, `order.paid`; set a secret and copy it to `RAZORPAY_WEBHOOK_SECRET`.
3. Orders are confirmed only by a verified webhook with the right amount. Refunds from the back
   office call Razorpay's refund API for the captured payment.

## Backups (SRS C3: encrypted backups)

`deploy/backup.sh` dumps PostgreSQL and the media folder, encrypts the bundle with
[age](https://age-encryption.org) to a public key, keeps `BACKUP_KEEP_DAYS` of local copies and
optionally copies each one off-site. The server only has the public key, so a stolen backup
cannot be read.

One-time key setup, on the owner's own computer, not the server:

```bash
age-keygen -o andhra-backup-key.txt     # prints "Public key: age1..."
```

Put the `age1...` public key in `BACKUP_AGE_RECIPIENT`. Store `andhra-backup-key.txt` in a
password manager and a second safe place. Without it backups cannot be restored.

Restore (tested: database and media come back identical):

```bash
DATABASE_URL=postgres://... MEDIA_ROOT=/app/media sh deploy/restore.sh andhra-<stamp>.tar.age andhra-backup-key.txt
```

Test a restore into a scratch database once a quarter.

## Availability (99.5% target)

* `restart: unless-stopped` brings services back after a crash or reboot.
* Add an external uptime check on `https://<domain>/` (most monitoring services have a free tier).
* Deploy and run maintenance outside peak hours (late night IST).
* A managed PostgreSQL with point-in-time recovery adds a second safety net on top of nightly backups.

## Security checklist

* HTTPS only: SSL redirect, HSTS, secure cookies are on when `DEBUG=false`.
* Passwords are hashed by Django (PBKDF2); OTP codes are stored hashed and expire.
* Staff screens check permissions per role; changes and customer record views go to the audit log.
* Card and bank details never reach the server (Razorpay Checkout).
* Keep `.env` out of git (already in `.gitignore`); rotate the secret key and gateway keys if leaked.

## Running the server on Windows

Docker Desktop (WSL 2 backend) runs Option A unchanged: install it, then `docker compose up -d --build`
in PowerShell from the project folder. Backups run inside the `scheduler` container and are written
to the `backups` folder next to `docker-compose.yml`. To make one on demand:
`docker compose exec scheduler sh deploy/backup.sh`.

Without Docker, `scripts\windows\run.ps1 -Waitress -Jobs` serves the site with waitress and runs
the periodic jobs. Put IIS or Caddy for Windows in front of it for HTTPS. Install the
[age](https://github.com/FiloSottile/age/releases) and PostgreSQL client tools to use the backup
scripts from Git Bash.
