import unittest
from unittest.mock import MagicMock, patch

from gdo.base.Application import Application
from gdo.base.Events import Events
from gdo.base.Render import Mode
from gdo.video.method.streams import streams
from gdo.video.method.stream import stream


class StreamsTest(unittest.TestCase):
    def setUp(self):
        Application.mode(Mode.render_cli)
        self.enterContext(patch.object(Application, 'EVENTS', Events(), create=True))

    def test_only_public_channels_and_no_stale_links(self):
        Application.EVENTS.subscribe_once('video_stream_sources', lambda sources: sources.update(
            Discord='https://discord.gg/example', Twitch='https://www.twitch.tv/demo',
            HLS='https://example.org/private'))
        with patch.object(streams, 'reply') as reply:
            streams().gdo_execute()
            reply.assert_called_once_with('video_streams_links',
                ('Discord: https://discord.gg/example | Twitch: https://www.twitch.tv/demo',))
            streams().gdo_execute()
            reply.assert_called_with('video_streams_empty')

    def test_listing_on_all_non_web_connectors_without_form(self):
        for name in ('irc', 'telegram', 'discord', 'twitch', 'tcp', 'android', 'mail', 'other'):
            with self.subTest(name=name):
                method = stream()
                method._env_server = MagicMock()
                method._env_server.get_connector.return_value.get_name.return_value = name
                Application.EVENTS.subscribe_once('video_stream_sources', lambda sources: sources.update(
                    Twitch='https://twitch.tv/demo', HLS='https://example.org/private'))
                with patch.object(method, 'get_form', side_effect=AssertionError), patch.object(method, 'reply') as reply:
                    self.assertTrue(method.allows_connector())
                    self.assertEqual({}, method.parameters())
                    method.gdo_execute()
                    reply.assert_called_once_with('video_streams_links', ('Twitch: https://twitch.tv/demo',))

    def test_web_still_checks_viewer_access(self):
        method = stream()
        method._env_server = MagicMock()
        method._env_server.get_connector.return_value.get_name.return_value = 'Web'
        with patch('gdo.video.method.stream.require_stream_access', return_value=False) as guard:
            method.gdo_execute()
            guard.assert_called_once_with()

    def test_live_status_is_not_inferred_from_invite_or_channel_url(self):
        for state, tag in [('LIVE · 1 viewer · 0:01:02', 'up'), ('Offline', 'down'), ('Status unavailable', '?')]:
            with self.subTest(state=state), patch.object(streams, 'reply') as reply:
                Application.EVENTS.subscribe_once('video_stream_sources', lambda sources: sources.update(
                    Discord='https://discord.gg/example', Twitch='https://twitch.tv/demo'))
                Application.EVENTS.subscribe_once('video_stream_status', lambda statuses: statuses.update(Twitch=state))
                streams().gdo_execute()
                reply.assert_called_once_with('video_streams_links',
                    (f'Discord: https://discord.gg/example | Twitch ({tag}): https://twitch.tv/demo',))

    def test_skip_invalid_invite(self):
        Application.EVENTS.subscribe_once('video_stream_sources', lambda sources: sources.update(
            Discord='javascript:alert(1)', Twitch='https://twitch.tv/demo'))
        with patch.object(streams, 'reply') as reply:
            streams().gdo_execute()
            reply.assert_called_once_with('video_streams_links', ('Twitch: https://twitch.tv/demo',))
