"""Textes du jeu, dans la langue du logiciel (dossier_textes) : CLE, 0, groupe, 0, 2 octets (? ou 0 dans l'extension), texte UTF-16 termine par deux zeros."""
import os, re

import jeu

TEXTS = os.path.join(jeu.TEXTES, "stringdatabase.lhts")
ADDON = os.path.join(jeu.TEXTES, "stringdatabase_addon1.lhts")


def dossier_textes():
    """Dossier des textes du jeu dans la langue du logiciel (langues.code_jeu : EN-UK, FR-FR...), cherche par jeu.py (jeu ou
    autre installation du reglage "textes") ; sinon l'anglais, sinon celui de la langue du jeu (jeu.TEXTES)."""
    import langues
    for code in (langues.code_jeu(), jeu.LANGUE_DEFAUT):
        d = jeu.dossier_textes(code)
        if d:
            return d
    return jeu.TEXTES


def load_texts():
    out = {}
    d = dossier_textes()
    for path in (os.path.join(d, "stringdatabase.lhts"), os.path.join(d, "stringdatabase_addon1.lhts")):
        try:
            d = open(path, "rb").read()
        except OSError:
            continue
        # Base : champ de 2 octets "?\0" (fichiers francais) ou "\xff\0" (anglais, meme structure) ; l'extension (ADDON1_*) a
        # aussi "\0\0" a la place. Les cles deja lues gardent leur texte.
        for pattern in (rb"([A-Z][A-Z0-9_\-]{2,})\0[A-Z]*\0[?\xff]\0",rb"([A-Z][A-Z0-9_\-]{2,})\0[A-Z]*\0\0\0(?=[^\0]\0)"):
            for m in re.finditer(pattern, d):
                p = e = m.end()
                while e + 1 < len(d) and (d[e] or d[e + 1]):
                    e += 2
                out.setdefault(m.group(1).decode(), d[p:e].decode("utf-16-le", "ignore"))
    return out


_INDEX = {}


def lookup(texts, key):
    """Texte d'une cle du jeu (FLT_DIRECTION_LEFT, SLD_DIRECTION...). Dans le fichier, un octet de longueur precede la cle et
    passe parfois pour une lettre (WFLT_DIRECTION_LEFT) ; l'extension prefixe ses cles de ADDON1_.
    Machinimax (2026-12-16) : jusqu'a trois octets parasites (RGBLURB_CARRYAROUND, LADDON1_SCENE_RADIOLISTEN, O3SCENE_...) ;
    avec ces trois coupes, les 9721 scenes ont leur nom et leur description (regle deduite des textes, pas lue dans l'exe).
    Une cle exacte passe toujours avant une cle coupee."""
    index = _INDEX.get(id(texts))
    if index is None:
        index = {}
        for k, v in texts.items():
            index.setdefault(k, v)
        for cut in (1, 2, 3):
            for k, v in texts.items():
                if len(k) > cut + 3:
                    index.setdefault(k[cut:], v)
        _INDEX[id(texts)] = index
    key = key.upper()
    for k in (key, "ADDON1_" + key):
        if k in index:
            return index[k]
    return None
