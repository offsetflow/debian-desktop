// SPDX-License-Identifier: MPL-2.0
// Copyright (c) Yuxuan Shui <yshuiv7@gmail.com>

#include <libconfig.h>
#include <stdbool.h>

#include "config.h"
#include "preset.h"
#include "script.h"

extern struct {
	const char *name;
	bool (*func)(struct win_script *output, config_setting_t *setting);
} win_script_presets[];

bool win_script_parse_preset(struct win_script *output, config_setting_t *setting) {
	const char *preset = NULL;
	if (!config_setting_lookup_string(setting, "preset", &preset)) {
		log_error("Missing preset name in script");
		return false;
	}
	for (unsigned i = 0; win_script_presets[i].name; i++) {
		if (strcmp(preset, win_script_presets[i].name) == 0) {
			log_debug("Using animation preset: %s", preset);
			// A bundled preset can predate new outputs (e.g. Lumen dust).
			// Match script_compile: unset outputs are -1, not slot 0, which
			// holds opacity in the appear preset.
			for (int slot = 0; slot < NUM_OF_WIN_SCRIPT_OUTPUTS; ++slot) {
				output->output_indices[slot] = -1;
			}
			return win_script_presets[i].func(output, setting);
		}
	}
	log_error("Unknown preset: %s", preset);
	return false;
}
