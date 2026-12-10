"""Bounded RAM replay of the completed segments from one GLStream run."""
import math
import re
import subprocess
import tempfile
import threading
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_SECONDS = 30
MAX_SECONDS = 120
MAX_BYTES = 96 * 1024 * 1024
MAX_SEGMENT_BYTES = 8 * 1024 * 1024
SEGMENT = re.compile(r'(?:/(?:[A-Za-z0-9_-]+/)*video\.stream_asset\.html\?_asset=)?'
                     r'(segment_([0-9]{8})\.ts)\Z')


class Quackback:
    def __init__(self, directory, seconds, max_bytes=MAX_BYTES):
        self.directory = Path(directory)
        self.seconds = seconds
        self.max_bytes = max_bytes
        self.segments = deque()
        self.duration = self.size = 0
        self.last = -1
        self.generation = None
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.worker = None

    def start(self, alive):
        self.worker = threading.Thread(target=self._collect, args=(alive,), daemon=True, name='quackback')
        self.worker.start()

    def _collect(self, alive):
        while not self.done.is_set() and alive():
            self.scan()
            self.done.wait(0.25)
        with self.lock:
            self.segments.clear()
            self.duration = self.size = 0

    def close(self):
        self.done.set()
        if self.worker and self.worker.ident is not None:
            self.worker.join()

    def scan(self):
        manifest = self.directory / 'index.m3u8'
        try:
            stat = manifest.stat()
            generation = stat.st_ino, stat.st_mtime_ns
            if generation == self.generation:
                return
            lines = manifest.read_text(encoding='ascii').splitlines()
        except (OSError, UnicodeError):
            return
        self.generation = generation
        seconds = None
        for line in lines:
            if line.startswith('#EXTINF:'):
                try:
                    seconds = float(line[8:].split(',', 1)[0])
                except ValueError:
                    seconds = None
            elif line and not line.startswith('#'):
                match = SEGMENT.fullmatch(line)
                if match and seconds and math.isfinite(seconds) and 0 < seconds <= max(self.seconds, 2):
                    name, seq = match.group(1), int(match.group(2))
                    if seq > self.last:
                        try:
                            with (self.directory / name).open('rb') as stream:
                                data = stream.read(min(MAX_SEGMENT_BYTES, self.max_bytes) + 1)
                        except OSError:
                            data = b''
                        if 0 < len(data) <= min(MAX_SEGMENT_BYTES, self.max_bytes):
                            self._append(seq, seconds, data)
                seconds = None

    def _append(self, seq, seconds, data):
        with self.lock:
            if seq != self.last + 1:
                self.segments.clear()
                self.duration = self.size = 0
            self.last = seq
            self.segments.append((seconds, data))
            self.duration += seconds
            self.size += len(data)
            while len(self.segments) > 1 and (self.duration > self.seconds + 1e-6 or self.size > self.max_bytes):
                duration, segment = self.segments.popleft()
                self.duration -= duration
                self.size -= len(segment)

    def snapshot(self):
        with self.lock:
            return self.duration, tuple(data for _, data in self.segments)


def save_clip(directory, segments, title=None):
    """Remux without encoding; expose the MP4 only after a successful export."""
    directory = Path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink() or directory.stat().st_mode & 0o077:
        raise OSError('Quackback directory must be private')
    prefix = datetime.now(timezone.utc).strftime('quackback-%Y%m%d-%H%M%S-')
    title = (title or '').replace('\0', '').strip()
    slug = re.sub(r'[^\w-]+', '_', title).strip('_-')
    slug = slug.encode('utf-8')[:120].decode('utf-8', errors='ignore').rstrip('_-')
    if slug:
        prefix += slug + '-'
    metadata = ['-metadata', f'title={title}'] if title else []
    with tempfile.NamedTemporaryFile(prefix=prefix, suffix='.part', dir=directory) as work:
        path = Path(work.name)
        subprocess.run(
            ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
             '-f', 'mpegts', '-i', 'pipe:0', '-map', '0:v:0', '-map', '0:a:0?',
             '-c', 'copy', *metadata, '-movflags', '+faststart', '-f', 'mp4', str(path)],
            input=b''.join(segments), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            timeout=30, check=True,
        )
        # A hard link publishes the complete file without replacing an existing clip.
        clip = path.with_suffix('.mp4')
        clip.hardlink_to(path)
    return clip
