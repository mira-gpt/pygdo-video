import re

from gdo.base.Application import Application
from gdo.base.Method import Method


class streams(Method):
    """Public destinations from the same providers as the stream page."""

    def gdo_execute(self):
        return stream_listing(self)


def stream_listing(method):
    sources = {}
    Application.publish_event('video_stream_sources', sources)
    statuses = {}
    Application.publish_event('video_stream_status', statuses)
    links = []
    for label, pattern in (
        ('Discord', r'https://discord\.gg/[A-Za-z0-9-]{2,64}'),
        ('Twitch', r'https://(?:www\.)?twitch\.tv/[A-Za-z0-9_]+/?'),
    ):
        url = sources.get(label)
        if isinstance(url, str) and re.fullmatch(pattern, url):
            status = statuses.get(label)
            suffix = ''
            if isinstance(status, str):
                if status == 'LIVE' or status.startswith('LIVE · '):
                    suffix = ' (up)'
                elif status == 'Offline':
                    suffix = ' (down)'
                else:
                    suffix = ' (?)'
            links.append(f'{label}{suffix}: {url}')
    if not links:
        return method.reply('video_streams_empty')
    return method.reply('video_streams_links', (' | '.join(links),))
