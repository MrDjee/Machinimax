"""Listes et libelles de l'atelier (tetes, coupes, costumes, maquillage, decors, scenes) dans la langue du logiciel."""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import creer, langues, libelles, machinima_textes, msh

CAT = creer.CATALOGUE
# Un acteur different par role principal du film (principal, second role, second role).
DEFAULT_ACTORS = [("head_m_white_man7.hd", "m_50s_2.cos"), ("head_f_white_lady7.hd", "f_90s_17.cos"), ("head_m_black_man1.hd", "m_50s_4.cos")]


GROUPS = CAT.get("groupes_costumes", {})


SANS_CORPS = set()


def retirer_costumes_sans_corps(entries):
    """Retire de la liste les costumes dont le corps (nom de modele a l'octet 12 du .cos) manque dans les fichiers du jeu :
    f_white, m_white, m_robot_tz2, m_war_fighter_1 (l'acteur n'aurait qu'une tete). Au demarrage de l'atelier, avec la table
    des fichiers qu'il vient de lire ; relire_libelles les laisse ensuite de cote."""
    for n in CAT["costumes"]:
        if n in entries:
            d = msh.read_raw(n, entries)
            if d[12:d.find(b"\0", 12)].decode("latin1").lower() not in entries:
                SANS_CORPS.add(n)
    for nom in [k for k, n in COSTUME_NAMES.items() if n in SANS_CORPS]:
        del COSTUME_NAMES[nom]


def relire_libelles():
    """Textes du jeu et noms des listes (tetes, coupes, couleurs, costumes, onglets, decors) dans la langue du logiciel
    (langues.py) : au demarrage, puis a chaque changement de langue (atelier.py). Les listes sont des variables du module,
    lues a chaque demande (m.HEAD_NAMES...)."""
    global TEXT, HEAD_NAMES, DEFAULT, HAIR_NAMES, HAIR_COLORS, EYE_COLORS, COSTUME_NAMES, MAKEUP, EYEBROWS, DECORS, DECOR_LABEL
    TEXT = machinima_textes.load_texts()
    HEAD_NAMES = {libelles.head(n): n for n in CAT["tetes"]}
    DEFAULT = langues.t("libelle.par_defaut")
    # Comme la salle de relookage du jeu (liste des coupes, MoviesSE.exe 0x9d96f0-0x9d9733) : les coupes "_nr.msh" restent
    # dans la table (numeros de la couche 7) mais ne sont pas proposees.
    HAIR_NAMES = {DEFAULT: None, **{libelles.hair(n): n for n in creer.hair_list() if not n.endswith("_nr.msh")}}
    # Ordre du jeu (table a 0xE68C00 de MoviesSE.exe) : 0 texture de base, puis _bd, _bk, _rd, _db, _px.
    HAIR_COLORS = {DEFAULT: None, **{langues.t(f"libelle.cheveux_{i}"): i for i in range(6)}}
    EYE_COLORS = {DEFAULT: None, **{langues.t("libelle.couleur_n", n=i): i for i in range(12)}}
    COSTUME_NAMES = {f"{libelles.costume(n, GROUPS.get(n, ''))}  ({n[:-4]})": n for n in CAT["costumes"] if n not in SANS_CORPS}
    # Onglets de la cosmetique, libelles et ordre de la salle du jeu (MAKE_UP_EYES_SHAPE, MAKE_UP_EYES_COLOR, MAKE_UP_LIPS,
    # MAKE_UP_BEARD, MAKE_UP_TATOO, MAKE_UP_NAILS, MAKE_UP_MASK) ; miniatures cos_<famille>_N_0 (FUN_009cfed0).
    MAKEUP = [(langues.t("libelle.onglet_maquillage"), "maquillage_yeux", "makeupshape", styles("eyes", 13)),
              (langues.t("libelle.onglet_couleur_maquillage"), "couleur_maquillage", "makeupcolor", styles_default("eyes", 13)),
              (langues.t("libelle.onglet_levres"), "levres", "lipstick", styles("lips", 20)), (langues.t("libelle.onglet_barbe"), "barbe", "facialhair", styles("beard", 21)),
              (langues.t("libelle.onglet_tatouage"), "tatouage", "tatoo", styles("tatoo", 8)), (langues.t("libelle.onglet_ongles"), "ongles", "nails", styles("nails", 12)),
              (langues.t("libelle.onglet_masque"), "masque", "bodypaint", styles("mask", 19))]
    # Sourcils (MAKE_UP_EYEBROW) : selon le sexe de l'acteur, couche 10 (homme, mup_meyebrow) ou 11 (femme, mup_feyebrow).
    EYEBROWS = {"m": (langues.t("libelle.onglet_sourcils"), "sourcils", "m_cos_eyebrow", styles_default("meyebrow", 30)),
                "f": (langues.t("libelle.onglet_sourcils"), "sourcils", "f_cos_eyebrow", styles_default("feyebrow", 21))}
    DECORS = {f"{label(n, n[4:])}  ({n})": n for n in sorted(CAT["decors"]) if CAT["decors"][n].get("setid")}
    DECOR_LABEL = {v: k for k, v in DECORS.items()}


def styles(family, count):
    """Miniature du jeu -> texture : la miniature 0 montre l'acteur sans maquillage, les suivantes les styles dans l'ordre."""
    return [(0, None)] + [(i + 1, f"mup_{family}_v{i:02d}.dds") for i in range(count)]


def styles_default(family, count):
    """Comme styles, pour une couche que creer ecrit toujours (couleur du maquillage, sourcils) : miniature 0 = « aucun »,
    miniature 1 = la texture v00, celle par defaut (valeur None)."""
    return [(0, "aucun"), (1, None)] + [(i + 1, f"mup_{family}_v{i:02d}.dds") for i in range(1, count)]




def label(key, fallback):
    return TEXT.get((key or "").upper()) or fallback


def set_id(decor):
    return int(float(CAT["decors"][decor]["setid"]))


SCENES_BY_SET = {}
for key, info in CAT["scenes"].items():
    SCENES_BY_SET.setdefault(int(key[:3]), {})[key[4:]] = info
relire_libelles()


def scene_label(short, info):
    return f"{scene_name(short, info)}  [{short}]"


def scene_name(short, info):
    """Nom de la scene dans le jeu (SCENE_xxx du .ini), cle exacte puis recherche tolerante (machinima_textes.lookup)."""
    return label(info["nom"], None) or machinima_textes.lookup(TEXT, info["nom"] or "") or short


def scene_blurb(info):
    """Description de la scene (ecran de choix des scenes) : BLURB_<nom sans SCENE_> des textes du jeu (le .ini dit
    description = scene_desc_xxx, cle absente des textes : la regle BLURB_ est deduite, elle couvre les 9721 scenes)."""
    name = (info.get("nom") or "").upper()
    return machinima_textes.lookup(TEXT, "BLURB_" + (name[6:] if name.startswith("SCENE_") else name)) or ""
