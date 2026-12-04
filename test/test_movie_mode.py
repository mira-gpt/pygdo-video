import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from gdo.audio.pcm import PCMChunk
from gdo.video import MovieMode
from gdo.video.module_video import module_video


class MovieTests(unittest.IsolatedAsyncioTestCase):
    async def test_qwen_receives_monitor_audio_and_cancels_on_exit(self):
        proc = MagicMock(returncode=0)
        proc.communicate = AsyncMock(return_value=(b'speaker\n', b''))
        backend = MagicMock()
        backend.transcribe = AsyncMock(return_value='Film dialogue')
        delivered = asyncio.Event()
        stopped = asyncio.Event()
        loop = asyncio.get_running_loop()
        translate = AsyncMock(return_value='Dialog filmowy')
        def receive(payload, **options):
            self.assertEqual('Dialog filmowy', MovieMode.CommentaryTicker.snapshot()[0])
            self.assertIn('--live=movie', payload)
            self.assertIn('"dialogue": "Film dialogue"', payload)
            loop.call_soon_threadsafe(delivered.set)
        async def capture(route, source, seconds, user):
            self.assertEqual('speaker.monitor', source)
            try:
                route.feed_input(PCMChunk(route.pcm_format, 0, b'\x00\x40' * 4800 + bytes(48000)))
                await asyncio.Future()
            finally:
                stopped.set()
        module = module_video()
        with patch.object(MovieMode, 'shared_qwen_backend', return_value=backend) as qwen, \
                patch.object(MovieMode, 'capture_pulse', capture), \
                patch.object(asyncio, 'create_subprocess_exec', AsyncMock(return_value=proc)), \
                patch('gdo.mira.util.send_to_mira', receive):
            task = asyncio.create_task(MovieMode.run_movie(None, 'de', translate))
            module._movie_task = task
            try:
                await asyncio.wait_for(delivered.wait(), 2)
            finally:
                await module.stop_movie()
        qwen.assert_called_once_with('de')
        translate.assert_awaited_once_with('Film dialogue', 'de')
        self.assertTrue(stopped.is_set())
