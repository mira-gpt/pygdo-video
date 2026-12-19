import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.video.DirectStream import hls_outputs
from gdo.video.Quackback import Quackback, save_clip
from gdo.video.method.quackback import quackback
from gdo.video.module_video import module_video


class QuackbackHotkeyTest(unittest.IsolatedAsyncioTestCase):
    async def test_only_enabled_quackback_press_exports(self):
        module = module_video()
        with (patch.object(Application, 'IS_DOG', True),
              patch.object(module, 'get_config_val', return_value='XF86Calculator') as cfg,
              patch('gdo.video.method.quackback.export_replay', return_value=('video_quackback_saved', ())) as save):
            await module.on_quackback_key('NUM_0')
            save.assert_not_awaited()
            await module.on_quackback_key('QUACKBACK')
            cfg.return_value = None
            await module.on_quackback_key('QUACKBACK')
            save.assert_awaited_once_with(module)


class QuackbackTest(unittest.TestCase):
    def test_buffers_only_complete_recent_segments(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            replay = Quackback(root, seconds=2, max_bytes=8)
            manifest = root / 'index.m3u8'

            def publish(*numbers):
                lines = ['#EXTM3U']
                for number in numbers:
                    name = f'segment_{number:08d}.ts'
                    (root / name).write_bytes(bytes([number]) * 3)
                    lines.extend(['#EXTINF:1.0,', f'/demo/video.stream_asset.html?_asset={name}'])
                lines.extend(['#EXTINF:nan,', 'segment_99999999.ts',
                              '#EXTINF:1.0,', '../../segment_12345678.ts',
                              '#EXTINF:1.0,', 'audio_00000008.ts'])
                staged = manifest.with_suffix('.tmp')
                staged.write_text('\n'.join(lines), encoding='ascii')
                staged.replace(manifest)
                replay.scan()

            publish(1, 2, 3)
            self.assertEqual((2.0, (b'\x02' * 3, b'\x03' * 3)), replay.snapshot())
            replay.scan()
            publish(3, 4)
            self.assertEqual((2.0, (b'\x03' * 3, b'\x04' * 3)), replay.snapshot())
            publish(7)
            self.assertEqual((1.0, (b'\x07' * 3,)), replay.snapshot())
            replay.seconds = 20
            publish(8, 9)
            self.assertEqual((2.0, (b'\x08' * 3, b'\x09' * 3)), replay.snapshot())

    def test_owner_private_command(self):
        Application.mode(Mode.render_cli)
        method = quackback()
        self.assertEqual('quackback', method.gdo_trigger())
        self.assertEqual('owner', method.gdo_user_permission())
        self.assertTrue(method.gdo_needs_authentication())
        self.assertFalse(method.gdo_in_channels())
        self.assertFalse(method.gdo_transactional())
        title, = method.gdo_parameters()
        self.assertTrue(title.is_positional())
        self.assertIsNone(title.get_val())
        self.assertEqual('Demo mit Mira', title.val(['Demo', 'mit', 'Mira']).get_val())

    def test_quackback_path_follows_configured_video_folder(self):
        module = module_video()
        with tempfile.TemporaryDirectory() as temporary, patch.object(module, 'get_config_val') as cfg:
            cfg.side_effect = {'video_temp_folder': temporary, 'video_quackback_folder': 'quackback'}.get
            self.assertEqual(Path(temporary) / 'video' / 'quackback', module.quackback_dir())
            absolute = Path(temporary) / 'clips'
            cfg.side_effect = {'video_quackback_folder': str(absolute)}.get
            self.assertEqual(absolute, module.quackback_dir())

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
    def test_remuxes_glstream_hls_with_audio_without_part_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            subprocess.run(
                ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                 '-f', 'lavfi', '-i', 'testsrc2=size=128x72:rate=10',
                 '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000',
                 '-t', '4', '-map', '0:v', '-map', '1:a',
                 '-c:v', 'libx264', '-g', '10', '-sc_threshold', '0', '-bf', '0',
                 '-threads', '1', '-c:a', 'aac', '-f', 'tee', hls_outputs(root, '/')],
                check=True, timeout=15,
            )
            replay = Quackback(root, seconds=2)
            replay.scan()
            duration, segments = replay.snapshot()
            self.assertEqual(2, duration)
            self.assertEqual(2, len(segments))
            private = root / 'private'
            clip = save_clip(private, segments, '../Demo mit Mira 🦆')
            self.assertIn('Demo_mit_Mira', clip.name)
            self.assertEqual(private, clip.parent)
            probe = subprocess.check_output(
                ['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_name:format=duration:format_tags=title',
                 '-of', 'json', str(clip)], timeout=15,
            )
            info = json.loads(probe)
            self.assertEqual(['h264', 'aac'], [track['codec_name'] for track in info['streams']])
            self.assertAlmostEqual(2, float(info['format']['duration']), delta=0.15)
            self.assertEqual('../Demo mit Mira 🦆', info['format']['tags']['title'])
            self.assertEqual(0o600, clip.stat().st_mode & 0o777)
            self.assertEqual([clip], list(private.iterdir()))
            with self.assertRaises(subprocess.CalledProcessError):
                save_clip(private, (b'not MPEG-TS',))
            self.assertEqual([clip], list(private.iterdir()))
