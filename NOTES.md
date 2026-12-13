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

### `.fxp` de Serum 1 : refusés par Serum 2 (résolu ensuite avec Serum 1, voir plus bas)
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
  (Vrai sur une machine au repos. Sous charge, voir la phase 2.)
- La chauffe de 1 s n'a pas changé le niveau de façon visible, on la garde par sécurité.
- Relâchement : à 2 s, `PD - Big Analog Pad` est encore à -42 dBFS (tenue à -27). Il passe sous
  -60 dBFS vers 4 s. Les queues de pads sont donc coupées par le protocole v0 (4 s depuis la phase 2).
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

## 2026-12-11, phase 1 : index Serum 2

Commandes : `.venv/bin/python -m sidus.index` (mise à jour, `--full` pour tout relire) et
`.venv/bin/python scripts/phase1.py` (index complet, contrôles et `data/reports/phase1.html`).

### Résultat
- Bibliothèque Serum 2 (chiffres de cette section) : 1 660 fichiers = 1 655 presets en base + 5 écartés.
  Aucun fichier illisible. 64 sans type. L'usine de Serum 1 a été ajoutée ensuite, voir plus bas.
- 1 653 `indexed` (1 032 `.SerumPreset` et 621 `.fxp`) et 2 `unsupported`, des presets d'effet
  (`"product": "Serum2FX"`, dans `Factory/Template`).
- Les `.fxp` ont d'abord été `unsupported`, puis `indexed` une fois Serum 1 validé (voir plus bas).
  `--full` a changé ces 621 lignes et gardé tous les `id` (même empreinte `id` + `path` avant et après).
- Écartés, à la demande de l'utilisateur, car Serum ne peut pas les charger : 3 `.fxp` de l'effet
  SerumFX (`XfsY`, pack Moonboy) et les 2 `PL_Phonk_Bell_JH`, faits pour d'autres plugins
  (`ETRV` et `cjs3`).
- Lecture complète : 1,5 s avec le rapport. Second passage : 0,1 s, rien à refaire.
- Taille et date des 8 469 fichiers de la bibliothèque identiques avant et après.

### `System/presets.db` de Serum 2
- Tables `Presets`, `Locations`, `Tags`, `Presets_Tags`, `UserData` (notes). `location` + `name` +
  `file_ext` retrouve 1 658 fichiers sur 1 660 (les 2 `PL_Phonk_Bell_JH` n'y sont pas).
- `Tags` ne contient que de la technique : les 13 tags des en-têtes, plus `S1`, `S2` et `SerumFX`.
- `Presets.category` (Bass, Pad, Pluck…) est remplie pour 1 171 presets. Elle suit presque toujours le
  préfixe du nom (`BA` → Bass, `PL` → Pluck) et n'existe pas dans l'en-tête des fichiers. Elle sert
  donc de corrigé pour nos règles, pas de source.
- Ouverture avec `?mode=ro&immutable=1` : la date du dossier `System/` ne change pas.

### Règles de type
- Accord avec Serum sur les 1 168 presets comparables : 1 161 avec le nom avant le dossier, 1 118 dans
  l'ordre inverse. Les dossiers mélangent les types (`User/Claviers` contient des pads, des arpèges et
  des accords). D'où le changement d'ordre dans PLAN.md.
- Les 7 écarts sont discutables plutôt que faux (`Brass Stab 1` : Brass pour Serum, `chord` ici).
- Le tag `Arp` veut dire que l'arpégiateur est allumé, pas que le preset est une séquence : il est
  ignoré comme les autres tags techniques.
- Le nom retenu est celui du fichier, comme dans Serum. Le titre interne diffère souvent
  (171 `.SerumPreset`) et ne sert qu'en dernier recours.

### Format `.fxp` de Serum 1 (complète la phase 0)
- En-tête de 60 octets, gros-boutiste : `CcnK`, taille, `FPCh`, version, identifiant du plugin, version du
  plugin, nombre de paramètres, nom sur 28 octets, longueur du chunk. Puis le chunk zlib, sans
  octet en trop, intact sur les 621 fichiers.
- Taille décompressée : 172 736 (512 fichiers), 28 232 (73), 33 872 (24) ou 21 524 (12) octets.
- Dans le chunk décompressé : auteur à l'octet 18 848 (48 octets), description à 18 896 (128 octets).
  Vérifié contre `presets.db` : identiques sur les 621 fichiers.

### Serum 1
- Installé par l'utilisateur le 2026-12-11 (`Serum.vst3`, `Serum.vst`, `Serum.component`). Le rendu est
  décrit dans la section suivante.
- L'installation a créé `/Library/Audio/Presets/Xfer Records/Serum Presets/`, avec 458 `.fxp` d'usine.
- Ajoutés à l'index à la demande de l'utilisateur : `pack` = `Serum 1 Factory`, `id` 1656 à 2113, tous
  `indexed`, 7 sans type. Aucun doublon avec la bibliothèque Serum 2 (ni sha1, ni nom). Les 1 655 lignes
  précédentes sont restées identiques, colonne par colonne.
- Total de l'index : 2 113 presets, dont 2 111 prêts (1 032 `.SerumPreset` et 1 079 `.fxp`), 71 sans type.
- Préfixes propres à cette usine : `SQ` (séquence) et `PR` (percussion). `MID`, `SAW` et `VC` restent sans
  type, faute de sens clair.
- `plugin` vaut `serum2` pour toutes les lignes. C'est l'extension qui décide du moteur de rendu.

## 2026-12-11, Serum 1 pour les `.fxp`

Validation à l'oreille : l'utilisateur a comparé les 6 presets jugés de `data/reports/serum1_fxp.html`
avec Serum 1 dans FL Studio le 2026-12-11, « ça donne bien ».
Code : `adapters/serum1.py`. `Serum2Adapter.render` envoie les `.fxp` à Serum 1 et le reste à Serum 2.
Après intégration, les 17 rendus de référence (phase 0 et Serum 1) sont identiques au bit près.

- Serum 1.368, installé par l'utilisateur : VST3, VST2 et AU, x86_64 + arm64. Chargement sans interface
  en 0,5 s, aucune fenêtre bloquante, fondamentale mesurée à 131 Hz pour MIDI 48.
- **Le chunk d'un `.fxp` (octet 60, longueur en u32 BE à l'octet 56) est l'état `IComponent` du VST3 de
  Serum 1, sans conversion.** Même début `78 01 ed 9d`. Il suffit de l'envelopper dans l'état JUCE ;
  Serum 1 n'a pas de bloc `IEditController`.
- Les 621 `.fxp` d'identifiant `XfsX` ont été chargés un par un avec relecture de l'état : aucun refus.
  Commande : `.venv/bin/python data/work/serum1/names.py` sous `sandbox-exec`.
- Contenu du chunk : une trame zlib (réglages), une seconde trame zlib (wavetables et bruits embarqués),
  puis 4 octets non identifiés. Réglages : 172 736 octets, ou 21 524 / 28 232 / 33 872 dans les anciens
  formats, que Serum 1 convertit au chargement.
- Noms de fichiers dans les réglages, terminés par NUL : oscillateur A à 15368, B à 15880, bruit à 16392.
- 4 presets perdent leur fichier de bruit (nom vidé à la relecture) : `PL_Music_box`,
  `BASS - Space Lazer 1`, `PAD - TRINITY 1`, `KY Shopping at Night`. Pour les deux presets Moonboy, le
  fichier existe dans `Serum 2 Presets/Noises/`, sans le sous-dossier attendu. Les deux autres sont
  introuvables sur le disque (`mdfind`). Le rendu aboutit quand même : `read_back.lost_files` les signale.
- Accordage embarqué (texte AnaMark) : 8 presets, dont 3 réellement désaccordés de -31,8 cents (La 432 Hz) :
  `BASS - Sublime`, `PLUCK - Night`, `RKU_BT6_bass_lead_reese_sawz`. Serum 1 l'ignore quand l'état est
  injecté : fondamentale du Reese à 32,73 Hz, contre 32,14 Hz avec l'état Serum 2 enregistré par FL.
- Même Reese, Serum 1 contre Serum 2 : 1,8 dB de distance spectrale, pour 3,9 dB de variation propre.
- Environ 1,3 s par preset en processus neuf. Deux processus neufs donnent un audio identique.
- Taille et date des fichiers des deux bibliothèques, des préférences et des licences : inchangées.

## 2026-12-11, phase 2 : rendu de la bibliothèque

Commandes : `.venv/bin/python -m sidus.batch` (rend ce qui manque ou a changé ; `--retry-failed`,
`--verify N`) et `.venv/bin/python scripts/phase2.py sample|fifty|full` (contrôles et rapports).

