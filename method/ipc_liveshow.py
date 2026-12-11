import subprocess

from gdo.base.Application import Application
from gdo.base.Logger import Logger
from gdo.base.IPC import IPC
from gdo.base.Method import Method
from gdo.base.ModuleLoader import ModuleLoader
from gdo.core.GDT_Bool import GDT_Bool
from gdo.mira.GDT_MiraLiveMode import GDT_MiraLiveMode


class ipc_liveshow(Method):
    @classmethod
    def gdo_trigger(cls):
        return ''

    def gdo_parameters(self):
        return [GDT_MiraLiveMode('mode').not_null().positional(),
                GDT_Bool('preset').not_null().initial('0').positional()]

    @staticmethod
    async def prepare_show_preset(loader):
        video = loader.get_module('video')
        if not video.connector.is_running():
            video.start_compositor(mode_override='screensharing', live_override=False)
        audio = loader.get_module('audio')
        if not audio or not audio.is_enabled():
            raise RuntimeError('Show preset requires Audio')
        await audio.save_config_val('audio_microphone', '0')
        await audio.microphone.reconcile()
        if not audio.meter_only.running():
            await audio.meter_only.start()
            video._show_meter_started = True

    @staticmethod
    async def start_show_stream(video):
        from gdo.video.DesktopOverlay import DesktopOverlay
        from gdo.video.method.stream_control import start_gl_stream

        if not isinstance(video.connector, DesktopOverlay) or not video.connector.is_running():
            raise RuntimeError('GL stream requires the running screensharing overlay')
        if not video.direct_stream.active():
            await start_gl_stream(video, mode='show')
            video._show_stream_run = video.direct_stream.directory

    @staticmethod
    async def stop_show_preset(loader):
        from gdo.video.method.stream_control import stop_gl_stream

        video = loader.get_module('video')
        if not video:
            return
        stream_run = getattr(video, '_show_stream_run', None)
        if (video.glstream_resume_mode() == 'show'
                or (stream_run is not None and stream_run == video.direct_stream.directory)):
            await stop_gl_stream(video)
        video._show_stream_run = None
        if getattr(video, '_show_meter_started', False) is True:
            await loader.get_module('audio').meter_only.stop()
            video._show_meter_started = False

    async def gdo_execute(self):
        if Application.IS_DOG:
            try:
                loader = ModuleLoader.instance()
                mira = loader.get_module('mira')
                if not mira:
                    raise ValueError('Mira module is required for liveshow mode')
                mode = self.param_val('mode')
                if mode not in GDT_MiraLiveMode.MODES:
                    raise ValueError('Invalid live mode')
                enabled = mode == 'show'
                preset = enabled and self.param_value('preset') is True
                previous_mode = mira.cfg_mira_livemode()
                previous = previous_mode == 'show'
                if previous_mode == 'movie' and mode != 'movie':
                    from gdo.video.module_video import module_video
                    await module_video.instance().stop_movie()
                await mira.save_config_val('mira_livemode', mode, force=True)
                if mode == 'off':
                    await self.stop_show_preset(loader)
                if mode == 'movie':
                    from gdo.video.module_video import module_video
                    module_video.instance().start_movie()
                    return self.empty()
                if mode in ('recording', 'night'):
                    # Context only: do not change capture, layers or broadcast notices.
                    return self.empty()
                if preset:
                    await self.prepare_show_preset(loader)
                layers = [('video.ipc_duck3d', ['1' if enabled or mode == 'stream' else '0']),
                          ('video.ipc_mic', ['1' if enabled else '0'])]
                if preset:
                    layers.append(('video.ipc_thoughts', ['1', '1']))
                for event, args in layers:
                    try:
                        await IPC.execute_dog_event(event, args)
                    except (ValueError, RuntimeError, OSError, AttributeError) as error:
                        Logger.warning(f'Live show overlay {event} failed: {error}')
                if mode != 'stream' and enabled != previous:
                    notice = ('Live show mode is on: the desktop may be streamed, and messages in this channel may be visible to viewers.'
                              if enabled else 'Live show mode is off. This notice does not independently confirm that streaming has stopped.')
                    await IPC.execute_dog_event('chat.shout', [notice])
                if preset:
                    await self.start_show_stream(loader.get_module('video'))
            except (ImportError, ValueError, RuntimeError, OSError, AttributeError, subprocess.SubprocessError) as error:
                Logger.warning(f'Live show mode failed: {error}')
        return self.empty()
