from gdo.base.Method import Method
from gdo.ui.GDT_Link import GDT_Link
from gdo.ui.GDT_Menu import GDT_Menu


class studio(Method):
    def gdo_connectors(self):
        return 'web'

    def gdo_user_permission(self):
        return 'owner'

    def gdo_execute(self):
        video = self.gdo_module()
        return GDT_Menu().vertical().add_fields(
            GDT_Link().href(video.href('show')).text('mt_video_show'),
            GDT_Link().href(video.href('stream') + '#studio-controls').text('link_studio_stream'),
            GDT_Link().href(video.href('dj')).text('link_studio_settings'),
        )
