"""Ou vont les fichiers que le logiciel ecrit (2026-12-23, distribution) : jamais dans son propre dossier, que l'utilisateur
remplace a chaque nouvelle version (et qui peut etre protege en ecriture).
  - ses creations (voix, videos, stars supprimees) : Documents\\Machinimax, a cote des projets, scenes et mods ;
  - ce qui se refabrique (calculs, images) : %LOCALAPPDATA%\\TheMoviesMachinima.
Un dossier deja present a cote du code (installation d'avant ce changement) reste utilise : rien n'est deplace ni perdu.
"""
import ctypes, os

HERE = os.path.dirname(os.path.abspath(__file__))


def documents_windows():
    """Le vrai dossier Documents du compte, que Windows peut ranger ailleurs que dans %USERPROFILE% (OneDrive, autre disque) :
    SHGetFolderPathW(CSIDL_PERSONAL), la fonction dont se sert le jeu (importee par MoviesSE.exe). None s'il ne repond pas."""
    try:
        chemin = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, chemin) == 0 and chemin.value:
            return chemin.value
    except (AttributeError, OSError):
        pass
    return None


def dans_documents(nom):
    """Dossier `nom` de Documents. Avant le 2026-12-23, le logiciel ecrivait toujours dans %USERPROFILE%\\Documents : s'il y a
    des creations la-bas et pas dans le vrai Documents, elles restent utilisees (rien n'est deplace ni perdu).
    MACHINIMAX_DOCUMENTS : autre dossier Documents, toujours pris tel quel (essais, sans toucher aux vraies creations)."""
    if os.environ.get("MACHINIMAX_DOCUMENTS"):
        return os.path.join(os.path.abspath(os.environ["MACHINIMAX_DOCUMENTS"]), nom)
    ancien = os.path.join(os.path.expandvars(r"%USERPROFILE%"), "Documents", nom)
    vrai = os.path.join(documents_windows() or os.path.dirname(ancien), nom)
    rempli = lambda d: os.path.isdir(d) and bool(os.listdir(d))
    try:
        return ancien if rempli(ancien) and not rempli(vrai) else vrai
    except OSError:
        return vrai


DOCUMENTS = dans_documents("Machinimax")
LOCAL = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "TheMoviesMachinima")


def dossier(racine, nom, ancien=None):
    """Dossier `nom` de racine (DOCUMENTS ou LOCAL), sauf si le dossier `ancien` (meme nom par defaut) existe a cote du code."""
    vieux = os.path.join(HERE, ancien or nom)
    return vieux if os.path.isdir(vieux) else os.path.join(racine, nom)
