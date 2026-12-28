// SPDX-License-Identifier: MPL-2.0
// Expand the indexed mesh and compare every submitted corner with independent quads.
#include <assert.h>
#include <stdio.h>
#include "backend/gl/wobble.h"

static void check(const struct backend_wobble *w, int n, const pixman_box32_t *rects,
                  int src, int dst, bool shaded) {
	ivec2 origin = {w->origin.x - 13, w->origin.y + 7};
	vec2 scale = {.x = .955, .y = 1.25};
	struct gl_wobble_mesh mesh;
	assert(gl_wobble_build(&mesh, w, origin, scale, n, rects, src, dst, shaded));
	int cells = 0, vertices = 0;
	for (int i = 0; i < n; i++) {
		pixman_box32_t r = rects[i];
		int rows = 0, cols = 0;
		for (int y = r.y1; y < r.y2; rows++) {
			int gy = (int)floor((double)(y - w->origin.y) / 24);
			int y2 = (int)fmin(r.y2, w->origin.y + (gy + 1) * 24);
			cols = 0;
			for (int x = r.x1; x < r.x2; cols++) {
				int gx = (int)floor((double)(x - w->origin.x) / 8);
				int x2 = (int)fmin(r.x2, w->origin.x + (gx + 1) * 8);
				assert(cells < mesh.ncells);
				const int order[] = {0, 1, 2, 2, 3, 0};
				for (int j = 0; j < 6; j++) {
					int k = order[j];
					uint32_t index = mesh.indices[6 * cells + j];
					assert(index < (uint32_t)mesh.nvertices);
					int px = k == 1 || k == 2 ? x2 : x, py = k >= 2 ? y2 : y;
					float expected[5] = {px, py, (px - origin.x) / scale.x,
					                     (py - origin.y) / scale.y, 0};
					gl_wobble_deform(w, expected, shaded);
					if (src) {
						expected[3] = (float)src - expected[3];
					}
					if (dst) {
						expected[1] = (float)dst - expected[1];
					}
					size_t stride = shaded ? 5 : 4;
					assert(!memcmp(mesh.vertices + index * stride, expected,
					               stride * sizeof(float)));
				}
				cells++;
				x = x2;
			}
			y = y2;
		}
		vertices += (cols + 1) * (rows + 1);
	}
	assert(cells == mesh.ncells && vertices == mesh.nvertices);
	free(mesh.vertices);
	free(mesh.indices);
}

int main(void) {
	struct backend_wobble w = {.origin = {1920, 60}, .size = {3840, 2100},
	                           .cols = 14, .rows = 10};
	for (int i = 0; i < w.cols * w.rows; i++) {
		w.offset[i] = (vec2){sin(i) * 41.25, cos(i) * 37.75};
		w.shade[i] = (float)(.9 + sin(i) * .25);
	}
	pixman_box32_t whole = {1920, 60, 5760, 2160};
	pixman_box32_t clips[] = {{1917, 58, 2291, 417}, {3002, 66, 3599, 721},
	                         {4000, 101, 4001, 102}, {5760, 1300, 5782, 2167}};
	check(&w, 0, NULL, 0, 0, false);
	check(&w, 1, &whole, 0, 0, true);
	for (int i = 0; i < 24; i++) {
		check(&w, 4, clips, i & 1 ? 2100 : 0, i & 2 ? 2160 : 0, i & 4);
		w.origin.x++;
		w.origin.y--;
	}
	puts("PASS: cloth shared vertices, clipped quads, triangle order, UVs and shading");
}
