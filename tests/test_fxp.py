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
