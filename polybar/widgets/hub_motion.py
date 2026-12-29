"""Dashboard transitions in logical coordinates, independent of GTK and frame rate."""
from layout import Box

METERS = ('audio', 'brightness')
PAGE_TIME = .26
METER_TIME = .15


def ease(elapsed, duration):
    return 1 - (1 - min(1, max(0, elapsed / duration)))**3


class HubMotion:
    """Sample from the current visual state when a transition is interrupted."""

    def __init__(self):
        self.cards = {}
        self._settled = {}
        self._origins = {}
        self._opening = False
        self._start = None
        self._meters = {}
        self._values = {}

    @property
    def moving_page(self):
        return self._start is not None

    @property
    def active(self):
        return self.moving_page or bool(self._meters)

    def show(self, cards, now, *, animate, relocate=False):
        # The filmstrip and dashboard have different coordinate systems.
        # A compositor-driven first frame must already be fully opaque.
        opening = not self.cards or relocate
        self._origins = self.sample(now)[0] if animate and not opening else {}
        self.cards = cards
        # The enlarged dial stays on top. Build the paint order only on a
        # page change, also reusing it for hover, clock and meter updates.
        self._settled = {k: (cards[k], 1) for k in sorted(cards, key=lambda name: name == 'clock')}
        self._opening = opening
        self._start = now if animate else None

    def sample(self, now):
        """Return read-only bottom-to-top layers and the background opacity."""
        t = ease(now-self._start, PAGE_TIME) if self.moving_page else 1
        if t == 1:
            return self._settled, 1
        result = {}
        for key, (old, alpha) in self._origins.items():
            if key not in self.cards:
                result[key] = old, alpha*(1-t)
        for key, (box, _) in self._settled.items():
            if key in self._origins:
                old, alpha = self._origins[key]
            else:
                old, alpha = Box(box.x, box.y+10, box.w, box.h), 0
            result[key] = Box(*(a+(b-a)*t for a, b in zip(old, box))), alpha+(1-alpha)*t
        return result, t if self._opening else 1

    def update(self, values, now):
        changed = {k for k, v in values.items() if self._values.get(k) != v}
        for name in changed.intersection(METERS):
            if values[name] is None:
                self._meters.pop(name, None)
            else:
                self._meters[name] = self.level(name, now), values[name], now
        if changed:
            self._values = values.copy()
        return changed

    def level(self, name, now):
        if name not in self._meters:
            return self._values.get(name) or 0
        start, target, when = self._meters[name]
        return start + (target-start)*ease(now-when, METER_TIME)

    def advance(self, now):
        """Include each meter's final frame even if the next tick is late."""
        dirty = tuple(self._meters)
        for name in dirty:
            if now >= self._meters[name][2] + METER_TIME:
                del self._meters[name]
        if self.moving_page and now >= self._start + PAGE_TIME:
            self._start = None
            self._origins = {}
        return dirty
