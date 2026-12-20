from gdo.base.Application import Application
from gdo.base.IPC import IPC
from gdo.base.Util import module_enabled
from gdo.form.GDT_CSRF import GDT_CSRF
from gdo.form.GDT_Submit import GDT_Submit
from gdo.form.MethodForm import MethodForm
from gdo.message.GDT_HTML import GDT_HTML
from gdo.video.StreamAuth import require_stream_access


class stream_menu(MethodForm):
    STUDIO_ACTIONS = {
        'start_recording': ('video.ipc_record', 'start'),
        'stop_recording': ('video.ipc_record', 'stop'),
        'go_live_twitch': ('twitch.stream', 'start'),
    }

    def gdo_connectors(self):
        return 'web'

    def gdo_user_permission(self):
        return 'admin'

    def gdo_execute(self):
        if not require_stream_access():
            return self.err('err_permission', ('stream',))
        if Application.get_request_method() != 'POST':
            return self.render_page()
        return super().gdo_execute()

    def gdo_create_form(self, form):
        if getattr(self, '_env_user', None) and self._env_user.is_admin():
            form.add_field(GDT_CSRF())
            form.actions().add_fields(
                GDT_Submit('enable_stream').text('video_enable_stream').calling(self.enable_stream),
                GDT_Submit('disable_stream').text('video_disable_stream').calling(self.disable_stream),
            )
            for name in self.STUDIO_ACTIONS:
                if self.can_control_studio(name):
                    form.actions().add_field(GDT_Submit(name).text('video_' + name).calling(
                        lambda action=name: self.queue_studio(action)))

    def can_control_studio(self, name):
        user = getattr(self, '_env_user', None)
        return (name in self.STUDIO_ACTIONS and user and user.is_authenticated()
                and user.is_admin() and user.has_permission('owner')
                and (name != 'go_live_twitch' or module_enabled('twitch')))

    def queue_studio(self, name):
        if not self.can_control_studio(name):
            return self.err('err_permission', ('owner',))
        self.queue_event(*self.STUDIO_ACTIONS[name])
        return GDT_HTML().text(self.t('video_studio_requested', (self.t('video_' + name, ()),)))

    @staticmethod
    def queue_event(event, action):
        if Application.db().is_in_transaction():
            Application.defer_after_commit(IPC.send_to_dog, event, [action])
        else:
            IPC.send_to_dog(event, [action])

    def enable_stream(self):
        return self.queue_control(True)

    def disable_stream(self):
        return self.queue_control(False)

    def queue_control(self, enabled):
        if not getattr(self, '_env_user', None) or not self._env_user.is_admin():
            return self.err('err_permission', ('admin',))
        if not enabled and self.can_control_studio('go_live_twitch'):
            try:
                self.queue_event('twitch.stream', 'stop')
            finally:
                self.queue_event('video.stream_control', '0')
            return GDT_HTML().text('Stream and Twitch shutdown requested; check both statuses.')
        self.queue_event('video.stream_control', '1' if enabled else '0')
        return GDT_HTML().text('Stream change requested; check stream status for the result.')
