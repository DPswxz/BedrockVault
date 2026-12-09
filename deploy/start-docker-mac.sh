#!/bin/sh
set -eu

export PATH="$HOME/.docker/bin:/Applications/Docker.app/Contents/Resources/bin:$PATH"
export BMT_CONTAINER_USER="${BMT_CONTAINER_USER:-$(id -u):$(id -g)}"

disk=/Volumes/MX500
image="$disk/BedrockVault/BedrockVaultData.sparsebundle"
mount=/Volumes/BedrockVaultData
export BMT_DATA_DIR="$mount/data"

if ! test -d "$image" ||
   test "$(/usr/bin/stat -f '%d' "$disk")" = "$(/usr/bin/stat -f '%d' /Volumes)" ||
   ! test "$(/usr/bin/stat -f '%d' "$disk")" = "$(/usr/bin/stat -f '%d' "$image")"; then
    printf 'BedrockVault disk image is unavailable on MX500: %s\n' "$image" >&2
    exit 1
fi

if ! test -d "$mount" || test "$(/usr/bin/stat -f '%d' "$mount")" = "$(/usr/bin/stat -f '%d' /Volumes)"; then
    /usr/bin/hdiutil attach -nobrowse -mountpoint "$mount" "$image"
fi

/usr/bin/hdiutil info -plist | /usr/bin/python3 -c '
import os
import plistlib
import sys

image, mount = sys.argv[1:]
mounted = any(
    os.path.realpath(entry.get("image-path", "")) == os.path.realpath(image)
    and any(entity.get("mount-point") == mount for entity in entry.get("system-entities", []))
    for entry in plistlib.loads(sys.stdin.buffer.read()).get("images", [])
)
if not mounted:
    sys.exit(f"The expected BedrockVault disk image is not mounted at {mount}")
' "$image" "$mount"

if ! test -s "$BMT_DATA_DIR/marketplace.db"; then
    printf 'BedrockVault database is unavailable: %s\n' "$BMT_DATA_DIR/marketplace.db" >&2
    exit 1
fi

runtime="$HOME/Library/Application Support/BedrockVault/site"
if ! docker --context desktop-linux info >/dev/null 2>&1; then
    docker desktop start --detach
    attempts=0
    until docker --context desktop-linux info >/dev/null 2>&1; do
        attempts=$((attempts + 1))
        if test "$attempts" -ge 45; then
            printf 'Docker Desktop did not become ready\n' >&2
            exit 1
        fi
        sleep 2
    done
fi

cd "$runtime"
docker --context desktop-linux compose up -d --no-build --pull never --wait --wait-timeout 45
exec /usr/bin/caffeinate -is
