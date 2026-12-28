/* See LICENSE file. One named source per client, one live tile per membership.
 * All X resources and the damage connection exist only during the overview. */
#include <X11/Xlib-xcb.h>
#include <xcb/composite.h>
#include <xcb/damage.h>
#include "overview_ui.h"

typedef struct {
	xcb_pixmap_t image;
	xcb_void_cookie_t name;
	xcb_get_window_attributes_cookie_t attributes;
	xcb_get_geometry_cookie_t geometry;
} ThumbnailRequest;

typedef struct {
	Window client;
	Picture image;
	int width, height, border;
	xcb_damage_damage_t damage;
	int dirty, invalid;
} Source;

typedef struct {
	Box box;
	int tag;
	unsigned long z;
	Window win;
	Pixmap pixels;
	Picture dst;
	Source *source;
} Card;

static Monitor *overviewmon;
static struct {
	xcb_connection_t *watch;
	int event, pending, rebuild;
	long long refreshed;
	Source *sources;
	Card *cards, *selected, *pressed;
	unsigned long raised;
	int count, n, slot, px, py;
	Window lift;
} grid;

static Window
overlay(Box b, char *class, char *title)
{
	XSetWindowAttributes a = { .override_redirect = True, .background_pixel = 0x101d32 };
	XClassHint hint = { "dwm-overview", class };
	Window win = XCreateWindow(dpy, root, b.x, b.y, b.w, b.h, 0, CopyFromParent, InputOutput,
				   CopyFromParent, CWOverrideRedirect | CWBackPixel, &a);
	XSetClassHint(dpy, win, &hint);
	XStoreName(dpy, win, title);
	return win;
}

/* Queue every request before waiting for replies. The named pixmap remains
 * valid even if a client exits or resizes before the next frame. */
