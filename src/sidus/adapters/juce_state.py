"""VST3 plugin state as saved by JUCE hosts (DawDreamer's save_state / load_state).

Layout: b"VC2!", u32 LE XML length, UTF-8 XML, NUL. The XML holds one JUCE-base64
text node per VST3 half: <IComponent> (processor) and <IEditController>.
JUCE's base64 is not RFC 4648: "<byte count>.<chars>", 6 bits per char, LSB first.
"""

from __future__ import annotations

import re
import struct

_MAGIC = b"VC2!"
_ALPHABET = ".ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+"
_VALUES = {c: i for i, c in enumerate(_ALPHABET)}


def encode_base64(data: bytes) -> str:
    chars = (len(data) * 8 + 5) // 6
    out = []
    for i in range(0, len(data), 3):
        group = int.from_bytes(data[i : i + 3], "little")
        out.append(_ALPHABET[group & 63] + _ALPHABET[group >> 6 & 63] + _ALPHABET[group >> 12 & 63] + _ALPHABET[group >> 18])
    return f"{len(data)}." + "".join(out)[:chars]


def decode_base64(text: str) -> bytes:
    size, _, body = text.partition(".")
    out = bytearray()
    for i in range(0, len(body), 4):
        group = 0
        for shift, char in enumerate(body[i : i + 4]):
            group |= _VALUES[char] << (6 * shift)
        out += group.to_bytes(3, "little")
    return bytes(out[: int(size)])


def read(state: bytes) -> dict[str, bytes]:
    if state[:4] != _MAGIC:
        raise ValueError("not a JUCE binary XML state")
    (length,) = struct.unpack_from("<I", state, 4)
    xml = state[8 : 8 + length].decode()
    return {tag: decode_base64(body) for tag, body in re.findall(r"<(IComponent|IEditController)>([^<]*)</\1>", xml)}


def write(component: bytes, controller: bytes | None = None) -> bytes:
    """`controller` is None for a synth that keeps everything in its processor half."""
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?> <VST3PluginState>'
        f"<IComponent>{encode_base64(component)}</IComponent>"
        + (f"<IEditController>{encode_base64(controller)}</IEditController>" if controller is not None else "")
        + "</VST3PluginState>"
    ).encode()
    return _MAGIC + struct.pack("<I", len(xml)) + xml + b"\x00"
