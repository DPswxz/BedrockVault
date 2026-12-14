#!/bin/sh
# Open only the BedrockVault SSH transport on a physical Mac mini interface.
# SSH still checks the pinned host key and authenticates with the relay key.
set -eu
for interface in en0 en1; do
    if /usr/bin/nc -4 -b "$interface" -G 4 "$1" "$2"; then
        exit 0
    fi
done
exit 1
