"""Voix du film (piste audio du banc de montage) : fichiers audio du joueur, gardes dans machinima\\voix, et leur analyse
de synchro labiale (levres.py), gardee a cote pour ne jamais la refaire.

Un fichier ajoute est copie sous un nom tire de son contenu (16 chiffres hexadecimaux + extension) : le meme son ajoute
deux fois n'est garde qu'une fois. L'analyse d'un fichier par un moteur (jeu, rhubarb, rhubarb_en, whisperx) est
enregistree dans <nom>.<moteur>.json : {duree, courbes [E, O, A], texte (WhisperX)}.
"""
import hashlib, json, os, re, threading

import numpy as np

import dossiers, langues

HERE = os.path.dirname(os.path.abspath(__file__))
DOSSIER = dossiers.dossier(dossiers.DOCUMENTS, "Voix", "voix")
MOTEURS = ("jeu", "rhubarb", "rhubarb_en", "whisperx")
NOM = re.compile(r"^[0-9a-f]{16}\.[a-z0-9]{1,5}$")
TAUX = 44100
_verrous, _verrou = {}, threading.Lock()


def chemin(fichier):
    if not isinstance(fichier, str) or not NOM.match(fichier):
        raise ValueError(langues.t("voix.nom_invalide"))
    return os.path.join(DOSSIER, fichier)


def ajouter(data, nom):
    """Copie un fichier audio (octets) dans le dossier des voix. Renvoie {fichier, nom, duree}."""
    import levres
    if not data:
        raise ValueError(langues.t("voix.fichier_vide"))
    ext = os.path.splitext(nom or "")[1].lower().lstrip(".")
    ext = ext if re.match(r"^[a-z0-9]{1,5}$", ext) else "audio"
    fichier = hashlib.sha1(data).hexdigest()[:16] + "." + ext
    os.makedirs(DOSSIER, exist_ok=True)
    p = chemin(fichier)
    if not os.path.isfile(p):
        with open(p, "wb") as f:
            f.write(data)
    x, sr = levres.lire(data)
    if not len(x):
        raise ValueError(langues.t("voix.illisible"))
    return {"fichier": fichier, "nom": os.path.basename(nom or fichier), "duree": round(len(x) / sr, 4)}


def moteurs():
    """Moteurs d'analyse installes sur cet ordinateur (les autres sont grises dans le banc)."""
    import levres
    rhubarb = os.path.isfile(levres.RHUBARB)
    whisperx = os.path.isfile(os.path.join(levres.WHISPERX, "env", "Scripts", "python.exe"))
    return {"jeu": True, "rhubarb": rhubarb, "rhubarb_en": rhubarb, "whisperx": whisperx}


def analyse(fichier, moteur, texte=None):
    """Analyse de synchro labiale d'une voix par un moteur, calculee une fois puis lue dans le cache."""
    import levres
    if moteur not in MOTEURS:
        raise ValueError(langues.t("voix.moteur_inconnu", nom=moteur))
    p = chemin(fichier)
    suffixe = moteur + ("-" + hashlib.sha1(texte.encode("utf-8")).hexdigest()[:8] if texte else "")
    cache = p + "." + suffixe + ".json"
    with _verrou:
        v = _verrous.setdefault(cache, threading.Lock())
    # Un seul calcul a la fois par fichier et moteur (le banc peut redemander pendant une analyse WhisperX).
    with v:
        try:
            return json.load(open(cache, encoding="utf-8"))
        except (OSError, ValueError):
            pass
        with open(p, "rb") as f:
            r = levres.analyser(f.read(), moteur, texte)
        out = {"duree": r["duree"], "courbes": r["courbes"], "moteur": moteur, **({"texte": r["texte"]} if r.get("texte") else {})}
        with open(cache, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False)
        return out


def donnees(fichier):
    with open(chemin(fichier), "rb") as f:
        return f.read()


def echantillons(fichier):
    """Voix en flottants stereo (n, 2) a 44,1 kHz, pour le mixage de l'export (ambiance.mixer)."""
    import levres
    x, sr = levres.lire(donnees(fichier))
    x = np.asarray(x, dtype=np.float32) / 32768
    if sr != TAUX and len(x):
        x = np.interp(np.arange(int(len(x) * TAUX / sr)) * sr / TAUX, np.arange(len(x)), x).astype(np.float32)
    return np.repeat(x[:, None], 2, axis=1), TAUX
