import unittest

from gdo.video.DuckHover import duck_hovered
from gdo.video.MicTicker import TickerScroll
from gdo.video.TickerLayout import OpacityFade


class DuckHoverTest(unittest.TestCase):
    def test_scaled_overlay_and_monitor_origin(self):
        window, canvas, duck = (-640, 50), (1280, 720), (506, 203, 150, 150)
        self.assertTrue(duck_hovered((400, 480), window, canvas, duck))
        self.assertFalse(duck_hovered((350, 480), window, canvas, duck))
        self.assertFalse(duck_hovered((650, 480), window, canvas, duck))
        self.assertFalse(duck_hovered((400, 450), window, canvas, duck))

    def test_hover_fade_reverses_without_jumping(self):
        fade = OpacityFade(initial=1.0)
        self.assertEqual(1.0, fade.frame(False, 10.0))
        self.assertAlmostEqual(.5, fade.frame(True, 10.35))
        self.assertAlmostEqual(.75, fade.frame(True, 10.7))
        self.assertEqual(1.0, fade.frame(True, 11.05))
        fade.frame(False, 12.0)
        self.assertEqual(0, fade.frame(False, 12.7))

    def test_hidden_ticker_does_not_consume_scroll_time(self):
        scroll = TickerScroll()
        scroll.frame(1, 10.0, 100)
        scroll.frame(1, 10.4, 100)
        scroll.pause(10.7)
        scroll.pause(11.0)
        scroll.frame(1, 11.2, 100)
        self.assertAlmostEqual(.6, scroll.elapsed)
