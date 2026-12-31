from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, patch

from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.video.method.archive import archive
from gdo.video.module_video import module_video


class VideoArchiveTest(TestCase):
    def setUp(self):
        mode = patch.object(Application, 'get_mode', return_value=Mode.render_cli)
        mode.start()
        self.addCleanup(mode.stop)

    def test_archive_link_only_on_stream_when_enabled(self):
        from gdo.video.method.stream import stream
        video = module_video()
        with patch('gdo.video.module_video.GDT_Permission'):
            field = video.config_column('video_show_various_folder')
        self.assertEqual('0', field.get_initial())
        for enabled in (False, True):
            page = Mock()
            with patch.object(video, 'get_config_value', side_effect=lambda key: enabled and key == field.get_name()), \
                 patch.object(video, 'href', return_value='/video.archive.html') as href:
                video.gdo_init_sidebar(page)
            href.assert_not_called()
            page._left_bar.add_field.assert_not_called()
            with patch.object(Application, 'publish_event'), \
                 patch('gdo.video.method.stream.module_enabled', return_value=False), \
                 patch('gdo.video.method.stream.t', return_value='Video Archive'), \
                 patch('gdo.video.method.stream.href', return_value='/video.archive.html') as url:
                html = stream().render_sources(False, enabled)
                self.assertEqual(int(enabled), html.count('<a href="/video.archive.html">Video Archive</a>'))
                if enabled:
                    url.assert_called_once_with('video', 'archive')

    def test_archive_lists_only_public_video_files_and_escapes_links(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ('Advent & friends.MP4', '.hidden.mp4', 'private.txt'):
                (root / name).touch()
            (root / 'linked.mp4').symlink_to(root / 'private.txt')
            (root / 'directory.mp4').mkdir()
            video = Mock()
            video.instance.return_value = video
            video.get_config_value.return_value = True
            video.file_path.return_value = folder
            video.www_path.side_effect = lambda path: f'/gdo/video/{path}'
            with patch.object(archive, 'gdo_module', return_value=video):
                markup = archive().gdo_execute().render_html()
            self.assertIn('Advent%20%26%20friends.MP4', markup)
            self.assertIn('Advent &amp; friends.MP4', markup)
            self.assertEqual(1, markup.count('<li>'))

    def test_disabled_archive_does_not_list_files(self):
        video = Mock()
        video.instance.return_value = video
        video.get_config_value.return_value = False
        with patch.object(archive, 'gdo_module', return_value=video), \
             patch.object(Application, 'status') as status:
            archive().gdo_execute()
        status.assert_called_once_with('404 Not Found')
        video.file_path.assert_not_called()


class VideoArchiveInstallTest(IsolatedAsyncioTestCase):
    async def test_seeds_only_missing_setting_on_mogwai_domains(self):
        for domain, previous, seed in (
                ('mogwai.mira-gpt.org', None, True),
                ('Mogwai-test.local', None, True),
                ('mogwai.mira-gpt.org', Mock(), False),
                ('localhost', None, False)):
            with self.subTest(domain=domain, seed=seed):
                video = module_video()
                with (patch.object(Application, 'domain', return_value=domain),
                      patch.object(Application, 'is_unit_test', return_value=True),
                      patch('gdo.video.module_video.GDO_Server.get_by_connector'),
                      patch('gdo.base.GDO_ModuleVal.GDO_ModuleVal.table') as table,
                      patch.object(video, 'get_id', return_value='7'),
                      patch.object(video, 'save_config_val', new_callable=AsyncMock) as save):
                    table.return_value.get_by_vals.return_value = previous
                    await video.gdo_install()
                if seed:
                    save.assert_awaited_once_with('video_show_various_folder', '1')
                else:
                    save.assert_not_awaited()
                if domain.lower().startswith('mogwai'):
                    table.return_value.get_by_vals.assert_called_once_with(
                        {'mv_module': '7', 'mv_key': 'video_show_various_folder'})
                else:
                    table.assert_not_called()
