#!/bin/sh
set -eu

DWM_C=${1:-suckless/dwm/dwm.c}
CONFIG_H="$(dirname "$DWM_C")/config.def.h"

# 最小 gaps：配置、开关和统一调整函数必须存在。
grep -q "static const unsigned int gappih" "$CONFIG_H"
grep -q "static const unsigned int gappiv" "$CONFIG_H"
grep -q "static const unsigned int gappoh" "$CONFIG_H"
grep -q "static const unsigned int gappov" "$CONFIG_H"
grep -q "static const int smartgaps" "$CONFIG_H"
grep -q "static void togglegaps(const Arg \*arg);" "$DWM_C"
grep -q "static void incrgaps(const Arg \*arg);" "$DWM_C"
grep -q "XK_g,[[:space:]]*togglegaps" "$CONFIG_H"

# 单窗口平铺时必须统一关闭 gaps 与边框。
grep -q "static unsigned int numtiledvisible(Monitor \*m);" "$DWM_C"
grep -q "static int fillsworkarea(const Client \*c);" "$DWM_C"
grep -q "static int shouldhideborder(Client \*c);" "$DWM_C"
grep -q "static void syncborder(Client \*c);" "$DWM_C"
grep -q "^syncborder(Client \*c)" "$DWM_C"
grep -q "XConfigureWindow(dpy, c->win, CWBorderWidth, &wc);" "$DWM_C"
grep -q "^numtiledvisible(Monitor \*m)" "$DWM_C"
grep -q "^fillsworkarea(const Client \*c)" "$DWM_C"
grep -q "^shouldhideborder(Client \*c)" "$DWM_C"
grep -q "c->isfloating || !c->mon->lt" "$DWM_C"
grep -q "c->x == c->mon->wx" "$DWM_C"
grep -q "c->y == c->mon->wy" "$DWM_C"
grep -q "c->w == c->mon->ww" "$DWM_C"
grep -q "c->h == c->mon->wh" "$DWM_C"
grep -q "fillsworkarea(c)" "$DWM_C"
grep -q "XSetWindowBorder(dpy, c->win, shouldhideborder(c)" "$DWM_C"
grep -q "syncborder(c);" "$DWM_C"

# Compile the actual layout callbacks with a fake resize sink. Check output
# coordinates, single-window borders and traversal counts without X11.
tmp=$(mktemp -d)
trap 'rm -f "$tmp/layouts"; rmdir "$tmp"' EXIT
cc -std=c99 -pedantic -Wall -Wextra -Werror -I"$(dirname "$DWM_C")" \
    "$(dirname "$0")/dwm_layout_test.c" -lm -o "$tmp/layouts"
"$tmp/layouts"
