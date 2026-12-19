"""Bounded, process-local FIFO shared by microphone overlay producers."""
import threading
import time
from collections import deque


class MicTicker:
    _lock = threading.Lock()
    _queue = deque()
    _current = None
    _current_text = ''
    _started = 0.0
    _last_song = None
    _recent_songs = {}
    SONG_COOLDOWN = 600
    MAX_PENDING = 64
    _target = None
    _generation = 0
    _translated = {}
    _transcript = ('', 0.0)
    MAX_BATCH = 16
    TRANSLATION_CACHE_SIZE = 256

    @staticmethod
    def _song_key(song):
        return tuple((field or '').strip().casefold() for field in song[:2])

    @classmethod
    def enqueue(cls, text, repeats=1, *, song=None):
        if not isinstance(text, str) or not text.strip() or len(text) > 300 or any(c in text for c in '\r\n\x00'):
            raise ValueError('Invalid ticker text')
        if not isinstance(repeats, int) or isinstance(repeats, bool) or not 1 <= repeats <= 2:
            raise ValueError('Invalid ticker repeat count')
        with cls._lock:
            if song is not None:
                key = cls._song_key(song)
                now = time.monotonic()
                cls._recent_songs = {k: expiry for k, expiry in cls._recent_songs.items() if expiry > now}
                if key in cls._recent_songs:
                    return
                if cls._current and cls._current[1] and cls._song_key(cls._current[1]) == key:
                    return
                if any(track and cls._song_key(track) == key for _, track in cls._queue):
                    return
            if len(cls._queue) + repeats > cls.MAX_PENDING:
                raise ValueError('Ticker queue is full')
            cls._queue.extend([(text, song)] * repeats)

    @classmethod
    def snapshot(cls, now=None):
        now = time.monotonic() if now is None else now
        with cls._lock:
            if cls._current is None and cls._queue:
                original = cls._queue[0][0]
                if cls._target and original not in cls._translated:
                    return '', cls._started
                cls._current = cls._queue.popleft()
                cls._current_text = cls._translated.get(original, original)
                cls._started = now
            return cls._current_text if cls._current else '', cls._started

    @classmethod
    def set_translation_target(cls, target):
        with cls._lock:
            if target != cls._target:
                cls._target = target
                cls._generation += 1
                cls._translated.clear()
                cls._transcript = ('', 0.0)

    @classmethod
    def translation_target(cls):
        with cls._lock:
            return cls._target

    @classmethod
    def transcript_for_display(cls, text, now=None):
        """Offer only the latest visible transcript; never translate in a renderer thread."""
        with cls._lock:
            if not cls._target:
                return text
            now = time.monotonic() if now is None else now
            text = ' '.join(text.replace('\x00', '').split())[:300]
            cls._transcript = (text, now)
            return cls._translated.get(text, '')

    @classmethod
    def translation_batch(cls, now=None):
        now = time.monotonic() if now is None else now
        with cls._lock:
            if not cls._target:
                return None
            transcript, shown_at = cls._transcript
            texts = dict.fromkeys(text for text, _ in cls._queue if text not in cls._translated)
            if transcript and now - shown_at < 1 and transcript not in cls._translated:
                # Reserve one slot for the latest transcript even during a backlog.
                texts = {transcript: None} | texts
            if texts:
                return cls._generation, cls._target, tuple(texts)[:cls.MAX_BATCH]
            return None

    @classmethod
    def finish_translation(cls, generation, originals, translations):
        with cls._lock:
            if generation != cls._generation:
                return
            for original, translated in zip(originals, translations, strict=True):
                clean = ' '.join(translated.replace('\x00', '').split())[:300]
                cls._translated[original] = clean or original
            while len(cls._translated) > cls.TRANSLATION_CACHE_SIZE:
                del cls._translated[next(iter(cls._translated))]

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
            if cls._current[1] is not None:
                cls._recent_songs[cls._song_key(cls._current[1])] = time.monotonic() + cls.SONG_COOLDOWN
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

    def pause(self, now):
        """Keep the scroll position while the desktop element is hidden."""
        self.last_frame = now
