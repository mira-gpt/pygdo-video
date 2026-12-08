"""Visibility of a transcript after the latest final text arrived."""

try:  # desktop_overlay.py also runs standalone under system Python.
    from .TickerLayout import COMMENTARY_FADE_SECONDS
except ImportError:
    from TickerLayout import COMMENTARY_FADE_SECONDS


def transcript_alpha(now, updated):
    if not updated:
        return 1.0
    fade_start = updated + 10.0
    if now >= fade_start + COMMENTARY_FADE_SECONDS:
        return 0.0
    return min(1.0, 1.0 - (now - fade_start) / COMMENTARY_FADE_SECONDS)


def mic_ticker_content(now, transcription, text, updated, ticker=''):
    """Show actual ticker items or speech, never microphone status text."""
    if ticker:
        return ticker, 1.0
    if transcription == 'on' and text:
        return text, transcript_alpha(now, updated)
    return '', 0.0
