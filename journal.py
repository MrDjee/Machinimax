"""Journal de Machinimax (2026-12-21) : erreurs des requetes du serveur et requetes longues ou bloquees, pour retrouver la
cause d'un blocage qu'on ne sait pas reproduire (le serveur tourne sous pythonw : sans journal, ses erreurs sont perdues).

Fichier : %LOCALAPPDATA%\\TheMoviesMachinima\\journal\\serveur.txt ; la fenetre Electron (electron/main.js) ecrit fenetre.txt
a cote. Au-dela de 2 Mo, le fichier devient serveur.ancien.txt et un nouveau commence. Une meme erreur (meme adresse, meme
message) n'est notee que 5 fois.
"""
import os, sys, threading, time, traceback

DOSSIER = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "TheMoviesMachinima", "journal")
FICHIER = os.path.join(DOSSIER, "serveur.txt")
TAILLE_MAX = 2_000_000
# Requete encore en cours apres ce temps : notee avec la pile de tous les fils occupes (qui attend quoi). Certaines sont
# longues sans etre bloquees (export video, premier calcul d'une scene) : le journal dit seulement "longue".
SEUIL = 30.0

_verrou = threading.Lock()
_vus = {}
_en_cours = {}  # fil -> [requete, debut, deja notee]
_guet = None


def ecrire(texte, cle=None, fois=5):
    if cle is not None:
        n = _vus.get(cle, 0)
        if n >= fois:
            return
        _vus[cle] = n + 1
    try:
        with _verrou:
            os.makedirs(DOSSIER, exist_ok=True)
            if os.path.exists(FICHIER) and os.path.getsize(FICHIER) > TAILLE_MAX:
                os.replace(FICHIER, os.path.join(DOSSIER, "serveur.ancien.txt"))
            with open(FICHIER, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + texte.rstrip() + "\n")
    except OSError:
        pass


def erreur(requete):
    """A appeler dans un except : la pile de l'erreur."""
    exc = sys.exc_info()[1]
    if isinstance(exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
        return  # page fermee ou rechargee pendant la reponse
    ecrire(f"ERREUR {requete}\n{traceback.format_exc()}", (requete.split("?")[0], type(exc).__name__, str(exc)[:200]))


def debut(requete):
    _en_cours[threading.get_ident()] = [requete, time.time(), False]


def fin():
    _en_cours.pop(threading.get_ident(), None)


def _surveiller():
    while True:
        time.sleep(5)
        maintenant = time.time()
        longues = [e for e in list(_en_cours.values()) if not e[2] and maintenant - e[1] > SEUIL]
        if not longues:
            continue
        for e in longues:
            e[2] = True
        piles = sys._current_frames()
        lignes = [f"LONGUE (en cours depuis {maintenant - e[1]:.0f} s) : {e[0]}" for e in longues]
        for fil, e in list(_en_cours.items()):
            if fil in piles:
                lignes.append(f"  fil {fil}, {e[0]} ({maintenant - e[1]:.0f} s) :\n" + "".join(traceback.format_stack(piles[fil])))
        ecrire("\n".join(lignes))


def demarrer():
    global _guet
    if _guet is None:
        ecrire(f"--- serveur demarre (processus {os.getpid()}, Python {sys.version.split()[0]})")
        _guet = threading.Thread(target=_surveiller, daemon=True, name="journal")
        _guet.start()
