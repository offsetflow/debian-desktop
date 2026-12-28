// SPDX-License-Identifier: MPL-2.0
// Build one indexed cloth grid per clip, shared by window and shadow rendering.
#pragma once

#include <picom/backend.h>
#include <limits.h>
#include <stdlib.h>
#include <string.h>

struct gl_wobble_mesh {
	float *vertices;
	uint32_t *indices;
	int nvertices, ncells;
};

/// Catmull-Rom weights for a point `t` (0 to 1) of the way between the 2nd and 3rd
/// of 4 nodes.
static inline void catmull_rom_weights(double t, double w[4]) {
	double t2 = t * t, t3 = t2 * t;
	w[0] = 0.5 * (-t3 + 2 * t2 - t);
	w[1] = 0.5 * (3 * t3 - 5 * t2 + 2);
	w[2] = 0.5 * (-3 * t3 + 4 * t2 + t);
	w[3] = 0.5 * (t3 - t2);
}

/// Deform x,y and optionally write the light after the two texture coordinates.
static inline void gl_wobble_deform(const struct backend_wobble *wobble, float *v, bool shade) {
	double w = wobble->size.width > 0 ? wobble->size.width : 1;
	double h = wobble->size.height > 0 ? wobble->size.height : 1;
	int cols = wobble->cols, rows = wobble->rows;
	double u = ((double)v[0] - wobble->origin.x) / w;
	double t = ((double)v[1] - wobble->origin.y) / h;
	u = u < 0 ? 0 : u > 1 ? 1 : u;
	t = t < 0 ? 0 : t > 1 ? 1 : t;
	double gx = u * (cols - 1), gy = t * (rows - 1);
	int cx = (int)gx, cy = (int)gy;
	cx = cx > cols - 2 ? cols - 2 : cx;
	cy = cy > rows - 2 ? rows - 2 : cy;
	double wx[4], wy[4];
	catmull_rom_weights(gx - cx, wx);
	catmull_rom_weights(gy - cy, wy);
	double dx = 0, dy = 0, light = 0;
	for (int r = 0; r < 4; r++) {
		int row = cy - 1 + r;
		row = row < 0 ? 0 : row >= rows ? rows - 1 : row;
		for (int c = 0; c < 4; c++) {
			int col = cx - 1 + c;
			col = col < 0 ? 0 : col >= cols ? cols - 1 : col;
			double weight = wy[r] * wx[c];
			dx += weight * wobble->offset[row * cols + col].x;
			dy += weight * wobble->offset[row * cols + col].y;
			light += weight * wobble->shade[row * cols + col];
		}
	}
	v[0] = (float)(v[0] + dx);
	v[1] = (float)(v[1] + dy);
	if (shade) {
		v[4] = (float)light;
	}
}

/// Clip the two outer edges but keep interior lines anchored to the window,
/// including when a shadow or a partial cell extends left or above its origin.
struct wobble_axis {
	int start, end, step, cells;
	int64_t base;
};

static inline struct wobble_axis wobble_axis(int start, int end, int origin, int step) {
	int64_t offset = ((int64_t)start - origin) % step;
	int64_t base = start - (offset < 0 ? offset + step : offset);
	int cells = (int)((end - base + step - 1) / step);
	return (struct wobble_axis){start, end, step, cells, base};
}

static inline int wobble_position(struct wobble_axis axis, int i) {
	return i == 0 ? axis.start : i == axis.cells ? axis.end :
	            (int)(axis.base + (int64_t)i * axis.step);
}

/// One vertex per grid intersection. Keep the same triangle order and diagonal
/// as gl_mask_rects_to_coords, with independent grids for disjoint clip regions.
static inline bool gl_wobble_build(struct gl_wobble_mesh *mesh, const struct backend_wobble *w,
                                   ivec2 origin, vec2 scale, int nrects,
                                   const pixman_box32_t *rects, int flip_source,
                                   int flip_target, bool shade) {
	*mesh = (struct gl_wobble_mesh){0};
	enum { pleat = 8, row = 24 };
	for (int i = 0; i < nrects; i++) {
		pixman_box32_t r = rects[i];
		int cols = wobble_axis(r.x1, r.x2, w->origin.x, pleat).cells;
		int rows = wobble_axis(r.y1, r.y2, w->origin.y, row).cells;
		// The index count passed to glDrawElements is a signed integer.
		if (cols <= 0 || rows <= 0 || cols > (INT_MAX / 6 - mesh->ncells) / rows) {
			return false;
		}
		mesh->ncells += cols * rows;
		mesh->nvertices += (cols + 1) * (rows + 1);
	}
	if (!mesh->ncells) {
		return true;
	}
	size_t stride = shade ? 5 : 4;
	mesh->vertices = calloc((size_t)mesh->nvertices, stride * sizeof(float));
	mesh->indices = calloc((size_t)mesh->ncells, sizeof(uint32_t[6]));
	if (!mesh->vertices || !mesh->indices) {
		free(mesh->vertices);
		free(mesh->indices);
		return false;
	}

	uint32_t index = 0;
	uint32_t *out = mesh->indices;
	for (int i = 0; i < nrects; i++) {
		pixman_box32_t r = rects[i];
		struct wobble_axis x = wobble_axis(r.x1, r.x2, w->origin.x, pleat);
		struct wobble_axis y = wobble_axis(r.y1, r.y2, w->origin.y, row);
		uint32_t pitch = (uint32_t)x.cells + 1;
		for (int j = 0; j <= y.cells; j++) {
			int py = wobble_position(y, j);
			for (int k = 0; k <= x.cells; k++, index++) {
				int px = wobble_position(x, k);
				float *v = mesh->vertices + index * stride;
				v[0] = (float)px;
				v[1] = (float)py;
				v[2] = (float)((px - (double)origin.x) / scale.x);
				v[3] = (float)((py - (double)origin.y) / scale.y);
				gl_wobble_deform(w, v, shade);
				if (flip_source) {
					v[3] = (float)flip_source - v[3];
				}
				if (flip_target) {
					v[1] = (float)flip_target - v[1];
				}
				if (j < y.cells && k < x.cells) {
					uint32_t next = index + pitch;
					const uint32_t quad[] = {index, index + 1, next + 1,
					                         next + 1, next, index};
					memcpy(out, quad, sizeof(quad));
					out += 6;
				}
			}
		}
	}
	return true;
}
