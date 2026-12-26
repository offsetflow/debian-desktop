/* See LICENSE file for copyright and license details.
 * Keep the normal X event loop alive while the overview has the keyboard.
 * XRender takes one thumbnail per client on entry, including off-tag clients.
 */
#include <X11/Xlib-xcb.h>
#include <xcb/composite.h>

static Monitor *overviewmon;
static Client *highlight;
static Drw *overview4k;

/* Cache one narrow title strip per scale. Keep the normal bar's fonts intact. */
static Drw *
overviewcanvas(Monitor *m)
{
	if (!dwm_hidpi(m->mw, m->mh))
		return drw;
	if (!overview4k) {
		overview4k = drw_create(dpy, screen, root, m->mw, monitorpx(m, 32));
		if (!drw_fontset_create(overview4k, overviewfonts, LENGTH(overviewfonts))) {
			drw_free(overview4k);
			overview4k = NULL;
			return drw;
		}
	}
	unsigned int height = MAX(monitorpx(m, 32), (int)overview4k->fonts->h + monitorpx(m, 12));
	if (overview4k->w < (unsigned int)m->mw || overview4k->h < height)
		drw_resize(overview4k, m->mw, height);
	return overview4k;
}

typedef struct {
	xcb_pixmap_t image;
	xcb_void_cookie_t name;
	xcb_get_window_attributes_cookie_t attributes;
	xcb_get_geometry_cookie_t geometry;
} ThumbnailRequest;

/* Flush Xlib first, then pipeline the entire monitor on its shared connection.
 * Naming the redirected pixmap keeps off-tag and occluded windows intact. */
static void
requestthumbnails(xcb_connection_t *xc, Monitor *m, ThumbnailRequest *requests)
{
	XFlush(dpy);
	for (Client *c = m->clients; c; c = c->next, requests++) {
		if (c->w <= 0 || c->h <= 0)
			continue;
		xcb_pixmap_t image = xcb_generate_id(xc);
		if (image == (xcb_pixmap_t)-1)
			continue;
		requests->image = image;
		requests->name = xcb_composite_name_window_pixmap_checked(xc, c->win, image);
		requests->attributes = xcb_get_window_attributes(xc, c->win);
		requests->geometry = xcb_get_geometry(xc, c->win);
	}
	xcb_flush(xc);
}

static Pixmap
thumbnail(xcb_connection_t *xc, ThumbnailRequest *request, Client *c, int w, int h, int title)
{
	XRenderPictFormat *fmt;
	XRenderColor matte = {0x1515, 0x1b1b, 0x2929, 0xffff};
	Pixmap out = None;
	Picture src, dst;
	char label[320];

	/* Drain both replies even if the client vanished. They also fence the
	 * earlier checked name request so checking it needs no extra round trip. */
	xcb_get_window_attributes_reply_t *a =
		xcb_get_window_attributes_reply(xc, request->attributes, NULL);
	xcb_get_geometry_reply_t *g = xcb_get_geometry_reply(xc, request->geometry, NULL);
	xcb_generic_error_t *err = xcb_request_check(xc, request->name);
	if (err || !a || !g || a->map_state != XCB_MAP_STATE_VIEWABLE ||
	    a->visual != XVisualIDFromVisual(c->visual) || !g->width || !g->height)
		goto done;
	if (!(fmt = XRenderFindVisualFormat(dpy, c->visual)))
		goto done;

	out = XCreatePixmap(dpy, root, w, h, DefaultDepth(dpy, screen));
	src = XRenderCreatePicture(dpy, request->image, fmt, 0, NULL);
	dst = XRenderCreatePicture(dpy, out, XRenderFindVisualFormat(dpy,
		DefaultVisual(dpy, screen)), 0, NULL);
	XRenderFillRectangle(dpy, PictOpSrc, dst, &matte, 0, 0, w, h);
	XTransform scale = {{
		{ XDoubleToFixed((double)g->width / w), 0, XDoubleToFixed(g->border_width) },
		{ 0, XDoubleToFixed((double)g->height / (h - title)), XDoubleToFixed(g->border_width) },
		{ 0, 0, XDoubleToFixed(1) }
	}};
	XRenderSetPictureTransform(dpy, src, &scale);
	XRenderSetPictureFilter(dpy, src, FilterBilinear, NULL, 0);
	XRenderComposite(dpy, PictOpOver, src, None, dst, 0, 0, 0, 0, 0, title, w, h - title);
	XRenderFreePicture(dpy, src);
	XRenderFreePicture(dpy, dst);

	if (title) {
		Drw *canvas = overviewcanvas(c->mon);
		unsigned int i;
		for (i = 0; i < LENGTH(tags) && !(c->tags & (1U << i)); ++i);
		snprintf(label, sizeof label, "%u   %s", i + 1, c->name);
		drw_setscheme(canvas, scheme[SchemeOverview]);
		drw_text(canvas, 0, 0, w, title, monitorpx(c->mon, 14), label, 0);
		XSetForeground(dpy, canvas->gc, 0x8cc8ff);
		XFillRectangle(dpy, canvas->drawable, canvas->gc, 0, 0, monitorpx(c->mon, 4), title);
		XCopyArea(dpy, canvas->drawable, out, canvas->gc, 0, 0, w, title, 0, 0);
	}
done:
	if (!err)
		XFreePixmap(dpy, request->image);
	free(err);
	free(g);
	free(a);
	return out;
}

