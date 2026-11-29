from html import escape
from pathlib import Path
from urllib.parse import quote

from gdo.base.Application import Application
from gdo.base.Method import Method
from gdo.base.Trans import t
from gdo.message.GDT_HTML import GDT_HTML


class archive(Method):
    DIRECTORY = 'archive_various'
    EXTENSIONS = frozenset({'.mp4', '.webm', '.mkv', '.mov', '.ogv', '.m4v', '.avi'})

    def gdo_connectors(self):
        return 'web'

    def gdo_execute(self):
        video = self.gdo_module().instance()
        if not video.get_config_value('video_show_various_folder'):
            Application.status('404 Not Found')
            return GDT_HTML().text('video_archive_disabled')

        root = Path(video.file_path(self.DIRECTORY))
        try:
            names = sorted(
                (path.name for path in root.iterdir()
                 if not path.name.startswith('.') and path.suffix.lower() in self.EXTENSIONS
                 and not path.is_symlink() and path.is_file()),
                key=str.casefold,
            )
        except OSError:
            names = []
        title = f'<h1>{escape(t("mt_video_archive"))}</h1>'
        if not names:
            return GDT_HTML().html(f'{title}<p>{escape(t("video_archive_empty"))}</p>')
        links = []
        for name in names:
            url = video.www_path(f'{self.DIRECTORY}/{quote(name, safe="")}')
            links.append(f'<li><a href="{escape(url, quote=True)}">{escape(name)}</a></li>')
        return GDT_HTML().html(f'{title}<ul>{"".join(links)}</ul>')
