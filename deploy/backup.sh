#!/bin/sh
# Encrypted backup of the database and uploaded media (SRS C3).
#
# Encrypts with `age` to a public key, so the server holding the backups cannot read them.
# Keep the matching private key offline (for example in the owner's password manager).
#
# Env:
#   DATABASE_URL            postgres://... (required)
#   BACKUP_AGE_RECIPIENT    age public key, age1... (required)
#   BACKUP_DIR              default /backups
#   BACKUP_KEEP_DAYS        local copies to keep, default 14
#   BACKUP_S3_URI           optional off-site copy, e.g. s3://bucket/andhra (needs the aws CLI)
#   MEDIA_ROOT              default /app/media
set -eu

: "${DATABASE_URL:?DATABASE_URL is required}"
: "${BACKUP_AGE_RECIPIENT:?BACKUP_AGE_RECIPIENT is required (age public key)}"
BACKUP_DIR=${BACKUP_DIR:-/backups}
KEEP=${BACKUP_KEEP_DAYS:-14}
MEDIA=${MEDIA_ROOT:-/app/media}
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT="$BACKUP_DIR/andhra-$STAMP.tar.age"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

mkdir -p "$BACKUP_DIR"
umask 077
pg_dump --format=custom --no-owner --no-privileges --dbname="$DATABASE_URL" --file="$WORK/db.dump"
if [ -d "$MEDIA" ]; then tar -C "$MEDIA" -cf "$WORK/media.tar" .; fi
tar -C "$WORK" -cf - . | age --encrypt --recipient "$BACKUP_AGE_RECIPIENT" --output "$OUT"
echo "backup written: $OUT ($(du -h "$OUT" | cut -f1))"

if [ -n "${BACKUP_S3_URI:-}" ]; then
  aws s3 cp "$OUT" "$BACKUP_S3_URI/" --only-show-errors
  echo "copied off-site to $BACKUP_S3_URI"
fi

find "$BACKUP_DIR" -name 'andhra-*.tar.age' -mtime +"$KEEP" -delete
