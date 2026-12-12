"""Explicit local desktop recording; never starts streaming or a virtual camera."""
import atexit
import os
import pwd
import re
import subprocess
import threading
import uuid
from datetime import datetime
from pathlib import Path
from gdo.base.process_label import labeled_command

def audio_session_command(command, session_user):
    from gdo.audio.session import audio_session_command as session_command
    return session_command(command, session_user)


class Recording:
    VAAPI_FILTER = 'pad=ceil(iw/2)*2:ceil(ih/2)*2,format=nv12,hwupload'

    def __init__(self, directory=None):
        self.directory = Path(directory) if directory else None
        self.process = None
        self.path = None
        self.session_user = None
        self.lock = threading.RLock()
        atexit.register(self.stop)

    def active(self):
        # A status snapshot must not wait for startup, shutdown, or MP4 remuxing.
        process = self.process
        return process is not None and process.poll() is None

    @staticmethod
    def pulse_default(kind, session_user):
        result = subprocess.run(audio_session_command(['pactl', 'get-default-' + kind], session_user),
                                capture_output=True, text=True, timeout=5, check=True)
        value = result.stdout.strip()
        if not value or '\n' in value or (kind == 'source' and value.endswith('.monitor')):
            raise ValueError('No suitable default audio ' + kind)
        return value

    @classmethod
    def vaapi_device(cls, session_user, geometry=None):
        # Test an actual upload and encode as the same user as the recorder.
        # FFmpeg listing the encoder says nothing about driver support or access.
        width, height = geometry[:2] if geometry else (320, 240)
        for node in sorted(Path('/dev/dri').glob('renderD*')):
            if not node.is_char_device():
                continue
            command = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
                       '-vaapi_device', str(node), '-f', 'lavfi', '-i', f'testsrc=size={width}x{height}:rate=15',
                       '-frames:v', '1', '-vf', cls.VAAPI_FILTER, '-c:v', 'h264_vaapi', '-qp', '23', '-f', 'null', '-']
            try:
                subprocess.run(audio_session_command(command, session_user), check=True, timeout=3,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError):
                continue
            return str(node)
        return None

    @classmethod
    def command(cls, display, sink, source, session_user, path, geometry=None, *, vaapi_device=None):
        from gdo.video.Monitor import capture_input
        if not re.fullmatch(r':[0-9]+(?:\.[0-9]+)?', display or ''):
            raise ValueError('Configure a local X11 display first')
        command = ['ffmpeg', '-hide_banner', '-loglevel', 'error']
        if vaapi_device:
            command += ['-vaapi_device', vaapi_device, '-filter_threads', '2']
        command += ['-f', 'x11grab', '-framerate', '15', *capture_input(display, geometry),
                   '-f', 'pulse', '-i', sink + '.monitor']
        if source:
            command += ['-f', 'pulse', '-i', source,
                        '-filter_complex', '[1:a][2:a]amix=inputs=2:duration=longest:normalize=0:weights=0.5 0.5[a]',
                        '-map', '0:v:0', '-map', '[a]']
        else:
            command += ['-map', '0:v:0', '-map', '1:a:0']
        if vaapi_device:
            command += ['-vf', cls.VAAPI_FILTER, '-c:v', 'h264_vaapi', '-qp', '23']
        else:
            command += ['-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p']
        command += ['-c:a', 'aac', '-f', 'matroska', '-y', str(path)]
        wrapper = Path(__file__).with_name('recording_encoder.py')
        return audio_session_command(['python3', str(wrapper), '--role=recording', *command], session_user)

    @staticmethod
    def filename(title: str | None = None) -> str:
        safe_title = re.sub(r'[^\w-]+', '_', title or '').strip('_-')
        safe_title = safe_title.encode('utf-8')[:120].decode('utf-8', errors='ignore').rstrip('_-')
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        return f'{timestamp}_{safe_title or "recording"}.mkv'

    def start(self, display, session_user, geometry=None, *, title: str | None = None, prefer_vaapi=False):
        with self.lock:
            sink = self.pulse_default('sink', session_user)
            try:
                source = self.pulse_default('source', session_user)
            except ValueError:
                source = None
            account = pwd.getpwnam(session_user) if session_user else pwd.getpwuid(os.getuid())
            directory = self.directory or Path(account.pw_dir) / 'Videos' / 'Mira'
            subprocess.run(audio_session_command(['mkdir', '-p', '-m', '700', str(directory)], session_user),
                           check=True, timeout=5)
            status = subprocess.run(audio_session_command(['stat', '-c', '%u %a', str(directory)], session_user),
                                    check=True, capture_output=True, text=True, timeout=5)
            owner, permissions = status.stdout.strip().split()
            if int(owner) != account.pw_uid or int(permissions, 8) & 0o077:
                raise RuntimeError('Recording directory must belong to the audio user and be private (mode 700)')
            device = self.vaapi_device(session_user, geometry) if prefer_vaapi else None
            candidate = directory / self.filename(title)
            command = self.command(display, sink, source, session_user, candidate, geometry, vaapi_device=device)
            # Finish and remux the previous file before starting another encoder.
            # Failed finalization propagates and leaves the original MKV intact.
            self.stop()
            reserve = (
                'import os,sys,uuid; from pathlib import Path\n'
                'path=Path(sys.argv[1]); flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL\n'
                'try: fd=os.open(path,flags,0o600)\n'
                'except FileExistsError:\n'
                ' path=path.with_name(f"{path.stem}_{uuid.uuid4().hex[:8]}{path.suffix}")\n'
                ' fd=os.open(path,flags,0o600)\n'
                'os.close(fd); print(path.name)'
            )
            result = subprocess.run(audio_session_command(['python3', '-c', reserve, str(candidate)], session_user),
                                    check=True, capture_output=True, text=True, timeout=5)
            name = result.stdout.strip()
            if not name or Path(name).name != name or Path(name).suffix != '.mkv':
                raise RuntimeError('Could not reserve a private recording filename')
            path = directory / name
            if path != candidate:
                command = self.command(display, sink, source, session_user, path, geometry, vaapi_device=device)
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, umask=0o077)
            self.path, self.session_user, self.process = path, session_user, process
            return path

    def stop(self):
        with self.lock:
            process = self.process
            if process is None:
                return False
            if process.poll() is None:
                try:
                    process.stdin.write(b'q\n')
                    process.stdin.flush()
                    process.wait(timeout=15)
                except (BrokenPipeError, OSError, ValueError, subprocess.TimeoutExpired):
                    try:
                        process.terminate()
                    except OSError as error:
                        raise RuntimeError('Could not stop recording; it may still be running') from error
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        try:
                            process.kill()
                            process.wait(timeout=5)
                        except (OSError, subprocess.TimeoutExpired) as error:
                            raise RuntimeError('Could not stop recording; it may still be running') from error
            self.process = None
            if process.stdin:
                process.stdin.close()
            if process.returncode:
                raise RuntimeError(f'Recording encoder exited with status {process.returncode}; file may be incomplete')
            self.remux()
            return True

    def remux(self):
        """Create a shareable MP4 without overwriting an existing recording."""
        target = self.path.with_suffix('.mp4')
        temporary = target.with_name(f'.{target.stem}.{uuid.uuid4().hex}.partial.mp4')
        command = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-n',
                   '-i', str(self.path), '-map', '0:v:0', '-map', '0:a:0',
                   '-c', 'copy', '-movflags', '+faststart', str(temporary)]
        # The audio session user owns the private recording directory.
        publish = ('import os,sys; os.link(sys.argv[1],sys.argv[2]); '
                   'os.unlink(sys.argv[1])')
        cleanup = ['python3', '-c', 'import os,sys; os.unlink(sys.argv[1])', str(temporary)]
        try:
            subprocess.run(audio_session_command(labeled_command(command, 'dog-rec-remux', 'screen-recording-mp4-remux'),
                                                 self.session_user), check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, umask=0o077)
            subprocess.run(audio_session_command(['python3', '-c', publish, str(temporary), str(target)],
                                                 self.session_user), check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, umask=0o077)
        except (OSError, subprocess.SubprocessError) as error:
            try:
                subprocess.run(audio_session_command(cleanup, self.session_user), check=False,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                pass
            raise RuntimeError(f'MP4 conversion failed; original recording retained at {self.path}') from error
