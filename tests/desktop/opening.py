"""Detect dust in real st frames on the private Xvfb server from run.sh."""
from pathlib import Path
import re
import time

from input import Gdk, active, combo, root, until, wait, windows


def roughness():
    # At 1280x800, window three occupies the bottom-right tile. Its empty
    # terminal rows should be flat even while the tile above it is shrinking.
    # A moving edge or cursor yields a few steps. Dust creates dozens per row.
    image = Gdk.pixbuf_get_from_window(root, 735, 535, 505, 235)
    buf = image.get_pixels()
    stride, channels = image.get_rowstride(), image.get_n_channels()
    peak = 0
    for row in range(0, 235, 17):
        start = row * stride + 2
        blues = buf[start:start+505*channels:channels]
        peak = max(peak, sum(abs(a-b) > 6 for a, b in zip(blues, blues[1:])))
    return peak


def sample(ms):
    deadline = time.monotonic() + ms / 1000
    peak = 0
    while time.monotonic() < deadline:
        peak = max(peak, roughness())
        time.sleep(.008)
    return peak


def check():
    assert (root.get_width(), root.get_height()) == (1280, 800)
    log = Path.home()/'.cache/picom/picom.log'
    offset = log.stat().st_size
    opens = []
    for n in (1, 2, 3):
        combo('Alt_L', 'Shift_L', 'Return')
        opens.append(sample(720))
        until(lambda: len(windows('st')) == n)
        wait(.1)
    bottom = max(windows('st'), key=lambda w: w[4])
    assert bottom[0] == active() and bottom[3] > 640 and bottom[4] >= 400, bottom
    events = log.read_bytes()[offset:].decode(errors='replace')
    assert 'Starting animation open ' in events
    assert not re.search(r'Starting animation (close|hide) ', events)
    # Positive control: the identical region should show particles on close.
    combo('Alt_L', 'Shift_L', 'c')
    close = sample(700)
    until(lambda: len(windows('st')) == 2)
    wait(.25)
    # After the last particle vanishes the expanded lower tile must have a
    # flat background again, including pixels outside the old tile's edge.
    settled = roughness()
    print('Blank-row edge counts on open', opens, 'and close', close)
    assert max(opens) < 15, 'Unexpected dust while opening a terminal'
    assert close >= 15, 'Missing dust on close'
    assert settled < 15, f'Particle residue after close: {settled}'
    print('PASS: three clean terminal openings, dust only on close')


if __name__ == '__main__':
    check()