### Résultat
- 2 111 presets : 2 100 `ok` (99,5 %), 9 `flagged`, 2 `failed`. 920 Mo de FLAC 24 bits.
- Durée réelle : 517 s de rendu en tout (19 s pour 50, 88 s pour 350, 410 s pour 1 711), soit 0,24 s par
  preset avec 8 workers. Contrôle de 200 presets refaits un par un : environ 6 min.
- Contrôle : aucun écart sur les `.SerumPreset`. 6 `.fxp` diffèrent, dans leur variation normale (voir plus bas).
- Taille et date des 9 882 fichiers surveillés (deux bibliothèques, réglages et licences) : inchangées.
- `failed`, muets : `KIT - Auxillary Kit` et `Neurofunk_Kit_01`. Ce sont des kits de batterie sans échantillon
  sur la note 48. Le premier sonne en 60 et 72, le second en 36.
- `flagged`, fichier introuvable : les 4 `.fxp` déjà connus, plus `BA_-_Doomed`, `BA_-_Feeder`,
  `BA_-_Rotten_Reese` et `SN - Snare 03`.
- `flagged`, presque identique à l'init : `BK-72 - Serum - Lead 2` (0,4 dB). Le suivant est à 2,7 dB, le seuil
  de 1 dB sépare donc bien ce cas.

### Protocole v1
- Relâchement de 4 s au lieu de 2 et pause de 0,5 s avant la chauffe. Les 4 premières secondes restent
  identiques au bit près sur 8 rendus de référence (7 de la phase 0, 1 de Serum 1).
- 225 presets dépassent encore -60 dBFS à la fin (colonne `tail_dbfs`), dont 35 au-dessus de -30 dBFS une fois
  le volume réglé.
- Volume : -18 LUFS (BS.1770, réécrit dans `measure.py`, vérifié sur la sinusoïde de 997 Hz), crête limitée à
  -1 dBFS. 282 presets restent plus de 0,5 dB sous la cible à cause de leurs crêtes.
  Les constantes des deux filtres viennent de libebur128 (licence MIT vérifiée), le code est réécrit.
- 389 presets dépassent 0 dBFS à la sortie de Serum (jusqu'à +12). Ce n'est pas un défaut : le rendu est en
  flottant. Les crêtes plates ne prouvent rien non plus : une sub propre en a 1 136.

### Serum 2 rend faux sous charge, sans erreur
- Avec 9 rendus en parallèle, `PD - Big Analog Pad` sort parfois 4,8 dB trop bas, hors de sa variation normale
  (12 prises entre -29,1 et -28,0 dBFS, contre -33,9), alors que la relecture d'état est parfaite. Serum finit
  de charger en arrière-plan.
- Sans pause : 5 rendus faux sur 40. Avec au moins 0,3 s avant la chauffe : 0 sur 120. Sans charge, la pause ne
  change rien (23 presets sur 23 identiques) : les rendus validés en phases 0 et 1 sont complets.
- Serum 1 change aussi de tirage sous charge, et la pause n'y suffit pas toujours, mais le résultat reste dans
  la variation normale du preset. Vérifié sur les 6 écarts du contrôle, avec 10 prises chacun : le plus fort est
  de 1,5 LU (`PAD - Apex`), pour 2,5 LU de variation propre.
- Débit sur l'échantillon : 1,22 s par preset avec 1 worker, 0,32 avec 4, 0,24 avec 6, 0,21 avec 8, 9 ou 10.
  Mémoire : 250 à 550 Mo par processus en général, 2,7 Go au plus.

### Format `.SerumPreset`, clés facultatives
- 94 presets ont des clés absentes de l'init. On sait à quelle moitié elles appartiennent en les donnant à
  chacune et en relisant l'état : la mauvaise moitié les perd sans erreur.
  - Processeur : `killEnvsGracefullyCompat` (63 presets), `clampMasterTuningModulation` (23),
    `forceMonoVelocityLegato` (23), `granularUnisonModOscCompat` (6), `oscProcessOrderCompat` (1),
    `noteCurveTuningCompat` (1).
  - Contrôleur : `presetAuthorLocked` (14), `midiMap` (7).
- `FXDistortion/kParamFreq` est converti par Serum au chargement des presets de version 6 ou moins : toujours
  x 0,93567, sur 238 valeurs de 198 presets. Aucun cas à partir de la version 7. Seules les valeurs 0 et 1 ne
  bougent pas. C'est le seul paramètre de la bibliothèque qui change au chargement.
- Serum 2 signale un fichier absent sur `stderr` (`can't open <chemin>: 2`), jamais dans son état. Un chemin
  introuvable n'est pas forcément un son perdu : 46 presets embarquent les données (`embeddedWTData`,
  `embedded_audio`, `embeddedIR`, `embeddedNoiseData`).

### Essai de carte avant la phase 3 (jetable, 399 presets)
- **`laion/larger_clap_music` est publié sans entraînement** : `batch_norm` à 0 et 1 exactement, ressemblance
  moyenne de 1,00 entre tous les sons. Ne pas l'utiliser. `laion/larger_clap_music_and_speech` (776 Mo,
  Apache 2.0, révision `195c3a3e`) est sain. Il est dans `data/models/`.
- Voisins du même type, sur 5 : 58 % avec CLAP, 40 % avec le spectre et l'enveloppe seuls, 22 % au hasard.
  Couper le silence de fin ne change presque rien (57 % sans).
- Validation à l'oreille : l'utilisateur a jugé les voisins de l'onglet « Avec CLAP » convaincants le 2026-12-11.
- 16 s pour 399 sons sur le GPU (`mps`). Scripts dans `data/work/trial_map/`, page `data/reports/trial_map.html`.
- `torch`, `transformers`, `umap-learn` et `scikit-learn` sont installés dans `.venv/`, mais pas encore déclarés
  dans `pyproject.toml` : à faire en phase 3.

## 2026-12-11, phase 3 : la carte

Commandes : `.venv/bin/python -m sidus.analyze` (empreintes des rendus nouveaux ou modifiés, puis voisins, carte
et types devinés ; `--full` ; `--search "dark drone"`), `.venv/bin/python scripts/phase3.py types` (mesures) et
`.venv/bin/python scripts/phase3.py map` (page `data/reports/map.html`).

### Résultat
- 2 109 presets sur la carte : 2 100 `ok` et 9 `flagged`, affichés avec une marque et leur raison. Les 2 kits muets
  n'y sont pas.
- Validation à l'oreille : sur 10 presets tirés au hasard dans toute la bibliothèque, l'utilisateur a jugé les voisins
  convaincants le 2026-12-11.
- Zones visibles sur la carte : basses, pads et percussions nettement séparés, plucks et claviers regroupés en bas.
  Leads, effets et accords sont dispersés.
- Premier passage complet : 87 s, dont 75 s d'empreintes sur le GPU. Passage suivant : 12 s, aucune empreinte refaite.
- Voisins du même type, sur 5 : 62 % dans l'espace complet, 58 % sur la carte 2D, 22 % au hasard (hors `other`).
  Par type : basses 82 %, percussions 78 %, pads 68 %, séquences 54 %, plucks 44 %, leads 39 %, claviers 36 %,
  effets 27 %, accords 9 % (26 presets seulement).
- Réglages UMAP : 18 combinaisons essayées (`n_neighbors` 15 à 60, `min_dist` 0,05 à 0,4, ancien et nouveau calcul).
  Presque aucune différence : 53 à 57 % de presets du même type autour d'un point. Ceux de l'essai sont gardés.
- umap 0.6 va changer son calcul par défaut : `compatibility_layout` est donc fixé dans `config.toml`.

### Stockage
- `data/embeddings/serum2.npy` contient l'identifiant du preset, l'origine (rendu + révision du modèle) et l'empreinte
  côte à côte, dans un seul fichier remplacé d'un bloc.
- Tables `sounds` (descripteurs et position), `neighbours` (20 par preset) et `guesses`. La vue `preset_types` donne le
  type à utiliser, deviné ou non. `sidus.index --full` n'y touche pas.
- Le modèle est lu dans `data/models/`, réseau coupé (`HF_HUB_OFFLINE`).

### Types devinés
- Mesure sur les presets déjà typés, hors `other` (1 862) :

| Méthode | Bonnes réponses |
|---|---|
| Toujours « basse » | 41 % |
| Texte contre audio, 2 ou 3 phrases par type | 48 % (38 % avec une seule) |
| Vote des 9 voisins | 69 % |
| Vote des 9 voisins, pris dans d'autres packs | 63 % |

- Avec au moins 60 % des votes, les types devinés sont justes à 78-83 % pour `bass`, 84 % pour `pad` et 91-94 % pour `perc`
  (premier chiffre : autres packs seulement). `lead` (58-60 %), `keys` et `pluck` sont trop peu fiables, `seq` (72 %) est juste
  sous la limite de 75 % et `fx` n'a que 3 cas. Seuls les trois premiers sont écrits.
