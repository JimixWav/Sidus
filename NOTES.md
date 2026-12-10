# NOTES : journal des découvertes

## 2026-12-11, phase 0 : Serum 2 sans interface

### Environnement
- Apple M1 Pro, macOS 27.2.1, Python 3.12.16 arm64 (`.venv`). Le `python3` du système est en 3.15,
  pour lequel DawDreamer 0.9.0 n'a pas de wheel.
- Serum 2 2.1.5 (VST3 et AU, x86_64 + arm64). Vital 1.5.5. FL Studio 26.2.1.5722 (lu dans les `.fst`).
- Bibliothèque : 1 034 `.SerumPreset` (dont 62 avec l'extension en minuscules `.serumpreset`) et
  626 `.fxp` (Serum 1), soit 1 660. Preuve : `find … -type f` compté par extension.
  Conséquence pour la phase 1 : le scan doit ignorer la casse de l'extension.

### Méthode retenue
DawDreamer 0.9.0 + VST3, état découpé en deux conteneurs. `pedalboard` et la version AU n'ont pas
été essayés : le premier choix a fonctionné.

| Essai | Résultat |
|---|---|
| Chargement du VST3, son init | OK, 0,2 à 0,4 s, 2 623 paramètres, fondamentale mesurée à 131 Hz pour MIDI 48 |
| Document complet du preset donné aux deux moitiés | Refusé SANS erreur, l'init reste en place |
| État d'un `.fst` suivi d'octets de FL | Refusé SANS erreur |
| État d'un `.fst` découpé à l'octet près | OK |
| `.SerumPreset` découpé par clés | OK sur les 12 presets de l'échantillon |
| `.fxp` (Serum 1), 3 fichiers | Refusé, voir plus bas |

Temps par preset, processus neuf compris : 0,6 à 0,9 s en général, 1,6 s et 4,4 s pour deux presets
qui embarquent des données (CBOR de 4 Mo et 18 Mo).

Validation à l'oreille : l'utilisateur a comparé les 5 presets jugés avec FL Studio le 2026-12-11,
« ça sonne pareil ».

### Format `.SerumPreset` (complète RESEARCH.md)
- En-tête conforme à RESEARCH.md. `hash` = md5 de la trame zstd. Vérifié sur 12 presets et 2 `.fst`.
- Clés de l'en-tête JSON : `fileType`, `hash`, `presetAuthor`, `presetAuthorLocked` (facultatif),
  `presetComment` (facultatif), `presetDescription`, `presetName`, `product`, `productVersion`,
  `tags`, `url`, `vendor`, `version`.
- `tags` décrit la technique (`Wavetable`, `Sample`, `Mono`, `Poly`, `Embedded-Data`,
  `Custom-Tuning`, `Preview`), pas le genre, sur les 10 presets lus. En phase 1, le type viendra
  donc surtout des dossiers et des noms. Piste : `System/presets.db` a des tables `Tags` et
  `Presets_Tags` (contenu non examiné).
- Les wavetables d'usine sont référencées par chemin relatif (`S2 Tables/Analog/SynStringSaw.wav`).

### État VST3 de Serum 2
- Deux conteneurs XferJson, `"component":"processor"` (164 clés à l'init) et `"controller"` (59).
- L'état init lu par DawDreamer a les mêmes hash que `fl_templates/serum2_init.fst`
  (`738ef1a9…` et `e320e436…`) : FL enregistre le même état, sans le transformer.
- Clés du processeur absentes de l'init, présentes seulement si la fonction est utilisée :
  `tuningName`, `tuningData`, `lfoPointModAssignments`. Découper avec les seules clés de l'init les
  perd en silence. Le code refuse un preset qui contient une clé inconnue.
- Le champ `version` DANS le document doit rester celui du preset. Forcé à 11, Serum ne migre pas
  les vieux presets (version 3 à 6) : `kParamVoiceStealRestart` et d'autres valeurs changent.
  Le `version` de l'en-tête n'a pas eu d'effet visible.
- Contrôle d'application : on relit l'état après chargement et on compare nom et paramètres.
  Aucun écart sur les 7 presets et le `.fst` du rapport. Un interrupteur peut être écrit `1.0` ou `"On"`.

### `.fst` de FL Studio (utile en phase 5)
- Chaque conteneur y est précédé d'un u32 puis de sa longueur en u64 LE.
  Reese : `03000000 c425000000000000` (9 668 octets), puis `02000000 5007000000000000` (1 872 octets).
- `selectedPresetPath` (contrôleur) contient le chemin absolu du preset d'origine.

### `.fxp` de Serum 1 : non résolu
- `CcnK` / `FPCh` / `XfsX`, chunk zlib à l'octet 60 (172 736 octets une fois décompressé pour le Reese).
- Essayé : fichier entier, chunk, chunk décompressé, enveloppe `VstW`, `load_preset`. L'état de
  Serum 2 ne change jamais. `moduleinfo.json` ne déclare pas de compatibilité avec Serum 1.
  Commande : `.venv/bin/python data/work/probe_fxp_and_tails.py` (sous `sandbox-exec`).
- On a un couple avant/après : `RKU_BT6_bass_lead_reese_sawz.fxp` et `Serum2_ReeseBass.fst`.

### Rendu
- Un Serum fraîchement chargé part toujours du même hasard : deux processus neufs donnent un audio
  identique au bit près. Enchaîner les presets dans un même processus fait varier le résultat
  (jusqu'à 6,6 dB de distance spectrale sur `PL - Glowing Pluck`). Un processus par preset rend
  donc les rendus reproductibles, pour moins d'une seconde dans la plupart des cas.
- La chauffe de 1 s n'a pas changé le niveau de façon visible, on la garde par sécurité.
- Relâchement : à 2 s, `PD - Big Analog Pad` est encore à -42 dBFS (tenue à -27). Il passe sous
  -60 dBFS vers 4 s. Les queues de pads sont donc coupées par le protocole v0.
- Des presets dépassent 0 dBFS (kick à +6 dBFS) : les rendus sont en WAV flottant.

### Sécurité
- Les rendus tournent sous `sandbox-exec`, écriture interdite dans `/Library/Audio` et les autres
  dossiers de `[safety]`. Vérifié : écriture, renommage et suppression refusés (tests/test_render.py).
- Taille et date des 8 469 fichiers de la bibliothèque, des préférences et de la licence de Serum :
  identiques avant le premier chargement et après le dernier rendu.

### Licences des sources
- serum2vital (GPL-3.0) : principe du découpage, code réécrit. DawDreamer (GPL-3.0) est une
  dépendance : à prendre en compte pour la licence de l'app en phase 7.
- serum-preset-packager : aucune licence détectée, aucun code repris.
