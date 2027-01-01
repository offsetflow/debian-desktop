// SPDX-License-Identifier: MPL-2.0
// Compare each visible quad with the uncached equations used before the GL optimization.
#include <assert.h>
#include <stdio.h>
#include "backend/gl/dust.h"

static double random_at(uint32_t seed, int x, int y, uint32_t k) {
	uint32_t h = (uint32_t)x * 73856093U ^ (uint32_t)y * 19349663U ^ seed ^ (k + 1) * 83492791U;
	h = (h ^ (h >> 16)) * 0x7feb352dU;
	h = (h ^ (h >> 15)) * 0x846ca68bU;
	return (h ^ (h >> 16)) / 4294967296.0;
}

static double start_at(double u, double v, double random) {
	double key = 0.8 * u + 0.2 * v + (random - 0.5) * 0.15;
	return 0.5 * fmin(1, fmax(0, key));
}

static void check_scale(struct gl_dust_mesh *mesh, struct backend_dust d,
                        const pixman_box32_t *rects, int count, int src, int dst, vec2 scale) {
	ivec2 origin = {.x = d.origin.x - 13, .y = d.origin.y + 7};
	bool merge = vec2_eq(scale, SCALE_IDENTITY);
	int n = gl_dust_build(mesh, &d, origin, scale, count, rects, src, dst);
	assert(n >= 0);
	int cell = (int)fmax(4, ceil(sqrt((double)d.size.width * d.size.height / 25000)));
	int i = 0, rows = 0;
	for (int j = 0; j < count; j++) {
		pixman_box32_t r = rects[j];
		margin_t margin = dust_margins(&d, r);
		for (int y = r.y1; y < r.y2;) {
			rows++;
			int gy = (int)floor((double)(y - d.origin.y) / cell);
			int y2 = (int)fmin(r.y2, d.origin.y + (gy + 1) * cell);
			for (int x = r.x1; x < r.x2;) {
				int gx = (int)floor((double)(x - d.origin.x) / cell);
				int x2 = (int)fmin(r.x2, d.origin.x + (gx + 1) * cell);
				double u = ((gx + 0.5) * cell) / d.size.width;
				double v = ((gy + 0.5) * cell) / d.size.height;
				double t[6];
				for (unsigned k = 0; k < 6; k++) {
					t[k] = random_at(d.seed, gx, gy, k);
				}
				double f = (d.progress - start_at(u, v, t[0])) / (0.32 + 0.18 * t[1]);
				// At unit scale only adjacent unmoved cells share a quad.
				// Check the full span and its UVs at its original draw position.
				while (merge && f <= 0 && x2 < r.x2) {
					gx++;
					double next_u = ((gx + 0.5) * cell) / d.size.width;
					if (d.progress > start_at(next_u, v, random_at(d.seed, gx, gy, 0))) {
						break;
					}
					x2 = (int)fmin(r.x2, x2 + cell);
				}
				if (f < 1) {
					assert(i < n);
					f = fmax(0, f);
					double e = pow(f, 1.6);
					double dx = (140 + 380 * t[2]) * e + (u - 0.5) * 120 * e +
					            18 * sin(2 * M_PI * (t[4] + 1.3 * f)) * f;
					double dy = -(70 + 260 * t[3]) * e + (v - 0.5) * 70 * e +
					            14 * cos(2 * M_PI * (t[5] + 1.1 * f)) * f;
					double cx = (x + x2) / 2.0, cy = (y + y2) / 2.0;
					for (int k = 0; k < 4; k++) {
						int px = k == 1 || k == 2 ? x2 : x, py = k >= 2 ? y2 : y;
						float *q = mesh->vertices + i * 20 + k * 5;
						float ty = (float)((py - origin.y) / scale.y);
						float fy = (float)(cy + (py - cy) * (1 - 0.7 * f) + dy);
						assert(q[0] == (float)(cx + (px - cx) * (1 - 0.7 * f) + dx));
						assert(q[1] == (dst ? (float)dst - fy : fy));
						assert(q[0] >= r.x1 - margin.left && q[0] <= r.x2 + margin.right);
						assert(fy >= r.y1 - margin.top && fy <= r.y2 + margin.bottom);
						assert(q[2] == (float)((px - origin.x) / scale.x));
						assert(q[3] == (src ? (float)src - ty : ty));
						assert(q[4] == (float)-fmax(1e-4, 1 - f * f));
					}
					const uint32_t indices[] = {0, 1, 2, 2, 3, 0};
					for (int k = 0; k < 6; k++) {
						assert(mesh->indices[i * 6 + k] == (uint32_t)i * 4 + indices[k]);
					}
					i++;
				}
				x = x2;
			}
			y = y2;
		}
	}
	assert(i == n);
	if (merge && d.progress == 0) {
		assert(n == rows);
	}
}

static void check(struct gl_dust_mesh *mesh, struct backend_dust d,
                  const pixman_box32_t *rects, int count, int src, int dst) {
	check_scale(mesh, d, rects, count, src, dst, (vec2){.x = 0.955, .y = 1.25});
	check_scale(mesh, d, rects, count, src, dst, SCALE_IDENTITY);
}

int main(void) {
	struct gl_dust_mesh mesh = {0};
	struct backend_dust d = {.origin = {1920, 60}, .size = {3840, 2100}, .seed = 314159U};
	pixman_box32_t whole = {1920, 60, 5760, 2160};
	pixman_box32_t clips[] = {{1917, 58, 2291, 417}, {3002, 66, 3599, 721}};
	check(&mesh, d, clips, 2, 0, 0);
	check(&mesh, d, &whole, 1, 0, 0);
	struct gl_dust_mesh warm = mesh;
	for (int frame = 0; frame <= 33; frame++) {
		d.progress = (float)frame / 33;
		check(&mesh, d, &whole, 1, frame & 1 ? 2100 : 0, frame & 2 ? 2160 : 0);
		assert(mesh.vertices == warm.vertices && mesh.indices == warm.indices &&
		       mesh.particles == warm.particles);
	}
	assert(gl_dust_build(&mesh, &d, d.origin, SCALE_IDENTITY, 0, NULL, 0, 0) == 0);
	d.progress = 0.42f;
	check(&mesh, d, clips, 2, 0, 0);
	d.origin.x += 50;
	check(&mesh, d, clips, 2, 0, 0);
	d.seed = 87;
	check(&mesh, d, clips, 2, 0, 0);
	d.size = (ivec2){512, 384};
	check(&mesh, d, clips, 1, 0, 0);
	// Partial cells, one-pixel windows and regions crossing the head boundary.
	for (int width = 1; width <= 1024; width *= 2) {
		d.origin = (ivec2){1919, -13};
		d.size = (ivec2){width, 1025 / width};
		pixman_box32_t edge = {1919, -13, 1919 + width, -13 + d.size.height};
		for (int frame = 0; frame <= 32; frame++) {
			d.progress = frame / 32.0f;
			check(&mesh, d, &edge, 1, 0, 0);
		}
	}
	// At the midpoint Catmull-Rom has weights (-1,9,9,-1)/16 on each axis.
	assert(wobble_margin(64) >= 100);
	assert(wobble_margin(0) == 1);
	gl_dust_free(&mesh);
	assert(!mesh.vertices && !mesh.indices && !mesh.particles && !mesh.capacity);
	gl_dust_free(&mesh);
	puts("PASS: closing particles, UVs, shading, cache reuse, clipping and window changes");
}
