# PLAN — Sidus

Ordre : Serum 2 de bout en bout (phases 0 à 5), puis Vital (phase 6), puis le partage (phase 7).
Chaque phase se termine quand tous ses critères « Terminée quand » sont remplis.

---

## Phase 0 — Faisabilité Serum 2 (go / no-go)
**But :** prouver qu'on peut transformer un .SerumPreset en audio sans FL Studio. Tout le reste en dépend.

1. Mise en place : `git init`, .gitignore (data/, .venv/, __pycache__, *.wav, *.flac),
   .venv, config.toml, NOTES.md vide.
2. Inventaire de l'environnement, en lecture seule : architecture du Mac, version de Python,
   présence de Serum2.vst3 / Serum2.component, emplacement réel des presets Serum 2,
   contenu de fl_templates/ et de data/sample/serum2/.
3. Décodeur : lire 5 .SerumPreset (format dans RESEARCH.md) et afficher les métadonnées
   de l'en-tête JSON (nom, auteur, tags, description…). Noter la liste des clés dans NOTES.md.
4. Hôte : charger Serum 2, appliquer un preset, rendre de l'audio. Ordre d'essai :
   a. DawDreamer + VST3, avec l'état découpé processeur / contrôleur (voir RESEARCH.md, serum2vital)
   b. pedalboard + VST3 (`raw_state`)
   c. les mêmes avec la version AU
   d. en dernier recours : les programmes que le plugin expose à l'hôte
   Consigner chaque essai dans NOTES.md, y compris les échecs.
5. Protocole de rendu v0 (dans config.toml) : 44,1 kHz stéréo, tempo hôte 120 BPM,
   1 s de chauffe après chargement de l'état (rendue puis jetée), puis note C3 (MIDI 48),
   vélocité 100, tenue 2 s, puis 2 s de relâchement.
6. Rendre l'init + 5 presets variés de data/sample/serum2/ (une basse, un lead, un pad,
   un pluck, un FX). Mesurer le temps par preset.
7. Rapport data/reports/phase0.html : un lecteur audio par preset, niveau RMS et crête,
   distance spectrale entre les rendus.

**Terminée quand :**
- aucun rendu muet (RMS > −60 dBFS) ;
- les 5 rendus diffèrent nettement entre eux et de l'init ;
- l'utilisateur a comparé à l'oreille avec les mêmes presets dans FL et valide ;
- la méthode retenue et le temps moyen par preset sont écrits dans NOTES.md.

**Si ça échoue :** s'arrêter, résumer ce qui a été essayé et proposer des alternatives. Ne pas passer à la phase 1.

---

## Phase 1 — Index Serum 2
1. Scanner récursivement tous les .SerumPreset (Factory, User, packs) → table `presets`
   (id, plugin, path, sha1, mtime, name, author, pack, folder, tags, description,
   category_raw, category, category_source, status, status_reason).
   Les `.fxp` de Serum 1 sont indexés aussi, presets d'usine de Serum 1 compris : Serum 1 les rend.
   Les `.fxp` d'un autre plugin sont écartés.
2. Type normalisé parmi : bass, lead, pad, pluck, keys, fx, perc, seq, chord, other.
   Déduit dans l'ordre : tags, puis mots du nom, puis dossiers (règles testées avec pytest).
   Le nom passe avant le dossier : mesuré plus fiable, voir NOTES.md.
   `category_source` = tag | name | folder | none.
3. Mise à jour incrémentale : on ne retraite que ce qui est nouveau ou modifié (sha1/mtime).
   Les presets supprimés passent en statut `missing`.

**Terminée quand :** les ~1 660 presets sont listés, avec un rapport du nombre par type
(et combien sans type), et des tests sur le décodeur et les règles de type.

---

## Phase 2 — Rendu de toute la bibliothèque Serum 2
1. 8 rendus en parallèle, un processus neuf par preset : enchaîner les presets dans un même
   processus fait varier le résultat (voir NOTES.md). Timeout de 60 s. Reprise sur interruption.
2. Sortie : FLAC dans data/renders/serum2/<id>.flac, −18 LUFS, crête limitée à −1 dBFS.
   Protocole de la phase 0, avec 4 s de relâchement au lieu de 2 et une pause après le chargement.
