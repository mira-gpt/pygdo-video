import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, call, mock_open, patch

from gdo.base.Application import Application
from gdo.base.Events import Events
from gdo.base.Render import Mode
from gdo.core.GDT_Secret import GDT_Secret
from gdo.core.GDT_Permission import GDT_Permission
from gdo.video.DirectStream import AUDIO_PLAYLIST, DirectStream, active_asset, hls_outputs, process_start
from gdo.video.Recording import Recording
from gdo.video.StreamAuth import authorized
from gdo.video.module_video import module_video


class DirectStreamTest(unittest.TestCase):
    def setUp(self):
        Application.mode(Mode.render_cli)
        self.enterContext(patch.object(Application, 'EVENTS', Events(), create=True))
        loader = self.enterContext(patch.object(Application, 'LOADER', create=True))
        loader.get_module.return_value = None

    def test_stream_source_event_per_render(self):
        from gdo.video.method.stream import stream
        Application.EVENTS.subscribe_once('video_stream_sources', lambda sources: sources.update(
            Twitch='https://twitch.tv/demo', Discord='javascript:alert(1)', YouTube='https://youtube.com/@demo/live'))
        with patch('gdo.video.method.stream.href', return_value='/offer'):
            html = stream().render_sources(True)
        positions = [html.index(label) for label in ('WebRTC', 'Twitch', 'Discord', 'HLS', 'YouTube')]
        self.assertEqual(sorted(positions), positions)
        self.assertIn('href="https://twitch.tv/demo"', html)
        self.assertIn('disabled>Discord', html)
        self.assertNotIn('javascript:', html)
        self.assertIn('id="live-rtc"', html)
        self.assertIn('disabled>Twitch', stream().render_sources(False))

    def test_radio_button_requires_radio_module(self):
        from gdo.video.method.stream import stream
        with patch('gdo.video.method.stream.module_enabled') as enabled, \
                patch('gdo.video.method.stream.href', return_value='/radio.stream.html') as url:
            enabled.return_value = False
            self.assertNotIn('>Radio</a>', stream().render_sources(False))
            enabled.return_value = True
            self.assertIn('<a href="/radio.stream.html">Radio</a>', stream().render_sources(False))
            enabled.assert_called_with('radio')
            url.assert_called_once_with('radio', 'stream')

    def test_rtc_checks_access_before_contacting_relay(self):
        from gdo.video.method.stream_rtc import stream_rtc
        with patch('gdo.video.method.stream_rtc.require_stream_access', return_value=False), \
                patch('gdo.video.method.stream_rtc.negotiate') as relay:
            stream_rtc().gdo_execute()
            relay.assert_not_called()

    def test_rtc_only_for_active_run_when_enabled(self):
        from gdo.video.method.stream_rtc import stream_rtc
        method = stream_rtc().input('offer', 'v=0')
        with patch('gdo.video.method.stream_rtc.require_stream_access', return_value=True), \
                patch.object(Application, 'get_request_method', return_value='POST'), \
                patch.object(Application, 'get_client_header', return_value='1'), \
                patch.object(module_video, 'instance') as mod, \
                patch('gdo.video.method.stream_rtc.active_asset') as asset, \
                patch('gdo.video.method.stream_rtc.negotiate') as relay:
            mod.return_value.get_config_value.return_value = False
            self.assertEqual('404 Not Found', method.gdo_execute().status)
            mod.return_value.get_config_value.return_value = True
            asset.return_value = None
            self.assertEqual('404 Not Found', method.gdo_execute().status)
            relay.assert_not_called()
            asset.return_value = Path('run-demo/index.m3u8')
            method.gdo_execute()
            relay.assert_called_once_with('run-demo', 'v=0')

    def test_sidebar_stream_status_requires_fresh_playlist(self):
        from gdo.video.method.stream_status import stream_status
        with tempfile.TemporaryDirectory() as temporary:
            playlist = Path(temporary) / 'index.m3u8'
            playlist.write_text('#EXTM3U\n')
            with patch('gdo.video.method.stream_status.active_asset', return_value=playlist), \
                    patch('gdo.video.method.stream_status.StreamPresence.viewer_count', return_value=2), \
                    patch.object(Application, 'header') as header:
                response = stream_status().gdo_execute()
                self.assertEqual('200 OK', response.status)
                self.assertEqual(b'{"status":"on"}', response.body)
                header.assert_any_call('X-Stream-Viewers', '2')
                os.utime(playlist, (time.time() - 30, time.time() - 30))
                response = stream_status().gdo_execute()
                self.assertEqual('200 OK', response.status)
                self.assertEqual(b'{"status":"off"}', response.body)

    def test_optional_key_requires_basic_auth_and_tls(self):
        encoded = base64.b64encode('viewer:correct'.encode()).decode()
        self.assertTrue(authorized(None, None, False))
        self.assertTrue(authorized('correct', 'Basic ' + encoded, True))
        self.assertFalse(authorized('correct', 'Basic ' + encoded, False))
        self.assertFalse(authorized('wrong', 'Basic ' + encoded, True))
        self.assertFalse(authorized('correct', 'Basic ', True))
        self.assertFalse(authorized('correct', 'Basic !!!', True))

    def test_key_challenges_only_over_tls(self):
        from gdo.video.StreamAuth import require_stream_access
        with patch('gdo.video.StreamAuth.stream_key', return_value='correct'), \
             patch('gdo.video.StreamAuth.needs_login', return_value=False), \
             patch('gdo.video.StreamAuth.watch_permission_id', return_value=None), \
             patch.object(Application, 'get_client_header', return_value=None), \
             patch.object(Application, 'header') as header, \
             patch.object(Application, 'status') as status, \
             patch.object(Application, 'is_tls', return_value=True):
            self.assertFalse(require_stream_access())
            status.assert_called_with('401 Unauthorized')
            self.assertTrue(any(call.args[0] == 'WWW-Authenticate' for call in header.call_args_list))
        with patch('gdo.video.StreamAuth.stream_key', return_value='correct'), \
             patch('gdo.video.StreamAuth.needs_login', return_value=False), \
             patch('gdo.video.StreamAuth.watch_permission_id', return_value=None), \
             patch.object(Application, 'get_client_header', return_value=None), \
             patch.object(Application, 'header') as header, \
             patch.object(Application, 'status') as status, \
             patch.object(Application, 'is_tls', return_value=False):
            self.assertFalse(require_stream_access())
            status.assert_called_with('403 Forbidden')
            self.assertFalse(any(call.args[0] == 'WWW-Authenticate' for call in header.call_args_list))

    def test_key_is_optional_secret(self):
        with patch('gdo.core.GDT_Permission.GDO_Permission.table', return_value=MagicMock()):
            fields = {field.get_name(): field for field in module_video().gdo_module_config()}
        key = fields['video_gdo_stream_key']
        self.assertIsInstance(key, GDT_Secret)
        self.assertFalse(key._not_null)
        self.assertIsInstance(fields['live_stream_watch_permission'], GDT_Permission)
        self.assertFalse(fields['live_stream_watch_permission']._not_null)
        self.assertEqual('0', fields['live_stream_needs_auth'].get_initial())
        self.assertEqual('0', fields['video_show_ws_chat'].get_initial())

    def test_stream_chat_is_optional_and_uses_the_existing_session(self):
        from gdo.video.method.stream import stream
        method = stream()
        method.t = lambda key, args: key
        method._env_user = MagicMock()
        with (patch('gdo.video.method.stream.module_video.instance') as video,
              patch('gdo.video.method.stream.module_enabled') as enabled):
            for configured, installed in ((False, False), (False, True), (True, False)):
                video.return_value.get_config_value.return_value = configured
                enabled.return_value = installed
                self.assertEqual('', method.render_chat())
            enabled.return_value = True
            with patch('gdo.websocket.module_websocket.module_websocket.instance') as ws:
                ws.return_value = object()
                self.assertEqual('', method.render_chat())
                ws.return_value = MagicMock()
                embed = ws.return_value.embed_chat
                embed.return_value.render_html.return_value = '<section data-ws-chat="0--"></section>'
                self.assertIn('data-ws-chat="0--"', method.render_chat())
                embed.assert_called_once_with(method._env_user, allow_dog_cmds=False)
            enabled.assert_called_with('websocket')

    def test_session_and_permission_guards_compose_with_stream_key(self):
        from gdo.video.StreamAuth import require_stream_access
        user = MagicMock()
        permission = MagicMock()
        permission.get_name.return_value = 'streamer'
        with patch('gdo.video.StreamAuth.needs_login', return_value=True), \
             patch('gdo.video.StreamAuth.watch_permission_id', return_value='7'), \
             patch('gdo.video.StreamAuth.GDO_User.current', return_value=user), \
             patch('gdo.video.StreamAuth.GDO_Permission.table') as table, \
             patch('gdo.video.StreamAuth.stream_key', return_value='correct'), \
             patch.object(Application, 'get_client_header', return_value=None), \
             patch.object(Application, 'is_tls', return_value=True), \
             patch.object(Application, 'header'), patch.object(Application, 'status') as status:
            table.return_value.get_by_id.return_value = permission
            user.is_authenticated.return_value = False
            self.assertFalse(require_stream_access())
            status.assert_called_with('403 Forbidden')
            user.is_authenticated.return_value = True
            user.has_permission.return_value = False
            self.assertFalse(require_stream_access())
            status.assert_called_with('403 Forbidden')
            user.has_permission.return_value = True
            self.assertFalse(require_stream_access())
            status.assert_called_with('401 Unauthorized')
            with patch.object(Application, 'get_client_header', return_value='Basic ' + base64.b64encode(b'viewer:correct').decode()):
                self.assertTrue(require_stream_access())
            table.return_value.get_by_id.return_value = None
            self.assertFalse(require_stream_access())
            status.assert_called_with('403 Forbidden')

    def test_unconfigured_stream_remains_public(self):
        from gdo.video.StreamAuth import require_stream_access
        with patch('gdo.video.StreamAuth.needs_login', return_value=False), \
             patch('gdo.video.StreamAuth.watch_permission_id', return_value=None), \
             patch('gdo.video.StreamAuth.GDO_User.current') as current, \
             patch('gdo.video.StreamAuth.stream_key', return_value=None), \
             patch.object(Application, 'get_client_header', return_value=None), \
             patch.object(Application, 'is_tls', return_value=False), \
             patch.object(Application, 'header'):
            self.assertTrue(require_stream_access())
            current.assert_not_called()

    @patch('gdo.video.DirectStream.amd_render_device', return_value='/dev/dri/renderD129')
    def test_command_captures_both_audio_sources_once(self, _device):
        command = DirectStream.command(':0.0', 'speaker', 'mic', Path('/tmp/example'))
        self.assertIn('speaker.monitor', command)
        self.assertIn('mic', command)
        self.assertIn('amix=inputs=2', command[command.index('-filter_complex') + 1])
        self.assertEqual('/dev/dri/renderD129', command[command.index('-vaapi_device') + 1])
        self.assertEqual('pad=ceil(iw/2)*2:ceil(ih/2)*2,format=nv12,hwupload',
                         command[command.index('-vf') + 1])
        self.assertEqual('h264_vaapi', command[command.index('-c:v') + 1])
        self.assertEqual('4M', command[command.index('-b:v') + 1])
        self.assertEqual(['-f', 'tee'], command[-3:-1])
        self.assertEqual(2, command[-1].count('hls_time=1:hls_list_size=8'))
        self.assertEqual(1, command.count('-c:a'))
        self.assertEqual(command[command.index('-framerate') + 1], command[command.index('-g') + 1])
        for flag in ('-bf', '-idr_interval'):
            self.assertEqual('0', command[command.index(flag) + 1])
        self.assertEqual(2, command[-1].count('/video.stream_asset.html?_asset='))
        self.assertIn('select=a', command[-1])
        self.assertIn('/demo/video.stream_asset.html?_asset=',
                      DirectStream.command(':0', 'speaker', 'mic', Path('/tmp/example'), '/demo/')[-1])
        with self.assertRaises(ValueError):
            DirectStream.command('http://example', 'speaker', 'mic', Path('/tmp/example'))
        with self.assertRaises(ValueError):
            DirectStream.command(':0', 'speaker', 'mic', Path('/tmp/example'), '//other-host/')

    @patch('gdo.video.DirectStream.amd_render_device', return_value='/dev/dri/renderD129')
    def test_rtc_without_microphone_uses_one_monitor(self, _device):
        args = DirectStream.command(':0', 'speaker', None, Path('/tmp/run-demo'), webrtc=True)
        self.assertEqual(1, args.count('pulse'))
        self.assertEqual(1, args.count('speaker.monitor'))
        self.assertIn('[1:a]anull,asplit=2[a][rtc]', args)
        self.assertIn('select=0,2:f=rtsp', args[-1])

    @patch('gdo.video.DirectStream.Path.glob', return_value=[])
    def test_command_requires_an_amd_render_device(self, _nodes):
        with self.assertRaisesRegex(RuntimeError, 'requires an AMD VAAPI render device'):
            DirectStream.command(':0', 'speaker', 'mic', Path('/tmp/example'))

    def test_stream_controls_are_admin_only_and_queue_to_dog(self):
        from gdo.video.method.stream_menu import stream_menu
        method = stream_menu()
        method._env_user = MagicMock()
        method._env_user.is_admin.return_value = True
        method._env_user.has_permission.return_value = False
        form = MagicMock()
        method.gdo_create_form(form)
        self.assertEqual(2, len(form.actions().add_fields.call_args.args))
        form.actions().add_field.assert_not_called()
        with patch('gdo.video.method.stream_menu.IPC.send_to_dog') as send, patch.object(Application, 'db') as db:
            db.return_value.is_in_transaction.return_value = False
            method.enable_stream()
            send.assert_called_once_with('video.stream_control', ['1'])
            send.reset_mock()
            method.disable_stream()
            send.assert_called_once_with('video.stream_control', ['0'])
        method._env_user.is_admin.return_value = False
        form = MagicMock()
        method.gdo_create_form(form)
        form.add_field.assert_not_called()
        with patch.object(method, 'err', return_value=None), patch('gdo.video.method.stream_menu.IPC.send_to_dog') as send:
            method.enable_stream()
            send.assert_not_called()

    def test_disable_stream_stops_twitch_for_owner_only_after_commit(self):
        from gdo.video.method.stream_menu import stream_menu
        method = stream_menu()
        user = method._env_user = MagicMock()
        user.is_admin.return_value = user.is_authenticated.return_value = True
        user.has_permission.side_effect = lambda role: role == 'owner'
        with (patch('gdo.video.method.stream_menu.module_enabled', return_value=True) as enabled,
              patch.object(Application, 'db') as db,
              patch.object(Application, 'defer_after_commit') as defer,
              patch('gdo.video.method.stream_menu.IPC.send_to_dog') as send):
            db.return_value.is_in_transaction.return_value = True
            method.disable_stream()
            send.assert_not_called()
            self.assertEqual(defer.call_args_list, [
                call(send, 'twitch.stream', ['stop']),
                call(send, 'video.stream_control', ['0']),
            ])
            db.return_value.is_in_transaction.return_value = False
            method.disable_stream()
            self.assertEqual(send.call_args_list, [
                call('twitch.stream', ['stop']), call('video.stream_control', ['0']),
            ])
            send.reset_mock()
            method.enable_stream()
            send.assert_called_once_with('video.stream_control', ['1'])
            send.reset_mock()
            enabled.return_value = False
            method.disable_stream()
            send.assert_called_once_with('video.stream_control', ['0'])

    def test_studio_buttons(self):
        from gdo.form.GDT_Form import GDT_Form
        from gdo.video.method.stream_menu import stream_menu
        method = stream_menu()
        method.t = lambda key, args: key
        user = method._env_user = MagicMock()
        user.is_authenticated.return_value = user.is_admin.return_value = True
        user.has_permission.side_effect = lambda role: role == 'owner'
        with (patch('gdo.video.method.stream_menu.module_enabled', return_value=True) as enabled,
              patch.object(Application, 'db') as db,
              patch.object(Application, 'defer_after_commit') as defer,
              patch('gdo.video.method.stream_menu.IPC.send_to_dog') as send,
              patch.object(method, 'err')):
            form = GDT_Form()
            method.gdo_create_form(form)
            buttons = {button.get_name(): button for button in form.actions().all_fields()}
            self.assertEqual(set(buttons), {'enable_stream', 'disable_stream',
                                            'start_recording', 'stop_recording', 'go_live_twitch'})
            send.assert_not_called()
            db.return_value.is_in_transaction.return_value = False
            for name, event, action in [('start_recording', 'video.ipc_record', 'start'),
                                        ('stop_recording', 'video.ipc_record', 'stop'),
                                        ('go_live_twitch', 'twitch.stream', 'start')]:
                buttons[name].call()
                send.assert_called_once_with(event, [action])
                send.reset_mock()
            db.return_value.is_in_transaction.return_value = True
            buttons['go_live_twitch'].call()
            defer.assert_called_once_with(send, 'twitch.stream', ['start'])
            defer.reset_mock()
            enabled.return_value = False
            form = GDT_Form()
            method.gdo_create_form(form)
            self.assertNotIn('go_live_twitch', [b.get_name() for b in form.actions().all_fields()])
            buttons['go_live_twitch'].call()
            user.has_permission.side_effect = None
            user.has_permission.return_value = False
            buttons['start_recording'].call()
            user.has_permission.return_value = True
            user.is_authenticated.return_value = False
            buttons['stop_recording'].call()
            send.assert_not_called()
            defer.assert_not_called()

    def test_stream_menu_only_processes_post_after_access_check(self):
        from gdo.video.method.stream_menu import stream_menu
        method = stream_menu()
        self.assertEqual('admin', method.gdo_user_permission())
        self.assertEqual('web', method.gdo_connectors())
        self.assertTrue(method.gdo_needs_authentication())
        with (patch('gdo.video.method.stream_menu.require_stream_access') as guard,
              patch.object(Application, 'get_request_method', return_value='GET') as verb,
              patch.object(method, 'render_page') as render,
              patch.object(method, 'err') as err,
              patch('gdo.form.MethodForm.MethodForm.gdo_execute') as submit):
            method.gdo_execute()
            render.assert_called_once()
            submit.assert_not_called()
            verb.return_value = 'POST'
            guard.return_value = False
            method.gdo_execute()
            err.assert_called_once()
            submit.assert_not_called()
            guard.return_value = True
            method.gdo_execute()
            submit.assert_called_once()

    def test_stream_menu_link_is_visible_for_admins_only(self):
        from gdo.video.method.stream import stream
        method = stream()
        method.t = lambda key, args: key
        method._env_user = MagicMock()
        config = MagicMock()
        config.www_path.return_value = '/hls.js'
        config.get_config_value.side_effect = {'video_webrtc': False, 'video_live_buffer': 1.5, 'video_show_ws_chat': False, 'video_show_various_folder': False}.__getitem__
        with (patch('gdo.video.method.stream.module_video.instance', return_value=config),
              patch('gdo.ui.WithIcon.t', return_value=''),
              patch('gdo.video.method.stream.href', side_effect=lambda _module, name, *_args: '/' + name)):
            method._env_user.is_admin.return_value = True
            admin = method.render_page()
            self.assertEqual('/stream_menu', admin._fields[-1].get_href())
            self.assertNotIn('<form', admin._fields[0].render_html())
            method._env_user.is_admin.return_value = False
            viewer = method.render_page().render_html()
            self.assertNotIn('stream_menu', viewer)
            self.assertNotIn('<form', viewer)

    def test_assets_require_active_exact_run_and_safe_name(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / 'run-test'
            directory.mkdir()
            playlist = directory / 'index.m3u8'
            playlist.write_text('#EXTM3U\n')
            audio_playlist = directory / AUDIO_PLAYLIST
            audio_playlist.write_text('#EXTM3U\n')
            info = {'run': directory.name, 'pid': os.getpid(), 'start': process_start(os.getpid())}
            (root / 'active.json').write_text(json.dumps(info))
            self.assertEqual(playlist, active_asset(root, 'index.m3u8'))
            self.assertEqual(audio_playlist, active_asset(root, AUDIO_PLAYLIST))
            self.assertIsNone(active_asset(root, '../active.json'))
            self.assertIsNone(active_asset(root, 'segment_1.ts'))
            self.assertIsNone(active_asset(root, 'audio_1.ts'))
            info['start'] = 'stale'
            (root / 'active.json').write_text(json.dumps(info))
            self.assertIsNone(active_asset(root, 'index.m3u8'))

    def test_stop_only_removes_own_stream_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / 'run-test'
            directory.mkdir()
            (directory / 'index.m3u8').write_text('x')
            (directory / 'segment_00000001.ts').write_text('x')
            (directory / AUDIO_PLAYLIST).write_text('x')
            (directory / 'audio_00000001.ts').write_text('x')
            (directory / 'audio_00000002.ts.tmp').write_text('x')
            unrelated = root / 'other'
            unrelated.write_text('keep')
            manager = DirectStream(root)
            manager.directory = directory
            manager.process = MagicMock()
            manager.process.poll.return_value = 0
            manager.process.stdin = None
            self.assertTrue(manager.stop())
            self.assertFalse(directory.exists())
            self.assertEqual('keep', unrelated.read_text())

    def test_invalid_start_cleans_its_empty_run(self):
        with tempfile.TemporaryDirectory() as temporary, \
             patch.object(Recording, 'pulse_default', return_value='synthetic'):
            root = Path(temporary) / 'stream'
            manager = DirectStream(root)
            with self.assertRaises(ValueError):
                manager.start('not-a-display', None)
            self.assertEqual([], list(root.iterdir()))

    def test_private_paths_cannot_be_static_files(self):
        from gdo.base.method.file_server import file_server
        with patch('gdo.base.method.file_server.Application.config', return_value={}), \
             patch('gdo.base.method.file_server.module_config_value', return_value=True):
            self.assertTrue(file_server.is_forbidden('files/secret_video_stream/run-test/index.m3u8'))
            self.assertTrue(file_server.is_forbidden('files_tes/secret_video_stream/run-test/segment_00000001.ts'))

    def test_viewer_uses_local_hls_and_presence_signals(self):
        from gdo.video.method.stream import stream
        from gdo.video.module_video import module_video
        config = module_video()
        with patch('gdo.core.GDT_Permission.GDO_Permission.table'):
            self.assertEqual(1.5, config.get_config_value('video_live_buffer'))
        module = MagicMock()
        module.www_path.return_value = '/gdo/video/node_modules/hls.js/dist/hls.min.js'
        module.get_config_value.side_effect = config.get_config_value
        with patch('gdo.video.method.stream.require_stream_access', return_value=True), \
             patch('gdo.video.method.stream.module_video.instance', return_value=module), \
             patch('gdo.video.method.stream.href', side_effect=lambda _module, method, *_args: '/' + method):
            result = stream().gdo_execute().render_html()
        module.www_path.assert_called_once_with('node_modules/hls.js/dist/hls.min.js')
        self.assertIn('Hls.isSupported()', result)
        self.assertNotIn(' autoplay', result)
        self.assertIn('id="live-hls" aria-pressed="false"', result)
        self.assertIn('liveSyncDuration:1.5,liveMaxLatencyDuration:6', result)
        self.assertIn('width:100%;height:auto;max-height:max(1px,calc(100vh - 18rem));object-fit:contain', result)
        self.assertIn('"playing"', result)
        self.assertIn('"heartbeat"', result)
        self.assertIn('"pagehide"', result)
        self.assertIn('document.querySelector("#gdo-live-stream")', result)

    @unittest.skipUnless(shutil.which('node'), 'Node.js is required to exercise the player script')
    def test_presence_recovers_without_a_playing_event(self):
        from gdo.video.method.stream import stream

        module = MagicMock()
        module.www_path.return_value = '/hls.js'
        module.get_config_value.side_effect = {'video_webrtc': False, 'video_live_buffer': 2.25, 'video_show_ws_chat': False, 'video_show_various_folder': False}.__getitem__
        with patch('gdo.video.method.stream.module_video.instance', return_value=module), \
             patch('gdo.video.method.stream.href', side_effect=lambda _module, method, *_args: '/' + method):
            html = stream().render_page().render_html()
        script = re.search(r'<script>\(\(\) => \{.*?</script>', html, re.S).group()[8:-9]
        harness = '''
            const assert = require('node:assert/strict');
            const actions = [];
            let tick, loads = 0, plays = 0;
            const button = {setAttribute(){}};
            const video = {paused: true, ended: false, readyState: 0,
                hasAttribute(){return false;}, play(){plays++; return Promise.resolve();},
                addEventListener(){}, canPlayType(){return false;}};
            const document = {getElementById(id){assert.equal(id, 'live-hls');return button;}, querySelector(selector){
                assert.equal(selector, '#gdo-live-stream'); return video;
            }, readyState: 'complete'};
            const window = {addEventListener(){}};
            const Hls = window.Hls = class {
                static isSupported(){return true;}
                constructor({liveSyncDuration, liveMaxLatencyDuration, maxLiveSyncPlaybackRate}){
                    assert.equal(liveSyncDuration, 2.25);
                    assert.equal(liveMaxLatencyDuration, 6);
                    assert.equal(maxLiveSyncPlaybackRate, 1.1);
                }
                loadSource(playlist){loads++;assert.equal(playlist, '/stream_asset');}
                attachMedia(media){assert.equal(media, video);}
            };
            const setInterval = (callback, ms) => {assert.equal(ms, 5000); tick = callback;};
            const fetch = (url, request) => {
                assert.equal(url, '/stream_presence');
                actions.push(request.body.get('action'));
                return Promise.resolve();
            };
        '''
        checks = '''
            tick();
            assert.deepEqual([loads, plays, actions.length], [0, 0, 0]);
            button.onclick();
            assert.deepEqual([loads, plays], [1, 1]);
            Object.assign(video, {paused: false, readyState: 4});
            tick(); tick();
            video.ended = true;
            tick(); tick();
            assert.deepEqual(actions, ['join', 'heartbeat', 'quit']);
        '''
        subprocess.run(['node', '-e', harness + script + checks], check=True, timeout=5)

    def test_asset_denies_access_before_reading_stream(self):
        from gdo.video.method.stream_asset import stream_asset
        for name in ('index.m3u8', AUDIO_PLAYLIST, 'audio_00000001.ts'):
            method = stream_asset().input('_asset', name)
            with patch('gdo.video.method.stream_asset.require_stream_access', return_value=False), \
                 patch('gdo.video.method.stream_asset.active_asset') as lookup:
                result = method.gdo_execute()
            self.assertIn('denied', result.render_txt().lower())
            lookup.assert_not_called()

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'needs FFmpeg and ffprobe')
    def test_audio_hls_output_has_same_aac_but_no_video(self):
        with tempfile.TemporaryDirectory(prefix="radio:quote'pipe|test] ") as temporary:
            directory = Path(temporary)
            subprocess.run(
                ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                 '-f', 'lavfi', '-i', 'color=blue:s=64x64:r=10',
                 '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000',
                 '-map', '0:v', '-map', '1:a', '-c:v', 'mpeg2video', '-g', '10', '-bf', '0',
                 '-c:a', 'aac', '-t', '2.3', '-f', 'tee', hls_outputs(directory, '/demo/')],
                check=True, timeout=10)
            asset_path = '/demo/video.stream_asset.html?_asset='
            for name, prefix, codecs in (('index.m3u8', 'segment_', {'mpeg2video', 'aac'}),
                                         (AUDIO_PLAYLIST, 'audio_', {'aac'})):
                manifest = (directory / name).read_text()
                segments = [line.removeprefix(asset_path) for line in manifest.splitlines()
                            if line.startswith(asset_path + prefix)]
                self.assertGreaterEqual(len(segments), 2)
                self.assertNotIn(asset_path + ('audio_' if prefix == 'segment_' else 'segment_'), manifest)
                for segment in segments:
                    data = json.loads(subprocess.check_output(
                        ['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', str(directory / segment)],
                        text=True, timeout=5))
                    self.assertEqual(codecs, {track['codec_name'] for track in data['streams']})


