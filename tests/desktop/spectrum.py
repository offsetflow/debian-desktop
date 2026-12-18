"""Test CAVA playback in a private bus with synthesized samples and a FIFO."""
import cairo
import math
import os
from pathlib import Path
import struct
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'polybar/widgets'))
import spectrum
import cover
from gi.repository import GLib

assert os.environ.get("DBUS_SESSION_BUS_ADDRESS","").startswith("unix:path=/tmp/dbus-")
assert spectrum.music_player("org.mpris.MediaPlayer2.spotify")
assert not spectrum.music_player("org.mpris.MediaPlayer2.firefox")
env=spectrum.Envelope()
count=spectrum.BARS
assert env.update([0]*count)==[2]*count
assert sum(0xE902<=ord(c)<=0xE91A for c in spectrum.meter([2]*count))==count
first=env.update([255]*count)[0]
assert 16<first<21
assert first-4<env.update([0]*count)[0]<first
for _ in range(40):env.update([0]*count)
assert round(env.heights[0])==2
assert chr(0xE91A) in spectrum.meter([26]*count)
assert spectrum.meter([0]*12)==''
assert 'bars = 20' in spectrum.profile('test') and 'framerate = 40' in spectrum.profile('test')
print(f'PASS: {count} fixed-width bars, gradual release to the 2px floor')
with tempfile.TemporaryDirectory() as directory:
    # A 2:1 local image must be cropped at the centre and arrive asynchronously.
    picture=Path(directory)/'cover.png'
    image=cairo.ImageSurface(cairo.FORMAT_RGB24,400,200)
    cr=cairo.Context(image)
    cr.set_source_rgb(.9,.3,.1)
    cr.rectangle(100,0,200,200)
    cr.fill()
    image.write_to_png(str(picture))
    art=[]
    cover.load(picture.as_uri(),lambda _,pix:art.append(pix))
    deadline=time.monotonic()+2
    context=GLib.MainContext.default()
    while not art and time.monotonic()<deadline:
        context.iteration(False)
        time.sleep(.01)
    assert art and art[0] and art[0].get_width()==art[0].get_height()==224
    assert art[0].get_pixels()[3*10]>200
    assert cover.read_art('http://localhost/private') is None
    assert cover.read_art('https://i.scdn.co.example.org/image/'+'0'*40) is None
    assert cover.read_art('https://i.scdn.co/image/'+'0'*40+'?token=example') is None
    print('PASS: centre-cropped local cover and unapproved URL rejection')
    fifo=Path(directory)/'synthetic.pcm'
    os.mkfifo(fifo)
    fd=os.open(fifo,os.O_RDWR|os.O_NONBLOCK)
    raw=spectrum.profile(str(fifo)).replace("method = pulse","method = fifo\nsample_rate = 44100\nsample_bits = 16")
    spectrum.monitor=lambda: str(fifo)
    spectrum.profile=lambda _: raw
    test=spectrum.Spectrum()
    assert not test.playing()
    test.playing=lambda:True
    values=[]
    test.show=values.append
    test.refresh()
    assert test.proc
    child=test.proc
    context=GLib.MainContext.default()
    try:
        for t in range(125):
            frame = b''.join(struct.pack('<hh',v,v) for v in
                             (int(math.sin(2*math.pi*440*(t*441+i)/44100)*23000) for i in range(441)))
            try:
                os.write(fd,frame)
            except BlockingIOError:
                pass
            while context.pending():
                context.iteration(False)
            time.sleep(.01)
            if len([x for x in values if any(0xE906 <= ord(c) <= 0xE91A for c in x)])>2:
                break
        assert any(0xE906 <= ord(c) <= 0xE91A for row in values for c in row), child.poll()
        print('CAVA sample frames:',len(values))
        test.playing=lambda:False
        test.refresh()
        assert child.poll() is not None and test.proc is None and values[-1]==''
        print('PASS: audio monitor replaced by test FIFO, blue spectrum, hidden and stopped on pause')
    finally:
        test.stop()
        os.close(fd)
