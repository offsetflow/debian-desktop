/* Cairo-only drawing. Progress is a fraction of a transition, never input data. */
#pragma once
#include <cairo.h>
#include <math.h>

enum lock_phase { LOCK_ENTER, LOCK_BUSY, LOCK_SUCCESS };

static double lock_ease(double t) {
    t = fmax(0, fmin(1, t));
    return t * t * (3 - 2 * t);
}

static void lock_glyph(cairo_t *cr, double alpha) {
    cairo_set_line_cap(cr, CAIRO_LINE_CAP_ROUND);
    cairo_set_line_join(cr, CAIRO_LINE_JOIN_ROUND);
    cairo_set_line_width(cr, 3.4);
    cairo_set_source_rgba(cr, .89, .97, 1, alpha);
    cairo_move_to(cr, -11, -4);
    cairo_line_to(cr, -11, -10);
    cairo_arc(cr, 0, -10, 11, M_PI, 2*M_PI);
    cairo_line_to(cr, 11, -4);
    cairo_new_sub_path(cr);
    cairo_arc(cr, 11, 2, 6, -M_PI/2, 0);
    cairo_arc(cr, 11, 15, 6, 0, M_PI/2);
    cairo_arc(cr, -11, 15, 6, M_PI/2, M_PI);
    cairo_arc(cr, -11, 2, 6, M_PI, 1.5*M_PI);
    cairo_close_path(cr);
    cairo_move_to(cr, 0, 6);
    cairo_line_to(cr, 0, 12);
    cairo_stroke(cr);
}

static void lock_wave(cairo_t *cr, double t, double distance, double alpha) {
    if (t <= 0 || t >= 1)
        return;
    double r = 51 + distance * (1 - pow(1-t, 2));
    alpha *= lock_ease(t/.12) * (1 - lock_ease(t));
    cairo_pattern_t *glow = cairo_pattern_create_radial(0,0,r-16, 0,0,r+12);
    cairo_pattern_add_color_stop_rgba(glow, 0, .22,.81,1,0);
    cairo_pattern_add_color_stop_rgba(glow, .57, .39,.88,1,.32*alpha);
    cairo_pattern_add_color_stop_rgba(glow, 1, .22,.81,1,0);
    cairo_set_source(cr, glow);
    cairo_arc(cr, 0,0,r+12, 0,2*M_PI);
    /* The glow is transparent inside the band. Exclude the centre so a
     * growing wave never shades the entire disc on either monitor. */
    cairo_new_sub_path(cr);
    cairo_arc_negative(cr, 0,0,r-16, 2*M_PI,0);
    cairo_fill(cr);
    cairo_pattern_destroy(glow);
    cairo_set_source_rgba(cr, .56,.97,1,alpha);
    cairo_set_line_width(cr, 2.6);
    cairo_arc(cr, 0,0,r, 0,2*M_PI);
    cairo_stroke(cr);
}

/* The normal ring and key feedback remain native to i3lock. */
static void lock_dial(cairo_t *cr, double x, double y, double radius,
                      enum lock_phase phase, double t) {
    cairo_save(cr);
    cairo_translate(cr,x,y);
    cairo_scale(cr,radius/51,radius/51);
    double alpha = 1;
    if (phase == LOCK_ENTER) {
        alpha = lock_ease((t-.32)/.48);
    } else if (phase == LOCK_SUCCESS) {
        /* Finish the check first, then stagger two waves. Hold the complete
         * check at full opacity for 480ms before the final fade. */
        lock_wave(cr, (t-.25)/.75, 151, .96);
        lock_wave(cr, (t-.41)/.59, 99, .76);
        alpha = 1 - lock_ease((t-.70)/.30);
        double pulse = .94 + .13*lock_ease(t/.18) - .07*lock_ease((t-.18)/.18);
        cairo_scale(cr,pulse,pulse);
    } else {
        double shrink = 1 - .06*lock_ease(t/.18);
        cairo_scale(cr,shrink,shrink);
    }
    cairo_arc(cr,0,0,51,0,2*M_PI);
    cairo_set_source_rgba(cr,.035,.17,.26,.48*alpha);
    cairo_fill_preserve(cr);
    cairo_set_line_width(cr,3);
    cairo_set_source_rgba(cr,.43,.87,1,alpha*(phase == LOCK_BUSY ? .55 : .94));
    cairo_stroke(cr);
    if (phase == LOCK_SUCCESS) {
        double progress = lock_ease(t/.20);
        if (progress > 0) {
            cairo_set_line_cap(cr,CAIRO_LINE_CAP_ROUND);
            cairo_set_line_join(cr,CAIRO_LINE_JOIN_ROUND);
            cairo_set_line_width(cr,5);
            cairo_set_source_rgba(cr,.71,1,.93,alpha);
            cairo_set_dash(cr,(double[]){60*progress, 65},2,0);
            cairo_move_to(cr,-19,1);
            cairo_line_to(cr,-6,14);
            cairo_line_to(cr,21,-15);
            cairo_stroke(cr);
        }
    } else {
        lock_glyph(cr,alpha);
        if (phase == LOCK_BUSY) {
            double a = 2*M_PI*t/.72 - M_PI/2;
            cairo_arc(cr,0,0,51,a,a+1.75);
            cairo_set_source_rgb(cr,.92,1,1);
            cairo_set_line_width(cr,4.1);
            cairo_stroke(cr);
        }
    }
    cairo_restore(cr);
}
