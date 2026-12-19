from html import escape
import json
import secrets

from gdo.base.Application import Application
from gdo.base.IPC import IPC
from gdo.base.Util import module_enabled
from gdo.base.util.href import href
from gdo.form.GDT_CSRF import GDT_CSRF
from gdo.form.GDT_Submit import GDT_Submit
from gdo.form.MethodForm import MethodForm
from gdo.message.GDT_HTML import GDT_HTML
from gdo.core.GDT_Container import GDT_Container
from gdo.video.StreamAuth import require_stream_access
from gdo.video.method.streams import stream_listing
from gdo.video.module_video import module_video


class stream(MethodForm):
    STUDIO_ACTIONS = {
        'start_recording': ('video.ipc_record', 'start'),
        'stop_recording': ('video.ipc_record', 'stop'),
        'go_live_twitch': ('twitch.stream', 'start'),
    }

    def is_web_player(self):
        return self._env_server is None or self._env_server.get_connector().get_name().lower() == 'web'

    def form_parameters(self):
        if self.is_web_player():
            yield from super().form_parameters()

    def gdo_needs_authentication(self):
        return False

    def gdo_create_form(self, form):
        if getattr(self, '_env_user', None) and self._env_user.is_admin():
            form.add_field(GDT_CSRF())
            form.actions().add_fields(
                GDT_Submit('enable_stream').text_raw('Enable stream').calling(self.enable_stream),
                GDT_Submit('disable_stream').text_raw('Disable stream').calling(self.disable_stream),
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

    def gdo_execute(self):
        if not self.is_web_player():
            return stream_listing(self)
        if not require_stream_access():
            return GDT_HTML().text('Stream access denied. Check your account permissions and stream credentials.')
        return super().gdo_execute()

    def render_sources(self, rtc_enabled):
        # Synchronous providers supply public HTTPS destinations, never markup.
        sources = dict.fromkeys(('WebRTC', 'Twitch', 'Discord', 'HLS', 'YouTube'))
        Application.publish_event('video_stream_sources', sources)
        statuses = {}
        Application.publish_event('video_stream_status', statuses)
        controls = []
        for label, url in sources.items():
            if label == 'HLS':
                controls.append('<button type="button" id="live-hls" aria-pressed="false">HLS</button>')
            elif label == 'WebRTC' and rtc_enabled:
                endpoint = escape(href('video', 'stream_rtc'), quote=True)
                controls.append(f'<button type="button" id="live-rtc" data-url="{endpoint}" '
                                'aria-pressed="false" disabled>WebRTC</button>')
            elif label != 'WebRTC' and url and url.startswith('https://'):
                controls.append(f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">'
                                f'{escape(label)} ↗</a>')
            else:
                controls.append(f'<button type="button" disabled>{escape(label)}</button>')
        if 'Twitch' in statuses:
            controls.append(f'<span>Twitch: <span data-twitch-live>{escape(statuses["Twitch"])}</span></span>')
        return ('<div class="stream-sources" role="group" aria-label="GLStream">'
                + ''.join(controls) + '</div><span id="rtc-status" role="status"></span>')

    def render_page(self):
        playlist = escape(href('video', 'stream_asset', '_asset=index.m3u8'), quote=True)
        playlist_js = json.dumps(href('video', 'stream_asset', '_asset=index.m3u8'))
        presence = json.dumps(href('video', 'stream_presence'))
        viewer = json.dumps(secrets.token_hex(16))
        mod = module_video.instance()
        player_js = escape(mod.www_path('node_modules/hls.js/dist/hls.min.js'), quote=True)
        rtc_enabled = mod.get_config_value('video_webrtc')
        rtc = ''
        if rtc_enabled:
            rtc_js = escape(mod.www_path('js/live-rtc.js'), quote=True)
            rtc = f'<script src="{rtc_js}?v=3"></script>'
        live_buffer = mod.get_config_value('video_live_buffer')
        if not 1 <= live_buffer <= 5:
            live_buffer = 1.5
        player = GDT_HTML().html(
            '<h1>Live stream</h1>'
            '<style>.stream-sources{display:flex;flex-wrap:wrap;gap:.4rem;margin-bottom:.6rem}'
            '.stream-sources>*{font:inherit;padding:.45rem .8rem;border:1px solid currentColor;'
            'border-radius:.4rem;background:transparent;color:inherit;text-decoration:none}'
            '.stream-sources :disabled{opacity:.5}.stream-sources [aria-pressed=true]{background:#126047;color:white}'
            '.stream-sources :is(a,button:enabled):hover{text-decoration:underline;cursor:pointer}</style>'
            f'{self.render_sources(rtc_enabled)}'
            '<video id="gdo-live-stream" controls preload="none" playsinline '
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
            'const hlsButton=document.getElementById("live-hls");'
            'let hls;function start(){'
            'if(hls||video.hasAttribute("src")){video.play().catch(()=>{});return;}'
            'if(video.canPlayType("application/vnd.apple.mpegurl")){video.src=playlist;}'
            'else if(window.Hls&&Hls.isSupported()){'
            f'hls=new Hls({{liveSyncDuration:{live_buffer},liveMaxLatencyDuration:6,maxLiveSyncPlaybackRate:1.1}});'
            'hls.loadSource(playlist);hls.attachMedia(video);}else{return;}'
            'hlsButton.setAttribute("aria-pressed","true");video.play().catch(()=>{});}'
            'hlsButton.onclick=start;'
            'window.setupLiveRTC?.(video,start,()=>{hls?.destroy();hls=null;'
            'hlsButton.setAttribute("aria-pressed","false");video.removeAttribute("src");video.load();});'
            '})();</script>' + self.render_chat())
        if getattr(self, '_env_user', None) and self._env_user.is_admin():
            settings = GDT_HTML().html(
                f'<details><summary>{escape(self.t("video_stream_settings", ()))}</summary>'
                f'<div id="studio-controls">{self.get_form().render_html()}</div>'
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
