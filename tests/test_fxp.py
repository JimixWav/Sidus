import struct
import zlib

import pytest

from nebula.adapters import fxp
from nebula.adapters.base import NotAPreset


def make_fxp(title=b"BA - Test", author=b"me", description=b"", plugin=fxp.SERUM_ID) -> bytes:
    chunk = bytearray(21524)
    chunk[18848 : 18848 + len(author)] = author
    chunk[18896 : 18896 + len(description)] = description
    body = zlib.compress(bytes(chunk))
    return struct.pack(">4sI4sI4sII28sI", b"CcnK", 52 + len(body), b"FPCh", 1, plugin, 1, 1, title, len(body)) + body


def test_reads_the_text_fields():
    blob = make_fxp(title=b"BA - Test\x00junk", author=b" Caster ", description="Été".encode())
    assert fxp.read(blob) == {"title": "BA - Test", "author": "Caster", "description": "Été"}


def test_text_that_is_not_utf8_is_still_readable():
    assert fxp.read(make_fxp(author="Été".encode("latin-1")))["author"] == "Été"


@pytest.mark.parametrize("blob", [b"", b"XferJson\x00" * 10, make_fxp(plugin=b"XfsY"), make_fxp(plugin=b"cjs3")])
def test_files_of_other_plugins_are_not_presets(blob):
    with pytest.raises(NotAPreset):
        fxp.read(blob)


def test_a_damaged_serum_preset_is_an_error_not_a_foreign_file():
    with pytest.raises(fxp.FxpError):
        fxp.read(make_fxp()[:-10])


def test_chunk_is_the_exact_state_between_header_and_end():
    blob = make_fxp()
    assert fxp.chunk(blob + b"trailing junk") == blob[60:]


def test_source_files_are_normalised_and_keep_their_position():
    settings = bytearray(21524)
    settings[15368 : 15368 + 20] = b"\\Analog\\Saw.wav\x00junk"
    settings[16392 : 16392 + 9] = b"Rain.wav\x00"
    assert fxp.source_files(bytes(settings)) == ["/Analog/Saw.wav", "", "Rain.wav"]


def test_inflate_ignores_the_embedded_audio_after_the_settings():
    assert fxp.inflate(zlib.compress(b"settings") + zlib.compress(b"wavetable") + b"\x00" * 4) == b"settings"
