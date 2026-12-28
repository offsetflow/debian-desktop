/* See LICENSE file. Static workspace chrome is drawn once per layout. */
#include <cairo-xlib.h>
#include <X11/extensions/shape.h>
#include <math.h>
#include <time.h>
#include <xcb/render.h>

typedef struct {
	int x, y, w, h;
} Box;

static struct {
	Box slots[TAGSLENGTH], device;
	int count, pad, footer, blurwidth, blurheight;
	double scale;
	unsigned long accent;
	Window frame;
	Pixmap bg, blur, tile;
	int fx, fy, fromx, fromy;
	long long start, next;
	time_t minute;
} deck;

static long long
overviewms(void)
{
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return (long long)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static int
workspacegrid(Monitor *m, int count)
{
	int gap = MAX(8, m->ww / 44), rows = (count + 2) / 3;
	/* The grid is a whole-screen surface. Size labels proportionally to the
	 * workspace so 4K doesn't get tiny text and an oversized bottom margin. */
	double scale = MAX(1., MIN(m->ww / 1440., m->wh / 840.));
	int caption = round(42 * scale), top = MAX(monitorpx(m, 60), m->wh / 8);
	int bottom = MAX(monitorpx(m, 40), m->wh / 12);
	int w = (m->ww * 92 / 100 - 2 * gap) / 3;
	int h = (m->wh - top - bottom - (rows - 1) * gap) / rows - caption;
	double ratio = MIN((double)w / m->ww, (double)h / m->wh);
	if (ratio <= 0 || ratio * m->ww < 60 || ratio * m->wh < 40)
		return 0;
	w = m->ww * ratio;
	h = m->wh * ratio;
	int extra = MAX(0, m->wh - top - bottom - rows * (h + caption) - (rows - 1) * gap);
	int rowgap = gap + extra / (2 * MAX(1, rows - 1));
	top += extra / 4;
	deck.scale = scale;
	deck.count = count;
	deck.pad = MIN(gap / 3, monitorpx(m, 9));
	deck.footer = bottom;
	deck.device = (Box){ (m->ww - 3 * w - 2 * gap) / 2, top / 2 - 16 * scale,
			     142 * scale, 32 * scale };
	for (int i = 0; i < count; i++)
		deck.slots[i] = (Box){ deck.device.x + (i % 3) * (w + gap),
				       top + (i / 3) * (h + caption + rowgap), w, h };
	return 1;
}

static void
ink(cairo_t *cr, unsigned long rgb, double alpha)
{
	cairo_set_source_rgba(cr, ((rgb >> 16) & 255) / 255., ((rgb >> 8) & 255) / 255.,
			      (rgb & 255) / 255., alpha);
}

static void
rounded(cairo_t *cr, Box b, double r)
{
	cairo_new_sub_path(cr);
	cairo_arc(cr, b.x + b.w - r, b.y + r, r, -M_PI / 2, 0);
	cairo_arc(cr, b.x + b.w - r, b.y + b.h - r, r, 0, M_PI / 2);
	cairo_arc(cr, b.x + r, b.y + b.h - r, r, M_PI / 2, M_PI);
	cairo_arc(cr, b.x + r, b.y + r, r, M_PI, 1.5 * M_PI);
	cairo_close_path(cr);
}

static void
caption(cairo_t *cr, double x, double y, double px, unsigned long rgb, const char *text)
{
	cairo_text_extents_t ext;
	cairo_set_font_size(cr, px);
	cairo_text_extents(cr, text, &ext);
	cairo_move_to(cr, x - ext.x_bearing - ext.width / 2, y - ext.y_bearing - ext.height / 2);
	ink(cr, rgb, 1);
	cairo_show_text(cr, text);
}

/* Read the wallpaper only, never the contents of a composited screen. A
 * checked picture pins the source even if feh replaces the pixmap mid-frame. */
static Picture
wallsource(void)
{
	unsigned char *raw = NULL;
	unsigned long n, tail;
	int format;
	Atom type;
	Pixmap wallpaper = None;
	if (XGetWindowProperty(dpy, root, XInternAtom(dpy, "_XROOTPMAP_ID", False), 0, 1, False,
			       XA_PIXMAP, &type, &format, &n, &tail, &raw) == Success &&
	    n == 1 && format == 32 && !tail)
		wallpaper = *(Pixmap *)raw;
	XFree(raw);
	if (!wallpaper || wallpaper == root)
		return None;
	Visual *v = DefaultVisual(dpy, screen);
	XRenderPictFormat *fmt = XRenderFindVisualFormat(dpy, v);
	xcb_connection_t *xc = XGetXCBConnection(dpy);
	/* An XID from a root property may be stale or name a window. Never
	 * sample a client or an unredirected root as a wallpaper. */
	xcb_get_window_attributes_reply_t *window = xcb_get_window_attributes_reply(
	    xc, xcb_get_window_attributes(xc, wallpaper), NULL);
	if (window) {
		free(window);
		return None;
	}
	Picture src = xcb_generate_id(xc);
	xcb_generic_error_t *error = xcb_request_check(
	    xc, xcb_render_create_picture_checked(xc, src, wallpaper, fmt->id, 0, NULL));
	if (error) {
		free(error);
		return None;
	}
	XRenderSetPictureFilter(dpy, src, FilterBilinear, NULL, 0);
	return src;
}

static Pixmap
miniwall(Monitor *m, Picture src, int w, int h)
{
	if (!src)
		return None;
	XRenderPictFormat *fmt = XRenderFindVisualFormat(dpy, DefaultVisual(dpy, screen));
	Pixmap out = XCreatePixmap(dpy, root, w, h, DefaultDepth(dpy, screen));
	Picture dst = XRenderCreatePicture(dpy, out, fmt, 0, NULL);
	XTransform scale = { { { XDoubleToFixed((double)m->mw / w), 0, XDoubleToFixed(m->mx) },
			       { 0, XDoubleToFixed((double)m->mh / h), XDoubleToFixed(m->my) },
			       { 0, 0, XDoubleToFixed(1) } } };
	XRenderSetPictureTransform(dpy, src, &scale);
	XRenderComposite(dpy, PictOpSrc, src, None, dst, 0, 0, 0, 0, 0, 0, w, h);
	XRenderFreePicture(dpy, dst);
	return out;
}

static void
paintwall(cairo_t *cr, Pixmap src, int w, int h, Box b, double alpha)
{
	if (!src)
		return;
	cairo_surface_t *s = cairo_xlib_surface_create(dpy, src, DefaultVisual(dpy, screen), w, h);
	cairo_save(cr);
	cairo_translate(cr, b.x, b.y);
	cairo_scale(cr, (double)b.w / w, (double)b.h / h);
	cairo_set_source_surface(cr, s, 0, 0);
	cairo_pattern_set_extend(cairo_get_source(cr), CAIRO_EXTEND_PAD);
	cairo_paint_with_alpha(cr, alpha);
	cairo_restore(cr);
	cairo_surface_destroy(s);
}

/* Retain only the background already used by X and two downscaled samples
 * for this layout. A tick or a drop never has to read the wallpaper again. */
static void
freedeck(void)
{
	if (deck.bg)
		XFreePixmap(dpy, deck.bg);
	if (deck.blur)
		XFreePixmap(dpy, deck.blur);
	if (deck.tile)
		XFreePixmap(dpy, deck.tile);
	deck.bg = deck.blur = deck.tile = None;
}

static cairo_t *
deckcontext(Monitor *m)
{
	cairo_surface_t *surface =
	    cairo_xlib_surface_create(dpy, deck.bg, DefaultVisual(dpy, screen), m->ww, m->wh);
	cairo_t *cr = cairo_create(surface);
	cairo_select_font_face(cr, "Noto Sans CJK SC", CAIRO_FONT_SLANT_NORMAL,
			       CAIRO_FONT_WEIGHT_NORMAL);
	cairo_surface_destroy(surface);
	return cr;
}

static void
paintbase(cairo_t *cr, Monitor *m)
{
	cairo_pattern_t *g = cairo_pattern_create_linear(0, 0, 0, m->wh);
	cairo_pattern_add_color_stop_rgb(g, 0, .032, .076, .16);
	cairo_pattern_add_color_stop_rgb(g, .44, .10, .21, .34);
	cairo_pattern_add_color_stop_rgb(g, 1, .015, .04, .095);
	cairo_set_source(cr, g);
	cairo_paint(cr);
	cairo_pattern_destroy(g);
	paintwall(cr, deck.blur, deck.blurwidth, deck.blurheight,
		  (Box){ 0, 0, m->ww, m->wh }, .33);
}

static double
clockscale(Monitor *m)
{
	return MIN(m->ww / 1450., (deck.slots[0].y / 2) / 36.);
}

static void
drawheader(cairo_t *cr, Monitor *m, time_t now)
{
	char text[32];
	deck.minute = now / 60;
	strftime(text, sizeof text, "%H:%M", localtime(&now));
	int cx = m->ww / 2, cy = deck.slots[0].y / 2;
	double s = clockscale(m);
	caption(cr, cx, cy, 43 * s, 0xf3faff, text);
	for (int side = -1; side <= 1; side += 2)
		for (int j = 0; j <= 20; j++) {
			double height = (j % 5 ? 8 : 18) * s;
			ink(cr, j ? 0xe6f2ff : deck.accent, .92 - .043 * j);
			cairo_rectangle(cr, cx + side * (82 + 8 * j) * s, cy - height / 2,
					j ? MAX(1, s) : 3 * s, height);
			cairo_fill(cr);
		}
	Box d = deck.device;
	rounded(cr, d, d.h / 2.);
	ink(cr, 0xcee8ff, .12);
	cairo_fill_preserve(cr);
	ink(cr, 0xffffff, .26);
	cairo_set_line_width(cr, 1);
	cairo_stroke(cr);
	char buf[96];
	snprintf(buf, sizeof buf, "屏幕 %d   %d × %d", m->num + 1, m->mw, m->mh);
	caption(cr, d.x + d.w / 2, d.y + d.h / 2, 13 * deck.scale, 0xe8f5ff, buf);
}

static void
refreshclock(Monitor *m, time_t now)
{
	/* Restore the pixels behind the digits before drawing the new minute.
	 * Clip the device label too on narrow displays where they can overlap. */
	int rx = (int)ceil(78 * clockscale(m)) + 1;
	int ry = (int)ceil(30 * clockscale(m)) + 1;
	Box b = { m->ww / 2 - rx, deck.slots[0].y / 2 - ry, 2 * rx, 2 * ry };
	cairo_t *cr = deckcontext(m);
	cairo_rectangle(cr, b.x, b.y, b.w, b.h);
	cairo_clip(cr);
	paintbase(cr, m);
	drawheader(cr, m, now);
	cairo_destroy(cr);
	XClearArea(dpy, overviewwin, b.x, b.y, b.w, b.h, False);
}

static void
drawslot(cairo_t *cr, Monitor *m, int i)
{
	Box b = deck.slots[i];
	int cx = b.x + b.w / 2, cy = b.y + b.h / 2;
	Client *first = NULL;
	int n = 0;
	for (Client *c = m->stack; c; c = c->snext)
		if (c->tags & (1U << i)) {
			if (!first)
				first = c;
			n++;
		}
	cairo_save(cr);
	rounded(cr, b, MIN(b.h / 6, monitorpx(m, 17)));
	ink(cr, 0x152840, .74);
	cairo_fill_preserve(cr);
	ink(cr, 0xd1efff, .36);
	cairo_set_line_width(cr, monitorpx(m, 2));
	cairo_stroke_preserve(cr);
	cairo_clip(cr);
	paintwall(cr, deck.tile, b.w, b.h, b, first ? .84 : .52);
	if (!first) {
		cairo_arc(cr, cx, cy, 19 * deck.scale, 0, 2 * M_PI);
		ink(cr, 0x071722, .52);
		cairo_fill_preserve(cr);
		ink(cr, 0xe1f5ff, .52);
		cairo_set_line_width(cr, 1);
		cairo_stroke(cr);
		caption(cr, cx, cy, 22 * deck.scale, 0xecf8ff, "+");
	}
	cairo_restore(cr);
	const char *name = "空闲";
	char buf[96], label[28] = "";
	if (first) {
		/* Bar labels start with a private-use icon then an ASCII name.
		 * Never feed arbitrary WM_CLASS bytes to Cairo as UTF-8. */
		const char *p = first->label;
		while (*p && (*p == ' ' || (unsigned char)*p >= 128))
			p++;
		size_t len = strcspn(p, " \t");
		if (len > 0 && len < sizeof label &&
		    strspn(p, "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz01234567"
			      "89._-") >= len)
			memcpy(label, p, len);
		name = label[0] ? label : "工作区";
	}
	snprintf(buf, sizeof buf, "%02d    %s", i + 1, name);
	if (n > 1)
		snprintf(buf + strlen(buf), sizeof buf - strlen(buf), "  +%d", n - 1);
	caption(cr, cx, b.y + b.h + 24 * deck.scale, MIN(16 * deck.scale, b.w / 18),
		(m->tagset[m->seltags] & (1U << i)) ? deck.accent : 0xe7f3ff, buf);
}

static void
paintdeck(Monitor *m, unsigned int slots)
{
	int w = m->ww, h = m->wh;
	int initial = !deck.bg;
	if (initial) {
		deck.bg = XCreatePixmap(dpy, root, w, h, DefaultDepth(dpy, screen));
		Picture src = wallsource();
		deck.blurwidth = 94;
		deck.blurheight = MAX(1, h * deck.blurwidth / w);
		deck.blur = miniwall(m, src, deck.blurwidth, deck.blurheight);
		deck.tile = miniwall(m, src, deck.slots[0].w, deck.slots[0].h);
		if (src)
			XRenderFreePicture(dpy, src);
	}
	cairo_t *cr = deckcontext(m);
	if (initial) {
		paintbase(cr, m);
		drawheader(cr, m, time(NULL));
		caption(cr, w / 2, h - deck.footer / 2, MIN(w / 48, 14 * deck.scale), 0xcad9ec,
			deck.count < TAGSLENGTH
			    ? "方向键  选择    ·    Enter  进入    ·    拖动换区    ·    空格  展开全部    "
			      "·    Esc  返回"
			    : "方向键  选择    ·    Enter  进入    ·    拖动换区    ·    Esc  返回");
	}
	for (int i = 0; i < deck.count; i++) {
		if (!initial && !(slots & (1U << i)))
			continue;
		Box b = deck.slots[i];
		int pad = monitorpx(m, 3);
		Box clip = { b.x - pad, b.y - pad, b.w + 2 * pad,
			     b.h + pad + (int)ceil(40 * deck.scale) };
		cairo_save(cr);
		if (!initial) {
			cairo_rectangle(cr, clip.x, clip.y, clip.w, clip.h);
			cairo_clip(cr);
			paintbase(cr, m);
		}
		drawslot(cr, m, i);
		cairo_restore(cr);
		if (!initial) {
			cairo_surface_flush(cairo_get_target(cr));
			XClearArea(dpy, overviewwin, clip.x, clip.y, clip.w, clip.h, False);
		}
	}
	cairo_destroy(cr);
	if (initial) {
		XSetWindowBackgroundPixmap(dpy, overviewwin, deck.bg);
		XClearWindow(dpy, overviewwin);
	}
}

/* Four illuminated corners share one transparent picture. Only its position
 * changes during travel. No screen captures and no full-canvas animation. */
static void
makeframe(Monitor *m)
{
	XVisualInfo v;
	if (!XMatchVisualInfo(dpy, screen, 32, TrueColor, &v))
		return;
	int pad = deck.pad, w = deck.slots[0].w + 4 * pad, h = deck.slots[0].h + 4 * pad;
	Colormap map = XCreateColormap(dpy, root, v.visual, AllocNone);
	XSetWindowAttributes a = { .override_redirect = True, .colormap = map, .border_pixel = 0 };
	deck.frame = XCreateWindow(dpy, root, m->wx, m->wy, w, h, 0, 32, InputOutput, v.visual,
				   CWOverrideRedirect | CWColormap | CWBorderPixel, &a);
	XFreeColormap(dpy, map);
	XClassHint hint = { "dwm-overview-frame", "DwmOverviewFrame" };
	XSetClassHint(dpy, deck.frame, &hint);
	XStoreName(dpy, deck.frame, "workspace focus");
	Pixmap pm = XCreatePixmap(dpy, root, w, h, 32);
	cairo_surface_t *s = cairo_xlib_surface_create(dpy, pm, v.visual, w, h);
	cairo_t *cr = cairo_create(s);
	cairo_set_operator(cr, CAIRO_OPERATOR_CLEAR);
	cairo_paint(cr);
	cairo_set_operator(cr, CAIRO_OPERATOR_OVER);
	cairo_set_line_cap(cr, CAIRO_LINE_CAP_ROUND);
	double r = MIN(h / 6, monitorpx(m, 17)), unit = monitorpx(m, 2);
	/* Keep a single moving window, but omit its transparent center from
	 * the compositor's old and new damage masks. Include the widest stroke. */
	int extent = (int)ceil(pad + r * 1.88 + 2 * unit) + 1;
	XRectangle corners[4];
	for (int j = 0; j < 4; j++) {
		corners[j] = (XRectangle){ (j & 1) ? w - extent : 0, (j & 2) ? h - extent : 0,
					   extent, extent };
		cairo_save(cr);
		cairo_translate(cr, (j & 1) ? w : 0, (j & 2) ? h : 0);
		cairo_scale(cr, (j & 1) ? -1 : 1, (j & 2) ? -1 : 1);
		cairo_move_to(cr, pad, pad + r * 1.88);
		cairo_arc(cr, pad + r, pad + r, r, M_PI, 1.5 * M_PI);
		cairo_line_to(cr, pad + r * 1.88, pad);
		for (int i = 4; i >= 1; i--) {
			ink(cr, deck.accent, i == 1 ? 1 : .08);
			cairo_set_line_width(cr, unit * i);
			cairo_stroke_preserve(cr);
		}
		cairo_new_path(cr);
		cairo_restore(cr);
	}
	cairo_destroy(cr);
	cairo_surface_destroy(s);
	int event, error;
	if (XShapeQueryExtension(dpy, &event, &error))
		XShapeCombineRectangles(dpy, deck.frame, ShapeBounding, 0, 0, corners, 4,
					ShapeSet, Unsorted);
	XSetWindowBackgroundPixmap(dpy, deck.frame, pm);
	XFreePixmap(dpy, pm);
}

static void
moveframe(Monitor *m, int slot, long long now)
{
	Box b = deck.slots[slot];
	double t = MIN(1., (now - deck.start) / 170.);
	double ease = 1 - (1 - t) * (1 - t) * (1 - t);
	deck.fx = deck.fromx + (int)round((b.x - 2 * deck.pad - deck.fromx) * ease);
	deck.fy = deck.fromy + (int)round((b.y - 2 * deck.pad - deck.fromy) * ease);
	if (deck.frame)
		XMoveWindow(dpy, deck.frame, m->wx + deck.fx, m->wy + deck.fy);
	deck.next = t < 1 ? now + 16 : 0;
}
