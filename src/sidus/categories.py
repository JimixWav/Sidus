"""Guess what kind of sound a preset is from its tags, its name and its folders.

The name is read before the folders, unlike the first draft of PLAN.md: sound packs
and user folders mix types, while names usually carry an explicit prefix. Figures in
NOTES.md.
"""

from __future__ import annotations

import re
from typing import NamedTuple

TYPES = ("bass", "lead", "pad", "pluck", "keys", "fx", "perc", "seq", "chord", "other")

# Serum's tags say how a sound is made, not what it is. "Arp" only means that the
# arpeggiator is on, which is true of many basses.
TECHNICAL_TAGS = frozenset(
    "arp clip custom-tuning embedded-data granular kb-span mono multisample poly preview sample spectral wavetable".split()
)

# Whole words, matched anywhere, whatever their case.
_WORDS = {
    "bass": "bass basses bassy 808 reese reeses reeser foghorn foghorns foghorny growl growls growler grot"
    " sub subs lowend neuro wub wubdub wobble wob womp",
    "lead": "lead leads hoover screech screecher screamer",
    "pad": "pad pads atmo atmos ambient soundscape choir string strings drone vox",
    "pluck": "pluck plucks plucked mallet guitar",
    "keys": "key keys keyboard claviers piano epiano rhodes organ bell bells glockenbells",
    "fx": "fx sfx riser risers downer downlifter uplifter lazer laser sweep whoosh woosh glitch",
    "perc": "drum drums drumkit drumset perc percs percussion kick kicks snare snares hat hats hihat"
    " clap claps tom shaker rim ride woodblock cymbal",
    "seq": "arp arps arpeggio seq sequence loop",
    "chord": "chord chords stab stabs",
    "other": "synth synths brass horn orchestral orchestra woodwind vocal instrument template",
}
# Abbreviations, only trusted at the start of a name ("PL - Glass", "bs_uk") or between
# underscores ("BOS_PL_Vocal"), and in capitals unless an underscore follows.
_CODES = {
    "bass": "BA BS BSs RS RE FG GR FR MDL",
    "lead": "LD HV",
    "pad": "PD PA SC ST STR VOX",
    "pluck": "PL GTR MAL",
    "keys": "KY EP PN OR BL",
    "fx": "FX",
    "perc": "DR KI SN HH HA TO KIT PR",
    "seq": "AR ARP SEQ SQ LOOP",
    "chord": "CH HIT",
    "other": "SY BR ORCH WIND INST INIT SerumFX",
}
_WORD_TYPE = {word: kind for kind, words in _WORDS.items() for word in words.split()}
_CODE_TYPE = {code: kind for kind, codes in _CODES.items() for code in codes.split()}

_STRETCHED = re.compile(r"([a-z])\1{2,}", re.IGNORECASE)  # "Screeeech", "Reeese"
_ARTISTS = re.compile(r"\bsub focus\b", re.IGNORECASE)  # not a sub bass
# "BSs" | "FX" in "FXTool" | "Box", "Bell" in "BoxBell" | "BASS" | "808"
_TOKEN = re.compile(r"[A-Z]{2,}s(?![A-Za-z])|[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")


class Category(NamedTuple):
    kind: str | None  # one of TYPES, None when nothing hints at a type
    raw: str  # the tag, word or folder that decided
    source: str  # tag | name | folder | none


def _from_words(text: str) -> tuple[str, str] | None:
    """First word that names a type. "other" words only count when alone: a "Synth
    Bass" is a bass."""
    tokens = _TOKEN.findall(_STRETCHED.sub(r"\1\1", text))
    hits = [(_WORD_TYPE[t.lower()], t) for t in tokens if t.lower() in _WORD_TYPE]
    return next((hit for hit in hits if hit[0] != "other"), hits[0] if hits else None)


def _from_name(name: str) -> tuple[str, str] | None:
    name = _ARTISTS.sub("", name).strip()
    prefix = re.match(r"\[?([A-Za-z]+)(?=[\s_\-\]\d]|$)", name)
    if prefix and prefix[1] in _CODE_TYPE:
        return _CODE_TYPE[prefix[1]], prefix[1]
    parts = name.split("_")
    if len(parts) > 1 and parts[0].islower() and parts[0].upper() in _CODE_TYPE:
        return _CODE_TYPE[parts[0].upper()], parts[0]
    for part in parts:
        if len(parts) > 1 and part in _CODE_TYPE:
            return _CODE_TYPE[part], part
        hit = _from_words(part)
        if hit and hit[0] != "other":
            return hit
    return _from_words(name)


def _from_folder(folder: str) -> tuple[str, str] | None:
    """Deepest folder that names a single type ("Lead - Chords - Pad" names three)."""
    for part in reversed(folder.split("/")):
        hits = {_WORD_TYPE[t.lower()] for t in _TOKEN.findall(part) if t.lower() in _WORD_TYPE}
        hits = hits - {"other"} or hits
        if len(hits) == 1:
            return hits.pop(), part
    return None


def classify(name: str, folder: str = "", tags: list[str] = (), title: str = "") -> Category:
    """`folder` excludes the pack name. `title` is the name stored inside the file,
    used last because it is often an older working name."""
    for tag in tags:
        if tag.lower() not in TECHNICAL_TAGS and (hit := _from_words(tag)):
            return Category(*hit, "tag")
    if hit := _from_name(name):
        return Category(*hit, "name")
    if hit := _from_folder(folder):
        return Category(*hit, "folder")
    if hit := _from_name(title):
        return Category(*hit, "name")
    return Category(None, "", "none")
