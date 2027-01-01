#!/usr/bin/python3
"""Single event loop owned by the primary Polybar, never a login service."""
import os
import traceback

os.environ['GDK_BACKEND'] = 'x11'
os.environ['GDK_SCALE'] = '1'
os.environ.setdefault('NO_AT_BRIDGE','1')

from gi.repository import Gio, GLib
import accent
from bridge import Panel, PanelNotReady, bar_id, CLIENTS, FLOAT_BARS, WM_PID
from drag import Drag
from focus import Focus
from hub import Hub
from island import Island
from instances import panels
from levels import Levels
from music import Player
from pointer_rings import Crossings
from spectrum import Spectrum, PLAYER, PATH
from workspaces import Preview
from selection import Selection
from volume import Volume


def panel_action(pid, action):
    Gio.Subprocess.new(['polybar-msg', '-p', pid, 'action', action],
                       Gio.SubprocessFlags.STDOUT_SILENCE)


def broadcast(module, label):
    for pid in panels():
        panel_action(pid, f'#{module}.send.{label}')


class Desktop(Spectrum):
    def __init__(self):
        super().__init__()
        self.panel = None
        self.crossings = self.focus = None
        self.volume = None
        self.island = None
        self.levels = self.selection = self.hub = None
        self.dirty = None
        self.tries = 0
        self.clients = set()
        self.blocked = set()
        self.floating = set()
        self.input_state = None
        self.input_pending = False

    def attach(self):
        wid = bar_id(os.environ['MONITOR'])
        self.tries += 1
        if not wid and self.tries<30:
            return True
        try:
            self.panel = Panel(wid)
            self.panel.drain = self.drain
            self.peek = Preview(self.panel)
            self.drag = Drag(self.panel)
            self.music = Player(self.panel,self.bus)
            if not self.panel.lib.panel_grab():
                raise RuntimeError('Alt+Shift+Button1 is already reserved')
            self.hub = Hub(self.panel)
            self.crossings = Crossings(self.panel.lib, lambda: self.busy() or self.drag.source)
            self.focus = Focus(self.panel, lambda: self.busy() or self.drag.source
                               or self.music.get_visible() or self.peek.get_visible())
            self.island = Island(self.panel, self.music, self.busy)
            self.hub.connect('show', self.island.visibility)
            self.hub.connect('hide', self.island.visibility)
            self.levels = Levels(self.bus, self.busy, self.island)
            self.selection = Selection(self.panel)
            self.recolor()
            GLib.io_add_watch(self.panel.fd, GLib.PRIORITY_DEFAULT,
                              GLib.IO_IN|GLib.IO_ERR|GLib.IO_HUP,self.receive)
            self.bus.signal_subscribe(None,PLAYER,'Seeked',PATH,None,
                                      Gio.DBusSignalFlags.NONE,self.changed)
            self.refresh_windows()
            self.music.update(self.player)
            self.refresh_layout()
            self.panel.lib.panel_ready(os.getpid())
            self.volume = Volume(self.publish_volume)
            self.read_input_state()
            GLib.timeout_add_seconds(1, self.read_input_state)
        except Exception as exc:
            if isinstance(exc, PanelNotReady) and self.tries < 30:
                return True
            traceback.print_exc()
            self.loop.quit()
        return False

    def publish_volume(self, label):
        self.hub.controls.pulse(label)
        broadcast('pulseaudio', label)

    def recolor(self):
        pixels = self.panel.wallpaper()
        value = accent.extract(pixels) if pixels is not None else None
        self.panel.publish_accent(value)
        if accent.apply(value or accent.DEFAULT):
            self.selection.recolor()
            if not self.proc:
                self.show('')
            if self.hub.get_visible():
                self.hub.redraw(*self.hub.cards)
            for surface in (self.music, self.levels, self.peek, self.island):
                if surface.get_visible():
                    surface.queue_draw()

    def refresh_layout(self):
        # The primary event loop serves both bars, including empty workspaces.
        floating = {str(pid) for bar in self.panel.numbers(FLOAT_BARS)
                    for pid in self.panel.numbers(WM_PID, bar)}
        changed = self.floating ^ floating
        if changed:
            for pid in changed.intersection(panels()):
                action = '#floating.hook.' + ('1' if pid in floating else '0')
                panel_action(pid, action)
            self.floating = floating

    def read_input_state(self):
        self.island.clock()
        # Fcitx5's Controller1 exposes State(), but no per-context StateChanged.
        # Share one non-blocking call. Never start a stopped input method.
        if not self.input_pending:
            self.input_pending = True
            self.bus.call('org.fcitx.Fcitx5', '/controller', 'org.fcitx.Fcitx.Controller1',
                          'State', None, GLib.VariantType.new('(i)'),
                          Gio.DBusCallFlags.NO_AUTO_START, 400, None, self.input_changed)
        return True

    def input_changed(self, bus, result):
        self.input_pending = False
        try:
            state, = bus.call_finish(result).unpack()
        except GLib.Error:
            state = 0
        if state == self.input_state:
            return
        self.input_state = state
        broadcast('input-method', {1: 'EN', 2: '中'}.get(state, ''))

    def show(self,line):
        if self.island and line and self.proc:
            self.island.spectrum(self.envelope.heights)
        NOTE = '  %{F'+accent.current+'}%{F-}  '
        super().show(line or NOTE)

    def refresh(self):
        super().refresh()
        if self.panel:
            self.music.update(self.player)
        return False

    def changed(self,bus,sender,path,interface,signal,params):
        if self.panel and self.player:
            if signal=='Seeked' or (signal=='PropertiesChanged' and
                    not {'Metadata','Position','Rate','CanSeek'}.isdisjoint(params.unpack()[1])):
                self.music.update(self.player)
        if signal!='Seeked':
            super().changed(bus,sender,path,interface,signal,params)

    def refresh_windows(self):
        self.dirty = None
        self.clients = set(self.panel.numbers(CLIENTS))
        tiled = {} if self.drag.source else None
        snapshot = self.panel.workspaces(self.clients, tiled)
        self.island.fullscreen = self.panel.covered
        self.island.visibility()
        if tiled is not None and self.drag.frames != tiled:
            self.drag.cancel()
        old = self.peek.current
        self.peek.refresh(snapshot)
        if old != self.peek.current:
            self.music.dismiss()
            # Crossing to the primary bar can change dwm's selected monitor
            # in the same burst as a wheel event. Keep its level visible.
            if self.island.mode == 'player':
                self.island.dismiss()
            self.drag.cancel()
        # XCB can queue a notification while waiting for a property reply.
        return self.drain()

    def drain(self):
        self.receive()
        return False

    def schedule(self):
        if not self.dirty:
            self.dirty = GLib.timeout_add(60,self.refresh_windows)

    def dismiss(self):
        self.focus.dismiss()
        self.peek.dismiss()
        self.music.dismiss()
        self.drag.cancel()
        self.hub.dismiss()

    def busy(self):
        return bool(self.blocked) or self.hub.get_visible()

    def handle(self,kind,e):
        if kind=='K' and not self.blocked and not self.drag.source:
            self.focus.dismiss()
            self.peek.dismiss()
            self.music.dismiss()
            self.levels.dismiss()
            self.island.dismiss()
            self.crossings.reset()
            self.hub.shortcut(e.state)
        elif kind=='B':
            self.island.dismiss()
            self.focus.dismiss()
            self.drag.begin(e,not self.busy())
            self.peek.dismiss()
            self.music.dismiss()
        elif kind=='T':
            self.drag.move(e.x,e.y)
        elif kind=='D':
            self.drag.release(e.x,e.y)
        elif kind=='E':
            self.dismiss()
        elif kind=='A':
            self.focus.schedule()
        elif kind=='P' and not self.busy() and not self.drag.source:
            self.island.dismiss()
            self.focus.dismiss()
            self.peek.dismiss()
            if self.music.get_visible():
                self.music.dismiss()
            else:
                self.music.show_player(self.player)
        elif kind=='H' and not self.busy() and not self.drag.source:
            if not self.music.get_visible():
                self.peek.hover(e.x,e.y)
        elif kind=='L':
            self.peek.disarm()
            if not self.peek.get_visible():
                self.peek.spans = {}
        elif kind=='F':
            self.refresh_layout()
            self.selection.schedule()
        elif kind=='I':
            self.recolor()
        elif kind=='M':
            name = self.panel.wm_class(e.win)
            if name in ('lumenlevel', 'lumenselection', 'lumenhub', 'lumenwallpreview',
                        'lumenfocus', 'lumenisland'):
                return
            if name == 'polybar':
                self.selection.bars.add(e.win)
                self.selection.schedule()
            if name == 'lumenpointer':
                self.crossings.mapped(e.win)
                return
            if name in ('i3lock','dwmoverviewbackdrop','dwmoverviewcard','dmenu'):
                self.blocked.add(e.win)
                self.island.visibility()
                self.levels.dismiss()
                self.crossings.reset()
                self.dismiss()
            self.schedule()
        elif kind=='U':
            if self.focus.active == e.win:
                self.focus.invalidate()
            if e.win in self.selection.bars:
                self.selection.bars.discard(e.win)
                self.selection.schedule()
            if e.win in self.blocked:
                self.blocked.discard(e.win)
                self.crossings.reset()
                self.island.visibility()
            if e.win in self.drag.frames:
                self.drag.cancel()
            if e.win in self.clients:
                self.schedule()
        elif kind=='W':
            self.selection.schedule()
            self.schedule()
        elif kind=='C' and e.win == self.panel.bar:
            self.island.bar_hidden = self.panel.frame(e.win) != self.panel.bounds
            self.island.visibility()
        elif kind=='R' or (kind=='C' and e.win in self.clients):
            if (kind=='C' and e.win == self.focus.active and self.focus.target
                    and self.panel.frame(e.win) != self.focus.target):
                self.focus.invalidate()
            self.schedule()

    def receive(self,fd=None,condition=0):
        try:
            if condition & (GLib.IO_ERR|GLib.IO_HUP):
                self.loop.quit()
                return False
            while True:
                kind,e = self.panel.next()
                if not kind:
                    return True
                if kind=='Q':
                    self.loop.quit()
                    return False
                self.handle(kind,e)
        except Exception:
            # Dropping the XCB connection also releases pending passive grabs.
            traceback.print_exc()
            self.loop.quit()
            return False

    def run(self):
        GLib.timeout_add(50,self.attach)
        try:
            super().run()
        finally:
            if self.hub:
                self.hub.close()
            if self.levels:
                self.levels.close()
            if self.island:
                self.island.close()
            if self.selection:
                self.selection.close()
            if self.crossings:
                self.crossings.close()
            if self.focus:
                self.focus.close()
            if self.volume:
                self.volume.close()
            if self.panel:
                self.panel.lib.panel_close()


if __name__=='__main__':
    Desktop().run()
