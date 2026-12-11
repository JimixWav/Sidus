# Nebula+ — carte sonore des presets Serum 2 (puis Vital) pour FL Studio

## Le projet en une phrase
Un plugin VST3 macOS, ouvert dans FL Studio, qui place les presets de synthés tiers sur une carte 2D
selon leur ressemblance sonore, comme le « Nebula picker » de FL Studio 26.2 (qui ne gère que les
instruments natifs), avec pré-écoute et envoi vers FL Studio.

## Contexte
- macOS, FL Studio 26.2. Parler à l'utilisateur en français. Code, noms et commentaires en anglais.
- Serum 2 est la priorité (environ 1 660 presets). Vital vient ensuite (environ 200 presets).
- Le plan complet est dans PLAN.md, les pistes techniques et les pièges connus dans RESEARCH.md.
  Les relire au début de chaque phase.

## Règles non négociables
1. Les dossiers de presets et de plugins d'origine sont en LECTURE SEULE : ne jamais y écrire,
   renommer ou déplacer quoi que ce soit. Tout ce qui est généré va dans ./data/.
   Seule exception, accordée par l'utilisateur le 2026-12-11 : installer notre propre plugin dans
   ~/Library/Audio/Plug-Ins/VST3/Nebula+.vst3, et rien d'autre dans ce dossier.
2. data/ est dans .gitignore : ne jamais committer de presets, de rendus audio, d'embeddings
   ni la base SQLite (ce sont des contenus sous licence).
3. Ne jamais copier le code d'un dépôt tiers sans avoir vérifié sa licence. Sinon, s'en inspirer
   et réécrire. Citer la source dans NOTES.md.
4. Chaque rendu de preset tourne dans un sous-processus avec timeout. Un preset qui plante ou
   bloque est marqué en échec et le lot continue. Tout traitement long doit pouvoir reprendre
   là où il s'est arrêté.
5. Toujours valider sur data/sample/ (une vingtaine de presets par synthé) avant la bibliothèque
   complète. Demander le feu vert avant tout traitement de plus de 10 minutes.
6. Chaque découverte sur un format de fichier (Serum 2, Vital, .fst de FL) va dans NOTES.md,
   avec la date et la preuve (commande lancée, octets observés, résultat).
7. Ne jamais lancer, fermer ou modifier FL Studio ni ses fichiers. Pour un test dans FL, donner
   à l'utilisateur des étapes précises et attendre son retour.
8. Ne rien installer en dehors de .venv/ sans demander (pas de sudo, pas de brew sans accord).

## Stack
- Python 3.11+ dans .venv/. Sur Apple Silicon, Python doit être natif arm64 pour charger les
  plugins (vérifier avec `python3 -c "import platform; print(platform.machine())"`).
- Hébergement des plugins : pedalboard (Spotify) et/ou DawDreamer. Le choix se fait en phase 0,
  selon ce qui fonctionne avec Serum 2.
- Lecture des .SerumPreset : en-tête XferJson + CBOR compressé en zstd (voir RESEARCH.md),
  avec les libs `zstandard` et `cbor2`.
- Analyse : modèle CLAP (de préférence via `transformers`), umap-learn, scikit-learn, numpy.
- Stockage : SQLite (data/nebula.db). Réglages et chemins : config.toml.
- Plugin : VST3 arm64 en C++17 avec JUCE 9 (sous AGPLv3), dans plugin/. Son interface est une page
  web (plugin/ui/) affichée par le plugin. Compilé avec CMake et Ninja installés dans .venv/, et les
  outils en ligne de commande d'Apple (pas de Xcode). JUCE est téléchargé dans third_party/, ignoré
  par git. La chaîne Python reste un programme séparé, que le plugin lance pour rafraîchir la carte.
- Tests : pytest, à lancer avant chaque commit.

## Chemins macOS par défaut (à confirmer en phase 0, puis figer dans config.toml)
- Serum 2 VST3 : /Library/Audio/Plug-Ins/VST3/Serum2.vst3 (AU : /Library/Audio/Plug-Ins/Components/)
- Presets Serum 2 : /Library/Audio/Presets/Xfer Records/Serum 2 Presets/ (sous-dossier Presets/)
- Vital VST3 : /Library/Audio/Plug-Ins/VST3/Vital.vst3
- Données Vital : ~/Music/Vital/ (le vrai chemin est dans `data_directory` de
  ~/Library/Application Support/vital/Vital.config)
- Presets FL Studio : ~/Documents/Image-Line/FL Studio/Presets/Plugin presets/Generators/
- Modèles .fst enregistrés par l'utilisateur dans FL : ./fl_templates/
- Notre plugin, une fois installé : ~/Library/Audio/Plug-Ins/VST3/Nebula+.vst3 (FL n'accepte les VST3
  que dans les dossiers standard)

## Structure du code
```
src/nebula/
  adapters/base.py     interface commune
  adapters/serum2.py
  adapters/vital.py    (phase 6)
  index.py             scan + métadonnées → SQLite
  render.py            rendu audio par lots
  analyze.py           embeddings, carte 2D, voisins, types
  fl_export.py         génération des .fst
  refresh.py           chaîne complète lancée par le plugin
plugin/                plugin VST3 (C++, JUCE) : CMakeLists.txt, src/, ui/, tests/
tests/
data/                  ignoré par git : sample/, renders/, reports/, nebula.db
third_party/           ignoré par git : JUCE
config.toml
NOTES.md               journal des découvertes
```
Interface d'un adaptateur : `scan() -> list[PresetInfo]`, `metadata(path) -> dict`,
`render(path, out_path, protocol) -> RenderResult`, `fl_export(path, out_fst)`.

## Façon de travailler
- Une phase de PLAN.md par session. Plan d'abord, validation par l'utilisateur, puis code.
- Fin de phase = critères « Terminée quand » remplis + tests verts + commit + mise à jour de la
  section « État » en bas de PLAN.md.
- Si un critère ne peut pas être atteint, s'arrêter et présenter les options au lieu de
  contourner le problème en silence.
- Pour tout ce qui s'écoute, produire une page HTML locale dans data/reports/ avec des lecteurs
  audio : l'oreille de l'utilisateur est le juge final.
