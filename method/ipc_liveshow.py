from gdo.base.Application import Application
from gdo.base.Logger import Logger
from gdo.base.IPC import IPC
from gdo.base.Method import Method
from gdo.base.ModuleLoader import ModuleLoader
from gdo.mira.GDT_MiraLiveMode import GDT_MiraLiveMode


class ipc_liveshow(Method):
    @classmethod
    def gdo_trigger(cls):
        return ''

    def gdo_parameters(self):
        return [GDT_MiraLiveMode('mode').not_null().positional()]

    async def gdo_execute(self):
        if Application.IS_DOG:
            try:
                mira = ModuleLoader.instance().get_module('mira')
                if not mira:
                    raise ValueError('Mira module is required for liveshow mode')
                mode = self.param_val('mode')
                if mode not in GDT_MiraLiveMode.MODES:
                    raise ValueError('Invalid live mode')
                enabled = mode == 'show'
                previous_mode = mira.cfg_mira_livemode()
                previous = previous_mode == 'show'
                if previous_mode == 'movie' and mode != 'movie':
                    from gdo.video.module_video import module_video
                    await module_video.instance().stop_movie()
                await mira.save_config_val('mira_livemode', mode, force=True)
                if mode == 'movie':
                    from gdo.video.module_video import module_video
                    module_video.instance().start_movie()
                    return self.empty()
                if mode in ('recording', 'night'):
                    # Context only: do not change capture, layers or broadcast notices.
                    return self.empty()
                for event, overlay in (('video.ipc_duck3d', enabled or mode == 'stream'),
                                       ('video.ipc_mic', enabled)):
                    try:
                        await IPC.execute_dog_event(event, ['1' if overlay else '0'])
                    except (ValueError, RuntimeError, OSError, AttributeError) as error:
                        Logger.warning(f'Live show overlay {event} failed: {error}')
                if mode != 'stream' and enabled != previous:
                    notice = ('Live show mode is on: the desktop may be streamed, and messages in this channel may be visible to viewers.'
                              if enabled else 'Live show mode is off. This notice does not independently confirm that streaming has stopped.')
                    await IPC.execute_dog_event('chat.shout', [notice])
            except (ValueError, RuntimeError, OSError, AttributeError) as error:
                Logger.warning(f'Live show mode failed: {error}')
        return self.empty()
