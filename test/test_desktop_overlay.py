import os
import re
import subprocess
import time
import unittest
from unittest.mock import patch

from gdo.video.DesktopOverlay import DesktopOverlay
from gdo.video.ImageLayer import ImageLayer
from PIL import Image


@unittest.skipUnless(os.environ.get('PYGDO_VIDEO_GUI_TEST') == '1', 'requires an X11 desktop')
class DesktopOverlayTest(unittest.TestCase):
    def setUp(self):
        self.suffix = f' [test-{os.getpid()}]'

    def window_state(self):
        result = subprocess.run(['xwininfo', '-name', 'Mira Desktop Overlay' + self.suffix],
                                capture_output=True, text=True)
        return result.stdout if result.returncode == 0 else ''

    def wait_for(self, expected):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if expected in self.window_state():
                return True
            time.sleep(0.05)
        return False

    def assert_visibility(self, overlay, image, effects):
        expected = f'static image={image}; live effects={effects}'
        deadline = time.monotonic() + 2
        while expected not in overlay.status() and time.monotonic() < deadline:
            time.sleep(.02)
        self.assertIn(expected, overlay.status())

    def test_image_overlay_shows_hides_and_stops(self):
        overlay = DesktopOverlay(window_suffix=self.suffix)
        image = os.path.join(os.path.dirname(__file__), '..', 'img', 'itmb-logo.png')
        # The periodic live indicator otherwise keeps the effects window mapped.
        with patch.object(overlay, '_pump_indicator'):
            overlay.start(os.path.abspath(image))
        try:
            self.assertTrue(self.wait_for('IsUnMapped'), overlay.status())
            self.assert_visibility(overlay, 'off', 'off')
            overlay.set_layer('overlay', True)
            self.assertTrue(self.wait_for('IsViewable'), overlay.status())
            self.assert_visibility(overlay, 'on', 'off')
            overlay.vintage(True)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                vintage_window = subprocess.run(['xwininfo', '-name', 'Mira Starwars Effect' + self.suffix],
                                                capture_output=True, text=True)
                if vintage_window.returncode == 0 and 'IsViewable' in vintage_window.stdout:
                    break
                time.sleep(.05)
            self.assertIn('IsViewable', vintage_window.stdout)
            self.assert_visibility(overlay, 'on', 'on')
            overlay.set_layer('overlay', False)
            self.assertTrue(self.wait_for('IsUnMapped'))
            self.assert_visibility(overlay, 'off', 'on')
            overlay.vintage(False)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                vintage_window = subprocess.run(['xwininfo', '-name', 'Mira Starwars Effect' + self.suffix],
                                                capture_output=True, text=True)
                if 'IsUnMapped' in vintage_window.stdout:
                    break
                time.sleep(.05)
            self.assertIn('IsUnMapped', vintage_window.stdout)
            self.assert_visibility(overlay, 'off', 'off')
            overlay.set_layer('overlay', False)
            self.assertTrue(self.wait_for('IsUnMapped'))
            overlay.set_layer('overlay', True)
            self.assertTrue(self.wait_for('IsViewable'))
            overlay.starwars('Hello moderator')
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                result = subprocess.run(['xwininfo', '-name', 'Mira Starwars Effect' + self.suffix],
                                        capture_output=True, text=True)
                if result.returncode == 0 and 'IsViewable' in result.stdout:
                    break
                time.sleep(0.05)
            self.assertEqual(result.returncode, 0)
            self.assertIn('IsViewable', result.stdout)
        finally:
            self.assertTrue(overlay.stop())
        self.assertFalse(overlay.is_running())

    def test_screensharing_effect_covers_x11_screen(self):
        root = subprocess.run(['xwininfo', '-root'], capture_output=True, text=True, check=True).stdout
        width = int(re.search(r'Width:\s+(\d+)', root).group(1))
        height = int(re.search(r'Height:\s+(\d+)', root).group(1))
        overlay = DesktopOverlay(screensharing=True, window_suffix=self.suffix)
        image = os.path.join(os.path.dirname(__file__), '..', 'img', 'itmb-logo.png')
        overlay.start(os.path.abspath(image))
        try:
            self.assertTrue(self.wait_for('IsUnMapped'), overlay.status())
            overlay.starwars('Screensharing test')
            deadline = time.monotonic() + 5
            result = None
            while time.monotonic() < deadline:
                result = subprocess.run(['xwininfo', '-name', 'Mira Starwars Effect' + self.suffix],
                                        capture_output=True, text=True)
                if result.returncode == 0 and 'IsViewable' in result.stdout:
                    break
                time.sleep(0.05)
            self.assertIsNotNone(result)
            self.assertEqual(result.returncode, 0)
            self.assertIn(f'Width: {width}', result.stdout)
            self.assertIn(f'Height: {height}', result.stdout)
            self.assertIn('Absolute upper-left X:  0', result.stdout)
            self.assertIn('Absolute upper-left Y:  0', result.stdout)
        finally:
            overlay.stop()

    def test_live_indicator_keeps_effect_window_visible(self):
        overlay = DesktopOverlay(screensharing=True, window_suffix=self.suffix)
        image = os.path.join(os.path.dirname(__file__), '..', 'img', 'itmb-logo.png')
        overlay.live_indicator('show', 'DJ Fox', 'Demo')
        overlay.start(os.path.abspath(image))
        try:
            self.assert_visibility(overlay, 'off', 'on')
        finally:
            overlay.stop()

    @patch.object(DesktopOverlay, '_pump_indicator', new=lambda self: None)
    def test_screensharing_image_layer_shows_and_removes(self):
        overlay = DesktopOverlay(screensharing=True, window_suffix=self.suffix)
        image = os.path.join(os.path.dirname(__file__), '..', 'img', 'itmb-logo.png')
        overlay.start(os.path.abspath(image))
        try:
            self.assertTrue(self.wait_for('IsUnMapped'), overlay.status())
            overlay.put_effect('media', ImageLayer(Image.new('RGBA', (20, 20), 'red')))
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                result = subprocess.run(['xwininfo', '-name', 'Mira Starwars Effect' + self.suffix],
                                        capture_output=True, text=True)
                if result.returncode == 0 and 'IsViewable' in result.stdout:
                    break
                time.sleep(.05)
            self.assertIn('IsViewable', result.stdout)
            overlay.remove_effect('media')
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                result = subprocess.run(['xwininfo', '-name', 'Mira Starwars Effect' + self.suffix],
                                        capture_output=True, text=True)
                if 'IsUnMapped' in result.stdout:
                    break
                time.sleep(.05)
            self.assertIn('IsUnMapped', result.stdout)
        finally:
            overlay.stop()

    @patch.object(DesktopOverlay, '_pump_indicator', new=lambda self: None)
    def test_screensharing_drawing_appears_and_clears(self):
        overlay = DesktopOverlay(screensharing=True, window_suffix=self.suffix)
        image = os.path.join(os.path.dirname(__file__), '..', 'img', 'itmb-logo.png')
        overlay.start(os.path.abspath(image))
        try:
            self.assertTrue(self.wait_for('IsUnMapped'), overlay.status())
            overlay.draw_line(10, 10, 90, 90, '#ff0000', 1)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                result = subprocess.run(['xwininfo', '-name', 'Mira Starwars Effect' + self.suffix], capture_output=True, text=True)
                if 'IsViewable' in result.stdout:
                    break
                time.sleep(.05)
            self.assertIn('IsViewable', result.stdout)
            for i in range(10):
                overlay.draw_line(i, i, i + 1, i + 1, '#00ff00', 1)
            overlay.clear_drawing()
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                result = subprocess.run(['xwininfo', '-name', 'Mira Starwars Effect' + self.suffix], capture_output=True, text=True)
                if 'IsUnMapped' in result.stdout:
                    break
                time.sleep(.05)
            self.assertIn('IsUnMapped', result.stdout)
        finally:
            overlay.stop()

    @patch.object(DesktopOverlay, '_pump_indicator', new=lambda self: None)
    def test_close_all_hides_effects_and_logo(self):
        overlay = DesktopOverlay(screensharing=True, window_suffix=self.suffix)
        image = os.path.join(os.path.dirname(__file__), '..', 'img', 'itmb-logo.png')
        overlay.start(os.path.abspath(image))
        try:
            overlay.set_layer('overlay', True)
            self.assertTrue(self.wait_for('IsViewable'), overlay.status())
            overlay.draw_line(10, 10, 90, 90, '#ff0000', 1)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                result = subprocess.run(['xwininfo', '-name', 'Mira Starwars Effect' + self.suffix], capture_output=True, text=True)
                if 'IsViewable' in result.stdout:
                    break
                time.sleep(.05)
            self.assertIn('IsViewable', result.stdout)
            overlay.close_effects('all')
            self.assertTrue(self.wait_for('IsUnMapped'))
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                result = subprocess.run(['xwininfo', '-name', 'Mira Starwars Effect' + self.suffix], capture_output=True, text=True)
                if 'IsUnMapped' in result.stdout:
                    break
                time.sleep(.05)
            self.assertIn('IsUnMapped', result.stdout)
        finally:
            overlay.stop()


if __name__ == '__main__':
    unittest.main()
