# RESEARCH — pistes techniques et pièges connus

Recherches faites en décembre 2026, avant le début du projet. À vérifier sur la machine :
rien de tout ça n'est une documentation officielle.

## Le Nebula picker de FL Studio 26.2 (le modèle à imiter)
- Carte de points colorés, presets semblables regroupés, couleur = genre principal.
  Filtres plugin / genre / « Owned », recherche, liste « Proximal to », Maj = écoute au survol,
  Ctrl = sélection multiple, Alt = loupe, volume, épingle, glisser ou « Open in new channel ».
- Ne couvre que les instruments natifs (Sytrus, FLEX…). Aucune API, aucun format documenté :
  on ne touche pas à ses fichiers internes.
- Manuel : https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/menu_view.htm

## Format .SerumPreset (Serum 2)
- Format non public selon Xfer, décodé par la communauté :
  - octets magiques `XferJson\x00`
  - uint64 little-endian = longueur du JSON, puis le JSON (métadonnées)
  - uint32 LE = longueur du CBOR, puis uint32 LE de valeur 2
  - puis une trame Zstandard contenant le document CBOR (l'état du synthé)
- Le contenu du CBOR n'est pas entièrement compris. Pour l'index, l'en-tête JSON suffit.
- Outil de référence : https://github.com/KennethWussmann/serum-preset-packager (unpack / pack JSON).
  Licence non vérifiée : relire avant de réutiliser du code.
- Notes de rétro-ingénierie : https://gist.github.com/0xdevalias/135a18e979ac8e302ebbc700a50a8d74

## Piloter Serum 2 sans interface (point critique de la phase 0)
- Le projet https://github.com/btesser/serum2vital y arrive (tools/serum2_host.py, notes de
  version 0.5.1 et 0.6.0) :
  - il charge Serum2.vst3 via DawDreamer, injecte un .SerumPreset, relit les paramètres et rend l'audio ;
  - l'état VST3 de Serum 2 est fait de deux conteneurs, un pour le processeur et un pour le
    contrôleur, et un .SerumPreset réunit les deux ;
  - il faut découper le preset selon les clés propres à chaque conteneur. Si un conteneur
    reçoit les clés de l'autre, Serum garde son état précédent SANS erreur : c'est le piège principal.
  - Licence non vérifiée : s'en inspirer, ne pas copier sans vérifier.
- Moyens de vérifier qu'un état est bien appliqué : relire les paramètres après chargement,
  et comparer le rendu à celui de l'init.

## Hôtes de plugins en Python
- pedalboard (Spotify) : https://github.com/spotify/pedalboard
  Instruments VST3 et AU sur macOS, MIDI en entrée, `raw_state` pour lire et écrire l'état.
  Issue connue : plantage en sauvegardant un patch Serum (issue #314).
- DawDreamer : https://github.com/DBraun/DawDreamer
  `load_state`, `load_preset` (.fxp), `load_vst3_preset`, tempo hôte réglable, rendu hors-ligne.
  Piège : sans temps de chauffe après le chargement, certains plugins rendent du silence
  (discussion #195).
- Les presets arpégés ou séquencés ont besoin d'un tempo hôte, d'où les 120 BPM du protocole.

## Vital
- Un .vital est du JSON lisible (auteur, style, commentaires, réglages).
- Dossier de données sur macOS : ~/Music/Vital, modifiable via `data_directory` dans
  ~/Library/Application Support/vital/Vital.config.
- Vital ne charge apparemment pas un preset glissé sur son interface : des utilisateurs le
  réclament sur https://forum.vital.audio/t/drag-drop-vital-presets-onto-gui/14681
  Pour l'envoi vers FL, il faudra donc passer par les .fst.
- Code source sous GPLv3 (github.com/mtytel/vital) : plan B pour un moteur de rendu.

## Format .fst de FL Studio
- Même structure d'événements que les projets .flp. PyFLP documente la partie VST
  (guid, name, vendor, plugin_path, `state` = bloc de données propre au plugin) :
  https://pyflp.readthedocs.io/en/latest/reference/plugins/vst.html
- Méthode : partir des modèles enregistrés par l'utilisateur dans fl_templates/ et ne
  remplacer que le bloc d'état.
- Attention : un .fst garde le format du plugin (VST3 ou AU). Les modèles ont été enregistrés
  avec Serum 2 en VST3 : rester en VST3 partout.

## Analyse audio et carte
- CLAP (embeddings audio et texte dans le même espace) : permet la carte, la recherche par
  mots et la recherche par extrait audio. Via `transformers` (ClapModel / ClapProcessor), avec
  laion/larger_clap_music_and_speech. Ne pas prendre laion/larger_clap_music : publié sans
  entraînement, il donne la même empreinte à tous les sons (voir NOTES.md).
- Le projet SynthScribe a déjà utilisé CLAP pour retrouver des presets à partir de texte ou d'audio.
- UMAP (umap-learn) pour la 2D. Calculer les voisins dans l'espace complet, pas sur la carte.
- Plus tard, en option : synth-proxy (https://github.com/pcmbs/synth-proxy), qui calcule des
  embeddings directement à partir des paramètres d'un preset.

## Précédents (pour l'interface)
- Native Instruments Absynth, vue Preset Explorer : distance sur la carte = ressemblance,
  couleur = type. https://native-instruments.com/ni-tech-manuals/absynth-6-user-guide/en/browser-page
- Sonaura Match : retrouver des presets à partir d'un extrait audio.
- FXplorer (NIME 2026) : carte de presets d'effets basée sur des embeddings.

## Pièges à surveiller
- Rendus muets : chauffe insuffisante, ou état pas réellement appliqué.
- Presets qui utilisent des wavetables ou des samples absents : rendu faux ou silencieux.
- Pads à relâchement long : 2 s de queue ne suffisent peut-être pas, à vérifier en phase 0.
- Presets très forts : saturation avant normalisation.
- Python x86 sous Rosetta face à des plugins arm64 (ou l'inverse) : le chargement échoue.
- Fenêtres d'activation ou de licence en mode sans interface : à surveiller en phase 0.
