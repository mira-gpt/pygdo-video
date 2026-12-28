from __future__ import annotations

import os
import asyncio
import re
import time
import random
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from gdo.base.GDO_Module import GDO_Module
from gdo.base.GDO import GDO
from gdo.base.GDT import GDT
from gdo.base.TranslationPolicy import TranslationErrorMode
from gdo.core.GDT_Bool import GDT_Bool
from gdo.core.GDT_Enum import GDT_Enum
from gdo.core.GDT_Path import GDT_Path
from gdo.core.GDT_Permission import GDT_Permission
from gdo.core.GDT_Secret import GDT_Secret
from gdo.core.GDT_String import GDT_String
from gdo.date.GDT_Duration import GDT_Duration
from gdo.ui.GDT_Link import GDT_Link
from gdo.ui.GDT_Keystroke import GDT_Keystroke, install_shortcut
from gdo.ui.GDT_Width import GDT_Width
from gdo.ui.GDT_Height import GDT_Height
from gdo.video.VideoConnector import VideoConnector
from gdo.video.DesktopOverlay import DesktopOverlay
from gdo.video.Quackback import DEFAULT_SECONDS, MAX_SECONDS
from gdo.core.Connector import Connector
from gdo.core.GDO_Server import GDO_Server
from gdo.video.connector.Video import Video

if TYPE_CHECKING:
    from gdo.ui.GDT_Page import GDT_Page


