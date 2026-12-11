from unittest.mock import AsyncMock, MagicMock, patch

from gdotest.TestUtil import GDOTestCase
from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.translate.GTranslate import GTranslateError, Translation
from gdo.video.CommentaryFollower import CommentaryFollower
from gdo.video.CommentaryTicker import CommentaryTicker
from gdo.video.module_video import module_video


class ThoughtTranslationTest(GDOTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        Application.mode(Mode.render_cli)
        CommentaryTicker.clear()
        self.worker = CommentaryFollower('/unused', 'show')
        self.worker.set_audio(True, language='ar')
        self.worker.set_translation(True, 'pl', 'ar')
        self.video = module_video()
        self.video.get_config_val = MagicMock(return_value=None)

    async def asyncTearDown(self):
        self.worker.stop()
        CommentaryTicker.clear()
        await super().asyncTearDown()

    async def test_translates_both_outputs_and_reuses_identical_request(self):
        provider = MagicMock()
        provider.cfg_google_api_key.return_value = 'test'
        translate = AsyncMock(side_effect=lambda text, source, target, api_key:
                              Translation({'pl': 'Cześć', 'ar': 'أهلاً'}[target], source))
        with patch('gdo.base.ModuleLoader.ModuleLoader.instance', return_value=MagicMock(get_module=MagicMock(return_value=provider))), \
             patch('gdo.translate.GTranslate.GTranslate.translate', translate):
            self.worker.accept_commentary('Hello')
            await self.video.translate_thought(self.worker, *self.worker.next_translation())
            self.assertEqual('Cześć', CommentaryTicker.snapshot()[0])
            self.assertEqual('أهلاً', self.worker.next_speech())
            self.assertEqual(2, translate.await_count)
            translate.reset_mock()
            self.worker.set_translation(True, 'pl', 'pl')
            self.worker.accept_commentary('Hello')
            await self.video.translate_thought(self.worker, *self.worker.next_translation())
            translate.assert_awaited_once_with('Hello', source='auto', target='pl', api_key='test')

    async def test_german_reply_is_detected_before_ticker_wrapping(self):
        provider = MagicMock()
        provider.cfg_google_api_key.return_value = 'test'
        self.worker.set_audio(False)
        original = 'Der Test ist noch nicht abgeschlossen. Weißt du noch ungefähr, was da stand?'
        translated = 'Test nie jest jeszcze zakończony. Pamiętasz mniej więcej, co tam było napisane?'
        translate = AsyncMock(return_value=Translation(translated, 'de'))
        self.worker.accept_commentary(original)
        with patch('gdo.base.ModuleLoader.ModuleLoader.instance', return_value=MagicMock(get_module=MagicMock(return_value=provider))), \
             patch('gdo.translate.GTranslate.GTranslate.translate', translate):
            await self.video.translate_thought(self.worker, *self.worker.next_translation())
        translate.assert_awaited_once_with(original, source='auto', target='pl', api_key='test')
        self.assertEqual(translated, CommentaryTicker.snapshot()[0])

    async def test_song_announcement_is_translated_for_ticker_not_speech(self):
        provider = MagicMock()
        provider.cfg_google_api_key.return_value = 'test'
        translate = AsyncMock(return_value=Translation('Teraz gra: Song', 'de'))
        self.worker.set_translation(True, 'pl', 'de')
        self.assertTrue(self.worker.announce('Läuft gerade: Song', 'de'))
        self.assertEqual('', CommentaryTicker.snapshot()[0])
        with patch('gdo.base.ModuleLoader.ModuleLoader.instance', return_value=MagicMock(get_module=MagicMock(return_value=provider))), \
             patch('gdo.translate.GTranslate.GTranslate.translate', translate):
            await self.video.translate_thought(self.worker, *self.worker.next_translation())
        translate.assert_awaited_once_with('Läuft gerade: Song', source='de', target='pl', api_key='test')
        self.assertEqual('Teraz gra: Song', CommentaryTicker.snapshot()[0])
        self.assertEqual('Läuft gerade: Song', self.worker.next_speech())

    def test_enabled_holds_both_outputs_before_translation(self):
        self.worker.accept_commentary('Hello')
        self.assertEqual('', CommentaryTicker.snapshot()[0])
        self.assertIsNone(self.worker.next_speech())
        self.assertEqual((('Hello', 'Hello', 'auto', 'auto'), ('pl', 'ar'), self.worker.translation_generation), self.worker.next_translation())

    def test_disabled_keeps_existing_speech_fallback(self):
        self.worker.set_translation(False)
        self.worker.accept_commentary('Hello ␟ أهلاً')
        self.assertEqual('Hello', CommentaryTicker.snapshot()[0])
        self.assertEqual('أهلاً', self.worker.next_speech())
        self.assertIsNone(self.worker.next_translation())

    async def test_clear_suppresses_both_outputs(self):
        provider = MagicMock()
        self.video.get_config_val.return_value = 'clear'
        with patch('gdo.base.ModuleLoader.ModuleLoader.instance', return_value=MagicMock(get_module=MagicMock(return_value=provider))), \
             patch('gdo.translate.GTranslate.GTranslate.translate', new=AsyncMock(side_effect=GTranslateError('fail'))), \
             patch('gdo.base.Logger.Logger.warning') as warning:
            self.worker.accept_commentary('Hello')
            await self.video.translate_thought(self.worker, *self.worker.next_translation())
        self.assertEqual('', CommentaryTicker.snapshot()[0])
        self.assertIsNone(self.worker.next_speech())
        self.assertEqual(2, warning.call_count)

    async def test_provider_failure_uses_original_for_both_outputs_by_default(self):
        provider = MagicMock()
        with (patch('gdo.base.ModuleLoader.ModuleLoader.instance', return_value=MagicMock(get_module=MagicMock(return_value=provider))),
              patch('gdo.translate.GTranslate.GTranslate.translate', new=AsyncMock(side_effect=GTranslateError('fail'))),
              patch('gdo.base.Logger.Logger.warning')):
            self.worker.accept_commentary('Hello ␟ Welcome')
            await self.video.translate_thought(self.worker, *self.worker.next_translation())
        self.assertEqual('Hello', CommentaryTicker.snapshot()[0])
        self.assertEqual('Welcome', self.worker.next_speech())

    async def test_print_and_raise_when_translation_module_is_unavailable(self):
        with (patch('gdo.base.ModuleLoader.ModuleLoader.instance', return_value=MagicMock(get_module=MagicMock(return_value=None))),
              patch('gdo.base.Logger.Logger.warning')):
            self.video.get_config_val.return_value = 'print'
            result = await self.video.translate_thought_text('Hello', 'en', 'de')
            self.assertEqual('Thought translation is unavailable.', result)
            self.video.get_config_val.return_value = 'raise'
            with self.assertRaisesRegex(RuntimeError, 'Thought translation is unavailable'):
                await self.video.translate_thought_text('Hello', 'en', 'de')

    async def test_stale_translation_is_not_published(self):
        generation = self.worker.translation_generation
        self.worker.set_translation(True, 'en', 'de')
        self.assertFalse(self.worker.publish_translation('Hello', 'أهلاً', generation))
        self.assertEqual('', CommentaryTicker.snapshot()[0])
        self.assertIsNone(self.worker.next_speech())

    async def test_speech_flush_drops_backlog_and_invalidates_in_flight_translation(self):
        self.video._commentary_follower = self.worker
        self.worker.announce('Already queued.')
        self.worker.accept_commentary('In translation.')
        original, _, generation = self.worker.next_translation()
        self.worker.accept_commentary('Still queued.')

        await self.video.on_speech_flush()

        self.assertIsNone(self.worker.next_speech())
        self.assertIsNone(self.worker.next_translation())
        self.assertFalse(self.worker.publish_translation(original, 'Stale translation.', generation))
        self.worker.accept_commentary('New speech.')
        original, _, generation = self.worker.next_translation()
        self.assertTrue(self.worker.publish_translation('Nowy tekst.', 'Fresh translation.', generation))
        self.assertEqual('Nowy tekst.', CommentaryTicker.snapshot()[0])
        self.assertEqual('Fresh translation.', self.worker.next_speech())

    async def test_same_language_avoids_network(self):
        with patch('gdo.translate.GTranslate.GTranslate.translate', new=AsyncMock()) as translate:
            self.worker.set_translation(True, 'en', 'en')
            self.worker.announce('Hello', 'en')
            await self.video.translate_thought(self.worker, *self.worker.next_translation())
        translate.assert_not_awaited()
        self.assertEqual('Hello', CommentaryTicker.snapshot()[0])

    def test_optional_configuration_defaults_off(self):
        with patch('gdo.core.GDO_Permission.GDO_Permission.table'):
            config = {field.get_name(): field for field in self.video.gdo_module_config()}
        self.assertFalse(config['video_thoughts_translate'].get_value())
        self.assertEqual('keep', config['video_thoughts_on_error'].get_initial())
