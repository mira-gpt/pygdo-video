from gdo.base.Application import Application
from gdo.base.IPC import IPC
from gdo.base.Method import Method
from gdo.core.GDT_Float import GDT_Float
from gdo.core.GDT_String import GDT_String
from gdo.video.DrawingProtocol import finger_lines


class finger(Method):
    def gdo_user_permission(self):
        return 'owner'

    def gdo_parameters(self):
        return [GDT_String('path').ascii().maxlen(512).not_null().positional(),
                GDT_String('color').maxlen(7).initial('#ffcf28').not_null(),
                GDT_Float('width').min(.1).max(10).initial('3').not_null()]

    def gdo_execute(self):
        try:
            path, color, width = self.param_val('path'), self.param_val('color'), self.param_value('width')
            finger_lines(path, color, width)
            args = ('video.ipc_finger', [path, color, str(width)])
            if Application.db().is_in_transaction():
                Application.defer_after_commit(IPC.send_to_dog, *args)
            else:
                IPC.send_to_dog(*args)
        except (ValueError, RuntimeError, OSError) as exc:
            return self.err('video_error', (str(exc),))
        return self.empty() if Application.IS_DOG else self.reply('video_stroke_queued')
