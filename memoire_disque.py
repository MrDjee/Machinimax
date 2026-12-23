"""Calculs gardes sur le disque (chargement plus rapide des scenes, 2026-11-11).

La vue garde deja en memoire les simulations de scene, les hauteurs du sol, les animations, les pistes et les modeles :
une scene rouverte s'affiche en 1 s. Ce module les range aussi sur le disque, pour que la premiere ouverture apres un
redemarrage de l'atelier soit aussi rapide, pour toute scene deja ouverte une fois.

Jamais d'ancien resultat : le dossier porte une cle de version, l'empreinte de tous les fichiers du programme (.py,
catalogue.json) et de la liste des archives du jeu (nom, taille, date). Le moindre changement de code ou
d'archive donne un nouveau dossier ; les anciens sont effaces. Taille bornee (2 Go : les plus anciens fichiers partent).
Les stars (tetes ud_..., modifiables dans le StarMaker) ne sont jamais rangees ici.
"""
import glob, hashlib, os, pickle, shutil, threading, zlib

import dossiers, jeu

HERE = os.path.dirname(os.path.abspath(__file__))
RACINE = dossiers.dossier(dossiers.LOCAL, "cache_calculs")
LIMITE = 2_000_000_000
_verrou = threading.Lock()
_dossier = None


def version():
    """Empreinte du programme et des archives du jeu."""
    h = hashlib.sha256()
    for chemin in sorted(glob.glob(os.path.join(HERE, "*.py")) + [os.path.join(HERE, "catalogue.json"), os.path.join(HERE, "portes_decor.json"), os.path.join(HERE, "pieces_decor.json"), os.path.join(HERE, "catalogue_animations.json")]):
        try:
            with open(chemin, "rb") as f:
                h.update(os.path.basename(chemin).encode() + b"\0" + f.read())
        except OSError:
            continue
    for chemin in sorted(glob.glob(os.path.join(jeu.PAK, "*.pak"))):
        st = os.stat(chemin)
        h.update(f"{os.path.basename(chemin)}|{st.st_size}|{int(st.st_mtime)}".encode())
    # Mods actifs (mods.py) : autre dossier par jeu de mods, "<programme>_<mods>" ; sans mod, le dossier du programme.
    import mods
    m = mods.empreinte()
    return h.hexdigest()[:16] + ("_" + m if m else "")


def reset():
    """Mods changes (ecran Mods) : la prochaine lecture recalcule la version."""
    global _dossier
    with _verrou:
        _dossier = None


def dossier():
    """Dossier de la version courante (cree a la premiere utilisation ; les autres versions sont effacees)."""
    global _dossier
    with _verrou:
        if _dossier is None:
            _dossier = os.path.join(RACINE, version())
            os.makedirs(_dossier, exist_ok=True)
            # Autre version du programme : effacee. Meme programme, autres mods : gardee (on revient vite a un jeu de mods
            # deja vu), 4 au plus, les plus anciennes effacees.
            prog = os.path.basename(_dossier).split("_")[0]
            voisins = []
            for autre in glob.glob(os.path.join(RACINE, "*")):
                if os.path.isdir(autre) and os.path.normcase(autre) != os.path.normcase(_dossier):
                    if os.path.basename(autre).split("_")[0] != prog:
                        shutil.rmtree(autre, ignore_errors=True)
                    else:
                        voisins.append(autre)
            os.utime(_dossier)
            for autre in sorted(voisins, key=os.path.getmtime)[:-4] if len(voisins) > 4 else []:
                shutil.rmtree(autre, ignore_errors=True)
            _borner(_dossier)
        return _dossier


def _borner(chemin):
    fichiers = []
    for base, _, noms in os.walk(chemin):
        for n in noms:
            p = os.path.join(base, n)
            try:
                st = os.stat(p)
                fichiers.append((st.st_mtime, st.st_size, p))
            except OSError:
                pass
    total = sum(s for _, s, _ in fichiers)
    for _, s, p in sorted(fichiers):
        if total <= LIMITE * 0.75:
            break
        try:
            os.remove(p)
            total -= s
        except OSError:
            pass


def _chemin(espace, cle):
    nom = hashlib.sha256(repr(cle).encode("utf-8", "replace")).hexdigest()[:32]
    return os.path.join(dossier(), espace, nom[:2], nom)


def lire(espace, cle):
    """Octets ranges pour (espace, cle), ou None."""
    try:
        with open(_chemin(espace, cle), "rb") as f:
            return zlib.decompress(f.read())
    except (OSError, zlib.error):
        return None


def ecrire(espace, cle, data):
    """Range des octets (compresses) ; ecriture dans un fichier temporaire puis renommage (jamais de fichier a moitie)."""
    try:
        p = _chemin(espace, cle)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".%d.tmp" % threading.get_ident()
        with open(tmp, "wb") as f:
            f.write(zlib.compress(data, 3))
        os.replace(tmp, p)
    except OSError:
        pass


def lire_objet(espace, cle):
    data = lire(espace, cle)
    if data is None:
        return None
    try:
        return pickle.loads(data)
    except Exception:
        return None


def ecrire_objet(espace, cle, objet):
    try:
        ecrire(espace, cle, pickle.dumps(objet, protocol=pickle.HIGHEST_PROTOCOL))
    except Exception:
        pass
