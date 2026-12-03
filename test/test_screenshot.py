import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.video.method.screenshot import capture_public_screenshot, capture_screenshot, screenshot


class ScreenshotTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        Application.mode(Mode.render_cli)

    def test_admin_trigger_and_atomic_unique_file(self):
        command = screenshot()
        self.assertEqual('admin', command.gdo_user_permission())
        self.assertEqual('cheese', command.gdo_trig())
        png = b'\x89PNG\r\n\x1a\nexample'
        with tempfile.TemporaryDirectory() as directory, \
                patch('gdo.video.method.screenshot.subprocess.run', return_value=MagicMock(stdout=png)):
            name = capture_screenshot(':0.0', directory)
            self.assertEqual(png, (Path(directory) / name).read_bytes())
            self.assertEqual(0o644, (Path(directory) / name).stat().st_mode & 0o777)

    def test_capture_failure_does_not_create_file(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch('gdo.video.method.screenshot.subprocess.run', side_effect=subprocess.TimeoutExpired('ffmpeg', 15)):
            with self.assertRaises(subprocess.TimeoutExpired):
                capture_screenshot(':0', directory)
            self.assertEqual([], list(Path(directory).iterdir()))

    def test_published_png_survives_private_stage_cleanup(self):
        png = b'\x89PNG\r\n\x1a\nexample'
        with tempfile.TemporaryDirectory() as staging, tempfile.TemporaryDirectory() as public, \
                patch('gdo.video.method.screenshot.subprocess.run', return_value=MagicMock(stdout=png)):
            name = capture_public_screenshot(':0.0', staging, Path(public))
            self.assertEqual(png, (Path(public) / name).read_bytes())
            self.assertEqual([], list(Path(staging).iterdir()))

    async def test_response_only_after_capture(self):
        command = screenshot()
        command.reply = MagicMock(return_value='done')
        command.param_value = MagicMock(return_value=0)
        video = MagicMock()
        video.get_config_val.return_value = ':0.0'
        with patch('gdo.video.method.screenshot.module_video.instance', return_value=video), \
             patch('gdo.video.method.screenshot.capture_public_screenshot', return_value='cheese-test.png') as capture, \
             patch.object(Application, 'file_path', return_value='/tmp'), \
             patch.object(Application, 'domain', return_value='example.org'), \
             patch.object(Application, 'web_root', return_value='/'), \
             patch.object(Application, 'config', return_value='1'):
            self.assertEqual('done', await command.gdo_execute())
        video.temp_media_dir.assert_called_once_with('image')
        capture.assert_called_once_with(':0.0', video.temp_media_dir.return_value, Path('/tmp'),
                                        video.monitor_geometry.return_value)
        command.reply.assert_called_once_with('video_screenshot_public', ('https://example.org/gdo/mira/public/cheese-test.png',))

    async def test_delay_schedules_capture_without_blocking_dog(self):
        command = screenshot()
        command._env_mode = Mode.render_irc
        command._env_channel = None
        command._env_server = MagicMock()
        command._env_server.get_trigger.return_value = '$'
        command.param_value = MagicMock(return_value=5)
        command.reply = MagicMock(return_value='scheduled')
        queued_message = MagicMock()
        with patch.object(Application, 'IS_DOG', True), \
             patch.object(Application, 'EVENTS', create=True) as events, \
             patch.object(Application, 'MESSAGES', create=True) as messages, \
             patch('gdo.video.method.screenshot.Message') as message_type, \
             patch('gdo.video.method.screenshot.capture_screenshot') as capture:
            message_type.return_value.env_copy.return_value = queued_message
            self.assertEqual('scheduled', await command.gdo_execute())
            message_type.assert_called_once_with('$video.screenshot', Mode.render_irc)
            capture.assert_not_called()
            delay, callback = events.add_timer_async.call_args.args
            self.assertEqual(5, delay)
            await callback()
            messages.put.assert_called_once_with(queued_message)
