// SPDX-License-Identifier: MPL-2.0
// Lumen's closing animation. Generate the shaded mesh without a GL context.
#pragma once

#include "backend/effect_geometry.h"
#include <stdlib.h>
#include <string.h>

/// Grid lines stay anchored to the window even when its visible mask is clipped.
static inline int gl_next_grid_line(int p, int origin, int cell) {
	int d = p - origin;
	int k = d >= 0 ? d / cell : -((-d + cell - 1) / cell);
	return origin + (k + 1) * cell;
}

struct dust_particle {
	ivec2 grid;
	double start, life, wind_x, wind_y, offset_x, offset_y, phase_x, phase_y;
};

/// One scratch mesh per GL backend. glBufferData copies each window's vertices
/// before the next draw. Only the last geometry is cached, never any window pointer.
struct gl_dust_mesh {
	struct dust_particle *particles;
	float *vertices;
	uint32_t *indices;
	size_t capacity, count;
	uint32_t seed;
	ivec2 size;
};

static inline void gl_dust_free(struct gl_dust_mesh *mesh) {
	free(mesh->particles);
	free(mesh->vertices);
	free(mesh->indices);
	*mesh = (struct gl_dust_mesh){0};
}

static inline bool gl_dust_reserve(struct gl_dust_mesh *mesh, size_t n) {
	if (n <= mesh->capacity) {
		return true;
	}
	gl_dust_free(mesh);
	mesh->particles = calloc(n, sizeof(*mesh->particles));
	mesh->vertices = calloc(n, sizeof(float[20]));
	mesh->indices = calloc(n, sizeof(uint32_t[6]));
	if (!mesh->particles || !mesh->vertices || !mesh->indices) {
		gl_dust_free(mesh);
		return false;
	}
	mesh->capacity = n;
	for (size_t i = 0; i < n; i++) {
		uint32_t v = (uint32_t)i * 4;
		const uint32_t quad[] = {v, v + 1, v + 2, v + 2, v + 3, v};
		memcpy(mesh->indices + i * 6, quad, sizeof(quad));
	}
	return true;
}

static inline double dust_random(uint32_t seed, uint32_t k) {
	uint32_t x = seed ^ (k + 1) * 83492791U;
	x ^= x >> 16;
	x *= 0x7feb352dU;
	x ^= x >> 15;
	x *= 0x846ca68bU;
	x ^= x >> 16;
	return (double)x / 4294967296.0;
}

static inline struct dust_particle dust_particle_init(const struct backend_dust *dust,
                                                      ivec2 grid, int cell) {
	uint32_t seed = (uint32_t)grid.x * 73856093U ^ (uint32_t)grid.y * 19349663U ^ dust->seed;
	double u = ((grid.x + 0.5) * cell) / fmax(dust->size.width, 1);
	double v = ((grid.y + 0.5) * cell) / fmax(dust->size.height, 1);
	double key = 0.8 * u + 0.2 * v + (dust_random(seed, 0) - 0.5) * 0.15;
	key = key < 0 ? 0 : key > 1 ? 1 : key;
	return (struct dust_particle){
	    .grid = grid,
	    .start = 0.5 * key,
	    .life = 0.32 + 0.18 * dust_random(seed, 1),
	    .wind_x = 140 + 380 * dust_random(seed, 2),
	    .wind_y = -(70 + 260 * dust_random(seed, 3)),
	    .offset_x = (u - 0.5) * 120,
	    .offset_y = (v - 0.5) * 70,
	    .phase_x = dust_random(seed, 4),
	    .phase_y = dust_random(seed, 5),
	};
}

