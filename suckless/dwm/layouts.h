/* See LICENSE file. Work-area geometry shared by live windows and parked tiles. */
#include <math.h>

typedef struct {
	int x, y, w, h;
} Box;

typedef struct {
	int innerx, innery, outerx, outery;
} Gaps;

typedef struct {
	Box first;
	int cols, stepx, stepy, tail, tailx;
} GridPlan;

typedef struct {
	Box master, stack;
	int masters;
} Columns;

static Gaps
layoutgaps(Monitor *m, int n)
{
	if (!gapsenabled || (smartgaps && n == 1))
		return (Gaps){ 0 };
	return (Gaps){ n > 1 ? monitorpx(m, currentgappih) : 0,
	               n > 1 ? monitorpx(m, currentgappiv) : 0,
	               monitorpx(m, currentgappov), monitorpx(m, currentgappoh) };
}

static GridPlan
gridplan(Box area, int n, Gaps gap)
{
	int cols = (int)ceil(sqrt(n)), rows = (n + cols - 1) / cols;
	int tail = n % cols;
	Box first = area;
	if (n > 1) {
		first.x += gap.outerx;
		first.y += gap.outery;
		first.w = (area.w - 2 * gap.outerx - (cols - 1) * gap.innerx) / cols;
		first.h = (area.h - 2 * gap.outery - (rows - 1) * gap.innery) / rows;
		if (n == 2) {
			first.h *= .65;
			first.y = area.y + (area.h - first.h) / 2;
		}
	}
	int tailwidth = tail * first.w + (tail - 1) * gap.innerx;
	return (GridPlan){ first, cols, first.w + gap.innerx, first.h + gap.innery,
	                   n - tail, area.x + (area.w - tailwidth) / 2 };
}

static Box
gridcell(const GridPlan *plan, int index)
{
	Box cell = plan->first;
	if (index >= plan->tail)
		cell.x = plan->tailx;
	cell.x += index % plan->cols * plan->stepx;
	cell.y += index / plan->cols * plan->stepy;
	return cell;
}

static Columns
tilecolumns(Box area, int n, int nmaster, float factor, Gaps gap)
{
	int masters = MIN(n, nmaster);
	area.x += gap.outerx;
	area.y += gap.outery;
	area.w -= 2 * gap.outerx;
	area.h -= 2 * gap.outery;
	Columns result = { area, area, masters };
	if (masters < n) {
		int width = masters ? (int)((area.w - gap.innerx) * factor) : 0;
		result.master.w = width;
		result.stack.x += width + gap.innerx;
		result.stack.w -= width + gap.innerx;
	}
	return result;
}

/* A shared window has only one X geometry. Reconstruct its other memberships
 * with the destination's own count and let the overview add its own gutters. */
static Box
parkedtile(Monitor *m, Box area, int n, int index)
{
	void (*layout)(Monitor *) = m->lt[m->sellt]->arrange;
	if (n > 1 && layout == magicgrid) {
		GridPlan plan = gridplan(area, n, (Gaps){ 0 });
		/* Center previews on the packed cells, excluding the rounding
		 * remainder at the right edge of the miniature. */
		plan.tailx = area.x + (plan.cols - n % plan.cols) * plan.first.w / 2;
		return gridcell(&plan, index);
	}
	if (n > 1 && layout == tile) {
		Columns cols = tilecolumns(area, n, m->nmaster, m->mfact, (Gaps){ 0 });
		int left = index < cols.masters;
		int rows = left ? cols.masters : n - cols.masters;
		Box cell = left ? cols.master : cols.stack;
		cell.y += (left ? index : index - cols.masters) * cell.h / rows;
		cell.h /= rows;
		return cell;
	}
	return area;
}

/* nexttiled excludes floating and fullscreen clients. All remaining clients
 * share the same border width for this arrangement. Never recount per cell. */
static void
placetile(Client *c, Box cell, int bw)
{
	c->bw = bw;
	resize(c, cell.x, cell.y, cell.w - 2 * bw, cell.h - 2 * bw, 0);
}

static void
magicgrid(Monitor *m)
{
	int n = numtiledvisible(m);
	if (!n)
		return;
	int bw = n == 1 ? 0 : monitorpx(m, borderpx);
	Box area = { m->wx, m->wy, m->ww, m->wh };
	GridPlan plan = gridplan(area, n, layoutgaps(m, n));
	int i = 0;
	for (Client *c = nexttiled(m->clients); c; c = nexttiled(c->next))
		placetile(c, gridcell(&plan, i++), bw);
}

static void
monocle(Monitor *m)
{
	int visible = 0, tiled = 0;
	for (Client *c = m->clients; c; c = c->next)
		if (ISVISIBLE(c)) {
			visible++;
			tiled += !c->isfloating;
		}
	if (visible)
		snprintf(m->ltsymbol, sizeof m->ltsymbol, "[%d]", visible);
	int bw = tiled == 1 ? 0 : monitorpx(m, borderpx);
	Box area = { m->wx, m->wy, m->ww, m->wh };
	for (Client *c = nexttiled(m->clients); c; c = nexttiled(c->next))
		placetile(c, area, bw);
}

static void
tile(Monitor *m)
{
	int n = numtiledvisible(m);
	if (!n)
		return;
	int bw = n == 1 ? 0 : monitorpx(m, borderpx);
	Gaps gap = layoutgaps(m, n);
	Box area = { m->wx, m->wy, m->ww, m->wh };
	Columns cols = tilecolumns(area, n, m->nmaster, m->mfact, gap);
	int i = 0;
	for (Client *c = nexttiled(m->clients); c; c = nexttiled(c->next), i++) {
		int left = i < cols.masters;
		int remaining = (left ? cols.masters : n) - i;
		Box *column = left ? &cols.master : &cols.stack;
		Box cell = *column;
		cell.h = (cell.h - gap.innery * (remaining - 1)) / remaining;
		placetile(c, cell, bw);
		/* Respect any adjustment made by the client's size hints. */
		int step = HEIGHT(c) + gap.innery;
		column->y += step;
		column->h -= step;
	}
}
