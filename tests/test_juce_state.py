import os

import pytest

from nebula.adapters import juce_state


@pytest.mark.parametrize("size", [0, 1, 2, 3, 4, 5, 1000, 1001, 1002])
def test_base64_round_trip(size):
    data = os.urandom(size)
    assert juce_state.decode_base64(juce_state.encode_base64(data)) == data


def test_state_round_trip():
    state = juce_state.write(b"processor bytes", b"controller bytes")
    assert juce_state.read(state) == {"IComponent": b"processor bytes", "IEditController": b"controller bytes"}
    assert juce_state.write(*juce_state.read(state).values()) == state


def test_rejects_foreign_data():
    with pytest.raises(ValueError):
        juce_state.read(b"nope")


def test_state_without_a_controller_half():
    assert juce_state.read(juce_state.write(b"all in one")) == {"IComponent": b"all in one"}
