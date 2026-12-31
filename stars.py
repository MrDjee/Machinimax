"""Stars du StarMaker (Jeu\\StarMaker.exe, editeur de stars de Lionhead).

Une star = un dossier Documents\\The Movies\\StarMaker\\<AAAA_MM_JJ_hh_mm_ss>\\ : star.hd, info.sm, thumb.dds.
Le jeu la designe par la tete "ud_<dossier>" (film .trl : champ de la tete de l'acteur) et lit alors <dossier>\\star.hd
au lieu de Data\\Heads (MoviesSE.exe FUN_00a18e50, StarMaker.exe FUN_00442630 : prefixe "ud_" sur 3 caracteres).

star.hd : meme format que les tetes du jeu (en-tete 0x94 octets puis 996 sommets), sommets deja deformes par le StarMaker
(melange des deux tetes de depart et curseurs du visage). En-tete (MoviesSE FUN_009d28b0, verifie sur deux stars) :
  +0 version 4, +1 drapeau 1 (star), +2 u16 / 65535 : dosage de la peau B (FUN_009d28b0 -> FUN_009d0e50, lu par
  FUN_009d1cb0 pour une star), +4 et +8 couleurs de peau jeune et agee (BGRA), +0x0C peau A (.dds), +0x2C peau B (.dds,
  vide sans melange), +0x4C tete de depart A (.hd), +0x6C tete B (.hd), +0x8C flottant : melange des formes (deja
  applique aux sommets ; leurs blocs 1 et 2 sont ceux des deux tetes melangees a ce dosage).
info.sm (FUN_00a1d460, version 2) : +4 taille, +0xC genre (1 homme, 0 femme), +0x14 minceur (poids de la fiche =
  60 + 20 x (1 - minceur)), +0x48 / +0x68 tetes A et B, +0x88 coiffure (.msh), +0xA8 melange, +0xB4 age (fiche =
  18 + 47 x age ; import du jeu FUN_00a1db90), +0xB0... choix (couleurs, maquillage : pas encore decodes),
  +0xD0 curseurs et attributs (flottants, 0,5 au neutre), +0x180 nom (UTF-16).
"""
import io, os, re, struct

import dossiers, jeu

DOSSIER = os.path.join(jeu.DOCUMENTS, "StarMaker")
# Brouillon de la star en cours d'edition dans le StarMaker de l'atelier (fabrique_star, starmaker.html) : tete
# "ud_brouillon_<n>", rangee hors du dossier du jeu (le jeu ne la voit pas), un numero par etat pour que la vue 3D
# recharge modeles et textures.
BROUILLON = dossiers.dossier(dossiers.LOCAL, "brouillon_star")
# Stars supprimees dans le Star Manager de l'atelier : leur dossier est range ici (rien n'est efface). Les films qui
# les utilisent encore les retrouvent (chemin, inscrire) ; le Star Manager et le jeu ne les voient plus.
CORBEILLE = dossiers.dossier(dossiers.DOCUMENTS, "stars_supprimees")
NOM = re.compile(r"ud_[0-9A-Za-z_\-]{1,60}")


def est_star(nom):
    return bool(nom) and bool(NOM.fullmatch(str(nom)))


def _dossier(nom):
    if not est_star(nom):
        raise ValueError("pas une star : %r" % nom)
    if nom.startswith("ud_brouillon_"):
        return os.path.join(BROUILLON, nom[3:])
    ici = os.path.join(DOSSIER, nom[3:])
    rangee = os.path.join(CORBEILLE, nom[3:])
    return rangee if not os.path.isdir(ici) and os.path.isdir(rangee) else ici


def chemin(nom):
    """Chemin de star.hd de la star "ud_<dossier>"."""
    return os.path.join(_dossier(nom), "star.hd")


def _texte(d, debut, n=32):
    return d[debut:debut + n].split(b"\0")[0].decode("latin1").lower()


