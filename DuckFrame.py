"""Bounded, low-overhead pixel transport to the GTK desktop overlay."""
import base64
import zlib

SIDE = 150
FRAME_BYTES = SIDE * SIDE * 4
MAX_ENCODED = (FRAME_BYTES + 128) * 4 // 3 + 4


def encode_frame(rgba):
    if len(rgba) != FRAME_BYTES:
        raise ValueError('Invalid duck frame size')
    return base64.b64encode(zlib.compress(rgba, level=1)).decode('ascii')


def decode_frame(encoded):
    if not isinstance(encoded, str) or len(encoded) > MAX_ENCODED:
        raise ValueError('Invalid duck frame payload')
    data = base64.b64decode(encoded, validate=True)
    decoder = zlib.decompressobj()
    try:
        rgba = decoder.decompress(data, FRAME_BYTES + 1)
    except zlib.error as exc:
        raise ValueError('Invalid duck frame compression') from exc
    if len(rgba) != FRAME_BYTES or not decoder.eof or decoder.unused_data:
        raise ValueError('Invalid duck frame size')
    return rgba
