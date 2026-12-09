"""Audience-facing commentary panel, independent of the microphone meter."""
import time
from PIL import Image, ImageDraw, ImageFont
from gdo.video.CommentaryTicker import CommentaryTicker
from gdo.video.TickerLayout import ticker_bounds, next_message_x, COMMENTARY_SPEED, commentary_speed, ThoughtsFade, thoughts_visible
from gdo.video.MicTicker import TickerScroll


class ThoughtsLayer:
    def __init__(self, live_mode='off'):
        self.live_mode = live_mode
        self.fade = ThoughtsFade()
        self.scroll = TickerScroll(COMMENTARY_SPEED)
        try:
            self.font = ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 10)
        except OSError:
            self.font = ImageFont.load_default()

    def draw(self, frame):
        width, height = frame.size
        left, _ = ticker_bounds(width)
        right, top = max(12, left - 8), max(0, height - 34)
        available = max(0, right - 20)
        if not available:
            return True
        enabled = self.live_mode in ('work', 'show', 'discuss', 'recording', 'movie')
        text, sequence = CommentaryTicker.snapshot() if enabled else ('', None)
        now = time.monotonic()
        from gdo.video.CodexActivity import CodexActivity
        active = bool(text)
        activity = CodexActivity.status
        visible = enabled and thoughts_visible(text, activity)
        content = (text, sequence, CommentaryTicker.peek() if active else '', activity) if visible else None
        content, alpha = self.fade.frame(content, now)
        if not alpha:
            return True
        text, sequence, next_text, activity = content
        panel = Image.new('RGBA', (right - 11, min(25, height - top)), (16, 16, 16, 255))
        if activity in ('active', 'idle'):
            color = (217, 51, 51) if activity == 'active' else (51, 191, 77)
            ImageDraw.Draw(panel).rectangle((0, 0, panel.width - 1, panel.height - 1), outline=color, width=2)
        surface = Image.new('RGBA', (available, 13))
        painter = ImageDraw.Draw(surface)
        length = painter.textlength(text, font=self.font)
        self.scroll.speed = commentary_speed(CommentaryTicker.pending_count()) if sequence is not None else COMMENTARY_SPEED
        self.scroll.min_duration = 6.0 * COMMENTARY_SPEED / self.scroll.speed
        offset, done = (self.scroll.frame(sequence, now, length) if active
                        else (self.scroll.offset, False)) if sequence is not None else (0, False)
        offset = int(offset)
        painter.text((-offset, 0), text, font=self.font, fill=(255, 255, 255, 255))
        if sequence is not None and next_text:
            separator = ' || '
            separator_width = painter.textlength(separator, font=self.font)
            x = next_message_x(available, length, offset, self.scroll.elapsed, separator_width)
            painter.text((int(x - separator_width), 0), separator, font=self.font, fill=(255, 255, 255, 255))
            painter.text((int(x), 0), next_text, font=self.font, fill=(255, 255, 255, 255))
        panel.alpha_composite(surface, (4, 2))
        if alpha < 1:
            panel.putalpha(round(alpha * 255))
        if frame.mode == 'RGBA':
            frame.alpha_composite(panel, (12, top))
        else:
            frame.paste(panel, (12, top), panel)
        if done:
            CommentaryTicker.finish(sequence)
        return True
