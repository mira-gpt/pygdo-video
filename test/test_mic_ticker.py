import unittest
from collections import deque
from unittest.mock import MagicMock, patch

from gdo.video.MicTicker import MicTicker, TickerScroll, ticker_finished, ticker_offset


class MicTickerTest(unittest.TestCase):
    def test_repeat_is_contiguous_and_capacity_is_atomic(self):
        MicTicker.enqueue('repeat', repeats=2)
        MicTicker.enqueue('next')
        self.assertEqual([('repeat', None), ('repeat', None), ('next', None)], list(MicTicker._queue))
        MicTicker._queue = deque([('other', None)] * (MicTicker.MAX_PENDING - 1))
        with self.assertRaises(ValueError):
            MicTicker.enqueue('repeat', repeats=2)
        self.assertEqual(MicTicker.MAX_PENDING - 1, len(MicTicker._queue))

    def setUp(self):
        self.enterContext(patch.object(MicTicker, '_recent_songs', {}))
        MicTicker.set_translation_target(None)
        MicTicker._queue = deque()
        MicTicker._current = None
        MicTicker._started = 0
        MicTicker._last_song = None

    def tearDown(self):
        MicTicker.set_translation_target(None)
        MicTicker._queue.clear()
        MicTicker._current = None
        MicTicker._started = 0
        MicTicker._last_song = None

    def test_resume_skips_pending_and_recent_songs_without_extending_cooldown(self):
        song = ('Artist', 'Title', None)
        resume = ('artist', 'Title ', 'different-url')
        with patch('gdo.video.MicTicker.time.monotonic', return_value=10) as clock:
            MicTicker.enqueue('first', song=song)
            MicTicker.enqueue('queued', song=resume)
            MicTicker.snapshot(10)
            MicTicker.enqueue('visible', song=resume)
            MicTicker.finish(10)
            clock.return_value = 609
            MicTicker.enqueue('other', song=('Other', 'Title', None))
            MicTicker.enqueue('resume', song=resume)
            clock.return_value = 610
            MicTicker.enqueue('again', song=song)
            self.assertEqual(['other', 'again'], [text for text, _ in MicTicker._queue])

    def test_last_music_changes_only_when_matching_item_is_rendered(self):
        first = ('Artist A', 'First', 'https://example.org/first')
        second = ('Artist B', 'Second', None)
        MicTicker.enqueue('first', song=first)
        MicTicker.enqueue('commentary')
        MicTicker.enqueue('second', song=second)
        MicTicker.snapshot(10)
        MicTicker.shown(9)
        self.assertIsNone(MicTicker.last_song())
        MicTicker.shown(10)
        self.assertEqual(first, MicTicker.last_song())
        MicTicker.finish(10)
        MicTicker.snapshot(11)
        MicTicker.finish(11)
        MicTicker.snapshot(12)
        self.assertEqual(first, MicTicker.last_song())
        MicTicker.finish(12)
        self.assertEqual(second, MicTicker.last_song())

    def test_fifo_waits_for_renderer_and_ignores_stale_acknowledgements(self):
        MicTicker.enqueue('first')
        MicTicker.enqueue('second')
        self.assertEqual(('first', 10), MicTicker.snapshot(10))
        self.assertEqual('first', MicTicker.snapshot(15)[0])
        self.assertEqual('first', MicTicker.snapshot(100)[0])
        self.assertFalse(MicTicker.finish(9))
        self.assertTrue(MicTicker.finish(10))
        self.assertEqual(('second', 101), MicTicker.snapshot(101))
        self.assertFalse(MicTicker.finish(10))
        self.assertTrue(MicTicker.finish(101))
        self.assertEqual('', MicTicker.snapshot(102)[0])

    def test_real_rendered_width_controls_completion(self):
        self.assertEqual(0, ticker_offset(10, 12))
        self.assertFalse(ticker_finished(10, 16, 180))
        self.assertTrue(ticker_finished(10, 18, 180))
        self.assertFalse(ticker_finished(10, 16, 700))
        self.assertTrue(ticker_finished(10, 36, 700))

    def test_render_pause_does_not_skip_unseen_text(self):
        scroll = TickerScroll()
        self.assertEqual((0, False), scroll.frame(10, 10, 200))
        self.assertEqual((0, False), scroll.frame(10, 100, 200))
        for i in range(1, 45):
            offset, finished = scroll.frame(10, 100 + i * .2, 200)
        self.assertTrue(finished)
        self.assertGreaterEqual(offset, 200)
        self.assertEqual((0, False), scroll.frame(11, 110, 200))

    def test_invalid_and_bounded(self):
        for text in ('', ' ', 'bad\ntext', 'a' * 301):
            with self.assertRaises(ValueError):
                MicTicker.enqueue(text)
        for _ in range(MicTicker.MAX_PENDING):
            MicTicker.enqueue('ok')
        with self.assertRaises(ValueError):
            MicTicker.enqueue('one too many')

    def test_desktop_ack_advances_only_matching_item(self):
        from gdo.video.DesktopOverlay import DesktopOverlay
        song = ('Artist', 'One', None)
        MicTicker.enqueue('one', song=song)
        MicTicker.enqueue('two')
        self.assertEqual(('one', 10), MicTicker.snapshot(10))
        process = MagicMock()
        process.stdout = [b'not json\n', b'{"event":"ticker_shown","started":10}\n',
                          b'{"event":"ticker_finished","started":9}\n',
                          b'{"event":"ticker_finished","started":10}\n']
        DesktopOverlay()._read_overlay_events(process)
        self.assertEqual(song, MicTicker.last_song())
        self.assertEqual(('two', 11), MicTicker.snapshot(11))


class TickerTranslationTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        MicTickerTest.setUp(self)
        self.addCleanup(MicTickerTest.tearDown, self)

    async def test_transcript_and_repeated_ticker_items_share_one_batch(self):
        from gdo.translate.GTranslate import GTranslate, Translation
        from gdo.video.module_video import module_video
        song = ('Artist', 'Title', None)
        MicTicker.set_translation_target('pl')
        MicTicker.enqueue('Now playing', repeats=2, song=song)
        MicTicker.enqueue('Five minutes left')
        self.assertEqual('', MicTicker.transcript_for_display('older', now=1))
        self.assertEqual('', MicTicker.transcript_for_display('Guten Tag', now=2))
        self.assertEqual('', MicTicker.snapshot(2)[0])
        batch = MicTicker.translation_batch(2)
        self.assertEqual(('pl', ('Guten Tag', 'Now playing', 'Five minutes left')), batch[1:])
        with patch.object(GTranslate, 'translate_many', return_value=[
            Translation('Dzień dobry', 'de'), Translation('Teraz gramy', 'en'), Translation('Zostało pięć minut', 'en'),
        ]) as translate:
            await module_video.translate_ticker_batch(*batch, 'test-key')
        translate.assert_awaited_once_with(batch[2], target='pl', api_key='test-key')
        self.assertEqual('Dzień dobry', MicTicker.transcript_for_display('Guten Tag', now=3))
        self.assertEqual(('Teraz gramy', 3), MicTicker.snapshot(3))
        MicTicker.shown(3)
        self.assertEqual(song, MicTicker.last_song())
        self.assertTrue(MicTicker.finish(3))
        self.assertEqual(('Teraz gramy', 4), MicTicker.snapshot(4))
        self.assertTrue(MicTicker.finish(4))
        self.assertEqual(('Zostało pięć minut', 5), MicTicker.snapshot(5))
        self.assertIsNone(MicTicker.translation_batch(5))

    async def test_failure_falls_back_and_stale_language_result_is_discarded(self):
        from gdo.translate.GTranslate import GTranslate, GTranslateError
        from gdo.video.module_video import module_video
        MicTicker.set_translation_target('pl')
        MicTicker.enqueue('Original')
        stale = MicTicker.translation_batch()
        MicTicker.set_translation_target('de')
        MicTicker.finish_translation(stale[0], stale[2], ['Stale'])
        self.assertEqual('', MicTicker.snapshot(1)[0])
        batch = MicTicker.translation_batch()
        with (patch.object(GTranslate, 'translate_many', side_effect=GTranslateError('fixture')),
              patch('gdo.base.Logger.Logger.warning')):
            await module_video.translate_ticker_batch(*batch, 'test-key')
        self.assertEqual(('Original', 2), MicTicker.snapshot(2))
        self.assertIsNone(MicTicker.translation_batch())
