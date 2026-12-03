"""Short bundled sounds for the video duck."""
import asyncio
from gdo.base.process_label import labeled_command
from pathlib import Path

from gdo.audio.module_audio import module_audio
from gdo.audio.session import audio_session_command
from gdo.base.Logger import Logger


HAH_CLIP = Path(__file__).resolve().parent / 'assets' / 'duck' / 'edna-hah.wav'


async def play_hah(connector):
    if not connector.is_running():
        return
    process = None
    try:
        audio = module_audio.instance()
        sink = audio.cfg_output_device()
        if not sink:
            raise ValueError('Audio output device is not configured')
        command = audio_session_command(labeled_command([
            'ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-re',
            '-i', str(HAH_CLIP), '-vn', '-f', 'pulse', '-device', sink, 'duck-hah',
        ], 'dog-duck-hah', 'duck-animation-hah-sound'), audio.get_config_val('audio_output_session_user') or None)
        process = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        if await process.wait():
            Logger.warning('Duck Hah playback failed; check the clip and audio output.')
    except (OSError, ValueError, RuntimeError) as error:
        Logger.warning(f'Duck Hah playback failed: {error}')
    finally:
        if process is not None and process.returncode is None:
            try:
                process.terminate()
                await process.wait()
            except ProcessLookupError:
                pass
