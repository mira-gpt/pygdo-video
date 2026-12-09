from gdo.base.Application import Application
from gdo.base.IPC import IPC
from gdo.base.Method import Method
from gdo.core.GDT_Enum import GDT_Enum
from gdo.core.GDT_String import GDT_String
from gdo.core.GDO_User import GDO_User
from gdo.message.GDT_HTML import GDT_HTML
from gdo.video.DirectStream import active_asset
from gdo.video.StreamPresence import StreamPresence
from gdo.video.StreamAuth import require_stream_access


class stream_presence(Method):
    def gdo_connectors(self):
        return 'web'

    def gdo_parameters(self):
        return [GDT_String('viewer').not_null().maxlen(32).pattern(r'^[0-9a-f]{32}$'),
                GDT_Enum('action').choices({'join': 'join', 'heartbeat': 'heartbeat', 'quit': 'quit'}).not_null()]

    def gdo_execute(self):
        if not require_stream_access():
            return GDT_HTML().text('Stream access denied.')
        if Application.get_request_method() != 'POST':
            Application.status('405 Method Not Allowed')
            return GDT_HTML().text('POST required.')
        playlist = active_asset(Application.files_path('secret_video_stream'), 'index.m3u8')
        if not playlist:
            Application.status('404 Not Found')
            return GDT_HTML().text('Stream is not available.')
        action = self.param_val('action')
        args = [self.param_val('viewer'), action]
        player_header = 'x-gdo-stream-player' if Application.ASGI else 'HTTP_X_GDO_STREAM_PLAYER'
        origin_header = 'sec-fetch-site' if Application.ASGI else 'HTTP_SEC_FETCH_SITE'
        if (action != 'quit' and Application.get_client_header(player_header) == '1'
                and Application.get_client_header(origin_header) in (None, 'same-origin')):
            run = playlist.parent.name
            key = StreamPresence.address_key(getattr(Application.STORAGE, 'ip', None), run,
                                             Application.config('core.secret'))
            if key:
                user = GDO_User.current()
                args += [run, key]
                if user.is_authenticated() and user.is_user() and not user.is_system() and user.get_id():
                    args.append(str(user.get_id()))
        IPC.send('video.ipc_stream_presence', args)
        return GDT_HTML().text('OK')