- Sur les 71 presets sans type, 44 deviennent des basses. Les 27 autres restent sans type. La mesure porte sur des presets
  au nom parlant : ceux-ci sont peut-être plus difficiles.

### Recherche par texte
- Mesure : part des 10 premiers résultats dont le nom contient le mot attendu, sur 19 recherches. 30 % avec les mots seuls,
  38 % avec « the sound of … », 43 % avec « This is a sound of …. », retenu.
- Très inégal : caisse claire et arpège 90 %, nappe 80 %, kick et chœur 70 %, mais 10 % pour piano électrique, orgue et cloches.

### Descripteurs
- Brillance (centre du spectre, compté en octaves), attaque (temps jusqu'à la moitié du niveau maximal) et durée (jusqu'à
  20 dB sous le maximum). Ils expliquent une ressemblance, mais ne servent pas à calculer les voisins.

## 2026-12-11, phase 4 : le plugin VST3

Nouveau cap validé par l'utilisateur : la carte devient un plugin VST3 ouvert dans FL Studio.
Commandes : `.venv/bin/python scripts/plugin.py build | test | install`.

### Outils et licences
- Seulement les outils en ligne de commande d'Apple (clang 21, Swift 6.4), ni Xcode ni CMake. Ils suffisent :
  JUCE 9.0.7 + CMake 4.5.1 + Ninja 1.13.2 (wheels PyPI dans `.venv/`) compilent le VST3 arm64 en 64 s
  (8 cœurs), sans erreur. Signature ad hoc posée par JUCE, `codesign -v --strict` passe.
- JUCE 9.0.7 (2026-12-07), `juce-9.0.7-osx.zip`, 59 Mo, sha256 `e343b056…8bbb` vérifié, dans `third_party/`
  (ignoré par git). Modules sous AGPLv3 ou licence JUCE 9 (Starter gratuite jusqu'à 20 000 $ par an).
  Utilisé ici sous AGPLv3 : rien à accepter, à trancher en phase 7. Le SDK VST3 est sous MIT depuis la 3.8.
- Le pont JavaScript de JUCE (`webview-interop`) n'est pas repris : `plugin/ui/bridge.js` réécrit les deux
  messages qu'il utilise (`__juce__invoke`, `__juce__complete`), lus dans `juce_WebBrowserComponent.cpp`.

### FL Studio et les plugins (manuel en ligne et binaire, en lecture seule)
- Les VST3 ne sont cherchés que dans les dossiers standard ; les chemins ajoutés à la main ne valent que pour
  les VST 1 et 2 (`envsettings_files.htm`). `~/Library/Audio/Plug-Ins/VST3` est un dossier standard
  (`basics_externalplugins.htm`), et `FLEngine_x64.dylib` contient les deux chaînes `/Library/Audio/Plug-Ins/VST3/`
  et `Library/Audio/Plug-Ins/VST3/`. Le dossier n'existait pas : créé à l'installation, sans mot de passe.
- FL a le droit `disable-library-validation` : un plugin signé ad hoc devrait se charger.
- « Smart disable » peut arrêter un plugin qui ne reçoit pas de notes (manuel) : la page d'essai affiche le
  nombre de blocs audio traités pour le voir.
- Une vue web (WKWebView) écrit son cache dans les dossiers de l'application hôte (`~/Library/WebKit/`,
  `~/Library/Caches/` sous l'identifiant de FL). La page n'utilise ni `localStorage` ni cookies : l'état
  et les favoris passent par le plugin.

### Glisser un preset vers Serum
- Serum 2 est fait avec VSTGUI et contient des classes `FileDropTarget` et `GlobalDropTarget` ; Serum 1 (JUCE)
  contient `FileDragAndDropTarget`. Seul le dépôt d'un `.SerumPack` est documenté : à essayer dans FL.
- Glisser un fichier hors d'une vue web : la page prévient le plugin, qui lance le glisser natif
  (`NativeDrag.mm`). AppKit exige l'événement souris de départ ; s'il manque, on en fabrique un. Le
  plugin rend ensuite un « bouton relâché » à la vue web, qui sinon croit le bouton toujours enfoncé.

### Carte stable (mesure jetable sur les vraies empreintes, rien n'a été écrit)
Retirer des presets, recalculer, puis les remettre. La carte fait 1 de large.

| Méthode | Déplacement des anciens points (médiane) | Même type autour d'un nouveau point (200 ajoutés) |
|---|---|---|
| Recalcul complet, 20 ajoutés | 0,11 | |
| Recalcul complet, 200 ajoutés | 0,56 | 51 % |
| Carte figée, nouveau point au milieu de ses 10 plus proches | 0 | 50 % |
| Carte figée, `umap.transform` | 0 | 49 % |
| Recalcul en partant des anciennes positions | 0,06 | 50 % |

Retenu : carte figée, nouveau point au milieu de ses 10 sons les plus proches (pondéré vers le groupe le
plus dense). Le recalcul à partir des anciennes positions sert au bouton « Réorganiser la carte ».

### Défaut trouvé par les tests
- « Stop » juste après un clic n'annulait pas le son en cours de chargement : il partait quand même.
  Corrigé (`PreviewPlayer::stop` annule aussi le son en attente), test « play then stop » ajouté.

### Essai dans FL Studio de l'étape 4a (2026-12-11)
- Verdict de l'utilisateur : « Tout fonctionne ». Étapes jouées : scan des plugins, canal du plugin, écoute de deux
  rendus par le mixeur avec le volume, saisie au clavier, glisser vers Serum, Finder, volume gardé à la réouverture.
- Preuves dans `data/logs/plugin.log` :
  - le scan « Verify plugins » de FL crée deux instances et ouvre puis ferme leur fenêtre (22:57:39 et 22:58:22) ;
  - « reese bass » arrive lettre par lettre, espaces et effacements compris : la vue web reçoit le clavier ;
  - deux glisser-déposer, `808 - Diesel` et `PD ArticWind [CFA]`, une fois chacun, tous deux
    « started from the window's event » : l'événement souris de la fenêtre suffit, celui qu'on fabrique au besoin n'a
    pas servi. Le `.fxp` n'apparaît qu'une fois : le dépôt sur Serum 2 n'est pas prouvé par le journal.
- Conséquence : l'essai 5a est réussi, un preset glissé depuis le plugin se charge dans Serum.

### Renommage en Sidus (2026-12-11, demandé par l'utilisateur)
- Le projet s'appelle Sidus. Paquet Python `sidus` (avant `nebula`), commandes `.venv/bin/python -m sidus.index`,
  `sidus.batch`, `sidus.analyze`, base `data/sidus.db` (fichier renommé, contenu identique), plugin `Sidus.vst3`.
- Codes VST3 changés (fabricant `Sids`, plugin `Smap`) : FL voit un nouveau plugin. Un projet qui contient l'ancien
  canal Nebula+ ne le retrouve plus ; seul le projet d'essai est concerné.
- Inchangés : le dossier du projet `nebula-plus` (le `.venv` et les autres sessions en dépendent), la clé
  `nebula-map-votes` des votes de la phase 3 dans le navigateur, les rapports déjà produits dans `data/reports/`.

### Signature du bundle
- JUCE signe le VST3, puis y ajoute `Contents/Resources/moduleinfo.json` : sur une compilation partie de zéro, le sceau
  est cassé (`codesign --verify --strict` : « a sealed resource is missing or invalid », « file added: …moduleinfo.json »).
  Le premier bundle installé n'était valide que parce qu'il venait d'une recompilation, où le fichier existait déjà.
  `scripts/plugin.py build` signe donc à nouveau (ad hoc) une fois le bundle complet, et `install` vérifie la signature.

## 2026-12-12, phase 4b : la carte dans le plugin

- `.venv/bin/python -m sidus.mapdata` écrit `data/plugin/map.json` (2 109 presets, 0,6 Mo, 0,1 s) : nom, pack,
  auteur, type (deviné ou non), synthé (extension du fichier), motif « à vérifier » en français, tags,
  brillance, attaque, durée, position et les 20 voisins gardés par l'analyse. Fichier remplacé d'un coup
  (`.partial` puis renommage). La page le demande à `/data/map.json`, le plugin le lit sur le disque à chaque
  ouverture de fenêtre : pas de recompilation quand la carte change.
- Le plugin ne lit jamais les tables de l'analyse : seule la base des presets (pour le chemin du fichier) et ce
  JSON. Les textes des motifs (`french`) passent de `scripts/phase2.py` à `src/sidus/reasons.py`.
- Favoris : `data/plugin/favourites.json`, écrit par le plugin. Chaque changement relit le fichier puis le
  remplace en une fois (fichier temporaire, renommage) : deux fenêtres Sidus ouvertes ne s'écrasent pas.
  Un fichier abîmé compte comme vide. Tests C++ dans `plugin/tests/main.cpp`.
- État de la page (couleurs, filtres, sélection, vue, historique) enregistré avec le projet FL par
  `saveUiState` : chaque canal Sidus garde le sien.
- Voisins filtrés : la page montre les 10 premiers des 20 voisins qui passent les filtres (synthé, type, pack,
  favoris). Avec un filtre étroit, il peut en rester moins de 10 : la page le dit.
- Glisser depuis la page : même code que la page de l'étape 4a, qui a marché dans FL (pas de
  `setPointerCapture`, seuil de 4 px). Un essai avec capture du pointeur n'a pas été tenté dans FL.
