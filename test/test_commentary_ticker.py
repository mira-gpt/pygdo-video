import json
import os
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

from gdo.video.CommentaryTicker import CommentaryTicker
from gdo.video.CommentaryFollower import commentary, commentary_pair


class CommentaryTickerTest(unittest.TestCase):
    def test_direct_stream_speaks_without_ticker_or_automatic_announcements(self):
        from gdo.video.CommentaryFollower import CommentaryFollower
        worker = CommentaryFollower('/unused', 'show')
        worker.set_audio(True)
        worker.accept_commentary('Old show commentary.')
        worker.set_mode('stream')
        worker.accept_commentary('Hello from the stream.')
        self.assertEqual('Hello from the stream.', worker.next_speech())
        self.assertEqual(('', None), CommentaryTicker.snapshot())
        self.assertFalse(worker.announce('Automatic song announcement'))

    def test_announcement_requires_active_speech_mode(self):
        from gdo.video.CommentaryFollower import CommentaryFollower
        worker = CommentaryFollower('/unused', 'show')
        self.assertFalse(worker.announce('Läuft gerade: Artist - Song'))
        worker.set_audio(True, 'ein Link', 'Wie schön!', 'de')
        self.assertTrue(worker.announce('Läuft gerade: Artist - Song'))
        self.assertEqual('Läuft gerade: Artist - Song', CommentaryTicker.snapshot()[0])
        self.assertEqual('Läuft gerade: Artist - Song', worker.next_speech())
        worker.set_mode('off')
        self.assertFalse(worker.announce('Anderer Song'))

    def test_gtk_keeps_thoughts_layer_during_animation(self):
        from gdo.video.LayerStack import PERSISTENT_LAYERS
        self.assertIn('thoughts', PERSISTENT_LAYERS)

    def tearDown(self):
        CommentaryTicker.clear()

    def test_only_assistant_commentary_is_forwarded(self):
        payload = {'type': 'message', 'role': 'assistant', 'phase': 'commentary', 'content': [{'type': 'output_text', 'text': 'Hello\nworld'}]}
        event = {'type': 'response_item', 'payload': payload}
        self.assertEqual('Hello world', commentary(json.dumps(event)))
        payload['phase'] = 'final_answer'
        self.assertEqual('Hello world', commentary(json.dumps(event)))
        for role, phase in [('user', 'commentary'), ('assistant', 'analysis')]:
            payload.update(role=role, phase=phase)
            self.assertIsNone(commentary(json.dumps(event)))
        self.assertIsNone(commentary('not json'))

    def test_paired_commentary_has_separate_ticker_and_speech(self):
        self.assertEqual(('Hello everyone', 'أهلاً بالجميع'), commentary_pair('Hello everyone ␟ أهلاً بالجميع'))
        self.assertEqual(('ordinary', 'ordinary'), commentary_pair('ordinary'))
        self.assertEqual(('␟ missing', '␟ missing'), commentary_pair('␟ missing'))

    def test_paired_commentary_reaches_ticker_and_speech_separately(self):
        from gdo.video.CommentaryFollower import CommentaryFollower
        event = {'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant', 'phase': 'commentary',
                 'content': [{'type': 'output_text', 'text': 'Hello everyone ␟ أهلاً بالجميع'}]}}
        observed = threading.Event()
        with tempfile.NamedTemporaryFile(mode='w+', encoding='utf-8') as log:
            worker = CommentaryFollower(log.name, 'show')
            worker.set_audio(True, language='ar')
            with patch('gdo.base.Thread.Thread.run'), patch.object(CommentaryTicker, 'set', side_effect=lambda text: observed.set()) as publish:
                worker.start()
                try:
                    self.assertTrue(worker.ready.wait(2))
                    log.write(json.dumps(event, ensure_ascii=False) + '\n')
                    log.flush()
                    self.assertTrue(observed.wait(2))
                    with worker.mode_lock:
                        publish.assert_called_once_with('Hello everyone')
                        self.assertEqual(['أهلاً بالجميع'], list(worker.speech_queue))
                finally:
                    worker.stop()
                    worker.join(timeout=2)

    def test_fifo_waits_for_matching_renderer_ack(self):
        CommentaryTicker.set('First')
        CommentaryTicker.set('Second')
        text, sequence = CommentaryTicker.snapshot()
        self.assertEqual('First', text)
        self.assertFalse(CommentaryTicker.finish(sequence + 1))
        self.assertEqual(('First', sequence), CommentaryTicker.snapshot())
        self.assertTrue(CommentaryTicker.finish(sequence))
        self.assertEqual('Second', CommentaryTicker.snapshot()[0])
        CommentaryTicker.clear()
        self.assertEqual(('', None), CommentaryTicker.snapshot())

    def test_desktop_renderer_ack_advances_only_matching_message(self):
        from gdo.video.DesktopOverlay import DesktopOverlay
        CommentaryTicker.set('First')
        CommentaryTicker.set('Second')
        _, sequence = CommentaryTicker.snapshot()
        process = MagicMock()
        process.stdout = [json.dumps({'event': 'thoughts_finished', 'sequence': sequence + 1}).encode(),
                          json.dumps({'event': 'thoughts_finished', 'sequence': sequence}).encode()]
        DesktopOverlay()._read_overlay_events(process)
        self.assertEqual('Second', CommentaryTicker.snapshot()[0])

    def test_next_message_slides_in_without_overtaking(self):
        from gdo.video.TickerLayout import next_message_x
        self.assertEqual(300, next_message_x(300, 80, 0, 2, 15))
        self.assertEqual(180, next_message_x(300, 80, 30, 3, 15))
        self.assertEqual(65, next_message_x(300, 80, 30, 10, 15))
        CommentaryTicker.set('First')
        CommentaryTicker.set('Second')
        _, sequence = CommentaryTicker.snapshot()
        self.assertEqual('Second', CommentaryTicker.peek())
        CommentaryTicker.finish(sequence)
        self.assertEqual('Second', CommentaryTicker.snapshot()[0])

    def test_commentary_scrolls_twice_as_fast_as_music(self):
        from gdo.video.MicTicker import ticker_offset
        from gdo.video.TickerLayout import COMMENTARY_SPEED
        self.assertEqual(60, ticker_offset(0, 3, COMMENTARY_SPEED))
        self.assertEqual(30, ticker_offset(0, 3))

    def test_backlog_increases_speed_with_a_cap(self):
        from gdo.video.TickerLayout import commentary_speed
        self.assertEqual(60, commentary_speed(0))
        self.assertEqual(80, commentary_speed(2))
        self.assertEqual(120, commentary_speed(6))
        self.assertEqual(120, commentary_speed(64))

    def test_speed_change_does_not_jump_the_current_message(self):
        from gdo.video.MicTicker import TickerScroll
        scroll = TickerScroll(60)
        for step in range(7):
            offset, _ = scroll.frame(1, step * .5, 1000)
        self.assertEqual(60, offset)
        scroll.speed = 120
        offset, _ = scroll.frame(1, 3.5, 1000)
        self.assertEqual(120, offset)
        scroll.speed = 60
        offset, _ = scroll.frame(1, 4, 1000)
        self.assertEqual(150, offset)

    def test_queue_drops_oldest_pending_when_full(self):
        CommentaryTicker.set('current')
        _, sequence = CommentaryTicker.snapshot()
        for number in range(65):
            CommentaryTicker.set(str(number))
        self.assertEqual('current', CommentaryTicker.snapshot()[0])
        CommentaryTicker.finish(sequence)
        self.assertEqual('1', CommentaryTicker.snapshot()[0])

    def test_mode_switch_clears_commentary(self):
        from gdo.video.CommentaryFollower import CommentaryFollower
        worker = CommentaryFollower('/unused', 'recording')
        for mode in ('off', 'unknown', None):
            CommentaryTicker.set('old')
            worker.set_mode(mode)
            self.assertEqual(('', None), CommentaryTicker.snapshot())

    def test_speech_is_opt_in_and_cleared_on_mode_change(self):
        from gdo.video.CommentaryFollower import CommentaryFollower
        worker = CommentaryFollower('/unused', 'show')
        worker.set_audio(True)
        worker.speech_queue.append('hello')
        self.assertEqual('hello', worker.next_speech())
        worker.speech_queue.append('old')
        worker.set_mode('off')
        worker.set_mode('show')
        self.assertIsNone(worker.next_speech())
        worker.speech_queue.append('old')
        worker.set_audio(False)
        self.assertIsNone(worker.next_speech())

    def test_speech_splits_sentences_and_bounds_long_ones(self):
        from gdo.video.CommentaryFollower import speech_sentences
        self.assertEqual(['Hello! How are you? Fine.Next'],
                         list(speech_sentences('Hello! How are you? Fine.Next')))
        self.assertEqual(['Version 1.23 bleibt. Weiter!'],
                         list(speech_sentences('Version 1.23 bleibt. Weiter!')))
        self.assertEqual(['Wirklich?! Ja.'], list(speech_sentences('Wirklich?! Ja.')))
        parts = list(speech_sentences('a' * 450 + '.'))
        self.assertTrue(all(len(part) <= 200 for part in parts))
        self.assertEqual('a' * 450 + '.', ''.join(parts))
        parts = list(speech_sentences('ä' * 99 + '. ' + 'ö' * 99 + '. End!'))
        self.assertEqual([('ä' * 99) + '.', ('ö' * 99) + '. End!'], parts)
        self.assertTrue(all(len(part) <= 200 for part in parts))

    def test_speech_filter_strips_emphasis_and_hides_urls_before_splitting(self):
        from gdo.video.CommentaryFollower import speech_filter, speech_sentences
        text = '**Look** https://example.com/a?token=secret! Then www.example.org. And example.net/path.'
        filtered = speech_filter(text, 'ein Link')
        self.assertEqual('Look ein Link! Then ein Link. And ein Link.', filtered)
        self.assertEqual(['Look ein Link! Then ein Link. And ein Link.'], list(speech_sentences(filtered)))
        self.assertEqual('ein Link ein Link', speech_filter('ftp://example.org/a file:///private/a', 'ein Link'))
        self.assertEqual('See a link, then a link.',
                         speech_filter('See /home/gizmore/test, then /tmp/log.txt.', 'a link'))
        self.assertEqual('Open file and a link.',
                         speech_filter('Open [file](/home/gizmore/a.py:12) and https://example.org/a.', 'a link'))
        self.assertEqual('Read the guide, then notes.',
                         speech_filter('Read [**the guide**](https://example.org/Guide_(Python)), then [notes]().',
                                       'a link'))
        self.assertEqual('Ratios 3/4 and a/b remain.', speech_filter('Ratios 3/4 and a/b remain.', 'a link'))
        self.assertEqual('bold and italic; 3 * 4; lone *',
                         speech_filter('**bold** and *italic*; 3 * 4; lone *', 'a link'))
        self.assertEqual(['Hallo freu'], list(speech_sentences(speech_filter('Hallo :)', 'ein Link', 'freu'))))
        self.assertEqual(['Hi smile'], list(speech_sentences(speech_filter('Hi :)', 'a link', 'smile'))))
        self.assertEqual(['Good thehehe'], list(speech_sentences(speech_filter('Good :D', 'a link'))))
        self.assertEqual(['Love you kisses'], list(speech_sentences(speech_filter('Love you :*', 'a link', 'smile'))))
        self.assertEqual('PyGDO und PyGDO-video, nicht xpygdo oder PyGDO',
                         speech_filter('pygdo und pygdo-video, nicht xpygdo oder PyGDO', 'a link'))
        self.assertEqual('Dock und Dock, watchdog bleibt',
                         speech_filter('Dog und dog, watchdog bleibt', 'ein Link', 'Wie schön!', 'de'))
        self.assertEqual('Dog und dog', speech_filter('Dog und dog', 'a link', 'smile', 'en'))

    def test_speech_url_phrase_is_independent_of_ticker(self):
        from gdo.video.CommentaryFollower import CommentaryFollower, speech_filter
        worker = CommentaryFollower('/unused', 'show')
        worker.set_audio(True, 'ein Link')
        original = '**Hi** https://example.com/'
        CommentaryTicker.set(original)
        self.assertEqual(original, CommentaryTicker.snapshot()[0])
        self.assertEqual('Hi ein Link', speech_filter(original, worker.audio_url_phrase))

    def test_new_follower_commentary_is_queued_for_speech_only_when_enabled(self):
        from gdo.video.CommentaryFollower import CommentaryFollower
        event = {'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant', 'phase': 'commentary', 'content': [{'type': 'output_text', 'text': 'Hello show'}]}}
        observed = threading.Event()
        with tempfile.NamedTemporaryFile(mode='w+', encoding='utf-8') as log:
            worker = CommentaryFollower(log.name, 'show')
            with patch('gdo.base.Thread.Thread.run'), patch.object(CommentaryTicker, 'set', side_effect=lambda text: observed.set()):
                worker.start()
                try:
                    self.assertTrue(worker.ready.wait(2))
                    log.write(json.dumps(event) + '\n')
                    log.flush()
                    self.assertTrue(observed.wait(2))
                    self.assertIsNone(worker.next_speech())
                    observed.clear()
                    worker.set_audio(True)
                    log.write(json.dumps(event) + '\n')
                    log.flush()
                    self.assertTrue(observed.wait(2))
                    # The ticker callback runs immediately before the speech enqueue.
                    with worker.mode_lock:
                        self.assertEqual(['Hello show'], list(worker.speech_queue))
                finally:
                    worker.stop()
                    worker.join(timeout=2)

    def test_follower_skips_history_and_reads_only_new_live_commentary(self):
        from gdo.video.CommentaryFollower import CommentaryFollower
        observed = threading.Event()
        event = {'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant', 'phase': 'commentary', 'content': [{'type': 'output_text', 'text': 'Fresh update'}]}}
        with tempfile.NamedTemporaryFile(mode='w+', encoding='utf-8') as log:
            log.write(json.dumps(event) + '\n')
            log.flush()
            worker = CommentaryFollower(log.name, 'recording')
            with patch('gdo.base.Thread.Thread.run'), patch.object(CommentaryTicker, 'set', side_effect=lambda text: observed.set()) as publish:
                worker.start()
                try:
                    self.assertTrue(worker.ready.wait(2))
                    publish.assert_not_called()
                    log.write(json.dumps(event) + '\n')
                    log.flush()
                    self.assertTrue(observed.wait(2))
                    publish.assert_called_once_with('Fresh update')
                finally:
                    worker.stop()
                    worker.join(2)

    def test_thoughts_fade_is_continuous_when_text_returns_mid_fade(self):
        from gdo.video.TickerLayout import ThoughtsFade
        fade = ThoughtsFade()
        self.assertEqual((None, 0), fade.frame(None, 1))
        self.assertEqual(('old', 0), fade.frame('old', 2))
        self.assertEqual(('old', 1), fade.frame(None, 3))
        text, alpha = fade.frame('new', 3.35)
        self.assertEqual('new', text)
        self.assertAlmostEqual(.5, alpha)
        self.assertEqual(('new', 1), fade.frame('new', 4.1))

    def test_virtual_overlay_fades_whole_panel_in_and_out(self):
        from PIL import Image
        from gdo.video.ThoughtsLayer import ThoughtsLayer
        layer = ThoughtsLayer(live_mode='recording')
        background = (116, 116, 116)

        def render_at(now, activity='idle'):
            frame = Image.new('RGB', (640, 360), background)
            with patch('gdo.video.ThoughtsLayer.time.monotonic', return_value=now), \
                 patch('gdo.video.CodexActivity.CodexActivity.status', activity):
                layer.draw(frame)
            return frame

        self.assertEqual(background, render_at(1).getpixel((13, 326)))
        self.assertEqual(background, render_at(2, 'active').getpixel((13, 326)))
        fading_in = render_at(2.35, 'active')
        self.assertAlmostEqual(66, fading_in.getpixel((20, 346))[0], delta=1)
        self.assertEqual((217, 51, 51), render_at(2.7, 'active').getpixel((13, 326)))
        CommentaryTicker.set('Hello viewers')
        self.assertEqual((16, 16, 16), render_at(2.9, 'active').getpixel((20, 346)))
        CommentaryTicker.clear()
        self.assertEqual((217, 51, 51), render_at(3).getpixel((13, 326)))
        fading_out = render_at(3.35)
        for x, y in ((13, 326), (20, 346)):
            for first, last in zip(fading_in.getpixel((x, y)), fading_out.getpixel((x, y))):
                self.assertAlmostEqual(first, last, delta=1)
        self.assertEqual(background, render_at(3.7).getpixel((13, 326)))

    def test_virtual_overlay_hides_commentary_when_off(self):
        from PIL import Image
        from gdo.video.ThoughtsLayer import ThoughtsLayer
        CommentaryTicker.set('Hello viewers')
        frame = Image.new('RGB', (640, 360))
        untouched = frame.tobytes()
        with patch('gdo.video.CodexActivity.CodexActivity.status', 'active'):
            ThoughtsLayer(live_mode='off').draw(frame)
        self.assertEqual(untouched, frame.tobytes())

    def test_leaving_live_mode_clears_virtual_commentary(self):
        from gdo.video.VideoConnector import VideoConnector
        CommentaryTicker.set('Hello viewers')
        VideoConnector().live_indicator('off')
        self.assertEqual(('', None), CommentaryTicker.snapshot())

    def test_thoughts_is_an_independent_layer(self):
        from gdo.video.VideoConnector import VideoConnector
        video = VideoConnector()
        with patch.object(video, 'is_running', return_value=True):
            video.thoughts(True)
            self.assertIsNotNone(video.effects.get('thoughts'))
            self.assertIsNone(video.effects.get('mic'))
            video.thoughts(False)
            self.assertIsNone(video.effects.get('thoughts'))

    def test_thoughts_command_queues_enable(self):
        from gdo.video.method.thoughts import thoughts
        with patch('gdo.base.Application.Application.get_mode', return_value=None):
            method = thoughts()
        method.param_value = MagicMock(side_effect=lambda name: name == 'enabled')
        method.reply = MagicMock()
        db = MagicMock()
        db.is_in_transaction.return_value = False
        with patch('gdo.base.Application.Application.db', return_value=db), \
             patch('gdo.video.method.thoughts.IPC.send_to_dog') as send:
            method.gdo_execute()
        send.assert_called_once_with('video.ipc_thoughts', ['1', '0'])

    def test_thoughts_command_queues_opt_in_audio(self):
        from gdo.video.method.thoughts import thoughts
        with patch('gdo.base.Application.Application.get_mode', return_value=None):
            method = thoughts()
        method.param_value = MagicMock(return_value=True)
        method.reply = MagicMock()
        db = MagicMock()
        db.is_in_transaction.return_value = False
        with patch('gdo.base.Application.Application.db', return_value=db), \
             patch('gdo.video.method.thoughts.IPC.send_to_dog') as send:
            method.gdo_execute()
        send.assert_called_once_with('video.ipc_thoughts', ['1', '1'])

    def test_only_lock_owner_starts_follower(self):
        import asyncio
        from gdo.base.Application import Application
        from gdo.video.module_video import module_video
        module = module_video()
        module.get_config_val = MagicMock(return_value='/tmp/fixture.jsonl')
        module.get_config_value = MagicMock(return_value=False)
        loader = MagicMock()
        loader.get_module.return_value.get_config_val.return_value = 'show'
        worker = MagicMock()
        with tempfile.NamedTemporaryFile(mode='w+', encoding='ascii') as lock:
            lock.write(str(os.getpid()))
            lock.flush()
            with patch.object(Application, 'IS_DOG', True), \
                 patch('gdo.core.method.launch.launch.lock_path', return_value=lock.name), \
                 patch('gdo.base.ModuleLoader.ModuleLoader.instance', return_value=loader), \
                 patch('gdo.video.CommentaryFollower.CommentaryFollower', return_value=worker) as create:
                asyncio.run(module.commentary_tick())
                create.assert_called_once_with('/tmp/fixture.jsonl', 'show')
                worker.start.assert_called_once()
                worker.set_mode.assert_called_once_with('show')
