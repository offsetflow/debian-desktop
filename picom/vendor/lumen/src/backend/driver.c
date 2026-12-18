// SPDX-License-Identifier: MPL-2.0
// Copyright (c) Yuxuan Shui <yshuiv7@gmail.com>
#include <stdlib.h>
#include <string.h>

#include <xcb/randr.h>
#include <xcb/xcb.h>

#include "common.h"
#include "compiler.h"
#include "log.h"

#include "driver.h"

static double mode_refresh_rate(const xcb_randr_mode_info_t *mode) {
	double vtotal = mode->vtotal;
	if (mode->mode_flags & XCB_RANDR_MODE_FLAG_DOUBLE_SCAN) {
		vtotal *= 2;
	}
	if (mode->mode_flags & XCB_RANDR_MODE_FLAG_INTERLACE) {
		vtotal /= 2;
	}
	if (mode->htotal == 0 || vtotal == 0) {
		return 0;
	}
	return (double)mode->dot_clock / ((double)mode->htotal * vtotal);
}

bool find_sync_output(xcb_connection_t *c, xcb_window_t root, const char *wanted,
                      struct sync_output *out) {
	*out = (struct sync_output){0};
	auto res = xcb_randr_get_screen_resources_current_reply(
	    c, xcb_randr_get_screen_resources_current(c, root), NULL);
	if (res == NULL) {
		return false;
	}
	auto primary_reply =
	    xcb_randr_get_output_primary_reply(c, xcb_randr_get_output_primary(c, root), NULL);
	xcb_randr_output_t primary = primary_reply ? primary_reply->output : XCB_NONE;
	free(primary_reply);

	auto modes = xcb_randr_get_screen_resources_current_modes(res);
	int nmodes = xcb_randr_get_screen_resources_current_modes_length(res);
	auto crtcs = xcb_randr_get_screen_resources_current_crtcs(res);
	int ncrtcs = xcb_randr_get_screen_resources_current_crtcs_length(res);

	int lit = 0;
	double min_refresh = 0, max_refresh = 0;
	bool best_is_primary = false, best_is_wanted = false;
	for (int i = 0; i < ncrtcs; i++) {
		auto crtc = xcb_randr_get_crtc_info_reply(
		    c, xcb_randr_get_crtc_info(c, crtcs[i], res->config_timestamp), NULL);
		if (crtc == NULL) {
			continue;
		}
		if (crtc->mode == XCB_NONE || crtc->num_outputs == 0) {
			free(crtc);
			continue;
		}
		double refresh = 0;
		for (int j = 0; j < nmodes; j++) {
			if (modes[j].id == crtc->mode) {
				refresh = mode_refresh_rate(&modes[j]);
				break;
			}
		}
		if (lit == 0 || refresh < min_refresh) {
			min_refresh = refresh;
		}
		if (lit == 0 || refresh > max_refresh) {
			max_refresh = refresh;
		}
		lit++;

		auto outputs = xcb_randr_get_crtc_info_outputs(crtc);
		for (int j = 0; j < crtc->num_outputs; j++) {
			auto output = xcb_randr_get_output_info_reply(
			    c, xcb_randr_get_output_info(c, outputs[j], res->config_timestamp),
			    NULL);
			if (output == NULL) {
				continue;
			}
			char name[sizeof(out->name)];
			int name_len = xcb_randr_get_output_info_name_length(output);
			if (name_len >= (int)sizeof(name)) {
				name_len = (int)sizeof(name) - 1;
			}
			memcpy(name, xcb_randr_get_output_info_name(output), (size_t)name_len);
			name[name_len] = '\0';
			free(output);

			bool is_wanted = wanted != NULL && strcmp(wanted, name) == 0;
			bool is_primary = outputs[j] == primary;
			bool better;
			if (!out->valid) {
				better = true;
			} else if (best_is_wanted || is_wanted) {
				better = is_wanted && !best_is_wanted;
			} else if (refresh > out->refresh + 0.5 || refresh < out->refresh - 0.5) {
				better = refresh > out->refresh;
			} else if (is_primary != best_is_primary) {
				better = is_primary;
			} else {
				better = (uint32_t)crtc->width * crtc->height >
				         (uint32_t)out->width * out->height;
			}
			if (better) {
				out->valid = true;
				memcpy(out->name, name, sizeof(name));
				out->x = crtc->x;
				out->y = crtc->y;
				out->width = crtc->width;
				out->height = crtc->height;
				out->refresh = refresh;
				best_is_primary = is_primary;
				best_is_wanted = is_wanted;
			}
		}
		free(crtc);
	}
	free(res);
	out->multi_head = lit > 1;
	out->mixed_refresh = max_refresh - min_refresh > 0.5;
	if (wanted != NULL && out->valid && !best_is_wanted) {
		log_warn("No lit output is called \"%s\", using %s for vblank timing.", wanted,
		         out->name);
	}
	return out->valid;
}