def info(nom):
    """Ce que l'atelier utilise d'une star : genre, tetes et peaux de depart, melange, age, coiffure, nom."""
    with open(chemin(nom), "rb") as f:
        hd = f.read(0x94)
    out = {"tete": nom, "dossier": nom[3:], "melange_peau": struct.unpack_from("<H", hd, 2)[0] / 65535,
           "peau_a": _texte(hd, 0x0C), "peau_b": _texte(hd, 0x2C), "base_a": _texte(hd, 0x4C), "base_b": _texte(hd, 0x6C),
           "melange": max(0.0, min(1.0, struct.unpack_from("<f", hd, 0x8C)[0])), "nom": nom[3:], "coiffure": "", "genre": None,
           "age": 18.0, "poids": 60.0}
    try:
        with open(os.path.join(_dossier(nom), "info.sm"), "rb") as f:
            sm = f.read()
        if len(sm) >= 0x180 and struct.unpack_from("<I", sm, 0)[0] == 2:
            out["genre"] = "m" if struct.unpack_from("<I", sm, 0x0C)[0] == 1 else "f"
            out["coiffure"] = _texte(sm, 0x88)
            # Fiche de la star a l'import dans le jeu (FUN_00a1db90) : age = 18 + 47 x curseur, poids = 60 + 20 x (1 - minceur).
            out["age"] = 18.0 + 47.0 * max(0.0, min(1.0, struct.unpack_from("<f", sm, 0xB4)[0]))
            out["poids"] = 60.0 + 0.5 * 40.0 * (1.0 - max(0.0, min(1.0, struct.unpack_from("<f", sm, 0x14)[0])))
            # Tour de poitrine (+0x10), recopie tel quel par l'import ; le jeu le borne a 0-1 (FUN_009d6530, fiche +0x10).
            out["poitrine"] = max(0.0, min(1.0, struct.unpack_from("<f", sm, 0x10)[0]))
            nom_star = sm[0x180:].decode("utf-16-le", "replace").split("\0")[0].strip()
            if nom_star:
                out["nom"] = nom_star
    except OSError:
        pass
    if out["genre"] is None:
        out["genre"] = "f" if "_f_" in out["base_a"] else "m"
    return out


def liste():
    """Stars enregistrees par le StarMaker, de la plus ancienne a la plus recente."""
    out = []
    try:
        dossiers = sorted(os.listdir(DOSSIER))
    except OSError:
        return out
    for d in dossiers:
        nom = "ud_" + d
        if est_star(nom) and os.path.isfile(chemin(nom)):
            try:
                out.append(info(nom))
            except (OSError, struct.error):
                continue
    return out


def inscrire(entries):
    """Ajoute les stars aux fichiers connus (comme une archive) : entries["ud_<dossier>"] = (chemin absolu, 0, taille,
    taille). msh.read lit alors le fichier tel quel. Les stars effacees depuis sont retirees (les autres restent en place : une
    autre demande peut etre en train de les lire)."""
    noms = [s["tete"] for s in liste()]
    try:
        noms += ["ud_" + d for d in os.listdir(BROUILLON) if d.startswith("brouillon_")]
    except OSError:
        pass
    try:
        noms += ["ud_" + d for d in os.listdir(CORBEILLE) if est_star("ud_" + d) and "ud_" + d not in noms]
    except OSError:
        pass
    neuves = {}
    for nom in noms:
        p = chemin(nom)
        if os.path.isfile(p):
            taille = os.path.getsize(p)
            neuves[nom.lower()] = (p, 0, taille, taille)
    for k in [k for k in list(entries) if k.startswith("ud_") and k not in neuves]:
        entries.pop(k, None)
    entries.update(neuves)
    return entries


def supprimer(nom):
    """Star Manager : range le dossier de la star dans CORBEILLE (deplacement, rien n'est efface)."""
    import shutil
    if not est_star(nom) or nom.startswith("ud_brouillon_"):
        raise ValueError("pas une star : %r" % nom)
    ici = os.path.join(DOSSIER, nom[3:])
    if not os.path.isdir(ici):
        raise OSError("star introuvable : %s" % nom)
    os.makedirs(CORBEILLE, exist_ok=True)
    cible = os.path.join(CORBEILLE, nom[3:])
    if os.path.exists(cible):
        n = 2
        while os.path.exists("%s.%d" % (cible, n)):
            n += 1
        os.rename(cible, "%s.%d" % (cible, n))
    shutil.move(ici, cible)


def fiche(nom):
    """(age en annees, poids, tour de poitrine) de la fiche d'acteur de la star, comme a son import dans le jeu ; None
    si illisible."""
    try:
        s = info(nom)
    except (OSError, ValueError, struct.error):
        return None
    return s["age"], s["poids"], s.get("poitrine", 0.0)


