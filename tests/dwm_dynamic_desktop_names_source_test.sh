#!/bin/sh
set -eu

repo_root="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
dwm_c="$repo_root/suckless/dwm/dwm.c"
config_h="$repo_root/suckless/dwm/config.def.h"

fail() {
    printf '%s\n' "FAIL: $*" >&2
    exit 1
}

grep -Fq 'typedef struct AppLabel AppLabel;' "$dwm_c"     || fail "missing AppLabel declaration"
grep -Fq 'static void getclientlabel(Client *c, char *label, size_t size);' "$dwm_c"     || fail "missing getclientlabel declaration"
grep -Fq 'getclientlabel(Client *c, char *label, size_t size)' "$dwm_c"     || fail "missing getclientlabel implementation"
grep -Fq 'static const AppLabel app_labels[]' "$config_h"     || fail "missing app label mapping"
grep -Fq '{ "St", "   Term  " }' "$config_h"     || fail "missing short terminal label"
grep -Fq '{ "Google-chrome", "   Chrome  " }' "$config_h"     || fail "missing padded Chrome label"
grep -Fq '{ "jetbrains-idea", "   IDEA  " }' "$config_h"     || fail "missing IDEA label"
grep -Fq '{ "jetbrains-clion", "   CLion  " }' "$config_h"     || fail "missing CLion label"
grep -Fq '{ "Com.follow.clash", "   FlClash  " }' "$config_h"     || fail "missing FlClash label"
grep -Fq '{ "Code", "   Code  " }' "$config_h"     || fail "missing Code label"

# Polybar uses the complete EWMH name as its key, including padding. Aliases
# must share one entry so inactive icons cannot silently fall back to a PC.
python3 - "$config_h" "$repo_root/polybar/config.ini" <<'PY'
from pathlib import Path
import re
import sys

header, bar = [Path(p).read_text() for p in sys.argv[1:]]
table = header.split('static const AppLabel app_labels[] = {', 1)[1].split('};', 1)[0]
pairs = re.findall(r'\{ "([^"]+)", "(  [^"]+  )" \}', table)
assert pairs and len({k.lower() for k, v in pairs}) == len(pairs), 'duplicate WM_CLASS'
icons = re.findall(r'^icon-(\d+) = "(.*?);(.*)"$', bar, re.M)
assert [int(i) for i, _, _ in icons] == list(range(len(icons))), 'Polybar icon list has gaps'
mapping = {name: icon for _, name, icon in icons}
assert len(mapping) == len(icons), 'duplicate workspace label'
for name in {v for _, v in pairs}:
    glyph = name.strip().split()[0]
    assert mapping.get(name) == ' %{T5}' + glyph + '%{T-} ', name
assert mapping['\u200b'] == '%{O0}'
PY
grep -Fq 'char desktopnames[desktops][DESKTOPNAMELEN];' "$dwm_c"     || fail "desktop names should use bounded per-desktop buffers"
grep -Fq 'for (c = m->stack; c; c = c->snext)' "$dwm_c"     || fail "desktop labels should follow focus-stack order"
grep -Fq 'if (c->tags & (1U << tag))' "$dwm_c"     || fail "desktop labels should select clients by tag"
grep -Fq 'memset(desktopnames, 0, sizeof desktopnames);' "$dwm_c"     || fail "empty tags should start with empty names"
grep -Fq 'snprintf(desktopnames[desktop], DESKTOPNAMELEN, "\xE2\x80\x8B");' "$dwm_c" \
    || fail "empty tags should use a zero-width EWMH name instead of Polybar numeric fallback"

focus_body="$(sed -n '/^focus(Client \*c)/,/^}/p' "$dwm_c")"
printf '%s\n' "$focus_body" | grep -Fq 'setdesktopnames();'     || fail "focus changes should refresh desktop names"

printf '%s\n' "OK: dwm publishes dynamic occupied-tag labels"
