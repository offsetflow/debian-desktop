/* Included in the pinned unlock_indicator.c, after its native drawing helpers.
 * Only our launcher opts in. The animator never consumes input or handles PAM. */
#pragma once
#include <pthread.h>
#include <stdatomic.h>
#include "motion.h"

static const double enter_seconds = .58, exit_seconds = .96;
static double entered;
static bool entering, animated;
static ev_timer enter_tick;

/* Bounded, independent of desktop pixel count. Store only public clock text
 * and placement, not key events, modifiers, or authentication messages. */
struct lock_head {
    Rect area;
    double scale, x, y;
    text_t clock, date, prompt;
};
static struct lock_head heads[8];
static int head_count;
static uint32_t frame_size[2];

static double lock_now(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}

static void fade_text(cairo_t *cr, text_t line, double alpha, double dy) {
    if (!line.show || alpha <= 0)
        return;
    line.color.alpha *= alpha;
    line.outline_color.alpha *= alpha;
    line.y += dy;
    draw_text(cr, line);
}

static void overlay(cairo_t *cr, const struct lock_head *h, enum lock_phase phase, double t) {
    if (phase == LOCK_ENTER) {
        double a = lock_ease(t/.74), b = lock_ease((t-.15)/.68);
        fade_text(cr,h->clock,a,9*(1-a));
        fade_text(cr,h->date,b,7*(1-b));
        fade_text(cr,h->prompt,lock_ease((t-.45)/.55),0);
    } else if (phase == LOCK_SUCCESS) {
        double a = 1-lock_ease(t/.42);
        fade_text(cr,h->clock,a,-9*(1-a));
        fade_text(cr,h->date,a,-7*(1-a));
    }
    lock_dial(cr,h->x,h->y,circle_radius,phase,t);
}

/* Redraw only the animated centre of each head. The actual lock window is
 * always opaque. In particular, do not sample the root window at any point. */
static void paint_heads(enum lock_phase phase, double t) {
    cairo_surface_t *target = cairo_xcb_surface_create(conn,win,vistype,
                                                       frame_size[0],frame_size[1]);
    cairo_t *dst = cairo_create(target);
    for (int i=0; i<head_count; i++) {
        const struct lock_head *h = &heads[i];
        const double z = h->scale;
        const double r = circle_radius * (phase == LOCK_BUSY ? 1.18 : 4.5);
        double half = r, top = h->y-r, bottom = h->y+r;
        if (phase != LOCK_BUSY) {
            half = fmax(half, h->clock.size * 2.6);
            top = fmin(top, h->clock.y - 1.4*h->clock.size);
            bottom = fmax(bottom, h->prompt.y + 4*h->prompt.size);
        }
        int x = fmax(h->area.x, floor((h->x-half)*z));
        int y = fmax(h->area.y, floor(top*z));
        int w = fmin(h->area.x+h->area.width, ceil((h->x+half)*z))-x;
        int height = fmin(h->area.y+h->area.height, ceil(bottom*z))-y;
        if (w<=0 || height<=0 || w>4096 || height>4096)
            continue;
        cairo_surface_t *tile = cairo_image_surface_create(CAIRO_FORMAT_ARGB32,w,height);
        cairo_t *cr = cairo_create(tile);
        cairo_set_source_rgb(cr,background.red,background.green,background.blue);
        cairo_paint(cr);
        if (img) {
            cairo_set_source_surface(cr,img,-x,-y);
            cairo_paint(cr);
        }
        cairo_translate(cr,-x,-y);
        cairo_scale(cr,z,z);
        overlay(cr,h,phase,t);
        if (cairo_status(cr) == CAIRO_STATUS_SUCCESS) {
            cairo_set_source_surface(dst,tile,x,y);
            cairo_rectangle(dst,x,y,w,height);
            cairo_fill(dst);
        }
        cairo_destroy(cr);
        cairo_surface_destroy(tile);
    }
    cairo_destroy(dst);
    cairo_surface_destroy(target);
    xcb_flush(conn);
}

