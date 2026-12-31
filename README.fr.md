# Machinimax

**[🇬🇧 Read this page in English](README.md)** · **[💬 Rejoindre le serveur Discord](https://discord.gg/pxdnawV7Ps)**

Machinimax est un logiciel Windows gratuit pour créer des machinimas avec les décors, les acteurs et les animations de *The Movies*
(Lionhead, 2005). Il lit les fichiers de ton propre jeu et met autour un vrai studio : vue 3D en temps réel, caméras libres, éclairage,
banc de montage et export vidéo jusqu'en 4K.

![L'atelier : un décor, une scène et ses acteurs](docs/images/fr-atelier.jpg)

> **Il faut posséder le jeu.** Machinimax ne contient aucun fichier de *The Movies*. Le jeu **et** son extension *Stunts & Effects*
> doivent être installés sur ton ordinateur. Tu n'as jamais besoin de lancer
> le jeu : Machinimax lit seulement ses fichiers, sans les modifier.

## Télécharger

1. Va sur la [**dernière version**](../../releases/latest) et télécharge `Machinimax.zip` (environ 330 Mo).
2. Clic droit sur le fichier, puis **Extraire tout**. Ne lance pas le logiciel depuis l'intérieur du zip.
3. Ouvre le dossier extrait et lance **`Machinimax.exe`**.
4. Si Windows affiche « Windows a protégé votre ordinateur », clique sur **Informations complémentaires**, puis **Exécuter quand même**.
   Ce message apparaît parce que le logiciel n'a pas de signature payante.
5. La première ouverture peut prendre une quinzaine de secondes sans rien afficher. Machinimax cherche ensuite ton jeu, ou demande son dossier.

Il n'y a rien d'autre à installer. Pour enlever Machinimax, supprime son dossier et `%LOCALAPPDATA%\TheMoviesMachinima`. Tes films
restent dans `Documents\Machinimax`.

**Il faut :** Windows 10 ou 11 (64 bits), 2 Go d'espace libre, *The Movies* avec *Stunts & Effects*.

## Ce que tu peux faire

- **Tourner des scènes.** Choisis un décor et une de ses scènes, distribue les rôles, change les tenues, les coiffures et le maquillage, ajoute des objets.
- **Diriger la caméra.** Fais tes propres plans, avec mouvements, mise au point, caméra à l'épaule et repères de cadrage, ou garde la caméra du jeu.
- **Éclairer.** Météo, projecteurs, lampes torches et phares de voitures, ombres, étalonnage des couleurs, préréglages enregistrés.
- **Créer tes propres scènes** dans le Scene Creator, à partir de milliers d'animations du jeu, avec trajets, animaux, véhicules, effets et sons.
- **Créer tes propres stars** avec le StarMaker intégré.
- **Monter.** Coupe et range les plans, ajoute des fondus, des sons et des voix. Les lèvres suivent tes enregistrements.
- **Exporter** une vidéo MP4, du 1080p à la 4K, à 30 ou 60 images par seconde.
- **Ajouter tes modèles** (glTF ou OBJ, faits par exemple dans Blender) : objets, décors, tenues, coiffures, animaux.

| Scene Creator | Banc de montage | StarMaker |
|---|---|---|
| ![Scene Creator](docs/images/fr-scene-creator.jpg) | ![Banc de montage](docs/images/fr-montage.jpg) | ![StarMaker](docs/images/fr-starmaker.jpg) |

Le logiciel et son aide sont en français et en anglais. Appuie sur **F1** à tout moment, ou suis la visite guidée au premier lancement.
Les noms des décors et des scènes viennent de ton jeu, dans sa langue.

## Un problème ?

Regarde d'abord la page « Un problème ? » de l'aide intégrée. Si cela ne suffit pas, demande sur le [serveur Discord](https://discord.gg/pxdnawV7Ps) (salon `francais`) ou ouvre une [« issue »](../../issues) (un signalement), en
français ou en anglais : dis ce que tu as fait, ce qui s'est passé et quelle version tu as téléchargée. Joindre ces deux fichiers aide
beaucoup. Pour les trouver, colle ceci dans la barre d'adresse de l'Explorateur de fichiers :

```
%LOCALAPPDATA%\TheMoviesMachinima\journal
```

Ils peuvent contenir des noms de dossiers de ton ordinateur, comme ton nom d'utilisateur Windows : relis-les avant de les partager.

C'est un projet de loisir, partagé tel quel, sans promesse d'assistance ni de mises à jour.

## Le modifier, le partager

Le code est sous [licence 0BSD](LICENSE) : utilise-le, modifie-le, partage-le, vends-le, sans rien demander et sans citer personne.
Il est lisible tel quel, dans le dossier `logiciel` du téléchargement. Modifie un fichier, relance Machinimax, et le changement est là.

- [`CLAUDE.md`](CLAUDE.md) explique comment le logiciel est construit (en anglais). Les assistants comme Claude Code s'en servent aussi : ouvre le
  dossier `logiciel` et demande la modification que tu veux.
- [`docs/FORMATS.md`](docs/FORMATS.md) décrit les formats de fichiers du jeu (en anglais).
- Les outils joints (Python, Electron, FFmpeg, Rhubarb...) gardent leur propre licence : voir [`THIRD_PARTY.md`](THIRD_PARTY.md).

Ce dépôt ne contient que le code. Pour le faire marcher, le plus simple est de télécharger la dernière version et de remplacer son dossier
`logiciel` par ces fichiers.

## Mentions

*The Movies* et *Stunts & Effects* appartiennent à leurs ayants droit. Machinimax est un projet de fan non officiel, ni affilié à eux
ni approuvé par eux.