- Essai dans le navigateur (`data/reports/plugin-ui/index.html`, servi par `reports` ; la carte passe par le
  lien `data/reports/plugin-data` → `data/plugin`, le son par `sounds`) : clic, voisins, flèches, Entrée, ←,
  Espace, F, recherche (« reese » : 73 résultats, tous marqués sur la carte), filtres, mode clair et sombre,
  fenêtre de 640 × 440. Aucune erreur dans la console.

### Essai dans FL Studio de l'étape 4b (2026-12-12)
- Verdict de l'utilisateur : « Tout marche ». Le journal montre cinq glisser-déposer réussis depuis la nouvelle page
  (`BS - Dasub II`, `SAW Nirvana [AF]`, `BS_BrCnk1` deux fois, `SEQ - Night Raider`) et plusieurs ouvertures de
  fenêtre. Aucun `data/plugin/favourites.json` : les favoris n'ont pas été essayés dans FL.

## 2026-12-12, phase 4c : rafraîchir la carte depuis le plugin

### `sidus.refresh`
- Enchaîne index, rendu (4 à la fois, `[refresh]` de config.toml), analyse et export de la carte. Une seule
  exécution à la fois : verrou `flock` exclusif sur `data/plugin/refresh.lock`, tenu toute la vie du processus.
  Progression dans `data/plugin/refresh.json` (état, étape, fait/total, nouveaux presets), remplacé d'un coup.
