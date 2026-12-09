from gdo.base.Application import Application
from gdo.base.Method import Method
from gdo.core.GDT_Enum import GDT_Enum
from gdo.core.GDT_Int import GDT_Int
from gdo.core.GDT_String import GDT_String
from gdo.video.module_video import module_video


class ipc_stream_presence(Method):
    @classmethod
    def gdo_trigger(cls):
        return ''

    def gdo_has_permission(self, user):
        return user.is_system()

    def gdo_parameters(self):
        return [GDT_String('viewer').not_null().maxlen(32).positional(),
                GDT_Enum('action').choices({'join': 'join', 'heartbeat': 'heartbeat', 'quit': 'quit'}).not_null().positional(),
                GDT_String('run').maxlen(80).positional(),
                GDT_String('address_key').maxlen(64).positional(),
                GDT_Int('user_id').unsigned().bytes(8).positional()]

    async def gdo_execute(self):
        if Application.IS_DOG:
            module = module_video.instance()
            if module.direct_stream.active():
                viewer, action = self.param_val('viewer'), self.param_val('action')
                if run := self.param_val('run'):
                    directory = module.direct_stream.directory
                    if directory and directory.name == run:
                        await module.stream_presence.update(viewer, action, run, self.param_val('address_key'),
                                                           self.param_value('user_id'))
                else:
                    await module.stream_presence.update(viewer, action)
        return self.empty()
