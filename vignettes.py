"""Vignettes des objets, costumes, coupes et effets du jeu (2026-12-23, distribution) : le logiciel n'en fournit aucune, sa
vue 3D les photographie sur l'ordinateur de l'utilisateur, a partir de son jeu, quand elles paraissent a l'ecran
(vignettes.js, vue3d.html photoObjet / photoTenue / photoEffet). Rangees dans %LOCALAPPDATA%\\TheMoviesMachinima\\vignettes ;
un dossier vignettes_<sorte> a cote du code (rendus d'avant) passe d'abord.
"""
import os, re

import dossiers

HERE = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.join(dossiers.LOCAL, "vignettes")
ADRESSES = {"objets": "/app/objet/vignette?nom=%s.jpg", "costumes": "/app/costume/vignette?nom=%s.jpg", "coiffures": "/star/coiffure?nom=%s.jpg",
            "effets": "/createur/vignette_effet?nom=%s"}
FICHIERS = {"objets": ".msh", "costumes": ".cos", "coiffures": ".msh", "effets": ".par"}
_CLE = re.compile(r"jeu\.(objets|costumes|coiffures|effets)\.([\w .()+-]+)$")


# Modeles dont le rendu a ete corrige depuis v1.0.1 (carrosserie absente ou trouee, msh.py "decoupe") : leur photo change de
# nom sur l'ordinateur de l'utilisateur, celle d'avant n'est plus lue.
REFAITES = {("objets", "p_car_1990_sprt"): "_2", ("objets", "p_car_1960_300f"): "_2"}


def _chemins(sorte, nom):
    nom = os.path.basename(nom)
    return os.path.join(HERE, "vignettes_" + sorte, nom + ".jpg"), os.path.join(RACINE, sorte, nom + REFAITES.get((sorte, nom), "") + ".jpg")


def lire(sorte, nom):
    for p in _chemins(sorte, nom):
        if os.path.isfile(p):
            with open(p, "rb") as f:
                return f.read()
    return None


def adresse(sorte, nom):
    """Adresse de la vignette, None si elle n'est pas encore prise."""
    from urllib.parse import quote
    return ADRESSES[sorte] % quote(nom) if any(os.path.isfile(p) for p in _chemins(sorte, nom)) else None


def cle(sorte, nom):
    """Cle sous laquelle la page demande puis range la photo."""
    return f"jeu.{sorte}.{nom}"


def lire_cle(texte):
    m = _CLE.match(texte)
    return m.groups() if m else None


def ecrire(sorte, nom, data):
    chemin = _chemins(sorte, nom)[1]
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin + ".tmp", "wb") as f:
        f.write(data)
    os.replace(chemin + ".tmp", chemin)