static void
requestthumbnails(xcb_connection_t *xc, Monitor *m, ThumbnailRequest *requests, Source *sources)
{
	XFlush(dpy);
	for (Client *c = m->clients; c; c = c->next, requests++, sources++) {
		/* Moving a window preserves its named pixmap. A resize replaces
		 * it. Transfer the subscription together with any pending damage. */
		for (int j = 0; j < grid.n; j++) {
			Source *old = &grid.sources[j];
			if (old->client != c->win || !old->image || old->invalid ||
			    (grid.watch && !old->damage) ||
			    old->width != c->w || old->height != c->h || old->border != c->bw)
				continue;
			*sources = *old;
			old->image = old->damage = None;
			grid.pending |= sources->dirty;
			break;
		}
		if (sources->image)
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

static void
namesource(xcb_connection_t *xc, ThumbnailRequest *request, Client *c, Source *src)
{
	src->client = c->win;
	if (!request->image)
		return;
	xcb_get_window_attributes_reply_t *a =
	    xcb_get_window_attributes_reply(xc, request->attributes, NULL);
	xcb_get_geometry_reply_t *g = xcb_get_geometry_reply(xc, request->geometry, NULL);
	xcb_generic_error_t *err = xcb_request_check(xc, request->name);
	XRenderPictFormat *fmt = XRenderFindVisualFormat(dpy, c->visual);
	if (!err && a && g && fmt && a->map_state == XCB_MAP_STATE_VIEWABLE &&
	    a->visual == XVisualIDFromVisual(c->visual) && g->width && g->height) {
		src->image = XRenderCreatePicture(dpy, request->image, fmt, 0, NULL);
		src->width = g->width;
		src->height = g->height;
		src->border = g->border_width;
		XRenderSetPictureFilter(dpy, src->image, FilterBilinear, NULL, 0);
		if (grid.watch) {
			src->damage = xcb_generate_id(grid.watch);
			xcb_damage_create(grid.watch, src->damage, c->win,
					  XCB_DAMAGE_REPORT_LEVEL_NON_EMPTY);
		}
	}
	if (!err)
		XFreePixmap(dpy, request->image);
	free(err);
	free(g);
	free(a);
}

static void
thumbnail(Card *card)
{
	Source *s = card->source;
	int w = card->box.w, h = card->box.h;
	XRenderColor matte = { 0x1515, 0x2222, 0x3737, 0xffff };
	XRenderFillRectangle(dpy, PictOpSrc, card->dst, &matte, 0, 0, w, h);
	if (s->image) {
		double ratio = MIN((double)w / s->width, (double)h / s->height);
		int width = MAX(1, (int)round(s->width * ratio));
		int height = MAX(1, (int)round(s->height * ratio));
		XTransform scale = { { { XDoubleToFixed((double)s->width / width), 0,
					 XDoubleToFixed(s->border) },
				       { 0, XDoubleToFixed((double)s->height / height),
					 XDoubleToFixed(s->border) },
				       { 0, 0, XDoubleToFixed(1) } } };
		XRenderSetPictureTransform(dpy, s->image, &scale);
		XRenderComposite(dpy, PictOpOver, s->image, None, card->dst, 0, 0, 0, 0,
				 (w - width) / 2, (h - height) / 2, width, height);
	}
	XClearWindow(dpy, card->win);
}

static void
stopdrag(void)
{
	grid.pressed = NULL;
	if (grid.lift)
		XDestroyWindow(dpy, grid.lift);
	grid.lift = None;
}

static void
freecards(Card *cards, int count, Source *sources, int n)
{
	for (int i = 0; i < count; i++) {
		if (cards[i].win)
			XDestroyWindow(dpy, cards[i].win);
		if (cards[i].dst)
			XRenderFreePicture(dpy, cards[i].dst);
		if (cards[i].pixels)
			XFreePixmap(dpy, cards[i].pixels);
	}
	for (int i = 0; i < n; i++) {
		if (sources[i].image)
			XRenderFreePicture(dpy, sources[i].image);
		if (grid.watch && sources[i].damage)
			xcb_damage_destroy(grid.watch, sources[i].damage);
	}
	free(cards);
	free(sources);
}

/* Let Xlib keep its native event queue. The independent DAMAGE socket wakes
 * poll only for modified clients. Disconnecting releases all subscriptions. */
static void
watchclients(void)
{
	/* unmanage() may have a buffered UngrabServer, especially when closing
	 * the last visible window. Release it before connecting another client. */
	if (grid.watch)
		return;
	XFlush(dpy);
	grid.watch = xcb_connect(DisplayString(dpy), NULL);
	const xcb_query_extension_reply_t *ext = xcb_get_extension_data(grid.watch, &xcb_damage_id);
	if (ext && ext->present) {
		grid.event = ext->first_event + XCB_DAMAGE_NOTIFY;
		xcb_damage_query_version_reply_t *v = xcb_damage_query_version_reply(
		    grid.watch, xcb_damage_query_version(grid.watch, 1, 1), NULL);
		if (v) {
			free(v);
			return;
		}
	}
	xcb_disconnect(grid.watch);
	grid.watch = NULL;
}

static void
selectcard(int slot, Card *card)
{
	Monitor *m = overviewmon;
	if (grid.slot != slot) {
		grid.slot = slot;
		deck.fromx = deck.fx;
		deck.fromy = deck.fy;
		deck.start = deck.next = overviewms();
	}
	if (card == grid.selected)
		return;
	if (grid.selected)
		publishmotion(grid.selected->win, m, DWM_CARD, 0, grid.selected->source->client,
			      NULL);
	grid.selected = card;
	if (card) {
		publishmotion(card->win, m, DWM_CARD, DWM_SELECTED, card->source->client, NULL);
		XRaiseWindow(dpy, card->win);
		card->z = ++grid.raised;
	}
}

static Card *
firstcard(int slot, Window prefer)
{
	Card *first = NULL;
	for (int i = 0; i < grid.count; i++) {
		Card *p = grid.cards + i;
		if (p->tag != slot)
			continue;
		if (p->source->client == prefer)
			return p;
		if (!first)
			first = p;
	}
	return first;
}

/* Visible windows and floating windows keep their actual arrangement. For
 * parked tiles reconstruct the layout: a shared client only has one live X
 * geometry, even when its other workspace has a different number of panes. */
static Box
cardbounds(Monitor *m, Client *c, int slot, int n, int index)
{
	Box area = deck.slots[slot];
	int gutter = MAX(2, deck.pad / 2);
	int w = area.w - 2 * gutter, h = area.h - 2 * gutter;
	Box b = { 0, 0, w, h };
	void (*layout)(Monitor *) = m->lt[m->sellt]->arrange;
	if (c->isfloating || !layout || m->tagset[m->seltags] == (1U << slot)) {
		b.w = MIN(w, WIDTH(c) * w / m->ww);
		b.h = MIN(h, HEIGHT(c) * h / m->wh);
		b.x = MAX(0, MIN(w - b.w, (c->x - m->wx) * w / m->ww));
		b.y = MAX(0, MIN(h - b.h, (c->y - m->wy) * h / m->wh));
	} else if (n > 1 && layout == tile) {
		int masters = MIN(n, m->nmaster);
		int left = index < masters;
		int split = n == masters ? w : masters ? (int)(w * m->mfact) : 0;
		int rows = left ? masters : n - masters;
		b.x = left ? 0 : split;
		b.w = left ? split : w - split;
		b.y = (left ? index : index - masters) * h / rows;
		b.h = h / rows;
	} else if (n > 1 && layout == magicgrid) {
		int cols = (int)ceil(sqrt(n)), rows = (n + cols - 1) / cols;
		int last = index / cols == rows - 1 ? cols * rows - n : 0;
		b.w = w / cols;
		b.h = n == 2 ? h * .65 : h / rows;
		b.x = (index % cols) * b.w + last * b.w / 2;
		b.y = n == 2 ? (h - b.h) / 2 : (index / cols) * b.h;
	}
	b.x += m->wx + area.x + gutter + gutter / 2;
	b.y += m->wy + area.y + gutter + gutter / 2;
	b.w = MAX(2, b.w - gutter);
	b.h = MAX(2, b.h - gutter);
	return b;
}

static void
buildcards(Window prefer, unsigned int slots)
{
	Monitor *m = overviewmon;
	int n = 0, count = 0, totals[TAGSLENGTH] = { 0 }, pos[TAGSLENGTH] = { 0 };
	stopdrag();
	grid.selected = NULL;
	grid.pending = grid.rebuild = 0;
	for (Client *c = m->clients; c; c = c->next) {
		n++;
		for (int j = 0; j < deck.count; j++)
			if (c->tags & (1U << j)) {
				count++;
				totals[j] += !c->isfloating;
			}
	}
	watchclients();
	Source *sources = ecalloc(MAX(n, 1), sizeof *sources);
	Card *cards = ecalloc(MAX(count, 1), sizeof *cards);
	ThumbnailRequest *requests = ecalloc(MAX(n, 1), sizeof *requests);
	xcb_connection_t *xc = XGetXCBConnection(dpy);
	requestthumbnails(xc, m, requests, sources);
	int i = 0, k = 0;
	for (Client *c = m->clients; c; c = c->next, i++) {
		int reused = sources[i].image != None;
		if (!reused)
			namesource(xc, &requests[i], c, &sources[i]);
		for (int j = 0; j < deck.count; j++) {
			if (!(c->tags & (1U << j)))
				continue;
			Card *p = &cards[k++];
			p->source = &sources[i];
			p->tag = j;
			Box b = cardbounds(m, c, j, totals[j], pos[j]);
			pos[j] += !c->isfloating;
			p->box = b;
			/* Reuse the X window across drops, so Lumen can interpolate
			 * from its current position rather than replaying entry. */
			Card *old = firstcard(j, c->win);
			if (!old || old->source->client != c->win) {
				old = NULL;
				for (int t = 0; t < grid.count; t++)
					if (grid.cards[t].win &&
					    grid.cards[t].source->client == c->win &&
					    !(c->tags & (1U << grid.cards[t].tag))) {
						old = &grid.cards[t];
						break;
					}
			}
			if (old && old->win) {
				p->win = old->win;
				old->win = None;
				if (b.x != old->box.x || b.y != old->box.y ||
				    b.w != old->box.w || b.h != old->box.h)
					XMoveResizeWindow(dpy, p->win, b.x, b.y, b.w, b.h);
				if (b.w == old->box.w && b.h == old->box.h) {
					p->pixels = old->pixels;
					p->dst = old->dst;
					old->pixels = old->dst = None;
				}
			} else {
				p->win = overlay(b, "DwmOverviewCard", "dwm thumbnail");
			}
			int repaint = !p->pixels || !reused;
			if (!p->pixels) {
				p->pixels = XCreatePixmap(dpy, root, b.w, b.h, DefaultDepth(dpy, screen));
				p->dst = XRenderCreatePicture(
				    dpy, p->pixels,
				    XRenderFindVisualFormat(dpy, DefaultVisual(dpy, screen)), 0, NULL);
				XSetWindowBackgroundPixmap(dpy, p->win, p->pixels);
			}
			if (repaint)
				thumbnail(p);
			publishmotion(p->win, m, DWM_CARD, 0, c->win, NULL);
		}
	}
	free(requests);
	freecards(grid.cards, grid.count, grid.sources, grid.n);
	if (grid.watch)
		xcb_flush(grid.watch);
	grid.cards = cards;
	grid.count = count;
	grid.sources = sources;
	grid.n = n;
	paintdeck(m, slots);
	XMapRaised(dpy, overviewwin);
	/* Mirror the stacking order for pointer hits, including overlapping
	 * floats and monocle cards after several keyboard selections. */
	grid.raised = 0;
	for (int j = count - 1; j >= 0; j--) {
		XMapRaised(dpy, cards[j].win);
		cards[j].z = ++grid.raised;
	}
	for (Client *c = m->clients; c; c = c->next)
		if (c->isfloating)
			for (int j = 0; j < count; j++)
				if (cards[j].source->client == c->win) {
					XRaiseWindow(dpy, cards[j].win);
					cards[j].z = ++grid.raised;
				}
	selectcard(grid.slot, firstcard(grid.slot, prefer));
	if (deck.frame)
		XMapRaised(dpy, deck.frame);
}

static void
clearoverview(int slot, Card *selected)
{
	Monitor *m = overviewmon;
	Client *c = selected ? wintoclient(selected->source->client) : NULL;
	XUngrabKeyboard(dpy, CurrentTime);
	XUngrabPointer(dpy, CurrentTime);
	stopdrag();
	if (slot >= 0) {
		Arg arg = { .ui = 1U << slot };
		overviewtransition = 1;
		if (selmon != m) {
			unfocus(selmon->sel, 1);
			selmon = m;
		}
		view(&arg);
		focus(c);
		restack(m);
		overviewtransition = 0;
	}
	freecards(grid.cards, grid.count, grid.sources, grid.n);
	if (grid.watch)
		xcb_disconnect(grid.watch);
	freedeck();
	if (deck.frame)
		XDestroyWindow(dpy, deck.frame);
	XDestroyWindow(dpy, overviewwin);
	overviewwin = None;
	overviewmon = NULL;
	memset(&grid, 0, sizeof grid);
	memset(&deck, 0, sizeof deck);
	XSync(dpy, False);
	XEvent ev;
	while (XCheckMaskEvent(dpy, EnterWindowMask, &ev))
		;
}

static void
openoverview(Monitor *m)
{
	unsigned int used = m->tagset[m->seltags];
	for (Client *c = m->clients; c; c = c->next)
		used |= c->tags;
	if (!workspacegrid(m, (used >> 6) ? TAGSLENGTH : MIN(6, TAGSLENGTH)))
		return;
	overviewmon = m;
	deck.accent = wallpaperaccent;
	grid.slot = monitortodesktop(m) % TAGSLENGTH;
	overviewwin =
	    overlay((Box){ m->wx, m->wy, m->ww, m->wh }, "DwmOverviewBackdrop", "dwm overview");
	publishmotion(overviewwin, m, DWM_SHADE, 0, None, NULL);
	if (XGrabKeyboard(dpy, root, False, GrabModeAsync, GrabModeAsync, CurrentTime) !=
		GrabSuccess ||
	    XGrabPointer(dpy, root, False, MOUSEMASK, GrabModeAsync, GrabModeAsync, None,
			 cursor[CurNormal]->cursor, CurrentTime) != GrabSuccess) {
		clearoverview(-1, NULL);
		return;
	}
	makeframe(m);
	moveframe(m, grid.slot, overviewms());
	buildcards(m->sel ? m->sel->win : None, TAGMASK);
}

static void
previewallwin(const Arg *arg)
{
	(void)arg;
	if (!overviewmon)
		openoverview(selmon);
}

static int
inside(Box b, int x, int y)
{
	return x >= b.x && x < b.x + b.w && y >= b.y && y < b.y + b.h;
}

static int
slotat(int x, int y)
{
	for (int i = 0; i < deck.count; i++) {
		Box b = deck.slots[i];
		b.h += (int)(39 * deck.scale);
		if (inside(b, x - overviewmon->wx, y - overviewmon->wy))
			return i;
	}
	return -1;
}

static Card *
cardat(int x, int y)
{
	Card *top = NULL;
	for (int i = 0; i < grid.count; i++) {
		Card *p = &grid.cards[i];
		if ((!top || p->z > top->z) && inside(p->box, x, y))
			top = p;
	}
	return top;
}

static void
cyclecard(int reverse)
{
	if (!grid.count)
		return;
	int i = grid.selected ? grid.selected - grid.cards : (reverse ? 0 : -1);
	Card *p = grid.cards + ((i + grid.count + (reverse ? -1 : 1)) % grid.count);
	selectcard(p->tag, p);
}

static void
dropcard(int slot)
{
	Card *p = grid.pressed;
	Client *c = p ? wintoclient(p->source->client) : NULL;
	stopdrag();
	if (!c)
		return;
	if (slot < 0 || slot == p->tag) {
		selectcard(p->tag, p);
		return;
	}
	/* Move only the dragged membership. A shared window keeps its other tags. */
	c->tags = (c->tags & ~(1U << p->tag)) | (1U << slot);
	overviewtransition = 1;
	if (selmon == overviewmon && (!selmon->sel || !ISVISIBLE(selmon->sel)))
		focus(NULL);
	arrange(overviewmon);
	setdesktopnames();
	overviewtransition = 0;
	selectcard(slot, NULL);
	buildcards(c->win, (1U << p->tag) | (1U << slot));
}

static void
hovercard(int x, int y)
{
	int slot = slotat(x, y);
	if (grid.pressed) {
		Card *p = grid.pressed;
		Box b = p->box;
		if (!grid.lift && abs(x - grid.px) + abs(y - grid.py) < monitorpx(overviewmon, 7))
			return;
		int dx = x - grid.px, dy = y - grid.py;
		if (!grid.lift) {
			grid.lift = overlay(b, "DwmOverviewLift", "move thumbnail");
			XSetWindowBackgroundPixmap(dpy, grid.lift, p->pixels);
			XMapRaised(dpy, grid.lift);
		}
		XMoveWindow(dpy, grid.lift, b.x + dx, b.y + dy);
		if (slot >= 0)
			selectcard(slot, NULL);
	} else if (slot >= 0) {
		Card *p = cardat(x, y);
		selectcard(slot, p ? p : firstcard(slot, None));
	}
}

static void
switchdeck(void)
{
	Monitor *next = overviewmon->next ? overviewmon->next : mons;
	if (next == overviewmon)
		return;
	clearoverview(-1, NULL);
	openoverview(next);
}

static void
expanddeck(void)
{
	Monitor *m = overviewmon;
	if (deck.count == TAGSLENGTH || !workspacegrid(m, TAGSLENGTH))
		return;
	if (deck.frame)
		XDestroyWindow(dpy, deck.frame);
	deck.frame = None;
	deck.start = 0;
	freedeck();
	makeframe(m);
	moveframe(m, grid.slot, overviewms());
	buildcards(grid.selected ? grid.selected->source->client : None, TAGMASK);
}

static int
overviewevent(XEvent *e)
{
	Monitor *m = overviewmon;
	if (!m)
		return 0;
	int x, y, slot;
	Card *p;
	switch (e->type) {
	case KeyPress: {
		KeySym k = XLookupKeysym(&e->xkey, 0);
		if (k == XK_l && CLEANMASK(e->xkey.state) == (MODKEY | ShiftMask)) {
			clearoverview(-1, NULL);
			return 0;
		} else if (k == XK_Escape && grid.lift) {
			p = grid.pressed;
			stopdrag();
			selectcard(p->tag, p);
		} else if (k == XK_Escape)
			clearoverview(-1, NULL);
		else if (grid.pressed)
			return 1;
		else if (k == XK_Return || k == XK_KP_Enter ||
			 (k == XK_a && CLEANMASK(e->xkey.state) == MODKEY))
			clearoverview(grid.slot, grid.selected);
		else if (k == XK_Tab)
			cyclecard(e->xkey.state & ShiftMask);
		else if (k == XK_space && !CLEANMASK(e->xkey.state))
			expanddeck();
		else if (k >= XK_1 && k <= XK_9 && k - XK_1 < TAGSLENGTH)
			clearoverview(k - XK_1, firstcard(k - XK_1, None));
		else if (k == XK_comma || k == XK_period)
			switchdeck();
		else if (k == XK_Right || k == XK_Left || k == XK_Up || k == XK_Down) {
			int delta = k == XK_Right ? 1 : k == XK_Left ? -1 : k == XK_Down ? 3 : -3;
			slot = (grid.slot + deck.count + delta) % deck.count;
			selectcard(slot, firstcard(slot, None));
		}
		return 1;
	}
	case ButtonPress:
		x = e->xbutton.x_root;
		y = e->xbutton.y_root;
		slot = slotat(x, y);
		p = cardat(x, y);
		if (grid.pressed)
			return 1;
		if (e->xbutton.button == Button4 || e->xbutton.button == Button5)
			cyclecard(e->xbutton.button == Button4);
		else if (e->xbutton.button == Button2) {
			/* Respect save prompts and never XKillClient a shared process. */
			Client *c = p ? wintoclient(p->source->client) : NULL;
			if (c)
				sendevent(c, wmatom[WMDelete]);
		} else if (e->xbutton.button != Button1)
			clearoverview(-1, NULL);
		else if (inside(deck.device, x - m->wx, y - m->wy))
			switchdeck();
		else if (p) {
			grid.px = x;
			grid.py = y;
			grid.pressed = p;
			selectcard(p->tag, p);
		} else
			clearoverview(slot, NULL);
		return 1;
	case ButtonRelease:
		if (e->xbutton.button == Button1 && grid.pressed) {
			slot = slotat(e->xbutton.x_root, e->xbutton.y_root);
			if (grid.lift)
				dropcard(slot);
			else
				clearoverview(grid.pressed->tag, grid.pressed);
		}
		return 1;
	case MotionNotify:
		hovercard(e->xmotion.x_root, e->xmotion.y_root);
		return 1;
	case EnterNotify:
	case LeaveNotify:
	case FocusIn:
		return 1;
	case MapNotify:
		if (e->xmap.override_redirect && wmclasscontains(e->xmap.window, "i3lock", ""))
			clearoverview(-1, NULL);
		break;
	case DestroyNotify:
	case UnmapNotify: {
		Window win = e->type == DestroyNotify ? e->xdestroywindow.window : e->xunmap.window;
		Client *c = wintoclient(win);
		if (c && c->mon == m)
			grid.rebuild = 1;
		break;
	}
	case ConfigureNotify:
		if (e->xconfigure.window == root)
			clearoverview(-1, NULL);
		else
			for (int j = 0; j < grid.n; j++) {
				Source *s = &grid.sources[j];
				if (s->client == e->xconfigure.window && s->image &&
				    (s->width != e->xconfigure.width ||
				     s->height != e->xconfigure.height ||
				     s->border != e->xconfigure.border_width))
					s->invalid = grid.rebuild = 1;
			}
		break;
	case MapRequest:
	case ClientMessage:
		if (e->type == MapRequest || e->xclient.message_type == netatom[NetCurrentDesktop])
			clearoverview(-1, NULL);
		break;
	}
	return 0;
}

/* NonEmpty damage stays latched until this frame is sampled. A busy terminal
 * therefore costs at most one scaled copy per card per frame, without polling
 * static windows. The clock is the only wakeup when everything is still. */
static int
overviewtick(void)
{
	long long now = overviewms();
	if (grid.rebuild)
		buildcards(grid.selected ? grid.selected->source->client : None, TAGMASK);
	if (grid.watch) {
		xcb_generic_event_t *ev;
		while ((ev = xcb_poll_for_event(grid.watch))) {
			if ((ev->response_type & 127) == grid.event) {
				xcb_damage_notify_event_t *note = (void *)ev;
				for (int j = 0; j < grid.n; j++)
					if (grid.sources[j].damage == note->damage)
						grid.sources[j].dirty = grid.pending = 1;
			}
			free(ev);
		}
		if (xcb_connection_has_error(grid.watch)) {
			xcb_disconnect(grid.watch);
			grid.watch = NULL;
			for (int j = 0; j < grid.n; j++)
				grid.sources[j].damage = None;
		}
	}
	if (grid.pending && now - grid.refreshed >= 16) {
		for (int j = 0; j < grid.n; j++)
			if (grid.watch && grid.sources[j].dirty)
				xcb_damage_subtract(grid.watch, grid.sources[j].damage, None, None);
		if (grid.watch)
			xcb_flush(grid.watch);
		for (int i = 0; i < grid.count; i++)
			if (grid.cards[i].source->dirty)
				thumbnail(&grid.cards[i]);
		for (int j = 0; j < grid.n; j++)
			grid.sources[j].dirty = 0;
		grid.pending = 0;
		grid.refreshed = now;
	}
	if (deck.next && now >= deck.next)
		moveframe(overviewmon, grid.slot, now);
	time_t wall = time(NULL);
	if (wall / 60 != deck.minute)
		refreshclock(overviewmon, wall);
	int timeout = (60 - wall % 60) * 1000;
	if (grid.pending)
		timeout = MIN(timeout, grid.refreshed + 16 - now);
	if (deck.next)
		timeout = MIN(timeout, deck.next - now);
	return MAX(0, timeout);
}
