// SPDX-License-Identifier: MIT
// A per-window transition runs on picom's presentation clock. Clients get
// their final geometry immediately. The compositor interpolates between frames.
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#include "common.h"
#include "renderer/layout.h"
#include "wm/win.h"
#include "wm/dwm.h"

typedef struct dwm_pose pose_t;

void dwm_read_hint(struct session *ps, struct win *w) {
	winprop_t p = x_get_prop(&ps->c, win_id(w), ps->atoms->a_DWM_LUMEN_V1,
	                         DWM_WORDS, XCB_ATOM_CARDINAL, 32);
	struct dwm_hint h = {0};
	if (p.nitems == DWM_WORDS && p.c32[DWM_KIND] <= DWM_SHADE &&
	    p.c32[DWM_WIDTH] > 0 && p.c32[DWM_WIDTH] <= 32768 &&
	    p.c32[DWM_HEIGHT] > 0 && p.c32[DWM_HEIGHT] <= 32768 &&
	    p.p32[DWM_X] >= -32768 && p.p32[DWM_X] <= 32767 &&
	    p.p32[DWM_Y] >= -32768 && p.p32[DWM_Y] <= 32767) {
		h.kind = (enum dwm_kind)p.c32[DWM_KIND];
		h.flags = p.c32[DWM_FLAGS];
		h.client = p.c32[DWM_CLIENT];
		h.area = (struct ibox){
		    .origin = {.x = p.p32[DWM_X], .y = p.p32[DWM_Y]},
		    .size = {.width = p.p32[DWM_WIDTH], .height = p.p32[DWM_HEIGHT]},
		};
	}
	free_winprop(&p);
	w->dwm.hint = h;
}

static bool same_rect(pose_t a, pose_t b) {
	return a.x == b.x && a.y == b.y && a.width == b.width && a.height == b.height;
}

static pose_t bounds(const struct win *w) {
	return (pose_t){w->g.x, w->g.y, w->widthb, w->heightb, 1};
}

static pose_t zoom(pose_t p, double scale) {
	p.x += p.width * (1 - scale) / 2;
	p.y += p.height * (1 - scale) / 2;
	p.width *= scale;
	p.height *= scale;
	return p;
}

static void transition(struct win *w, pose_t from, pose_t to, int64_t now,
                       int ms, bool clip, bool elastic, const char *reason) {
	struct dwm_motion *m = &w->dwm;
	m->duration = ms;
	m->start_ms = now;
	m->from = m->pose = from;
	m->to = to;
	m->clamp = clip;
	m->elastic = elastic;
	log_debug("dwm motion %#x %s %dms (%.0f,%.0f %.0fx%.0f) -> (%.0f,%.0f %.0fx%.0f)",
	          win_id(w), reason, ms, from.x, from.y, from.width, from.height,
	          to.x, to.y, to.width, to.height);
}

static void advance(struct dwm_motion *m, int64_t now) {
	if (m->duration == 0) {
		return;
	}
	double t = (double)(now - m->start_ms) / m->duration;
	if (t >= 1) {
		m->pose = m->to;
		m->duration = 0;
		return;
	}
	double s = 1 - t;
	// Ease out, with a bounded rebound for resize and return to tiling.
	double k = 1 - s*s*s;
	if (m->elastic) {
		k += 0.9 * t*s*s;
		// Cap every edge's overshoot, including on an ultrawide screen.
		double dx = m->to.x - m->from.x, dy = m->to.y - m->from.y;
		double right = dx + m->to.width - m->from.width;
		double bottom = dy + m->to.height - m->from.height;
		double travel = fmax(fmax(fabs(dx), fabs(dy)), fmax(fabs(right), fabs(bottom)));
		k = fmin(k, 1.0 + 3.0 / fmax(travel, 1.0));
	}
	m->pose = (pose_t){
	    .x = m->from.x + (m->to.x - m->from.x) * k,
	    .y = m->from.y + (m->to.y - m->from.y) * k,
	    .width = m->from.width + (m->to.width - m->from.width) * k,
	    .height = m->from.height + (m->to.height - m->from.height) * k,
	    .alpha = m->from.alpha + (m->to.alpha - m->from.alpha) * t*t*(3 - 2*t),
	};
}

static void snap(struct dwm_motion *m, pose_t box) {
	m->pose = box;
	m->duration = 0;
	m->clamp = false;
}

