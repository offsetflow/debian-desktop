/* SPDX-License-Identifier: MIT
 * dwm sends one X11 CARDINAL property per change of interaction state. Never
 * per mouse sample. Positions and sizes still come from ConfigureNotify.
 */
#pragma once

#define DWM_MOTION_ATOM "_DWM_LUMEN_V1"
#define DWM_FRAME_PX 3

/* Monitor work area, possibly minus the bar. Never use the whole X screen:
 * two adjacent 1080p outputs also have a combined width of 3840. */
static inline int dwm_hidpi(int w, int h) {
	return (w >= 3840 && h >= 2000) || (w >= 2160 && h >= 3700);
}

/* A client can receive 3840x2100 after the 60px bar is subtracted. */
static inline int dwm_area_scale(int w, int h) {
	return dwm_hidpi(w, h) ? 2 : 1;
}

static inline int dwm_px(int pixels, int w, int h) {
	return dwm_hidpi(w, h) ? (3 * pixels + 1) / 2 : pixels;
}

enum dwm_kind {
	DWM_NONE, DWM_TILE, DWM_MONOCLE, DWM_GRID, DWM_FLOAT,
	DWM_MOVE, DWM_RESIZE, DWM_BYPASS, DWM_CARD, DWM_SHADE
};
enum dwm_flags {
	DWM_HIDDEN = 1, DWM_BACKWARD = 2, DWM_QUIET = 4, DWM_SELECTED = 8
};
/* Xlib uses longs and XCB uses uint32_t, so share indices, not a C struct. */
enum dwm_word {
	DWM_KIND, DWM_FLAGS, DWM_X, DWM_Y, DWM_WIDTH, DWM_HEIGHT, DWM_CLIENT, DWM_WORDS
};
