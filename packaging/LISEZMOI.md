# Sidus : installer et essayer

Sidus place tes presets Serum 2 et Vital sur une même carte, selon leur son : les sons qui se ressemblent sont
voisins. Tu cliques sur un point pour l'écouter, tu glisses un preset sur la fenêtre de Serum pour l'y charger.
Vital ne prend pas les presets glissés : « Copier le nom », puis colle-le dans la recherche de ses presets.

## Ce qu'il faut

- Un Mac avec puce Apple (M1 ou plus récent), sous macOS 14 Sonoma ou plus récent.
- Serum 2, avec ses presets. Vital est facultatif : s'il est installé, ses presets rejoignent la carte.
- Environ 4 Go libres, et Internet au premier lancement.
- Un logiciel de musique qui charge les VST3 (FL Studio, Ableton Live, Cubase, Bitwig, Studio One, Reaper)
  ou les Audio Units (Logic Pro, GarageBand).

## Installer

1. Double-clique sur `Sidus-0.1.3.pkg`.
2. macOS refuse peut-être de l'ouvrir (« Apple ne peut pas vérifier… ») : Sidus est gratuit et n'a pas de
   compte développeur Apple, qui est payant. Clique sur **OK**, puis ouvre **Réglages Système** →
   **Confidentialité et sécurité**. Tout en bas, en face de « Sidus-0.1.3.pkg a été bloqué », clique sur
   **Ouvrir quand même**, puis confirme avec ton mot de passe.
3. Suis l'installateur. Il pose le plugin dans `/Library/Audio/Plug-Ins/` (VST3 et Audio Unit).

## Premier lancement

1. Dans ton logiciel, fais rechercher les nouveaux plugins si besoin, puis ajoute **Sidus** comme instrument
   (fabricant : Sidus).
2. Ouvre sa fenêtre. Sidus vérifie que Serum 2 (et Vital, s'il est là) est installé, trouve tes presets (bouton **Changer…** si tu les
   ranges ailleurs) et l'espace disque.
3. Clique sur **Construire la carte**. Sidus installe ce qu'il lui faut (1,1 Go à télécharger, 2,2 Go une fois installé), puis écoute
   chacun de tes presets : une dizaine de minutes pour 1 500 presets sur un M1, plus le téléchargement.
   Tu peux continuer à travailler, ou fermer la fenêtre : le travail continue. Si tu l'arrêtes, il reprend
   là où il en était.
4. La carte s'affiche quand c'est fini. Plus tard, après avoir ajouté des presets, clique sur
   **⟳ Rafraîchir** : seuls les nouveaux sont écoutés.

Sidus ne modifie jamais tes presets : il les lit, c'est tout.

## Où sont les fichiers

- Le plugin : `/Library/Audio/Plug-Ins/VST3/Sidus.vst3` et `/Library/Audio/Plug-Ins/Components/Sidus.component`.
- Ce qu'il installe pour lui : `/Library/Application Support/Sidus/`.
- Tes données (environnement Python, modèle d'écoute, rendus, carte, favoris) :
  `~/Library/Application Support/Sidus/`. Dans le Finder : menu **Aller** → **Aller au dossier…**, puis colle
  ce chemin.

## En cas de problème

Envoie ces deux fichiers, avec ce que tu faisais et ce que tu as vu :

- `~/Library/Application Support/Sidus/data/logs/plugin.log` (le plugin) ;
- `~/Library/Application Support/Sidus/data/logs/refresh.log` (l'installation et l'écoute des presets).

## Désinstaller

Supprime `Sidus.vst3`, `Sidus.component` et le dossier `/Library/Application Support/Sidus` (mot de passe
demandé), puis `~/Library/Application Support/Sidus` pour effacer tes données.

---

Sidus est un logiciel libre et gratuit (licence AGPL-3.0). Son code est ouvert à tous, et chacun peut y
contribuer.