/// Apply driver specified global workarounds. It's safe to call this multiple times.
void apply_driver_workarounds(struct session *ps, enum driver driver) {
	if (driver & DRIVER_NVIDIA) {
		ps->o.xrender_sync_fence = true;
	}
	if ((driver & DRIVER_NVIDIA) && !ps->sync_output.valid) {
		// With several monitors, NVIDIA's OpenGL syncs buffer swaps to one of them
		// only: by default the first, whatever its refresh rate. On a 60 Hz + 75 Hz
		// (or 144 Hz) desk the fast monitor then shows 60 frames per second, and
		// windows judder when they are dragged across it. Unless the user chose a
		// monitor, pick the fastest one. This must happen before the OpenGL context
		// is created, which is why it's done the first time we're called.
		const char *chosen = getenv("__GL_SYNC_DISPLAY_DEVICE");
		if (find_sync_output(ps->c.c, ps->c.screen_info->root, chosen,
		                     &ps->sync_output) &&
		    ps->sync_output.multi_head) {
			if (chosen == NULL) {
				setenv("__GL_SYNC_DISPLAY_DEVICE", ps->sync_output.name, 1);
			}
			log_info("Syncing to %s, %.2f Hz (%s). Set __GL_SYNC_DISPLAY_DEVICE "
			         "to choose another monitor.",
			         ps->sync_output.name, ps->sync_output.refresh,
			         chosen ? "set by __GL_SYNC_DISPLAY_DEVICE"
			                : "the fastest monitor");
		}
	}
}

enum vblank_scheduler_type choose_vblank_scheduler(enum driver driver attr_unused) {
	enum vblank_scheduler_type type = VBLANK_SCHEDULER_PRESENT;
#ifdef CONFIG_OPENGL
	if (driver & DRIVER_NVIDIA) {
		type = VBLANK_SCHEDULER_SGI_VIDEO_SYNC;
	}
#endif
	return type;
}

enum driver detect_driver(xcb_connection_t *c, backend_t *backend_data, xcb_window_t window) {
	enum driver ret = 0;
	// First we try doing backend agnostic detection using RANDR
	// There's no way to query the X server about what driver is loaded, so RANDR is
	// our best shot.
	auto randr_version = xcb_randr_query_version_reply(
	    c, xcb_randr_query_version(c, XCB_RANDR_MAJOR_VERSION, XCB_RANDR_MINOR_VERSION),
	    NULL);
	if (randr_version &&
	    (randr_version->major_version > 1 || randr_version->minor_version >= 4)) {
		auto r = xcb_randr_get_providers_reply(
		    c, xcb_randr_get_providers(c, window), NULL);
		if (r == NULL) {
			log_warn("Failed to get RANDR providers");
			free(randr_version);
			return 0;
		}

		auto providers = xcb_randr_get_providers_providers(r);
		for (auto i = 0; i < xcb_randr_get_providers_providers_length(r); i++) {
			auto r2 = xcb_randr_get_provider_info_reply(
			    c, xcb_randr_get_provider_info(c, providers[i], r->timestamp), NULL);
			if (r2 == NULL) {
				continue;
			}
			if (r2->num_outputs == 0) {
				free(r2);
				continue;
			}

			auto name_len = xcb_randr_get_provider_info_name_length(r2);
			assert(name_len >= 0);
			auto name =
			    strndup(xcb_randr_get_provider_info_name(r2), (size_t)name_len);
			if (strcasestr(name, "modesetting") != NULL) {
				ret |= DRIVER_MODESETTING;
			} else if (strcasestr(name, "Radeon") != NULL) {
				// Be conservative, add both radeon drivers
				ret |= DRIVER_AMDGPU | DRIVER_RADEON;
			} else if (strcasestr(name, "NVIDIA") != NULL) {
				ret |= DRIVER_NVIDIA;
			} else if (strcasestr(name, "nouveau") != NULL) {
				ret |= DRIVER_NOUVEAU;
			} else if (strcasestr(name, "Intel") != NULL) {
				ret |= DRIVER_INTEL;
			}
			free(name);
			free(r2);
		}
		free(r);
	}
	free(randr_version);

	// If the backend supports driver detection, use that as well
	if (backend_data && backend_data->ops.detect_driver) {
		ret |= backend_data->ops.detect_driver(backend_data);
	}
	return ret;
}
