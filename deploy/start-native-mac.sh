#!/bin/sh
set -eu

volume=/Volumes/MX500
database="$volume/BedrockVault/data/marketplace.db"
runtime="$HOME/Library/Application Support/BedrockVault"

if ! test -s "$database"; then
    printf 'MX500 database unavailable: %s\n' "$database" >&2
    exit 1
fi

device=$(/usr/bin/stat -f '%d' "$volume")
if test "$device" = "$(/usr/bin/stat -f '%d' /Volumes)" ||
   ! test "$device" = "$(/usr/bin/stat -L -f '%d' "$database")"; then
    printf 'MX500 is not mounted at %s\n' "$volume" >&2
    exit 1
fi

export BMT_DB_PATH="$database"
export BMT_SHARED_SITE=1
export TZ=Asia/Shanghai
export PYTHONDONTWRITEBYTECODE=1

cd "$runtime/site"
exec /usr/bin/caffeinate -is "$runtime/.venv/bin/python" -m uvicorn app.main:app \
    --host 127.0.0.1 --port 8765 --root-path /bedrock --proxy-headers \
    --forwarded-allow-ips 127.0.0.1 --no-access-log