// A card and its real client are separate X windows. Resolve the client's
// current location at both ends: choosing a different tag can retile it.
static pose_t card_anchor(struct session *ps, struct dwm_motion *m, pose_t tile) {
	struct wm_ref *ref = m->hint.client ? wm_find(ps->wm, m->hint.client) : NULL;
	struct win *source = ref ? wm_ref_deref(ref) : NULL;
	if (source && source->state == WSTATE_MAPPED &&
	    !(source->dwm.hint.flags & DWM_HIDDEN) && source->g.x + source->widthb > 0) {
		pose_t p = bounds(source);
		p.alpha = 0.22;
		return p;
	}
	tile = zoom(tile, 0.84);
	tile.y += 18;
	tile.alpha = 0;
	return tile;
}

static void card_update(struct session *ps, struct win *w, pose_t box, int64_t now) {
	struct dwm_motion *m = &w->dwm;
	pose_t target = m->hint.flags & DWM_SELECTED ? zoom(box, 1.04) : box;
	if (!m->seen) {
		transition(w, card_anchor(ps, m, box), target, now, 220, true, false, "overview-in");
	} else if (w->state != WSTATE_MAPPED && !m->leaving) {
		m->leaving = true;
		transition(w, m->pose, card_anchor(ps, m, box), now, 210, true, false, "overview-out");
	} else if (!m->leaving && ((m->hint.flags ^ m->prev.flags) & DWM_SELECTED)) {
		transition(w, m->pose, target, now, 125, true, false, "hover");
	}
}

static void update_window(struct session *ps, struct win *w, int64_t now) {
	struct dwm_motion *m = &w->dwm;
	struct dwm_hint h = m->hint;
	pose_t box = bounds(w);
	bool moved = !same_rect(m->actual, box);
	bool hidden = h.flags & DWM_HIDDEN;
	bool was_hidden = m->prev.flags & DWM_HIDDEN;
	bool crossed = !ivec2_eq(h.area.origin, m->prev.area.origin);
	advance(m, now);

	// End a drag by letting the mesh settle at the same coordinate. A new
	// non-interactive change must stop both the mesh and its trailing glide.
	m->dragging = h.kind == DWM_MOVE ||
	              (m->dragging && !moved && (w->glide.active || w->wobble.active));
	if (w->state != WSTATE_MAPPED || hidden || m->lightweight || h.kind == DWM_BYPASS ||
	    h.kind == DWM_RESIZE || h.kind == DWM_NONE) {
		m->dragging = false;
	}

	if (h.kind == DWM_CARD && w->a.override_redirect) {
		card_update(ps, w, box, now);
	} else if (!m->seen || m->lightweight || h.kind == DWM_NONE || h.kind == DWM_BYPASS ||
	           m->prev.kind == DWM_BYPASS || w->is_ewmh_fullscreen ||
	           w->a.override_redirect || w->state != WSTATE_MAPPED ||
	           (h.flags & DWM_QUIET) || h.kind == DWM_MOVE) {
		snap(m, box);
	} else if (hidden != was_hidden) {
		// showhide parks windows at -2*width. Never interpolate that coordinate.
		// Both sets move together; crop each layer at this monitor's work area.
		double slide = (h.flags & DWM_BACKWARD ? -1 : 1) * h.area.size.width;
		pose_t from = m->pose, to = box;
		if (hidden) {
			to = zoom(m->actual, 0.966);
			to.x -= slide;
			to.alpha = 0;
		} else if (!m->duration) {
			from = zoom(box, 0.966);
			from.x += slide;
			from.alpha = 0.35;
		}
		transition(w, from, to, now, 200, true, false, hidden ? "tag-out" : "tag-in");
	} else if (hidden) {
		if (!m->duration) {
			snap(m, box);
		}
	} else if (h.kind == DWM_RESIZE && moved) {
		// Follow a live resize within 12 px; anchor the stationary corner.
		pose_t p = box;
		double dx = fmax(-12, fmin(12, (m->actual.width - box.width) * 0.22));
		double dy = fmax(-12, fmin(12, (m->actual.height - box.height) * 0.22));
		p.width = fmax(1, p.width + dx);
		p.height = fmax(1, p.height + dy);
		transition(w, p, box, now, 90, false, true, "resize");
	} else if (moved) {
		if (m->prev.kind == DWM_FLOAT && !crossed &&
		    (h.kind == DWM_TILE || h.kind == DWM_GRID || h.kind == DWM_MONOCLE)) {
			transition(w, m->pose, box, now, 230, true, true, "retile");
		} else if (m->prev.kind == DWM_MOVE || m->prev.kind == DWM_RESIZE) {
			snap(m, box);
		} else if (crossed || h.kind != DWM_FLOAT) {
			int ms = crossed ? 210 : h.kind == DWM_GRID ? 220 :
			         h.kind == DWM_MONOCLE ? 200 : 180;
			transition(w, m->pose, box, now, ms, false, false,
			           crossed ? "transfer" : "layout");
		} else {
			snap(m, box);
		}
	}
	m->transformed = m->duration || h.kind == DWM_CARD;
	m->actual = box;
	m->prev = h;
	m->seen = true;
}

