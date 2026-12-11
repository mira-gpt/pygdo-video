"""Dog lifecycle adapter for the local video compositor."""

import asyncio
import subprocess

from gdo.base.Logger import Logger
from gdo.base.Exceptions import GDODBException
from gdo.core.Connector import Connector


class Video(Connector):
    @classmethod
    def gdo_launch_level(cls) -> int:
        return 3

    async def gdo_connect(self):
        from gdo.base.ModuleLoader import ModuleLoader
        from gdo.video.method.stream_control import start_gl_stream
        from gdo.video.module_video import module_video
        module = module_video.instance()
        mode = module.get_config_value('video_mode')
        try:
            resume = module.glstream_resume_mode()
        except GDODBException:
            Logger.warning('Could not read the previous GLStream state; leaving the stream off.')
            resume = 'off'
        show = False
        if resume == 'show':
            mira = ModuleLoader.instance().get_module('mira')
            show = bool(mira and mira.cfg_mira_livemode() == 'show')
        # A show preset can run its own screensharing overlay while normal
        # video mode is off. Don't override an explicit virtual webcam mode.
        if mode == 'off' and not show:
            self._connected = True
            return True
        try:
            if mode == 'off':
                module.start_compositor(mode_override='screensharing', live_override=False)
            else:
                module.start_compositor()
            await asyncio.sleep(0.5)
            if not module.connector.is_running():
                raise RuntimeError(module.connector.status())
        except (ValueError, OSError, RuntimeError) as exc:
            Logger.warning(f'Video connector could not start: {exc}')
            self._connected = False
            return False
        if (mode == 'screensharing' and (resume == 'manual' or show)) or (mode == 'off' and show):
            try:
                if not module.direct_stream.active():
                    resumed = await start_gl_stream(module, mode=resume, restoring=True)
                    if resumed and show:
                        module._show_stream_run = module.direct_stream.directory
            except (GDODBException, ImportError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                Logger.warning(f'GLStream could not resume: {error}')
        self._connected = True
        return True

    async def gdo_disconnect(self, quit_message):
        from gdo.video.method.stream_control import stop_gl_stream
        from gdo.video.module_video import module_video
        module = module_video.instance()
        try:
            if module.direct_stream.active():
                await stop_gl_stream(module, remember=False)
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            Logger.warning(f'GLStream could not stop cleanly: {error}')
        try:
            await asyncio.to_thread(module.recorder.stop)
        except (OSError, RuntimeError) as error:
            Logger.warning(f'Video recording could not be finalized: {error}')
            if module.recorder.active():
                return
        await asyncio.to_thread(module.connector.stop)
