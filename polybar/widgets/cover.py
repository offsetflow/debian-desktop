"""Bounded album art loader. The generated fallback needs no network or files."""
import math
import os
from http.client import HTTPException
from pathlib import Path
import re
import stat
import threading
from urllib.parse import unquote, urlsplit
import urllib.request
import cairo
import gi
gi.require_version('GdkPixbuf','2.0')
from gi.repository import GdkPixbuf, GLib

MAX_IMAGE = 5*1024*1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


def read_art(uri):
    url = urlsplit(uri)
    if url.scheme == 'file' and url.netloc in ('','localhost'):
        path = Path(unquote(url.path)).resolve()
        if not (path.is_relative_to(Path.home()) or path.is_relative_to('/tmp') or
                path.is_relative_to('/run/user/'+str(os.getuid()))):
            return None
        entry = path.stat()
        if not stat.S_ISREG(entry.st_mode) or entry.st_uid!=os.getuid() or entry.st_size>MAX_IMAGE:
            return None
        with path.open('rb') as file:
            return file.read(MAX_IMAGE+1)
    # Only immutable artwork IDs from Spotify's image host are eligible. No
    # arbitrary URLs, redirects, query strings, cookies or explicit credentials.
    if re.fullmatch(r'https://i\.scdn\.co/image/[0-9a-fA-F]{32,64}',uri):
        with urllib.request.build_opener(NoRedirect).open(uri,timeout=2.5) as res:
            return res.read(MAX_IMAGE+1)
    return None


def load(uri, callback):
    def resize(loader,width,height):
        # A cropped square stays sharp for non-square cover art too.
        factor = min(224/min(width,height),640/max(width,height))
        loader.set_size(max(1,round(width*factor)),max(1,round(height*factor)))

    def worker():
        result = None
        try:
            data = read_art(uri)
            if data and len(data)<=MAX_IMAGE:
                fmt = 'png' if data.startswith(b'\x89PNG\r\n\x1a\n') else (
                    'jpeg' if data.startswith(b'\xff\xd8\xff') else None)
                if fmt:
                    loader = GdkPixbuf.PixbufLoader.new_with_type(fmt)
                    loader.connect('size-prepared',resize)
                    loader.write(data)
                    loader.close()
                    image = loader.get_pixbuf()
                    if image:
                        w,h = image.get_width(),image.get_height()
                        side = min(w,h)
                        result = image.new_subpixbuf((w-side)//2,(h-side)//2,side,side)
        except (OSError, GLib.Error, ValueError, RuntimeError, EOFError, HTTPException):
            pass
        GLib.idle_add(callback,uri,result)
    threading.Thread(target=worker,daemon=True,name='album-cover').start()


def landscape(cr, x, y, size, night=False):
    """The same inlet at dusk or under the northern lights."""
    cr.save()
    cr.translate(x,y)
    cr.scale(size/112,size/112)
    if night:
        northern_lights(cr)
        cr.restore()
        return
    sky = cairo.LinearGradient(0,0,0,112)
    for pos,r,g,b in [(0,.23,.24,.47),(.34,.79,.39,.51),(.56,1,.72,.48),(1,.25,.22,.4)]:
        sky.add_color_stop_rgb(pos,r,g,b)
    cr.set_source(sky)
    cr.paint()
    cr.arc(64,46,17,0,2*math.pi)
    cr.set_source_rgb(1,.95,.76)
    cr.fill()
    def ridge(color, points):
        cr.move_to(0,112)
        for point in points:
            cr.line_to(*point)
        cr.line_to(112,112)
        cr.close_path()
        cr.set_source_rgb(*color)
        cr.fill()
    ridge((.57,.29,.42),[(0,43),(14,49),(28,48),(49,63),(71,62),(91,50),(99,52),(112,42)])
    ridge((.31,.22,.36),[(0,38),(20,57),(30,55),(45,66),(68,68),(85,60),(112,48)])
    cr.move_to(0,68)
    cr.line_to(112,68)
    cr.line_to(112,107)
    cr.line_to(0,107)
    cr.close_path()
    cr.set_source(sky)
    cr.fill()
    cr.set_line_width(.75)
    cr.set_source_rgba(1,.85,.6,.9)
    for i in range(8):
        cr.move_to(48+i*1.5+math.cos(i*4)*3,70+i*3)
        cr.rel_line_to(26-i*1.8,0)
    cr.stroke()
    ridge((.125,.16,.29),[(0,53),(14,69),(50,80),(20,87),(55,103),(107,82),(82,75),(112,55)])
    ridge((.065,.11,.22),[(0,78),(22,94),(49,104),(60,107),(112,86)])
    cr.set_line_width(1.1)
    for a,b in [(21,28),(34,21),(41,33)]:
        cr.move_to(a,b)
        cr.rel_curve_to(2,-1,4,0,5,2)
        cr.rel_curve_to(1,-3,3,-4,5,-4)
    cr.stroke()
    cr.restore()


def northern_lights(cr):
    bg = cairo.LinearGradient(0,0,0,112)
    for stop in [(0,.04,.10,.26),(.45,.16,.43,.6),(.63,.45,.75,.78),(1,.08,.22,.38)]:
        bg.add_color_stop_rgb(*stop)
    cr.set_source(bg)
    cr.paint()
    green = cairo.LinearGradient(0,6,100,62)
    for stop in [(0,.21,.88,.77,0),(.52,.44,.96,.81,.75),(1,.69,.95,.85,.01)]:
        green.add_color_stop_rgba(*stop)
    cr.set_source(green)
    cr.move_to(0,47)
    cr.curve_to(19,3,47,64,112,0)
    cr.line_to(112,29)
    cr.curve_to(56,52,63,14,0,56)
    cr.fill()
    cr.set_source_rgb(.87,.98,1)
    for x,y,r in [(18,16,.9),(65,12,.65),(35,9,.45),(97,32,.9),(75,39,.4),(27,41,8)]:
        cr.new_sub_path()
        cr.arc(x,y,r,0,2*math.pi)
    cr.fill()
    for rgb,pts in [
        ((.23,.4,.55),[(0,52),(24,47),(46,59),(57,64),(79,38),(99,52),(112,45),(112,73),(0,73)]),
        ((.72,.85,.9),[(64,56),(79,38),(100,53),(84,47),(80,50),(76,46)]),
        ((.13,.26,.40),[(0,51),(22,64),(48,73),(67,68),(91,59),(112,66),(112,75),(0,75)]),
        ((.06,.16,.27),[(0,56),(21,71),(43,79),(17,86),(63,101),(112,87),(112,112),(0,112)]),
        ((.03,.11,.22),[(112,55),(94,70),(73,81),(112,93)])]:
        cr.move_to(*pts[0])
        for point in pts[1:]:
            cr.line_to(*point)
        cr.close_path()
        cr.set_source_rgb(*rgb)
        cr.fill()
    cr.set_line_width(.65)
    cr.set_source_rgba(.65,.90,1,.7)
    for x,y,w in [(48,78,21),(38,82,15),(53,85,17),(45,88,16),(56,92,13)]:
        cr.move_to(x,y)
        cr.rel_line_to(w,0)
    cr.stroke()
