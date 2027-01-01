// SPDX-License-Identifier: MIT
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <picom/dwm-motion.h>
#include <picom/types.h>

struct session;
struct win;
struct layer;

struct dwm_hint {
	enum dwm_kind kind;
	uint32_t flags, client;
	struct ibox area;
};

struct dwm_pose {
	double x, y, width, height, alpha;
};

enum dwm_curve {
	DWM_EASE, DWM_REBOUND, DWM_EXCHANGE, DWM_OVERVIEW, DWM_SPLIT
};

enum dwm_shadow {
	DWM_SHADOW_DEFAULT, DWM_SHADOW_TILE, DWM_SHADOW_FLOAT, DWM_SHADOW_COUNT
};

static inline int dwm_shadow_radius(enum dwm_shadow profile, int fallback) {
	return profile == DWM_SHADOW_TILE ? 10 : profile == DWM_SHADOW_FLOAT ? 22 : fallback;
}

struct dwm_motion {
	struct dwm_hint hint, prev;
	struct dwm_pose actual, from, to, pose;
	int64_t start_ms, last_step_ms;
	int64_t focus_start;
	float focus, focus_from;
	uint32_t accent;
	enum dwm_shadow shadow;
	bool styled, focused, fading, glass, lightweight;
	bool parked, added_hidden;
	int duration;
	enum dwm_curve curve;
	bool seen, leaving, clamp, dragging, transformed;
};

// A large pixmap allocation can stall the first frame on a busy GPU.
// Keep the initial transition visible, then return to wall time. Long
// interruptions (e.g. resume) must still finish the animation immediately.
static inline int64_t dwm_startup_step_ms(int64_t elapsed_ms, int64_t step_ms) {
	return elapsed_ms < 50 && step_ms > 50 && step_ms < 500 ? 33 : step_ms;
}

void dwm_read_hint(struct session *ps, struct win *w);
void dwm_restore_visibility(struct session *ps, struct win *w);
bool dwm_update(struct session *ps, int64_t now);
void dwm_apply(const struct win *w, struct layer *layer);
