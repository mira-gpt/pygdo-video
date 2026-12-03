from gdo.base.Application import Application
from gdo.base.Logger import Logger
from gdo.base.Method import Method
from gdo.base.ModuleLoader import ModuleLoader
from gdo.audio.PlaybackTasks import PlaybackTasks
from gdo.core.GDT_Enum import GDT_Enum
from gdo.video.DuckAnimations import BASE_DEFAULTS
from gdo.video.DuckSounds import play_hah
from gdo.video.module_video import module_video


class ipc_duckevent(Method):
    @classmethod
    def gdo_trigger(cls):
        return ''

    def gdo_parameters(self):
        return [GDT_Enum('key').choices({key: key.title() for key in BASE_DEFAULTS}).not_null().positional()]

    async def gdo_execute(self):
        if Application.IS_DOG:
            try:
                key = self.param_val('key')
                mira = ModuleLoader.instance().get_module('mira')
                if key == 'lol' and mira and mira.cfg_mira_mood() == 'sad':
                    await mira.save_config_val('mira_mood', 'idle')
                elif key == 'cry' and mira:
                    await mira.save_config_val('mira_mood', 'sad')
                video = module_video.instance()
                if key != 'hah':
                    video.duck_event(key)
                elif video.connector.is_running():
                    # The head motion settles after about 0.85 s. Start the
                    # clip with this event, not from a separate IPC request.
                    video.duck_event(key, duration=0.9)
                    PlaybackTasks.start(play_hah(video.connector))
            except (ValueError, RuntimeError, OSError, AttributeError) as error:
                Logger.warning(f'Duck event failed: {error}')
        return self.empty()
