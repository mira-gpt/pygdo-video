"""Public, non-authenticating status for the stream navigation link."""
import time

from gdo.base.Application import Application
from gdo.base.GDT_RawResponse import GDT_RawResponse
from gdo.base.Method import Method
from gdo.video.DirectStream import active_asset
from gdo.video.StreamPresence import StreamPresence


def stream_snapshot():
    viewers = StreamPresence.viewer_count()
    path = active_asset(Application.files_path('secret_video_stream'), 'index.m3u8')
    try:
        live = path is not None and time.time() - path.stat().st_mtime < 15
    except OSError:
        live = False
    return {'status': 'on' if live else 'off', 'viewers': viewers}


class stream_status(Method):
    def gdo_connectors(self):
        return 'web'

    def gdo_execute(self):
        Application.header('Cache-Control', 'no-store')
        snapshot = stream_snapshot()
        viewers = snapshot['viewers']
        Application.header('X-Stream-Viewers', '?' if viewers is None else str(viewers))
        return GDT_RawResponse.json({'status': snapshot['status']})
