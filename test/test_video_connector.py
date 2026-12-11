import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from gdo.core.Connector import Connector
from gdo.core.method.launch import launch
from gdo.video.connector.Video import Video
from gdo.video.module_video import module_video


class VideoConnectorLifecycleTest(unittest.IsolatedAsyncioTestCase):
    def test_video_is_allowed_at_local_launch_level(self):
        server = MagicMock()
        server.get_connector_name.return_value = 'video'
        with patch.object(Connector, 'AVAILABLE', {'video': Video}), \
             patch.object(launch, 'LAUNCH_LEVEL', 3):
            self.assertTrue(launch.server_allowed(server))

    async def test_install_creates_one_video_server(self):
        module = module_video()
        with patch('gdo.video.module_video.GDO_Server.get_by_connector', side_effect=[None, object()]), \
             patch('gdo.video.module_video.GDO_Server.blank') as blank:
            await module.gdo_install()
            await module.gdo_install()
        blank.assert_called_once_with({'serv_name': 'Video', 'serv_connector': 'video'})
        blank.return_value.insert.assert_called_once()

    async def test_disabled_outputs_do_not_start_compositor(self):
        module = MagicMock()
        module.get_config_value.return_value = 'off'
        with patch.object(module_video, 'instance', return_value=module):
            connector = Video()
            self.assertTrue(await connector.gdo_connect())
        module.start_compositor.assert_not_called()

    async def test_manual_stream_resumes_only_in_screensharing_mode(self):
        for mode, resume, expected in (('screensharing', 'manual', True),
                                       ('screensharing', 'off', False),
                                       ('virtualwebcam', 'manual', False),
                                       ('off', 'manual', False)):
            with self.subTest(mode=mode, resume=resume):
                module = MagicMock()
                module.get_config_value.return_value = mode
                module.glstream_resume_mode.return_value = resume
                module.direct_stream.active.return_value = False
                with patch.object(module_video, 'instance', return_value=module), \
                     patch('gdo.video.connector.Video.asyncio.sleep', new_callable=AsyncMock) as overlay_ready, \
                     patch('gdo.video.method.stream_control.start_gl_stream', new_callable=AsyncMock) as start:
                    async def restore(*args, **kwargs):
                        module.start_compositor.assert_called_once()
                        overlay_ready.assert_awaited_once()
                    start.side_effect = restore
                    self.assertTrue(await Video().gdo_connect())
                if expected:
                    start.assert_awaited_once_with(module, mode='manual', restoring=True)
                else:
                    start.assert_not_awaited()

    async def test_show_stream_restores_preset_overlay_only_during_show(self):
        for live_mode in ('show', 'off'):
            with self.subTest(live_mode=live_mode):
                module, mira = MagicMock(), MagicMock()
                module.get_config_value.return_value = 'off'
                module.glstream_resume_mode.return_value = 'show'
                module.direct_stream.active.return_value = False
                mira.cfg_mira_livemode.return_value = live_mode
                with patch.object(module_video, 'instance', return_value=module), \
                     patch('gdo.base.ModuleLoader.ModuleLoader.instance',
                           return_value=MagicMock(get_module=MagicMock(return_value=mira))), \
                     patch('gdo.video.connector.Video.asyncio.sleep', new_callable=AsyncMock), \
                     patch('gdo.video.method.stream_control.start_gl_stream', new_callable=AsyncMock) as start:
                    self.assertTrue(await Video().gdo_connect())
                if live_mode == 'show':
                    module.start_compositor.assert_called_once_with(
                        mode_override='screensharing', live_override=False)
                    start.assert_awaited_once_with(module, mode='show', restoring=True)
                    self.assertEqual(module.direct_stream.directory, module._show_stream_run)
                else:
                    module.start_compositor.assert_not_called()
                    start.assert_not_awaited()

    async def test_disconnect_and_explicit_stop_handle_persistence_differently(self):
        from gdo.video.method.stream_control import stop_gl_stream
        module = MagicMock()
        module.glstream_lock = asyncio.Lock()
        module.stream_presence.expire = AsyncMock()
        with patch.object(module_video, 'instance', return_value=module):
            await Video().gdo_disconnect('restart')
        module.direct_stream.stop.assert_called_once()
        module.remember_glstream.assert_not_called()
        await stop_gl_stream(module)
        module.remember_glstream.assert_called_once_with('off')

    async def test_records_successful_start_and_honors_new_stop_before_restore(self):
        from gdo.video.method.stream_control import start_gl_stream
        module = MagicMock()
        module.glstream_lock = asyncio.Lock()
        module.glstream_resume_mode.return_value = 'off'
        with patch('gdo.video.method.stream_control._start_gl_stream', new_callable=AsyncMock) as start:
            self.assertFalse(await start_gl_stream(module, mode='manual', restoring=True))
            start.assert_not_awaited()
            start.side_effect = RuntimeError('encoder failed')
            with self.assertRaises(RuntimeError):
                await start_gl_stream(module)
            module.remember_glstream.assert_not_called()
            start.side_effect = None
            self.assertTrue(await start_gl_stream(module))
            module.remember_glstream.assert_called_once_with('manual')


if __name__ == '__main__':
    unittest.main()
