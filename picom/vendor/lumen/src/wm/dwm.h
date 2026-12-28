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
	DWM_EASE, DWM_REBOUND, DWM_EXCHANGE, DWM_OVERVIEW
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
	int64_t start_ms;
	int64_t focus_start;
	float focus, focus_from;
	uint32_t accent;
	enum dwm_shadow shadow;
	bool styled, focused, fading, glass, lightweight;
	int duration;
	enum dwm_curve curve;
	bool seen, leaving, clamp, dragging, transformed;
};

void dwm_read_hint(struct session *ps, struct win *w);
bool dwm_update(struct session *ps, int64_t now);
void dwm_apply(const struct win *w, struct layer *layer);
