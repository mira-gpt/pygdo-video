"""Explicit, shared HLS capture of the screensharing desktop and audio."""
import atexit
import json
import os
import re
import subprocess
import tempfile
import threading
from pathlib import Path

from gdo.video.Quackback import Quackback
from gdo.video.Recording import Recording, audio_session_command

RUN_NAME = re.compile(r'run-[a-zA-Z0-9_-]+\Z')
AUDIO_PLAYLIST = 'audio.m3u8'
ASSET_NAME = re.compile(r'(?:(?:index|audio)\.m3u8|(?:segment|audio)_[0-9]{8}\.ts)\Z')
CAPTURE_FPS = 10
SEGMENT_SECONDS = 1
PLAYLIST_SEGMENTS = 8


def _ffmpeg_escape(value, separators):
    return ''.join(('\\' if char in "\\'" + separators else '') + char for char in str(value))


def hls_outputs(directory, web_root, webrtc=False):
    def output(playlist, segment_prefix, audio_only=False):
        options = {
            'f': 'hls',
            'hls_time': SEGMENT_SECONDS,
            'hls_list_size': PLAYLIST_SEGMENTS,
            'hls_flags': 'delete_segments+temp_file+independent_segments',
            'hls_base_url': web_root + 'video.stream_asset.html?_asset=',
            'hls_segment_filename': Path(directory) / (segment_prefix + '%08d.ts'),
        }
        if audio_only:
            options.update(select='1' if webrtc else 'a', onfail='ignore')
        elif webrtc:
            options['select'] = '0,1'
        # FFmpeg parses the tee destination and its muxer options separately.
        muxer = ':'.join(f'{key}={_ffmpeg_escape(value, ":]")}' for key, value in options.items())
        return _ffmpeg_escape(f'[{muxer}]{Path(directory) / playlist}', '|')

    outputs = [output('index.m3u8', 'segment_'), output(AUDIO_PLAYLIST, 'audio_', True)]
    if webrtc:
        run = Path(directory).name
        if not RUN_NAME.fullmatch(run):
            raise ValueError('Invalid relay path')
        outputs.append('[select=0,2:f=rtsp:rtsp_transport=tcp:onfail=ignore:use_fifo=1:'
                       'fifo_options=drop_pkts_on_overflow=1]rtsp://127.0.0.1:18554/' + run)
    return '|'.join(outputs)


def stream_output_args(directory, web_root, webrtc=False):
    args = ['-c:a:0', 'aac', '-b:a:0', '96k'] if webrtc else ['-c:a', 'aac', '-b:a', '96k']
    if webrtc:
        args += ['-c:a:1', 'libopus', '-ar:a:1', '48000', '-ac:a:1', '2', '-b:a:1', '96k']
    return [*args, '-f', 'tee', hls_outputs(directory, web_root, webrtc)]


def amd_render_device():
    for node in sorted(Path('/sys/class/drm').glob('renderD*')):
        try:
            if (node / 'device/vendor').read_text(encoding='ascii').strip() == '0x1002':
                device = Path('/dev/dri') / node.name
                if device.is_char_device():
                    return str(device)
        except OSError:
            continue
    raise RuntimeError('Direct stream requires an AMD VAAPI render device')


def process_start(pid):
    try:
        # The command name may contain spaces and parentheses.
        fields = Path(f'/proc/{int(pid)}/stat').read_text().rsplit(')', 1)[1].split()
        if fields[0] == 'Z':
            return None
        return fields[19]
    except (OSError, ValueError, IndexError):
        return None


def active_asset(root, name):
    if not isinstance(name, str) or not ASSET_NAME.fullmatch(name):
        return None
    root = Path(root)
    try:
        info = json.loads((root / 'active.json').read_text(encoding='utf-8'))
        run = info['run']
        if (not isinstance(run, str) or not RUN_NAME.fullmatch(run)
                or not info['start'] or process_start(info['pid']) != info['start']):
            return None
        directory = root / run
        path = directory / name
        if directory.is_symlink() or path.is_symlink() or not path.is_file():
            return None
        return path
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None


