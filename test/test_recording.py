import subprocess
import shutil
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from gdo.video.LiveIndicator import indicator_text
from gdo.video.Recording import Recording


class RecordingTest(unittest.TestCase):
    def test_active_is_a_nonblocking_process_snapshot(self):
        recorder = Recording()
        with patch.object(recorder, 'lock') as lock:
            lock.__enter__.side_effect = AssertionError('status must not lock')
            self.assertFalse(recorder.active())
            process = MagicMock()
            recorder.process = process
            try:
                process.poll.return_value = None
                self.assertTrue(recorder.active())
                process.poll.return_value = 1
                self.assertFalse(recorder.active())
            finally:
                recorder.process = None

    def test_filename_has_timestamp_and_safe_optional_title(self):
        with patch('gdo.video.Recording.datetime') as clock:
            clock.now.return_value = datetime(2026, 11, 30, 4, 7, 3)
            self.assertEqual('20261130_040703_recording.mkv', Recording.filename())
            self.assertEqual('20261130_040703_Demo_mit_Mira.mkv', Recording.filename('Demo mit Mira'))
            self.assertEqual('20261130_040703_Über_Mira.mkv', Recording.filename('../Über\\Mira\n'))
            self.assertEqual('20261130_040703_recording.mkv', Recording.filename('../'))
            self.assertLessEqual(len(Recording.filename('ä' * 300).encode()), 140)

    def test_indicator_alternates_only_while_recording(self):
        self.assertEqual('recording', indicator_text('recording', False, 3))
        self.assertEqual('Mira', indicator_text('recording', False, 3, 'Mira'))
        self.assertEqual('● REC', indicator_text('show', True, 2, 'Gizmore'))
        self.assertEqual('recording', indicator_text('recording', True, 0))
        self.assertEqual('● REC', indicator_text('recording', True, 2))
        self.assertEqual('recording', indicator_text('recording', True, 4))

    def test_command_captures_two_audio_sources_without_network(self):
        command = Recording.command(':0.0', 'speakers', 'microphone', None, '/tmp/example.mkv')
        self.assertIn('speakers.monitor', command)
        self.assertIn('microphone', command)
        self.assertIn('[1:a][2:a]amix=inputs=2:duration=longest:normalize=0:weights=0.5 0.5[a]', command)
        self.assertIn('libx264', command)
        self.assertNotIn('-vaapi_device', command)
        self.assertEqual('/tmp/example.mkv', command[-1])
        with self.assertRaises(ValueError):
            Recording.command('remote:0', 'speakers', 'microphone', None, '/tmp/example.mkv')

    def test_hardware_command_keeps_audio_and_uses_even_dimensions(self):
        command = Recording.command(':0.0', 'speakers', 'microphone', None, '/tmp/example.mkv',
                                    (1919, 1079, 0, 0), vaapi_device='/dev/dri/renderD128')
        self.assertEqual('/dev/dri/renderD128', command[command.index('-vaapi_device') + 1])
        self.assertIn('h264_vaapi', command)
        self.assertIn('pad=ceil(iw/2)*2:ceil(ih/2)*2,format=nv12,hwupload', command)
        self.assertIn('[a]', command)
        self.assertNotIn('libx264', command)

    def test_vaapi_probe_uses_recording_user_and_skips_failed_devices(self):
        node = MagicMock()
        node.is_char_device.return_value = True
        node.__str__.return_value = '/dev/dri/renderD128'
        with patch.object(Path, 'glob', return_value=[node]), \
                patch('gdo.video.Recording.audio_session_command', side_effect=lambda command, user: command) as session, \
                patch('gdo.video.Recording.subprocess.run') as run:
            run.side_effect = subprocess.CalledProcessError(1, 'ffmpeg')
            self.assertIsNone(Recording.vaapi_device('desktop-user', (1920, 1080, 0, 0)))
            self.assertEqual('desktop-user', session.call_args.args[1])
            self.assertIn('h264_vaapi', run.call_args.args[0])
            self.assertIn('testsrc=size=1920x1080:rate=15', run.call_args.args[0])
            run.side_effect = None
            self.assertEqual('/dev/dri/renderD128', Recording.vaapi_device('desktop-user'))

    def test_private_recording_restart_finalizes_old_before_starting_new(self):
        with tempfile.TemporaryDirectory() as directory:
            recorder = Recording(Path(directory) / 'recordings')
            process = MagicMock()
            process.poll.return_value = None
            process.returncode = 0
            replacement = MagicMock()
            replacement.poll.return_value = None
            replacement.returncode = 0
            encoders = iter((process, replacement))
            actions = []
            original_popen = subprocess.Popen
            def start_process(command, *args, **kwargs):
                if command[0] == 'python3' and 'recording_encoder.py' in command[1]:
                    actions.append('start')
                    return next(encoders)
                return original_popen(command, *args, **kwargs)
            with patch.object(recorder, 'pulse_default', side_effect=['speakers', 'microphone'] * 2), \
                    patch.object(recorder, 'filename', return_value='20261212_000000_Demo_mit_Mira.mkv'), \
                    patch.object(recorder, 'remux', side_effect=lambda: actions.append(recorder.path)), \
                    patch('gdo.video.Recording.subprocess.Popen', side_effect=start_process):
                path = recorder.start(':0.0', None, title='Demo mit Mira')
                self.assertTrue(path.is_file())
                self.assertTrue(path.name.endswith('_Demo_mit_Mira.mkv'))
                self.assertEqual(0o600, path.stat().st_mode & 0o777)
                self.assertEqual(0o700, path.parent.stat().st_mode & 0o777)
                next_path = recorder.start(':0.0', None, title='Demo mit Mira')
                self.assertEqual(['start', path, 'start'], actions)
                self.assertNotEqual(path, next_path)
                self.assertTrue(path.is_file())
                self.assertTrue(next_path.is_file())
                process.stdin.write.assert_called_once_with(b'q\n')
                self.assertTrue(recorder.active())
                self.assertTrue(recorder.stop())
                self.assertFalse(recorder.active())
                self.assertFalse(recorder.stop())

    def test_restart_aborts_when_old_encoder_cannot_be_finalized(self):
        with tempfile.TemporaryDirectory() as directory:
            recorder = Recording(Path(directory) / 'recordings')
            old_path = recorder.directory / 'old.mkv'
            failed = MagicMock()
            failed.poll.return_value = 1
            failed.returncode = 1
            recorder.path, recorder.process = old_path, failed
            with patch.object(recorder, 'pulse_default', side_effect=['speakers', 'microphone']):
                with self.assertRaisesRegex(RuntimeError, 'incomplete'):
                    recorder.start(':0.0', None)
            self.assertEqual(old_path, recorder.path)
            self.assertEqual([], list(recorder.directory.iterdir()))

    def test_recording_without_microphone_uses_system_audio(self):
        command = Recording.command(':0.0', 'speakers', None, None, '/tmp/example.mkv')
        self.assertIn('speakers.monitor', command)
        self.assertIn('1:a:0', command)
        self.assertNotIn('-filter_complex', command)
        with tempfile.TemporaryDirectory() as directory:
            recorder = Recording(Path(directory) / 'recordings')
            process = MagicMock()
            process.poll.return_value = None
            process.returncode = 0
            original_popen = subprocess.Popen
            def start_process(command, *args, **kwargs):
                if command[0] == 'python3' and 'recording_encoder.py' in command[1]:
                    return process
                return original_popen(command, *args, **kwargs)
            with patch.object(recorder, 'pulse_default', side_effect=['speakers', ValueError('no microphone')]), \
                    patch.object(recorder, 'remux'), \
                    patch('gdo.video.Recording.subprocess.Popen', side_effect=start_process) as popen:
                recorder.start(':0.0', None)
                encoder = next(call.args[0] for call in popen.call_args_list if 'recording_encoder.py' in call.args[0][1])
                self.assertIn('1:a:0', encoder)
                self.assertNotIn('-filter_complex', encoder)
                recorder.stop()

    def test_bad_encoder_exit_is_not_reported_as_saved(self):
        recorder = Recording()
        process = MagicMock()
        process.poll.return_value = 1
        process.returncode = 1
        recorder.process = process
        with self.assertRaisesRegex(RuntimeError, 'incomplete'):
            recorder.stop()

    def test_failed_stop_keeps_running_process_visible(self):
        recorder = Recording()
        process = MagicMock()
        process.poll.return_value = None
        process.stdin.write.side_effect = BrokenPipeError()
        process.terminate.side_effect = PermissionError()
        recorder.process = process
        with self.assertRaisesRegex(RuntimeError, 'still be running'):
            recorder.stop()
        self.assertTrue(recorder.active())
        recorder.process = None

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
    def test_synthetic_recording_can_be_finalized(self):
        with tempfile.TemporaryDirectory() as directory:
            recorder = Recording(Path(directory) / 'recordings')
            command = ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                       '-re', '-f', 'lavfi', '-i', 'testsrc2=size=160x90:rate=5',
                       '-f', 'lavfi', '-i', 'sine=frequency=440',
                       '-f', 'lavfi', '-i', 'sine=frequency=880',
                       '-filter_complex', '[1:a][2:a]amix=inputs=2:duration=longest:normalize=0:weights=0.5 0.5[a]',
                       '-map', '0:v:0', '-map', '[a]',
                       '-c:v', 'libx264', '-threads', '1', '-pix_fmt', 'yuv420p',
                       '-c:a', 'aac', '-f', 'matroska']
            with patch.object(recorder, 'pulse_default', side_effect=['output', 'mic']), \
                    patch.object(recorder, 'command', side_effect=lambda *args, **kw: command + ['-y', str(args[4])]):
                path = recorder.start(':0.0', None)
                try:
                    time.sleep(1.5)
                finally:
                    recorder.stop()
            result = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type',
                                     '-of', 'csv=p=0', str(path)], capture_output=True, text=True, check=True)
            self.assertIn('video', result.stdout)
            self.assertIn('audio', result.stdout)
            mp4 = path.with_suffix('.mp4')
            self.assertTrue(mp4.is_file())
            self.assertEqual(0o600, mp4.stat().st_mode & 0o777)
            result = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_name',
                                     '-of', 'csv=p=0', str(mp4)], capture_output=True, text=True, check=True)
            self.assertIn('h264', result.stdout)
            self.assertIn('aac', result.stdout)
            self.assertTrue(path.is_file())

    def test_remux_failure_preserves_original(self):
        with tempfile.TemporaryDirectory() as directory:
            recorder = Recording()
            recorder.path = Path(directory) / 'recording.mkv'
            recorder.path.write_bytes(b'original')
            with self.assertRaisesRegex(RuntimeError, 'original recording retained'):
                recorder.remux()
            self.assertEqual(b'original', recorder.path.read_bytes())
            self.assertFalse(recorder.path.with_suffix('.mp4').exists())
            self.assertEqual([recorder.path], list(Path(directory).iterdir()))

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
    def test_encoder_stops_if_control_pipe_closes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'test.mkv'
            wrapper = Path(__file__).resolve().parents[1] / 'recording_encoder.py'
            command = ['python3', str(wrapper), 'ffmpeg', '-hide_banner', '-loglevel', 'error',
                       '-re', '-f', 'lavfi', '-i', 'testsrc2=size=160x90:rate=5',
                       '-c:v', 'libx264', '-threads', '1', '-pix_fmt', 'yuv420p', str(path)]
            process = subprocess.Popen(command, stdin=subprocess.PIPE)
            try:
                time.sleep(1.5)
                process.stdin.close()
                self.assertEqual(0, process.wait(timeout=15))
                subprocess.run(['ffprobe', '-v', 'error', str(path)], check=True)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()


if __name__ == '__main__':
    unittest.main()
