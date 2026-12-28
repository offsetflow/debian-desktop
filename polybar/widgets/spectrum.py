#!/usr/bin/python3
"""A primary-bar meter. Subscribe to music players and run CAVA only during playback."""
import os
import re
import signal
import subprocess
import tempfile
from pathlib import Path

from gi.repository import Gio, GLib
import accent

PREFIX = 'org.mpris.MediaPlayer2.'
MUSIC = ('spotify', 'ncspot', 'cmus', 'audacious', 'strawberry', 'lollypop',
         'amberol', 'rhythmbox', 'netease', 'music', 'mpd', 'cider', 'vlc')
PLAYER = 'org.mpris.MediaPlayer2.Player'
PATH = '/org/mpris/MediaPlayer2'
COLORS = ('#419fff', '#53b3ff', '#68c6ff', '#83d9ff', '#a0eeff')
BARS, FPS, RAW_MAX = 20, 40, 255
FLOOR, PEAK = 2, 26


def meter(heights):
    """Use the 6th Polybar font, which has a fixed five-pixel advance."""
    if len(heights) != BARS:
        return ''
    parts = ['  %{T6}']
    palette = accent.ramp or COLORS
    last = None
    for height in heights:
        h = max(FLOOR,min(PEAK,round(height)))
        color = palette[(h-FLOOR)//5]
        if color!=last:
            parts.append('%{F'+color+'}')
            last = color
        parts.append(chr(0xE900+h))
    return ''.join(parts)+'%{F-}%{T-} '


class Envelope:
    """Increase low-level legibility, catch beats, and soften the decay."""
    def __init__(self):
        self.heights = [float(FLOOR)]*BARS

    def update(self,values):
        if len(values)==BARS:
            for i,raw in enumerate(values):
                amplitude = min(1.,max(0.,raw/RAW_MAX))
                target = FLOOR+(PEAK-FLOOR)*min(1.,1.13*amplitude**.62)
                current = self.heights[i]
                self.heights[i] += (target-current)*(.68 if target>current else .18)
        return self.heights


def monitor():
    # Explicitly require an output sink monitor. Never fall back to a microphone.
    text = subprocess.check_output(['wpctl','inspect','@DEFAULT_AUDIO_SINK@'],
                                   timeout=2, text=True, stderr=subprocess.DEVNULL)
    name = re.search(r'node\.name\s*=\s*"([a-zA-Z0-9._-]+)"', text)
    if not name or not re.search(r'media\.class\s*=\s*"Audio/Sink"', text):
        raise ValueError('No audio sink')
    return name[1] + '.monitor'


def profile(sink):
    return f"""[general]
framerate = {FPS}
bars = {BARS}
lower_cutoff_freq = 50
higher_cutoff_freq = 10000
sleep_timer = 2
[input]
method = pulse
source = {sink}
[output]
method = raw
raw_target = /dev/stdout
data_format = ascii
ascii_max_range = {RAW_MAX}
bar_delimiter = 59
frame_delimiter = 10
channels = mono
[smoothing]
noise_reduction = 45
"""


def music_player(name):
    return name.startswith(PREFIX) and name[len(PREFIX):].lower().startswith(MUSIC)


class Spectrum:
    def __init__(self):
        self.loop = GLib.MainLoop()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.proc = self.config = self.watch = self.last = None
        self.player = None
        self.pending = False

    def playing(self):
        def query(name, path, interface, method, args=None):
            return self.bus.call_sync(name, path, interface, method, args, None,
                                      Gio.DBusCallFlags.NO_AUTO_START, 500, None).unpack()[0]
        players = query('org.freedesktop.DBus', '/org/freedesktop/DBus',
                        'org.freedesktop.DBus', 'ListNames')
        self.player = None
        for name in sorted(filter(music_player, players)):
            try:
                status = query(name, PATH, 'org.freedesktop.DBus.Properties', 'Get',
                               GLib.Variant('(ss)', (PLAYER,'PlaybackStatus')))
                if status == 'Playing':
                    self.player = name
                    return True
                if status == 'Paused' and not self.player:
                    self.player = name
            except GLib.Error:
                continue
        return False

    def show(self, line):
        if line != self.last:
            print(line, flush=True)
            self.last = line

    def stop(self):
        if self.watch:
            GLib.source_remove(self.watch)
            self.watch = None
        if self.proc:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait()
            self.proc.stdout.close()
            self.proc = None
        if self.config:
            self.config.close()
            self.config = None

    def read(self, fd, condition):
        data = os.read(fd, 4096) if condition & GLib.IO_IN else b''
        if not data:
            self.watch = None
            self.stop()
            self.show('')
            return False
        parts = (self.partial + data).split(b'\n')
        self.partial = parts.pop()[-160:]
        if parts:
            try:
                values = [int(n) for n in parts[-1].strip(b';').split(b';')]
                self.show(meter(self.envelope.update(values)))
            except ValueError:
                pass
        return True

    def refresh(self):
        self.pending = False
        try:
            if not self.playing():
                self.stop()
                self.show('')
            elif not self.proc:
                config = profile(monitor())
                self.config = tempfile.NamedTemporaryFile('w', prefix='lumen-spectrum-',
                                                          dir=os.environ.get('XDG_RUNTIME_DIR'))
                self.config.write(config)
                self.config.flush()
                self.partial = b''
                self.envelope = Envelope()
                self.proc = subprocess.Popen(['/usr/bin/cava','-p',self.config.name],
                                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
                self.watch = GLib.io_add_watch(self.proc.stdout.fileno(), GLib.PRIORITY_DEFAULT,
                                               GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.read)
        except (GLib.Error, OSError, ValueError, subprocess.SubprocessError):
            self.stop()
            self.show('')
        return False

    def changed(self, bus, sender, path, interface, signal_name, parameters):
        if self.pending:
            return
        args = parameters.unpack()
        if signal_name == 'NameOwnerChanged':
            if not music_player(args[0]):
                return
        elif 'PlaybackStatus' not in args[1] and 'PlaybackStatus' not in args[2]:
            return
        self.pending = True
        GLib.timeout_add(120, self.refresh)

    def run(self):
        self.bus.signal_subscribe('org.freedesktop.DBus', 'org.freedesktop.DBus',
                                  'NameOwnerChanged', '/org/freedesktop/DBus', None,
                                  Gio.DBusSignalFlags.NONE, self.changed)
        self.bus.signal_subscribe(None, 'org.freedesktop.DBus.Properties', 'PropertiesChanged',
                                  PATH, PLAYER, Gio.DBusSignalFlags.NONE, self.changed)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self.loop.quit)
        self.show('')
        try:
            self.refresh()
            self.loop.run()
        finally:
            self.stop()


if __name__ == '__main__':
    Spectrum().run()
