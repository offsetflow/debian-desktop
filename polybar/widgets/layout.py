"""Shared geometry and primary Polybar label metrics."""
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


def workspace_spans(names, current, start, end, scale):
    # The opaque underline is measured in the bar's own window. This handles
    # variable application names, the user's font overrides and two screens.
    widths = {}
    for idx, label in enumerate(names):
        if not label and idx != current:
            continue
        mark = label.strip()[:1]
        widths[idx] = round((30 if mark in ('', '', '', '') else 32) * scale)
    if current in widths:
        widths[current] = end - start
        x = start - sum(w for i, w in widths.items() if i < current)
    else:
        x = start
    result = {}
    for idx, w in widths.items():
        result[idx] = (x, x + w)
        x += w
    return result
