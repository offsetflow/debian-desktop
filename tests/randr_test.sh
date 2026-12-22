#!/usr/bin/env bash
# Check real RandR queries and event delivery on a private X server.
set -eu
cd "$(dirname "$0")/.."
if [[ $# == 0 ]]; then
    exec xvfb-run -a -s '-screen 0 5760x2160x24 -nolisten tcp -noreset' bash tests/randr_test.sh isolated
fi
[[ $1 == isolated && $DISPLAY =~ ^:[1-9][0-9]+$ && $XAUTHORITY == */xvfb-run.*/Xauthority ]]
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export HOME="$tmp" XDG_RUNTIME_DIR="$tmp" XDG_SESSION_TYPE=x11 LAB_DISPLAY=1 OUT="$tmp"
./scripts/install-randr.sh
export PATH="$tmp/.local/lib/debian-desktop:$PATH"
xrandr --setmonitor left 1920/344x1080/194+0+0 none
xrandr --setmonitor right 3840/526x2160/296+1920+0 screen
PYTHONPATH=tests/desktop:x11 /usr/bin/python3 -B - <<'PY'
import os, subprocess
from unittest.mock import patch
from input import move
import scale_policy as policy
for x, factor in ((200, 1), (1920, 2), (5100, 2), (1919, 1)):
    move(x, 340)
    with patch.object(policy, '_gdk_snapshot', side_effect=AssertionError('unexpected fallback')):
        info = policy.snapshot()
        assert info.scale == factor == policy.current_scale(), (x, info)
        assert set(info.qt_factors().split(';')) == {'right=2', 'left=1'}
    result = subprocess.check_output(['./x11/app-scale.py', '--scale'], text=True)
    assert int(result) == factor, result
with patch.dict(os.environ, XDG_SESSION_TYPE='wayland'):
    assert not policy.snapshot().outputs and policy.current_scale() == 1
with patch.object(policy, 'RANDR', '/missing-randr'):
    assert policy.snapshot().scale == policy.current_scale() == 1
print('PASS: XCB at shared screen edge, Qt names, fallback and Wayland')
PY
# Turn only the disposable Xvfb output off and back on. One burst -> one handler.
cat >"$tmp/changed" <<'HANDLER'
#!/bin/sh
echo changed >>"$HOME/events"
HANDLER
chmod +x "$tmp/changed"
desktop-randr --watch "$tmp/changed" &
pid=$!
trap 'kill "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :; rm -rf -- "$tmp"' EXIT
sleep .7
kill -0 "$pid"
[[ ! -e "$tmp/events" ]]
xrandr --fb 5760x2160 --output screen --off
xrandr --output screen --mode 5760x2160
for i in {1..60}; do
    if [[ -e "$tmp/events" ]]; then break; fi
    sleep .05
done
sleep .55
[[ $(wc -l <"$tmp/events") == 1 ]]
kill -0 "$pid"
echo 'PASS: one debounced event for a complete Xvfb connector burst'
