"""Visibility of a transcript after the latest final text arrived."""

try:  # desktop_overlay.py also runs standalone under system Python.
    from .TickerLayout import COMMENTARY_FADE_SECONDS, stt_placeholder
except ImportError:
    from TickerLayout import COMMENTARY_FADE_SECONDS, stt_placeholder


def transcript_alpha(now, updated):
    if not updated:
        return 1.0
    fade_start = updated + 10.0
    if now >= fade_start + COMMENTARY_FADE_SECONDS:
        return 0.0
    return min(1.0, 1.0 - (now - fade_start) / COMMENTARY_FADE_SECONDS)


def mic_ticker_content(now, transcription, text, updated, ticker='', warning='', language=''):
    """Return the displayed text and opacity of the whole right panel."""
    if ticker or warning:
        return ticker or warning, 1.0
    if transcription == 'on':
        return (text, transcript_alpha(now, updated)) if text else ('', 0.0)
    return {'off': '----', 'starting': 'starting...', 'error': 'STT error'}.get(
        transcription, stt_placeholder(language)), 1.0
