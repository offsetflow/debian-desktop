"""Shared geometry and primary Polybar label metrics."""
import os
import re
from typing import NamedTuple


class Box(NamedTuple):
    x: int
    y: int
    w: int
    h: int

    def contains(self, x, y):
        return self.x <= x < self.x + self.w and self.y <= y < self.y + self.h

    @property
    def center(self):
        return self.x + self.w // 2, self.y + self.h // 2


def outputs():
    # Use Polybar's own snapshot, including virtual RandR monitors. A topology
    # change restarts the bars and supplies a fresh snapshot.
    for line in os.getenv('LUMEN_MONITORS', '').splitlines():
        m = re.match(r'^(.*?):\s*(\d+)x(\d+)([+-]\d+)([+-]\d+)', line)
        if m:
            yield m[1], Box(int(m[4]), int(m[5]), int(m[2]), int(m[3]))


def popup_top(y, scale, bar_height=None):
    """Use the rendered bar when available, otherwise its launch dimensions."""
    if bar_height is None:
        content = os.getenv('BAR_HEIGHT', f'{round(36*scale)}px').removesuffix('px')
        border = os.getenv('BAR_BORDER_BOTTOM_SIZE', f'{round(4*scale)}px').removesuffix('px')
        bar_height = int(content) + int(border) if content.isdigit() and border.isdigit() else round(40*scale)
    return y + bar_height + round(7*scale)


def workspace_spans(names, current, start, end, scale):
    # Xft metrics for system-mark, a mono icon and an unfocused empty number.
    # The 4K bar uses a pixel font, so its advances don't scale like the popups.
    origin, icon, number = (77, 56, 45) if scale > 1 else (41, 31, 25)
    widths = {i: number if label.isdigit() else icon
              for i, label in enumerate(names) if label or i == current}
    if current in widths:
        # Measure the active icon + short name from the actual underline.
        widths[current] = end - start
        x = start - sum(w for i, w in widths.items() if i < current)
    else:
        x = origin
    result = {}
    for idx, w in widths.items():
        result[idx] = (x, x + w)
        x += w
    return result
