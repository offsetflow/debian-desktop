#!/bin/sh
set -eu
dwm=${1:-suckless/dwm/dwm.c}
dir=$(dirname "$dwm")
overview="$dir/overview.h"
images="$dir/overview_thumbnails.h"
grep -Fq '#include "overview_thumbnails.h"' "$overview"

# 等比卡片由 XRender 在服务端生成，窗口仍由正常事件循环管理。
grep -Fq '#include "overview.h"' "$dwm"
grep -q 'XK_a,[[:space:]]*previewallwin' "$dir/config.def.h"
grep -q -- '-lXrender' "$dir/config.mk"
grep -Fq 'double ratio = MIN((double)w / s->width, (double)h / s->height);' "$images"
grep -Fq 'thumbnail(&previews.cards[i])' "$images"
# 一次提交整屏请求，收齐每个窗口的回复后再判断成功与否。
batch=$(sed -n '/^requestthumbnails(/,/^}/p' "$images")
printf '%s\n' "$batch" | grep -Fq 'xcb_composite_name_window_pixmap_checked('
printf '%s\n' "$batch" | grep -Fq 'xcb_get_window_attributes('
printf '%s\n' "$batch" | grep -Fq 'xcb_get_geometry('
if printf '%s\n' "$batch" | grep -Eq '_reply\(|xcb_request_check\(|XGetWindowAttributes\('; then
    echo 'overview must not wait for replies while queuing thumbnails' >&2
    exit 1
fi
grep -Fq 'xcb_get_window_attributes_reply(' "$images"
grep -Fq 'xcb_get_geometry_reply(' "$images"
grep -Fq 'xcb_request_check(xc, request->name)' "$images"
grep -q XRenderSetPictureTransform "$images"
grep -q XRenderSetPictureFilter "$images"
grep -q DwmOverviewBackdrop "$overview"
grep -q DwmOverviewCard "$overview"
grep -q XGrabKeyboard "$overview"
grep -q XK_Escape "$overview"
grep -q XK_Tab "$overview"
if grep -Eq 'X(Get|Put)Pixel|X(Unmap|Map)Window\(dpy, c->win' "$overview" "$images"; then
    echo 'overview must not copy pixels on CPU or hide live clients' >&2
    exit 1
fi

grep -q 'XCB_DAMAGE_REPORT_LEVEL_NON_EMPTY' "$images"
grep -q 'xcb_damage_subtract' "$images"
grep -q 'xcb_disconnect' "$images"
grep -q 'DwmOverviewFrame' "$dir/overview_ui.h"
# 分钟切换只恢复时钟区域，不能重采样壁纸或清空整张背景。
clock=$(sed -n '/^refreshclock(/,/^}/p' "$dir/overview_ui.h")
printf '%s\n' "$clock" | grep -Fq 'cairo_clip('
printf '%s\n' "$clock" | grep -Fq 'XClearArea('
if printf '%s\n' "$clock" | grep -Eq 'paintdeck\(|miniwall\(|XClearWindow\('; then
    echo 'clock tick must only invalidate the clock region' >&2
    exit 1
fi
grep -Fq 'refreshclock(overviewmon, wall)' "$overview"
grep -q 'WMDelete' "$overview"
! grep -q 'XKillClient(' "$overview" "$images"
