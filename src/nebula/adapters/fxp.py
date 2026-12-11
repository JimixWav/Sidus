"""Serum 1 presets: a VST2 .fxp file around a zlib chunk.

Layout (big endian): "CcnK", u32 size, "FPCh", u32 version, plugin id, u32 plugin
version, u32 parameter count, name on 28 bytes, u32 chunk length, chunk.
The text offsets inside the chunk were checked on 621 files, see NOTES.md.
"""

from __future__ import annotations

import struct
import zlib

from .base import NotAPreset

SERUM_ID = b"XfsX"  # the synth; SerumFX, the effect, is b"XfsY"
_HEADER = struct.Struct(">4sI4sI4sII28sI")
_AUTHOR = slice(18848, 18896)
_DESCRIPTION = slice(18896, 19024)


class FxpError(ValueError):
    pass


def _text(field: bytes) -> str:
    raw = field.split(b"\x00", 1)[0]
    try:
        return raw.decode("utf-8").strip()
    except UnicodeDecodeError:
        return raw.decode("latin-1").strip()


def read(blob: bytes) -> dict:
    """Title, author and description of a Serum 1 preset."""
    if len(blob) < _HEADER.size or blob[:4] != b"CcnK" or blob[8:12] != b"FPCh":
        raise NotAPreset("not a VST2 chunk preset")
    *_, plugin_id, _, _, title, length = _HEADER.unpack_from(blob)
    if plugin_id != SERUM_ID:
        raise NotAPreset(f"made for another plugin ({plugin_id.decode('latin-1')})")
    try:
        chunk = zlib.decompress(blob[_HEADER.size : _HEADER.size + length])
    except zlib.error as exc:
        raise FxpError(f"damaged Serum 1 preset: {exc}") from exc
    return {"title": _text(title), "author": _text(chunk[_AUTHOR]), "description": _text(chunk[_DESCRIPTION])}
