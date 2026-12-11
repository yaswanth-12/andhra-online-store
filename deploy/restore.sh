#!/bin/sh
# Restore a backup made by backup.sh.  Usage:
#   deploy/restore.sh andhra-YYYYmmddTHHMMSSZ.tar.age /path/to/age-private-key.txt
# Restores into DATABASE_URL (existing objects are replaced) and MEDIA_ROOT.
set -eu
FILE=${1:?backup file}
KEY=${2:?age private key file}
: "${DATABASE_URL:?DATABASE_URL is required}"
MEDIA=${MEDIA_ROOT:-/app/media}
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

age --decrypt --identity "$KEY" "$FILE" | tar -C "$WORK" -xf -
pg_restore --clean --if-exists --no-owner --no-privileges --dbname="$DATABASE_URL" "$WORK/db.dump"
if [ -f "$WORK/media.tar" ]; then mkdir -p "$MEDIA" && tar -C "$MEDIA" -xf "$WORK/media.tar"; fi
echo "restored $FILE"
