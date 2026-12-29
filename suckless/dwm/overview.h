/* See LICENSE file. One named source per client, one live tile per membership.
 * All X resources and the damage connection exist only during the overview. */
#include "overview_ui.h"
#include "overview_thumbnails.h"

static Monitor *overviewmon;
static struct {
	Card *selected, *pressed;
	unsigned long raised;
	int rebuild, slot, px, py;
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

static void
stopdrag(void)
{
	grid.pressed = NULL;
	if (grid.lift)
		XDestroyWindow(dpy, grid.lift);
	grid.lift = None;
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
	for (int i = 0; i < previews.count; i++) {
		Card *p = previews.cards + i;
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
	} else {
		b = parkedtile(m, b, n, index);
	}
	b.x += m->wx + area.x + gutter + gutter / 2;
	b.y += m->wy + area.y + gutter + gutter / 2;
	b.w = MAX(2, b.w - gutter);
	b.h = MAX(2, b.h - gutter);
	return b;
}

/* A drop normally keeps each card at the same index. When a shared
 * membership moves, only reuse the card whose old tag was removed. */
static Card *
previouscard(Client *c, int tag, int index)
{
	if (index < previews.count) {
		Card *p = &previews.cards[index];
		if (p->win && p->source->client == c->win && p->tag == tag)
			return p;
	}
	Card *removed = NULL;
	for (int i = 0; i < previews.count; i++) {
		Card *p = &previews.cards[i];
		if (!p->win || p->source->client != c->win)
			continue;
		if (p->tag == tag)
			return p;
		if (!removed && !(c->tags & (1U << p->tag)))
			removed = p;
	}
	return removed;
}

static void
buildcards(Window prefer, unsigned int slots)
{
	Monitor *m = overviewmon;
	int n = 0, count = 0, totals[TAGSLENGTH] = { 0 }, pos[TAGSLENGTH] = { 0 };
	stopdrag();
	grid.selected = NULL;
	grid.rebuild = 0;
	for (Client *c = m->clients; c; c = c->next) {
		n++;
		for (int j = 0; j < deck.count; j++)
			if (c->tags & (1U << j)) {
				count++;
				totals[j] += !c->isfloating;
			}
	}
	CardSet next = capturecards(m, n, count);
	Card *cards = next.cards;
	int i = 0, k = 0;
	for (Client *c = m->clients; c; c = c->next, i++) {
		for (int j = 0; j < deck.count; j++) {
			if (!(c->tags & (1U << j)))
				continue;
			Card *old = previouscard(c, j, k);
			Card *p = &cards[k++];
			p->source = &next.sources[i];
			p->tag = j;
			Box b = cardbounds(m, c, j, totals[j], pos[j]);
			pos[j] += !c->isfloating;
			p->box = b;
			/* Reuse the X window across drops, so Lumen can interpolate
			 * from its current position rather than replaying entry. */
			if (old) {
				p->win = old->win;
				old->win = None;
				if (b.x != old->box.x || b.y != old->box.y ||
				    b.w != old->box.w || b.h != old->box.h)
					XMoveResizeWindow(dpy, p->win, b.x, b.y, b.w, b.h);
			} else {
				p->win = overlay(b, "DwmOverviewCard", "dwm thumbnail");
			}
			paintthumbnail(p, old);
			publishmotion(p->win, m, DWM_CARD, 0, c->win, NULL);
		}
	}
	replacecards(next);
	paintdeck(m, slots);
	XMapRaised(dpy, overviewwin);
	/* Mirror the stacking order for pointer hits, including overlapping
	 * floats and monocle cards after several keyboard selections. */
	grid.raised = 0;
	for (int j = count - 1; j >= 0; j--) {
		XMapRaised(dpy, cards[j].win);
		cards[j].z = ++grid.raised;
	}
	for (int j = 0; j < count; j++)
		if (cards[j].source->floating) {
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
	closecards();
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
	for (int i = 0; i < previews.count; i++) {
		Card *p = &previews.cards[i];
		if ((!top || p->z > top->z) && inside(p->box, x, y))
			top = p;
	}
	return top;
}

static void
cyclecard(int reverse)
{
	if (!previews.count)
		return;
	int i = grid.selected ? grid.selected - previews.cards : (reverse ? 0 : -1);
	Card *p = previews.cards + ((i + previews.count + (reverse ? -1 : 1)) % previews.count);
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
		else if (invalidatethumbnail(&e->xconfigure))
			grid.rebuild = 1;
		break;
	case MapRequest:
	case ClientMessage:
		if (e->type == MapRequest || e->xclient.message_type == netatom[NetCurrentDesktop])
			clearoverview(-1, NULL);
		break;
	}
	return 0;
}

static int
overviewtick(void)
{
	long long now = overviewms();
	if (grid.rebuild)
		buildcards(grid.selected ? grid.selected->source->client : None, TAGMASK);
	int delay = refreshthumbnails(now);
	if (deck.next && now >= deck.next)
		moveframe(overviewmon, grid.slot, now);
	time_t wall = time(NULL);
	if (wall / 60 != deck.minute)
		refreshclock(overviewmon, wall);
	int timeout = (60 - wall % 60) * 1000;
	if (delay >= 0)
		timeout = MIN(timeout, delay);
	if (deck.next)
		timeout = MIN(timeout, deck.next - now);
	return MAX(0, timeout);
}
