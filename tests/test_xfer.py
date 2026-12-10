import pytest

from nebula.adapters import xfer
from nebula.adapters.xfer import Container, XferError

SAMPLE = Container({"presetName": "Été", "product": "Serum2"}, {"Env0": {"plainParams": {"a": 0.5}}, "blob": b"\x00" * 5000})


def test_round_trip():
    again = xfer.parse(xfer.build(SAMPLE))
    assert again.doc == SAMPLE.doc
    assert again.meta["presetName"] == "Été"


def test_read_meta_does_not_need_a_valid_payload():
    blob = xfer.build(SAMPLE)
    assert xfer.read_meta(blob[:-10])["product"] == "Serum2"


@pytest.mark.parametrize("blob", [b"", b"CcnK" + b"\x00" * 60, xfer.MAGIC, xfer.MAGIC + b"\xff" * 8 + b"{}"])
def test_rejects_foreign_or_truncated_data(blob):
    with pytest.raises(XferError):
        xfer.parse(blob)


def test_rejects_truncated_payload():
    with pytest.raises(XferError):
        xfer.parse(xfer.build(SAMPLE)[:-10])


def test_find_all_returns_exact_bytes_despite_surrounding_data():
    first, second = xfer.build(SAMPLE), xfer.build(Container({}, {"x": 1}))
    found = xfer.find_all(b"FLhd junk" + first + b"\x02\x00\x00\x00" + second + b"trailer")
    assert [raw for _, raw in found] == [first, second]
