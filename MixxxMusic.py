"""Play back offline Mixxx visual analysis on the deck's transport clock."""
import asyncio
from bisect import bisect_right
from collections import OrderedDict
from dataclasses import dataclass
import json
import math
from pathlib import Path
import threading
import time

from gdo.audio.mixxx_socket import mixxx_visual_events
from gdo.base.Application import Application


SCORE_US = 2_400_000
MAX_ANALYSIS_BYTES = 16 * 1024 * 1024


def _number(value):
    return type(value) in (float, int) and -1e15 <= value <= 1e15


@dataclass(frozen=True)
class MusicAnalysis:
    start_us: int
    step_us: int
    frames: bytes
    beats: tuple
    beats_per_bar: int
    notes: tuple
    note_starts: tuple

    @classmethod
    def parse(cls, raw):
        if not isinstance(raw, dict) or raw.get('version') != 1:
            raise ValueError('unsupported Mixxx analysis')
        visual = raw.get('visuals', {})
        if not isinstance(visual, dict):
            raise ValueError('invalid visuals')
        start, step = visual.get('start_us', 0), visual.get('step_us', 10_000)
        if type(start) is not int or type(step) is not int or start < 0 or step <= 0:
            raise ValueError('invalid visual timestamps')
        frames = bytearray()
        for frame in visual.get('frames', []):
            if not isinstance(frame, list) or len(frame) != 3 or any(
                    type(value) is not int or not 0 <= value <= 255 for value in frame):
                raise ValueError('invalid visual frame')
            frames.extend(frame)
        grid = raw.get('bar_grid', {})
        beats = tuple(grid.get('beat_timestamps_us', []))
        if any(type(beat) is not int or beat < 0 for beat in beats) or any(
                left >= right for left, right in zip(beats, beats[1:])):
            raise ValueError('invalid beat grid')
        meter = grid.get('beats_per_bar', 4)
        if type(meter) is not int or not 1 <= meter <= 32:
            raise ValueError('invalid meter')
        notes = []
        for item in raw.get('notes', []):
            begin, end, pitch = item.get('start_s'), item.get('end_s'), item.get('midi_note')
            if not (_number(begin) and _number(end) and 0 <= begin < end and
                    type(pitch) is int and 0 <= pitch <= 127):
                raise ValueError('invalid melody note')
            notes.append((round(begin * 1_000_000), round(end * 1_000_000), pitch))
        notes.sort()
        if not (frames or beats or notes):
            raise ValueError('empty Mixxx analysis')
        return cls(start, step, bytes(frames), beats, meter, tuple(notes),
                   tuple(note[0] for note in notes))

    def levels(self, position):
        frame = (position - self.start_us) / self.step_us
        index = math.floor(frame)
        count = len(self.frames) // 3
        if not 0 <= index < count:
            return (0., 0., 0.)
        left, right = index * 3, min(index + 1, count - 1) * 3
        progress = frame - index
        return tuple((self.frames[left + band] * (1 - progress) +
                      self.frames[right + band] * progress) / 255 for band in range(3))

    def score(self, position):
        end = bisect_right(self.note_starts, position)
        begin = max(end - 16, bisect_right(self.note_starts, position - SCORE_US))
        if begin and self.notes[begin - 1][1] > position and end - begin < 16:
            begin -= 1
        return [(pitch, max(0., 1 - (position - start) / SCORE_US), position < finish)
                for start, finish, pitch in self.notes[begin:end]]


@dataclass(frozen=True)
class DeckClock:
    identity: tuple
    position_us: float
    rate: float
    weight: float
    analysis: MusicAnalysis
    anchored_at: float
    duration_us: float


