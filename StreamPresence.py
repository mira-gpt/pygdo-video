"""Bounded, best-effort presence for the direct stream's web player."""
import hmac
import ipaddress
import re
import time


class StreamPresence:
    MAX_VIEWERS = 16
    MAX_GREETING_ADDRESSES = 256
    TIMEOUT = 20.0
    REDIS_COUNT = 'video:stream:viewers:v1'
    COUNT_TTL = 15

    def __init__(self, publish, clock=time.monotonic):
        self.publish = publish
        self.clock = clock
        self.viewers = {}
        self.greeting_run = None
        self.greeted_addresses = set()

    @staticmethod
    def address_key(address, run, secret):
        """Only an unlinkable per-stream digest crosses the web/Dog boundary."""
        if not isinstance(secret, str) or not secret:
            return None
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return None
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        return hmac.digest(secret.encode(), b'video:presence:v1\0' + run.encode() + b'\0' + ip.packed,
                           'sha256').hex()

    async def update(self, viewer, action, run=None, address_key=None, user_id=None):
        if not re.fullmatch(r'[0-9a-f]{32}', viewer or '') or action not in ('join', 'heartbeat', 'quit'):
            return False
        if action == 'quit':
            if viewer in self.viewers:
                del self.viewers[viewer]
                await self.publish('gdo_stream_quit', viewer)
            return True
        if viewer not in self.viewers:
            if len(self.viewers) >= self.MAX_VIEWERS:
                return False
            self.viewers[viewer] = self.clock()
            await self.publish('gdo_stream_joined', viewer)
        else:
            self.viewers[viewer] = self.clock()
        if run and re.fullmatch(r'[0-9a-f]{64}', address_key or ''):
            if run != self.greeting_run:
                self.greeting_run = run
                self.greeted_addresses.clear()
            if (address_key not in self.greeted_addresses
                    and len(self.greeted_addresses) < self.MAX_GREETING_ADDRESSES):
                self.greeted_addresses.add(address_key)
                await self.publish('gdo_stream_new_viewer_address', user_id)
        return True

    async def expire(self, all_viewers=False):
        if all_viewers:
            self.greeting_run = None
            self.greeted_addresses.clear()
        now = self.clock()
        for viewer, last in list(self.viewers.items()):
            if all_viewers or now - last >= self.TIMEOUT:
                del self.viewers[viewer]
                await self.publish('gdo_stream_quit', viewer)

    def publish_count(self):
        """Expose a short-lived aggregate to separate web workers, not viewer IDs."""
        from gdo.base.Cache import Cache
        from redis.exceptions import RedisError
        if Cache.RCACHE is not None:
            try:
                Cache.RCACHE.set(self.REDIS_COUNT, len(self.viewers), ex=self.COUNT_TTL)
            except RedisError:
                pass

    @classmethod
    def viewer_count(cls) -> int | None:
        from gdo.base.Cache import Cache
        from redis.exceptions import RedisError
        if Cache.RCACHE is None:
            return None
        try:
            count = int(Cache.RCACHE.get(cls.REDIS_COUNT))
            return count if 0 <= count <= cls.MAX_VIEWERS else None
        except (RedisError, TypeError, ValueError):
            return None
