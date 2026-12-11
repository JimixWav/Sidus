"""XferJson container, shared by .SerumPreset files and Serum 2's plugin state.

Layout: b"XferJson\\0", u64 LE JSON length, JSON header, u32 LE CBOR length,
u32 LE encoding (2 = zstd), zstd frame holding one CBOR map.
The header's `hash` is the md5 of the compressed payload.
"""

from __future__ import annotations

import hashlib
import json
import struct
from dataclasses import dataclass

import cbor2
import zstandard

MAGIC = b"XferJson\x00"
ENCODING_ZSTD = 2
_MAX_WINDOW = 2**31


class XferError(ValueError):
    pass


@dataclass
class Container:
    meta: dict
    doc: dict


def _split(blob: bytes, offset: int) -> tuple[dict, int, int]:
    """Return (header, CBOR length, offset of the zstd frame)."""
    if blob[offset : offset + len(MAGIC)] != MAGIC:
        raise XferError("not an XferJson container")
    try:
        (json_len,) = struct.unpack_from("<Q", blob, offset + len(MAGIC))
        start = offset + len(MAGIC) + 8
        if start + json_len + 8 > len(blob):
            raise XferError("truncated XferJson container")
        meta = json.loads(blob[start : start + json_len])
        cbor_len, encoding = struct.unpack_from("<II", blob, start + json_len)
    except (struct.error, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise XferError(f"bad XferJson header: {exc}") from exc
    if encoding != ENCODING_ZSTD:
        raise XferError(f"unsupported payload encoding {encoding}")
    return meta, cbor_len, start + json_len + 8


def read_meta(blob: bytes) -> dict:
    """Header only: cheap, does not decompress the synth state."""
    return _split(blob, 0)[0]


def parse(blob: bytes, offset: int = 0) -> Container:
    return _parse(blob, offset)[0]


def _parse(blob: bytes, offset: int) -> tuple[Container, int]:
    """Return the container and the offset just past its last byte."""
    meta, cbor_len, start = _split(blob, offset)
    decompressor = zstandard.ZstdDecompressor(max_window_size=_MAX_WINDOW).decompressobj()
    try:
        raw = decompressor.decompress(blob[start:])
    except zstandard.ZstdError as exc:
        raise XferError(f"bad zstd payload: {exc}") from exc
    if len(raw) != cbor_len:
        raise XferError(f"CBOR length mismatch: {len(raw)} != {cbor_len}")
    return Container(meta, cbor2.loads(raw)), len(blob) - len(decompressor.unused_data)


def build(container: Container) -> bytes:
    raw = cbor2.dumps(container.doc)
    payload = zstandard.ZstdCompressor().compress(raw)
    meta = dict(container.meta, hash=hashlib.md5(payload).hexdigest())
    header = json.dumps(meta, separators=(",", ":"), ensure_ascii=False).encode()
    return MAGIC + struct.pack("<Q", len(header)) + header + struct.pack("<II", len(raw), ENCODING_ZSTD) + payload


def find_all(blob: bytes) -> list[tuple[Container, bytes]]:
    """Every container embedded in a larger file (such as an FL Studio .fst), with
    its exact bytes: Serum silently rejects a container followed by stray bytes."""
    found, pos = [], blob.find(MAGIC)
    while pos >= 0:
        container, end = _parse(blob, pos)
        found.append((container, blob[pos:end]))
        pos = blob.find(MAGIC, end)
    return found
