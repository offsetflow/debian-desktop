#!/bin/sh
set -eu
dwm=${1:-suckless/dwm/dwm.c}
dir=$(dirname "$dwm")
overview="$dir/overview.h"

# 等比卡片由 XRender 在服务端生成，窗口仍由正常事件循环管理。
grep -Fq '#include "overview.h"' "$dwm"
grep -q 'XK_a,[[:space:]]*previewallwin' "$dir/config.def.h"
grep -q -- '-lXrender' "$dir/config.mk"
grep -Fq 'double ratio = MIN((double)maxw / c->w, (double)maxh / c->h);' "$overview"
grep -Fq 'thumbnail(xc, &requests[i], c, w, h, title)' "$overview"
# 一次提交整屏请求，收齐每个窗口的回复后再判断成功与否。
batch=$(sed -n '/^requestthumbnails(/,/^}/p' "$overview")
printf '%s\n' "$batch" | grep -Fq 'xcb_composite_name_window_pixmap_checked('
printf '%s\n' "$batch" | grep -Fq 'xcb_get_window_attributes('
printf '%s\n' "$batch" | grep -Fq 'xcb_get_geometry('
if printf '%s\n' "$batch" | grep -Eq '_reply\(|xcb_request_check\(|XGetWindowAttributes\('; then
    echo 'overview must not wait for replies while queuing thumbnails' >&2
    exit 1
fi
grep -Fq 'xcb_get_window_attributes_reply(' "$overview"
grep -Fq 'xcb_get_geometry_reply(' "$overview"
grep -Fq 'xcb_request_check(xc, request->name)' "$overview"
grep -q XRenderSetPictureTransform "$overview"
grep -q XRenderSetPictureFilter "$overview"
grep -q DwmOverviewBackdrop "$overview"
grep -q DwmOverviewCard "$overview"
grep -q XGrabKeyboard "$overview"
grep -q XK_Escape "$overview"
grep -q XK_Tab "$overview"
if grep -Eq 'X(Get|Put)Pixel|X(Unmap|Map)Window\(dpy, c->win' "$overview"; then
    echo 'overview must not copy pixels on CPU or hide live clients' >&2
    exit 1
fi
