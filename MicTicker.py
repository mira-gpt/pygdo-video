"""Bounded, process-local FIFO shared by microphone overlay producers."""
import threading
import time
from collections import deque


class MicTicker:
    _lock = threading.Lock()
    _queue = deque()
    _current = None
    _started = 0.0
    _last_song = None
    MAX_PENDING = 64

    @classmethod
    def enqueue(cls, text, repeats=1, *, song=None):
        if not isinstance(text, str) or not text.strip() or len(text) > 300 or any(c in text for c in '\r\n\x00'):
            raise ValueError('Invalid ticker text')
        if not isinstance(repeats, int) or isinstance(repeats, bool) or not 1 <= repeats <= 2:
            raise ValueError('Invalid ticker repeat count')
        with cls._lock:
            if len(cls._queue) + repeats > cls.MAX_PENDING:
                raise ValueError('Ticker queue is full')
            cls._queue.extend([(text, song)] * repeats)

    @classmethod
    def snapshot(cls, now=None):
        now = time.monotonic() if now is None else now
        with cls._lock:
            if cls._current is None and cls._queue:
                cls._current = cls._queue.popleft()
                cls._started = now
            return cls._current[0] if cls._current else '', cls._started

    @classmethod
    def _remember_song(cls):
        if cls._current[1] is not None:
            cls._last_song = cls._current[1]

    @classmethod
    def shown(cls, started):
        """Remember music only after a renderer has drawn the matching item."""
        with cls._lock:
            if cls._current is not None and started == cls._started:
                cls._remember_song()

    @classmethod
    def last_song(cls):
        with cls._lock:
            return cls._last_song

    @classmethod
    def finish(cls, started):
        """Advance only on a renderer acknowledgement for the current item."""
        with cls._lock:
            if cls._current is None or started != cls._started:
                return False
            cls._remember_song()
            cls._current = None
            return True


def ticker_offset(started, now, speed=30.0):
    """Give readers two seconds before scrolling at the selected speed."""
    return max(0.0, now - started - 2.0) * speed


def ticker_finished(started, now, rendered_width, speed=30.0):
    return now - started >= 6.0 and ticker_offset(started, now, speed) >= rendered_width


class TickerScroll:
    """Count rendered time, not time spent with a stopped/hidden renderer."""
    def __init__(self, speed=30.0):
        self.speed = speed
        self.min_duration = 6.0
        self.started = None
        self.last_frame = None
        self.elapsed = 0.0
        self.offset = 0.0

    def frame(self, started, now, rendered_width):
        if started != self.started:
            self.started, self.last_frame, self.elapsed, self.offset = started, now, 0.0, 0.0
        else:
            delta = max(0.0, now - self.last_frame)
            # A gap means rendering stopped; do not skip an unseen section.
            if delta <= .5:
                previous = self.elapsed
                self.elapsed += delta
                moving_time = max(0.0, self.elapsed - 2.0) - max(0.0, previous - 2.0)
                self.offset += moving_time * self.speed
            self.last_frame = now
        return self.offset, self.elapsed >= self.min_duration and self.offset >= rendered_width
