/* See LICENSE file for copyright and license details.
 * Publish facts to the compositor; dwm never sleeps or steps an animation.
 */
static Atom motionatom, closingatom;
static Client *interactive;
static int interaction;
static int overviewtransition;

static void
publishmotion(Window win, Monitor *m, int kind, int flags, Window source, unsigned long *cache)
{
	unsigned long data[DWM_WORDS] = {
		kind, flags, m->wx, m->wy, m->ww, m->wh, source
	};

	if (cache && memcmp(cache, data, sizeof data) == 0)
		return;
	if (cache)
		memcpy(cache, data, sizeof data);
	XChangeProperty(dpy, win, motionatom, XA_CARDINAL, 32, PropModeReplace,
		(const unsigned char *)data, DWM_WORDS);
}

static void
motionstate(Client *c)
{
	Monitor *m = c->mon;
	void (*layout)(Monitor *) = m->lt[m->sellt]->arrange;
	int flags = ISVISIBLE(c) ? 0 : DWM_HIDDEN;
	int kind;

	if (m->backward)
		flags |= DWM_BACKWARD;
	if (overviewtransition)
		flags |= DWM_QUIET;
	if (c->isfullscreen)
		kind = DWM_BYPASS;
	else if (c == interactive)
		kind = interaction;
	else if (c->isfloating || !layout)
		kind = DWM_FLOAT;
	else if (layout == magicgrid)
		kind = DWM_GRID;
	else if (layout == monocle)
		kind = DWM_MONOCLE;
	else
		kind = DWM_TILE;
	publishmotion(c->win, m, kind, flags, None, c->motion);

	/* Only publish the saved position when parked. Geometry is otherwise
	 * available from X and must not trigger property writes during a drag. */
	int parked = (flags & DWM_HIDDEN) != 0;
	unsigned long info[DWM_INFO_WORDS] = {
		monitortodesktop(m), c->tags, kind == DWM_TILE || kind == DWM_GRID,
		parked, parked ? c->x : 0, parked ? c->y : 0
	};
	if (memcmp(info, c->panelinfo, sizeof info)) {
		memcpy(c->panelinfo, info, sizeof info);
		XChangeProperty(dpy, c->win, clientinfoatom, XA_CARDINAL, 32,
			PropModeReplace, (unsigned char *)info, DWM_INFO_WORDS);
	}
}

static void
begininteraction(Client *c, int kind)
{
	interactive = c;
	interaction = kind;
	motionstate(c);
}

static void
endinteraction(Client *c)
{
	interactive = NULL;
	motionstate(c);
}

/* Compare the first visible tag, including the previous-tag shortcut. */
static void
tagdirection(Monitor *m, unsigned oldtags, unsigned newtags)
{
	m->backward = (newtags & -newtags) < (oldtags & -oldtags);
}
