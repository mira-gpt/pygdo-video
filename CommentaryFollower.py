"""Follow only new assistant commentary in one explicitly configured log."""
import hashlib
import json
import os
import re
import threading
import time
import textwrap
from collections import deque

from gdo.audio.SpeechChunks import speech_without_code
from gdo.base.Thread import Thread
from gdo.video.CommentaryTicker import CommentaryTicker

MAX_LINE = 1024 * 1024
LIVE_MODES = frozenset(('work', 'show', 'stream', 'discuss', 'recording'))
COMMENTARY_SEPARATOR = '␟'
SPEECH_MARKDOWN_LINK = re.compile(
    r'(?<![\\!])\[([^\[\]\r\n]+)\]\((?:\\.|[^\\()\r\n]|\((?:\\.|[^\\()\r\n])*\))*\)'
)
SPEECH_URL = re.compile(
    r'(?i)(?<![\w@])(?:(?:[a-z][a-z0-9+.-]*://|mailto:)[^\s<>\[\]()]+'
    r'|(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}'
    r'(?::\d{1,5})?(?:[/?#][^\s<>\[\]()]*)?)'
)
SPEECH_BOLD = re.compile(r'(?<!\*)\*\*([^\s*](?:[^*]*?[^\s*])?)\*\*(?!\*)')
SPEECH_ITALIC = re.compile(r'(?<!\*)\*([^\s*](?:[^*]*?[^\s*])?)\*(?!\*)')
SPEECH_PATH = re.compile(r'(?<![\w/])/(?!/)[\w.~+-]+(?:/[\w.~+-]+)*/?(?::\d+)?')


def speech_filter(text, url_phrase, smile_phrase='smile', language='en'):
    """Prepare commentary for speech without changing the visible text."""
    def replace_url(match):
        url = match.group(0)
        suffix = url[len(url.rstrip('.,!?;:')):]
        return url_phrase + suffix
    text = SPEECH_MARKDOWN_LINK.sub(r'\1', speech_without_code(text))
    text = SPEECH_BOLD.sub(r'\1', text)
    text = SPEECH_ITALIC.sub(r'\1', text)
    text = SPEECH_PATH.sub(replace_url, text)
    text = SPEECH_URL.sub(replace_url, text)
    text = re.sub(r'\bpygdo\b', 'PyGDO', text)
    if language == 'de':
        text = re.sub(r'\bdog\b', 'Dock', text, flags=re.IGNORECASE)
    text = re.sub(r'\s*:D\s*', ' thehehe ', text)
    text = re.sub(r'\s*:\)\s*', lambda _: f' {smile_phrase} ', text)
    return re.sub(r'\s*:\*\s*', ' kisses ', text)


def speech_sentences(text):
    """Group sentences into bounded speech-sized chunks."""
    chunk = ''
    for sentence in re.split(r'(?<=[!?])(?=[^!?]|$)|(?<=\.)(?=\s|$)', text):
        for part in textwrap.wrap(sentence.strip(), width=200):
            if chunk and len(chunk) + 1 + len(part) > 200:
                yield chunk
                chunk = ''
            chunk = f'{chunk} {part}' if chunk else part
    if chunk:
        yield chunk


def commentary(line):
    try:
        event = json.loads(line)
        payload = event.get('payload', {})
        if event.get('type') != 'response_item' or payload.get('type') != 'message' or payload.get('role') != 'assistant' or payload.get('phase') not in ('commentary', 'final_answer'):
            return None
        parts = payload.get('content', [])
        if not isinstance(parts, list):
            return None
        text = ' '.join(part.get('text', '') for part in parts if isinstance(part, dict) and part.get('type') == 'output_text' and isinstance(part.get('text'), str))
        return ' '.join(text.split()) or None
    except (ValueError, TypeError, AttributeError):
        return None


def commentary_pair(text):
    """Split ticker and speech text; ordinary commentary serves both."""
    ticker, separator, spoken = text.partition(COMMENTARY_SEPARATOR)
    if separator and ticker.strip() and spoken.strip() and COMMENTARY_SEPARATOR not in spoken:
        return ticker.strip(), spoken.strip()
    return text, text


