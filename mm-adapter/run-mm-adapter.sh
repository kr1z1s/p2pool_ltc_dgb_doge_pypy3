#!/bin/sh
cd "$(dirname "$0")" || exit 1
exec python3 adapter.py --config "${1:-config.yaml}"