def _style(famille, n):
    """Choix de info.sm -> texture : 0 = rien, n = <famille>v(n-1) (barbe 5 -> mup_beard_v04 : bouc et moustache du
    StarMaker ; contour des yeux 1 -> mup_eyes_v00, celui de tous les acteurs du jeu)."""
    return f"{famille}v{n - 1:02d}.dds" if isinstance(n, int) and n > 0 else None


def apparence(nom):
    """Choix du StarMaker (info.sm +0xB0... ; import du jeu FUN_00a1db90 -> FUN_00a1d540) dans les cles des acteurs
    de l'atelier : +0xB0 couleur des yeux (couche 9, case de eyes.dds = ordre de la palette du StarMaker),
    +0xB8 couleur des cheveux (8, table de acteurs.HAIR_COLORS) ; styles comptes a partir de 1 (0 = rien) : +0xBC sourcils (10/11),
    +0xC0 maquillage des yeux (3), +0xC8 barbe (5), +0xCC levres (4), +0x88 coiffure (7), +0xC4 couleur du maquillage
    des yeux (couche 2, « Couleur fard a paupieres » du StarMaker ; 1 = mup_eyes_v00, celle de tous les acteurs).
    Sourcils 0 = aucun (comme la valeur 0 de la couche 10/11)."""
    try:
        s = info(nom)
        with open(os.path.join(_dossier(nom), "info.sm"), "rb") as f:
            sm = f.read()
    except (OSError, ValueError, struct.error):
        return {}
    if len(sm) < 0xD0 or struct.unpack_from("<I", sm, 0)[0] != 2:
        return {}
    yeux, cheveux, sourcils, maquillage, fard, barbe, levres = (struct.unpack_from("<i", sm, o)[0] for o in (0xB0, 0xB8, 0xBC, 0xC0, 0xC4, 0xC8, 0xCC))
    # Couleurs passees telles quelles par l'import du jeu (FUN_00a1d540 -> FUN_009d13b0 / FUN_009d1330) : yeux n =
    # case n de la planche (5 = brun-roux, voile par eyesold.dds avec l'age : brun clair dans le StarMaker).
    # (Le 4 ecrit dans teststarmaker.trl venait d'un changement fait dans le jeu.)
    out ={"coiffure": s["coiffure"] or None, "couleur_yeux": yeux, "couleur_cheveux": cheveux,
           "sourcils": _style("mup_feyebrow_" if s["genre"] == "f" else "mup_meyebrow_", sourcils) or ("aucun" if sourcils == 0 else None),
           "couleur_maquillage": _style("mup_eyes_", fard) or ("aucun" if fard == 0 else None),
           "maquillage_yeux": _style("mup_eyes_", maquillage), "barbe": _style("mup_beard_", barbe), "levres": _style("mup_lips_", levres)}
    return {k: v for k, v in out.items() if v is not None}


def tenue(spec):
    """Acteur de l'atelier : pour une star, ses choix du StarMaker la ou l'acteur n'en a pas d'autres."""
    if not isinstance(spec, dict) or not est_star(spec.get("tete")):
        return spec
    return {**apparence(spec["tete"]), **{k: v for k, v in spec.items() if v is not None}}


def tete_de_base(nom, entries=None):
    """Tete du jeu dont la star est partie (genre, origine, expressions, peau du corps)."""
    try:
        s = info(nom)
    except (OSError, ValueError, struct.error):
        return "head_m_white_joe.hd"
    base = s["base_a"]
    if base and (entries is None or base in entries):
        return base
    return "head_f_white_jane.hd" if s["genre"] == "f" else "head_m_white_joe.hd"


def genre(tete):
    """'f' ou 'm' pour une tete du jeu ou une star."""
    if est_star(tete):
        try:
            return info(tete)["genre"]
        except (OSError, ValueError, struct.error):
            return "m"
    return "f" if "_f_" in str(tete) else "m"


def vignette(nom):
    """Portrait de la star (thumb.dds) en PNG."""
    from PIL import Image
    with open(os.path.join(_dossier(nom), "thumb.dds"), "rb") as f:
        image = Image.open(io.BytesIO(f.read())).convert("RGBA")
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


if __name__ == "__main__":
    for s in liste():
        print(s)
