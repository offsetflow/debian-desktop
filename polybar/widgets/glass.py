"""Small non-focusing X11 surfaces shared by the primary bar."""
import math
import warnings
import cairo
import gi
gi.require_version('Gtk','3.0')
gi.require_version('Gdk','3.0')
gi.require_version('PangoCairo','1.0')
from gi.repository import Gdk, Gtk, Pango, PangoCairo

from accent import blue as BLUE, ice as ICE
from layout import Box, popup_top

TEXT = (0.93,0.97,1,1)
SOFT = (0.73,0.81,0.9,1)


def rounded(cr, x, y, w, h, radius):
    r = max(0,min(radius,w/2,h/2))
    cr.new_sub_path()
    for i,(cx,cy) in enumerate([(x+w-r,y+r),(x+w-r,y+h-r),(x+r,y+h-r),(x+r,y+r)]):
        cr.arc(cx,cy,r,(i-1)*math.pi/2,i*math.pi/2)
    cr.close_path()


def text(cr, value, x, y, size, color=TEXT, width=None, bold=False, align='left', font='Noto Sans CJK SC'):
    layout = PangoCairo.create_layout(cr)
    f = Pango.FontDescription()
    f.set_family(font)
    f.set_absolute_size(size*Pango.SCALE)
    if bold:
        f.set_weight(Pango.Weight.BOLD)
    layout.set_font_description(f)
    layout.set_single_paragraph_mode(True)
    layout.set_text(str(value),-1)
    if width:
        layout.set_width(int(width*Pango.SCALE))
        layout.set_ellipsize(Pango.EllipsizeMode.END)
    _, rect = layout.get_pixel_extents()
    x -= rect.x + (rect.width/2 if align=='center' else rect.width if align=='right' else 0)
    cr.move_to(round(x),round(y-rect.y-rect.height/2))
    cr.set_source_rgba(*color)
    PangoCairo.show_layout(cr,layout)


def glass(cr,w,h,rad=15):
    rounded(cr,.5,.5,w-1,h-1,rad)
    bg = cairo.LinearGradient(0,0,w*.6,h)
    bg.add_color_stop_rgba(0,.16,.255,.345,.92)
    bg.add_color_stop_rgba(1,.065,.114,.19,.91)
    cr.set_source(bg)
    cr.fill_preserve()
    cr.set_line_width(1)
    cr.set_source_rgba(*ICE[:3], .43)
    cr.stroke()


def picture(cr, im, x, y, w, h, radius):
    cr.save()
    rounded(cr,x,y,w,h,radius)
    cr.clip()
    cr.set_source_rgba(.085,.133,.2,1)
    cr.paint()
    if im:
        cr.translate(x,y)
        cr.scale(w/im.get_width(),h/im.get_height())
        cr.set_source_surface(im)
        cr.paint()
    cr.restore()


def pointer():
    _, x, y = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()
    return x,y


class Surface(Gtk.Window):
    """Override-redirect windows never become dwm clients or acquire focus."""
    def __init__(self, name, passive=False):
        super().__init__(type=Gtk.WindowType.POPUP)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore',DeprecationWarning)
            self.set_wmclass('lumen-'+name.lower(), 'Lumen'+name)
        self.set_title('Lumen'+name)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_decorated(False)
        self.set_app_paintable(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
        self.set_visual(self.get_screen().get_rgba_visual())
        self.passive = passive
        self.scale = 1
        self.box = Box(0,0,0,0)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK|Gdk.EventMask.BUTTON_RELEASE_MASK|
                        Gdk.EventMask.POINTER_MOTION_MASK|Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect('draw',self.paint)

    def show_box(self, box):
        old,self.box = self.box,box
        if old[2:]!=box[2:]:
            self.set_default_size(box.w,box.h)
            self.resize(box.w,box.h)
        self.move(box.x,box.y)
        if not self.get_visible():
            # On a remap GTK may reuse the last mapped position even if a
            # different page moved the popup while it was visible. Set the
            # native geometry before mapping, not in a later animation frame.
            if self.get_realized():
                self.get_window().move_resize(*box)
            self.realize()
            if self.passive:
                self.get_window().input_shape_combine_region(cairo.Region(),0,0)
            self.show_all()
        self.queue_draw()

    def pop(self, panel, x, width, height):
        r = panel.bounds
        self.scale = panel.scale
        width, height = round(width*self.scale), round(height*self.scale)
        margin = round(10*self.scale)
        left = max(r.x+margin,min(r.x+r.w-width-margin,round(x-width*.43)))
        self.show_box(Box(left,popup_top(r.y,self.scale,r.h),width,height))

    def paint(self, _, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0,0,0,0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        cr.scale(self.scale, self.scale)
        self.render(cr,round(self.box.w/self.scale),round(self.box.h/self.scale))
        return True
