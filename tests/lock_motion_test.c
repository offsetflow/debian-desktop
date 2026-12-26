/* Rendering-only fixture. No X connection, password prompts or input. */
#include <assert.h>
#include <stdint.h>
#include "../lockscreen/motion.h"

enum { CENTER = 240, SIDE = CENTER * 2 };
static cairo_surface_t *surface;

static void render(enum lock_phase phase, double t) {
    cairo_t *cr = cairo_create(surface);
    cairo_set_operator(cr, CAIRO_OPERATOR_CLEAR);
    cairo_paint(cr);
    cairo_set_operator(cr, CAIRO_OPERATOR_OVER);
    lock_dial(cr, CENTER, CENTER, 51, phase, t);
    assert(cairo_status(cr) == CAIRO_STATUS_SUCCESS);
    cairo_destroy(cr);
    cairo_surface_flush(surface);
}

static unsigned alpha(int x, int y) {
    unsigned char *pixels = cairo_image_surface_get_data(surface);
    int row = (CENTER+y) * cairo_image_surface_get_stride(surface);
    return ((uint32_t *)(pixels+row))[CENTER+x] >> 24;
}

static int outer_edge(void) {
    for (int x = CENTER-1; x >= 0; --x)
        if (alpha(x,0) > 32)
            return x;
    return 0;
}

int main(void) {
    surface = cairo_image_surface_create(CAIRO_FORMAT_ARGB32,SIDE,SIDE);
    render(LOCK_ENTER,0);
    assert(!outer_edge());
    render(LOCK_ENTER,1);
    assert(outer_edge() >= 51 && outer_edge() < 54 && alpha(0,-21) > 200);
    render(LOCK_BUSY,.18);
    assert(alpha(46,14) > alpha(-46,-14));
    render(LOCK_BUSY,.54);
    assert(alpha(46,14) < alpha(-46,-14));
    render(LOCK_SUCCESS,.22);
    assert(alpha(-6,14) > 235 && outer_edge() < 60);
    render(LOCK_SUCCESS,.38);
    assert(alpha(-6,14) > 235 && alpha(0,-21) < 150);
    int first = outer_edge();
    render(LOCK_SUCCESS,.61);
    assert(first > 75 && outer_edge() > first+20);
    render(LOCK_SUCCESS,.70);
    assert(alpha(-6,14) > 235 && outer_edge() > 150);
    render(LOCK_SUCCESS,.92);
    assert(alpha(-6,14) < 90);
    render(LOCK_SUCCESS,1);
    assert(!outer_edge());
    cairo_surface_destroy(surface);
    return 0;
}
