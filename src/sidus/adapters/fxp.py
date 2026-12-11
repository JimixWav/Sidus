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
_SOURCE_FILES = (slice(15368, 15880), slice(15880, 16392), slice(16392, 16904))


class FxpError(ValueError):
    pass


def _text(field: bytes) -> str:
    raw = field.split(b"\x00", 1)[0]
    try:
        return raw.decode("utf-8").strip()
    except UnicodeDecodeError:
        return raw.decode("latin-1").strip()


def chunk(blob: bytes) -> bytes:
    """The plugin state inside the file. Raises NotAPreset for anything but Serum 1."""
    if len(blob) < _HEADER.size or blob[:4] != b"CcnK" or blob[8:12] != b"FPCh":
        raise NotAPreset("not a VST2 chunk preset")
    *_, plugin_id, _, _, _, length = _HEADER.unpack_from(blob)
    if plugin_id != SERUM_ID:
        raise NotAPreset(f"made for another plugin ({plugin_id.decode('latin-1')})")
    return blob[_HEADER.size : _HEADER.size + length]


def inflate(state: bytes) -> bytes:
    """The settings part of a chunk. The embedded tables and noises after it are ignored."""
    stream = zlib.decompressobj()
    try:
        settings = stream.decompress(state)
    except zlib.error as exc:
        raise FxpError(f"damaged Serum 1 preset: {exc}") from exc
    if not stream.eof:
        raise FxpError("damaged Serum 1 preset: truncated data")
    return settings


def texts(settings: bytes) -> tuple[str, str]:
    """(author, description)"""
    return _text(settings[_AUTHOR]), _text(settings[_DESCRIPTION])


def source_files(settings: bytes) -> list[str]:
    """Names of the wavetables of oscillators A and B and of the noise, "" when unset."""
    return [_text(settings[field]).replace("\\", "/") for field in _SOURCE_FILES]


def read(blob: bytes) -> dict:
    """Title, author and description of a Serum 1 preset."""
    author, description = texts(inflate(chunk(blob)))
    return {"title": _text(_HEADER.unpack_from(blob)[7]), "author": author, "description": description}