- Lancé par le plugin avec `--background` : `os.setsid()` (FL peut quitter, le rafraîchissement continue) et
  `os.nice(10)` (le son de FL passe d'abord ; les rendus héritent de la priorité).
- Au-delà de 600 s estimées (moyenne des rendus passés / 4 + 20 s de modèle + 0,05 s par son), il s'arrête avant
  le rendu, état `confirm`, et attend `--yes`. Estimation pessimiste : les durées enregistrées viennent de rendus
  à 8 en parallèle. Sur l'échantillon : 24 s estimées pour 8 presets, 10 s réelles.
- Arrêt (bouton Arrêter = SIGTERM) : `render.stop_all()` tue les rendus en cours, qui tournent chacun dans leur
  propre groupe de processus (`start_new_session`), hors de portée d'un signal envoyé au nôtre. Essai réel sur
  l'échantillon : 4 rendus Serum en cours, arrêt en 1 s, aucun processus restant, 8 rendus gardés pour la reprise.
- Sans rien de nouveau, sur la vraie bibliothèque : 1,4 s, ni rendu ni modèle chargé, aucun point déplacé (positions
  comparées avant et après).

### Carte figée
- `sidus.analyze` garde désormais les points placés (`--layout keep`, par défaut). Un son nouveau ou modifié va à la
  moyenne pondérée de ses 10 plus proches sons déjà placés, centrée sur leur médoïde (mesure de la phase 4 :
  qualité égale au recalcul complet). `--layout full` repart de zéro ; un changement de modèle aussi, de fait.
- Problème vu sur l'échantillon (15 presets puis 8 de plus) : 4 percussions nouvelles tombaient exactement sur le
  même point, impossible de cliquer chacune. Correction : chaque nouveau point prend la place libre la plus proche
  de sa cible, sur une spirale (angle d'or), à au moins l'écart médian entre voisins de la carte (0,0066 sur la
  vraie carte, borné entre 0,002 et 0,01). Après correction, écart minimal de 0,01 sur la carte d'essai.
- Réorganiser (`--layout reorganise`) : UMAP repart des positions actuelles. Premier essai sur une copie de la base,
  avec les 500 passes par défaut : la moitié des points bougeait de plus de 0,11, 10 % de plus de 0,33. Cause :
  UMAP ramène chaque axe du départ entre 0 et 10 séparément, la carte s'étire puis dérive. Corrigé avec 200 passes
  et un recalage (rotation, échelle, translation, jamais de miroir) sur les positions de départ : médiane 0,021,
  90 % sous 0,041, quelques points mal placés vont plus loin (max 0,66). Qualité inchangée : 54,7 % de voisins du
  même type sur la carte contre 55,5 % aujourd'hui, recouvrement avec les voisins sonores 0,661 contre 0,665.
  Durée : 8,4 s dont l'import d'UMAP.

### Côté plugin
- `Refresh` (plugin/src/Refresh.cpp) lance `/bin/sh -c '… &'` par `posix_spawn` avec
  `POSIX_SPAWN_CLOEXEC_DEFAULT` : le rafraîchissement n'hérite d'aucun fichier ouvert de FL (périphériques audio,
  sockets), seulement de `/dev/null` et du journal `data/logs/refresh.log`. Le shell quitte aussitôt : pas de
  processus zombie dans FL.
- « Ça tourne ? » se lit sur le verrou (`flock` partagé non bloquant), jamais sur `refresh.json`, qu'un plantage peut
  laisser à « running ». Le Python attend jusqu'à 1 s si le plugin tient le verrou à cet instant précis. Le signal
  d'arrêt n'est envoyé que si le verrou est tenu : le pid écrit dans le fichier peut sinon être celui d'un autre
  processus.
- Piège JUCE : `File::replaceWithText` écrit des fins de ligne `\r\n` par défaut. Un script `#!/bin/sh` écrit ainsi
  échoue (« /bin/sh^M: bad interpreter »). Passer `"\n"` en dernier argument.
- La page interroge l'état chaque seconde. Rafraîchissement terminé : elle relit `map.json`, garde la vue (sauf après
  une réorganisation), et propose « Nouveaux (n) » pour ne voir que les presets ajoutés.

### Essai dans FL Studio de l'étape 4c (2026-12-12)
- Verdict de l'utilisateur : « Tout marche ». Preuves dans `data/logs/refresh.log` et `plugin.log` :
  - deux clics sur Rafraîchir sans rien de nouveau (00:32:33 et 00:32:35) : « Carte à jour » en 1 s ;
  - l'utilisateur a enregistré dans Serum 2 deux variantes de presets existants, « REESE - Wet Highs Test 1 » et
    « REESE - With Impact 2 Test ». Serum les a rangées à côté des originaux (`Kulture Samples/Reeses`), pas dans User ;
  - rafraîchissement suivant (00:35:36) : 2 nouveaux, 2 rendus en 2 s, modèle chargé et 2 sons entendus en 6 s,
    8 s en tout (estimation 21 s). Carte : 2 111 presets ;
  - chaque variante a pour plus proche voisin son original et se place à côté de lui : 0,009 de « REESE - Wet Highs »,
    0,014 de « REESE - With Impact 2 » (carte de largeur 1) ;
  - glisser-déposer des deux nouveaux presets vers Serum réussi (00:33:25 et 00:34:17 pour les originaux, puis les
    nouveaux après le rafraîchissement).
- Non essayés dans FL : Arrêter, Réorganiser, les favoris.

## 2026-12-12, phase 7a : version Mac à installer

### Décisions
- Gratuit et communautaire (l'utilisateur, 2026-12-12) : tout le projet sous AGPL-3.0-or-later (`LICENSE`, texte
  officiel de gnu.org, sha256 `0d96a4ff…abcb0`), JUCE utilisé sous AGPLv3, aucun service payant, donc ni signature
  Developer ID ni notarisation. Crédits dans `THIRD_PARTY.md`.
- Pas de `uv` finalement : le `.pkg` embarque un Python autonome (python-build-standalone, celui qu'utilise uv),
  et `sidus.setup` installe les bibliothèques avec le `pip` de ce Python. Une pièce de moins, même résultat.

### Ce que l'installé fige, et d'où
- `packaging/requirements.lock` (`scripts/package.py lock`) : les 56 bibliothèques dont `sidus` a besoin, aux
  versions du `.venv` du projet, avec l'empreinte de chaque wheel Apple Silicon et Python 3.12 publié sur PyPI.
  `pip --require-hashes --only-binary :all: --no-deps` refuse tout le reste.
  - **torch 2.15.0 n'existe que pour macOS 14 et plus** (`macosx_14_0_arm64`) : le `.pkg` exige donc macOS 14.
    Les autres demandent au plus macOS 12 (llvmlite, numba, scikit-learn, scipy).
  - `setuptools` en fait partie : torch le demande.
- `packaging/model.json` (`scripts/package.py model`) : les 8 fichiers du modèle CLAP, 780 Mo, à la révision
  complète `195c3a3e68faebb3e2088b9a79e79b43ddbda76b` (licence `apache-2.0` lue dans l'API de Hugging Face).
  Preuve que nos fichiers sont ceux de Hugging Face : l'empreinte sha256 LFS pour `pytorch_model.bin`, et le
  sha1 « blob » de git pour les petits fichiers, recalculés sur `data/models/` et comparés à
  `api/models/…/tree/<révision>`. Le dossier `.cache` laissé par le téléchargement est ignoré.
- Python de l'installateur : `cpython-3.12.16+20261211-aarch64-apple-darwin-install_only_stripped.tar.gz`,
  22 738 866 octets, sha256 `3bd0bed8…ce937` (donné par l'API GitHub de python-build-standalone), même version
  que le `.venv`. 64 Mo une fois décompressé.
- JUCE : `scripts/plugin.py juce` télécharge `juce-9.0.7-osx.zip` depuis les publications GitHub de JUCE et vérifie
  le sha256 `e343b0563cf0e36e81b4663d977e28c3d2253347bf2d0b8f6db03d6a2fa48bbb` (celui de notre copie).

### Deux éditions du plugin (`plugin/src/Edition.h`, `-DSIDUS_EDITION`)
- `dev`, « Sidus Dev », code `Sdev`, bundle `community.sidus.dev`, VST3 seul : lit le dossier du projet. Son
  paquet garde le nom `Sidus.vst3` pour rester le seul fichier permis dans `~/Library/Audio/Plug-Ins/VST3/`.
  Changement visible : FL le liste désormais sous le nom « Sidus Dev ».
- `release`, « Sidus », code `Smap`, bundle `community.sidus.plugin`, VST3 et AU (`aumu Smap Sids`) : données dans
  `~/Library/Application Support/Sidus`, fichiers de l'installateur dans `/Library/Application Support/Sidus`.
- La page est désormais intégrée au plugin (`juce_add_binary_data`), dans les deux éditions.
- Pièges :
  - JUCE trouve `~/Library` par `NSHomeDirectory()`, qui suit la variable `CFFIXED_USER_HOME`. Preuve : la version
    installée chargée dans DawDreamer avec `CFFIXED_USER_HOME=<scratchpad>/fakehome` a écrit son journal dans
    `fakehome/Library/Application Support/Sidus/data/logs/plugin.log`, et `~/Library/Application Support/Sidus`
    n'existe toujours pas. C'est ainsi qu'on l'essaie sans rien écrire chez l'utilisateur.
  - `juce::JSON::parse` ne lit pas une chaîne seule (`"…"`) : c'est `juce::JSON::fromString`.
  - `File::replaceWithText` crée un nouveau fichier : il perd le droit d'exécution.
  - pip n'installe pas un wheel renommé `sidus.whl` (« Invalid wheel filename ») : `sidus.setup` lui rend son nom
    complet, lu dans le `WHEEL` du paquet, avant de l'installer. Trouvé par l'essai complet ci-dessous.
  - pip voit la copie de `sidus` de l'installateur (`PYTHONPATH`) et répond « already installed with the same
    version » sans rien installer dans le nouvel environnement : `sidus.refresh` est ensuite introuvable
    (`ModuleNotFoundError`). Corrigé : pip et `venv` tournent sans `PYTHONPATH`, et l'environnement n'est déclaré
    prêt que s'il trouve `sidus.refresh` tout seul. Trouvé par le deuxième essai complet.

### Premier lancement (`src/sidus/setup.py`)
- Lancé par le plugin avec le Python de l'installateur et `PYTHONPATH=<install>/sidus.whl` (le paquet se charge
  depuis le zip). Bibliothèque standard seulement : vérifié par un test qui interdit numpy.
- Étapes, sautées si déjà faites : réglages (`config.toml` du projet comme modèle, chemins de Serum remplacés, le
  dossier de presets choisi ajouté aux dossiers protégés du rendu), environnement Python (refait si le `.lock`, le
  paquet ou Python changent), modèle (téléchargement repris en cours de route avec `Range`, empreinte vérifiée).
  Puis `exec` de `sidus.refresh --yes` : même processus, même verrou, même fichier de progression.
- Le bouton Rafraîchir de la version installée passe aussi par là : une mise à jour du `.pkg` met l'environnement
  à jour au rafraîchissement suivant.
- Sans Serum 1, les `.fxp` sont indexés « unsupported » (« Serum 1 is not installed ») et restent hors de la carte.

### Installateur
- `dist/Sidus-0.1.0.pkg` : 32 Mo, 87 506 Ko une fois installé. `BundleIsRelocatable` à faux (sinon Installer
  peut « mettre à jour » un `Sidus.vst3` trouvé ailleurs, comme celui de l'édition dev), `hostArchitectures="arm64"`,
  macOS 14 minimum, domaine système seulement.
- `scripts/package.py expand` déballe ce que le `.pkg` installerait dans un dossier quelconque : c'est ce que les
  essais utilisent, rien n'est installé sur ce Mac.

### Validation de l'AU (2026-12-12, accord de l'utilisateur)
- `Sidus.component` de l'édition `release` copié le temps du test dans `~/Library/Audio/Plug-Ins/Components/`
  (dossier vide avant), puis retiré : `auval` ne valide qu'un composant installé.
- `CFFIXED_USER_HOME=<scratchpad>/fakehome auval -strict -v aumu Smap Sids` : « AU VALIDATION SUCCEEDED »,
  25 PASS, aucun échec ni avertissement. Fabricant « Sidus », version 0.1.0 (0x100), AU version 2, ouverture à
  froid en 22 ms.
- Piège : `auval -a` (la simple liste) ouvre une fois chaque composant nouveau, sans la variable d'environnement.
  Le plugin a alors écrit 2 lignes dans `~/Library/Application Support/Sidus/data/logs/plugin.log`. Ce dossier,
  qui ne contenait que ce journal, a été supprimé. Pour un prochain essai, mettre `CFFIXED_USER_HOME` sur toutes
  les commandes `auval`.

## 2026-12-12, phase 6 : Vital

### Bibliothèque de ce Mac (lecture seule)
- Vital 1.5.5, VST3 universel (x86_64 + arm64) dans `/Library/Audio/Plug-Ins/VST3/Vital.vst3`.
- Dossier de données : `data_directory` de `~/Library/Application Support/vital/Vital.config` =
  `~/Music/Vital`. Ce fichier contient aussi l'adresse du compte Vital : ne lire que `data_directory`.
- 249 `.vital`, tous du JSON valide, dans 15 packs (`<pack>/Presets/…`, sauf « Confusion », à plat). 71 fichiers
  identiques octet pour octet entre « Confusion » et « Consciousness Vital Free Pack » (même sha1).
- `synth_version` : 1.5.5 pour 173, 1.0.0 pour 50, 26 plus anciens (jusqu'à 0.6.1).
- `preset_style` : Bass 105, Pad 28, SFX 25, Percussion 24, Sequence 23, Lead 16, Keys 15, Experiment 8,
  Template 2, vide 3.
- Preuve : script Python jetable qui lit chaque fichier avec `json.loads`, compte styles et versions, groupe
  par sha1.

### État VST3 de Vital (essai jetable dans le scratchpad, rien d'écrit dans le projet)
- Lancé sous `sandbox-exec`, écriture interdite sur `/Library/Audio`, `~/Library/Audio`, `~/Music/Vital`,
  `~/Documents/Image-Line` et `~/Library/Application Support/vital`. Vital n'a rien demandé à écrire ;
  `Vital.config` et `Vital.library` ont gardé leurs dates.
- DawDreamer charge Vital en 0,23 s, 2 855 paramètres. `save_state` ne donne qu'une moitié `IComponent`.
- Octets observés (gros-boutiste) : `VstW`, u32 8, u32 1, u32 0, puis une banque VST2 : `CcnK`, u32 taille,
  `FBCh`, u32 2, `Vita` (identifiant), u32 0x00010505 (1.5.5), u32 0, u32 0, 124 octets nuls, u32 longueur,
  puis le bloc. Le bloc = le JSON du preset en UTF-8, un octet nul, des octets nuls et `JUCEPrivateData`.
- Charger les octets bruts d'un `.vital` comme `IComponent` (sans l'enveloppe `VstW`) marche : 4 presets sur 4
  relus avec leur auteur, leur style et leurs réglages. Vital ajoute 6 réglages absents des vieux presets et
  remplace `synth_version` par 1.5.5.
- Seul écart sur 3 092 réglages numériques : « Ah Eh Ee Oh » (1.0.0), `osc_1_stack_style` 9 → 10, une
  conversion de vieux preset à confirmer sur les 249.
- Rendus (note 48, 2 s tenue, 6 s en tout) : tous différents de l'init (écart maximal 0,73 à 1,62) ; RMS 0,259
  (« Remedial Shikari »), 0,197 (« C - Bass 16 »), 0,019 (« C - Snare 01 »), init 0,084.

### Vieux presets mis à jour par Vital (rendu des 249, 2026-12-12)
- Rendu des 249 dans une base jetable (`data/work/phase6_survey.db`, supprimée ensuite) pour mesurer les écarts
  avant de fixer la règle : aucun échec, 13 presets signalés. Les 173 presets enregistrés par Vital 1.5.5 sont relus
  à l'identique ; tous les écarts viennent de presets plus anciens (0.6.1 à 1.0.0), au plus 5 réglages par preset :
  - `osc_N_stack_style` décalé de 1 (9 → 10, 10 → 11, 5 → 6), 8 fois dans des presets de 0.8.5 et 1.0.0 : un style
    d'empilement inséré dans la liste ;
  - `chorus_damping` disparu (3 presets 0.6.x), `flanger_center` recalculé (0 → 53,69 ; -15,36 → 38,33) ;
  - `filter_N_style` 1 → 0 (2 presets 0.8.x), `osc_3_spectral_morph_type` 10 → 7, deux `modulation_N_amount`
    divisés par 2,67 (0.6.4) ;
  - rapports de compresseur ramenés à 1,0 (1,0025 et 1,0059).
- Règle retenue (`vital.VitalHost`) : quand le preset a été enregistré par une version plus ancienne que le Vital qui
  le relit, les écarts sont des conversions (`converted` dans `read_back`), pas des doutes, tant qu'ils restent sous
  5 % des réglages. Sinon, ou pour un preset de la version courante, ce sont des `mismatches` et le rendu est signalé.
  Un preset que Vital n'a pas pris du tout (état resté celui de l'init) est refusé, comme pour Serum.

### Rendu des 249 (`scripts/phase6.py`, rapports `data/reports/vital_sample.html` et `vital_full.html`)
- Échantillon `data/sample/vital/` : 20 presets copiés (styles et versions variés, dont 0.6.1 et 1.0.0), base à part.
  20 rendus en 8 s, identiques une fois refaits un par un.
- Bibliothèque complète, dans `data/sidus.db` : 249 corrects sur 249 (100 %), aucun signalé, 13 avec des conversions,
  71 s à 8 en parallèle (2,2 s par rendu en moyenne sous cette charge, 5,8 s au plus). 40 presets refaits un par un :
  identiques. 327 fichiers de `~/Music/Vital` et `~/Library/Application Support/vital` comparés avant et après
  (taille et date) : inchangés. `~/Library/Application Support/vital` rejoint `[safety] read_only`.
- Types : 238 par le style de Vital (rangé comme tag), 5 par le nom, 6 sans type. Basses 105, pads 28,
  percussions 26, effets 26, séquences 23, leads 16, claviers 16, autres 3.

### Une seule carte pour Serum et Vital (6b)
- `sidus.synths.installed()` : Serum 2 si son VST3 est là, Vital si son VST3 et son dossier de presets sont là
  (Vital seul suffit). Index, rendu, analyse et rafraîchissement bouclent sur cette liste ; `--synth` pour en
  choisir un dans `sidus.index` et `sidus.batch`.
- `analyze.run` prend la liste des synthés : une empreinte par synthé (`data/embeddings/<synthé>.npy`), puis
  voisins, types devinés et positions calculés sur l'ensemble.
- Copie de sécurité avant l'arrivée de Vital : `data/work/before-vital/` (base, carte, empreintes).
- `python -m sidus.refresh` : 249 sons entendus et placés en 17 s (modèle compris). Les 2 111 points Serum n'ont pas
  bougé (déplacement maximal 0,0, positions comparées à la copie). Carte : 2 360 presets.
- Mélange : 245 presets Vital sur 249 ont au moins un Serum parmi leurs 10 plus proches ; 883 presets Serum sur
  2 111 ont au moins un Vital parmi les leurs.
- Fichiers en double : 71 presets Vital sont deux fois sur le disque (packs « Confusion » et « Consciousness Vital
  Free Pack », même sha1), contre 4 paires seulement chez Serum. Les deux copies restent sur la carte, mais la liste
  des voisins (`mapdata.build`) ne nomme chaque son qu'une fois, et jamais la copie du preset lui-même. Avant, le
  premier voisin de « C - Bass 16 » était sa propre copie et chaque voisin suivant venait deux fois. Il reste 13
  voisins au moins par preset Vital (18 en médiane), pour 10 affichés.
- Page d'écoute des voisins : `data/reports/vital_neighbours.html` (12 presets au hasard, 6 voisins chacun ; lien
  `data/reports/renders` vers `data/renders` pour jouer les rendus sans les recopier).

### Côté plugin (6c)
- La page n'affiche dans le filtre que les synthés présents sur la carte : Tous, Serum 2, Serum 1, Vital. Le nom du
  synthé entre dans la recherche (« vital » trouve les presets Vital). La fiche dit « Glisse ce cadre sur Vital »
  pour un preset Vital.
- Rien à changer en C++ : le plugin trouve le fichier et le rendu d'un preset par la colonne `plugin` de la base.
- Vérifié dans l'aperçu du navigateur : 4 boutons (2 360, 1 032, 1 079 et 249 presets), filtre Vital à « 249 sur
  2 360 presets », fiche et voisins d'un preset Vital, aucune erreur dans la console.

### FL Studio ne voyait pas « Sidus Dev » (2026-12-12, base de plugins de FL lue sans rien changer)
- Symptôme : pas de bouton Vital. `plugin.log` de Sidus Dev : aucune ouverture par FL ; celui de la version installée :
  ouvert à 7 h 41 et 7 h 57. FL chargeait donc l'édition installée, qui ne connaît pas Vital.
- `~/Documents/Image-Line/FL Studio/Presets/Plugin database/Installed/Generators/VST3/Sidus.nfo` (réécrit par FL à
  7 h 57) : `ps_file_filename_0=~/Library/Audio/Plug-Ins/VST3/Sidus.vst3` (Sidus Dev), mais `ps_name=Sidus` et
  `ps_file_guid_0={ABCDEF01-9182-FAEB-5369-6473536D6170}`, soit « Sids » + « Smap » : le nom et l'identifiant d'avant
  la phase 7a, qui sont aujourd'hui ceux de l'édition installée (`Sidus_2.nfo`, même identifiant). Sidus Dev est
  « Sids » + « Sdev » (`moduleinfo.json`).
- `ps_file_date_0` est un double (date Delphi) : 4676605577900188267 = 46 367,963 jours = 2026-12-11 23:06:48, la
  date du dossier `Sidus.vst3`, inchangée depuis le premier build (`shutil.copytree` recopie la date du dossier).
- Fausse piste : redater le dossier à l'installation (commit `b29e1ca`). Après une nouvelle recherche dans FL à 8 h 03,
  la fiche a bien pris la nouvelle date (4676605628876677885 = 08:00:54) mais garde le nom « Sidus » et l'identifiant
  « Smap ». Le journal `Support/Logs/PluginManager v1.8.1.5722.log` dit pourquoi : `Options: noscannerexe verify store
  bridge`, puis, sous `Verify plugins`, « Skipped » pour les 544 extensions déjà connues, les deux `Sidus.vst3`
  compris. FL ne relit une extension déjà vérifiée que si « Rescan previously verified plugins » est coché, quelle
  que soit sa date. Le redatage est retiré.
- Le binaire n'y est pour rien : chargés dans un même processus, dans un ordre puis dans l'autre (ctypes, dlopen et
  CFBundle), `Sidus.vst3` installé annonce « Sidus », « Smap », et Sidus Dev « Sidus Dev », « Sdev ». Seul avertissement :
  la classe Objective-C `SidusFileDragSource_1` existe dans les deux.

## 2026-12-12, phase 7a : essai du `.pkg` par l'utilisateur, version 0.1.1

### Premier lancement de la 0.1.0 sur ce Mac (journaux de `~/Library/Application Support/Sidus/data/logs/`, lus sans rien changer)
- Installation sans souci selon l'utilisateur. Sidus ouvert dans FL à 6 h 30, « Construire la carte » à 6 h 31 min 12 s.
- Bibliothèques en 48 s, modèle en 13 s, 2 115 presets trouvés, rendu en 1 048 s (4 à la fois, priorité basse, FL
  ouvert) : 2 102 corrects, 9 à vérifier, 2 en échec (les deux kits de batterie muets, comme en phase 2). Analyse en
  121 s. Carte de 2 111 presets à 6 h 51 min 52 s : 20 min 40 s en tout. Glisser vers Serum réussi à 6 h 59 et 7 h 03.
- Défaut : trois premiers lancements, à 6 h 31 min 12, 13 et 14 s (`plugin.log`). Deux ont planté :
  `FileNotFoundError: …/config.toml.partial -> …/config.toml`. Le troisième a tout fait, l'utilisateur n'a rien vu.
- Causes :
  1. la page réactivait « Construire la carte » à la seconde suivante : le travail n'apparaît en cours qu'une fois
     son Python démarré et le verrou pris, 2 à 3 s après le clic ;
  2. `sidus.setup` écrivait `config.toml` (par le même fichier `.partial`) avant de prendre le verrou, parce que les
     réglages disent où est le verrou.

### Corrections (0.1.1)
- `sidus.setup` lit où sera le verrou dans les réglages à écrire, le prend, et seulement ensuite écrit `config.toml`.
  Un second lancement s'en va avec le code 3 sans rien écrire (test `test_a_second_first_launch_writes_nothing`).
- La page garde le bouton désactivé, avec « Démarrage… », jusqu'à ce que le travail apparaisse, qu'il se termine, ou
  30 s au plus. L'aperçu `?first` du navigateur simule désormais ces 3 s : 4 clics pendant le démarrage, 1 seul
  travail lancé.
- Vital reste hors de la version installée jusqu'à l'étape 6d : `sidus.setup` écrit `[vital]` vide, sinon le
  rafraîchissement ajouterait les presets Vital d'un testeur sans que l'accueil en parle.
- Essai réel de `dist/Sidus-0.1.1.pkg` (32 Mo, sha256 `13744b1e…981faa`), déplié dans le scratchpad, maison de test,
  `env -i` : trois lancements à une seconde d'écart. Un seul a travaillé, jusqu'à la carte de l'échantillon
  (12 presets, `[vital]` vide, aucun preset Vital) ; les deux autres sont sortis avec « a refresh or a setup is
  already running », sans trace d'erreur. Le premier démarré n'est pas forcément celui qui gagne : ici le deuxième,
  son Python ayant démarré plus vite. Dossiers d'essai supprimés ensuite.

## 2026-12-12, phase 6d : Vital dans la version à installer (0.1.2)

### Nettoyage demandé par l'utilisateur, FL fermé
- Mis à la corbeille (`~/.Trash/Sidus.vst3`, `~/.Trash/Sidus`) : Sidus Dev, et les données de l'édition installée
  (3,0 Go : carte de 2 111 presets du matin, bibliothèques Python, modèle). Restent, à supprimer par l'utilisateur
  (propriétaire root) : `/Library/Audio/Plug-Ins/VST3/Sidus.vst3`, `/Library/Audio/Plug-Ins/Components/Sidus.component`,
  `/Library/Application Support/Sidus`. Le reçu `community.sidus.pkg` reste (sans effet).

### Où le plugin trouve Vital
- `Vital.vst3` dans `/Library/Audio/Plug-Ins/VST3/` puis `~/Library/Audio/Plug-Ins/VST3/`.
- Ses presets : `data_directory` de `~/Library/Application Support/vital/Vital.config` (un objet JSON ; ici
  `/Users/Jimix/Music/Vital`, lu seul par `python3 -c`, sans afficher le reste du fichier qui contient le compte
  Vital), sinon `~/Music/Vital`. Seule cette clé est lue (`Setup::vitalDataDirectory`), rien n'est écrit ni journalisé.
- Sans `Vital.vst3`, pas de presets Vital, même si le dossier existe. Vital trouvé : `--vital-vst3` et
  `--vital-presets` passés à `sidus.setup`, qui les écrit sous `[vital]` et ajoute le dossier aux dossiers protégés
  (sauf s'il y est déjà, comme `~/Music/Vital`). L'accueil montre « Vital est installé : N presets Vital en plus ».
  Serum 2 reste obligatoire.

### Essais
- Tests : 246 Python ; tests C++ du plugin, édition de développement et édition installée.
- Un test C++ (`Refresh / started in the background…`, attente de 2 s qu'une ligne arrive dans le journal) a échoué
  une fois, quand le `.pkg` se construisait pendant que pytest tournait ; il passe seul. Attente portée à 10 s.
- `dist/Sidus-0.1.2.pkg` (32 Mo, sha256 `628fa64b…3a71f1`), déplié dans le scratchpad, maison de test, `env -i`,
  lancé comme le plugin le fait quand il trouve Serum 2 et Vital, sur `data/sample/serum2` et `data/sample/vital` :
  bibliothèques et modèle téléchargés, 43 presets trouvés (23 Serum dont 11 non pris en charge, 20 Vital), 32 rendus
  sans échec (12 Serum en 13 s, 20 Vital en 12 s), analyse en 42 s, carte de 32 points (12 Serum 2, 20 Vital).
  Les 20 points Vital ont un preset Serum parmi leurs voisins. Les 327 fichiers de `~/Music/Vital` et de
  `~/Library/Application Support/vital` sont inchangés (taille et date, avant et après). Aucune trace d'erreur.
  Dossiers d'essai supprimés ensuite.
- Le plugin du `.pkg` contient le nouvel accueil (`checkVital`), version 0.1.2, et garde « Sidus » et l'identifiant
  « Smap » : FL le reconnaît sous sa fiche existante.
- Limite : une installation 0.1.0 ou 0.1.1 déjà construite n'ajoute pas Vital à son « Rafraîchir » (ses réglages ont
  `[vital]` vide). Pour 0.2.0.

### Essai de la 0.1.2 dans FL par l'utilisateur (2026-12-12 après-midi, journaux lus sans rien changer)
- Installée à neuf après le nettoyage. Sidus ouvert dans FL à 14 h 57, « Construire la carte » à 14 h 58 min 07 s :
  un seul premier lancement (`plugin.log`), la correction de la 0.1.1 tient en vrai.
- Bibliothèques Python en 38 s, modèle en 12 s. 2 115 presets Serum et 249 Vital trouvés. Rendu Serum en 963 s
  (2 102 corrects, 9 à vérifier, les 2 kits muets en échec), Vital en 115 s (249 corrects). Analyse en 123 s.
  Carte de 2 360 presets (1 032 Serum 2, 1 079 Serum 1, 249 Vital) à 15 h 19 min 07 s : 21 min en tout.
- Les 249 presets Vital ont un preset Serum parmi leurs 10 premiers voisins (`nn` de `map.json`).
- L'utilisateur : « Oui, Vital marche ». Aucun glisser n'apparaît dans `plugin.log` après 14 h 58 : le glisser d'un
  preset sur la fenêtre de Vital reste à essayer.

### Vital refuse un preset glissé sur sa fenêtre (2026-12-12, essai de l'utilisateur dans FL)
- L'utilisateur : « Rien ne se passe lorsque j'essaie de glisser un preset dans Vital ». Côté Sidus, tout part bien :
  `plugin.log` de la 0.1.2, 10 glissers entre 16 h 26 et 16 h 27 (« ZC Bass 13 », « C - REESE BASS »), tous
  « ok, started from the window's event », comme les glissers vers Serum 2 qui chargent le preset.
- Code source public de Vital (dépôt mtytel/vital, GPLv3, lu sans rien copier) : `FullInterface` est un
  `DragAndDropContainer` (glissers internes), aucune des classes lues (`FullInterface`, `HeaderSection`,
  `PresetBrowser`, `WavetableEditSection`) n'est une cible de dépôt de fichiers (`FileDragAndDropTarget`,
  `isInterestedInFileDrag`, `filesDropped`). Les presets se chargent par le navigateur de presets ou par
  `externalPresetLoaded`. Ce dépôt n'est pas forcément la 1.5.5 installée, mais l'essai dans FL dit la même chose.
- Forum de Vital : l'équipe indique de charger un `.vital` isolé par le menu ☰ « Open External Preset » ; le
  glisser de presets sur l'interface y est une demande d'utilisateurs.
- Conséquence : la page dit à tort « Glisse ce cadre sur Vital pour charger le preset ».
- Choix de l'utilisateur, en attendant les `.fst` de la phase 5 : « Copier le nom ». 0.1.3 : sur un preset Vital, la
  fiche n'offre plus de glisser (presser-déplacer ne lance plus de glisser, un clic écoute toujours) mais un bouton
  « Copier le nom » : le plugin met le nom du fichier sans `.vital` dans le presse-papiers (c'est ce que liste le
  navigateur de presets de Vital) et la page dit quoi faire dans Vital. Aide de la page et LISEZMOI corrigés.
  Vérifié dans l'aperçu (« Banana Wob » : bouton et consigne ; un preset Serum inchangé), tests du plugin (deux
  éditions) et 246 tests Python verts. `dist/Sidus-0.1.3.pkg` : 33 Mo, sha256 `50a5a563…cf569af`, signature
  valide, même identifiant « Smap ».
- Essai de la 0.1.3 dans FL par l'utilisateur, installée par-dessus la 0.1.2 (carte gardée) : « Oui, ça marche ».
  `plugin.log` : édition 0.1.3 ouverte à 16 h 55 min 16 s, « copy name C - Bass 22 - Deep SUB » à 16 h 55 min 28 s,
  « copy name Banana Wob » à 16 h 55 min 53 s ; le nom collé dans la recherche de Vital y retrouve le preset.

### La langue de FL Studio est dans ses propres réglages (2026-12-13, lecture seule)
- `~/Library/Preferences/Image-Line/reg.xml` (XML, imite le registre Windows) garde la langue des menus de FL,
  à part de celle du Mac. Chemin des clés, trouvé en parcourant le fichier avec `xml.etree` sans rien écrire :
  `Key1/HKEY_CURRENT_USER/Software/Image-Line/Shared/Language`, valeur `<Value Name="Program language" Type="2">fr</Value>`.
  Sur ce Mac : `fr`, alors que la langue du Mac est `fr-CH` puis `it-CH` (AppleLanguages).
- FL 26.2 a les langues de, en, es, fr, ja, ko, vi, zh (`FL/System/Languages/*.moe` dans l'application).
- Choix de la phase 8c : français si FL est en français, anglais sinon (FL en allemand : anglais, même sur un
  Mac en français) ; hors de FL (`juce::PluginHostType().isFruityLoops()` faux) ou sans ce réglage, la langue
  du Mac (`juce::SystemStats::getDisplayLanguage()`). Le plugin l'écrit dans `plugin.log` à l'ouverture
  (« language fr (host …, Mac …) »). Test du plugin : le `reg.xml` réel de ce Mac se lit (code de 2 lettres).
- `map.json` passe au format 2 : `w` est la raison du rendu en anglais (`renders.reason`), traduite par la page
  (`words-fr.js`, même table que `sidus.reasons`). Une carte au format 1 garde ses raisons en français jusqu'au
  prochain « Rafraîchir ».

### Phase 8 : essais du `.pkg` 0.2.0 dans des maisons de test (2026-12-13, 20 h 58 – 21 h 20)
- `dist/Sidus-0.2.0.pkg` déplié dans le dossier temporaire de la session, puis `sidus.setup` lancé comme le plugin
  0.2.0 le lance (`env -i`, HOME et SIDUS_HOME de test, tous les synthés passés, vides quand absents), sur
  `data/sample/serum2` (23 fichiers) et `data/sample/vital` (20 presets) :
  - aucun synthé : sortie 1 en 2 s, « neither Serum 2 nor Vital: nothing to put on a map », rien d'écrit (pas de
    dossier de données). Le plugin n'en arrive pas là : son accueil désactive le bouton et dit quoi installer ;
  - Serum 2 seul : 172 s, carte de 12 points (les 11 `.fxp` écartés faute de Serum 1, comme avant), `[vital]` vide ;
  - Vital seul : 340 s, carte de 20 points, `[serum2]` vide ;
  - les deux : 158 s, carte de 32 points (12 Serum 2, 20 Vital).
  Cartes au format 2, aucun voisin vers un preset absent.
- « Rafraîchir » sur la maison « Serum 2 seul », comme le plugin 0.2.0 le lance : Vital installé depuis → 20 s,
  20 nouveaux, carte de 32 points et `[vital]` rempli ; Vital parti → 1 s, carte revenue à 12 points, `[vital]` vide.
- Les 43 fichiers d'essai sont inchangés (date et taille, avant et après). Maisons de test supprimées ensuite (7,5 Go).
- Paquet final reconstruit avec en plus le message « Carte à jour » de la page : partie Python identique à celle
  essayée (empreintes du code de `sidus.whl`, `requirements.lock`, `model.json`, `config.default.toml`), tests du
  plugin verts, signature valide, identifiant « Smap » gardé. 33 Mo, sha256 `034b37e0…d9a9711c`.

### Essai de la 0.2.0 dans FL par l'utilisateur (2026-12-13 soir, journaux lus sans rien changer)
- Paquet final installé par-dessus la 0.1.3 (plugin daté 21 h 13 min 05 s, version 0.2.0, contient le message
  « Carte à jour »). L'utilisateur : « Ça marche ».
- `plugin.log` : « 21:15:13 language fr (host FL Studio, Mac fr-CH) », glissers de « Reese1 » réussis à 21 h 17,
  puis FL passé en anglais et relancé : « 21:19:52 language en (host FL Studio, Mac fr-CH) ».
- `refresh.log` : un clic sur ⟳ à 21 h 16 min 33 s lance `sidus.setup`, qui refait tout l'environnement Python,
  car l'empreinte de `sidus.whl` a changé avec la version (`venv --clear`, puis les 56 bibliothèques depuis le cache
  de pip). Arrêté à 21 h 16 min 43 s (39 sur 56) : `state: stopped`. Rien de cassé : la marque de fin est effacée avant
  de vider l'environnement, donc le prochain lancement le refait. Pendant ce temps, la barre de la carte ne dit que
  « Préparation… » (les étapes `python` et `model` n'ont de texte que sur l'accueil). La carte reste au format 1
  (raisons « à vérifier » en français) jusqu'à un rafraîchissement mené au bout.

