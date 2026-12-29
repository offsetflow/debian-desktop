/* Exercise the production layout code without an X server. */
#include <assert.h>
#include <stdio.h>
#include <string.h>

#define MIN(a,b) ((a) < (b) ? (a) : (b))
#define HEIGHT(c) ((c)->h + 2 * (c)->bw)
#define ISVISIBLE(c) ((c)->visible)

typedef struct Client Client;
typedef struct Monitor Monitor;
typedef struct { void (*arrange)(Monitor *); } Layout;
struct Client {
	int x, y, w, h, bw, visible, isfloating;
	Client *next;
};
struct Monitor {
	int wx, wy, ww, wh, scale, nmaster, sellt;
	float mfact;
	char ltsymbol[16];
	Client *clients;
	const Layout *lt[2];
};

static int gapsenabled = 1, smartgaps = 1, borderpx = 2;
static int currentgappih = 6, currentgappiv = 4, currentgappov = 8, currentgappoh = 10;
static int counts, resizes;
static void tile(Monitor *m);
static void magicgrid(Monitor *m);

static int
monitorpx(Monitor *m, int px)
{
	return m->scale * px;
}

static Client *
nexttiled(Client *c)
{
	while (c && (c->isfloating || !ISVISIBLE(c)))
		c = c->next;
	return c;
}

static int
numtiledvisible(Monitor *m)
{
	int n = 0;
	counts++;
	for (Client *c = nexttiled(m->clients); c; c = nexttiled(c->next))
		n++;
	return n;
}

static void
resize(Client *c, int x, int y, int w, int h, int interact)
{
	assert(!interact && ISVISIBLE(c) && !c->isfloating);
	c->x = x;
	c->y = y;
	c->w = w;
	c->h = h;
	resizes++;
}

#include "layouts.h"

static void
check(Client c, int x, int y, int w, int h, int bw)
{
	assert(c.x == x && c.y == y && c.bw == bw);
	assert(c.w == w - 2 * bw && c.h == h - 2 * bw);
}

int
main(void)
{
	const Layout layouts[] = { { tile }, { magicgrid }, { monocle } };
	Client c[64] = { 0 };
	Monitor m = { .wx = 100, .wy = 50, .ww = 1000, .wh = 700,
	              .scale = 1, .mfact = .55f, .nmaster = 1, .clients = c };
	for (int i = 0; i < 63; i++)
		c[i].next = &c[i+1];
	for (int j = 0; j < 3; j++) {
		m.lt[0] = &layouts[j];
		for (int n = 0; n <= 64; n++) {
			counts = resizes = 0;
			for (int i = 0; i < 64; i++)
				c[i].visible = i < n;
			layouts[j].arrange(&m);
			assert(counts <= 1 && resizes == n);
			if (n == 1)
				check(c[0], 100, 50, 1000, 700, 0);
			if (j == 1 && n == 2) {
				check(c[0], 108, 179, 489, 442, 2);
				check(c[1], 603, 179, 489, 442, 2);
			}
			if (j == 1 && n == 5) {
				check(c[0], 108, 60, 324, 338, 2);
				check(c[3], 273, 402, 324, 338, 2);
			}
			if (j == 0 && n == 4) {
				check(c[0], 108, 60, 537, 680, 2);
				check(c[1], 651, 60, 441, 224, 2);
				check(c[3], 651, 516, 441, 224, 2);
			}
		}
	}
	for (int i = 0; i < 64; i++)
		c[i].visible = i < 2;
	c[1].isfloating = 1;
	monocle(&m);
	assert(!strcmp(m.ltsymbol, "[2]"));
	check(c[0], 100, 50, 1000, 700, 0);
	c[1].isfloating = 0;
	m.scale = 2;
	magicgrid(&m);
	check(c[0], 116, 185, 478, 429, 4);
	gapsenabled = 0;
	magicgrid(&m);
	check(c[1], 600, 172, 500, 455, 4);
	m.nmaster = 0;
	tile(&m);
	check(c[1], 100, 400, 1000, 350, 4);

	Box area = { 10, 20, 1001, 699 };
	m.lt[0] = &layouts[1];
	Box card = parkedtile(&m, area, 5, 3);
	assert(card.x == 176 && card.y == 369 && card.w == 333 && card.h == 349);
	m.lt[0] = &layouts[0];
	m.nmaster = 2;
	card = parkedtile(&m, area, 5, 3);
	assert(card.x == 560 && card.y == 253 && card.w == 451 && card.h == 233);
	puts("PASS: monitor layouts, parked tiles, gaps and one count per layout");
	return 0;
}
