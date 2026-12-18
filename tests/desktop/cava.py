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
# st obtains HOME from the passwd database. Reapply the disposable path in the child.
app = subprocess.Popen(['st', '-e', 'env', f'HOME={home}', 'sh', '-c',
                        'cava-music && touch "$HOME/exited"; exec sleep 30'])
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
    for _ in range(155):
        write_audio()
    assert fullscreen()
    img = shot('cava')
    pixels = img.get_pixels()
    assert sum(b > 180 for b in pixels[2::img.get_n_channels()]) > 300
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
