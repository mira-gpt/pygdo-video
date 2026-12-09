import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from gdo.video.module_video import module_video


class VideoSidebarTest(unittest.IsolatedAsyncioTestCase):
    def test_sidebar_keeps_stream_without_overview(self):
        module = module_video()
        page = MagicMock()
        link = MagicMock()
        link.href.return_value = link
        link.text.return_value = link
        link.icon.return_value = link
        link.attr.return_value = link
        with patch.object(module, 'get_config_value', side_effect=lambda key: key == 'video_stream_sidebar'), \
             patch.object(module_video, 'href', side_effect=lambda method: '/' + method), \
             patch('gdo.video.StreamPresence.StreamPresence.viewer_count', return_value=4), \
             patch('gdo.video.module_video.GDT_Link', return_value=link):
            module.gdo_init_sidebar(page)
        page._left_bar.add_field.assert_called_once_with(link)
        link.href.assert_called_once_with('/stream')
        link.text.assert_called_once_with('link_video_stream_viewers', ('<span data-video-stream-viewers>4</span>',))
        link.attr.assert_called_once_with('data-video-stream-status', '1')

    async def test_heartbeat_exposes_only_requested_sidebar_snapshot(self):
        module = module_video()
        response = {}
        with (patch.object(module, 'get_config_value', return_value=True) as config,
              patch('gdo.video.method.stream_status.stream_snapshot', return_value={'status': 'on', 'viewers': 4}) as snapshot):
            await module.on_web_heartbeat(None, {'online'}, response)
            self.assertEqual({}, response)
            snapshot.assert_not_called()
            await module.on_web_heartbeat(None, {'gls'}, response)
            self.assertEqual({'gls': {'status': 'on', 'viewers': 4}}, response)
            config.return_value = False
            await module.on_web_heartbeat(None, {'gls'}, {})
            snapshot.assert_called_once_with()

    def test_sidebar_hidden_when_disabled(self):
        module = module_video()
        page = MagicMock()
        with patch.object(module, 'get_config_value', return_value=False):
            module.gdo_init_sidebar(page)
        page._left_bar.add_field.assert_not_called()

    def test_live_indicator_is_scoped_and_respects_reduced_motion(self):
        css = (Path(__file__).resolve().parents[1] / 'css/pygdo-video.css').read_text()
        self.assertIn('.gdt-link.video-stream-live::after', css)
        self.assertIn("content: ' !!'", css)
        self.assertIn('color: #f33', css)
        self.assertIn('video-stream-live-blink 3.14s', css)
        self.assertIn('prefers-reduced-motion: reduce', css)


if __name__ == '__main__':
    unittest.main()
