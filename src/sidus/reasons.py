"""Render reasons (`renders.reason`, in English) as shown to the user, in French."""


def french(reason: str) -> str:
    for english, translation in {
        "silent": "muet",
        "invalid audio: NaN or infinite samples": "audio invalide",
        "missing file": "fichier introuvable",
        "parameters differ after loading": "paramètres différents après chargement",
        "sounds like the init preset": "presque identique à l'init",
        "runaway level": "niveau anormal",
        "timeout after": "délai dépassé :",
        "worker died": "Serum a planté",
        " dB apart": " dB d'écart",
        " peak)": " de crête)",
    }.items():
        reason = reason.replace(english, translation)
    return reason
