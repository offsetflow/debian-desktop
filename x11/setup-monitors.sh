#!/bin/sh
# Keep the login entry stable and share the verified layout with the hotplug listener.
set -eu
dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec /usr/bin/python3 -B "$dir/monitors.py" "${1:-right}"
