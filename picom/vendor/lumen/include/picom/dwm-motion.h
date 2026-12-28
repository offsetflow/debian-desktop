/* SPDX-License-Identifier: MIT
 * dwm sends one X11 CARDINAL property per change of interaction state. Never
 * per mouse sample. Positions and sizes still come from ConfigureNotify.
 */
#pragma once

#define DWM_MOTION_ATOM "_DWM_LUMEN_V1"
#define DWM_FRAME_PX 3
#define DWM_ACCENT_ATOM "_DWM_LUMEN_ACCENT"
#define DWM_DEFAULT_ACCENT 0x85ccffu

/* Polybar publishes an XA_STRING with exactly seven bytes, no terminator.
 * The original palette uses a stronger blue for borders than for controls. */
static inline unsigned dwm_parse_accent(const unsigned char *data, unsigned len) {
	if (!data || len != 7 || data[0] != '#')
		return DWM_DEFAULT_ACCENT;
	unsigned color = 0;
	for (unsigned i = 1; i < len; i++) {
		unsigned ch = data[i];
		if (ch >= '0' && ch <= '9')
			color = color * 16 + ch - '0';
		else if ((ch | 32u) >= 'a' && (ch | 32u) <= 'f')
			color = color * 16 + (ch | 32u) - 'a' + 10;
		else
			return DWM_DEFAULT_ACCENT;
	}
	return color;
}

static inline unsigned dwm_frame_color(unsigned accent) {
	return accent == DWM_DEFAULT_ACCENT ? 0x0a84ffu : accent;
}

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