### 0.2.1 : une mise à jour ne refait plus tout l'environnement Python (2026-12-13)
- Cause, vue dans l'essai de la 0.2.0 : la marque de l'environnement (`sidus-installed.txt` : empreinte de
  `requirements.lock`, empreinte de `sidus.whl`, `sys.version`) change avec chaque version de Sidus, et tout
  changement refaisait l'environnement (`venv --clear`, 56 bibliothèques).
- Correction : bibliothèques et Python identiques, seule l'empreinte de `sidus.whl` change → seul le paquet sidus
  est réinstallé (`pip install --no-deps --force-reinstall`, forcé car un paquet reconstruit peut garder son
  numéro). La marque est effacée avant et réécrite seulement quand tout est en place. La barre de la carte dit
  « Mise à jour de Sidus : 12 bibliothèques sur 56 » (ou « Mise à jour de Sidus… ») au lieu de « Préparation… ».
- Essai avec les vrais paquets, dans une maison de test : premier lancement de la 0.2.0 sur `data/sample/serum2`
  (315 s, 12 points), puis « Rafraîchir » avec la 0.2.1 : 4 s en tout, journal « python: same libraries, the sidus
  package only », « Successfully installed sidus-0.2.1 », carte à jour. Fichiers d'essai inchangés.
- `dist/Sidus-0.2.1.pkg` : 33 Mo, sha256 `c2a53669…564098ff40`, bibliothèques identiques à la 0.2.0.
- Sur ce Mac, l'environnement vidé par le ⟳ arrêté de la 0.2.0 sera refait une fois en entier (sa marque est
  effacée), avec la nouvelle barre ; les mises à jour suivantes iront vite.
