import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from gdo.video.module_video import module_video


class VideoConfigTest(unittest.TestCase):
    def setUp(self):
        geometry = patch.object(module_video, 'monitor_geometry', return_value=(1920, 1080, 1920, 0))
        geometry.start()
        self.addCleanup(geometry.stop)
        loader = patch('gdo.base.ModuleLoader.ModuleLoader.instance')
        loader.start().return_value.get_module.return_value = None
        self.addCleanup(loader.stop)

    def test_audio_is_an_optional_friendency(self):
        self.assertIn('audio', module_video().gdo_friendencies())

    def test_input_settings(self):
        from gdo.core.GDT_Path import GDT_Path
        with patch('gdo.ui.WithIcon.t', side_effect=lambda key: key), \
             patch('gdo.core.GDT_Permission.GDO_Permission.table'):
            fields = {field._name: field for field in module_video().gdo_module_config()}
        self.assertEqual(set(fields), {'video_mode', 'video_monitor', 'video_gdo_stream_key', 'video_desktop_url', 'video_bg_image_url', 'video_overlay_image_url', 'video_file_url',
                              'video_webcam_url', 'video_output_device', 'video_record_vaapi',
                              'video_duck_overlay', 'video_mic_overlay', 'video_duck3d_overlay', 'video_duck3d_pythonpath', 'video_output_preview', 'video_preview_w', 'video_preview_h', 'video_live', 'video_live_buffer', 'video_webrtc', 'video_stream_sidebar', 'video_show_various_folder', 'video_show_ws_chat', 'live_stream_needs_auth', 'live_stream_watch_permission', 'video_timer_frequency', 'video_commentary_log', 'video_temp_folder', 'video_thoughts_overlay', 'video_thoughts_audio', 'video_thoughts_translate', 'video_thoughts_on_error', 'video_ticker_translate', 'video_quackback_duration', 'video_quackback_key', 'video_quackback_folder'})
        self.assertEqual('XF86Calculator', fields['video_quackback_key'].get_initial())
        self.assertEqual(fields['video_ticker_translate'].get_initial(), '0')
        self.assertEqual(fields['video_mode'].get_initial(), 'off')
        self.assertEqual(fields['video_monitor'].get_initial(), '2')
        self.assertIsInstance(fields['video_commentary_log'], GDT_Path)
        self.assertEqual(fields['video_preview_w'].get_initial(), '320')
        self.assertEqual(fields['video_preview_h'].get_initial(), '180')
        self.assertEqual(set(fields['video_mode'].init_choices()), {'off', 'virtualwebcam', 'screensharing'})
        self.assertTrue(all(field.has_tooltip() for field in fields.values()))
        field = fields['video_temp_folder']
        self.assertIsInstance(field, GDT_Path)
        self.assertEqual('~/', field.get_initial())
        self.assertTrue(field._path_is_dir)

    def test_temporary_media_folders_are_created_on_demand(self):
        module = module_video()
        with TemporaryDirectory() as home, patch.dict('os.environ', {'HOME': home}), \
                patch.object(module, 'get_config_val', return_value='~/'):
            root = Path(home)
            self.assertEqual([], list(root.iterdir()))
            self.assertEqual(root / 'image', module.temp_media_dir('image'))
            self.assertEqual(root / 'video', module.temp_media_dir('video'))
            self.assertTrue(all(path.is_dir() for path in root.iterdir()))

    def test_screensharing_uses_full_desktop_overlay(self):
        module = module_video()
        with patch.object(module, 'get_config_value', return_value='screensharing'), \
             patch.object(module, 'get_config_val', return_value='/image.png'), \
             patch.object(module, 'restore_overlays'), \
             patch('gdo.video.module_video.DesktopOverlay') as overlay:
            module.start_compositor()
        overlay.assert_called_once_with(screensharing=True, geometry=(1920, 1080, 1920, 0))
        overlay.return_value.start.assert_called_once_with('/image.png')

    def test_screensharing_does_not_use_composite_background(self):
        module = module_video()
        with patch.object(module, 'get_config_value', return_value='screensharing'), \
             patch.object(module, 'get_config_val', return_value='/overlay.png') as config, \
             patch.object(module, 'restore_overlays'), \
             patch('gdo.video.module_video.DesktopOverlay') as overlay:
            module.start_compositor()
        config.assert_any_call('video_overlay_image_url')
        self.assertNotIn('video_bg_image_url', [call.args[0] for call in config.call_args_list])
        overlay.return_value.start.assert_called_once_with('/overlay.png')
        with self.assertRaises(ValueError):
            from gdo.video.DesktopOverlay import DesktopOverlay
            DesktopOverlay().set_layer('bg_image', True)

    def test_screensharing_can_also_start_virtual_camera(self):
        module = module_video()
        values = {'video_mode': 'screensharing', 'video_live': True}
        strings = {'video_overlay_image_url': '/overlay.png', 'video_desktop_url': ':0.0',
                   'video_output_device': '/dev/video2'}
        with patch.object(module, 'get_config_value', side_effect=values.get), \
             patch.object(module, 'get_config_val', side_effect=strings.get), \
             patch('gdo.video.module_video.DesktopOverlay') as overlay:
            module.start_compositor()
        overlay.return_value.start_virtual_output.assert_called_once_with(':0.0', '/dev/video2')

    def test_virtual_camera_failure_stops_new_overlay(self):
        module = module_video()
        values = {'video_mode': 'screensharing', 'video_live': True}
        with patch.object(module, 'get_config_value', side_effect=values.get), \
             patch.object(module, 'get_config_val', return_value='test'), \
             patch('gdo.video.module_video.DesktopOverlay') as overlay:
            overlay.return_value.start_virtual_output.side_effect = ValueError('bad device')
            with self.assertRaisesRegex(ValueError, 'bad device'):
                module.start_compositor()
        overlay.return_value.stop.assert_called_once()

    def test_direct_stream_mode_suppresses_virtual_camera(self):
        module = module_video()
        with patch.object(module, 'is_stream_only', return_value=True), \
             patch.object(module, 'get_config_val', return_value='/overlay.png'), \
             patch.object(module, 'restore_overlays'), \
             patch('gdo.video.module_video.DesktopOverlay') as overlay:
            module.start_compositor(mode_override='screensharing', live_override=True)
            overlay.return_value.start.assert_called_once_with('/overlay.png')
            overlay.return_value.start_virtual_output.assert_not_called()

    def test_testdog_screensharing_never_starts_virtual_camera(self):
        from gdo.base.Application import Application
        module = module_video()
        values = {'video_mode': 'screensharing', 'video_live': True}
        with patch.object(Application, 'CONFIG_PATH', '/home/gizmore/www/pygdo/protected/pygdo_tes.toml'), \
             patch.object(module, 'get_config_value', side_effect=values.get), \
             patch.object(module, 'get_config_val', return_value='/overlay.png'), \
             patch('gdo.video.module_video.DesktopOverlay') as overlay:
            module.start_compositor()
        overlay.return_value.start_virtual_output.assert_not_called()
