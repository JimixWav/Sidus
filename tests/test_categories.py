import pytest

from nebula.categories import TYPES, Category, classify


@pytest.mark.parametrize(
    "name, kind, raw",
    [
        ("BA - 303 Reality", "bass", "BA"),
        ("BSs - Foghorny", "bass", "BSs"),
        ("LD_Horndog", "lead", "LD"),
        ("PD Staggered Sounds", "pad", "PD"),
        ("PLUCK - Deals", "pluck", "PLUCK"),
        ("KI_DnB_1", "perc", "KI"),
        ("bs_uk_say_my_name", "bass", "bs"),
        ("SQ Bass Riser [FN]", "seq", "SQ"),  # Serum 1 factory names
        ("PR Kicking [CFA]", "perc", "PR"),
        ("SY - Magic Chords", "other", "SY"),  # an explicit prefix beats any later word
        ("ZC - Pad 01", "pad", "Pad"),
        ("DNBA_Discord - BASS 04", "bass", "BASS"),
        ("RKU_BT6_bass_lead_reese_sawz", "bass", "bass"),  # first word wins
        ("BOS_BA_Cyber_Stab", "bass", "BA"),
        ("MO_WS_DR_Kick_Dirty", "perc", "DR"),
        ("Reese1", "bass", "Reese"),
        ("Music_BoxBell", "keys", "Bell"),
        ("Somebody_Screeeech", "lead", "Screech"),
        ("Galloping_Synth", "other", "Synth"),
        ("Chill_Synth_Bass", "bass", "Bass"),  # "synth" only counts when alone
        ("[BS] CookingBiscuit", "bass", "BS"),
    ],
)
def test_type_from_the_name(name, kind, raw):
    assert classify(name) == Category(kind, raw, "name")


@pytest.mark.parametrize(
    "name",
    [
        "Arcadia",
        "Sub Focus - Solar System",  # an artist, not a sub bass
        "Padlock",  # words are never matched inside other words
        "To The Moon",  # "TO" (tom) needs capitals
        "FOR THE KI",  # codes only count as a prefix or between underscores
        "",
    ],
)
def test_names_without_a_hint(name):
    assert classify(name) == Category(None, "", "none")


@pytest.mark.parametrize(
    "folder, kind, raw",
    [
        ("Bass/Reese", "bass", "Reese"),
        ("Basses/UK", "bass", "Basses"),  # the deepest folder says nothing, its parent does
        ("Synths:Leads", "lead", "Synths:Leads"),
        ("Lead - Chords - Pad", None, ""),
        ("Part 1", None, ""),
    ],
)
def test_type_from_the_folder(folder, kind, raw):
    assert classify("Arcadia", folder) == Category(kind, raw, "folder" if kind else "none")


def test_the_name_wins_over_the_folder():
    assert classify("PA_Jungle_Pad", "Claviers").kind == "pad"


def test_a_genre_tag_wins_but_technical_tags_are_ignored():
    assert classify("BA - Growler", tags=["Mono", "Pluck"]) == Category("pluck", "Pluck", "tag")
    assert classify("BA - Growler", tags=["Arp", "Wavetable"]) == Category("bass", "BA", "name")


def test_the_inner_title_is_only_a_last_resort():
    assert classify("Pure", "Cinematic", title="PLUCK - Pure").kind == "pluck"
    assert classify("PD - Pure", title="PLUCK - Pure").kind == "pad"


def test_every_rule_gives_a_known_type():
    from nebula import categories

    assert {*categories._WORD_TYPE.values(), *categories._CODE_TYPE.values()} <= set(TYPES)
