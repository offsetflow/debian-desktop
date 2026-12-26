#!/bin/sh
set -eu
conf=${1:-picom/picom.conf}
# dwm 负责平铺和交互。避免通用 geometry-change 动画与它竞争。
for setting in 'match = "border_width = 0"' 'corner-radius = 0;' \
    'unredir-if-possible = false;' 'blur-background = false;' \
    'blur-method = "dual_kawase";' 'blur-strength = 6;' \
    'wobbly-style = "curtain";' 'shadow = true;' 'use-damage = true;' \
    'vsync = true;' 'dithered-present = true;' \
    'crop-shadow-to-monitor = true;' 'use-ewmh-active-win = true;'; do
    grep -Fq "$setting" "$conf"
done
awk '/window_type = .tooltip./ { tip = 1 }
     tip && /opacity = 0[.]92;/ { found = 1 }
     /}/ { tip = 0 }
     END { exit !found }' "$conf"
if grep -q 'geometry-change' "$conf"; then exit 1; fi
for cls in DwmOverviewBackdrop DwmOverviewCard LumenWorkspace LumenPlayer LumenDrop LumenPointer i3lock; do
    grep -Fq "'$cls'" "$conf"
done
# 粒子只在关闭时启用，打开和隐藏有各自的动效。
grep -Fq 'preset = "appear"; scale = 0.955; duration = 0.18;' "$conf"
grep -Fq 'triggers = [ "hide" ]; preset = "disappear";' "$conf"
awk '/triggers = / { closing = index($0, "triggers = [ \"close\" ]") }
     /dust = / { if (!closing) exit 1; n++ }
     END { if (n != 1) exit 1 }' "$conf"
