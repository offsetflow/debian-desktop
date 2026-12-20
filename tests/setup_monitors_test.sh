#!/bin/sh
# Only a private RandR fixture is used, including for apply and read-back.
set -eu
cd "$(dirname "$0")/.."
exec /usr/bin/python3 -B tests/monitors_test.py