/// Emit exactly the interleaved x,y,u,v,shade format used for cloth. Do not
/// combine wind and offset before multiplication: that would round differently.
static inline void dust_quad(float *out, const struct dust_particle *p, double f,
                             pixman_box32_t rect, ivec2 origin, vec2 scale,
                             int flip_source, int flip_target) {
	float x1 = (float)rect.x1, x2 = (float)rect.x2;
	float y1 = (float)rect.y1, y2 = (float)rect.y2;
	float u1 = (float)((rect.x1 - origin.x) / scale.x);
	float u2 = (float)((rect.x2 - origin.x) / scale.x);
	float v1 = (float)((rect.y1 - origin.y) / scale.y);
	float v2 = (float)((rect.y2 - origin.y) / scale.y);
	float shade = -1;
	if (f > 0) {
		double e = pow(f, 1.6);
		double dx = p->wind_x * e + p->offset_x * e +
		            18 * sin(2 * M_PI * (p->phase_x + 1.3 * f)) * f;
		double dy = p->wind_y * e + p->offset_y * e +
		            14 * cos(2 * M_PI * (p->phase_y + 1.1 * f)) * f;
		double s = 1 - 0.7 * f;
		double cx = (x1 + x2 + x2 + x1) / 4, cy = (y1 + y1 + y2 + y2) / 4;
		x1 = (float)(cx + (x1 - cx) * s + dx);
		x2 = (float)(cx + (x2 - cx) * s + dx);
		y1 = (float)(cy + (y1 - cy) * s + dy);
		y2 = (float)(cy + (y2 - cy) * s + dy);
		shade = (float)-fmax(1e-4, 1 - f * f);
	}
	if (flip_source) {
		v1 = (float)flip_source - v1;
		v2 = (float)flip_source - v2;
	}
	if (flip_target) {
		y1 = (float)flip_target - y1;
		y2 = (float)flip_target - y2;
	}
	const float quad[] = {x1, y1, u1, v1, shade, x2, y1, u2, v1, shade,
	                      x2, y2, u2, v2, shade, x1, y2, u1, v2, shade};
	memcpy(out, quad, sizeof(quad));
}

/// Retain one parameter slot per *input* cell, even when it has faded. Shape
/// changes can reorder or split cells, so check their grid coordinates as well.
static inline int gl_dust_build(struct gl_dust_mesh *mesh, const struct backend_dust *dust,
                                ivec2 origin, vec2 scale, int nrects, const pixman_box32_t *rects,
                                int flip_source, int flip_target) {
	int cell = dust_cell_size(dust);
	size_t capacity = 0;
	for (int i = 0; i < nrects; i++) {
		uint64_t cols = (uint32_t)(rects[i].x2 - rects[i].x1) / (unsigned)cell + 2;
		uint64_t rows = (uint32_t)(rects[i].y2 - rects[i].y1) / (unsigned)cell + 2;
		if (cols * rows > INT_MAX / 6 - capacity) {
			return -1; // glDrawElements takes a signed count of six indices per cell.
		}
		capacity += (size_t)(cols * rows);
	}
	if (!gl_dust_reserve(mesh, capacity)) {
		return -1;
	}
	if (mesh->seed != dust->seed || !ivec2_eq(mesh->size, dust->size)) {
		mesh->count = 0;
		mesh->seed = dust->seed;
		mesh->size = dust->size;
	}
	// At 1:1 the stationary cells have the same UV mapping and shade.
	// Submit each contiguous run once, without changing particle timing or
	// moving any geometry across a flying cell or a clipping boundary.
	bool batch = vec2_eq(scale, SCALE_IDENTITY);
	size_t slot = 0, visible = 0;
	for (int i = 0; i < nrects; i++) {
		pixman_box32_t r = rects[i];
		for (int y = r.y1; y < r.y2;) {
			int gy = gl_next_grid_line(y, dust->origin.y, cell);
			int y2 = gy < r.y2 ? gy : r.y2;
			int row = (gy - dust->origin.y) / cell - 1;
			int start = r.x1;
			for (int x = r.x1; x < r.x2;) {
				int gx = gl_next_grid_line(x, dust->origin.x, cell);
				int x2 = gx < r.x2 ? gx : r.x2;
				ivec2 grid = {.x = (gx - dust->origin.x) / cell - 1, .y = row};
				struct dust_particle *p = &mesh->particles[slot];
				if (slot >= mesh->count || !ivec2_eq(p->grid, grid)) {
					*p = dust_particle_init(dust, grid, cell);
				}
				slot++;
				double f = (dust->progress - p->start) / p->life;
				if (batch && f <= 0) {
					x = x2;
					continue;
				}
				if (start < x) {
					dust_quad(mesh->vertices + 20 * visible++, NULL, 0,
					          (pixman_box32_t){start, y, x, y2}, origin, scale,
					          flip_source, flip_target);
				}
				if (f < 1) {
					dust_quad(mesh->vertices + 20 * visible++, p, f,
					          (pixman_box32_t){x, y, x2, y2}, origin, scale,
					          flip_source, flip_target);
				}
				start = x = x2;
			}
			if (start < r.x2) {
				dust_quad(mesh->vertices + 20 * visible++, NULL, 0,
				          (pixman_box32_t){start, y, r.x2, y2}, origin, scale,
				          flip_source, flip_target);
			}
			y = y2;
		}
	}
	mesh->count = slot;
	return (int)visible;
}
