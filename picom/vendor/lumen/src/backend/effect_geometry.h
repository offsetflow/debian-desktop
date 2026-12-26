// SPDX-License-Identifier: MPL-2.0
#pragma once

#include <picom/backend.h>

/// The damage calculation and the mesh builder must agree on the grid.
static inline int dust_cell_size(const struct backend_dust *dust) {
	double area = fmax(dust->size.width, 1) * fmax(dust->size.height, 1);
	return (int)fmax(4, ceil(sqrt(area / 25000.0)));
}

/// Bound dust_quad's displacement for the whole life of a particle. Its quad
/// shrinks inside its source rectangle, but even a clipped cell uses the centre
/// of the *unclipped* grid cell for wind. Include one pixel for raster rounding.
static inline margin_t dust_margins(const struct backend_dust *dust, pixman_box32_t box) {
	double half = dust_cell_size(dust) * 0.5;
	double w = fmax(dust->size.width, 1), h = fmax(dust->size.height, 1);
	double u0 = (box.x1 - half - dust->origin.x) / w - 0.5;
	double u1 = (box.x2 + half - dust->origin.x) / w - 0.5;
	double v0 = (box.y1 - half - dust->origin.y) / h - 0.5;
	double v1 = (box.y2 + half - dust->origin.y) / h - 0.5;
	return (margin_t){
	    .left = 19 + (int)ceil(fmax(0, -140 - 120 * u0)),
	    .right = 19 + (int)ceil(fmax(0, 520 + 120 * u1)),
	    .top = 15 + (int)ceil(fmax(0, 330 - 70 * v0)),
	    .bottom = 15 + (int)ceil(fmax(0, -70 + 70 * v1)),
	};
}

/// At t in [0,1], the absolute Catmull-Rom weights sum to 1+t(1-t).
/// Interpolating in two axes can therefore amplify offsets by at most 1.25².
static inline int wobble_margin(double maximum) {
	return (int)ceil(maximum * 1.5625) + 1;
}
