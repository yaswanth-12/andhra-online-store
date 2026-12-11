#!/bin/sh
# Runs the periodic jobs without needing cron inside the container.
#   every 5 min : expire unpaid orders (A4)
#   every hour  : refresh order priorities (B4.8)
#   02:30 IST   : encrypted backup (C3)
set -u
last_hour="" last_day=""
while true; do
  python manage.py expire_pending_orders || true
  hour=$(TZ=Asia/Kolkata date +%Y%m%d%H)
  if [ "$hour" != "$last_hour" ]; then
    python manage.py refresh_priorities || true
    last_hour=$hour
  fi
  day=$(TZ=Asia/Kolkata date +%Y%m%d)
  if [ "$day" != "$last_day" ] && [ "$(TZ=Asia/Kolkata date +%H%M)" -ge 0230 ]; then
    sh deploy/backup.sh && last_day=$day
  fi
  sleep 300
done