static bool lightweight_client(const struct win *w) {
	const char *cls = w->class_general;
	return w->is_fullscreen || w->is_ewmh_fullscreen || w->dwm.hint.kind == DWM_BYPASS ||
	       (cls && (!strncasecmp(cls, "steam_app_", 10) || !strcasecmp(cls, "gamescope") ||
	                !strcasecmp(cls, "mpv")));
}

static void focus_step(struct dwm_motion *m, int64_t now) {
	if (!m->fading) return;
	float t = (float)(now - m->focus_start) / 120.0f;
	if (t >= 1.0f) {
		m->focus = m->focused ? 1.0f : 0.0f;
		m->fading = false;
		return;
	}
	float target = m->focused ? 1.0f : 0.0f;
	m->focus = m->focus_from + (target - m->focus_from) * t*t*(3.0f - 2.0f*t);
}

static void update_style(struct session *ps, struct win *w, int64_t now) {
	struct dwm_motion *m = &w->dwm;
	if (w->state != WSTATE_MAPPED) {
		m->fading = false;
		return;
	}
	enum dwm_kind kind = m->hint.kind;
	bool simple = lightweight_client(w);
	if (simple != m->lightweight) {
		log_debug("dwm lightweight %#x %s", win_id(w), simple ? "on" : "off");
		m->lightweight = simple;
	}
	bool normal = !simple && !w->a.override_redirect && kind != DWM_NONE &&
	              kind != DWM_CARD && kind != DWM_SHADE &&
	              (w->window_types & ((1U << WINTYPE_NORMAL) | (1U << WINTYPE_DIALOG)));
	bool floating = kind == DWM_FLOAT || kind == DWM_MOVE || kind == DWM_RESIZE;
	enum dwm_shadow profile = DWM_SHADOW_DEFAULT;
	if (ps->o.shadow_radius > 0 && kind == DWM_CARD) {
		// Reuse the floating shadow mask across hover and keyboard changes.
		profile = DWM_SHADOW_FLOAT;
	} else if (normal && ps->o.shadow_radius > 0 && w->g.border_width > 0) {
		profile = floating ? DWM_SHADOW_FLOAT : DWM_SHADOW_TILE;
	}
	win_dwm_shadow(ps, w, profile);

	m->glass = normal && w->class_general && !strcasecmp(w->class_general, "st");
	bool styled = normal && (w->g.border_width > 0 || m->glass);
	// Reverse mid-transition from the currently visible color. Hidden clients
	// never request frames solely to animate a border nobody can see.
	if (!styled || !m->styled || (m->hint.flags & DWM_HIDDEN) ||
	    (m->prev.flags & DWM_HIDDEN) || ps->first_frame) {
		m->focused = w->is_focused;
		m->focus = m->focused ? 1.0f : 0.0f;
		m->fading = false;
	} else {
		focus_step(m, now);
		if (m->focused != w->is_focused) {
			m->focus_from = m->focus;
			m->focus_start = now;
			m->focused = w->is_focused;
			m->fading = true;
			log_debug("dwm focus %#x 120ms %.2f -> %d", win_id(w), m->focus, m->focused);
		}
	}
	m->styled = styled;
}

bool dwm_update(struct session *ps, int64_t now) {
	bool active = false;
	wm_stack_foreach(ps->wm, cursor) {
		struct win *w = wm_ref_deref(cursor);
		if (!w) continue;
		if (w->dwm.hint.kind == DWM_NONE && !w->dwm.seen) {
			continue;
		}
		update_style(ps, w, now);
		update_window(ps, w, now);
		active |= w->dwm.duration > 0 || w->dwm.fading;
	}
	return active;
}

void dwm_apply(const struct win *w, struct layer *layer) {
	const struct dwm_motion *m = &w->dwm;
	if (!m->transformed || !w->widthb || !w->heightb) {
		return;
	}
	pose_t p = m->pose;
	layer->window.origin = (ivec2){.x = (int)round(p.x), .y = (int)round(p.y)};
	layer->scale = (vec2){.x = p.width / w->widthb, .y = p.height / w->heightb};
	if (layer->options.shadow) {
		layer->shadow_scale = layer->scale;
		layer->shadow.origin = (ivec2){
		    .x = (int)round(p.x + w->shadow_dx * layer->scale.x),
		    .y = (int)round(p.y + w->shadow_dy * layer->scale.y),
		};
	}
	if (m->clamp) {
		layer->crop = m->hint.area;
	}
}