class StreamPresenceTest(unittest.IsolatedAsyncioTestCase):
    async def test_count_is_an_expiring_aggregate_without_ids(self):
        from gdo.base.Cache import Cache
        from gdo.video.StreamPresence import StreamPresence
        presence = StreamPresence(AsyncMock())
        await presence.update('a' * 32, 'join')
        redis = MagicMock()
        with patch.object(Cache, 'RCACHE', redis):
            presence.publish_count()
        redis.set.assert_called_once_with(presence.REDIS_COUNT, 1, ex=presence.COUNT_TTL)

    async def test_join_heartbeat_quit_and_timeout(self):
        from gdo.video.StreamPresence import StreamPresence
        now = [100.0]
        publish = AsyncMock()
        presence = StreamPresence(publish, clock=lambda: now[0])
        viewer = 'a' * 32
        self.assertFalse(await presence.update('../wrong', 'join'))
        self.assertTrue(await presence.update(viewer, 'join'))
        self.assertTrue(await presence.update(viewer, 'join'))
        self.assertEqual(1, publish.await_count)
        now[0] += 15
        self.assertTrue(await presence.update(viewer, 'heartbeat'))
        now[0] += 19
        await presence.expire()
        self.assertIn(viewer, presence.viewers)
        now[0] += 1
        await presence.expire()
        self.assertNotIn(viewer, presence.viewers)
        self.assertEqual([('gdo_stream_joined', viewer), ('gdo_stream_quit', viewer)],
                         [call.args for call in publish.await_args_list])
        await presence.update(viewer, 'join')
        await presence.update(viewer, 'quit')
        await presence.update(viewer, 'quit')
        self.assertEqual(4, publish.await_count)
        self.assertTrue(await presence.update(viewer, 'heartbeat'))
        self.assertEqual('gdo_stream_joined', publish.await_args.args[0])

    async def test_capacity_and_stream_stop(self):
        from gdo.video.StreamPresence import StreamPresence
        publish = AsyncMock()
        presence = StreamPresence(publish)
        for number in range(presence.MAX_VIEWERS):
            self.assertTrue(await presence.update(f'{number:032x}', 'join'))
        self.assertFalse(await presence.update('f' * 32, 'join'))
        await presence.expire(all_viewers=True)
        self.assertFalse(presence.viewers)
        self.assertEqual(2 * presence.MAX_VIEWERS, publish.await_count)

    async def test_dog_ignores_presence_when_stream_is_off(self):
        from gdo.video.method.ipc_stream_presence import ipc_stream_presence
        Application.mode(Mode.render_cli)
        handler = ipc_stream_presence()
        handler._raw_args.add_cli_line(['a' * 32, 'join'])
        handler.empty = MagicMock()
        module = MagicMock()
        module.direct_stream.active.return_value = False
        module.stream_presence.update = AsyncMock()
        with patch.object(Application, 'IS_DOG', True), \
             patch('gdo.video.method.ipc_stream_presence.module_video.instance', return_value=module):
            await handler.gdo_execute()
            module.stream_presence.update.assert_not_awaited()
            module.direct_stream.active.return_value = True
            await handler.gdo_execute()
            module.stream_presence.update.assert_awaited_once_with('a' * 32, 'join')
            module.stream_presence.update.reset_mock()
            module.direct_stream.directory = Path('/stream/run-current')
            handler._raw_args.add_cli_line(['run-old', 'f' * 64, '42'])
            handler.parameters(reset=True)
            await handler.gdo_execute()
            module.stream_presence.update.assert_not_awaited()
            handler._raw_args.pargs[2] = 'run-current'
            handler.parameters(reset=True)
            await handler.gdo_execute()
            module.stream_presence.update.assert_awaited_once_with('a' * 32, 'join', 'run-current', 'f' * 64, 42)
            handler._raw_args.pargs.pop()
            handler.parameters(reset=True)
            await handler.gdo_execute()
            module.stream_presence.update.assert_awaited_with('a' * 32, 'join', 'run-current', 'f' * 64, None)

    async def test_greet_a_new_address_once_per_stream(self):
        from gdo.video.StreamPresence import StreamPresence
        publish = AsyncMock()
        presence = StreamPresence(publish)
        key = presence.address_key('192.0.2.1', 'run-test', 'test-secret')
        self.assertEqual(key, presence.address_key('::ffff:c000:201', 'run-test', 'test-secret'))
        self.assertIsNone(presence.address_key('not an ip', 'run-test', 'test-secret'))
        self.assertIsNone(presence.address_key('192.0.2.1', 'run-test', ''))
        await presence.update('a' * 32, 'join', 'run-test', key, 42)
        await presence.update('a' * 32, 'heartbeat', 'run-test', key, 42)
        await presence.update('b' * 32, 'join', 'run-test', key, 99)
        await presence.expire()
        await presence.update('a' * 32, 'quit')
        await presence.update('a' * 32, 'join', 'run-test', key, 42)
        new_key = presence.address_key('192.0.2.1', 'run-new', 'test-secret')
        self.assertNotEqual(key, new_key)
        await presence.update('c' * 32, 'heartbeat', 'run-new', new_key)
        self.assertEqual([('gdo_stream_new_viewer_address', 42), ('gdo_stream_new_viewer_address', None)],
                         [call.args for call in publish.await_args_list if call.args[0] == 'gdo_stream_new_viewer_address'])
        await presence.expire(all_viewers=True)
        self.assertFalse(presence.greeted_addresses)

    async def test_web_presence_only_attaches_server_derived_metadata(self):
        from gdo.video.method.stream_presence import stream_presence
        from gdo.video.StreamPresence import StreamPresence
        Application.mode(Mode.render_cli)
        handler = stream_presence()
        handler.param_val = {'viewer': 'a' * 32, 'action': 'join'}.get
        user = MagicMock()
        user.is_system.return_value = False
        user.get_id.return_value = 42
        headers = {'HTTP_X_GDO_STREAM_PLAYER': '1', 'HTTP_SEC_FETCH_SITE': 'same-origin'}
        route = 'gdo.video.method.stream_presence'
        with patch.object(Application, 'ASGI', False), \
             patch.object(Application, 'STORAGE', MagicMock(ip='192.0.2.1')), \
             patch.object(Application, 'get_request_method', return_value='POST'), \
             patch.object(Application, 'get_client_header', side_effect=headers.get), \
             patch.object(Application, 'config', return_value='test-secret'), \
             patch(route + '.require_stream_access', return_value=True), \
             patch(route + '.active_asset', return_value=Path('/stream/run-test/index.m3u8')), \
             patch(route + '.GDO_User.current', return_value=user), \
             patch(route + '.IPC.send') as send:
            handler.gdo_execute()
            key = StreamPresence.address_key('192.0.2.1', 'run-test', 'test-secret')
            send.assert_called_once_with('video.ipc_stream_presence', ['a' * 32, 'join', 'run-test', key, '42'])
            headers['HTTP_SEC_FETCH_SITE'] = 'cross-site'
            handler.gdo_execute()
            send.assert_called_with('video.ipc_stream_presence', ['a' * 32, 'join'])

    async def test_owner_start_requires_explicit_request_and_matching_audio_sessions(self):
        from gdo.audio.module_audio import module_audio
        from gdo.video.method.stream_control import stream_control
        Application.mode(Mode.render_cli)
        handler = stream_control()
        self.assertEqual('owner', handler.gdo_user_permission())
        handler.param_value = MagicMock(return_value=True)
        handler.err = MagicMock(return_value='error')
        module, audio = MagicMock(), MagicMock()
        module.connector.is_running.return_value = True
        module.get_config_value.return_value = 'screensharing'
        audio.get_config_val.side_effect = lambda key: {
            'audio_microphone_session_user': 'alice', 'audio_output_session_user': 'bob'}.get(key)
        with patch.object(Application, 'IS_DOG', True), \
             patch('builtins.open', mock_open(read_data=str(os.getpid()))), \
             patch('gdo.video.method.stream_control.module_video.instance', return_value=module), \
             patch.object(module_audio, 'instance', return_value=audio):
            self.assertEqual('error', await handler.gdo_execute())
        module.direct_stream.start.assert_not_called()


