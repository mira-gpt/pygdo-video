"""Small live-mode indicator; never starts microphone capture."""
from PIL import ImageDraw, ImageFont
import time

LABEL_SIZE = 13
LABEL_MARGIN = 3


def indicator_text(mode, recording, now, label=None):
    return '● REC' if recording and int(now / 2) % 2 else (label or mode)


class LiveIndicator:
    def __init__(self, mode='off', recording_active=None, label=None, title=None):
        self.mode = mode
        self.label = label
        self.title = title
        self.recording_active = recording_active or (lambda: False)
        try:
            self.font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', LABEL_SIZE)
            self.title_font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 10)
        except OSError:
            self.font = ImageFont.load_default()
            self.title_font = self.font

    def draw(self, frame):
        try:
            from gdo.audio.meter import MicrophoneMeter
            status, level = MicrophoneMeter.snapshot()
        except (ImportError, RuntimeError):
            status, level = 'unknown', 0
        color = (220, 0, 0) if status == 'on' and level > 0 else (0, 0, 0)
        text = indicator_text(self.mode, self.recording_active(), time.monotonic(), self.label)
        if text == '● REC':
            color = (220, 0, 0)
        ImageDraw.Draw(frame).text((LABEL_MARGIN, LABEL_MARGIN), text, font=self.font, fill=color, anchor='lt',
                                   stroke_width=1, stroke_fill=(255, 255, 255))
        if self.mode == 'show' and self.title:
            draw = ImageDraw.Draw(frame)
            draw.text((frame.width // 2, 4), self.title, font=self.title_font, fill='white',
                      stroke_width=1, stroke_fill='black', anchor='mt')
        return True