class CommentaryFollower(Thread):
    def __init__(self, path, mode='off'):
        super().__init__()
        self.path = path
        self.mode = mode
        self.mode_lock = threading.Lock()
        self.audio_enabled = False
        self.audio_url_phrase = 'a link'
        self.audio_smile_phrase = 'smile'
        self.audio_language = 'en'
        self.speech_queue = deque(maxlen=16)
        self.translation_queue = deque(maxlen=16)
        self.translation_config = None
        self.translation_generation = 0
        self.stop_event = threading.Event()
        self.ready = threading.Event()
        self.name = 'video-commentary-follower'
        self.show_listener = None
        self.show_turn = None
        self.show_channel = None

    def follow_line(self, line):
        text = commentary(line)
        if text:
            self.accept_commentary(text)
        listener = self.show_listener
        if not listener or self.mode != 'show':
            self.show_turn = None
            return
        try:
            event = json.loads(line)
            payload = event.get('payload', {})
            if event.get('type') == 'event_msg' and payload.get('type') in (
                    'task_started', 'task_complete', 'turn_aborted'):
                self.show_turn = None
            if event.get('type') != 'response_item' or payload.get('type') != 'message':
                return
            if payload.get('role') == 'user':
                self.show_turn = None
                parts = payload.get('content', [])
                if len(parts) == 1 and parts[0].get('type') == 'input_text':
                    prompt = parts[0]['text']
                    digest = hashlib.sha256(prompt.encode()).hexdigest()
                    self.show_turn = listener.claim(digest)
                    if not self.show_turn and self.show_channel:
                        self.show_turn = listener.direct(self.show_channel, prompt)
            elif text and payload.get('phase') == 'commentary' and self.show_turn:
                listener.publish(self.show_turn, commentary_pair(text)[0])
        except Exception:
            # An optional web sink must never take down the video overlay.
            self.show_turn = None

    def set_mode(self, mode):
        with self.mode_lock:
            if mode != self.mode:
                self.show_turn = None
                self.show_channel = None
            if mode != self.mode and 'stream' in (mode, self.mode):
                CommentaryTicker.clear()
                self.speech_queue.clear()
                self.translation_queue.clear()
                self.translation_generation += 1
            self.mode = mode
            if mode not in LIVE_MODES:
                if mode != 'movie':
                    CommentaryTicker.clear()
                self.speech_queue.clear()
                self.translation_queue.clear()
                self.translation_generation += 1

    def set_translation(self, enabled, ticker_language='en', speech_language='en'):
        config = (ticker_language, speech_language) if enabled else None
        with self.mode_lock:
            if config != self.translation_config:
                previous = self.translation_config
                self.translation_config = config
                self.translation_queue.clear()
                self.translation_generation += 1
                if self.mode in LIVE_MODES and (previous is None or config is None or previous[0] != config[0]):
                    CommentaryTicker.clear()

    def next_translation(self):
        with self.mode_lock:
            if self.translation_config and self.mode in LIVE_MODES and self.translation_queue:
                return self.translation_queue.popleft(), self.translation_config, self.translation_generation
            return None

    def publish_translation(self, ticker, spoken, generation):
        with self.mode_lock:
            if generation != self.translation_generation or self.mode not in LIVE_MODES or self.stop_event.is_set():
                return False
            if self.mode != 'stream' and ticker:
                for part in textwrap.wrap(ticker, width=300):
                    CommentaryTicker.set(part)
            if self.audio_enabled and spoken:
                self.speech_queue.extend(speech_sentences(speech_filter(
                    spoken, self.audio_url_phrase, self.audio_smile_phrase, self.audio_language)))
            return True

    def accept_commentary(self, text):
        with self.mode_lock:
            if self.mode not in LIVE_MODES or self.stop_event.is_set():
                return
            ticker, spoken = commentary_pair(text)
            if self.translation_config:
                # Direct replies and commentary can use different languages.
                self.translation_queue.append((ticker, spoken, 'auto', 'auto'))
            else:
                if self.mode != 'stream':
                    for part in textwrap.wrap(ticker, width=300):
                        CommentaryTicker.set(part)
                if self.audio_enabled:
                    self.speech_queue.extend(speech_sentences(speech_filter(
                        spoken, self.audio_url_phrase, self.audio_smile_phrase, self.audio_language)))

    def set_audio(self, enabled, url_phrase='a link', smile_phrase='smile', language='en'):
        with self.mode_lock:
            self.audio_enabled = bool(enabled)
            self.audio_url_phrase = url_phrase
            self.audio_smile_phrase = smile_phrase
            self.audio_language = language
            if not self.audio_enabled:
                self.speech_queue.clear()

    def next_speech(self):
        with self.mode_lock:
            if self.audio_enabled and self.mode in LIVE_MODES and self.speech_queue:
                return self.speech_queue.popleft()
            return None

    def flush_speech(self):
        with self.mode_lock:
            self.speech_queue.clear()
            self.translation_queue.clear()
            self.translation_generation += 1

    def announce(self, text, language='auto'):
        """Queue an opted-in announcement through the existing ticker and speech path."""
        with self.mode_lock:
            if not self.audio_enabled or self.mode not in LIVE_MODES or self.mode == 'stream' or self.stop_event.is_set():
                return False
            if self.translation_config:
                self.translation_queue.append((text, text, language, language))
                return True
            for part in textwrap.wrap(text, width=300):
                CommentaryTicker.set(part)
            self.speech_queue.extend(speech_sentences(speech_filter(
                text, self.audio_url_phrase, self.audio_smile_phrase, self.audio_language)))
            return True

    def stop(self):
        self.set_mode('off')
        self.stop_event.set()

    def run(self):
        super().run()
        while not self.stop_event.is_set():
            try:
                with open(self.path, 'rb') as stream:
                    stream.seek(0, os.SEEK_END)
                    self.show_turn = None
                    self.show_channel = None
                    next_heartbeat = 0
                    self.ready.set()
                    pending, oversized = b'', False
                    while not self.stop_event.is_set():
                        if self.show_listener and self.mode == 'show' and time.monotonic() >= next_heartbeat:
                            next_heartbeat = time.monotonic() + 4
                            try:
                                self.show_channel = self.show_listener.heartbeat(self.show_channel)
                            except Exception:
                                self.show_channel = self.show_turn = None
                        chunk = stream.read(65536)
                        if not chunk:
                            current = os.stat(self.path)
                            if current.st_ino != os.fstat(stream.fileno()).st_ino or current.st_size < stream.tell():
                                break  # Reopen at the new end; never replay history.
                            self.stop_event.wait(.25)
                            continue
                        for part in chunk.splitlines(keepends=True):
                            if not oversized:
                                pending += part
                                if len(pending) > MAX_LINE:
                                    pending, oversized = b'', True
                            if part.endswith(b'\n'):
                                if oversized:
                                    self.show_turn = None
                                else:
                                    self.follow_line(pending)
                                pending, oversized = b'', False
            except OSError:
                self.stop_event.wait(2)