static void
sethighlight(Client *c, int selected)
{
	if (!c || !c->preview.win)
		return;
	publishmotion(c->preview.win, c->mon, DWM_CARD, selected ? DWM_SELECTED : 0,
		c->win, NULL);
	XSetWindowBorder(dpy, c->preview.win, selected ? 0x82c6ff : 0x374155);
	if (selected)
		XRaiseWindow(dpy, c->preview.win);
}

static void
selectcard(Client *c)
{
	if (!c || c == highlight || !c->preview.win)
		return;
	sethighlight(highlight, 0);
	highlight = c;
	sethighlight(c, 1);
}

static void
clearoverview(Monitor *m, Client *selected)
{
	XEvent ev;
	Client *c;

	XUngrabKeyboard(dpy, CurrentTime);
	XUngrabPointer(dpy, CurrentTime);
	overviewmon = NULL;
	highlight = NULL;
	/* Update destinations before the preview windows leave the X stack. */
	if (selected) {
		Arg arg = { .ui = selected->tags };
		selmon = m;
		overviewtransition = 1;
		if (!ISVISIBLE(selected))
			view(&arg);
		focus(selected);
		restack(m);
		overviewtransition = 0;
	}
	for (c = m->clients; c; c = c->next) {
		if (c->preview.win)
			XDestroyWindow(dpy, c->preview.win);
		c->preview.win = None;
	}
	if (overviewwin)
		XDestroyWindow(dpy, overviewwin);
	overviewwin = None;
	XSync(dpy, False);
	while (XCheckMaskEvent(dpy, EnterWindowMask, &ev));
}

/* Choose the largest non-overlapping landscape cells that fit this monitor.
 * Each image retains its own aspect ratio, including portrait terminals. */
static int
setpreviewwins(Monitor *m)
{
	XClassHint backdrop = {"dwm-overview", "DwmOverviewBackdrop"};
	XClassHint card = {"dwm-overview-card", "DwmOverviewCard"};
	XSetWindowAttributes attrs = { .override_redirect = True };
	int n = 0, cols = 1, rows, i = 0, best = 0, count = 0;
	int gap = MAX(16, MIN(36, m->ww / 44));
	int outer = MAX(26, m->wh / 15);
	int cellw, cellh;
	Client *c;

	for (c = m->clients; c; c = c->next)
		n++;
	if (!n)
		return 0;
	for (int k = 1; k <= n; k++) {
		int r = (n + k - 1) / k;
		int maxw = (m->ww - 2 * outer - (k - 1) * gap) / k;
		int maxh = (m->wh - 2 * outer - (r - 1) * gap) / r;
		int unit = MIN(maxw, maxh * 15 / 10);
		if (unit > best) {
			cols = k;
			best = unit;
		}
	}
	if (best < 44)
		return 0;
	rows = (n + cols - 1) / cols;
	cellw = MIN((m->ww - 2 * outer - (cols - 1) * gap) / cols, m->ww * 72 / 100);
	cellh = MIN((m->wh - 2 * outer - (rows - 1) * gap) / rows, m->wh * 74 / 100);

	int title = cellh > monitorpx(m, 78) ? (int)overviewcanvas(m)->h : 0;
	int maxw = cellw - 6, maxh = cellh - title - 6;
	xcb_connection_t *xc = XGetXCBConnection(dpy);
	if (!xc || maxw < 8 || maxh < 8)
		return 0;
	ThumbnailRequest *requests = ecalloc(n, sizeof *requests);
	requestthumbnails(xc, m, requests);
	for (c = m->clients; c; c = c->next, i++) {
		if (!requests[i].image)
			continue;
		int row = i / cols, rowcount = MIN(cols, n - row * cols);
		double ratio = MIN((double)maxw / c->w, (double)maxh / c->h);
		int w = MAX(2, (int)(c->w * ratio));
		int h = MAX(2, (int)(c->h * ratio)) + title;
		Pixmap pixmap = thumbnail(xc, &requests[i], c, w, h, title);
		if (!pixmap)
			continue;
		Preview *p = &c->preview;
		p->w = w;
		p->h = h;
		p->x = m->wx + (m->ww - rowcount * (cellw + gap) + gap) / 2
			+ (i % cols) * (cellw + gap) + (cellw - w - 4) / 2;
		p->y = m->wy + (m->wh - rows * (cellh + gap) + gap) / 2
			+ row * (cellh + gap) + (cellh - h - 4) / 2;
		p->win = XCreateSimpleWindow(dpy, root, p->x, p->y, w, h, 2, 0x374155, 0x151b29);
		XChangeWindowAttributes(dpy, p->win, CWOverrideRedirect, &attrs);
		XSetClassHint(dpy, p->win, &card);
		XStoreName(dpy, p->win, "dwm thumbnail");
		XSelectInput(dpy, p->win, ButtonPressMask|PointerMotionMask);
		XSetWindowBackgroundPixmap(dpy, p->win, pixmap);
		XFreePixmap(dpy, pixmap);
		publishmotion(p->win, m, DWM_CARD, 0, c->win, NULL);
		count++;
	}
	free(requests);
	if (!count)
		return 0;
	overviewwin = XCreateSimpleWindow(dpy, root, m->wx, m->wy, m->ww, m->wh,
		0, 0, 0x0b1323);
	XChangeWindowAttributes(dpy, overviewwin, CWOverrideRedirect, &attrs);
	XSetClassHint(dpy, overviewwin, &backdrop);
	XStoreName(dpy, overviewwin, "dwm overview");
	XSelectInput(dpy, overviewwin, ButtonPressMask|PointerMotionMask);
	publishmotion(overviewwin, m, DWM_SHADE, 0, None, NULL);
	XMapRaised(dpy, overviewwin);
	for (c = m->clients; c; c = c->next)
		if (c->preview.win)
			XMapRaised(dpy, c->preview.win);
	return count;
}

