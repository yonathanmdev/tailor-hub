#!/bin/sh
# Fetch build inputs into a private cache, never install them system-wide.
set -eu
script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cache=${1:?Usage: sh windows/fetch.sh CACHE_DIR}
umask 077
mkdir -p "$cache"
cd "$cache"

get() {
    name=${1##*/}
    if ! printf '%s  %s\n' "$2" "$name" | sha256sum --check --status 2>/dev/null; then
        curl --proto '=https' --tlsv1.2 -fLsS --retry 2 --max-time 240 "$1" -o "$name.part"
        printf '%s  %s\n' "$2" "$name.part" | sha256sum --check
        mv "$name.part" "$name"
    fi
}

# Hashes from the signed Ubuntu Resolute package index and python.org release page.
ubuntu=https://archive.ubuntu.com/ubuntu/pool/universe
get "$ubuntu/n/nsis/nsis_3.10-2ubuntu2_amd64.deb" a467b73f6498fa77eb7f5e69dbb3a740bff67fb5a136b74e2d85d5f077478538
get "$ubuntu/n/nsis/nsis-common_3.10-2ubuntu2_all.deb" 85235ccadf16de6ea9d9893f06e37e4767fba23c18030a0b6f29e484adb57bf8
get "$ubuntu/7/7zip/7zip_26.00+dfsg-1_amd64.deb" 97dc6694bd7919e163a600dff8a5d7f72d892934f97cb0d7deba285abff779ce
get https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip 52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964

. "$script_dir/native/fetch.sh"