@unittest.skipUnless(os.environ.get('PYGDO_STREAM_SYNTHETIC_TEST') == '1'
                     and shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'synthetic AMD VAAPI integration test is opt-in')
class DirectStreamSyntheticTest(unittest.TestCase):
    def test_synthetic_hls_is_shared_and_stop_withdraws_it(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'stream'
            manager = DirectStream(root)
            production_command = DirectStream.command

            def command(display, sink, source, directory, web_root, geometry, webrtc=False):
                args = production_command(display, sink, source, directory, web_root, geometry, webrtc)
                return [*args[:args.index('x11grab') - 1],
                        '-re', '-f', 'lavfi', '-i', 'testsrc=size=1920x1080:rate=10,format=bgr0',
                        '-re', '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=8000',
                        '-re', '-f', 'lavfi', '-i', 'sine=frequency=660:sample_rate=8000',
                        *args[args.index('-filter_complex'):]]

            with patch.object(Recording, 'pulse_default', return_value='synthetic'), \
                 patch.object(DirectStream, 'command', side_effect=command), \
                 patch('gdo.video.DirectStream.audio_session_command', side_effect=lambda command, _user: command):
                try:
                    manager.start(':0', None)
                    deadline = time.monotonic() + 8
                    playlist = None
                    segments = []
                    while time.monotonic() < deadline and manager.active():
                        playlist = active_asset(root, 'index.m3u8')
                        if playlist:
                            contents = playlist.read_text()
                            segments = [line.rsplit('=', 1)[1] for line in contents.splitlines()
                                        if line.startswith('/video.stream_asset')]
                            if len(segments) >= 2:
                                break
                        time.sleep(.1)
                    self.assertIsNotNone(playlist)
                    self.assertGreaterEqual(len(segments), 2)
                    self.assertIn('#EXT-X-TARGETDURATION:1\n', contents)
                    self.assertIn('#EXTINF:1.000000,', contents)
                    self.assertIn('#EXT-X-INDEPENDENT-SEGMENTS', contents)
                    self.assertIn('/video.stream_asset.html?_asset=segment_', contents)
                    for name in segments[:2]:
                        path = active_asset(root, name)
                        self.assertIsNotNone(path)
                        probe = subprocess.check_output(
                            ['ffprobe', '-v', 'error', '-show_streams', '-show_packets', '-of', 'json', str(path)],
                            text=True, timeout=5)
                        data = json.loads(probe)
                        streams = {stream['codec_type']: stream for stream in data['streams']}
                        video = streams['video']
                        self.assertEqual(('h264', 1920, 1080, '10/1'),
                                         (video['codec_name'], video['width'], video['height'], video['r_frame_rate']))
                        self.assertEqual('aac', streams['audio']['codec_name'])
                        first = next(packet for packet in data['packets'] if packet['stream_index'] == video['index'])
                        self.assertIn('K', first['flags'])
                finally:
                    manager.stop()
            self.assertIsNone(active_asset(root, 'index.m3u8'))
