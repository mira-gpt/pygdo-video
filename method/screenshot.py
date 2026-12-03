"""Capture the configured local X11 desktop as a publicly accessible PNG."""
import asyncio
import os
import re
import secrets
import shutil
import subprocess
from tempfile import TemporaryDirectory
from gdo.base.process_label import labeled_command
from pathlib import Path

from gdo.base.Application import Application
from gdo.base.Method import Method
from gdo.base.Message import Message
from gdo.base.Render import Mode
from gdo.date.GDT_Duration import GDT_Duration
from gdo.video.module_video import module_video


def capture_screenshot(display, destination, geometry=None):
    from gdo.video.Monitor import capture_input
    if not re.fullmatch(r':[0-9]+(?:\.[0-9]+)?', display or ''):
        raise ValueError('Configure a local X11 display first')
    result = subprocess.run(
        labeled_command(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-f', 'x11grab',
                         *capture_input(display, geometry), '-frames:v', '1', '-f', 'image2pipe', '-vcodec', 'png', 'pipe:1'],
                        'dog-screenshot', 'desktop-screenshot'),
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15, check=True)
    if not result.stdout.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('Screenshot capture did not return a PNG')
    path = Path(destination) / f'cheese-{secrets.token_hex(16)}.png'
    # Exclusive creation avoids overwriting other public files.
    with path.open('xb') as output:
        output.write(result.stdout)
    os.chmod(path, 0o644)
    return path.name


def capture_public_screenshot(display, staging, destination, geometry=None):
    with TemporaryDirectory(prefix='cheese-', dir=staging) as directory:
        name = capture_screenshot(display, directory, geometry)
        target = destination / name
        with (Path(directory) / name).open('rb') as source, target.open('xb') as output:
            shutil.copyfileobj(source, output)
        target.chmod(0o644)
        return name


class screenshot(Method):
    @classmethod
    def gdo_trig(cls):
        return 'cheese'

    def gdo_user_permission(self):
        return 'admin'

    def gdo_parameters(self):
        return [GDT_Duration('delay').not_null().initial('0s').min(0).max(60)
                .tooltip('tt_video_screenshot_delay')]

    def gdo_transactional(self):
        return False

    async def gdo_execute(self):
        try:
            delay = self.param_value('delay') or 0
            if delay and Application.IS_DOG and self._env_mode != Mode.render_cli:
                trigger = self._env_channel.get_trigger() if self._env_channel else self._env_server.get_trigger()
                message = Message(f'{trigger}video.screenshot', self._env_mode).env_copy(self)

                async def enqueue():
                    Application.MESSAGES.put(message)

                Application.EVENTS.add_timer_async(delay, enqueue)
                return self.reply('video_screenshot_scheduled', (str(delay),))
            if delay:
                await asyncio.sleep(delay)
            module = module_video.instance()
            display = module.get_config_val('video_desktop_url')
            geometry = await asyncio.to_thread(module.monitor_geometry)
            destination = Path(Application.file_path('gdo/mira/public'))
            staging = await asyncio.to_thread(module.temp_media_dir, 'image')
            name = await asyncio.to_thread(capture_public_screenshot, display, staging, destination, geometry)
            scheme = 'https' if str(Application.config('core.force_tls', '0')).lower() in ('1', 'true', 'https') else 'http'
            root = Application.web_root().strip('/')
            prefix = f'/{root}' if root else ''
            url = f'{scheme}://{Application.domain()}{prefix}/gdo/mira/public/{name}'
            return self.reply('video_screenshot_public', (url,))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            return self.err('video_error', (str(error),))