class DirectStream:
    def __init__(self, root, web_root='/'):
        self.root = Path(root)
        self.web_root = web_root or '/'
        self.process = None
        self.directory = None
        self.lock = threading.RLock()
        self.replay = None
        self.replay_export = threading.Lock()
        atexit.register(self.stop)

    def active(self):
        with self.lock:
            return self.process is not None and self.process.poll() is None

    @staticmethod
    def command(display, sink, source, directory, web_root='/', geometry=None, webrtc=False):
        from gdo.video.Monitor import capture_input
        if not re.fullmatch(r':[0-9]+(?:\.[0-9]+)?', display or ''):
            raise ValueError('Configure a local X11 display first')
        if not re.fullmatch(r'/(?:[A-Za-z0-9_-]+/)*', web_root or ''):
            raise ValueError('Invalid web root for direct stream')
        gop = str(CAPTURE_FPS * SEGMENT_SECONDS)
        mix = ('[1:a][2:a]amix=inputs=2:duration=longest:normalize=0:weights=0.5 0.5'
               if source else '[1:a]anull')
        return ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                '-filter_threads', '2', '-vaapi_device', amd_render_device(),
                '-f', 'x11grab', '-framerate', str(CAPTURE_FPS), *capture_input(display, geometry),
                '-f', 'pulse', '-i', sink + '.monitor', *(['-f', 'pulse', '-i', source] if source else []),
                '-filter_complex', mix + (',asplit=2[a][rtc]' if webrtc else '[a]'),
                '-map', '0:v:0', '-map', '[a]', *(['-map', '[rtc]'] if webrtc else []),
                '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2,format=nv12,hwupload',
                '-c:v', 'h264_vaapi', '-g', gop, '-bf', '0', '-idr_interval', '0', '-b:v', '4M',
                *stream_output_args(directory, web_root, webrtc)]

    def start(self, display, session_user, geometry=None, replay_seconds=0, webrtc=False):
        with self.lock:
            if self.active():
                raise RuntimeError('Direct stream is already running')
            self.stop()
            sink = Recording.pulse_default('sink', session_user)
            try:
                source = Recording.pulse_default('source', session_user)
            except ValueError:
                # Pulse may point at the output monitor when no microphone exists.
                source = None
            self.root.mkdir(mode=0o770, parents=True, exist_ok=True)
            if self.root.is_symlink():
                raise RuntimeError('Stream directory must not be a symlink')
            self.directory = Path(tempfile.mkdtemp(prefix='run-', dir=self.root))
            self.directory.chmod(0o770)
            wrapper = Path(__file__).with_name('recording_encoder.py')
            try:
                command = self.command(display, sink, source, self.directory, self.web_root, geometry, webrtc)
                self.process = subprocess.Popen(audio_session_command(['python3', str(wrapper), '--role=live', *command], session_user),
                                                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                                stderr=subprocess.DEVNULL, umask=0o027)
                start = process_start(self.process.pid)
                if not start:
                    raise RuntimeError('Could not identify stream process')
                marker = self.root / ('marker-' + self.directory.name)
                marker.write_text(json.dumps({'run': self.directory.name, 'pid': self.process.pid, 'start': start}), encoding='utf-8')
                marker.replace(self.root / 'active.json')
                if replay_seconds > 0:
                    self.replay = Quackback(self.directory, replay_seconds)
                    process = self.process
                    self.replay.start(lambda: process.poll() is None)
            except Exception:
                self.stop()
                raise

    def stop(self):
        with self.lock:
            process, directory = self.process, self.directory
            if self.replay:
                self.replay.close()
                self.replay = None
            marker = self.root / 'active.json'
            try:
                data = json.loads(marker.read_text(encoding='utf-8'))
                if directory is not None and data.get('run') == directory.name:
                    marker.unlink(missing_ok=True)
            except (OSError, ValueError, TypeError):
                pass
            if process and process.poll() is None:
                try:
                    process.stdin.write(b'q\n')
                    process.stdin.flush()
                    process.wait(timeout=15)
                except (OSError, ValueError, subprocess.TimeoutExpired):
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
            if process and process.stdin:
                process.stdin.close()
            self.process = None
            self.directory = None
            if directory and directory.parent == self.root and RUN_NAME.fullmatch(directory.name) and not directory.is_symlink():
                for path in directory.iterdir():
                    if not path.is_symlink() and ASSET_NAME.fullmatch(path.name.removesuffix('.tmp')):
                        path.unlink(missing_ok=True)
                directory.rmdir()
            return process is not None
