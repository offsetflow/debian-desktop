"""Exercise the real full-screen command without accessing an audio device."""
import math
import os
from pathlib import Path
import struct
import subprocess
import time
from input import combo, prop, shot, until, windows

home = Path.home()
assert str(home).startswith('/tmp/lumen-desktop.')
fifo = home/'stereo.monitor'
assert fifo.is_fifo()
fd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
# st resets HOME from passwd. CAVA 0.10.4 checks LANG even when LC_ALL is
# set, otherwise it tries en_US.utf8, which is absent in Debian slim.
app = subprocess.Popen(['st', '-e', 'env', f'HOME={home}', 'LANG=C.UTF-8', 'LC_ALL=C.UTF-8',
                        'sh', '-c', 'cava-music && touch "$HOME/exited"; exec sleep 30'])
try:
    until(lambda: windows('st'))
    terminal = windows('st')[0][0]
    def fullscreen():
        return '_NET_WM_STATE_FULLSCREEN' in prop(terminal, '_NET_WM_STATE')
    until(fullscreen, 4)
    until(lambda: any((home/'.runtime').glob('cava-*.conf')))
    config = next((home/'.runtime').glob('cava-*.conf')).read_text()
    assert str(fifo) in config and '#a6efff' in config and '#0a84ff' in config
    frame = b''.join(struct.pack('<hh', v, v) for v in
                     (int(math.sin(2*math.pi*500*i/44100)*24000) for i in range(441)))
    def write_audio():
        try:
            os.write(fd, frame)
        except BlockingIOError:
            pass
        time.sleep(.010)
    # Fullscreen can precede the first spectrum frame on a busy runner.
    # Keep feeding the FIFO between samples, including during startup.
    start = time.monotonic()
    timeout = 6
    next_sample = start + 1.55
    peak = 0
    while time.monotonic() - start < timeout:
        write_audio()
        if time.monotonic() < next_sample:
            continue
        assert fullscreen()
        img = shot('cava')
        pixels = img.get_pixels()
        bright = sum(b > 180 for b in pixels[2::img.get_n_channels()])
        if bright > 300:
            break
        peak = max(peak, bright)
        next_sample = time.monotonic() + .20
    else:
        raise AssertionError(
            f'CAVA spectrum not visible in {timeout}s: peak {peak} pixels with blue > 180, expected > 300')
    combo('q')
    for _ in range(120):
        if (home/'exited').exists():
            break
        write_audio()
    until(lambda: (home/'exited').exists() and not fullscreen(), 4)
    assert not list((home/'.runtime').glob('cava-*.conf'))
    print('PASS: Spotify monitor selection, full-screen CAVA, q and geometry restoration')
finally:
    os.close(fd)
    app.terminate()
    app.wait(timeout=3)
