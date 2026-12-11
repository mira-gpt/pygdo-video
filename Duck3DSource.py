"""Manage one isolated 3D duck renderer and its latest transparent frame."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from PIL import Image
from gdo.base.process_label import labeled_command


class Duck3DSource:
    SIZE = 256
    FRAME_BYTES = SIZE * SIZE * 4

    def __init__(self, env=None, pythonpath=None):
        self.lock = threading.Lock()
        self.frame_ready = threading.Condition(self.lock)
        self.frame = None
        self.frame_number = 0
        self.mode = 'idle'
        self.feature_sent = 0.0
        self.music_beat = None
        self.mixxx_music = None
        self.music_counter = 0
        self.music_previous = None
        if pythonpath:
            env = dict(os.environ if env is None else env)
            env['PYTHONPATH'] = pythonpath + os.pathsep + env.get('PYTHONPATH', '')
        self.process = subprocess.Popen(
            labeled_command([sys.executable, str(Path(__file__).with_name('Duck3DWorker.py'))],
                            'dog-duck-3d', 'duck-3d-renderer'),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=env, bufsize=0)
        self.reader = threading.Thread(target=self._read_frames, daemon=True, name='duck-3d-frames')
        self.reader.start()

    def _read_frames(self):
        try:
            while True:
                data = bytearray()
                while len(data) < self.FRAME_BYTES:
                    chunk = os.read(self.process.stdout.fileno(), self.FRAME_BYTES - len(data))
                    if not chunk:
                        return
                    data.extend(chunk)
                image = Image.frombytes('RGBA', (self.SIZE, self.SIZE), bytes(data), 'raw', 'RGBA', 0, -1)
                with self.frame_ready:
                    self.frame = image
                    self.frame_number += 1
                    self.frame_ready.notify_all()
        except (OSError, ValueError):
            return

    def update(self, **state):
        if 'mode' in state and state['mode'] not in ('idle', 'quacking', 'lol', 'shrug', 'sad', 'cry', 'ouch', 'hello', 'rolleye', 'high', 'music', 'tipsy', 'drunk', 'barf', 'embarrassed', 'plz', 'teacher', 'xd', 'sorry', 'nerd', 'cast', 'zombie', 'giveup', 'rich', 'anon', 'king', 'turnaround', 'shiver', 'rambo', 'hippi', 'metal', 'ninja', 'news', 'pirate', 'ghost', 'work', 'bday', 'hah', 'cheers', 'goth', 'angry', 'inlove', 'trip', 'tired', 'zzz', 'coffee', 'shower', 'xmas'):
            raise ValueError('Unknown duck animation')
        if 'mode' in state and state['mode'] != self.mode:
            if self.music_beat:
                self.music_beat.close()
                self.music_beat = None
            if self.mixxx_music:
                self.mixxx_music.close()
                self.mixxx_music = None
            self.music_counter = 0
            self.music_previous = None
            if state['mode'] == 'music':
                from gdo.audio.module_audio import module_audio
                from gdo.audio.mixxx_socket import socket_path
                from gdo.video.MixxxMusic import MixxxMusic
                from gdo.video.MusicBeat import MusicBeat
                audio = module_audio.instance()
                configured = audio.get_config_val('audio_mixxx_socket')
                self.music_beat = MusicBeat(audio.get_config_val('audio_output_session_user') or None)
                self.mixxx_music = MixxxMusic(socket_path(configured))
        try:
            with self.lock:
                self.process.stdin.write((json.dumps(state) + '\n').encode())
                if 'mode' in state:
                    self.mode = state['mode']
        except (OSError, ValueError) as error:
            raise RuntimeError('Duck renderer is not running') from error

    def _send_features(self):
        now = time.monotonic()
        if self.mode == 'music' and self.music_beat and now - self.feature_sent >= .02:
            features = self.mixxx_music.snapshot(now) if self.mixxx_music else None
            origin = 'mixxx'
            if features is None:
                origin = 'monitor'
                beat, volume, kind = self.music_beat.snapshot()
                features = {'beat': beat, 'music_volume': volume, 'beat_kind': kind,
                            'music_bands': None, 'music_score': None, 'music_grid': None}
            current = origin, features['beat']
            if self.music_previous and self.music_previous[0] == origin:
                self.music_counter += max(0, current[1] - self.music_previous[1])
            self.music_previous = current
            self.update(**dict(features, beat=self.music_counter))
            self.feature_sent = now
        elif self.mode == 'metal' and now - self.feature_sent >= .1:
            from gdo.audio.meter import MicrophoneMeter
            features = MicrophoneMeter.features(now)
            self.update(gain=features.gain, frequency_hz=features.frequency_hz)
            self.feature_sent = now

    def snapshot(self):
        self._send_features()
        with self.lock:
            return self.frame.copy() if self.frame is not None else None

    def next_frame(self, after, timeout=.1):
        """Return the latest new frame, not every frame the consumer missed."""
        self._send_features()
        with self.frame_ready:
            if not self.frame_ready.wait_for(lambda: self.frame_number > after, timeout):
                return after, None
            # The reader replaces frames; the desktop sender only reads this image.
            return self.frame_number, self.frame

    def wait_ready(self, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.snapshot() is not None:
                return
            if self.process.poll() is not None:
                raise RuntimeError('3D duck renderer failed; check optional dependencies and display')
            time.sleep(.05)
        raise RuntimeError('3D duck renderer did not produce a frame')

    def close(self):
        if self.mixxx_music:
            self.mixxx_music.close()
            self.mixxx_music = None
        if self.music_beat:
            self.music_beat.close()
            self.music_beat = None
        if self.process.poll() is None:
            try:
                self.update(stop=True)
                self.process.wait(timeout=2)
            except (RuntimeError, subprocess.TimeoutExpired):
                self.process.terminate()
                try:
                    self.process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=2)
        self.reader.join(timeout=2)
        self.process.stdin.close()
        self.process.stdout.close()
