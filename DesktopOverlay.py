"""Controller for one X11 desktop image overlay; no capture or video output."""

import os
import base64
import io
import json
import subprocess
from gdo.base.process_label import labeled_command
import threading
import time

from PIL import Image
from gdo.video.DuckFrame import SIDE as DUCK_FRAME_SIDE, encode_frame
from gdo.video.VideoConnector import VideoConnector
from gdo.video.StarWars import StarWars
from gdo.video.DrawingProtocol import validate_line


class DesktopOverlay:
    def __init__(self, screensharing=False, window_suffix='', geometry=None):
        self.lock = threading.RLock()
        self.process = None
        self._visibility = None
        self.screensharing = screensharing
        self.window_suffix = window_suffix
        self.geometry = geometry
        self.media_layer = None
        self.web_media = None
        self._mic_stop = None
        self._mic_wake = None
        self.duck_enabled = False
        self.duck_speech_id = None
        self.duck_source = None
        self.duck3d_pythonpath = None
        self.mic_language = ''
        self.speech_volume = None
        self.liveshow_enabled = False
        self.virtual_output = None
        self.live_mode = 'off'
        self.live_label = None
        self.live_title = None
        self.recording_active = lambda: False
        self.thoughts_enabled = False
        self._indicator_stop = threading.Event()

    def start_virtual_output(self, display, device):
        """Send the already-overlaid desktop to a virtual camera."""
        if not self.is_running():
            raise RuntimeError('Desktop overlay is not running')
        if self.virtual_output is not None:
            raise RuntimeError('Virtual camera output is already configured')
        if not display:
            raise ValueError('Configure an X11 desktop display for virtual camera output')
        output = VideoConnector()
        output.geometry = self.geometry
        output.start(display, None, False, True, device)
        output.youtube_device = device
        self.virtual_output = output

    def liveshow(self, enabled):
        with self.lock:
            self.liveshow_enabled = bool(enabled)
            if self.is_running():
                self._send_payload({'effect': 'liveshow', 'enabled': self.liveshow_enabled})

    def live_indicator(self, mode, label=None, title=None):
        if mode not in ('off', 'work', 'show', 'discuss', 'recording', 'movie'):
            raise ValueError('Invalid live mode')
        self.live_mode = mode
        self.live_label = label
        self.live_title = title
        if mode not in ('work', 'show', 'discuss', 'recording', 'movie'):
            from gdo.video.CommentaryTicker import CommentaryTicker
            CommentaryTicker.clear()

    def _pump_indicator(self):
        while not self._indicator_stop.wait(.1):
            try:
                from gdo.audio.meter import MicrophoneMeter
                status, level = MicrophoneMeter.snapshot()
                state = (self.live_mode, status == 'on' and level > 0)
                with self.lock:
                    if not self.is_running():
                        return
                    self._send_payload({'effect': 'live_indicator', 'mode': state[0], 'label': self.live_label, 'title': self.live_title, 'active': state[1],
                                        'recording': self.recording_active()})
                    if self.thoughts_enabled:
                        from gdo.video.CommentaryTicker import CommentaryTicker
                        text, sequence = CommentaryTicker.snapshot() if self.live_mode in ('work', 'show', 'discuss', 'recording', 'movie') else ('', None)
                        next_text = CommentaryTicker.peek() if sequence is not None else ''
                        pending = CommentaryTicker.pending_count() if sequence is not None else 0
                        from gdo.video.CodexActivity import CodexActivity
                        self._send_payload({'effect': 'thoughts', 'text': text, 'sequence': sequence, 'next': next_text, 'pending': pending, 'activity': CodexActivity.status})
            except (ImportError, RuntimeError, OSError):
                return

    def thoughts(self, enabled):
        with self.lock:
            if not self.is_running():
                raise RuntimeError('Desktop overlay is not running')
            self.thoughts_enabled = bool(enabled)
            if not enabled:
                self._send_payload({'effect': 'thoughts', 'remove': True})

    def away(self, messages, cycle):
        from gdo.video.AwayScreen import AwayScreen
        AwayScreen(messages, cycle)  # validate before sending to the GTK helper
        with self.lock:
            if not self.is_running():
                raise RuntimeError('Desktop overlay is not running')
            self._send_payload({'effect': 'away', 'messages': messages, 'cycle': cycle})

    def start(self, image):
        image = VideoConnector.local_file(image)
        with self.lock:
            if self.is_running():
                raise RuntimeError('Desktop overlay is already running')
            script = os.path.join(os.path.dirname(__file__), 'desktop_overlay.py')
            command = labeled_command(['/usr/bin/python3', script, image,
                                             'screensharing' if self.screensharing else 'overlay',
                                             self.window_suffix, *([str(x) for x in self.geometry] if self.geometry else [])],
                                      'dog-overlay', 'desktop-screen-overlay')
            self._visibility = None
            self.process = subprocess.Popen(command, stdin=subprocess.PIPE,
                                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            threading.Thread(target=self._read_overlay_events, args=(self.process,), daemon=True,
                             name='video-desktop-events').start()
            self._indicator_stop.clear()
            threading.Thread(target=self._pump_indicator, daemon=True, name='video-live-indicator').start()

    def _read_overlay_events(self, process):
        from gdo.video.MicTicker import MicTicker
        for line in process.stdout:
            try:
                event = json.loads(line)
                if isinstance(event, dict) and event.get('event') == 'visibility':
                    image, effects = event.get('image'), event.get('effects')
                    if isinstance(image, bool) and isinstance(effects, bool):
                        with self.lock:
                            if self.process is process:
                                self._visibility = image, effects
                elif isinstance(event, dict) and event.get('event') in ('ticker_shown', 'ticker_finished'):
                    started = event.get('started')
                    if isinstance(started, (float, int)) and not isinstance(started, bool):
                        if event['event'] == 'ticker_shown':
                            MicTicker.shown(started)
                        else:
                            MicTicker.finish(started)
                elif isinstance(event, dict) and event.get('event') == 'thoughts_finished':
                    from gdo.video.CommentaryTicker import CommentaryTicker
                    sequence = event.get('sequence')
                    if type(sequence) is int:
                        CommentaryTicker.finish(sequence)
                elif isinstance(event, dict) and event.get('event') == 'ascii_error':
                    from gdo.base.Logger import Logger
                    Logger.warning('Desktop ASCII capture failed: %s' % event.get('error', 'unknown error'))
            except (ValueError, TypeError):
                continue

    def is_running(self):
        return bool(self.process and self.process.poll() is None)

    def set_layer(self, name, enabled):
        if name != 'overlay':
            raise ValueError('Available desktop overlay layer: overlay')
        with self.lock:
            if not self.is_running():
                raise RuntimeError('Desktop overlay is not running')
            try:
                self.process.stdin.write(b'show\n' if enabled else b'hide\n')
                self.process.stdin.flush()
            except (BrokenPipeError, OSError) as exc:
                raise RuntimeError('Desktop overlay stopped') from exc

    def stop(self):
        self._indicator_stop.set()
        self._stop_web_media()
        virtual, self.virtual_output = self.virtual_output, None
        if virtual:
            virtual.stop()
        source, self.duck_source = self.duck_source, None
        if source:
            source.close()
        with self.lock:
            if self._mic_stop:
                self._mic_stop.set()
                self._mic_wake.set()
                self._mic_stop = None
            if not self.is_running():
                return False
            media, self.media_layer = self.media_layer, None
            process = self.process
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            process.stdin.close()
        if media and hasattr(media, 'close'):
            media.close()
        return True

    def starwars(self, text):
        StarWars(text)  # validate before sending untrusted text to the helper
        with self.lock:
            if not self.is_running():
                raise RuntimeError('Desktop overlay is not running')
            try:
                command = json.dumps({'effect': 'starwars', 'text': text}, ensure_ascii=True)
                self.process.stdin.write((command + '\n').encode('utf-8'))
                self.process.stdin.flush()
            except (BrokenPipeError, OSError) as exc:
                raise RuntimeError('Desktop overlay stopped') from exc

    def vintage(self, enabled):
        with self.lock:
            if not self.is_running():
                raise RuntimeError('Desktop overlay is not running')
            try:
                self.process.stdin.write((json.dumps({'effect': 'vintage', 'enabled': bool(enabled)}) + '\n').encode())
                self.process.stdin.flush()
            except (BrokenPipeError, OSError) as exc:
                raise RuntimeError('Desktop overlay stopped') from exc

    def zap(self, duration=.666):
        with self.lock:
            if not self.is_running():
                raise RuntimeError('Desktop overlay is not running')
            self._send_payload({'effect': 'zap', 'duration': duration})

    def crt_off(self, duration=2.0):
        with self.lock:
            if not self.is_running():
                raise RuntimeError('Desktop overlay is not running')
            self._send_payload({'effect': 'crt_off', 'duration': duration})

    def draw_line(self, *line):
        line = validate_line(*line)
        with self.lock:
            if not self.is_running():
                raise RuntimeError('Desktop overlay is not running')
            self._send_payload({'effect': 'drawing', 'line': line})

    def clear_drawing(self):
        with self.lock:
            if not self.is_running():
                raise RuntimeError('Desktop overlay is not running')
            self._send_payload({'effect': 'drawing', 'clear': True})

    def finger(self, path, color, width):
        from gdo.video.DrawingProtocol import finger_lines
        finger_lines(path, color, width)
        with self.lock:
            if not self.is_running():
                raise RuntimeError('Desktop overlay is not running')
            self._send_payload({'effect': 'drawing', 'finger': [path, color, width]})

    def put_effect(self, key, layer, z=None):
        from gdo.video.ImageLayer import ImageLayer
        from gdo.video.MediaLayer import VideoLayer
        from gdo.video.AsciiArt import AsciiArt
        if key == 'asciiart' and isinstance(layer, AsciiArt) and z is None:
            with self.lock:
                if not self.is_running():
                    raise RuntimeError('Desktop overlay is not running')
                self._send_payload({'effect': 'asciiart', 'duration': max(0, layer.deadline - time.monotonic()),
                                    'flash': layer.flash, 'fast': layer.fast})
            return
        if key != 'media' or not isinstance(layer, ImageLayer) or z is not None:
            raise ValueError('Desktop overlay currently accepts only the media layer')
        self._stop_web_media()
        layer.begin_transition()
        if isinstance(layer, VideoLayer):
            layer.start()
            payload = {'effect': 'image', 'remove': True}
        else:
            payload = self._image_payload(layer, layer.image, transition_start=True)
        with self.lock:
            if not self.is_running():
                raise RuntimeError('Desktop overlay is not running')
            previous, self.media_layer = self.media_layer, layer
            self._send_payload(payload)
        if previous and hasattr(previous, 'close'):
            previous.close()
        if isinstance(layer, VideoLayer):
            threading.Thread(target=self._pump_video, args=(layer,), daemon=True,
                             name='video-desktop-media').start()

    def _image_payload(self, layer, image, transition_start=False):
        from gdo.video.ImageLayer import ImageLayer
        buffer = io.BytesIO()
        image.save(buffer, format='PNG')
        if buffer.tell() > ImageLayer.MAX_BYTES:
            raise ValueError('Decoded image is too large for desktop overlay')
        return {'effect': 'image', 'png': base64.b64encode(buffer.getvalue()).decode('ascii'),
                'width': layer.width, 'height': layer.height, 'x': layer.x, 'y': layer.y,
                'transition': layer.transition, 'transition_start': transition_start}

    def _send_payload(self, payload):
        try:
            self.process.stdin.write((json.dumps(payload) + '\n').encode())
            self.process.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise RuntimeError('Desktop overlay stopped') from exc

    def duck(self, enabled):
        source, self.duck_source = self.duck_source, None
        if source:
            source.close()
        with self.lock:
            if not self.is_running():
                raise RuntimeError('Desktop overlay is not running')
            if enabled:
                root = os.path.join(os.path.dirname(__file__), 'assets', 'duck')
                poses = []
                for name in ('duck-closed.png', 'duck-open.png'):
                    with open(os.path.join(root, name), 'rb') as stream:
                        poses.append(base64.b64encode(stream.read()).decode('ascii'))
                self._send_payload({'effect': 'duck', 'poses': poses, 'language': self.mic_language,
                                    'volume': self.speech_volume})
            else:
                self._send_payload({'effect': 'duck', 'remove': True})
            self.duck_enabled = enabled
            self.duck_speech_id = None

    def set_mic_language(self, language):
        with self.lock:
            self.mic_language = language or ''
            if self.is_running() and self.duck_enabled:
                self._send_payload({'effect': 'duck_language', 'language': self.mic_language})

    def set_speech_volume(self, volume):
        with self.lock:
            self.speech_volume = volume
            if self.is_running() and self.duck_enabled:
                self._send_payload({'effect': 'duck_volume', 'volume': volume})

    def duck3d(self, enabled):
        if not enabled:
            self.duck(False)
            return
        from gdo.video.Duck3DSource import Duck3DSource
        source = Duck3DSource(pythonpath=self.duck3d_pythonpath)
        try:
            source.wait_ready()
            self.duck(True)
            with self.lock:
                self.duck_source = source
            threading.Thread(target=self._pump_duck3d, args=(source,), daemon=True,
                             name='video-desktop-duck3d').start()
        except Exception:
            source.close()
            raise

    def _pump_duck3d(self, source):
        after = 0
        while self.duck_source is source and source.process.poll() is None:
            after, frame = source.next_frame(after)
            if frame:
                frame = frame.resize((DUCK_FRAME_SIDE, DUCK_FRAME_SIDE), Image.Resampling.BILINEAR)
                rgba = encode_frame(frame.tobytes())
                with self.lock:
                    if self.duck_source is not source or not self.is_running():
                        break
                    try:
                        self._send_payload({'effect': 'duck_frame', 'rgba': rgba})
                    except RuntimeError:
                        break

    def duck_animation(self, mode):
        if not self.duck_source:
            raise RuntimeError('Enable the live 3D duck first')
        self.duck_source.update(mode=mode)

    def speech_start(self, speech_id, text):
        with self.lock:
            if self.duck_enabled and self.is_running():
                self._send_payload({'effect': 'duck_speech', 'speaking': True, 'text': text[:300]})
                self.duck_speech_id = speech_id
                if self.duck_source:
                    self.duck_source.update(speaking=True)

    def duck_caption(self, text):
        with self.lock:
            if not self.duck_enabled or not self.is_running():
                raise RuntimeError('Enable the duck first')
            self._send_payload({'effect': 'duck_caption', 'text': text})

    def speech_envelope(self, speech_id, levels, step_ms):
        with self.lock:
            if self.duck_source and self.duck_speech_id == speech_id:
                self.duck_source.update(envelope=levels, step_ms=step_ms)

    def speech_end(self, speech_id):
        with self.lock:
            if self.duck_enabled and self.duck_speech_id == speech_id and self.is_running():
                self._send_payload({'effect': 'duck_speech', 'speaking': False, 'text': ''})
                self.duck_speech_id = None
                if self.duck_source:
                    self.duck_source.update(speaking=False)

    def microphone_meter(self, enabled):
        with self.lock:
            if not self.is_running():
                raise RuntimeError('Desktop overlay is not running')
            if self._mic_stop:
                self._mic_stop.set()
                self._mic_wake.set()
                self._mic_stop = None
            if not enabled:
                self._send_payload({'effect': 'mic', 'remove': True})
                return
            stop = threading.Event()
            wake = threading.Event()
            self._mic_stop = stop
            self._mic_wake = wake
            threading.Thread(target=self._pump_microphone, args=(stop, wake), daemon=True,
                             name='video-desktop-mic').start()

    def _pump_microphone(self, stop, wake):
        try:
            from gdo.audio.meter import MicrophoneMeter
        except ImportError:
            with self.lock:
                if self.is_running():
                    self._send_payload({'effect': 'mic', 'status': 'unknown', 'level': 0})
            return
        MicrophoneMeter.subscribe(wake.set)
        wake.set()
        try:
            while not stop.is_set():
                wake.wait(.25)
                wake.clear()
                status, level = MicrophoneMeter.snapshot()
                transcription = MicrophoneMeter.transcription_snapshot()
                text = MicrophoneMeter.transcription_text_snapshot()
                text_updated = MicrophoneMeter.transcription_text_timestamp()
                from gdo.video.MicTicker import MicTicker
                from gdo.video.TranscriptFade import transcript_alpha
                ticker, ticker_started = MicTicker.snapshot()
                if not ticker and transcription == 'on' and text and transcript_alpha(time.monotonic(), text_updated):
                    text = MicTicker.transcript_for_display(text)
                with self.lock:
                    if stop.is_set() or self._mic_stop is not stop or not self.is_running():
                        return
                    try:
                        self._send_payload({'effect': 'mic', 'status': status, 'level': level,
                                            'transcription': transcription, 'text': text, 'text_updated': text_updated,
                                            'ticker': ticker, 'ticker_started': ticker_started})
                    except RuntimeError:
                        return
        finally:
            MicrophoneMeter.unsubscribe(wake.set)

    def _pump_video(self, layer):
        last = 0
        while True:
            image, generation, finished = layer.snapshot()
            with self.lock:
                if self.media_layer is not layer or not self.is_running():
                    return
                if finished:
                    self.media_layer = None
                    try:
                        self._send_payload({'effect': 'image', 'remove': True})
                    except RuntimeError:
                        pass
                    return
                if generation != last:
                    try:
                        self._send_payload(self._image_payload(layer, image, transition_start=last == 0))
                    except (RuntimeError, ValueError):
                        self.media_layer = None
                        layer.close()
                        return
                    last = generation
            time.sleep(.1)

    def remove_effect(self, key):
        if key != 'media':
            raise ValueError('Desktop overlay currently supports removing only the media layer')
        self._stop_web_media()
        with self.lock:
            if not self.is_running():
                raise RuntimeError('Desktop overlay is not running')
            media, self.media_layer = self.media_layer, None
            try:
                self.process.stdin.write(b'{"effect":"image","remove":true}\n')
                self.process.stdin.flush()
            except (BrokenPipeError, OSError) as exc:
                raise RuntimeError('Desktop overlay stopped') from exc
        if media and hasattr(media, 'close'):
            media.close()

    def close_effects(self, key):
        if key in ('all', 'media', 'presentation'):
            self._stop_web_media()
        source = None
        if key == 'presentation':
            self._indicator_stop.set()
        with self.lock:
            if not self.is_running():
                raise RuntimeError('Desktop overlay is not running')
            if key in ('all', 'mic') and self._mic_stop:
                self._mic_stop.set()
                self._mic_wake.set()
                self._mic_stop = None
            if key in ('all', 'duck'):
                self.duck_enabled = False
                self.duck_speech_id = None
                source, self.duck_source = self.duck_source, None
            media = None
            if key in ('all', 'media', 'presentation'):
                media, self.media_layer = self.media_layer, None
            if key in ('all', 'overlay', 'presentation'):
                self.process.stdin.write(b'hide\n')
                self.process.stdin.flush()
            if key != 'overlay':
                self._send_payload({'effect': 'close', 'key': key})
        if media and hasattr(media, 'close'):
            media.close()
        if source:
            source.close()

    def _stop_web_media(self):
        with self.lock:
            process, self.web_media = self.web_media, None
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    def show_web_media(self, url, width, height, x, y, transition, autoplay=False):
        from gdo.ui.GDT_CSSLength import GDT_CSSLength
        from gdo.video.WebMedia import validate_url, youtube_video_id
        validate_url(url)
        if transition not in ('fade', 'throw', 'cyclone'):
            raise ValueError('Invalid media transition')
        if not self.is_running():
            raise RuntimeError('Desktop overlay is not running')
        mw, mh, mx, my = self.geometry or (640, 360, 0, 0)
        w = round(GDT_CSSLength.resolve(width, mw))
        h = round(GDT_CSSLength.resolve(height, mh))
        px = mx + round(GDT_CSSLength.resolve(x, mw))
        py = my + round(GDT_CSSLength.resolve(y, mh))
        if not (0 < w <= mw * 4 and 0 < h <= mh * 4):
            raise ValueError('Media size is outside supported bounds')
        self.remove_effect('media')
        script = os.path.join(os.path.dirname(__file__), 'web_media_window.py')
        args = ['/usr/bin/python3', script, url, str(px), str(py), str(w), str(h), transition]
        base_uri = ''
        if youtube_video_id(url):
            from gdo.base.Application import Application
            from urllib.parse import urlsplit
            domain = Application.config('core.domain', '')
            parsed = urlsplit('https://' + domain)
            if parsed.hostname and not parsed.username and not parsed.password and not parsed.path and not parsed.query and not parsed.fragment:
                base_uri = 'https://' + parsed.netloc + '/'
        args.extend((base_uri, '1' if autoplay else '0'))
        with self.lock:
            self.web_media = subprocess.Popen(labeled_command(args, 'dog-web-media', 'desktop-overlay-web-media'),
                                              stdin=subprocess.DEVNULL)

    def status(self):
        if self.is_running():
            visibility = self._visibility
            image, effects = ('pending', 'pending') if visibility is None else (
                'on' if visible else 'off' for visible in visibility)
            result = f'running; static image={image}; live effects={effects}'
            if self.virtual_output:
                result += '; virtual camera ' + self.virtual_output.status()
            return result
        if self.process and self.process.returncode:
            return f'stopped (desktop overlay exited with code {self.process.returncode})'
        return 'stopped'