static void
previewallwin(const Arg *arg)
{
	Monitor *m = selmon;
	(void)arg;
	if (overviewmon || !m->clients || !setpreviewwins(m))
		return;
	if (XGrabKeyboard(dpy, root, False, GrabModeAsync, GrabModeAsync, CurrentTime) != GrabSuccess ||
	    XGrabPointer(dpy, root, False, MOUSEMASK, GrabModeAsync, GrabModeAsync,
	                 None, cursor[CurNormal]->cursor, CurrentTime) != GrabSuccess) {
		clearoverview(m, NULL);
		return;
	}
	overviewmon = m;
	selectcard(m->sel);
	if (!highlight)
		for (Client *c = m->clients; c && !highlight; c = c->next)
			selectcard(c);
}

static Client *
cardat(int x, int y)
{
	for (Client *c = overviewmon->clients; c; c = c->next) {
		Preview p = c->preview;
		int dx = c == highlight ? p.w / 50 : 0;
		int dy = c == highlight ? p.h / 50 : 0;
		if (p.win && x >= p.x - dx && x < p.x + p.w + 4 + dx &&
		    y >= p.y - dy && y < p.y + p.h + 4 + dy)
			return c;
	}
	return NULL;
}

static void
cyclecard(int reverse)
{
	Client *prev = NULL, *next = NULL;
	for (Client *c = overviewmon->clients; c; c = c->next) {
		if (!c->preview.win)
			continue;
		if (reverse && c == highlight && prev) {
			next = prev;
			break;
		}
		if (!reverse && prev == highlight) {
			next = c;
			break;
		}
		prev = c;
	}
	if (reverse && !next)
		next = prev;
	if (!next)
		for (next = overviewmon->clients; next && !next->preview.win; next = next->next);
	selectcard(next);
}

static int
overviewevent(XEvent *e)
{
	Monitor *m = overviewmon;
	if (!m)
		return 0;
	switch (e->type) {
	case KeyPress: {
		KeySym k = XLookupKeysym(&e->xkey, 0);
		if (k == XK_Escape)
			clearoverview(m, NULL);
		else if (k == XK_Return || k == XK_KP_Enter ||
		         (k == XK_a && CLEANMASK(e->xkey.state) == MODKEY))
			clearoverview(m, highlight);
		else if (k == XK_Tab || k == XK_Right || k == XK_Left || k == XK_Down || k == XK_Up)
			cyclecard(k == XK_Left || k == XK_Up || (e->xkey.state & ShiftMask));
		return 1;
	}
	case ButtonPress:
		if (e->xbutton.button == Button4 || e->xbutton.button == Button5)
			cyclecard(e->xbutton.button == Button4);
		else
			clearoverview(m, e->xbutton.button == Button1
				? cardat(e->xbutton.x_root, e->xbutton.y_root) : NULL);
		return 1;
	case MotionNotify:
		selectcard(cardat(e->xmotion.x_root, e->xmotion.y_root));
		return 1;
	case EnterNotify: case LeaveNotify: case FocusIn: case ButtonRelease:
		return 1;
	case DestroyNotify:
		if (wintoclient(e->xdestroywindow.window))
			clearoverview(m, NULL);
		break;
	case UnmapNotify:
		if (wintoclient(e->xunmap.window))
			clearoverview(m, NULL);
		break;
	case MapRequest: case ClientMessage: case ConfigureNotify:
		if (e->type == MapRequest ||
		    (e->type == ClientMessage && e->xclient.message_type == netatom[NetCurrentDesktop]) ||
		    (e->type == ConfigureNotify && e->xconfigure.window == root))
			clearoverview(m, NULL);
		break;
	}
	return 0;
}