3. Contrôles automatiques → statut + raison dans la table `renders` : `failed` (plantage, muet,
   audio invalide), `flagged` (fichier introuvable, quasi identique à l'init, niveau anormal,
   paramètre différent), sinon `ok`. Dépasser 0 dBFS n'est pas un défaut : le rendu est en flottant.
4. Lancer d'abord 50 presets, extrapoler la durée totale, puis demander le feu vert.

**Terminée quand :** au moins 97 % des presets sont rendus correctement, avec la liste des
échecs et leur raison. Durée réelle notée dans NOTES.md.

---

## Phase 3 — Carte
1. Embedding CLAP audio pour chaque rendu → data/embeddings/serum2.npy + table de correspondance.
2. Quelques descripteurs simples en plus (brillance, attaque, longueur du sustain), pour pouvoir
   expliquer pourquoi deux presets sont proches.
3. Projection 2D par UMAP (distance cosinus), paramètres dans config.toml, positions en base.
4. Voisins : les k plus proches dans l'espace d'embedding complet (pas sur la carte 2D).
5. Type manquant : vote des voisins, `category_source = guessed` dans la vue `preset_types`. Seuls les types
   devinés justes au moins 3 fois sur 4 sont écrits. Le vote est plus fiable que la comparaison
   texte ↔ audio prévue au départ, voir NOTES.md.
6. Recherche texte, en anglais : embedding CLAP de la requête → presets les plus proches.
7. Rapport data/reports/map.html : nuage interactif coloré par type, écoute au clic,
   voisins affichés.

**Terminée quand :** sur 10 presets tirés au hasard, l'utilisateur juge à l'oreille que les
voisins se ressemblent, et les grandes familles (basses, pads, plucks…) forment des zones visibles.

---

## Phase 4 — Plugin VST3 dans FL Studio
Changement de cap validé par l'utilisateur le 2026-12-11 : la carte est d'abord un plugin qui s'ouvre
dans FL Studio, pas une app à côté. Plugin VST3 arm64 en C++ (JUCE 9), dont l'interface est une page web
reprise de la carte de la phase 3. Tout est précalculé : la fenêtre s'ouvre en moins de 2 s.

4a. Plugin minimal : il s'ouvre dans FL, joue un rendu par la piste du mixeur, accepte du texte au clavier
    et laisse glisser un fichier preset. Test dans FL : Smart disable, clavier, glisser un preset sur Serum 1
    et Serum 2 (c'est l'essai 5a).
4b. La carte :
    - déplacement, zoom, mini-vue d'ensemble, couleurs par type (3 au plus, sur fond gris) avec légende ;
    - clic = sélection + écoute ; Maj + survol = écoute au survol ; volume (paramètre du plugin) ;
    - panneau « Proches de » avec navigation aux flèches ;
    - filtres synthé / type / pack / favoris ; recherche par nom, pack ou tag ; favoris ;
    - glisser un preset vers Serum, « Afficher dans le Finder » ;
    - rien ne joue pendant un export de FL.
4c. Rafraîchir : le plugin lance `sidus.refresh` (index, rendu, analyse, export de la carte) dans un
    processus séparé, en priorité basse et avec 4 rendus en parallèle. Progression visible, un seul
    rafraîchissement à la fois, reprise après interruption, il continue si FL est fermé. Confirmation
    demandée si la durée estimée dépasse 10 minutes.
    Carte figée : les points existants ne bougent plus, un nouveau preset se place parmi ses 10 sons les
    plus proches (mesure dans NOTES.md). Bouton séparé « Réorganiser la carte » : recalcul complet, en
    partant des positions actuelles.
4d. Installation dans `~/Library/Audio/Plug-Ins/VST3/Sidus.vst3` : seule écriture autorisée hors de
    data/, accordée par l'utilisateur le 2026-12-11. FL doit être fermé pour remplacer le plugin.

