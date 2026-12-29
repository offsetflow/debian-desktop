/* See LICENSE file. Each client owns one XComposite source. A separate
 * destination per tag lets a shared client appear in multiple workspaces. */
#include <X11/Xlib-xcb.h>
#include <xcb/composite.h>
#include <xcb/damage.h>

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
	int dirty, invalid, reused, floating;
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

typedef struct {
	Source *sources;
	Card *cards;
	int n, count;
} CardSet;

/* Keep the old set alive while rebuilding. A borrowed picture, subscription
 * or window is moved out of the previous set before that set is released. */
static CardSet previews;
static struct {
	xcb_connection_t *watch;
	int event, pending;
	long long refreshed;
} damage;

/* Let Xlib keep its native event queue. The independent DAMAGE socket wakes
 * poll only for modified clients. Disconnecting releases all subscriptions. */
static void
watchclients(void)
{
	/* unmanage() may have a buffered UngrabServer, especially when closing
	 * the last visible window. Release it before connecting another client. */
	if (damage.watch)
		return;
	XFlush(dpy);
	damage.watch = xcb_connect(DisplayString(dpy), NULL);
	const xcb_query_extension_reply_t *ext = xcb_get_extension_data(damage.watch, &xcb_damage_id);
	if (ext && ext->present) {
		damage.event = ext->first_event + XCB_DAMAGE_NOTIFY;
		xcb_damage_query_version_reply_t *v = xcb_damage_query_version_reply(
		    damage.watch, xcb_damage_query_version(damage.watch, 1, 1), NULL);
		if (v) {
			free(v);
			return;
		}
	}
	xcb_disconnect(damage.watch);
	damage.watch = NULL;
}

static int
thumbnailfd(void)
{
	return damage.watch ? xcb_get_file_descriptor(damage.watch) : -1;
}

static Source *
previoussource(Window client, int index)
{
	/* Moving across tags normally preserves the client list order. */
	if (index < previews.n && previews.sources[index].client == client)
		return &previews.sources[index];
	for (int i = 0; i < previews.n; i++)
		if (previews.sources[i].client == client)
			return &previews.sources[i];
	return NULL;
}

/* Queue every request before waiting for replies. The named pixmap remains
 * valid even if a client exits or resizes before the next frame. */
static void
requestthumbnails(xcb_connection_t *xc, Monitor *m, ThumbnailRequest *requests, Source *sources)
{
	XFlush(dpy);
	int i = 0;
	for (Client *c = m->clients; c; c = c->next, i++, requests++, sources++) {
		/* Moving a window preserves its named pixmap. A resize replaces
		 * it. Transfer the subscription together with any pending damage. */
		Source *old = previoussource(c->win, i);
		if (old && old->image && !old->invalid && (!damage.watch || old->damage) &&
		    old->width == c->w && old->height == c->h && old->border == c->bw) {
			*sources = *old;
			old->image = old->damage = None;
			damage.pending |= sources->dirty;
			continue;
		}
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
		if (damage.watch) {
			src->damage = xcb_generate_id(damage.watch);
			xcb_damage_create(damage.watch, src->damage, c->win,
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

static CardSet
capturecards(Monitor *m, int n, int count)
{
	watchclients();
	damage.pending = 0;
	CardSet next = { ecalloc(MAX(n, 1), sizeof(Source)),
	                 ecalloc(MAX(count, 1), sizeof(Card)), n, count };
	ThumbnailRequest *requests = ecalloc(MAX(n, 1), sizeof *requests);
	xcb_connection_t *xc = XGetXCBConnection(dpy);
	requestthumbnails(xc, m, requests, next.sources);
	int i = 0;
	for (Client *c = m->clients; c; c = c->next, i++) {
		Source *src = &next.sources[i];
		src->reused = src->image != None;
		src->floating = c->isfloating;
		if (!src->reused)
			namesource(xc, &requests[i], c, src);
	}
	free(requests);
	return next;
}

static void
paintthumbnail(Card *card, Card *old)
{
	Box b = card->box;
	if (old && b.w == old->box.w && b.h == old->box.h) {
		card->pixels = old->pixels;
		card->dst = old->dst;
		old->pixels = old->dst = None;
		if (card->source->reused)
			return;
	} else {
		card->pixels = XCreatePixmap(dpy, root, b.w, b.h, DefaultDepth(dpy, screen));
		card->dst = XRenderCreatePicture(dpy, card->pixels,
			XRenderFindVisualFormat(dpy, DefaultVisual(dpy, screen)), 0, NULL);
		XSetWindowBackgroundPixmap(dpy, card->win, card->pixels);
	}
	thumbnail(card);
}

static void
replacecards(CardSet next)
{
	Card *cards = previews.cards;
	Source *sources = previews.sources;
	for (int i = 0; i < previews.count; i++) {
		if (cards[i].win)
			XDestroyWindow(dpy, cards[i].win);
		if (cards[i].dst)
			XRenderFreePicture(dpy, cards[i].dst);
		if (cards[i].pixels)
			XFreePixmap(dpy, cards[i].pixels);
	}
	for (int i = 0; i < previews.n; i++) {
		if (sources[i].image)
			XRenderFreePicture(dpy, sources[i].image);
		if (damage.watch && sources[i].damage)
			xcb_damage_destroy(damage.watch, sources[i].damage);
	}
	free(cards);
	free(sources);
	previews = next;
	if (damage.watch)
		xcb_flush(damage.watch);
}

static void
closecards(void)
{
	replacecards((CardSet){ 0 });
	if (damage.watch)
		xcb_disconnect(damage.watch);
	memset(&damage, 0, sizeof damage);
}

static int
invalidatethumbnail(const XConfigureEvent *ev)
{
	for (int i = 0; i < previews.n; i++) {
		Source *s = &previews.sources[i];
		if (s->client == ev->window && s->image &&
		    (s->width != ev->width || s->height != ev->height || s->border != ev->border_width)) {
			s->invalid = 1;
			return 1;
		}
	}
	return 0;
}

/* NonEmpty damage stays latched until this frame is sampled. A busy terminal
 * therefore costs at most one scaled copy per card per frame, without polling
 * static windows. The clock is the only wakeup when everything is still. */
static int
refreshthumbnails(long long now)
{
	if (damage.watch) {
		xcb_generic_event_t *ev;
		while ((ev = xcb_poll_for_event(damage.watch))) {
			if ((ev->response_type & 127) == damage.event) {
				xcb_damage_notify_event_t *note = (void *)ev;
				for (int j = 0; j < previews.n; j++)
					if (previews.sources[j].damage == note->damage)
						previews.sources[j].dirty = damage.pending = 1;
			}
			free(ev);
		}
		if (xcb_connection_has_error(damage.watch)) {
			xcb_disconnect(damage.watch);
			damage.watch = NULL;
			for (int j = 0; j < previews.n; j++)
				previews.sources[j].damage = None;
		}
	}
	if (damage.pending && now - damage.refreshed >= 16) {
		for (int j = 0; j < previews.n; j++)
			if (damage.watch && previews.sources[j].dirty)
				xcb_damage_subtract(damage.watch, previews.sources[j].damage, None, None);
		if (damage.watch)
			xcb_flush(damage.watch);
		for (int i = 0; i < previews.count; i++)
			if (previews.cards[i].source->dirty)
				thumbnail(&previews.cards[i]);
		for (int j = 0; j < previews.n; j++)
			previews.sources[j].dirty = 0;
		damage.pending = 0;
		damage.refreshed = now;
	}
	return damage.pending ? (int)(damage.refreshed + 16 - now) : -1;
}
