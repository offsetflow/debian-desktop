"""An on-demand MPRIS transport attached to the spectrum, with no focus grab."""
import math
import time
from gi.repository import Gdk, Gio, GLib

import cover
from glass import Surface, glass, rounded, text, pointer, TEXT, SOFT, ICE
from spectrum import PLAYER, PATH, PREFIX

PROPS='org.freedesktop.DBus.Properties'


def stamp(seconds):
    minutes,second = divmod(max(0,int(seconds)),60)
    return f'{minutes}:{second:02}'


class Player(Surface):
    def __init__(self,panel,bus):
        super().__init__('Player')
        self.panel, self.bus = panel,bus
        self.name = self.art = self.pixbuf = self.timer = self.seek = None
        self.highlight = -1
        self.info = {}
        self.request = 0
        self.controls = (162,217,272)
        self.connect('button-press-event',self.press)
        self.connect('button-release-event',self.release)
        self.connect('motion-notify-event',self.motion)
        self.connect('leave-notify-event',self.leave)

    def show_player(self,name):
        x,_ = pointer()
        self.last_inside = time.monotonic()
        self.anchor = x
        self.pop(self.panel,x,min(350,self.panel.bounds.w-24),168)
        self.update(name)
        if not self.timer:
            self.timer = GLib.timeout_add(160,self.tick)

    def dismiss(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = None
        self.hide()
        self.request += 1
        self.name = self.art = self.pixbuf = self.seek = None
        self.info = {}
        self.highlight = -1

    def tick(self):
        x,y = pointer()
        if self.box.contains(x,y) or (abs(x-self.anchor)<60*self.scale and self.panel.bounds.y<=y<=self.box.y):
            self.last_inside = time.monotonic()
        elif self.seek is None and time.monotonic()-self.last_inside > .48:
            self.timer = None
            self.dismiss()
            return False
        if self.playing and self.length:
            self.queue_draw_area(0,round(130*self.scale),self.box.w,round(38*self.scale))
        return True

    def update(self,name):
        if not self.get_visible():
            return
        self.request += 1
        if self.name != name:
            self.name = name
            self.info = {}
            self.pixbuf = self.art = self.seek = None
            self.queue_draw()
        if name:
            self.bus.call(name,PATH,PROPS,'GetAll',GLib.Variant('(s)',(PLAYER,)),None,
                          Gio.DBusCallFlags.NO_AUTO_START,800,None,self.got_props,self.request)

    def got_props(self,bus,result,request):
        try:
            props = bus.call_finish(result).unpack()[0]
        except GLib.Error:
            props = {}
        if request != self.request or not self.get_visible():
            return
        if self.metadata.get('mpris:trackid') != props.get('Metadata',{}).get('mpris:trackid'):
            self.seek = None
        self.info = props
        self.at = time.monotonic()
        art = self.metadata.get('mpris:artUrl')
        if art != self.art:
            self.art = art
            self.pixbuf = None
            if isinstance(art,str) and len(art)<=2048:
                cover.load(art,self.got_art)
        self.queue_draw()

    def got_art(self,uri,pixbuf):
        if uri==self.art and self.get_visible():
            self.pixbuf = pixbuf
            self.queue_draw()
        return False

    @property
    def metadata(self):
        return self.info.get('Metadata',{})

    @property
    def length(self):
        return max(0,self.metadata.get('mpris:length',0))/1e6

    @property
    def playing(self):
        return self.info.get('PlaybackStatus')=='Playing'

    def position(self):
        if self.seek is not None:
            return self.seek
        pos = self.info.get('Position',0)/1e6
        if self.playing:
            pos += (time.monotonic()-self.at)*self.info.get('Rate',1)
        return max(0,min(self.length,pos))

    def enabled(self,i):
        cap = ('CanGoPrevious','CanPause' if self.playing else 'CanPlay','CanGoNext','CanSeek')[i]
        if not self.info.get('CanControl') or not self.info.get(cap):
            return False
        if i==3:
            track = self.metadata.get('mpris:trackid','')
            return bool(self.length and isinstance(track,str) and GLib.Variant.is_object_path(track)
                        and not track.endswith('/NoTrack'))
        return True

    def call(self,method,args=None):
        self.bus.call(self.name,PATH,PLAYER,method,args,None,
                      Gio.DBusCallFlags.NO_AUTO_START,1200,None,self.finished,self.name)

    def finished(self,bus,result,name):
        try:
            bus.call_finish(result)
        except GLib.Error:
            pass
        if name==self.name:
            self.update(name)

    def hit(self,e):
        mx,my = e.x/self.scale,e.y/self.scale
        if 131<=my<=164 and 45<=mx<=self.box.w/self.scale-45:
            return 3
        if 78<=my<=125:
            for i,x in enumerate(self.controls):
                if abs(x-mx)<=21:
                    return i
        return -1

    def seek_at(self,x):
        self.seek = self.length*min(1,max(0,(x-55*self.scale)/(self.box.w-110*self.scale)))
        self.queue_draw()

    def press(self,_,e):
        if e.button!=1:
            self.dismiss()
            return True
        i = self.hit(e)
        if i>=0 and self.enabled(i):
            if i==3:
                self.seek_at(e.x)
            else:
                self.call(('Previous','PlayPause','Next')[i])
        return True

    def release(self,_,e):
        if self.seek is not None and e.button==1:
            if self.enabled(3):
                self.seek_at(e.x)
                us = min(int(self.length*1e6)-1,int(self.seek*1e6))
                self.call('SetPosition',GLib.Variant('(ox)',(self.metadata['mpris:trackid'],us)))
            self.seek = None
        return True

    def motion(self,_,e):
        if self.seek is not None:
            self.seek_at(e.x)
        idx = self.hit(e)
        if self.highlight != idx:
            self.highlight = idx
            self.queue_draw()
        return True

    def leave(self,*_):
        self.highlight = -1
        self.queue_draw()
        return False

    def button(self,cr,i,x):
        enabled = self.enabled(i)
        hot = self.highlight==i and enabled
        cr.save()
        cr.translate(x,101)
        if i==1 or hot:
            cr.arc(0,0,20 if i==1 else 18,0,2*math.pi)
            if i==1:
                cr.set_source_rgba(*((.64,.85,1,1) if hot else (.85,.93,1,1 if enabled else .42)))
            else:
                cr.set_source_rgba(.29,.58,.94,.34)
            cr.fill()
        cr.set_source_rgba(*((.05,.19,.32,1) if i==1 else (*TEXT[:3],1 if enabled else .38)))
        if i==1 and self.playing:
            for dx in (-6,2):
                rounded(cr,dx,-7,4,14,1)
        else:
            if i==0:
                cr.scale(-1,1)
            cr.move_to(-5,-7)
            cr.line_to(6,0)
            cr.line_to(-5,7)
            cr.close_path()
            if i!=1:
                cr.rectangle(6,-7,2,14)
        cr.fill()
        cr.restore()

    def render(self,cr,w,h):
        glass(cr,w,h)
        cr.save()
        rounded(cr,16,16,109,109,10)
        cr.clip()
        if self.pixbuf:
            cr.translate(16,16)
            cr.scale(109/self.pixbuf.get_width(),109/self.pixbuf.get_height())
            Gdk.cairo_set_source_pixbuf(cr,self.pixbuf,0,0)
            cr.paint()
        else:
            cover.landscape(cr,16,16,109,night=not self.name or not self.art)
        cr.restore()
        name = self.name[len(PREFIX):].split('.')[0] if self.name else ''
        title = self.metadata.get('xesam:title') or name or '暂无音乐'
        artist = self.metadata.get('xesam:artist',[])
        if isinstance(artist,(tuple,list)):
            artist = ' / '.join(str(x) for x in artist)
        subtitle = ' · '.join(str(s) for s in [artist,self.metadata.get('xesam:album')] if s)
        text(cr,title,143,35,18,width=w-159,bold=True)
        text(cr,subtitle or name or '等待播放器开始播放',143,61,13,SOFT,width=w-159)
        for i,x in enumerate(self.controls):
            self.button(cr,i,x)
        pos = self.position()
        length = self.length
        text(cr,stamp(pos) if length else '--:--',14,147,11,SOFT,font='JetBrains Mono')
        text(cr,stamp(length) if length else '--:--',w-14,147,11,SOFT,align='right',font='JetBrains Mono')
        track = w-110
        rounded(cr,55,145,track,4,2)
        cr.set_source_rgba(.56,.72,.88,.25)
        cr.fill()
        if length:
            value = track*pos/length
            rounded(cr,55,145,value,4,2)
            cr.set_source_rgba(*ICE)
            cr.fill()
            if self.enabled(3):
                cr.arc(55+value,147,6 if self.highlight==3 else 4,0,2*math.pi)
                cr.set_source_rgba(*TEXT)
                cr.fill()
