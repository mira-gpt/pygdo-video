import asyncio
import os
import subprocess

from gdo.base.Application import Application
from gdo.base.Method import Method
from gdo.base.Util import html
from gdo.core.Connector import Connector
from gdo.core.GDT_RestOfText import GDT_RestOfText
from gdo.video.Quackback import save_clip
from gdo.video.module_video import module_video


class quackback(Method):
    @classmethod
    def gdo_trigger(cls):
        return 'quackback'

    def gdo_connectors(self):
        return Connector.text_connectors()

    def gdo_user_permission(self):
        return 'owner'

    def gdo_needs_authentication(self):
        return True

    def gdo_in_channels(self):
        return False

    def gdo_transactional(self):
        return False

    def gdo_parameters(self):
        return [GDT_RestOfText('title').maxlen(128)]

    async def gdo_execute(self):
        from gdo.core.method.launch import launch

        try:
            with open(launch.lock_path(), encoding='ascii') as lock:
                is_dog = int(lock.read().strip()) == os.getpid()
        except (OSError, ValueError):
            is_dog = False
        if Application.IS_HTTP or not Application.IS_DOG or not is_dog:
            return self.err('video_quackback_dog')

        key, args = await export_replay(module_video.instance(), self.param_val('title'))
        if key != 'video_quackback_saved':
            return self.err(key)
        return self.reply(key, args)


async def export_replay(module, title=None):
    stream = module.direct_stream
    with stream.lock:
        if not stream.active():
            return ('video_direct_stream_off', ())
        if not stream.replay:
            return ('video_quackback_disabled', ())
        if not stream.replay_export.acquire(blocking=False):
            return ('video_quackback_busy', ())
        duration, segments = stream.replay.snapshot()
        if not segments:
            stream.replay_export.release()
            return ('video_quackback_empty', ())

    def export():
        try:
            return save_clip(module.quackback_dir(), segments, title)
        finally:
            stream.replay_export.release()

    # A cancelled request must not release the slot while FFmpeg is active.
    try:
        clip = await asyncio.shield(asyncio.to_thread(export))
    except (OSError, ValueError, subprocess.SubprocessError):
        return ('video_quackback_failed', ())
    return 'video_quackback_saved', (f'{duration:.1f}', html(str(clip)))
