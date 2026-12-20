from gdo.audio.language import LANGUAGES
from gdo.audio.module_audio import module_audio
from gdo.base.Application import Application
from gdo.base.GDO_ModuleVal import GDO_ModuleVal
from gdo.base.IPC import IPC
from gdo.form.MethodForm import MethodForm
from gdo.form.GDT_Submit import GDT_Submit
from gdo.core.GDO_Channel import GDO_Channel
from gdo.core.GDT_Bool import GDT_Bool
from gdo.core.GDT_Enum import GDT_Enum
from gdo.core.GDT_String import GDT_String
from gdo.core.GDT_User import GDT_User
from gdo.mira.method.enabled import enabled
from gdo.mira.GDT_MiraLiveMode import GDT_MiraLiveMode
from gdo.mira.module_mira import module_mira


def saved_live_mode(mira):
    # Dog owns the transition. A long-lived web worker can still have the
    # mode from before the last request, including when switching back.
    row = GDO_ModuleVal.table().get_by_id(mira.get_id(), 'mira_livemode')
    mode = row.gdo_val('mv_val') if row else None
    return mode if mode in GDT_MiraLiveMode.MODES else mira.cfg_mira_livemode()


class show(MethodForm):
    @classmethod
    def gdo_trigger(cls):
        return 'live.show'

    @staticmethod
    def show_fields():
        return [
            GDT_Enum('speech').choices(LANGUAGES).not_null().positional().label('live_show_speech'),
            GDT_String('ticker').ascii().minlen(2).maxlen(3).pattern(r'^[a-z]{2,3}$').not_null().positional().label('live_show_ticker'),
            GDT_User('host').not_null().positional().label('live_show_host'),
            GDT_String('title').maxlen(160).positional().label('live_show_title'),
            GDT_MiraLiveMode('live_mode').not_null().initial('show').label('live_show_mode'),
        ]

    def gdo_user_permission(self):
        return 'owner'

    def gdo_create_form(self, form):
        fields = self.show_fields()
        if Application.IS_HTTP:
            mira = module_mira.instance()
            values = {
                'speech': module_audio.instance().get_config_val('audio_microphone_language'),
                'ticker': mira.get_config_val('mira_ticker_baselang'),
                'host': mira.get_config_val('mira_show_host'),
                'title': mira.get_config_val('mira_show_title'),
                'live_mode': saved_live_mode(mira),
            }
            form.href(self.href()).text('live_show_help')
            for field in fields:
                field.initial(values[field.get_name()])
        else:
            fields.append(GDT_Bool('channel').initial('0'))
        form.add_fields(*fields)
        super().gdo_create_form(form)
        if Application.IS_HTTP:
            form.actions().add_field(GDT_Submit('start_show').text('live_show_start').calling(self.start_show))

    def gdo_submit_button(self):
        return super().gdo_submit_button().text('live_show_save')

    def gdo_execute(self):
        if Application.IS_HTTP and Application.get_request_method() != 'POST':
            return self.render_page()
        return super().gdo_execute()

    async def start_show(self):
        if self.param_val('live_mode') != 'show':
            return self.err('live_show_select_show')
        return await self.form_submitted(start=True)

    async def form_submitted(self, start=False):
        web = Application.IS_HTTP
        mode = self.param_val('live_mode')
        preset = mode == 'show' and (not web or start)
        mark_channel = not web and self.param_value('channel')
        speech = self.param_val('speech')
        ticker = self.param_val('ticker')
        host = self.param_value('host')
        if mark_channel and not self._env_channel:
            return self.err('live_show_channel_required')
        if mode not in GDT_MiraLiveMode.MODES:
            return self.err('video_liveshow_invalid')
        if mark_channel:
            enabled().env_channel(self._env_channel).save_config_channel('live_channel', '1')
        channels = list(GDO_Channel.with_setting(enabled(), 'live_channel', '1', '0'))
        await module_audio.instance().save_config_val('audio_microphone_language', speech)
        for current in channels:
            current.save_val('chan_language', speech)
        mira = module_mira.instance()
        await mira.save_config_val('mira_ticker_baselang', ticker)
        await mira.save_config_val('mira_show_host', host.get_id())
        await mira.save_config_val('mira_show_title', self.param_val('title'))
        if web and not preset and mode == saved_live_mode(mira):
            return self.reply('live_show_saved')
        args = ('video.ipc_liveshow', [mode, '1' if preset else '0'])
        if Application.db().is_in_transaction():
            Application.defer_after_commit(IPC.send_to_dog, *args)
        else:
            IPC.send_to_dog(*args)
        if not preset:
            return self.reply('live_show_mode_queued', (mode,))
        return self.reply('live_show_configured', (speech, ticker, host.get_name(), len(channels)))
