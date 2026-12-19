import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from PIL import Image
from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.video.DesktopOverlay import DesktopOverlay
from gdo.video.MicrophoneLevel import MicrophoneLevel
from gdo.video.VideoConnector import VideoConnector
from gdo.video.method.ipc_liveshow import ipc_liveshow
from gdo.video.method.liveshow import liveshow
from gdo.video.StarWarsIPC import encode_text, decode_text
from gdo.video.module_video import module_video


class LiveShowTest(unittest.IsolatedAsyncioTestCase):
    def test_live_short_trigger(self):
        self.assertEqual('live', liveshow.gdo_trig())
        with patch.object(liveshow, 'gdo_module', return_value=type('Module', (), {'get_name': 'video'})()):
            self.assertEqual('video.liveshow', liveshow.gdo_trigger())

    def setUp(self):
        Application.mode(Mode.render_cli)

    def test_queues_command(self):
        method = liveshow()
        method.param_val = MagicMock(return_value='show')
        method.reply = MagicMock()
        db = MagicMock()
        db.is_in_transaction.return_value = False
        with patch.object(Application, 'db', return_value=db), patch('gdo.video.method.liveshow.IPC.send_to_dog') as send:
            method.gdo_execute()
        send.assert_called_once_with('video.ipc_liveshow', ['show'])

    def test_no_argument_reports_persisted_flag_without_queuing(self):
        method = liveshow()
        method.param_val = MagicMock(return_value=None)
        method.reply = MagicMock(side_effect=lambda key, args: (key, args))
        mira = MagicMock()
        loader = MagicMock(get_module=MagicMock(return_value=mira))
        with patch('gdo.video.method.liveshow.ModuleLoader.instance', return_value=loader), \
                patch('gdo.video.method.liveshow.IPC.send_to_dog') as send:
            for state in ('off', 'work', 'show', 'discuss'):
                mira.cfg_mira_livemode.return_value = state
                self.assertEqual(('video_liveshow_status', (state,)), method.gdo_execute())
        send.assert_not_called()

    def test_enabled_is_optional_and_false_queues_disable(self):
        method = liveshow()
        self.assertFalse(method.gdo_parameters()[0]._not_null)
        method.param_val = MagicMock(return_value='0')
        method.reply = MagicMock()
        db = MagicMock()
        db.is_in_transaction.return_value = False
        with patch.object(Application, 'db', return_value=db), \
                patch('gdo.video.method.liveshow.IPC.send_to_dog') as send:
            method.gdo_execute()
        send.assert_called_once_with('video.ipc_liveshow', ['off'])

    def test_all_modes_and_invalid_input(self):
        method = liveshow()
        method.reply = MagicMock()
        method.err = MagicMock()
        db = MagicMock()
        db.is_in_transaction.return_value = False
        with patch.object(Application, 'db', return_value=db), patch('gdo.video.method.liveshow.IPC.send_to_dog') as send:
            modes = ['off', 'work', 'show', 'stream', 'discuss', 'movie', 'recording', 'night']
            for mode in (*modes, '1'):
                method.param_val = MagicMock(return_value=mode)
                method.gdo_execute()
            self.assertEqual([*modes, 'show'],
                             [call.args[1][0] for call in send.call_args_list])
            method.param_val = MagicMock(return_value='bad')
            method.gdo_execute()
            method.err.assert_called_once_with('video_liveshow_invalid')
            self.assertEqual(len(modes) + 1, send.call_count)

    async def test_stream_mode_keeps_duck_without_meter_or_announcement(self):
        handler = ipc_liveshow()
        handler.param_val = MagicMock(return_value='stream')
        handler.empty = MagicMock()
        mira = MagicMock()
        mira.cfg_mira_livemode.return_value = 'show'
        mira.save_config_val = AsyncMock()
        with patch.object(Application, 'IS_DOG', True), \
                patch('gdo.video.method.ipc_liveshow.ModuleLoader.instance',
                      return_value=MagicMock(get_module=MagicMock(return_value=mira))), \
                patch('gdo.video.method.ipc_liveshow.IPC.execute_dog_event', new_callable=AsyncMock) as send:
            await handler.gdo_execute()
        mira.save_config_val.assert_awaited_once_with('mira_livemode', 'stream', force=True)
        self.assertEqual([('video.ipc_duck3d', ['1']), ('video.ipc_mic', ['0'])],
                         [call.args for call in send.await_args_list])

    async def test_stream_mode_keeps_speech_and_disables_other_outputs(self):
        from gdo.mira.GDT_MiraLiveMode import GDT_MiraLiveMode
        from gdo.video.DesktopOverlay import DesktopOverlay
        module = module_video()
        module.connector = MagicMock(spec=DesktopOverlay)
        camera = module.connector.virtual_output = MagicMock()
        module._commentary_follower = MagicMock()
        module.direct_stream = MagicMock()
        module.youtube_sender = MagicMock()
        module.youtube_sender.status.return_value = 'running'
        with patch.object(module, 'stop_movie', new_callable=AsyncMock) as stop_movie:
            await module.on_mira_livemode_changed(None, GDT_MiraLiveMode().val('stream'))
        stop_movie.assert_awaited_once()
        module._commentary_follower.set_mode.assert_called_once_with('stream')
        module.connector.live_indicator.assert_called_once_with('off', None, None)
        self.assertEqual([], module.direct_stream.mock_calls)
        module.youtube_sender.stop.assert_called_once_with()
        module.youtube_sender.start.assert_not_called()
        self.assertIsNone(module.connector.virtual_output)
        camera.stop.assert_called_once_with()
        module.connector.stop.assert_not_called()

    async def test_context_only_modes_do_not_toggle_capture_or_announce(self):
        handler = ipc_liveshow()
        handler.param_val = MagicMock(return_value='recording')
        handler.empty = MagicMock()
        mira = MagicMock()
        mira.cfg_mira_livemode.return_value = 'show'
        mira.save_config_val = AsyncMock()
        with patch.object(Application, 'IS_DOG', True), \
                patch('gdo.video.method.ipc_liveshow.ModuleLoader.instance', return_value=MagicMock(get_module=MagicMock(return_value=mira))), \
                patch('gdo.video.method.ipc_liveshow.IPC.execute_dog_event', new_callable=AsyncMock) as send:
            for mode in ('recording', 'night'):
                with self.subTest(mode=mode):
                    mira.save_config_val.reset_mock()
                    handler.param_val.return_value = mode
                    await handler.gdo_execute()
                    mira.save_config_val.assert_awaited_once_with('mira_livemode', mode, force=True)
        send.assert_not_awaited()

    async def test_dog_persists_mode(self):
        handler = ipc_liveshow()
        handler.param_val = MagicMock(return_value='show')
        handler.empty = MagicMock()
        mira = MagicMock()
        mira.cfg_mira_livemode.return_value = 'off'
        mira.save_config_val = AsyncMock()
        with patch.object(Application, 'IS_DOG', True), \
                patch('gdo.video.method.ipc_liveshow.ModuleLoader.instance', return_value=MagicMock(get_module=MagicMock(return_value=mira))), \
                patch('gdo.video.method.ipc_liveshow.IPC.execute_dog_event', new_callable=AsyncMock) as send:
            await handler.gdo_execute()
        mira.save_config_val.assert_awaited_once_with('mira_livemode', 'show', force=True)
        self.assertEqual([('video.ipc_duck3d', ['1']), ('video.ipc_mic', ['1'])],
                         [call.args for call in send.await_args_list if call.args[0] != 'chat.shout'])

    async def test_announces_only_transitions(self):
        handler = ipc_liveshow()
        handler.empty = MagicMock()
        mira = MagicMock()
        mira.save_config_val = AsyncMock()
        with patch.object(Application, 'IS_DOG', True), \
                patch('gdo.video.method.ipc_liveshow.ModuleLoader.instance', return_value=MagicMock(get_module=MagicMock(return_value=mira))), \
                patch('gdo.video.method.ipc_liveshow.IPC.execute_dog_event', new_callable=AsyncMock) as send:
            for previous, mode in (('off', 'show'), ('show', 'show'), ('show', 'off'), ('off', 'off')):
                mira.cfg_mira_livemode.return_value = previous
                handler.param_val = MagicMock(return_value=mode)
                await handler.gdo_execute()
            notices = [call for call in send.await_args_list if call.args[0] == 'chat.shout']
            self.assertEqual(2, len(notices))
            self.assertIn('may be visible', notices[0].args[1][0])
            self.assertIn('does not independently confirm', notices[1].args[1][0])
            overlays = [call.args for call in send.await_args_list if call.args[0] != 'chat.shout']
            self.assertEqual(['1', '1', '1', '1', '0', '0', '0', '0'],
                             [args[1][0] for args in overlays])

    async def test_show_preset_prepares_overlay_and_mixes_mic_without_transcription(self):
        handler = ipc_liveshow()
        handler.param_val = MagicMock(return_value='show')
        handler.param_value = MagicMock(return_value=True)
        handler.empty = MagicMock()
        mira, video, audio = MagicMock(), MagicMock(), MagicMock()
        mira.cfg_mira_livemode.return_value = 'show'
        mira.save_config_val = AsyncMock()
        video.connector = MagicMock(spec=DesktopOverlay)
        video.connector.is_running.side_effect = [False, True]
        video.direct_stream.active.return_value = False
        video.direct_stream.directory = '/stream/run-preset'
        audio.save_config_val = AsyncMock()
        audio.microphone.reconcile = AsyncMock()
        audio.meter_only.running.return_value = False
        audio.meter_only.start = AsyncMock()
        loader = MagicMock(get_module={'mira': mira, 'video': video, 'audio': audio}.get)
        with patch.object(Application, 'IS_DOG', True), \
             patch('gdo.video.method.ipc_liveshow.ModuleLoader.instance', return_value=loader), \
             patch('gdo.video.method.ipc_liveshow.IPC.execute_dog_event', new_callable=AsyncMock) as send, \
             patch('gdo.video.method.stream_control.start_gl_stream', new_callable=AsyncMock) as start:
            await handler.gdo_execute()
        video.start_compositor.assert_called_once_with(mode_override='screensharing', live_override=False)
        audio.save_config_val.assert_awaited_once_with('audio_microphone', '0')
        audio.microphone.reconcile.assert_awaited_once()
        audio.meter_only.start.assert_awaited_once()
        self.assertTrue(video._show_meter_started)
        self.assertEqual('/stream/run-preset', video._show_stream_run)
        self.assertEqual([('video.ipc_duck3d', ['1']), ('video.ipc_mic', ['1']),
                          ('video.ipc_thoughts', ['1', '1'])], [call.args for call in send.await_args_list])
        start.assert_awaited_once_with(video, mode='show')

    async def test_off_only_stops_stream_and_meter_owned_by_preset(self):
        video, audio = MagicMock(), MagicMock()
        audio.meter_only.stop = AsyncMock()
        loader = MagicMock(get_module={'video': video, 'audio': audio}.get)
        with patch('gdo.video.method.stream_control.stop_gl_stream', new_callable=AsyncMock) as stop:
            video._show_stream_run = '/stream/old-preset'
            video.direct_stream.directory = '/stream/manual'
            video._show_meter_started = False
            await ipc_liveshow.stop_show_preset(loader)
            stop.assert_not_awaited()
            audio.meter_only.stop.assert_not_awaited()
            video._show_stream_run = video.direct_stream.directory
            video._show_meter_started = True
            await ipc_liveshow.stop_show_preset(loader)
            stop.assert_awaited_once_with(video)
            audio.meter_only.stop.assert_awaited_once()

    async def test_event_updates_video_without_starting_capture(self):
        from gdo.mira.GDT_MiraLiveMode import GDT_MiraLiveMode
        module = module_video()
        module.connector = MagicMock()
        field = GDT_MiraLiveMode().val('show')
        await module.on_mira_livemode_changed(None, field)
        module.connector.liveshow.assert_called_once_with(True)
        module.connector.live_indicator.assert_called_once_with('show', None, None)
        module.connector.start.assert_not_called()
        module.connector.microphone_meter.assert_not_called()

    def test_indicator_names_follow_mode(self):
        mira = MagicMock()
        mira.cfg_agent_name.return_value = 'Simion'
        mira.get_config_value.return_value.get_name.return_value = 'Shippi'
        loader = MagicMock()
        loader.get_module.side_effect = lambda name: {'mira': mira}.get(name)
        with patch('gdo.base.ModuleLoader.ModuleLoader.instance', return_value=loader):
            self.assertEqual('Shippi', module_video.indicator_name('show'))
            self.assertEqual('Shippi', module_video.indicator_name('recording'))
            self.assertEqual('Shippi', module_video.indicator_name('work'))
            mira.get_config_value.return_value = None
            self.assertIsNone(module_video.indicator_name('show'))

    async def test_night_mutes_commentary_without_exposing_presence_or_touching_capture(self):
        from gdo.mira.GDT_MiraLiveMode import GDT_MiraLiveMode
        module = module_video()
        module.connector = MagicMock()
        module._commentary_follower = MagicMock()
        await module.on_mira_livemode_changed(None, GDT_MiraLiveMode().val('night'))
        module._commentary_follower.set_mode.assert_called_once_with('night')
        module.connector.live_indicator.assert_called_once_with('off', None, None)
        module.connector.start.assert_not_called()
        module.connector.stop.assert_not_called()
        module.connector.microphone_meter.assert_not_called()

    def test_composite_frame_turns_red(self):
        frame = Image.new('RGB', (640, 360))
        # An empty ticker has no frame. Supply visible text without consuming live items.
        with patch('gdo.audio.meter.MicrophoneMeter.snapshot', return_value=('off', 0)), \
                patch('gdo.video.MicrophoneLevel.MicTicker.snapshot', return_value=('Live', 0)), \
                patch('gdo.video.MicrophoneLevel.MicTicker.finish'), \
                patch('gdo.video.MicrophoneLevel.MicTicker.shown'):
            MicrophoneLevel(True).draw(frame)
        self.assertEqual(frame.getpixel((458, 326)), (255, 35, 35))

    def test_connector_tracks_mode_before_meter_created(self):
        worker = VideoConnector()
        worker.worker = MagicMock()
        worker.worker.is_alive.return_value = True
        worker.liveshow(True)
        worker.microphone_meter(True)
        self.assertTrue(worker.effects.get('mic').liveshow)
        worker.liveshow(False)
        self.assertFalse(worker.effects.get('mic').liveshow)

    def test_desktop_sends_state_without_starting_meter(self):
        worker = DesktopOverlay(screensharing=True)
        worker.process = MagicMock()
        worker.process.poll.return_value = None
        with patch.object(worker, '_send_payload') as send:
            worker.liveshow(True)
        send.assert_called_once_with({'effect': 'liveshow', 'enabled': True})
        self.assertIsNone(worker._mic_stop)
