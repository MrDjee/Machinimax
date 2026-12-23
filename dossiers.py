"""Ou vont les fichiers que le logiciel ecrit (2026-12-23, distribution) : jamais dans son propre dossier, que l'utilisateur
remplace a chaque nouvelle version (et qui peut etre protege en ecriture).
  - ses creations (voix, videos, stars supprimees) : Documents\\Machinimax, a cote des projets, scenes et mods ;
  - ce qui se refabrique (calculs, images) : %LOCALAPPDATA%\\TheMoviesMachinima.
Un dossier deja present a cote du code (installation d'avant ce changement) reste utilise : rien n'est deplace ni perdu.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DOCUMENTS = os.path.join(os.path.expandvars(r"%USERPROFILE%"), "Documents", "Machinimax")
LOCAL = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "TheMoviesMachinima")


def dossier(racine, nom, ancien=None):
    """Dossier `nom` de racine (DOCUMENTS ou LOCAL), sauf si le dossier `ancien` (meme nom par defaut) existe a cote du code."""
    vieux = os.path.join(HERE, ancien or nom)
    return vieux if os.path.isdir(vieux) else os.path.join(racine, nom)