/* A full redraw is authoritative, e.g. key feedback or a RandR change. */
static void draw_head(cairo_t *cr, DrawData *d, Rect area, double scale) {
    if (!animated) {
        draw_elements(cr,d);
        return;
    }
    /* RandR may update last_resolution before requesting a redraw. The dial
     * reads only this snapshot, refreshed after the previous worker joins. */
    if (!head_count)
        memcpy(frame_size,last_resolution,sizeof frame_size);
    struct lock_head *h = &heads[head_count++];
    *h = (struct lock_head){area,scale,d->indicator_x,d->indicator_y,
                            d->time_text,d->date_text,d->greeter_text};
    if (auth_state != STATE_AUTH_IDLE || unlock_state != STATE_STARTED)
        entering = false;
    if (entering) {
        overlay(cr,h,LOCK_ENTER,entered ? (lock_now()-entered)/enter_seconds : 0);
        return;
    }
    if (auth_state == STATE_AUTH_VERIFY) {
        draw_text(cr,h->clock);
        draw_text(cr,h->date);
        draw_text(cr,d->status_text);
        overlay(cr,h,LOCK_BUSY,0);
        return;
    }
    draw_elements(cr,d);
    cairo_save(cr);
    cairo_translate(cr,h->x,h->y);
    cairo_scale(cr,circle_radius/51,circle_radius/51);
    lock_glyph(cr,1);
    cairo_restore(cr);
}

void lumen_lock_init(void) {
    extern bool redraw_thread;
    const char *mode = getenv("DWM_LOCK_MOTION");
    animated = mode && !strcmp(mode,"1") && !redraw_thread && bg_type == NONE &&
               !bar_enabled && !slideshow_image_count && !blur_bg_img &&
               always_show_clock && unlock_indicator && show_indicator;
    entering = animated;
}

static void enter_frame(EV_P_ ev_timer *watcher, int events) {
    (void)events;
    double t = (lock_now()-entered)/enter_seconds;
    if (!entering || t >= 1) {
        ev_timer_stop(EV_A_ watcher);
        if (entering) {
            entering = false;
            redraw_screen();
        }
        return;
    }
    paint_heads(LOCK_ENTER,t);
}

void lumen_lock_enter(struct ev_loop *loop) {
    if (!entering || !head_count)
        return;
    entered = lock_now();
    ev_timer_init(&enter_tick,enter_frame,0.,1./60);
    ev_timer_start(loop,&enter_tick);
}

/* PAM may block the main loop. Draw only the small dial on a temporary worker.
 * Join it before reusing any rendering state. No worker during ordinary idle. */
static pthread_t spinner;
static atomic_bool spinning;
static void *spin_dial(void *unused) {
    (void)unused;
    double start = lock_now();
    while (atomic_load(&spinning)) {
        paint_heads(LOCK_BUSY,lock_now()-start);
        nanosleep(&(struct timespec){0, 30000000},NULL);
    }
    return NULL;
}

static void stop_dial(void) {
    if (atomic_exchange(&spinning,false))
        pthread_join(spinner,NULL);
}

static void start_dial(void) {
    if (animated && head_count && auth_state == STATE_AUTH_VERIFY) {
        atomic_store(&spinning,true);
        if (pthread_create(&spinner,NULL,spin_dial,NULL))
            atomic_store(&spinning,false);
    }
}

/* Called only after successful PAM cleanup. Keep the original grabs in place
 * until the caller performs its usual teardown. Skip late frames, never queue. */
void lumen_lock_success(void) {
    stop_dial();
    if (!animated || !head_count)
        return;
    double start = lock_now(), t = 0;
    while (t < 1) {
        paint_heads(LOCK_SUCCESS,t);
        double remaining = 1./60 - (lock_now()-start-t*exit_seconds);
        if (remaining > 0)
            nanosleep(&(struct timespec){0,(long)(remaining*1e9)},NULL);
        t = (lock_now()-start)/exit_seconds;
    }
}
