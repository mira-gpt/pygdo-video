from gdo.base.Application import Application
from gdo.base.Logger import Logger
from gdo.video.method.finger import finger
from gdo.video.module_video import module_video


class ipc_finger(finger):
    @classmethod
    def gdo_trigger(cls):
        return ''

    def gdo_parameters(self):
        return [field.positional() for field in super().gdo_parameters()]

    def gdo_execute(self):
        if Application.IS_DOG:
            try:
                module_video.instance().connector.finger(
                    self.param_val('path'), self.param_val('color'), self.param_value('width'))
            except (ValueError, RuntimeError, AttributeError, OSError) as exc:
                Logger.warning(f'Video finger IPC failed: {exc}')
        return self.empty()
