"""Transient 230ms hover previews for the existing Polybar workspace labels."""
import time
from gi.repository import GLib

from bridge import CURRENT
from glass import Surface, glass, picture, pointer, rounded, text, SOFT, ICE
from layout import workspace_spans

HOVER_MS = 230


class Preview(Surface):
    def __init__(self, panel):
        super().__init__('Workspace')
        self.panel = panel
        self.views, self.names = [],[]
        self.current = self.pending = self.index = self.timer = self.check = None
        self.spans = {}
        self.images = []
        self.last_inside = 0
        self.connect('button-press-event',self.choose)

    def refresh(self, ids):
        names = self.panel.tags()
        desktop = self.panel.first(CURRENT)
        if desktop is None or len(names) != 9:
            self.dismiss()
            return
        idx,views = self.panel.workspaces(ids)
        if idx is None and self.panel.start <= desktop < self.panel.start+9:
            idx = desktop-self.panel.start
        if self.current != idx or self.names != names:
            self.dismiss()
            self.spans = {}
        self.current,self.names,self.views = idx,names,views
        if self.index is not None and set(views[self.index]) != self.shown:
            self.dismiss()

    def tag_at(self, x, y):
        bar = self.panel.bounds
        if not bar.contains(x,y) or y >= bar.y+bar.h-4*self.panel.scale:
            return None
        if not self.spans:
            mark = self.panel.underline()
            names = self.names
            if not names:
                return None
            if mark and self.current is not None:
                left, right = mark
                self.spans = workspace_spans(names,self.current,left,right,self.panel.scale)
            else:
                start = round(41*self.panel.scale)
                self.spans = workspace_spans(names,None,start,start,self.panel.scale)
        for idx, (left,right) in self.spans.items():
            if left <= x-bar.x < right and self.names[idx]:
                return idx
        return None

    def hover(self,x,y):
        idx = self.tag_at(x,y)
        if idx == self.index and self.get_visible():
            self.last_inside = time.monotonic()
            self.disarm()
            return
        if self.pending == idx:
            return
        self.disarm()
        if idx is not None:
            self.pending = idx
            self.timer = GLib.timeout_add(HOVER_MS,self.reveal)

    def disarm(self):
        if self.timer:
            GLib.source_remove(self.timer)
        self.pending = self.timer = None

    def dismiss(self):
        self.disarm()
        if self.check:
            GLib.source_remove(self.check)
            self.check = None
        self.hide()
        self.images = []
        self.index = None

    def reveal(self):
        # Reading a thumbnail can buffer a pending XCB button event. Drain it
        # even if no more bytes arrive on the connection after this timeout.
        if self.panel.drain:
            GLib.idle_add(self.panel.drain)
        idx = self.pending
        self.pending = self.timer = None
        self.spans = {}
        if idx is None or idx != self.tag_at(*pointer()):
            return False
        self.index = idx
        area = self.panel.area
        entries = self.views[idx]
        self.shown = set(entries)
        width = min(344,area.w-24)
        height = max(104,min(216,round((width-24)*area.h/area.w)))
        self.images = []
        for win, box in entries.items():
            # No root-window capture. One tiny redirected application pixmap
            # per visible item, discarded when the pointer leaves this popup.
            live = self.panel.frame(win)
            if not live or not (live.x+live.w <= 0 or area.contains(*live.center)):
                continue
            x = round((box.x-area.x)*(width-24)/area.w)
            y = round((box.y-area.y)*height/area.h)
            w = max(8,min(width-24,round(box.w*(width-24)/area.w)-2))
            h = max(6,min(height,round(box.h*height/area.h)-2))
            if len(entries)==1:
                # A newly moved client still has the old tile's aspect ratio
                # until dwm visits its tag. Fit that surface without stretching.
                scale = min((width-26)/live.w,(height-2)/live.h)
                w,h = max(1,round(live.w*scale)),max(1,round(live.h*scale))
                x,y = (width-26-w)//2,(height-2-h)//2
            img = self.panel.image(win,round(w*self.panel.scale),round(h*self.panel.scale))
            if img:
                self.images.append((img,13+x,45+y,w,h))
        left,right = self.spans[idx]
        self.pop(self.panel,self.panel.bounds.x+(left+right)//2,width,56+height)
        self.last_inside = time.monotonic()
        if not self.check:
            self.check = GLib.timeout_add(70,self.track)
        return False

    def track(self):
        x,y = pointer()
        left,right = self.spans.get(self.index,(-1,-1))
        if (self.box.contains(x,y) or
            left<=x-self.panel.bounds.x<right and self.panel.bounds.y<=y<=self.box.y):
            self.last_inside = time.monotonic()
        elif time.monotonic()-self.last_inside>.31 and self.pending is None:
            self.check = None
            self.dismiss()
            return False
        return True

    def choose(self, _, event):
        if event.button==1 and self.index is not None:
            self.panel.lib.panel_switch(self.panel.start+self.index)
        self.dismiss()
        return True

    def render(self,cr,w,h):
        if self.index is None:
            return
        glass(cr,w,h)
        label = self.names[self.index].split(' ',1)[-1].strip()
        rounded(cr,13,11,24,23,6)
        cr.set_source_rgba(.07,.5,1,.27)
        cr.fill()
        text(cr,self.index+1,25,22,13,ICE,bold=True,align='center')
        text(cr,label,46,22,14,width=w-145,bold=True)
        count = len(self.images)
        text(cr,f'{count} 个窗口' if count else '工作区',w-14,22,12,SOFT,align='right')
        cr.save()
        rounded(cr,12,44,w-24,h-56,8)
        cr.clip()
        cr.set_source_rgba(.06,.105,.17,.8)
        cr.paint()
        if self.images:
            for img,x,y,iw,ih in self.images:
                picture(cr,img,x,y,iw,ih,5)
                rounded(cr,x+.5,y+.5,iw-1,ih-1,5)
                cr.set_line_width(1)
                cr.set_source_rgba(.44,.71,1,.48)
                cr.stroke()
        else:
            text(cr,'暂时没有可预览的窗口',w/2,h/2+16,14,SOFT,align='center')
        cr.restore()
