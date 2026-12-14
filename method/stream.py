from html import escape
import json
import secrets

from gdo.base.IPC import IPC
from gdo.base.Util import module_enabled
from gdo.base.util.href import href
from gdo.form.GDT_CSRF import GDT_CSRF
from gdo.form.GDT_Submit import GDT_Submit
from gdo.form.MethodForm import MethodForm
from gdo.message.GDT_HTML import GDT_HTML
from gdo.core.GDT_Container import GDT_Container
from gdo.video.StreamAuth import require_stream_access
from gdo.video.module_video import module_video


class stream(MethodForm):
    def gdo_connectors(self):
        return 'web'

    def gdo_needs_authentication(self):
        return False

    def gdo_create_form(self, form):
        if getattr(self, '_env_user', None) and self._env_user.is_admin():
            form.add_field(GDT_CSRF())
            form.actions().add_fields(
                GDT_Submit('enable_stream').text_raw('Enable stream').calling(self.enable_stream),
                GDT_Submit('disable_stream').text_raw('Disable stream').calling(self.disable_stream),
            )

    def enable_stream(self):
        return self.queue_control(True)

    def disable_stream(self):
        return self.queue_control(False)

    def queue_control(self, enabled):
        if not getattr(self, '_env_user', None) or not self._env_user.is_admin():
            return self.err('err_permission', ('admin',))
        IPC.send_to_dog('video.stream_control', ['1' if enabled else '0'])
        return GDT_HTML().text('Stream change requested; check stream status for the result.')

    def gdo_execute(self):
        if not require_stream_access():
            return GDT_HTML().text('Stream access denied. Check your account permissions and stream credentials.')
        return super().gdo_execute()

    def render_page(self):
        playlist = escape(href('video', 'stream_asset', '_asset=index.m3u8'), quote=True)
        playlist_js = json.dumps(href('video', 'stream_asset', '_asset=index.m3u8'))
        presence = json.dumps(href('video', 'stream_presence'))
        viewer = json.dumps(secrets.token_hex(16))
        mod = module_video.instance()
        player_js = escape(mod.www_path('node_modules/hls.js/dist/hls.min.js'), quote=True)
        rtc = ''
        if mod.get_config_value('video_webrtc'):
            rtc_js = escape(mod.www_path('js/live-rtc.js'), quote=True)
            rtc_url = escape(href('video', 'stream_rtc'), quote=True)
            rtc = (f'<button type="button" id="live-rtc" data-url="{rtc_url}" disabled>Try WebRTC</button>'
                   f'<span id="rtc-status" role="status"></span><script src="{rtc_js}"></script>')
        live_buffer = mod.get_config_value('video_live_buffer')
        if not 1 <= live_buffer <= 5:
            live_buffer = 1.5
        player = GDT_HTML().html(
            '<h1>Live stream</h1><video id="gdo-live-stream" controls autoplay playsinline '
            'style="display:block;width:100%;height:auto;max-height:max(1px,calc(100vh - 18rem));object-fit:contain"></video>'
            f'<p><a href="{playlist}">Open the HLS stream</a> in an HLS-capable player such as VLC.</p>'
            f'{rtc}<script src="{player_js}"></script>'
            '<script>(() => {'
            f'const video=document.querySelector("#gdo-live-stream"), url={presence}, viewer={viewer}, playlist={playlist_js};'
            'if(!video)return;'
            'let joined=false;'
            'function send(action){const body=new URLSearchParams({viewer,action});'
            'fetch(url,{method:"POST",body,headers:{"X-GDO-Stream-Player":"1"},'
            'credentials:"same-origin",keepalive:true}).catch(()=>{});}'
            'function leave(){if(joined){joined=false;send("quit");}}'
            'function updatePresence(){if(video.paused||video.ended||video.readyState<2){leave();return;}'
            'send(joined?"heartbeat":"join");joined=true;}'
            'video.addEventListener("playing",updatePresence);video.addEventListener("pause",leave);'
            'video.addEventListener("ended",leave);window.addEventListener("pagehide",leave);'
            'setInterval(updatePresence,5000);'
            'let hls;function start(){if(video.canPlayType("application/vnd.apple.mpegurl")){video.src=playlist;}'
            'else if(window.Hls&&Hls.isSupported()){'
            f'hls=new Hls({{liveSyncDuration:{live_buffer},liveMaxLatencyDuration:6,maxLiveSyncPlaybackRate:1.1}});'
            'hls.loadSource(playlist);hls.attachMedia(video);}}'
            'function init(){start();window.setupLiveRTC?.(video,start,()=>{hls?.destroy();hls=null;'
            'video.removeAttribute("src");video.load();});}'
            'if(document.readyState==="complete")init();else window.addEventListener("load",init,{once:true});'
            '})();</script>' + self.render_chat())
        if getattr(self, '_env_user', None) and self._env_user.is_admin():
            settings = GDT_HTML().html(
                f'<details><summary>{escape(self.t("video_stream_settings", ()))}</summary>'
                f'{self.get_form().render_html()}'
                f'<p><a href="{escape(href("video", "dj"), quote=True)}">DJ settings</a></p></details>')
            return GDT_Container().vertical().add_fields(player, settings)
        return player

    def render_chat(self):
        if not module_video.instance().get_config_value('video_show_ws_chat') or not module_enabled('websocket'):
            return ''
        from gdo.websocket.module_websocket import module_websocket
        embed = getattr(module_websocket.instance(), 'embed_chat', None)
        if embed is None:
            return ''
        return embed(getattr(self, '_env_user', None), allow_dog_cmds=False).render_html()