class module_video(GDO_Module):
    gdo_compact_text_help = True
    connector = VideoConnector()

    def glstream_resume_mode(self):
        from gdo.base.GDO_ModuleVal import GDO_ModuleVal
        state = GDO_ModuleVal.table().get_by_vals({
            'mv_module': self.get_id(), 'mv_key': 'glstream_resume_mode',
        })
        return state.gdo_val('mv_val') if state else 'off'

    def remember_glstream(self, mode):
        from gdo.base.GDO_ModuleVal import GDO_ModuleVal
        GDO_ModuleVal.blank({
            'mv_module': self.get_id(), 'mv_key': 'glstream_resume_mode', 'mv_val': mode,
        }).soft_replace()

    def gdo_friendencies(self) -> list:
        return ['audio', 'translate']

    def gdo_classes(self) -> list[type[GDO]]:
        return []

    async def gdo_install(self):
        if not GDO_Server.get_by_connector('video'):
            GDO_Server.blank({'serv_name': 'Video', 'serv_connector': 'video'}).insert()

        from gdo.base.Application import Application
        from gdo.base.GDO_ModuleVal import GDO_ModuleVal
        if not Application.IS_HTTP and not Application.is_unit_test():
            import subprocess
            from gdo.base.Logger import Logger
            try:
                configured = await asyncio.to_thread(install_shortcut, Application.file_path('bin/pygdo.py'),
                                                     'QUACKBACK', self.get_config_val('video_quackback_key'))
                if not configured:
                    Logger.warning('Quackback shortcut already occupied')
            except (OSError, ValueError, subprocess.SubprocessError):
                Logger.warning('Quackback shortcut unavailable')
        if Application.domain().lower().startswith('mogwai'):
            key = 'video_show_various_folder'
            saved = GDO_ModuleVal.table().get_by_vals({'mv_module': self.get_id(), 'mv_key': key})
            if saved is None:
                await self.save_config_val(key, '1')

    def gdo_module_config(self) -> list[GDT]:
        return [
            GDT_Enum('video_mode').choices({
                'off': 'off',
                'virtualwebcam': 'virtualwebcam',
                'screensharing': 'screensharing',
            }).not_null().initial('off').tooltip('tt_video_mode'),
            GDT_Enum('video_monitor').choices({'1': '1', '2': '2'}).not_null().initial('2').tooltip('tt_video_monitor'),
            GDT_String('video_desktop_url').maxlen(2048).tooltip('tt_video_desktop_url'),
            GDT_String('video_bg_image_url').maxlen(2048).initial(
                os.path.join(os.path.dirname(__file__), 'img', 'itmb-logo.png')).tooltip('tt_video_bg_image_url'),
            GDT_String('video_overlay_image_url').maxlen(2048).initial(
                os.path.join(os.path.dirname(__file__), 'img', 'itmb-logo.png')).tooltip('tt_video_overlay_image_url'),
            GDT_String('video_file_url').maxlen(2048).tooltip('tt_video_file_url'),
            GDT_String('video_webcam_url').maxlen(2048).tooltip('tt_video_webcam_url'),
            GDT_Bool('video_duck_overlay').not_null().initial('0').tooltip('tt_video_duck_overlay'),
            GDT_Bool('video_mic_overlay').not_null().initial('0').tooltip('tt_video_mic_overlay'),
            GDT_Bool('video_duck3d_overlay').not_null().initial('0').tooltip('tt_video_duck3d_overlay'),
            GDT_String('video_duck3d_pythonpath').maxlen(512).tooltip('tt_video_duck3d_pythonpath'),
            GDT_String('video_output_device').not_null().initial('/dev/video2').maxlen(255).tooltip('tt_video_output_device'),
            GDT_Bool('video_output_preview').not_null().initial('0').tooltip('tt_video_output_preview'),
            GDT_Bool('video_record_vaapi').not_null().initial('1').tooltip('tt_video_record_vaapi'),
            GDT_Width('video_preview_w').not_null().initial('320').min(1).max(8192).tooltip('tt_video_preview_w'),
            GDT_Height('video_preview_h').not_null().initial('180').min(1).max(8192).tooltip('tt_video_preview_h'),
            GDT_Bool('video_live').not_null().initial('0').tooltip('tt_video_live'),
            GDT_Bool('video_webrtc').not_null().initial('0').tooltip('tt_video_webrtc'),
            GDT_Bool('video_stream_sidebar').not_null().initial('0').tooltip('tt_video_stream_sidebar'),
            GDT_Duration('video_live_buffer').not_null().units(2, with_millis=True).min(1).max(5)
            .initial('1s 500ms').tooltip('tt_video_live_buffer'),
            GDT_Keystroke('video_quackback_key').initial('XF86Calculator').tooltip('tt_video_quackback_key'),
            GDT_Duration('video_quackback_duration').not_null().min(0).max(MAX_SECONDS)
            .initial(f'{DEFAULT_SECONDS}s').tooltip('tt_video_quackback_duration'),
            GDT_Path('video_quackback_folder').not_null().maxlen(2048).initial('quackback')
            .tooltip('tt_video_quackback_folder'),
            GDT_Bool('video_show_ws_chat').not_null().initial('0').tooltip('tt_video_show_ws_chat'),
            GDT_Bool('video_show_various_folder').not_null().initial('0').tooltip('tt_video_show_various_folder'),
            GDT_Bool('live_stream_needs_auth').not_null().initial('0').tooltip('tt_live_stream_needs_auth'),
            GDT_Permission('live_stream_watch_permission').tooltip('tt_live_stream_watch_permission'),
            GDT_Secret('video_gdo_stream_key').tooltip('tt_video_gdo_stream_key'),
            GDT_Duration('video_timer_frequency').not_null().min(10).initial('5m').tooltip('tt_video_timer_frequency'),
            GDT_Path('video_commentary_log').maxlen(2048).tooltip('tt_video_commentary_log'),
            GDT_Path('video_temp_folder').existing_dir().initial('~/').tooltip('tt_video_temp_folder'),
            GDT_Bool('video_thoughts_overlay').not_null().initial('0').tooltip('tt_video_thoughts_overlay'),
            GDT_Bool('video_thoughts_audio').not_null().initial('0').tooltip('tt_video_thoughts_audio'),
            GDT_Bool('video_thoughts_translate').not_null().initial('0').tooltip('tt_video_thoughts_translate'),
            GDT_Enum('video_thoughts_on_error').choices({mode.value: mode.value for mode in TranslationErrorMode})
            .not_null().initial('keep').tooltip('tt_video_thoughts_on_error'),
            GDT_Bool('video_ticker_translate').not_null().initial('0').tooltip('tt_video_ticker_translate'),
        ]

    def temp_media_dir(self, kind: Literal['image', 'video']) -> Path:
        from gdo.base.Application import Application
        root = Path(Application.file_path(os.path.expanduser(self.get_config_val('video_temp_folder') or '~/')))
        directory = root / kind
        directory.mkdir(mode=0o700, exist_ok=True)
        return directory

    def quackback_dir(self) -> Path:
        folder = Path(os.path.expanduser(self.get_config_val('video_quackback_folder') or 'quackback'))
        if folder.is_absolute():
            return folder
        if '..' in folder.parts:
            raise ValueError('Relative Quackback folders must stay within the video directory')
        return self.temp_media_dir('video') / folder

    def gdo_user_config(self) -> list[GDT]:
        return []

    def gdo_user_settings(self) -> list[GDT]:
        return []

    def gdo_init_gdts(self):
        Connector.register(Video, is_text=False)

    def gdo_init(self):
        from gdo.video.YouTubeSender import YouTubeSender
        from gdo.video.VideoTimer import VideoTimer
        from gdo.video.Recording import Recording
        from gdo.video.DirectStream import DirectStream
        from gdo.video.StreamPresence import StreamPresence
        from gdo.base.Application import Application
        self.youtube_sender = YouTubeSender()
        self.video_timer = VideoTimer()
        self.recorder = Recording()
        self.direct_stream = DirectStream(Application.files_path('secret_video_stream'), Application.config('core.web_root') or '/')
        self.glstream_lock = asyncio.Lock()
        self.stream_presence = StreamPresence(Application.EVENTS.publish)

    def gdo_hotkeys(self):
        return ('QUACKBACK',) if self.get_config_val('video_quackback_key') else ()

    async def on_quackback_key(self, key):
        from gdo.base.Application import Application
        if key != 'QUACKBACK' or not Application.IS_DOG or not self.gdo_hotkeys():
            return
        from gdo.base.Logger import Logger
        from gdo.video.method.quackback import export_replay
        result, _ = await export_replay(self)
        if result != 'video_quackback_saved':
            Logger.warning(f'Quackback: {result}')

    def gdo_subscribe_events(self):
        from gdo.base.Application import Application
        Application.EVENTS.subscribe('key_down', self.on_quackback_key)
        self.subscribe('web_heartbeat', self.on_web_heartbeat)
        Application.EVENTS.add_timer_async(1, self.video_timer_tick, Application.EVENTS.FOREVER)
        Application.EVENTS.add_timer_async(2, self.commentary_tick, Application.EVENTS.FOREVER)
        Application.EVENTS.add_timer_async(.25, self.thought_speech_tick, Application.EVENTS.FOREVER)
        Application.EVENTS.add_timer_async(.25, self.ticker_translation_tick, Application.EVENTS.FOREVER)
        Application.EVENTS.add_timer_async(5, self.stream_presence_tick, Application.EVENTS.FOREVER)
        Application.EVENTS.add_timer_async(3, self.codex_activity_tick, Application.EVENTS.FOREVER)
        Application.EVENTS.subscribe('audio_speech_start', self.on_speech_start)
        Application.EVENTS.subscribe('audio_speech_end', self.on_speech_end)
        Application.EVENTS.subscribe('audio_speech_envelope', self.on_speech_envelope)
        Application.EVENTS.subscribe('audio_speech_flush', self.on_speech_flush)
        Application.EVENTS.subscribe('mira_current_song_changed', self.on_current_song_changed)
        Application.EVENTS.subscribe('module_mira_mira_mood_changed', self.on_mira_mood_changed)
        Application.EVENTS.subscribe('module_mira_mira_livemode_changed', self.on_mira_livemode_changed)
        Application.EVENTS.subscribe('module_mira_agent_name_changed', self.on_indicator_name_changed)
        Application.EVENTS.subscribe('module_mira_mira_show_host_changed', self.on_indicator_name_changed)
        Application.EVENTS.subscribe('module_mira_mira_show_title_changed', self.on_indicator_name_changed)
        Application.EVENTS.subscribe('module_audio_audio_microphone_language_changed', self.on_mic_language_changed)
        Application.EVENTS.subscribe('module_audio_audio_speech_volume_changed', self.on_speech_volume_changed)
        Application.EVENTS.subscribe('user_joined_channel_live', self.on_live_join_welcome)

    async def video_timer_tick(self):
        from datetime import datetime
        from gdo.base.Application import Application
        from gdo.video.MicTicker import MicTicker
        if Application.IS_DOG:
            message = self.video_timer.tick(datetime.now().astimezone(), time.monotonic(),
                                            self.get_config_value('video_timer_frequency'))
            if message:
                MicTicker.enqueue(message)

    async def stream_presence_tick(self):
        from gdo.base.Application import Application
        if Application.IS_DOG:
            await self.stream_presence.expire(all_viewers=not self.direct_stream.active())
            self.stream_presence.publish_count()

    async def codex_activity_tick(self):
        from gdo.base.Application import Application
        from gdo.video.CodexActivity import CodexActivity
        if Application.IS_DOG:
            path = self.get_config_val('video_commentary_log') or ''
            if path and not os.path.isabs(path):
                path = Application.file_path(path)
            CodexActivity.poll(path)

    async def on_current_song_changed(self, artist, title):
        from gdo.base.ModuleLoader import ModuleLoader
        from gdo.base.Trans import Trans
        audio = ModuleLoader.instance().get_module('audio')
        worker = getattr(self, '_commentary_follower', None)
        if (audio and audio.is_enabled() and audio.get_config_value('audio_announce_songs')
                and self.get_config_value('video_thoughts_overlay')
                and self.get_config_value('video_thoughts_audio') and worker):
            language = audio.get_config_val('audio_microphone_language') or 'en'
            worker.announce(Trans.tiso2(language, 'mira_current_song_playing', (artist, title)), language)

    async def on_mic_language_changed(self, module, field):
        connector = getattr(self, 'connector', None)
        if connector and hasattr(connector, 'set_mic_language'):
            connector.set_mic_language(field.get_val())

    @staticmethod
    def current_mic_language():
        from gdo.base.ModuleLoader import ModuleLoader
        audio = ModuleLoader.instance().get_module('audio')
        return (audio.get_config_val('audio_microphone_language') or '') if audio and audio.is_enabled() else ''

    async def on_speech_volume_changed(self, module, field):
        connector = getattr(self, 'connector', None)
        if connector and hasattr(connector, 'set_speech_volume'):
            connector.set_speech_volume(field.get_val())

    @staticmethod
    def current_speech_volume():
        from gdo.base.ModuleLoader import ModuleLoader
        audio = ModuleLoader.instance().get_module('audio')
        return audio.get_config_val('audio_speech_volume') if audio and audio.is_enabled() else None

    async def commentary_tick(self):
        from gdo.base.Application import Application
        from gdo.base.ModuleLoader import ModuleLoader
        from gdo.core.method.launch import launch
        try:
            with open(launch.lock_path(), 'r', encoding='ascii') as lock:
                is_this_dog = int(lock.read().strip()) == os.getpid()
        except (OSError, ValueError):
            is_this_dog = False
        if not Application.IS_DOG or not is_this_dog:
            return
        path = self.get_config_val('video_commentary_log') or ''
        if path and not os.path.isabs(path):
            path = Application.file_path(path)
        mira = ModuleLoader.instance().get_module('mira')
        mode = mira.get_config_val('mira_livemode') if mira else None
        worker = getattr(self, '_commentary_follower', None)
        if worker and (worker.path != path or not worker.is_alive()):
            self.cancel_thought_prefetch()
            worker.stop()
            worker.join(timeout=1)
            self._commentary_follower = worker = None
        if path and not worker:
            from gdo.video.CommentaryFollower import CommentaryFollower
            self._commentary_follower = worker = CommentaryFollower(path, mode)
            new_worker = True
        else:
            new_worker = False
        if worker:
            worker.set_mode(mode)
            worker.show_listener = (getattr(mira, 'show_listener', None)
                                    if mode == 'show' and self.get_config_value('video_thoughts_overlay') else None)
            audio = ModuleLoader.instance().get_module('audio')
            enabled = bool(audio and audio.is_enabled() and
                           (mode == 'stream' or (self.get_config_value('video_thoughts_overlay') and
                                                 self.get_config_value('video_thoughts_audio'))))
            language = audio.get_config_val('audio_microphone_language') if enabled else None
            if enabled:
                from gdo.audio.language import VOICES
                enabled = language in VOICES
            from gdo.base.Trans import Trans
            url_phrase = Trans.tiso2(language or 'en', 'mira_audio_some_url') if enabled else 'a link'
            smile_phrase = Trans.tiso2(language or 'en', 'mira_audio_emoji_smile') if enabled else 'smile'
            worker.set_audio(enabled, url_phrase, smile_phrase, language or 'en')
            translate_enabled = bool(self.get_config_value('video_thoughts_translate'))
            base = mira.get_config_val('mira_ticker_baselang') if mira else 'en'
            worker.set_translation(translate_enabled, base or 'en', self.current_mic_language() or 'en')
            if new_worker:
                worker.start()
            from gdo.video.CommentaryFollower import LIVE_MODES
            previous_language = getattr(self, '_thought_audio_language', None)
            if previous_language and previous_language != language:
                self.cancel_thought_prefetch()
            self._thought_audio_language = language if enabled else None
            if enabled and mode in LIVE_MODES:
                self.queue_thought_speech(worker, language)
            else:
                self.cancel_thought_prefetch()

    async def thought_speech_tick(self):
        from gdo.video.CommentaryFollower import LIVE_MODES
        worker = getattr(self, '_commentary_follower', None)
        language = getattr(self, '_thought_audio_language', None)
        if worker and worker.audio_enabled and worker.mode in LIVE_MODES and language:
            self.queue_thought_speech(worker, language)
        task = getattr(self, '_thought_translate_task', None)
        if worker and (not task or task.done()):
            if pending := worker.next_translation():
                self._thought_translate_task = asyncio.create_task(self.translate_thought(worker, *pending))
                self._thought_translate_task.add_done_callback(self.thought_translation_done)

    @staticmethod
    def thought_translation_done(task):
        from gdo.base.Logger import Logger
        if not task.cancelled() and (error := task.exception()):
            Logger.warning(f'Thought translation task stopped ({type(error).__name__}).')

    async def ticker_translation_tick(self):
        from gdo.base.Application import Application
        from gdo.base.ModuleLoader import ModuleLoader
        from gdo.video.MicTicker import MicTicker
        if not Application.IS_DOG:
            return
        target = key = None
        if self.get_config_value('video_ticker_translate'):
            loader = ModuleLoader.instance()
            translate = loader.get_module('translate')
            mira = loader.get_module('mira')
            if translate and translate.is_enabled() and mira and mira.is_enabled():
                key = translate.cfg_google_api_key()
                if key:
                    target = mira.get_config_val('mira_ticker_baselang') or 'en'
        MicTicker.set_translation_target(target)
        task = getattr(self, '_ticker_translate_task', None)
        if target and (not task or task.done()) and (batch := MicTicker.translation_batch()):
            self._ticker_translate_task = asyncio.create_task(self.translate_ticker_batch(*batch, key))

    @staticmethod
    async def translate_ticker_batch(generation, target, originals, api_key):
        from gdo.base.Logger import Logger
        from gdo.translate.GTranslate import GTranslate, GTranslateError
        from gdo.video.MicTicker import MicTicker
        try:
            translated = [item.text for item in await GTranslate.translate_many(originals, target=target, api_key=api_key)]
        except GTranslateError:
            Logger.warning('Ticker translation failed; displaying original text.')
            translated = originals
        MicTicker.finish_translation(generation, originals, translated)

    async def translate_thought(self, worker, originals, config, generation):
        ticker, spoken, ticker_source, speech_source = originals
        ticker_language, speech_language = config
        visible_job = (ticker, ticker_source, ticker_language) if worker.mode != 'stream' else None
        speech_job = (spoken, speech_source, speech_language) if worker.audio_enabled else None
        jobs = tuple(dict.fromkeys(job for job in (visible_job, speech_job) if job))
        results = dict(zip(jobs, await asyncio.gather(*(self.translate_thought_text(*job) for job in jobs)), strict=True))
        worker.publish_translation(results.get(visible_job), results.get(speech_job), generation)

    async def translate_thought_text(self, original, source, target):
        from gdo.base.Logger import Logger
        from gdo.base.ModuleLoader import ModuleLoader
        if source == target:
            return original
        on_error = TranslationErrorMode(self.get_config_val('video_thoughts_on_error') or 'keep')
        module = ModuleLoader.instance().get_module('translate')
        if not module or not module.is_enabled():
            error = RuntimeError('Thought translation is unavailable.')
            Logger.warning(f'{error} Fallback: {on_error.value}.')
            return on_error.fallback(original, error)
        from gdo.translate.GTranslate import GTranslate, GTranslateError
        try:
            translated = (await GTranslate.translate(original, source=source, target=target,
                                                    api_key=module.cfg_google_api_key())).text
            if not translated.strip():
                raise GTranslateError('Empty translation')
            return translated
        except GTranslateError as error:
            Logger.warning(f'{error} Thoughts fallback: {on_error.value}.')
            return on_error.fallback(original, error)

    async def translate_movie_caption(self, text, source):
        from gdo.base.ModuleLoader import ModuleLoader
        if not self.get_config_value('video_thoughts_translate'):
            return text
        mira = ModuleLoader.instance().get_module('mira')
        target = (mira.get_config_val('mira_ticker_baselang') if mira else None) or 'en'
        return await self.translate_thought_text(text, source, target)

    def cancel_thought_prefetch(self):
        tasks = [task for task in getattr(self, '_thought_speech_tasks', []) if not task.done()]
        for task in tasks:
            task.cancel()
        self._thought_speech_tasks = []

    async def on_speech_flush(self):
        if worker := getattr(self, '_commentary_follower', None):
            worker.flush_speech()
        task = getattr(self, '_thought_translate_task', None)
        if task and not task.done():
            task.cancel()

    def queue_thought_speech(self, worker, language):
        from gdo.audio.PlaybackTasks import PlaybackTasks
        from gdo.audio.SpeechPlayback import SpeechPlayback
        from gdo.audio.method.ipc_say import ipc_say
        tasks = [task for task in getattr(self, '_thought_speech_tasks', []) if not task.done()]
        self._thought_speech_tasks = tasks
        if len(tasks) >= 2 or any(not task.done() and task not in tasks for task in PlaybackTasks.tasks):
            return
        if tasks and not SpeechPlayback.is_playing():
            return
        if text := worker.next_speech():
            previous = tasks[-1] if tasks else None
            speech = ipc_say().input('text', text).input('lang', language)
            tasks.append(PlaybackTasks.start(speech.play_prefetched(previous), speech=True))

    async def on_live_join_welcome(self, user, channel):
        """Greet actual joins only during a live show, with a global cooldown."""
        from gdo.base.ModuleLoader import ModuleLoader
        from gdo.core.GDT_UserType import GDT_UserType
        mira = ModuleLoader.instance().get_module('mira')
        if not mira or mira.cfg_mira_livemode() != 'show':
            return
        if any(user.is_type(kind) for kind in (GDT_UserType.BOT, GDT_UserType.CHAPPY,
                                                GDT_UserType.SYSTEM, GDT_UserType.DEVICE)):
            return
        from gdo.video.method.welcome import welcome
        if not welcome().env_channel(channel).get_config_channel_value('video_welcome_enabled'):
            return
        language = channel.get_lang_iso()
        if language not in ('de', 'en'):
            return  # Do not misrepresent the spoken language.
        now = time.monotonic()
        if now - getattr(self, '_last_auto_welcome', 0) < 8:
            return
        name = user.get_displayname() or user.get_name()
        name = re.sub(r'[\x00-\x1f\x7f]', ' ', name or '').strip()[:60]
        if not name:
            return
        self._last_auto_welcome = now
        from gdo.audio.PlaybackTasks import PlaybackTasks
        PlaybackTasks.start(self.play_welcome(name, language), speech=True)

    async def play_welcome(self, nickname, language):
        from gdo.audio.method.ipc_say import ipc_say
        from gdo.base.Logger import Logger
        from gdo.base.Trans import tiso
        try:
            if language not in ('de', 'en'):
                raise ValueError('No supported welcome voice for this channel language')
            nickname = re.sub(r'[\x00-\x1f\x7f]', ' ', nickname or '').strip()[:60]
            if not nickname:
                raise ValueError('Nickname is empty')
            text = tiso(language, f'video_welcome_{random.randint(1, 3)}', (nickname,))
            self.duck_event('hello')
            await ipc_say().input('text', text).input('lang', language).play()
        except (ImportError, ValueError, RuntimeError, OSError, AttributeError) as error:
            Logger.warning(f'Duck welcome failed: {error}')

    async def on_mira_livemode_changed(self, module, field):
        mode = field.get_val()
        if mode != 'movie':
            await self.stop_movie()
        from gdo.video.CommentaryFollower import LIVE_MODES
        if mode not in LIVE_MODES:
            self.cancel_thought_prefetch()
        if worker := getattr(self, '_commentary_follower', None):
            if (worker.mode == 'stream') != (mode == 'stream'):
                self.cancel_thought_prefetch()
            worker.set_mode(mode)
        if mode == 'stream':
            if self.youtube_sender.status() == 'running':
                await asyncio.to_thread(self.youtube_sender.stop)
            if isinstance(self.connector, DesktopOverlay):
                virtual, self.connector.virtual_output = self.connector.virtual_output, None
                if virtual:
                    await asyncio.to_thread(virtual.stop)
            elif isinstance(self.connector, VideoConnector) and self.connector.is_running():
                await asyncio.to_thread(self.connector.stop)
        # Neither the quiet stream nor night needs a public overlay label.
        if mode in ('night', 'stream'):
            mode = 'off'
        self.connector.liveshow(mode == 'show')
        self.connector.live_indicator(mode, self.indicator_name(mode), self.show_title(mode))

    async def stop_movie(self):
        if task := getattr(self, '_movie_task', None):
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            self._movie_task = None
            from gdo.video.CommentaryTicker import CommentaryTicker
            CommentaryTicker.clear()

    def start_movie(self):
        from gdo.base.ModuleLoader import ModuleLoader
        from gdo.video.MovieMode import run_movie
        if (task := getattr(self, '_movie_task', None)) and not task.done():
            return
        audio = ModuleLoader.instance().get_module('audio')
        if not audio or not audio.is_enabled():
            raise RuntimeError('Movie mode requires Audio')
        from gdo.video.CommentaryTicker import CommentaryTicker
        CommentaryTicker.clear()
        self._movie_task = asyncio.create_task(run_movie(
            audio.get_config_val('audio_microphone_session_user'),
            self.current_mic_language() or 'de', self.translate_movie_caption))
        def finished(task):
            if not task.cancelled() and (error := task.exception()):
                from gdo.base.Logger import Logger
                Logger.warning(f'Movie mode stopped: {error}')
        self._movie_task.add_done_callback(finished)

    async def on_indicator_name_changed(self, module, field):
        self.sync_liveshow()

    @staticmethod
    def indicator_name(mode):
        from gdo.base.ModuleLoader import ModuleLoader
        try:
            loader = ModuleLoader.instance()
        except AttributeError:
            return None
        mira = loader.get_module('mira')
        host = mira.get_config_value('mira_show_host') if mira else None
        name = host.get_name() if host else None
        if not isinstance(name, str):
            return None
        return ''.join(c for c in name if c.isprintable())[:64].strip() or None

    @staticmethod
    def show_title(mode):
        from gdo.base.ModuleLoader import ModuleLoader
        try:
            mira = ModuleLoader.instance().get_module('mira')
            return mira.get_config_val('mira_show_title') if mira and mode == 'show' else None
        except AttributeError:
            return None

    def sync_liveshow(self):
        from gdo.base.ModuleLoader import ModuleLoader
        try:
            mira = ModuleLoader.instance().get_module('mira')
        except AttributeError:
            mira = None
        mode = mira.cfg_mira_livemode() if mira else 'off'
        if mode in ('night', 'stream'):
            mode = 'off'
        self.connector.liveshow(mode == 'show')
        self.connector.live_indicator(mode, self.indicator_name(mode), self.show_title(mode))

    def restore_overlays(self):
        from gdo.base.Logger import Logger
        stream_only = self.is_stream_only()
        try:
            if not stream_only and self.get_config_value('video_thoughts_overlay'):
                self.connector.thoughts(True)
        except (ValueError, RuntimeError, OSError, AttributeError) as error:
            Logger.warning(f'Restoring commentary overlay failed: {error}')
        try:
            if not stream_only and self.get_config_value('video_mic_overlay'):
                self.connector.microphone_meter(True)
        except (ValueError, RuntimeError, OSError, AttributeError) as error:
            Logger.warning(f'Restoring microphone overlay failed: {error}')
        try:
            if stream_only or self.get_config_value('video_duck3d_overlay'):
                self.connector.duck3d(True)
                from gdo.base.ModuleLoader import ModuleLoader
                mira = ModuleLoader.instance().get_module('mira')
                if mira:
                    self.connector.duck_animation(mira.cfg_mira_mood())
        except (ValueError, RuntimeError, OSError, AttributeError) as error:
            Logger.warning(f'Restoring 3D duck overlay failed: {error}')

    async def on_mira_mood_changed(self, module, field):
        task = getattr(self, '_duck_event_task', None)
        if task and not task.done():
            return  # The new base mood is used once the temporary event ends.
        try:
            self.connector.duck_animation(field.get_val())
        except (AttributeError, RuntimeError, ValueError, OSError):
            pass  # A mood change must not start a video source.

    def duck_event(self, key, duration=4.0):
        """Immediately replace an event; restore the latest base mood at its end."""
        connector = self.connector
        connector.duck_animation(key)
        previous = getattr(self, '_duck_event_task', None)
        if previous and not previous.done():
            previous.cancel()
        self._duck_event_task = asyncio.create_task(self._finish_duck_event(connector, duration))
        return self._duck_event_task

    def finish_duck_event(self, task):
        if task is not getattr(self, '_duck_event_task', None):
            return
        task.cancel()
        self._duck_event_task = None
        from gdo.base.ModuleLoader import ModuleLoader
        mira = ModuleLoader.instance().get_module('mira')
        self.connector.duck_animation(mira.cfg_mira_mood() if mira else 'idle')

    async def _finish_duck_event(self, connector, duration):
        from gdo.base.ModuleLoader import ModuleLoader
        from gdo.base.Logger import Logger
        try:
            if duration is None:
                await asyncio.Future()
            else:
                await asyncio.sleep(duration)
            if self.connector is connector:
                mira = ModuleLoader.instance().get_module('mira')
                connector.duck_animation(mira.cfg_mira_mood() if mira else 'idle')
        except (AttributeError, RuntimeError, ValueError, OSError) as error:
            Logger.warning(f'Duck event restore failed: {error}')
        finally:
            if getattr(self, '_duck_event_task', None) is asyncio.current_task():
                self._duck_event_task = None

    async def on_speech_envelope(self, speech_id, levels, step_ms):
        try:
            self.connector.speech_envelope(speech_id, levels, step_ms)
        except (AttributeError, RuntimeError, ValueError, OSError):
            pass

    async def on_speech_start(self, speech_id, text):
        try:
            self.connector.speech_start(speech_id, text)
        except (AttributeError, RuntimeError, ValueError, OSError):
            pass  # Video is optional; speech must continue.

    async def on_speech_end(self, speech_id):
        try:
            self.connector.speech_end(speech_id)
        except (AttributeError, RuntimeError, ValueError, OSError):
            pass

    def monitor_geometry(self):
        from gdo.video.Monitor import monitor_geometry
        return monitor_geometry(self.get_config_val('video_desktop_url') or os.environ.get('DISPLAY'),
                                self.get_config_val('video_monitor') or '2')

    @staticmethod
    def is_stream_only():
        from gdo.base.ModuleLoader import ModuleLoader
        try:
            mira = ModuleLoader.instance().get_module('mira')
            return bool(mira and mira.cfg_mira_livemode() == 'stream')
        except AttributeError:
            return False

    def start_compositor(self, mode_override=None, live_override=None):
        mode = mode_override if mode_override is not None else self.get_config_value('video_mode')
        live = live_override if live_override is not None else self.get_config_value('video_live')
        if self.connector.is_running():
            raise RuntimeError('Video worker is already running; stop it before switching modes')
        if mode == 'off':
            raise ValueError('Video mode is off')
        if self.is_stream_only():
            if mode != 'screensharing':
                raise ValueError('Direct stream mode requires screensharing without a virtual camera')
            live = False
        if mode == 'screensharing':
            worker = DesktopOverlay(screensharing=True, geometry=self.monitor_geometry())
            worker.set_mic_language(self.current_mic_language())
            worker.set_speech_volume(self.current_speech_volume())
            worker.recording_active = lambda: bool(getattr(self, 'recorder', None) and self.recorder.active())
            worker.duck3d_pythonpath = self.get_config_val('video_duck3d_pythonpath')
            worker.start(self.get_config_val('video_overlay_image_url'))
            try:
                if (live in (True, 1, '1') and
                        VideoConnector.virtual_camera_allowed()):
                    worker.start_virtual_output(self.get_config_val('video_desktop_url'),
                                                self.get_config_val('video_output_device'))
            except Exception:
                worker.stop()
                raise
            self.connector = worker
            self.sync_liveshow()
            self.restore_overlays()
            return
        if mode != 'virtualwebcam':
            raise ValueError('Unknown video mode')
        if (self.get_config_val('video_file_url') or self.get_config_val('video_webcam_url')
                or self.get_config_value('video_duck_overlay')):
            raise ValueError('Video file, webcam and duck layers are not implemented yet')
        worker = VideoConnector()
        worker.set_mic_language(self.current_mic_language())
        worker.set_speech_volume(self.current_speech_volume())
        if self.get_config_val('video_desktop_url'):
            worker.geometry = self.monitor_geometry()
        worker.recording_active = lambda: bool(getattr(self, 'recorder', None) and self.recorder.active())
        worker.duck3d_pythonpath = self.get_config_val('video_duck3d_pythonpath')
        worker.start(
            self.get_config_val('video_desktop_url'), self.get_config_val('video_bg_image_url'),
            self.get_config_value('video_output_preview'),
            live and VideoConnector.virtual_camera_allowed(),
            self.get_config_val('video_output_device'), self.get_config_value('video_preview_w'),
            self.get_config_value('video_preview_h'))
        self.connector = worker
        self.sync_liveshow()
        self.restore_overlays()

    def gdo_load_scripts(self, page: 'GDT_Page'):
        self.add_js('js/pygdo-video.js')
        self.add_css('css/pygdo-video.css')

    async def on_web_heartbeat(self, user, topics, data):
        if 'gls' in topics and self.get_config_value('video_stream_sidebar'):
            from gdo.video.method.stream_status import stream_snapshot
            data['gls'] = stream_snapshot()

    def gdo_init_sidebar(self, page: 'GDT_Page'):
        from gdo.base.Application import Application
        user = Application.get_current_user()
        if user and user.is_authenticated() and user.has_permission('owner'):
            page._right_bar.add_field(
                GDT_Link().href(self.href('studio')).text('mt_video_studio').icon('settings'))
        if self.get_config_value('video_show_various_folder'):
            page._left_bar.add_field(GDT_Link().href(self.href('archive')).text('mt_video_archive').icon('tv'))
        if self.get_config_value('video_stream_sidebar'):
            from gdo.video.StreamPresence import StreamPresence
            viewers = StreamPresence.viewer_count()
            count = f'<span data-video-stream-viewers>{viewers if viewers is not None else "?"}</span>'
            page._left_bar.add_field(
                GDT_Link().href(self.href('stream')).text('link_video_stream_viewers', (count,)).icon('tv')
                .attr('data-video-stream-status', '1'))
