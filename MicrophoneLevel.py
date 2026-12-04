"""Display the local Dog microphone listener's level, not system-wide capture."""
import time
from PIL import Image, ImageDraw, ImageFont
from gdo.video.TranscriptFade import transcript_alpha
from gdo.video.MicWarning import MicWarning, warning_texts
from gdo.video.MicTicker import MicTicker, TickerScroll
from gdo.video.TickerLayout import stt_placeholder, ticker_bounds


class MicrophoneLevel:
    def __init__(self, liveshow=False, live_mode='off'):
        self.liveshow = liveshow
        self.live_mode = live_mode
        self.warning = MicWarning()
        self.ticker_scroll = TickerScroll()
        try:
            self.font = ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 10)
        except OSError:
            self.font = ImageFont.load_default()

    def draw(self, frame):
        try:
            from gdo.audio.meter import MicrophoneMeter
            status, level = MicrophoneMeter.snapshot()
            transcription = MicrophoneMeter.transcription_snapshot()
            language = MicrophoneMeter.transcription_language()
            text = MicrophoneMeter.transcription_text_snapshot()
            updated = MicrophoneMeter.transcription_text_timestamp()
        except (ImportError, RuntimeError):
            status, level = 'unknown', 0.0
            transcription = 'unknown'
            language = ''
            text = ''
            updated = 0
        width, height = frame.size
        left, right = ticker_bounds(width)
        top = max(0, height - 34)
        draw = ImageDraw.Draw(frame)
        draw.rectangle((left, top, right, min(height - 1, top + 24)), fill=(16, 16, 16),
                       outline=(255, 35, 35) if self.liveshow else (220, 220, 220), width=2 if self.liveshow else 1)
        now = time.monotonic()
        ticker, ticker_started = MicTicker.snapshot(now)
        warning = self.warning.update(status, level, now, warning_texts())
        alpha = transcript_alpha(now, updated) if transcription == 'on' and text else 1.0
        if not ticker and not warning and alpha:
            text = MicTicker.transcript_for_display(text if transcription == 'on' else '', now)
        placeholder = stt_placeholder(language)
        label = (text or placeholder) if transcription == 'on' else {'off': '----', 'starting': 'starting...', 'error': 'STT error'}.get(transcription, stt_placeholder(None))
        if transcription == 'on' and (not text or alpha == 0):
            label, alpha = placeholder, 1.0
        if ticker:
            label, alpha = ticker, 1.0
        if warning and not ticker:
            label, alpha = warning, 1.0
        label = label.replace('\n', ' ').replace('\r', ' ').replace('\x00', '')
        text_width = max(1, right - left - 8)
        surface = Image.new('RGBA', (text_width, 13))
        text_draw = ImageDraw.Draw(surface)
        length = text_draw.textlength(label, font=self.font)
        ticker_done = False
        if ticker:
            offset, ticker_done = self.ticker_scroll.frame(ticker_started, now, length)
            offset = int(offset)
        else:
            offset = int((now * 30) % (length + 40)) if length > text_width else 0
        text_draw.text((-offset, 0), label, font=self.font, fill=(255, 255, 255, round(255 * alpha)))
        frame.paste(surface, (left + 4, top + 2), surface)
        if ticker:
            if ticker_done:
                MicTicker.finish(ticker_started)
            else:
                MicTicker.shown(ticker_started)
        if status == 'on':
            bar_left, bar_right = left + 4, right - 4
            bar_width = max(0, int((bar_right - bar_left) * min(1.0, level * 100)))
            if bar_width:
                draw.rectangle((bar_left, top + 17, bar_left + bar_width, top + 21), fill=(60, 225, 80))
        return True
