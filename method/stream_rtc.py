"""Forward viewer offers to the loopback WHEP relay after normal stream authorization."""
from http.client import HTTPConnection, HTTPException

from gdo.base.Application import Application
from gdo.base.GDT_RawResponse import GDT_RawResponse
from gdo.base.Method import Method
from gdo.core.GDT_String import GDT_String
from gdo.message.GDT_HTML import GDT_HTML
from gdo.video.DirectStream import active_asset
from gdo.video.StreamAuth import require_stream_access
from gdo.video.module_video import module_video


def negotiate(run, offer):
    relay = HTTPConnection('127.0.0.1', 18889, timeout=4)
    try:
        relay.request('POST', f'/{run}/whep', offer.encode(), {'Content-Type': 'application/sdp'})
        response = relay.getresponse()
        if response.status == 201:
            answer = response.read(65537)
            if len(answer) <= 65536 and answer.startswith(b'v=0'):
                return GDT_RawResponse(answer, 'application/sdp')
    except (OSError, HTTPException):
        pass
    finally:
        relay.close()
    return GDT_RawResponse.json({}, status='503 Service Unavailable')


class stream_rtc(Method):
    def gdo_connectors(self):
        return 'web'

    def gdo_parameters(self):
        return [GDT_String('offer').maxlen(32768).not_null()]

    def gdo_execute(self):
        if not require_stream_access():
            return GDT_HTML().text('Stream access denied.')
        header = 'x-gdo-stream-player' if Application.ASGI else 'HTTP_X_GDO_STREAM_PLAYER'
        if Application.get_request_method() != 'POST' or Application.get_client_header(header) != '1':
            return GDT_RawResponse.json({}, status='403 Forbidden')
        if not module_video.instance().get_config_value('video_webrtc'):
            return GDT_RawResponse.json({}, status='404 Not Found')
        playlist = active_asset(Application.files_path('secret_video_stream'), 'index.m3u8')
        if not playlist:
            return GDT_RawResponse.json({}, status='404 Not Found')
        return negotiate(playlist.parent.name, self.param_val('offer'))