Reportés : la recherche texte CLAP (elle ne doit pas ralentir l'ouverture du plugin), l'épingle
(inutile, la fenêtre est dans FL).

**Terminée quand :** l'utilisateur s'est servi du plugin pendant une vraie session dans FL Studio,
rafraîchissement avec de nouveaux presets compris, et a listé ce qui manque.

---

## Phase 5 — Envoi vers FL Studio
5a. Glisser un preset depuis le plugin sur la fenêtre de Serum ouverte dans FL : fonctionne (essai 4a, 2026-12-11).
5b. Génération de .fst :
    1. Analyser les modèles de fl_templates/ (même format d'événements que les .flp, voir
       PyFLP) et repérer le bloc d'état du plugin.
    2. Comparer ce bloc à l'état produit par l'hôte de la phase 0 pour le même preset.
    3. Générer des .fst pour 3 presets → l'utilisateur les glisse dans le Channel Rack.
    4. Si ça marche : le plugin génère le .fst à la demande et on le glisse depuis la carte sur le
       Channel Rack, ce qui crée un vrai canal Serum. Option d'export en lot dans un sous-dossier
       « Sidus » des Plugin presets de FL, seulement après accord explicite.
5c. En option, à décider après 5b : héberger Serum 1 et 2 dans le plugin pour charger le preset au clic.
    Inconvénient : les projets FL dépendraient alors de Sidus.

**Terminée quand :** glisser un preset depuis le plugin crée dans FL un canal Serum 2 avec le bon son.

---

## Phase 6 — Vital
Lancée le 2026-12-12 à la demande de l'utilisateur, avec « Vital » dans le filtre synthé du plugin.
Essai jetable du même jour (NOTES.md) : Vital 1.5.5 s'ouvre sans fenêtre en 0,2 s, prend un `.vital` tel
quel comme état VST3 et relit les réglages demandés (4 presets, 1 seul écart, une conversion de vieux
preset). Le plan B (compiler un moteur à partir des sources) n'est donc pas nécessaire.

Bibliothèque de ce Mac : 249 `.vital` dans `~/Music/Vital` (le `data_directory` de `Vital.config`),
15 packs, dont 71 presets présents deux fois (« Confusion » et « Consciousness Vital Free Pack »).
Styles : Bass 105, Pad 28, SFX 25, Percussion 24, Sequence 23, Lead 16, Keys 15, Experiment 8, Template 2, aucun 3.

6a. Vital dans la chaîne Python :
    - `adapters/vital.py` : scan du dossier de données (chemin figé dans `config.toml`, section `[vital]`),
      pack = premier dossier ; auteur, commentaires et style lus dans le JSON. Le style donne le type
      (Bass → bass, Pad → pad, SFX → fx, Percussion → perc, Sequence → seq, Lead → lead, Keys → keys) ;
      sans style utile (Experiment, Template, vide), les règles habituelles sur le nom et les dossiers.
    - `VitalHost` : charge le `.vital` sur l'état d'init, relit l'état et prouve que Vital l'a pris
      (réglages comparés ; les conversions de vieux presets sont mesurées sur les 249 et listées dans NOTES.md).
    - Rendu avec le même protocole que Serum, dans le même sous-processus verrouillé ;
      `~/Library/Application Support/vital` rejoint les dossiers en lecture seule.
    - Validation sur `data/sample/vital/` (20 presets copiés), page d'écoute `data/reports/vital.html`,
      puis les 249 (2 min environ).
6b. Une seule carte : index, rendu, analyse et rafraîchissement traitent tous les synthés installés.
    Voisins, types devinés et carte calculés sur l'ensemble : « Proches de » mélange Serum et Vital.
    À l'arrivée de Vital, la carte reste figée : les points Serum ne bougent pas, chaque preset Vital
    se place parmi ses 10 sons les plus proches. « Réorganiser la carte » reste là pour tout recalculer.
6c. Le plugin (Sidus Dev d'abord) : bouton « Vital » dans le filtre synthé, « Vital » dans la fiche du
    preset, textes de glisser adaptés au synthé. Essai dans FL : glisser un preset sur la fenêtre de
    Vital (des utilisateurs disent qu'il ne l'accepte pas ; sinon, « Afficher dans le Finder » et plus
    tard les `.fst` de la phase 5).
6d. Après validation de 6a à 6c dans FL : Vital dans la version à installer (0.2.0). Vital est gratuit,
    donc Sidus devient utile à ceux qui n'ont pas Serum 2 : Vital détecté au premier lancement, Serum 2
    facultatif dès qu'un des deux est là. Plan détaillé à ce moment-là.

**Terminée quand :** les presets Vital sont sur la carte, filtrables dans le plugin dans FL, et les
voisins entre les deux synthés sont pertinents à l'oreille.

---

## Phase 7 — Partage
Avancée le 2026-12-12, avant les phases 5 et 6 : l'utilisateur veut faire tester Sidus. Le Mac d'abord,
Windows ensuite.

### 7a. Version Mac à installer (Apple Silicon)
Un testeur qui a Serum 2 installe Sidus, ouvre le plugin, et la carte de SES presets se construit seule.

1. Le plugin ne dépend plus du dossier du projet :
   - les fichiers de la page sont intégrés au plugin ;
   - les données de chaque utilisateur vont dans `~/Library/Application Support/Sidus/` : base, rendus
     (1 Go pour 2 100 presets), carte, favoris, journaux, environnement Python, modèle ;
   - la partie Python lit `config.toml` et son dossier de données là où `SIDUS_HOME` l'indique, que le
     plugin lui transmet ;
   - sur le Mac de développement, une version « Sidus Dev » (autre nom, autres codes VST3) garde le
     dossier du projet. Les deux versions peuvent coexister dans un même logiciel.
2. Premier lancement guidé, dans la fenêtre du plugin :
   - trouver Serum 2 et son dossier de presets (chemins habituels, sinon choix d'un dossier). Serum 1 est
     facultatif : sans lui, les .fxp sont ignorés ;
   - vérifier l'espace disque (3 Go environ) ;
   - installer la partie Python : Python 3.12 et les bibliothèques aux versions exactes du projet,
     vérifiées par empreinte (fait avec le Python autonome du `.pkg` et `pip`, plutôt qu'avec `uv`). Le modèle CLAP (776 Mo, Apache 2.0, révision figée) vient de
     Hugging Face et son empreinte est vérifiée ;
   - construire la carte avec le « Rafraîchir » actuel (index, rendu, analyse), progression et Arrêter
     compris. Environ 10 minutes pour 1 660 presets, 4 rendus à la fois. Tout ce qui est fait reste
     fait : interrompu, le premier lancement reprend où il en était.
3. Formats : VST3 (FL Studio, Ableton Live, Cubase, Bitwig, Studio One, Reaper) et AU (Logic Pro,
   GarageBand). AU validée par `auval`.
4. Installateur `.pkg` (`pkgbuild` et `productbuild`, fournis avec macOS). Il pose `Sidus.vst3` et
   `Sidus.component` dans `/Library/Audio/Plug-Ins/`, et les fichiers d'installation (Python autonome,
   versions figées, paquet `sidus`) dans `/Library/Application Support/Sidus/`. Taille : 32 Mo, le reste
   (1,1 Go) se télécharge au premier lancement.
5. Un LISEZMOI court : installer, débloquer le `.pkg` si macOS refuse de l'ouvrir, où trouver les
   journaux en cas de souci.
6. Ouverture à la communauté :
   - LICENSE (AGPL-3.0) ; README en anglais avec un résumé en français (ce que fait Sidus, installer,
     compiler depuis les sources) ; CONTRIBUTING (environnement de développement, tests, règles : dossiers
     de presets en lecture seule, aucun contenu sous licence dans le dépôt) ;
   - un script qui télécharge JUCE 9.0.7 et vérifie son empreinte (fait à la main jusqu'ici) ;
   - crédits : JUCE (AGPLv3), SDK VST3 (MIT), DawDreamer (GPL-3.0), modèle CLAP de LAION (Apache 2.0),
     sources d'inspiration déjà citées dans NOTES.md ;
   - vérifié le 2026-12-12 : l'historique git (13 commits) ne contient ni preset, ni rendu, ni base, ni
     chemin personnel, et l'auteur des commits a l'adresse « noreply » de GitHub ;
   - publication (créer le dépôt public « Sidus », pousser) : par l'utilisateur, ou par moi sur son accord
     explicite, jamais avant.

Vérifications :
- ici, par moi : tests automatiques ; premier lancement complet en partant d'un dossier vide, sur
  data/sample/ (téléchargements compris) ; plugin chargé dans DawDreamer ; `auval` ; contenu du `.pkg`.
  Je n'installe pas le `.pkg` sur ce Mac : il écrit dans /Library ;
- par l'utilisateur : sur un Mac qui n'a jamais vu Sidus (le Mac d'un testeur, ou une nouvelle session
  macOS qu'il crée lui-même), installation, premier lancement dans FL, puis un autre logiciel.

Hors de 7a : Mac Intel (torch n'existe plus pour eux, il faudrait passer le modèle par ONNX), Pro Tools
(format AAX, signature Avid), mises à jour automatiques.

**Terminée quand :** sur un Mac qui n'a jamais vu Sidus, le `.pkg` s'installe, le premier lancement
construit la carte des presets Serum 2 de cette machine, et elle marche dans FL et dans au moins un
autre logiciel. Le dépôt contient de quoi installer, compiler et contribuer.

### 7b. Windows
Sur le PC de l'utilisateur, avec Claude Code installé dessus : compiler avec Visual Studio Build Tools,
porter le glisser-déposer (OLE), le lancement en arrière-plan, les chemins de Serum 2 et la protection
des dossiers de presets (`sandbox-exec` n'existe que sur macOS). Plan détaillé après 7a.

### Décisions (2026-12-12)
- L'utilisateur : « Je veux que ça reste full gratuit et communautaire. » Tout le projet (plugin, page,
  chaîne Python) passe sous AGPLv3, sur un dépôt GitHub public « Sidus » ouvert aux contributions. Cela
  tranche la licence de JUCE (AGPLv3, pas de licence commerciale) et va avec DawDreamer (GPL-3.0).
- Aucun service payant : pas de compte Apple Developer, donc pas de signature ni de notarisation. Le
  LISEZMOI explique comment ouvrir le `.pkg` malgré l'avertissement de macOS.
- Installateur léger (50 Mo, téléchargements au premier lancement) : choix par défaut, l'utilisateur ne
  s'y est pas opposé.

---

## Phase 8 — Prêt pour plus de testeurs (0.2.0)
Demandée le 2026-12-13 : « il ne faut pas que ça bug si l'utilisateur n'a que Vital ou Serum », « s'adapter à la
langue utilisée dans FL Studio, ou au minimum être en anglais », « une interface plus épurée et moderne ».

8a. Un seul synthé suffit : Serum 2 seul, Vital seul, ou les deux.
    - L'accueil montre Serum 2, Serum 1 (facultatif) et Vital ; « Construire la carte » s'active dès qu'un synthé
      a des presets, et dit clairement quoi installer s'il n'y en a aucun.
    - `sidus.setup` accepte un premier lancement sans Serum 2 ; un synthé absent garde des réglages vides
      (aujourd'hui, un chemin vide passe pour présent : `Path("")` existe).
    - « Rafraîchir » regarde à nouveau quels synthés sont là : un synthé installé après coup rejoint la carte
      (Vital pour une installation 0.1.x aussi), les presets d'un synthé désinstallé la quittent.
    - Essais avec le vrai `.pkg`, dans des maisons de test : Serum 2 seul, Vital seul, les deux, aucun.
8b. Interface épurée. Enlevés : le bouton « Stop » du haut (Espace arrête toujours), le bouton « Écouter » (un clic
    écoute), la ligne brillance, attaque, durée, et les remarques du même genre dans les listes de voisins
    (« en commun : attaque… »). « Afficher dans le Finder » et « Copier le nom » passent dans un menu au clic
    droit sur un preset (fiche, listes, point de la carte). Favori : l'étoile seule, à côté du nom. Le reste :
    moins de cadres et de texte, l'aide derrière un bouton « ? », « Réorganiser la carte » dans un menu.
    Maquette dans l'aperçu du navigateur, validée sur captures avant de construire le plugin.
8c. Langue : anglais par défaut, français si FL est en français. Le plugin lit la langue de FL dans ses
    réglages, sans rien y changer (`~/Library/Preferences/Image-Line/reg.xml`, clé « Program language », `fr`
    ici ; FL propose de, en, es, fr, ja, ko, vi, zh). Hors de FL : la langue du Mac. Tous les textes de la page
    dans un fichier par langue ; la carte transmet des codes (types, raisons « à vérifier ») au lieu de phrases
    en français. LISEZMOI aussi en anglais.
8d. `dist/Sidus-0.2.0.pkg`, essayé ici dans les quatre cas de 8a, puis par l'utilisateur dans FL, en français
    et en anglais.

**Terminée quand :** un premier lancement réussit avec Serum 2 seul, avec Vital seul et avec les deux (vrai
`.pkg`, maisons de test) et explique quoi faire sans aucun des deux ; le plugin parle anglais quand FL est en
anglais et français quand il est en français ; l'utilisateur valide la nouvelle interface dans FL.

---

## État
- Phase 0 : terminée le 2026-12-11 (go). DawDreamer + VST3, environ 0,7 s par preset.
- Phase 1 : terminée le 2026-12-11. 2 113 presets en base, 5 fichiers écartés, 71 presets sans type.
  2 111 sont prêts pour la phase 2 : 1 032 `.SerumPreset` avec Serum 2 et 1 079 `.fxp` avec Serum 1
  (621 de la bibliothèque Serum 2, 458 d'usine de Serum 1). Les 2 autres sont des presets d'effet,
  non rendables
- Phase 2 : terminée le 2026-12-11. 2 111 presets rendus en 8 min 37 s : 2 100 corrects (99,5 %),
  9 à vérifier (8 fichiers introuvables, 1 presque identique à l'init) et 2 en échec, des kits de
  batterie muets sur la note jouée. Liste et raisons dans NOTES.md
- Phase 3 : terminée le 2026-12-11. 2 109 presets sur la carte, analysés en 87 s. Voisins jugés convaincants à l'oreille
  par l'utilisateur sur 10 presets au hasard. Basses, pads et percussions forment des zones nettes ; leads, effets et
  accords sont dispersés. Type deviné pour 44 des 71 presets sans type, 27 restent sans type. La recherche par texte
  fonctionne, avec des résultats inégaux
- Phase 4 : en cours. Nouveau cap le 2026-12-11 : plugin VST3 dans FL Studio (JUCE 9, interface web).
  4a validée dans FL le 2026-12-11 (son, clavier, glisser vers Serum). Projet renommé Sidus le même jour.
  4b validée dans FL le 2026-12-12 (carte, voisins, filtres, recherche, glisser vers Serum).
  4c validée dans FL le 2026-12-12 : deux presets enregistrés dans Serum 2, rafraîchis en 8 s, placés à côté
  de leurs originaux. Reste pour finir la phase : une vraie session de travail et la liste de ce qui manque
- Phase 5 : à faire
- Phase 6 : en cours, lancée le 2026-12-12. 6a faite : 249 presets Vital rendus, 100 % corrects, identiques refaits
  seuls, bibliothèque de Vital inchangée. 6b faite : une seule carte de 2 360 presets, les points Serum n'ont pas bougé,
  245 presets Vital sur 249 ont un Serum parmi leurs 10 voisins ; une copie identique n'est plus un voisin. 6c : filtre
  « Vital » et recherche par synthé dans la page, plugin compilé. Sidus Dev n'a pas pu être essayé dans FL (FL gardait
  sa fiche d'avant la phase 7a ; l'utilisateur a préféré tout nettoyer et passer par le `.pkg`). 6d avancée à la
  demande de l'utilisateur, le 2026-12-12 : `dist/Sidus-0.1.2.pkg`, Vital trouvé au premier lancement (son
  `Vital.config`, sinon ~/Music/Vital), montré sur l'accueil, ajouté aux réglages et à la carte ; Serum 2 reste
  obligatoire. Essai de la 0.1.2 dans FL le même jour : carte de 2 360 presets construite seule en 21 min, un seul
  premier lancement, « Vital marche » selon l'utilisateur. Vital refuse les presets glissés sur sa fenêtre : à la
  place, bouton « Copier le nom » (0.1.3), validé dans FL le même jour ; les `.fst` de la phase 5 feront mieux. Reste aussi le
  jugement à l'oreille des voisins (`data/reports/vital_neighbours.html`), puis pour 0.2.0 : Serum 2 facultatif, et Vital ajouté à une carte
  déjà construite (un « Rafraîchir » d'une 0.1.0 ou 0.1.1 ne l'ajoute pas)
- Phase 7 : avancée avant les phases 5 et 6, le 2026-12-12. 7a en cours : `dist/Sidus-0.1.0.pkg` (32 Mo, macOS 14
  minimum à cause de torch) construit et essayé ici sans rien installer. Premier lancement en partant de zéro sur
  data/sample/ : bibliothèques en 48 s, modèle en 13 s, 12 presets sur la carte en 53 s (les 11 `.fxp` écartés
  faute de Serum 1, comme prévu) ; rafraîchissement sans nouveauté en 0,9 s. Version installée chargée dans
  DawDreamer. Deux défauts trouvés et corrigés par ces essais (nom du paquet, pip trompé par `PYTHONPATH`).
  AU validée par `auval -strict` (25 tests passés). Essai de l'utilisateur sur ce Mac, dans FL, le 2026-12-12 :
  carte de 2 111 presets construite seule en 21 min, glisser vers Serum réussi. Défaut trouvé (trois premiers
  lancements pour trois clics, deux plantés) et corrigé dans `dist/Sidus-0.1.1.pkg`. Reste pour finir 7a : un essai
  sur un autre Mac et dans un autre logiciel que FL. 7b (Windows) : à faire
- Phase 8 : terminée le 2026-12-13, lancée le même jour à la demande de l'utilisateur (« Oui, lance »). 8a : Serum 2 seul, Vital
  seul ou les deux ; le plugin donne les synthés trouvés à chaque lancement, « Rafraîchir » compris ; un synthé qui
  part emporte ses presets de la carte ; l'accueil dit quoi installer sans aucun des deux. 8b : page sombre et
  épurée (une barre, fiche à glisser avec l'étoile, clic droit Finder / Copier le nom / favori, menu ⋯ pour
  Réorganiser et l'aide, touche ?), captures envoyées à l'utilisateur. 8c : anglais, ou français quand FL est en
  français (réglage lu dans `reg.xml`, NOTES.md), sinon la langue du Mac ; README.md en anglais à côté du LISEZMOI.
  8d : `dist/Sidus-0.2.0.pkg` (33 Mo), essayé ici dans des maisons de test : Serum 2 seul, Vital seul et les
  deux construisent leur carte, aucun synthé s'arrête net ; « Rafraîchir » ajoute Vital installé après coup puis
  le retire quand il part (NOTES.md). Essai de l'utilisateur dans FL le même soir : « Ça marche » ; `plugin.log`
  montre le français puis l'anglais selon la langue de FL. Point relevé : après une mise à jour, le premier ⟳ refait
  tout l'environnement Python et la barre ne dit que « Préparation… » : corrigé dans `dist/Sidus-0.2.1.pkg` (seul le paquet sidus
  est réinstallé quand les bibliothèques ne changent pas, 4 s au lieu d'une minute ; la barre montre la mise à jour). Essai
  de l'utilisateur dans FL le même soir : 0.2.1 installée, ⟳ réussi, carte de 2 360 presets au format 2. Guide des
  testeurs écrit (document à part) ; AU 0.2.1 validée par `auval -strict`. Reste de 7a : un essai dans un autre
  logiciel que FL et sur un autre Mac, par des testeurs. Dépôt prêt à publier le même jour, à la demande de
  l'utilisateur (« prépare-moi un dépôt public sur Github ») : README avec Vital, captures, l'idée venue du Nebula
  picker de FL, Windows prévu et ouvert aux contributeurs ; modèles de tickets (compte rendu de test, problème) ;
  CHANGELOG. Historique et `.pkg` relus : aucun nom, e-mail ni preset. Publication : sur feu vert de l'utilisateur ;
  donné le même soir (« Oui, publie ») : dépôt public https://github.com/JimixWav/Sidus, version v0.2.1 (étiquette sur
  53f5534, `.pkg` retéléchargé depuis GitHub, même empreinte), ticket Windows #1 (« help wanted »)
