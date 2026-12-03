import shutil
import subprocess
import sys
import os
import tempfile
import time
import unittest
import json
from pathlib import Path

from gdo.base.process_label import labeled_command
from gdo.video.recording_encoder import ENCODER_NAMES


@unittest.skipUnless(sys.platform.startswith('linux') and shutil.which('ffmpeg'), 'Linux FFmpeg required')
class ProcessLabelTest(unittest.TestCase):
    command = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-re',
               '-f', 'lavfi', '-i', 'anullsrc', '-t', '3', '-f', 'null', '-']

    def wait_for_exec(self, process):
        proc = Path('/proc') / str(process.pid)
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if (proc / 'cmdline').read_bytes().startswith(b'ffmpeg ['):
                return proc
            time.sleep(.01)
        self.fail('FFmpeg did not receive the role label')

    def test_ffmpeg_roles_visible_in_proc_and_ps(self):
        for short, label in ENCODER_NAMES.values():
            with self.subTest(role=label):
                process = subprocess.Popen(labeled_command(self.command, short, label), stdout=subprocess.DEVNULL)
                try:
                    proc = self.wait_for_exec(process)
                    self.assertEqual(short, (proc / 'comm').read_text().strip())
                    self.assertEqual(f'ffmpeg [{label}]'.encode(), (proc / 'cmdline').read_bytes().split(b'\0')[0])
                    self.assertEqual(Path(shutil.which('ffmpeg')).resolve(), (proc / 'exe').resolve())
                finally:
                    process.terminate()
                    process.wait(timeout=5)

    def test_full_label_preserved_if_alias_not_available(self):
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / f'pygdo-process-labels-{os.getuid()}').mkdir(mode=0o755)
            command = labeled_command(self.command, 'dog-live-hls', 'dog-direct-livestream')
            process = subprocess.Popen(command, env={**os.environ, 'XDG_RUNTIME_DIR': temp}, stdout=subprocess.DEVNULL)
            try:
                proc = self.wait_for_exec(process)
                self.assertEqual('ffmpeg', (proc / 'comm').read_text().strip())
                self.assertIn(b'ffmpeg [dog-direct-livestream]\0', (proc / 'cmdline').read_bytes())
            finally:
                process.terminate()
                process.wait(timeout=5)

    def test_python_helpers_keep_their_interpreter(self):
        probe = ('import json,sys; from pathlib import Path; '
                 'print(json.dumps([sys.executable,sys._xoptions["pygdo_role"],'
                 'Path("/proc/self/comm").read_text().strip()]))')
        with tempfile.TemporaryDirectory() as temp:
            output = subprocess.check_output(labeled_command([sys.executable, '-c', probe],
                'dog-python-test', 'python-process-label-test'), env={**os.environ, 'XDG_RUNTIME_DIR': temp})
        self.assertEqual([sys.executable, 'python-process-label-test', 'dog-python-test'], json.loads(output))
