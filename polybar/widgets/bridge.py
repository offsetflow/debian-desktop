"""The primary Polybar's private X connection. All coordinates are in X pixels."""
import ctypes as ct
import os
from pathlib import Path
import re
import struct
import subprocess

import cairo
import gi
gi.require_version('Gdk', '3.0')
from gi.repository import Gdk
from layout import Box

CLIENTS, CURRENT, VIEWPORT, NAMES, CLASS, WM_CHECK, WM_NAME = range(7)
CLIENT_INFO = 9
FLOAT_BARS, WM_PID = 11, 12
LIB = Path(os.getenv('DEBIAN_DESKTOP_PREFIX') or Path.home()/'.local') / 'lib/debian-desktop/libdetails.so'


class Event(ct.Structure):
    _fields_ = [('win',ct.c_uint32), ('x',ct.c_int), ('y',ct.c_int), ('state',ct.c_int)]


def keycode(keyval):
    keymap = Gdk.Keymap.get_for_display(Gdk.Display.get_default())
    ok, mappings = keymap.get_entries_for_keyval(keyval)
    return next((k.keycode for k in mappings if k.group == 0 and k.level == 0), 0) if ok else 0


def bar_id(monitor):
    query = subprocess.run(['xwininfo','-name','polybar-main_'+monitor], text=True,
                           capture_output=True, timeout=2, env={**os.environ,'LC_ALL':'C'})
    m = re.search(r'Window id:\s*(0x[\da-f]+)',query.stdout)
    return int(m[1],16) if m else 0


class PanelNotReady(RuntimeError):
    """The bar and dwm have not yet published matching monitor geometry."""


class Panel:
    def __init__(self, bar):
        self.bar = bar
        self.lib = ct.CDLL(str(LIB))
        for name in ['panel_ready','panel_close','panel_end','panel_swap','panel_switch']:
            getattr(self.lib, name).restype = None
        esc = keycode(Gdk.KEY_Escape)
        if not (esc and bar):
            raise RuntimeError('Missing primary bar or keyboard mapping')
        self.fd = self.lib.panel_open(bar, esc)
        try:
            if self.fd < 0:
                raise PanelNotReady('Cannot observe the primary panel')
            self.bind_monitor()
        except Exception:
            self.lib.panel_close()
            raise

    def bind_monitor(self):
        self.check = self.first(WM_CHECK)
        self.drain = None
        if not self.check or self.prop(WM_NAME,self.check).strip(b'\0') != b'dwm':
            raise PanelNotReady('Expected a dwm session')
        rect = self.frame(self.bar)
        if not rect:
            raise PanelNotReady('Primary panel disappeared')
        monitor = Gdk.Display.get_default().get_monitor_at_point(*rect.center)
        if not monitor:
            raise PanelNotReady('Missing monitor')
        geo = monitor.get_geometry()
        self.area = Box(rect.x,rect.y+rect.h,rect.w,geo.y+geo.height-rect.y-rect.h)
        self.bounds = rect
        self.scale = rect.h / 40 if rect.h in (40, 60) else 1
        points = self.numbers(VIEWPORT)
        # During a live bar replacement dwm can still report the previous
        # top inset. Select by monitor bounds, not an exact bar height.
        self.start = next((i for i in range(0,len(points)//2,9)
                           if points[2*i] == rect.x
                           and geo.y <= points[2*i+1] < geo.y + geo.height),None)
        if self.start is None or self.area.h < 200:
            raise PanelNotReady('Unrecognized dwm monitor geometry')

    def prop(self, key, win=0):
        size = 512 if win else 16384
        dest = ct.create_string_buffer(size)
        count = self.lib.panel_property(win,key,dest,size)
        return dest.raw[:count]

    def numbers(self, key, win=0):
        data = self.prop(key, win)
        return list(struct.unpack('='+str(len(data)//4)+'I',data)) if len(data)%4 == 0 else []

    def first(self, key):
        values = self.numbers(key)
        return values[0] if values else None

    def tags(self):
        labels = self.prop(NAMES).decode('utf-8','replace').split('\0')
        return [s.strip(' \u200b') for s in labels[self.start:self.start+9]]

    def wm_class(self, win):
        return self.prop(CLASS,win).rstrip(b'\0').split(b'\0')[-1].decode('utf-8','replace').lower()

    def frame(self, win):
        arr = (ct.c_int*5)()
        return Box(*arr[:4]) if self.lib.panel_frame(win,arr) else None

    def clients(self, ids, tiled=False):
        """Read tag ownership even for clients that dwm has moved off-screen."""
        for wid in ids:
            raw = self.prop(CLIENT_INFO,wid)
            if len(raw) != 24:
                continue
            desktop,tags,movable,hidden,x,y = struct.unpack('=IIIIii',raw)
            if not self.start <= desktop < self.start+9:
                continue
            if tiled and (hidden or not movable):
                continue
            box = self.frame(wid)
            if not box:
                continue
            if hidden:
                box = Box(x,y,box.w,box.h)
            elif not self.area.contains(*box.center):
                continue
            yield wid,box,desktop-self.start,tags,hidden

    def visible(self, ids, tiled=False):
        return {wid:box for wid,box,_,_,hidden in self.clients(ids,tiled) if not hidden}

    def workspaces(self,ids):
        views = [{} for _ in range(9)]
        current = None
        for wid,box,current,tags,_ in self.clients(ids):
            for tag,view in enumerate(views):
                if tags & (1 << tag):
                    view[wid] = box
        return current,views

    def underline(self):
        span = (ct.c_int*2)()
        if self.lib.panel_underline(self.bounds.w//2,self.bounds.h-round(4*self.scale)-1,span):
            return tuple(span)
        return None

    def image(self, wid, width, height):
        buf = bytearray(width*height*4)
        raw = (ct.c_ubyte * len(buf)).from_buffer(buf)
        if self.lib.panel_image(wid,width,height,raw):
            return cairo.ImageSurface.create_for_data(buf,cairo.FORMAT_RGB24,width,height)

    def swap(self, source, target):
        if self.check == self.first(WM_CHECK):
            self.lib.panel_swap(source, target)

    def next(self):
        event = Event()
        kind = self.lib.panel_next(ct.byref(event))
        return chr(kind) if kind else '', event
