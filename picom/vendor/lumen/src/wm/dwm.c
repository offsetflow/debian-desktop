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

static bool fills_area(pose_t p, struct ibox area) {
	return p.x == area.origin.x && p.y == area.origin.y &&
	       p.width == area.size.width && p.height == area.size.height;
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
                       int ms, bool clip, enum dwm_curve curve, const char *reason) {
	struct dwm_motion *m = &w->dwm;
	m->duration = ms;
	m->start_ms = m->last_step_ms = now;
	m->from = m->pose = from;
	m->to = to;
	m->clamp = clip;
	m->curve = curve;
	log_debug("dwm motion %#x %s %dms (%.0f,%.0f %.0fx%.0f) -> (%.0f,%.0f %.0fx%.0f)",
	          win_id(w), reason, ms, from.x, from.y, from.width, from.height,
	          to.x, to.y, to.width, to.height);
}

static void advance(struct dwm_motion *m, int64_t now) {
	if (m->duration == 0) {
		return;
	}
	if (m->curve == DWM_SPLIT) {
		int64_t step = now - m->last_step_ms;
		m->start_ms += step - dwm_startup_step_ms(m->last_step_ms - m->start_ms, step);
		m->last_step_ms = now;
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
	if (m->curve == DWM_SPLIT) {
		// A resize can spend its first frame waiting for a new client
		// pixmap. Ease in as well as out to avoid a large initial jump.
		k = t*t*(3 - 2*t);
	} else if (m->curve == DWM_EXCHANGE || m->curve == DWM_OVERVIEW) {
		// Give large changes in size a gentler start than a pure translation.
		k = t + t*t*s;
	} else if (m->curve == DWM_REBOUND) {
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
	if (m->curve == DWM_EXCHANGE) {
		// Focus is delivered asynchronously. Follow its blend through the
		// crossing rather than freezing the old selection on the first frame.
		double depth = 4 * k * (1 - k);
		m->pose = zoom(m->pose, 1 - depth * (0.085 - 0.060 * m->focus));
		m->pose.y += (0.025 - 0.037 * m->focus) * depth * m->pose.height;
	}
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
	if (source && source->state == WSTATE_MAPPED && !(source->dwm.hint.flags & DWM_HIDDEN)) {
		// Opening mid-swap starts where the client is being drawn. On return
		// the new arrangement is authoritative, including a change of tag.
		pose_t p = !m->leaving && source->dwm.duration ? source->dwm.pose : bounds(source);
		struct ibox area = m->hint.area;
		if (p.x + p.width > area.origin.x && p.x < area.origin.x + area.size.width &&
		    p.y + p.height > area.origin.y && p.y < area.origin.y + area.size.height) {
			return p;
		}
	}
	tile = zoom(tile, 0.80);
	tile.y += tile.height * 0.08;
	tile.alpha = 0;
	return tile;
}

// Selection runs independently of the flight. Cycling with Tab cannot cancel
// the zoom or restart all the thumbnails from their destination rectangles.
static pose_t card_pose(const struct dwm_motion *m) {
	return m->leaving ? m->pose : zoom(m->pose, 1.0 + 0.04 * m->focus);
}

static void card_update(struct session *ps, struct win *w, pose_t box, int64_t now) {
	struct dwm_motion *m = &w->dwm;
	if (!m->seen) {
		transition(w, card_anchor(ps, m, box), box, now, 230, true, DWM_OVERVIEW, "overview-in");
	} else if (w->state == WSTATE_MAPPED && !same_rect(m->actual, box)) {
		// A drop reflows the affected workspaces without closing the overview.
		transition(w, m->pose, box, now, 180, true, DWM_OVERVIEW, "overview-reflow");
	} else if (w->state != WSTATE_MAPPED && !m->leaving) {
		pose_t from = card_pose(m);
		m->leaving = true;
		transition(w, from, card_anchor(ps, m, box), now, 230, true, DWM_OVERVIEW, "overview-out");
	}
}

static bool changed_slot(pose_t a, pose_t b) {
	// Non-overlapping tiles, not a divider resize or a new column width.
	return a.x + a.width <= b.x || b.x + b.width <= a.x ||
	       a.y + a.height <= b.y || b.y + b.height <= a.y;
}

static void change_tag(struct win *w, pose_t box, int64_t now) {
	struct dwm_motion *m = &w->dwm;
	bool hidden = m->hint.flags & DWM_HIDDEN;
	int direction = m->hint.flags & DWM_BACKWARD ? -1 : 1;
	pose_t from = m->pose, to = box;
	// Never interpolate the parked X coordinate. Move a fraction of each
	// window, not an entire 4K head. A reversal inherits the in-flight alpha.
	if (hidden) {
		to = zoom(m->actual, 0.94);
		to.x -= direction * m->actual.width * 0.15;
		to.alpha = 0;
	} else if (!m->duration) {
		from = zoom(box, 0.92);
		from.x += direction * box.width * 0.22;
		from.alpha = 0;
	}
	transition(w, from, to, now, 220, true, DWM_EASE, hidden ? "tag-out" : "tag-in");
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
	// dwm publishes the new tag before moving the client. If they straddle
	// a frame, keep the previous hint until the real destination arrives.
	if (was_hidden && !hidden && w->state == WSTATE_MAPPED &&
	    h.kind != DWM_NONE && box.x + box.width <= 0) {
		return;
	}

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
		change_tag(w, box, now);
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
		transition(w, p, box, now, 90, false, DWM_REBOUND, "resize");
	} else if (moved) {
		if (m->prev.kind == DWM_FLOAT && !crossed &&
		    (h.kind == DWM_TILE || h.kind == DWM_GRID || h.kind == DWM_MONOCLE)) {
			transition(w, m->pose, box, now, 230, true, DWM_REBOUND, "retile");
		} else if (m->prev.kind == DWM_MOVE || m->prev.kind == DWM_RESIZE) {
			snap(m, box);
		} else if (!crossed && m->prev.kind == h.kind &&
		           (h.kind == DWM_TILE || h.kind == DWM_GRID) && changed_slot(m->actual, box)) {
			transition(w, m->pose, box, now, 240, true, DWM_EXCHANGE, "swap");
		} else if (h.kind == m->prev.kind && ibox_eq(h.area, m->prev.area) &&
		           (h.kind == DWM_TILE || h.kind == DWM_GRID) &&
		           fills_area(m->actual, h.area) != fills_area(box, h.area)) {
			transition(w, m->pose, box, now, 220, true, DWM_SPLIT, "split");
		} else if (crossed || h.kind != DWM_FLOAT) {
			int ms = crossed ? 210 : h.kind == DWM_GRID ? 220 :
			         h.kind == DWM_MONOCLE ? 200 : 180;
			transition(w, m->pose, box, now, ms, false, DWM_EASE,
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
	bool card = kind == DWM_CARD && w->a.override_redirect;
	bool focused = card ? (m->hint.flags & DWM_SELECTED) != 0 : w->is_focused;
	if ((!card && (!styled || !m->styled)) || (m->hint.flags & DWM_HIDDEN) ||
	    (m->prev.flags & DWM_HIDDEN) || ps->first_frame) {
		m->focused = focused;
		m->focus = m->focused ? 1.0f : 0.0f;
		m->fading = false;
	} else {
		focus_step(m, now);
		if (m->focused != focused) {
			m->focus_from = m->focus;
			m->focus_start = now;
			m->focused = focused;
			m->fading = true;
			log_debug("dwm focus %#x 120ms %.2f -> %d", win_id(w), m->focus, m->focused);
		}
	}
	m->styled = styled;
}

// dwm parks clients outside the root without unmapping them. Chrome otherwise
// keeps submitting full-size frames even while no output shows the window.
// Only touch the hidden hint on transitions, preserving any preexisting state.
static void set_parked(struct session *ps, struct win *w, bool parked) {
	struct dwm_motion *m = &w->dwm;
	if (m->parked == parked || w->state == WSTATE_DESTROYED) {
		return;
	}
	m->parked = parked;
	if (!parked && !m->added_hidden) {
		return;
	}
	xcb_atom_t state = ps->atoms->a_NET_WM_STATE;
	xcb_atom_t hidden = ps->atoms->a_NET_WM_STATE_HIDDEN;
	auto p = x_get_prop(&ps->c, win_id(w), state, 256, XCB_ATOM_ATOM, 32);
	unsigned i = 0;
	while (i < p.nitems && p.atom[i] != hidden) {
		i++;
	}
	if (parked && i == p.nitems && (!p.r || !p.r->bytes_after)) {
		x_set_error_action_ignore(&ps->c, xcb_change_property(
		    ps->c.c, XCB_PROP_MODE_APPEND, win_id(w), state, XCB_ATOM_ATOM, 32, 1, &hidden));
		m->added_hidden = true;
	} else if (!parked && i < p.nitems && !p.r->bytes_after) {
		memmove(p.atom + i, p.atom + i + 1, (p.nitems - i - 1) * sizeof(hidden));
		x_set_error_action_ignore(&ps->c, xcb_change_property(
		    ps->c.c, XCB_PROP_MODE_REPLACE, win_id(w), state, XCB_ATOM_ATOM, 32,
		    (uint32_t)p.nitems - 1, p.atom));
	}
	if (!parked) {
		m->added_hidden = false;
	}
	free_winprop(&p);
}

void dwm_restore_visibility(struct session *ps, struct win *w) {
	set_parked(ps, w, false);
}

bool dwm_update(struct session *ps, int64_t now) {
	if (ps->accent_stale) {
		winprop_t p = x_get_prop(&ps->c, ps->c.screen_info->root,
		                         ps->atoms->a_DWM_LUMEN_ACCENT, 2, XCB_ATOM_STRING, 8);
		ps->frame_accent = dwm_frame_color(dwm_parse_accent(p.ptr, (unsigned)p.nitems));
		free_winprop(&p);
		ps->accent_stale = false;
	}
	bool overview = false;
	wm_stack_foreach(ps->wm, cursor) {
		struct win *w = wm_ref_deref(cursor);
		if (w && w->state == WSTATE_MAPPED && w->dwm.hint.kind == DWM_SHADE) {
			overview = true;
			break;
		}
	}
	bool active = false;
	wm_stack_foreach(ps->wm, cursor) {
		struct win *w = wm_ref_deref(cursor);
		if (!w) continue;
		if (w->dwm.hint.kind == DWM_NONE && !w->dwm.seen) {
			continue;
		}
		w->dwm.accent = ps->frame_accent;
		update_style(ps, w, now);
		update_window(ps, w, now);
		// Keep the source live through the entire exit and during overview.
		bool parked = !overview && (w->dwm.hint.flags & DWM_HIDDEN) &&
		              !w->dwm.duration && w->state == WSTATE_MAPPED &&
		              !w->a.override_redirect && w->g.x + w->widthb <= 0 &&
		              w->class_general && (!strcasecmp(w->class_general, "Google-chrome") ||
		                                   !strcasecmp(w->class_general, "Google-chrome-stable"));
		set_parked(ps, w, parked);
		active |= w->dwm.duration > 0 || w->dwm.fading;
	}
	return active;
}

void dwm_apply(const struct win *w, struct layer *layer) {
	const struct dwm_motion *m = &w->dwm;
	if (!m->transformed || !w->widthb || !w->heightb) {
		return;
	}
	pose_t p = m->hint.kind == DWM_CARD ? card_pose(m) : m->pose;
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