class MixxxMusic:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.closed = threading.Event()
        self.decks = ()
        self.cache = OrderedDict()
        self.anchors = {}
        self._loop = self._task = None
        self.last = None
        self.sequence = 0
        self.kind = 'unknown'
        self.thread = threading.Thread(target=lambda: asyncio.run(self._listen()),
                                       daemon=True, name='duck-mixxx-clock')
        self.thread.start()

    def _analysis(self, track, now):
        if track in self.cache:
            checked, signature, analysis = self.cache[track]
            self.cache.move_to_end(track)
            if now - checked < 1:
                return analysis
        else:
            signature, analysis = None, None
        sidecar = Path(track + '.mixxx.json')
        try:
            if not sidecar.is_absolute() or not sidecar.is_file():
                raise ValueError('missing analysis sidecar')
            stat = sidecar.stat()
            signature_now = stat.st_mtime_ns, stat.st_size
            if signature_now != signature:
                analysis = None
                signature = signature_now
                with sidecar.open('rb') as stream:
                    data = stream.read(MAX_ANALYSIS_BYTES + 1)
                if len(data) > MAX_ANALYSIS_BYTES:
                    raise ValueError('analysis too large')
                analysis = MusicAnalysis.parse(json.loads(data))
        except (OSError, ValueError, AttributeError, TypeError, RecursionError):
            analysis = None
        self.cache[track] = now, signature, analysis
        while len(self.cache) > 8:
            self.cache.popitem(last=False)
        return analysis

    def _clocks(self, state, now):
        cross = state.get('crossfader', 0)
        cross = max(-1, min(1, cross)) if _number(cross) else 0
        clocks = []
        for deck in state['decks'][:4]:
            if not isinstance(deck, dict) or deck.get('playing') is not True:
                continue
            track, position = deck.get('path'), deck.get('position_us')
            number, duration = deck.get('deck'), deck.get('duration_us')
            if not isinstance(track, str) or type(number) is not int or not _number(duration):
                continue
            identity = number, track
            if _number(position):
                self.anchors[identity] = position, now
            elif identity in self.anchors:
                position, _ = self.anchors[identity]
            else:
                continue
            _, anchored_at = self.anchors[identity]
            volume, rate = deck.get('volume', 1), deck.get('rate', 1)
            if not _number(volume) or not _number(rate):
                continue
            orient = deck.get('orientation')
            side = 1 - max(0, cross) if orient == 0 else 1 + min(0, cross) if orient == 2 else 1
            weight = max(0, min(1, volume)) * side
            if weight < .01:
                continue
            if analysis := self._analysis(track, now):
                clocks.append(DeckClock(identity, position, rate, weight, analysis, anchored_at, duration))
        active = {(deck.get('deck'), deck.get('path')) for deck in state['decks'][:4]
                  if isinstance(deck, dict) and deck.get('playing') is True and
                  type(deck.get('deck')) is int and isinstance(deck.get('path'), str)}
        self.anchors = {key: value for key, value in self.anchors.items() if key in active}
        return tuple(clocks)

    async def _listen(self):
        self._loop = asyncio.get_running_loop()
        self._task = asyncio.current_task()
        try:
            while not self.closed.is_set():
                try:
                    async for state in mixxx_visual_events(self.path):
                        now = time.monotonic()
                        clocks = self._clocks(state, now)
                        with self.lock:
                            self.decks = clocks
                        loop = Application.LOOP
                        bus = getattr(Application, 'EVENTS', None)
                        if bus and loop and loop.is_running():
                            loop.call_soon_threadsafe(
                                lambda payload=state, target=loop, events=bus: target.create_task(
                                    events.publish('dj.transport', payload)))
                except (OSError, ValueError, RuntimeError):
                    pass
                with self.lock:
                    self.decks = ()
                self.anchors.clear()
                await asyncio.sleep(.5)
        except asyncio.CancelledError:
            pass

    def snapshot(self, now):
        with self.lock:
            positions = [(deck, max(0., deck.position_us +
                                    max(0., now - deck.anchored_at) * deck.rate * 1_000_000))
                         for deck in self.decks]
            positions = [(deck, position) for deck, position in positions
                         if position < deck.duration_us]
            if not positions:
                self.last = None
                return None
            main, position = max(positions, key=lambda pair: pair[0].weight)
            analysis = main.analysis
            beat = bisect_right(analysis.beats, position)
            if self.last:
                previous_identity, previous_analysis, previous_position, previous_beat = self.last
                if (main.identity == previous_identity and analysis is previous_analysis and
                        0 <= position - previous_position <= 250_000 and beat > previous_beat):
                    self.sequence += 1
                    self.kind = 'downbeat' if (beat - 1) % analysis.beats_per_bar == 0 else 'grid'
            self.last = main.identity, analysis, position, beat
            bands = [0., 0., 0.]
            for deck, current in positions:
                for i, level in enumerate(deck.analysis.levels(current)):
                    bands[i] = min(1., bands[i] + level * deck.weight)
            grid = None
            if beat and .05 <= main.rate <= 4:
                start = analysis.beats[beat - 1]
                span = (analysis.beats[beat] - start if beat < len(analysis.beats) else
                        start - analysis.beats[beat - 2] if beat > 1 else 500_000)
                if 0 <= position - start <= span and span:
                    grid = (beat - 1, (position - start) / span, analysis.beats_per_bar)
            return {'beat': self.sequence, 'music_volume': max(bands), 'beat_kind': self.kind,
                    'music_bands': bands,
                    'music_grid': grid,
                    'music_score': analysis.score(position) if analysis.notes else None}

    def close(self):
        self.closed.set()
        if self._loop and self._task and not self._loop.is_closed():
            try:
                self._loop.call_soon_threadsafe(self._task.cancel)
            except RuntimeError:
                pass
        self.thread.join(timeout=1)
