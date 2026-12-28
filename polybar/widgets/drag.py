"""Lift a miniature, preview a slot, then commit one exact exchange."""
import math
from gi.repository import GLib
from bridge import CLIENTS, CURRENT
from glass import Surface, rounded, text, picture, BLUE, ICE
from layout import Box


class Lift(Surface):
    def __init__(self):
        super().__init__('Lift',passive=True)
        self.image = None

    def render(self,cr,w,h):
        picture(cr,self.image,2,2,w-4,h-4,9)
        rounded(cr,1.5,1.5,w-3,h-3,10)
        cr.set_source_rgba(*BLUE)
        cr.set_line_width(3)
        cr.stroke()


class Drop(Surface):
    def __init__(self):
        super().__init__('Drop',passive=True)
        self.label = ''

    def render(self,cr,w,h):
        rounded(cr,1,1,w-2,h-2,10)
        cr.set_source_rgba(*BLUE[:3], .22)
        cr.fill_preserve()
        cr.set_line_width(2)
        cr.set_source_rgba(*ICE[:3], .98)
        cr.stroke()
        if w < 140 or h < 62:
            return
        x,y = (w-118)//2, min(22,(h-36)//2)
        rounded(cr,x+.5,y+.5,118,36,10)
        cr.set_source_rgba(.045,.19,.34,.97)
        cr.fill_preserve()
        cr.set_line_width(1)
        cr.set_source_rgba(*ICE[:3], .9)
        cr.stroke()
        cr.set_source_rgba(*ICE)
        cr.set_line_width(1.7)
        cr.move_to(x+16,y+15)
        cr.rel_line_to(16,0)
        cr.rel_line_to(-4,-4)
        cr.move_to(x+32,y+21)
        cr.rel_line_to(-16,0)
        cr.rel_line_to(4,4)
        cr.stroke()
        text(cr,self.label,x+72,y+18,14,align='center',bold=True)


class Drag:
    def __init__(self, panel):
        self.p = panel
        self.lift, self.drop = Lift(), Drop()
        self.lift.scale = self.drop.scale = panel.scale
        self.source = self.target = self.watchdog = None
        self.frames = {}

    def begin(self, e, allowed):
        accepted = False
        try:
            if not allowed or not self.p.area.contains(e.x,e.y):
                return
            frames = self.p.visible(self.p.numbers(CLIENTS),tiled=True)
            order = sorted(frames, key=frames.get)
            if len(order)<2 or e.win not in order or not frames[e.win].contains(e.x,e.y):
                return
            self.first = (e.x,e.y)
            self.desktop = self.p.first(CURRENT)
            self.frames, self.order = frames, order
            self.source = e.win
            self.watchdog = GLib.timeout_add_seconds(20,self.expire)
            accepted = True
        finally:
            if not self.p.lib.panel_begin(accepted):
                self.cancel()

    def expire(self):
        self.watchdog = None
        self.cancel()
        return False

    def pos(self, x, y):
        return next((win for win,b in self.frames.items()
                     if win != self.source and b.contains(x,y)),None)

    def label(self, dest):
        box = self.frames[dest]
        rows = [w for w in self.order if self.frames[w].x == box.x]
        if len({frame.x for frame in self.frames.values()})>2:
            return f'换到第{self.order.index(dest)+1}格'
        side = ''
        if len(rows) < len(self.order):
            side = '左' if box.x == self.frames[self.order[0]].x else '右'
        i = rows.index(dest)
        if len(rows)==1:
            return '换到'+side+'侧'
        if len(rows)<=3:
            row = ['上','下'][i] if len(rows)==2 else ['上','中','下'][i]
            return '换到'+side+row+('' if side else '方')
        return f'换到第{self.order.index(dest)+1}格'

    def move(self,x,y):
        if not self.source:
            return
        a = self.p.area
        if not self.lift.image:
            if math.hypot(x-self.first[0],y-self.first[1]) < 7:
                return
            rect = self.frames[self.source]
            scale = min(.9, .30*a.w/rect.w, .30*a.h/rect.h, 380*self.p.scale/rect.w, 250*self.p.scale/rect.h)
            self.w,self.h = max(28,round(rect.w*scale)),max(22,round(rect.h*scale))
            self.lift.image = self.p.image(self.source,self.w,self.h)
            if not self.lift.image:
                self.cancel()
                return
        dest = self.pos(x,y)
        change = dest != self.target
        if change:
            self.target = dest
            if dest:
                self.drop.label = self.label(dest)
                self.drop.show_box(self.frames[dest])
            else:
                self.drop.hide()
        border = round(6*self.p.scale)
        w,h = self.w+border,self.h+border
        left = int(max(a.x,min(a.x+a.w-w,x-w*.63)))
        top = int(max(a.y,min(a.y+a.h-h,y-h*.42)))
        if not self.lift.get_visible():
            self.lift.show_box(Box(left,top,w,h))
        else:
            self.lift.move(left,top)
        if change:
            self.lift.get_window().raise_()

    def cancel(self):
        if not self.source:
            return
        self.p.lib.panel_end()
        if self.watchdog:
            GLib.source_remove(self.watchdog)
            self.watchdog = None
        self.drop.hide()
        self.lift.hide()
        self.lift.image = None
        self.source = self.target = None
        self.frames = {}

    def release(self,x,y):
        if not self.source:
            return
        source,dest = self.source,self.pos(x,y)
        try:
            commit = (dest and self.lift.image and self.desktop==self.p.first(CURRENT)
                      and self.frames==self.p.visible(self.p.numbers(CLIENTS),tiled=True))
        finally:
            self.cancel()
        if commit:
            self.p.swap(source,dest)