- Essai de l'utilisateur, le même soir : `.pkg` 0.2.1 installé, ⟳ dans FL. `refresh.log` : environnement refait en
  entier une dernière fois (sa marque avait été effacée par le ⟳ arrêté de la 0.2.0), 21:33:30 → 21:34:17, puis
  index sans nouveauté (2 115 Serum 2, 249 Vital) et carte de 2 360 presets au format 2 à 21:34:25. « tout s'est
  bien passé ».

### Autres logiciels que FL Studio : ce qui est vérifié, ce qui ne l'est pas (2026-12-13)
- Vérifié : `auval -strict -v aumu Smap Sids` sur l'Audio Unit 0.2.1 installée → « AU VALIDATION SUCCEEDED »
  (journal dans le dossier de travail de la session). Le VST3 a été chargé par un autre hôte que FL (DawDreamer,
  phase 7a). Rien dans le plugin ne dépend de FL, sauf la langue (lue dans `reg.xml` seulement si l'hôte est FL ;
  sinon langue du Mac).
- Pas vérifié (aucun autre logiciel de musique sur ce Mac, `/Applications` ne contient que FL Studio 2026) :
  Logic Pro, GarageBand, Ableton Live, Bitwig, Cubase, Studio One, Reaper.
- Points à surveiller chez les testeurs : l'écoute passe par le flux audio de la piste (`processBlock`), donc un
  hôte qui ne fait pas tourner une piste d'instrument au repos la rendra muette (Logic ne fait tourner en direct que
  la piste sélectionnée, à confirmer) ; les touches tapées dans la page (Espace, lettres) peuvent être prises par
  les raccourcis de l'hôte ; GarageBand pourrait héberger l'Audio Unit hors de son processus, à confirmer.
- Guide des testeurs écrit le même jour (document de l'utilisateur, hors du dépôt) : installer, premier
  lancement, gestes, liste d'essais à cocher, quoi envoyer.
