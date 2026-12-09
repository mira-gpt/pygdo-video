"""Shared ticker geometry and commentary visibility for both video renderers."""

GOLDEN_SMALL = (3 - 5 ** 0.5) / 2
COMMENTARY_SPEED = 60.0
COMMENTARY_MAX_SPEED = 120.0
COMMENTARY_FADE_SECONDS = .7


def thoughts_visible(text, activity):
    return bool(text) or activity == 'active'


class OpacityFade:
    def __init__(self, initial=0.0):
        self._changed = 0.0
        self._from = initial
        self._to = initial

    def frame(self, visible, now):
        until = self._changed + COMMENTARY_FADE_SECONDS
        progress = 1.0 if now >= until else max(0.0, now - self._changed) / COMMENTARY_FADE_SECONDS
        alpha = self._from + (self._to - self._from) * progress
        target = 1.0 if visible else 0.0
        if target != self._to:
            self._changed, self._from, self._to = now, alpha, target
        return alpha


class ThoughtsFade:
    def __init__(self):
        self.content = None
        self._opacity = OpacityFade()

    def frame(self, content, now):
        alpha = self._opacity.frame(bool(content), now)
        if content:
            self.content = content
        elif not alpha:
            self.content = None
        return self.content, alpha


def commentary_speed(pending):
    """Add 10 pixels/second per waiting message, up to a readable cap."""
    return min(COMMENTARY_MAX_SPEED, COMMENTARY_SPEED + max(0, pending) * 10.0)


def ticker_bounds(width):
    """Leave the larger golden-ratio section to the left of the ticker."""
    right = max(0, width - 12)
    return max(0, right - round(width * GOLDEN_SMALL)), right


def next_message_x(width, current_width, offset, elapsed, separator_width):
    """Quickly catch up from the right, never overlapping the current text."""
    moving_in = width - max(0.0, elapsed - 2.0) * 120.0
    after_current = current_width - offset + separator_width
    return max(0.0, after_current, moving_in)
