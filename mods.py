"""Mods de Machinimax (phase 1 du modding, 2026-12-20) : fichiers ranges hors des archives du jeu, qui passent avant elles.

Un mod = un dossier de RACINE (Documents\\Machinimax\\Mods\\<mod>), sous-dossiers permis :
    mod.json      facultatif : {"nom", "auteur", "version", "description"} (sans lui : le nom du dossier) ;
    apercu.png    facultatif (ou apercu.jpg) : image du mod dans l'ecran Mods ;
    le reste      des fichiers nommes comme ceux du jeu. Meme nom qu'un fichier des archives : il le REMPLACE ; nom
                  nouveau : un AJOUT (utilise seulement si un autre fichier l'appelle, par exemple une texture d'un .msh).
Textures : .dds tel quel, ou une image .png / .jpg / .tga / .bmp du meme nom (p_chair.png remplace p_chair.dds). L'image
est mise a une taille en puissance de deux (comme celles du jeu) puis donnee aux lecteurs du logiciel en DDS non compresse
(32 bits, toutes ses reductions), et a la vue 3D en PNG.
Ordre et activation : REGLAGES (Documents\\Machinimax\\mods.json) {"ordre": [dossiers, le plus prioritaire d'abord],
"inactifs": [dossiers]} ; un mod nouveau arrive en tete, actif. Deux mods qui remplacent le meme fichier : le premier de
l'ordre l'emporte (l'ecran Mods le montre).

Les fichiers du mod sont inscrits dans la table des fichiers du jeu (analyse_lib.pak_entries, comme les stars :
nom -> (chemin absolu, 0, taille, taille)) ; msh.read et analyse_lib.read_entry les lisent par contenu(). Rien n'est
jamais ecrit dans les archives du jeu.
"""
import base64, hashlib, io, json, math, os, re, threading, zipfile

import dossiers as dossiers_machinimax       # dossiers() d'ici : la liste des mods
import gltf_import
import numpy as np

DOCUMENTS = dossiers_machinimax.DOCUMENTS
RACINE = os.path.join(DOCUMENTS, "Mods")
REGLAGES = os.path.join(DOCUMENTS, "mods.json")
# Essais sur un autre dossier de mods (variable MACHINIMAX_MODS = dossier des mods ; reglages a cote, dans mods.json).
if os.environ.get("MACHINIMAX_MODS"):
    RACINE = os.path.abspath(os.environ["MACHINIMAX_MODS"])
    DOCUMENTS = os.path.dirname(RACINE)
    REGLAGES = os.path.join(DOCUMENTS, "mods.json")
IMAGES = (".png", ".jpg", ".jpeg", ".tga", ".bmp")
RESERVES = ("mod.json", "apercu.png", "apercu.jpg")
IGNORES = ("thumbs.db", "desktop.ini", ".ds_store")
TAILLE_MAX = 4096
_verrou = threading.RLock()
# Table du jeu avant les mods, par table inscrite (id -> {nom: entree d'origine ou None}) : desactiver un mod la rend.
_ORIGINES = {}
# Derniere inscription : nom -> [dossiers qui le donnent, le gagnant d'abord] ; avis par dossier.
DERNIER = {"qui": {}, "avis": {}}
_CONVERSIONS = {}


def _lire_reglages():
    try:
        with open(REGLAGES, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _ecrire_reglages(d):
    os.makedirs(DOCUMENTS, exist_ok=True)
    tmp = REGLAGES + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REGLAGES)


def dossiers():
    """Dossiers de mods presents, dans l'ordre de priorite (le premier l'emporte)."""
    try:
        presents = sorted((d for d in os.listdir(RACINE) if os.path.isdir(os.path.join(RACINE, d)) and not d.startswith(".")), key=str.lower)
    except OSError:
        return []
    ordre = [d for d in _lire_reglages().get("ordre", []) if d in presents]
    nouveaux = [d for d in presents if d not in ordre]
    return nouveaux + ordre


def inactifs():
    return set(_lire_reglages().get("inactifs", []))


def actifs():
    off = inactifs()
    return [d for d in dossiers() if d not in off]


def regler(ordre=None, inactifs_=None):
    """Nouvel ordre (liste de dossiers) et / ou mods desactives."""
    with _verrou:
        d = _lire_reglages()
        presents = dossiers()
        if ordre is not None:
            d["ordre"] = [x for x in ordre if x in presents] + [x for x in presents if x not in ordre]
        else:
            d["ordre"] = presents
        if inactifs_ is not None:
            d["inactifs"] = sorted(x for x in inactifs_ if x in presents)
        _ecrire_reglages(d)


def fiche(dossier):
    """mod.json du mod (nom, auteur, version, description) ; erreur lisible s'il est mal ecrit."""
    out = {"nom": dossier, "auteur": "", "version": "", "description": "", "erreur": None}
    p = os.path.join(RACINE, dossier, "mod.json")
    if os.path.isfile(p):
        try:
            with open(p, encoding="utf-8-sig") as f:
                d = json.load(f)
            if not isinstance(d, dict):
                raise ValueError("objet attendu")
            for k in ("nom", "auteur", "version", "description"):
                if isinstance(d.get(k), (str, int, float)) and str(d[k]).strip():
                    out[k] = str(d[k]).strip()
            # Nouveaux objets (phase 3) : "objets": {"ma_lampe": {"nom": {"fr": "...", "en": "..."} ou "...", "categorie": "mobilier"}}
            if isinstance(d.get("objets"), dict):
                out["objets"] = {str(k).lower(): v for k, v in d["objets"].items() if isinstance(v, dict)}
            # Nouveaux decors (phase 3) : "decors": {"set_mon_bar": {"base": "set_bar", "nom": ..., "decalage": [x, y, z],
            # "rotation": degres, "sol": "base"}} : le modele set_mon_bar.glb joue les scenes de set_bar.
            if isinstance(d.get("decors"), dict):
                out["decors"] = {str(k).lower(): v for k, v in d["decors"].items() if isinstance(v, dict)}
            # Phase 4 : "costumes": {"m_ma_tenue": {"base": "m_50s_2", "nom", "categorie", "pieces": false}},
            # "coiffures": {"hair_ma_coupe": {"nom", "genre": "m" | "f", "base"}},
            # "accessoires": {"acc_mon_sac": {"nom", "os": "hand_r", "sorte": "chapeau", "cache_coiffure": false, "base"}}.
            # Phase 5 : "animaux": {"p_mon_chat": {"comme": "p_dog_v03", "nom", "attente": "idle", "animations": {"dog_walk": "marche"}}}.
            for k in ("costumes", "coiffures", "accessoires", "animaux"):
                if isinstance(d.get(k), dict):
                    out[k] = {str(c).lower(): v for c, v in d[k].items() if isinstance(v, dict)}
        except ValueError as e:
            out["erreur"] = ("json", str(e))
        except OSError as e:
            out["erreur"] = ("lecture", str(e))
    return out


def apercu(dossier):
    for n in ("apercu.png", "apercu.jpg"):
        p = os.path.join(RACINE, dossier, n)
        if os.path.isfile(p):
            return p
    return None


def fichiers(dossier, jeu=None):
    """Fichiers du mod : (table nom -> chemin, avis). jeu : table du jeu sans les mods (texture nommee x.dds.png)."""
    base = os.path.join(RACINE, dossier)
    table, avis = {}, []
    for racine, sous, noms in os.walk(base):
        sous[:] = sorted(s for s in sous if not s.startswith("."))
        for n in sorted(noms, key=str.lower):
            bas = n.lower()
            if bas in IGNORES or (racine == base and bas in RESERVES):
                continue
            chemin = os.path.join(racine, n)
            stem, ext = os.path.splitext(bas)
            cle = bas
            if ext in IMAGES:
                cle = stem + ".dds"
                if jeu is not None and cle not in jeu and stem.endswith(".dds") and stem in jeu:
                    cle = stem
            if cle in table:
                avis.append(("double", cle, os.path.relpath(table[cle], base), os.path.relpath(chemin, base)))
                continue
            table[cle] = chemin
    return table, avis


def _base(entries):
    """Table du jeu sans les mods (les entrees remplacees reprennent leur valeur d'origine)."""
    origines = dict(_ORIGINES.get(id(entries), {}))
    out = {k: v for k, v in entries.items() if k not in origines}
    out.update({k: v for k, v in origines.items() if v is not None})
    return out


def inscrire(entries):
    """Retire les mods de la table, puis inscrit ceux qui sont actifs (le moins prioritaire d'abord). Renvoie entries."""
    with _verrou:
        origines = _ORIGINES.setdefault(id(entries), {})
        for k, v in origines.items():
            if v is None:
                entries.pop(k, None)
            else:
                entries[k] = v
        origines.clear()
        jeu = dict(entries)
        qui, avis_tous = {}, {}
        for d in reversed(actifs()):
            table, avis = fichiers(d, jeu)
            avis_tous[d] = avis
            for cle, chemin in table.items():
                # Les stars du StarMaker (ud_...) restent a elles.
                if cle.startswith("ud_"):
                    avis.append(("star", cle))
                    continue
                try:
                    taille = os.path.getsize(chemin)
                except OSError:
                    continue
                if cle not in origines:
                    origines[cle] = entries.get(cle)
                entries[cle] = (chemin, 0, taille, taille)
                qui.setdefault(cle, []).insert(0, d)
                # Images rangees dans un modele (.glb...) : copiees dans le cache et inscrites sous "mod_<empreinte>.dds".
                if gltf_import.est_modele(cle):
                    try:
                        images = gltf_import.ranger_images(chemin)
                    except Exception:
                        images = {}
                    for nom, p in images.items():
                        if nom not in origines:
                            origines[nom] = entries.get(nom)
                        entries[nom] = (p, 0, os.path.getsize(p), os.path.getsize(p))
        DERNIER["qui"], DERNIER["avis"] = qui, avis_tous
        _porter(entries, jeu, origines)
        return entries


def empreinte():
    """Empreinte des mods actifs (ordre, fichiers, tailles, dates) : '' sans mod (calculs gardes sur le disque)."""
    h, rien = hashlib.sha256(), True
    for d in actifs():
        table, _ = fichiers(d)
        for cle, chemin in sorted(table.items()):
            try:
                st = os.stat(chemin)
            except OSError:
                continue
            rien = False
            h.update(f"{d}|{cle}|{st.st_size}|{int(st.st_mtime)}\n".encode())
    return "" if rien else h.hexdigest()[:12]


def est_image(chemin):
    return os.path.splitext(chemin)[1].lower() in IMAGES


def _puissance(n):
    """Puissance de deux la plus proche (1 a TAILLE_MAX)."""
    p = 1
    while p * 2 <= n:
        p *= 2
    if p * 2 <= TAILLE_MAX and (p * 2 - n) < (n - p):
        p *= 2
    return max(1, min(p, TAILLE_MAX))


def image(chemin):
    """Image du mod en RGBA, a une taille en puissance de deux : (image, taille d'origine)."""
    from PIL import Image
    st = os.stat(chemin)
    cle = (chemin, st.st_size, int(st.st_mtime))
    if cle in _CONVERSIONS and "image" in _CONVERSIONS[cle]:
        return _CONVERSIONS[cle]["image"]
    with Image.open(chemin) as im:
        im.load()
        rgba = im.convert("RGBA")
    taille = rgba.size
    w, h = _puissance(taille[0]), _puissance(taille[1])
    if (w, h) != taille:
        rgba = rgba.resize((w, h), Image.LANCZOS)
    _CONVERSIONS.setdefault(cle, {})["image"] = (rgba, taille)
    return rgba, taille


def dds(chemin):
    """DDS non compresse (A8R8G8B8, toutes les reductions jusqu'a 1 x 1) d'une image du mod."""
    import struct
    from PIL import Image
    st = os.stat(chemin)
    cle = (chemin, st.st_size, int(st.st_mtime))
    if cle in _CONVERSIONS and "dds" in _CONVERSIONS[cle]:
        return _CONVERSIONS[cle]["dds"]
    rgba, _ = image(chemin)
    w, h = rgba.size
    niveaux, im = [], rgba
    while True:
        r, g, b, a = im.split()
        niveaux.append(Image.merge("RGBA", (b, g, r, a)).tobytes())
        if im.size == (1, 1):
            break
        im = im.resize((max(1, im.size[0] // 2), max(1, im.size[1] // 2)), Image.BOX)
    # En-tete DDS : CAPS | HEIGHT | WIDTH | PITCH | PIXELFORMAT | MIPMAPCOUNT ; format RGB + alpha, masques ARGB.
    tete = struct.pack("<4s7I44x", b"DDS ", 124, 0x1 | 0x2 | 0x4 | 0x8 | 0x1000 | 0x20000, h, w, w * 4, 0, len(niveaux))
    tete += struct.pack("<2I4s5I", 32, 0x40 | 0x1, b"\0\0\0\0", 32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000)
    tete += struct.pack("<4I4x", 0x1000 | 0x400000 | 0x8, 0, 0, 0)
    data = tete + b"".join(niveaux)
    _CONVERSIONS.setdefault(cle, {})["dds"] = data
    return data


def png(chemin):
    """Image du mod en PNG (taille en puissance de deux) : texture envoyee a la vue 3D."""
    rgba, _ = image(chemin)
    out = io.BytesIO()
    rgba.save(out, "PNG", compress_level=1)
    return out.getvalue()


def contenu(chemin):
    """Octets d'un fichier du mod tels que les attend le logiciel (image -> DDS)."""
    if est_image(chemin):
        return dds(chemin)
    with open(chemin, "rb") as f:
        d = f.read()
    return _textures_dds(d) if chemin.lower().endswith(".msh") else d


def _textures_dds(d):
    """.msh d'un mod : ses textures nommees suit.tga, eyes.jpg... (anciens mods du jeu) sont demandees en .dds, le nom sous
    lequel fichiers() range les images d'un mod."""
    import struct
    import msh
    try:
        debut, n = msh.header_size(d), struct.unpack_from("<I", d, 4)[0]
    except (IndexError, struct.error):
        return d
    out = None
    for o in range(debut, min(debut + n * 32, len(d) - 31), 32):
        nom = d[o:o + 32].split(b"\0")[0]
        stem, ext = os.path.splitext(nom.decode("latin1"))
        if ext.lower() in IMAGES:
            out = out or bytearray(d)
            out[o:o + 32] = (stem + ".dds").encode("latin1").ljust(32, b"\0")
    return bytes(out) if out else d


def vider_caches():
    _CONVERSIONS.clear()
    _VIRTUELS_FAITS.clear()


# ----- Modeles portes par les acteurs (phase 4 du modding, 2026-12-20) -----
# Un modele de mod porte par un acteur est lu par tout le logiciel comme un .msh du jeu (msh.VIRTUELS -> msh.ModMsh) : les
# octets d'un .msh du jeu, le GABARIT (squelette, en-tete, sol du chapeau, reglages des materiaux), et les lots du modele
# (gltf_import.lots : os par nom, recales sur le repos du jeu, formes Poids et Poitrine). Toutes les regles du jeu deja lues
# s'appliquent donc telles quelles (col soude a la tete, coupe ajustee a la tete et aplatie sous le chapeau, latex, masques
# des pieces, couleurs des cheveux par le nom des textures...).
#   - meme nom qu'un modele porte du jeu (hair_80s_m7.glb, hat_m_gen_v04.glb, cos_m_50s_2.glb) : il le remplace partout ;
#   - meme nom qu'un costume du jeu (m_50s_2.glb pour m_50s_2.cos, nom de l'export de la phase 2) : corps de ce seul costume ;
#   - declare dans mod.json : nouveau costume (sur le .cos de sa base), nouvelle coupe, nouvel accessoire.
PREFIXES_PORTES = ("acc_", "cos_", "hair_", "hat_", "latex_", "headdress_")
COIFFURE_DEFAUT = {"m": "hair_20s_m3.msh", "f": "hair_20s_f1.msh"}  # acteurs.DEFAULT_HAIR
GABARIT_CORPS = "cos_m_50s_2.msh"
GABARIT_CHAPEAU = "hat_m_gen_v04.msh"
# Sorte d'une piece (octet +0x20 de sa fiche dans les .cos ; acteurs.piece_kind) et os par defaut.
SORTES = {"piece": 0, "chapeau": 1, "hat": 1, "cravate": 3, "tie": 3, "masque": 4, "mask": 4, "lunettes": 5, "glasses": 5}
OS_DEFAUT = {0: "chest", 1: "head", 3: "chest", 4: "head", 5: "head"}
ALIAS_OS = {"tete": "head", "cou": "neck", "poitrine": "chest", "torse": "chest", "ventre": "gut", "bassin": "lowgut", "hanches": "lowgut",
            "main_droite": "hand_r", "main_gauche": "hand_l", "bras_droit": "arm_r", "bras_gauche": "arm_l", "avant_bras_droit": "forearm_r",
            "avant_bras_gauche": "forearm_l", "jambe_droite": "leg_r", "jambe_gauche": "leg_l", "pied_droit": "foot_r", "pied_gauche": "foot_l"}
_VIRTUELS_MIS = set()
_VIRTUELS_FAITS = {}
PORTES = {}            # cle du modele -> {"usage", "nom" (modele lu par le logiciel), "gabarit", "dossier", ...}
COSTUMES_AJOUTES, COIFFURES_AJOUTEES, ACCESSOIRES_AJOUTES = [], [], []

# ----- Modeles qui bougent (phase 5 du modding, 2026-12-21) -----
# Lus eux aussi comme des .msh du jeu (msh.ModMsh), avec un squelette (ModMsh.os) et leurs animations (ModMsh.animer) :
#   - meme nom qu'un objet a squelette du jeu (p_dog_v03.glb, p_horse_v01.glb, p_umbrella.glb) : il le remplace ; os par
#     NOM sur le squelette du jeu, dont les animations le font bouger dans les scenes ; une animation du .glb nommee comme
#     une animation du jeu (dog_walk_01, aa_p_aa_dog_v00) la remplace pour lui. Si la moitie de ses os ont des noms
#     inconnus, c'est un autre squelette : il ne joue que ses propres animations ;
#   - declare dans "animaux" du mod.json : nouvel animal, choisi a la place de l'animal "comme" dans les
#     scenes ; meme squelette s'il en reprend les noms, sinon le sien et ses animations ("animations" : animation
#     du jeu -> animation du .glb ; sinon meme nom ; sinon celle d'attente) ;
#   - nouvel objet (nom inconnu du jeu) avec des animations glTF : il joue la premiere (ou "attente") en boucle, pose dans le
#     decor ; chaque morceau suit son noeud (portes, helices...).
ANIMAUX_AJOUTES = []
# Especes apportees par un animal de mod ("espece" de sa declaration) : {code : {nom, marche, attente, pivots, ecart, cadre, mesh,
# fiches {animation .anm : fiche facon catalogue_animations}}} ; le Scene Creator les ajoute aux siennes (scenes_creees.catalogue).
#   "animaux": {"p_loup": {"comme": "p_cow_v00", "nom": ..., "attente": "Idle", "animations": {...}, "espece": {"code": "loup", "nom": ...,
#       "marche": "Walk", "pivots": [], "ecart": 6, "cadre": [16, 7], "gestes": {"Walk": {"nom": ..., "categorie": "marche", "boucle": true,
#       "deplacement": [avant, cote, degres], "allure": true, "suites": ["Idle"]}}}}}
# Chaque geste devient une animation virtuelle <modele>_<geste>.anm (octets d'un .anm du jeu a un seul os : duree et deplacement, que
# lisent les memes fonctions que pour le jeu) ; les poses viennent du .glb. Rien n'est envoye au jeu : l'animal y joue "comme".
ESPECES = {}
# Gestes d'un animal qui saisit un personnage : {animation : [debut, fin] de la saisie, en parts du geste} (_espece).
SAISIES = {}
# Sons des gestes : {animation : [{temps, choix: [(banque, duree)], volume, distance, voix}]} ; voix "homme" / "femme" : dit par le personnage.
SONS = {}
VERSION_ESPECES = [0]
ANIMES = set()       # noms (.msh virtuels et cles des modeles) des modeles qui bougent : vue3d.auto_list
GABARIT_OBJET = "p_chair.msh"
NOMS_ATTENTE = ("attente", "idle", "wait", "stand", "repos")


def _norme_anim(nom):
    """Nom d'animation compare : minuscules, sans .anm, sans le suffixe de role de l'export (role 2) ni celui de Blender."""
    n = re.sub(r"\s*\(role \d+\)$", "", str(nom or "").strip().lower())
    return re.sub(r"\.(anm|\d{3})$", "", n)


def _anm_virtuel(poses, deplacement):
    """Octets d'un .anm du jeu (version 12, poses groupees par 3) : un os immobile, tant de poses, et son deplacement [avant, cote,
    rotation en degres] sur toute l'animation. Champs : anm.parse et anm.parse_block."""
    import math, struct
    avant, cote, tour = deplacement
    piste = struct.pack("<3H", 0x8000, 0x8000 | poses, 0x7FFF) * 3 + b"\0\0"        # une seule valeur (angle nul) repetee
    bloc = struct.pack("<B3x5fI", 1, avant, cote, 0.0, math.radians(tour), 0.0, 0) [:0x18] + struct.pack("<f", 1.0) + b"\xff\0\0\0"
    return struct.pack("<IBBH", 12, 1, 0, poses) + struct.pack("<12f", 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0) + struct.pack("<II", 2, poses) \
        + bloc + struct.pack("<Hxx", 1) + piste + struct.pack("<3f", 0, 0, 0)


# {animation : giclees de sang du geste} (_sang_du_geste) ; dessinees par la vue quand son option "Sang" est active.
SANG = {}


def _sons_du_geste(liste, dossier):
    """Champ "sons" d'un geste (mod.json), verifie ; (sons, fichiers inutilisables). fichiers : WAV du mod, un seul tire a chaque fois."""
    import ambiance
    out, rates = [], []
    for s in (liste if isinstance(liste, list) else [])[:40]:
        if not isinstance(s, dict):
            continue
        choix = []
        for n in (s.get("fichiers") if isinstance(s.get("fichiers"), list) else [])[:16]:
            try:
                if not re.fullmatch(r"(sons/)?[a-z0-9_\-]+\.wav", str(n)):
                    raise ValueError(n)
                choix.append(ambiance.inscrire_fichier(os.path.join(dossier, *str(n).split("/"))))
            except Exception:
                rates.append(str(n))
        try:
            d = [max(0.0, float(x)) for x in (s.get("distance") or [0, 0])]
            fiche_ = {"temps": max(0.0, float(s.get("temps") or 0)), "choix": choix, "volume": min(4.0, max(0.0, float(s.get("volume", 1)))), "distance": d if len(d) == 2 else [0, 0],
                      "voix": s.get("voix") if s.get("voix") in ("homme", "femme") else None}
        except (TypeError, ValueError):
            continue
        if choix:
            out.append(fiche_)
    return out, rates


# Reglages d'une sorte de giclee ("giclees" d'une espece, mod.json) : bornes ; ceux qui manquent sont ceux de la vue (vue3d.html, GICLEE).
GICLEES = {"gouttes": (0, 600), "duree": (0, 5), "vitesse": (0, 30), "hasard_vitesse": (0, 30), "poids": (-2, 5), "taille": (0.005, 1), "dispersion": (0, 5), "rayon": (0, 5)}


def _giclees(d):
    """Champ "giclees" d'une espece : {sorte : reglages}, verifie."""
    out = {}
    for sorte, r in list(d.items())[:40] if isinstance(d, dict) else []:
        if not isinstance(r, dict):
            continue
        nombre = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
        x = {k: min(b, max(a, r[k])) for k, (a, b) in GICLEES.items() if nombre(r.get(k))}
        v = r.get("vie")
        if isinstance(v, list) and len(v) == 2 and all(nombre(y) for y in v) and 0.05 <= v[0] <= v[1] <= 10:
            x["vie"] = v
        out[str(sorte)] = x
    return out


def _sang_du_geste(liste, giclees):
    """Champ "sang" d'un geste (mod.json), verifie : giclees au point (repere du modele au repos, metres) porte par l'os. "sorte" : nom d'un
    reglage de "giclees" (facultatif)."""
    out = []
    for s in (liste if isinstance(liste, list) else [])[:40]:
        try:
            p = [float(x) for x in s["point"]] if s.get("point") else None
            if p is None or len(p) == 3:
                sorte = str(s.get("sorte") or "giclee")
                out.append({"sang": sorte, "reglage": giclees.get(sorte), "temps": max(0.0, float(s.get("temps") or 0)), "os": str(s["os"]), "point": p, "hauteur": float(s.get("hauteur") or 0)})
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
    return out


def _espece(stem, chemin, modele, dn, mettre, ajouter_entree, valeur):
    """Lit "espece" d'un nouvel animal : inscrit ses animations virtuelles et sa fiche dans ESPECES. Renvoie ({animation : geste du
    .glb}, [gestes inconnus du .glb])."""
    e = dn.get("espece")
    if not isinstance(e, dict):
        return {}, []
    try:
        duree = {_norme_anim(a["nom"]): (a["nom"], float(a["duree"])) for a in gltf_import._scene_animee(chemin)["animations"]}
    except Exception:
        return {}, []
    gestes = {str(k): (v if isinstance(v, dict) else {}) for k, v in (e.get("gestes") if isinstance(e.get("gestes"), dict) else {}).items()} or {a: {} for a, _ in duree.values()}
    code = re.sub(r"[^a-z0-9]+", "_", str(e.get("code") or stem).lower()).strip("_") or stem
    if code in ("chien", "cheval", "vache", "vehicule") or code in ESPECES:
        code = stem
    giclees = _giclees(e.get("giclees"))
    fichier = lambda g: stem + "_" + re.sub(r"[^a-z0-9]+", "_", _norme_anim(g)).strip("_") + ".anm"
    table, fiches, inconnus = {}, {}, []
    for rang, (g, f) in enumerate(gestes.items()):
        if _norme_anim(g) not in duree:
            inconnus.append(g)
            continue
        vrai, secondes = duree[_norme_anim(g)]
        sons, rates = _sons_du_geste(f.get("sons"), os.path.dirname(chemin))
        inconnus += rates
        sang = _sang_du_geste(f.get("sang"), giclees)
        # Duree en images entieres du jeu (0,1 s, 3 poses) : l'ecart (moins d'un vingtieme de seconde) est repris par la cadence.
        ticks = max(2, int(round(secondes * 10)) + 1)
        try:
            d = [float(x) for x in (list(f.get("deplacement") or []) + [0, 0, 0])[:3]]
        except (TypeError, ValueError):
            d = [0.0, 0.0, 0.0]
        # Geste joue avec un personnage : un vrai .anm a deux emplacements, range dans le mod (0 le personnage, 1 l'animal).
        p = str(f.get("personnage") or "").lower()
        if p:
            if not re.fullmatch(r"[a-z0-9_\-]+\.anm", p) or not os.path.isfile(os.path.join(os.path.dirname(chemin), p)):
                inconnus.append(g)
                continue
            table[p] = vrai
            if sons:
                SONS[p] = sons
            if sang:
                SANG[p] = sang
            # saisie [debut, fin] (parts du geste) : le personnage y quitte le sol pour l'animal, qui le porte ensuite.
            s = f.get("saisie")
            if isinstance(s, list) and len(s) == 2 and all(isinstance(x, (int, float)) and 0 <= x <= 1 for x in s):
                SAISIES[p] = [float(x) for x in s]
            fiches[p] = {"n": 2, "g": [0, 1], "a": {1: code}, "d": round((ticks - 1) * 0.1, 2), "u": len(gestes) - rang, "c": str(f.get("categorie") or "autres"), "t": _texte(f.get("nom")) or vrai.replace("_", " ")}
            continue
        nom = fichier(g)
        data = _anm_virtuel((ticks - 1) * 3 + 1, d)
        ajouter_entree(nom, valeur)
        mettre(nom, lambda entries, data=data: data if (entries.get(modele) or [None])[0] == chemin else None)
        table[nom] = vrai
        if sons:
            SONS[nom] = sons
        if sang:
            SANG[nom] = sang
        fiches[nom] = {"n": 1, "d": round((ticks - 1) * 0.1, 2), "u": len(gestes) - rang, "c": str(f.get("categorie") or "autres"), "t": _texte(f.get("nom")) or vrai.replace("_", " "),
                       **({"b": 1} if f.get("boucle") else {}), **({"m": 1} if f.get("allure") else {}), **({"v": [round(x, 3) for x in d]} if any(d) else {}),
                       **({"suites": [fichier(x) for x in f["suites"]]} if isinstance(f.get("suites"), list) else {})}
    if not fiches:
        return {}, inconnus
    premier = lambda *noms: next((fichier(n) for n in noms if n and fichier(n) in fiches), None)
    attente = premier(dn.get("attente")) or next((n for n, f in fiches.items() if f.get("b")), next(iter(fiches)))
    cadre = e.get("cadre") if isinstance(e.get("cadre"), list) and len(e["cadre"]) == 2 and all(isinstance(x, (int, float)) and x > 0 for x in e["cadre"]) else None
    ESPECES[code] = {"nom": _texte(e.get("nom")) or _texte(dn.get("nom")), "mesh": stem + ".msh", "attente": attente, "marche": premier(e.get("marche")) or next((n for n, f in fiches.items() if f.get("m")), attente),
                     "pivots": [p for p in (premier(x) for x in e.get("pivots") or []) if p], "ecart": e["ecart"] if isinstance(e.get("ecart"), (int, float)) else None, "cadre": cadre, "fiches": fiches}
    return table, inconnus


def _octets_anime(nom, chemin, gabarit, modele, comme=False, table=None, attente=None, gestes=None):
    """Fonction(entries) -> msh.ModMsh d'un modele de mod qui bouge (voir plus haut). gabarit : .msh de l'animal du jeu
    (remplace, ou "comme" d'un nouvel animal si comme) ; None : nouvel objet anime, son propre squelette. table : mod.json
    "animations" ; attente : nom de l'animation d'attente du .glb ; gestes : {animation virtuelle : geste du .glb} (_espece)."""
    import msh

    def faire(entries):
        v = entries.get(modele)
        if not v or v[0] != chemin:
            return None
        try:
            st = os.stat(chemin)
            cle = (nom, chemin, st.st_size, st.st_mtime_ns, gabarit, comme)
        except OSError:
            cle = (nom, chemin, gabarit, comme)
        with _verrou:
            if cle in _VIRTUELS_FAITS:
                return _VIRTUELS_FAITS[cle]
        import acteurs
        jeu = _base(entries)
        sq = gltf_import.squelette_propre(chemin)
        noms_glb = [n.lower() for n, _, _, _ in sq]
        os_g, noeuds_jeu = [], None
        if gabarit:
            morceaux = acteurs.composite(gabarit, jeu) or [gabarit]
            os_g = acteurs.animal_skeleton(gabarit, jeu)
            tpl = next((p for p in morceaux if acteurs.prop_skeleton(msh.read_raw(p, jeu))), morceaux[0])
            g = msh.read_raw(tpl, jeu)
            lots_g = []
            for p in morceaux:
                try:
                    lots_g += msh.batches(msh.read_raw(p, jeu))
                except Exception:
                    pass
            try:
                _, _, _, b_jeu, n_jeu = acteurs.prop_nodes(gabarit if not acteurs.composite(gabarit, jeu) else tpl, jeu)
                noeuds_jeu = (b_jeu[:1], n_jeu[:1]) if len(b_jeu) == 1 else None
            except Exception:
                noeuds_jeu = None
        else:
            g = msh.read_raw(GABARIT_OBJET, jeu)
            lots_g = []
        noms_jeu = [b[0].lower() for b in os_g]
        connus = sum(1 for n in noms_glb if n in noms_jeu or n == gltf_import.IMMOBILE)
        # Squelette du jeu (remplacement, ou nouvel animal qui en reprend les noms), sinon le sien.
        propre = not os_g or not sq or (connus < len(noms_glb) / 2 if not comme else connus < len(noms_glb))
        bilan_os = None
        if propre:
            if len(sq) > gltf_import.MAX_OS:
                bilan_os = ("trop_d_os", len(sq), gltf_import.MAX_OS)
                sq = sq[:gltf_import.MAX_OS]
            os_ = [(n, p, m) for n, p, m, _ in sq]
            noeuds_anim = [j for _, _, _, j in sq]
        else:
            os_ = list(os_g)
            index_glb = {n.lower(): j for n, _, _, j in sq}
            sc = gltf_import._scene_animee(chemin)
            tous = {n["nom"].lower(): j for j, n in enumerate(sc["noeuds"])}
            noeuds_anim = [index_glb.get(b[0].lower(), tous.get(b[0].lower())) for b in os_]
            # Repos de depart des animations du jeu : celui du jeu (export de Machinimax tel quel : les matrices de liaison
            # gardent le cisaillement des os des animaux), ou le meme sans cisaillement (gltf_export.repos_rigide) si le
            # modele est passe par Blender, qui y ramene le maillage. Choisi d'apres la place des articulations du fichier.
            import gltf_export
            lien, rig = gltf_import.liaisons(chemin), gltf_export.repos_rigide(os_g)
            dg = dr = 0.0
            for i, j in enumerate(noeuds_anim):
                if j in lien:
                    dg += float(np.linalg.norm(lien[j][:3, 3] - os_g[i][2][:3, 3]))
                    dr += float(np.linalg.norm(lien[j][:3, 3] - rig[i][:3, 3]))
            if dr < dg:
                os_ = [(n, p, r) for (n, p, _), r in zip(os_g, rig)]
        peau = gltf_import._scene_animee(chemin)["peau"] is not None
        lots, _, bilan = gltf_import.lots(chemin, jeu, g, os_, lots_g, None, soi=not peau, immobile=len(os_) if len(os_) < 64 else 0)
        if not propre and os_ is not os_g and os_[0][2] is not os_g[0][2]:
            bilan["repos_sans_cisaillement"] = True
        if propre:
            bilan["os_inconnus"] = []
        bilan.update({"os": len(os_), "propre": propre, "animations": gltf_import.animations(chemin)})
        if bilan_os:
            bilan["erreur_os"] = bilan_os
        out = msh.ModMsh(bytes(g))
        out.lots, out.bilan, out.os, out.noeuds = lots, bilan, os_, noeuds_jeu
        try:
            s = gltf_import.sol(chemin)
            out.sol = s if s is not None else msh._walk_floor(g)
        except Exception:
            out.sol = None
        noms_anims = {_norme_anim(a): a for a in bilan["animations"]}
        tab = {_norme_anim(k): str(v) for k, v in {**(table or {}), **(gestes or {})}.items()}
        defaut = noms_anims.get(_norme_anim(attente)) if attente else None
        if defaut is None:
            defaut = next((a for k, a in noms_anims.items() if any(x in k for x in NOMS_ATTENTE)), None) or (bilan["animations"] or [None])[0]
        nom_attente = "aa_" + nom.rsplit(".", 1)[0] + "_v00.anm"
        repos = acteurs.rest_fields([m for _, _, m in os_], [p for _, p, _ in os_])
        faites = {}

        def choisir(anim):
            k = _norme_anim(anim)
            if k in tab and _norme_anim(tab[k]) in noms_anims:
                return noms_anims[_norme_anim(tab[k])]
            return noms_anims.get(k)

        def images(a):
            if a in faites:
                return faites[a]
            P = gltf_import.poses(chemin, a, noeuds_anim)
            # Repere de chaque os pour les sommets du fichier : liaison des joints de la peau, repos des autres noeuds.
            lien = gltf_import.liaisons(chemin)
            R = gltf_import.poses(chemin, None, noeuds_anim)[0]
            R = np.array([lien[j] if j in lien else R[i] for i, j in enumerate(noeuds_anim)])
            F, n = len(P), len(os_)
            M = np.tile(np.eye(4), (F, n, 1, 1))
            for i, j in enumerate(noeuds_anim):
                if j is not None:
                    M[:, i] = P[:, i] @ np.linalg.inv(R[i])
                elif os_[i][1] >= 0:
                    M[:, i] = M[:, os_[i][1]]
            plat = M.transpose(0, 1, 3, 2).reshape(F, n * 16).round(4)
            reste = np.tile(np.eye(4).ravel(), max(0, 64 - n))
            faites[a] = {"images": F, "matrices": [list(r) + reste.tolist() for r in plat.tolist()], "cadence": 1.0, **repos}
            return faites[a]

        def animer(anim):
            a = choisir(anim)
            if a is None and anim == nom_attente:
                a = defaut
            if a is None and not propre:
                return None
            r = images(a if a is not None else defaut)
            if gestes and anim in gestes and r["images"] > 1:
                # Meme regle que les animations du jeu (acteurs.cadence) : la derniere pose tombe a la fin des images de 0,1 s.
                r = {**r, "cadence": round((r["images"] - 1) / (max(1, int(round((r["images"] - 1) / 3))) * 3), 6)}
            return r

        out.animer = animer
        # Attente quand il est pose dans le decor : la sienne pour un nouvel animal ou objet ; un modele qui remplace celui du
        # jeu garde l'attente du jeu (aucune pour la plupart : p_horse_v01 reste immobile), sauf animation de meme nom.
        out.attente = nom_attente if (comme or not gabarit or propre or choisir(nom_attente)) and (defaut is not None or propre) else None
        with _verrou:
            for k in [k for k in _VIRTUELS_FAITS if k[0] == nom]:
                del _VIRTUELS_FAITS[k]
            _VIRTUELS_FAITS[cle] = out
        return out
    return faire


def _octets_virtuels(nom, chemin, gabarit, os_defaut=None, cache_coiffure=None, cos=None, modele=None):
    """Fonction(entries) -> msh.ModMsh (ou .cos virtuel si cos = (base .cos, corps, garder les pieces)) ; None pour une
    table qui n'a pas le modele du mod (modele : sa cle) : table du jeu sans les mods (envoi au jeu, mods._base)."""
    import msh

    def faire(entries):
        v = entries.get(modele)
        if not v or v[0] != chemin:
            return None
        try:
            st = os.stat(chemin)
            cle = (nom, chemin, st.st_size, st.st_mtime_ns, gabarit, os_defaut, cache_coiffure, cos)
        except OSError:
            cle = (nom, chemin, gabarit, os_defaut, cache_coiffure, cos)
        with _verrou:
            if cle in _VIRTUELS_FAITS:
                return _VIRTUELS_FAITS[cle]
        if cos:
            base, corps, garder = cos
            d = bytearray(msh.read_raw(base, entries))
            fin = d.index(b"\0", 12)
            champ = max(fin - 12, 32)
            n = corps.encode("latin1")[:champ - 1]
            d[12:12 + champ] = n + b"\0" * (champ - len(n))
            if not garder:
                # Nouveau costume : pas de pieces ni de couches du costume de base (fiches de 0x78 octets a partir de 0xA8).
                for o in range(0xA8, len(d) - 0x77, 0x78):
                    d[o:o + 32] = b"\0" * 32
            out = bytes(d)
        else:
            import acteurs
            g = msh.read_raw(gabarit, entries)
            squelette = g if g.find(b"root\0") >= 0 else msh.read_raw(GABARIT_CORPS, entries)
            os_jeu = acteurs.shared_skeleton(squelette, entries)
            try:
                lots_g = msh.batches(g)
            except Exception:
                lots_g = []
            lots, formes, bilan = gltf_import.lots(chemin, entries, g, os_jeu, lots_g, os_defaut)
            b = bytearray(g)
            if cache_coiffure is not None:
                b[0x15] = (b[0x15] | 0x10) if cache_coiffure else (b[0x15] & ~0x10)
            out = msh.ModMsh(bytes(b))
            out.lots, out.formes, out.bilan = lots, formes, bilan
            try:
                sol = gltf_import.sol(chemin)
                out.sol = sol if sol is not None else msh._walk_floor(g)
            except Exception:
                out.sol = None
        with _verrou:
            for k in [k for k in _VIRTUELS_FAITS if k[0] == nom]:
                del _VIRTUELS_FAITS[k]
            _VIRTUELS_FAITS[cle] = out
        return out
    return faire


def _texte(v):
    """Nom d'un mod.json : texte ou {"fr": ..., "en": ...} (gardes tels quels pour l'atelier)."""
    return v if isinstance(v, (str, dict)) else None


def _porter(entries, jeu, origines):
    """Inscrit les modeles portes des mods actifs (voir plus haut) ; appele par inscrire, verrou tenu."""
    import msh
    for k in _VIRTUELS_MIS:
        msh.VIRTUELS.pop(k, None)
    _VIRTUELS_MIS.clear()
    PORTES.clear()
    ANIMES.clear()
    del COSTUMES_AJOUTES[:], COIFFURES_AJOUTEES[:], ACCESSOIRES_AJOUTES[:], ANIMAUX_AJOUTES[:]
    ESPECES.clear()
    SAISIES.clear()
    SONS.clear()
    SANG.clear()
    VERSION_ESPECES[0] += 1
    try:
        import acteurs
        acteurs.PIECES_MODS.clear()
    except Exception:
        acteurs = None

    def mettre(nom, fonction):
        msh.VIRTUELS[nom] = fonction
        _VIRTUELS_MIS.add(nom)

    def ajouter_entree(nom, valeur):
        if nom not in origines:
            origines[nom] = entries.get(nom)
        entries[nom] = valeur

    noms_os = []
    if GABARIT_CORPS in jeu:
        try:
            q = msh.read_raw(GABARIT_CORPS, jeu)
            import acteurs as _a
            noms_os = [b[0].lower() for b in _a.skeleton(q)]
        except Exception:
            noms_os = []
    fiches = {}
    for cle, v in sorted(entries.items()):
        if not gltf_import.est_modele(cle) or not os.path.isabs(v[0]) or cle.endswith(".fbx"):
            continue
        d = (DERNIER["qui"].get(cle) or [""])[0]
        if not d:
            continue
        f = fiches.setdefault(d, fiche(d))
        stem, chemin = cle.rsplit(".", 1)[0], v[0]
        dc, dh, da = (f.get("costumes") or {}).get(stem), (f.get("coiffures") or {}).get(stem), (f.get("accessoires") or {}).get(stem)
        dn = (f.get("animaux") or {}).get(stem)
        if dn is not None:
            # Nouvel animal (phase 5) : joue les scenes de l'animal "comme".
            nom = stem + ".msh"
            comme = str(dn.get("comme") or "").lower()
            comme = comme if not comme or comme.endswith(".msh") else comme + ".msh"
            ok = comme in jeu and acteurs is not None and bool(acteurs.animal_skeleton(comme, jeu))
            if nom in jeu or not ok or cle.endswith(".obj"):
                PORTES[cle] = {"usage": "animal_neuf", "erreur": ("animal_nom_pris", nom) if nom in jeu else ("animal_modele_obj",) if ok else ("animal_comme_inconnu", comme), "dossier": d}
                continue
            ajouter_entree(nom, v)
            gestes, inconnus = _espece(stem, chemin, cle, dn, mettre, ajouter_entree, v)
            fn = _octets_anime(nom, chemin, comme, cle, comme=True, table=dn.get("animations") if isinstance(dn.get("animations"), dict) else None,
                               attente=dn.get("attente"), gestes=gestes)
            mettre(nom, fn)
            mettre(cle, fn)
            ANIMES.update((nom, cle))
            PORTES[cle] = {"usage": "animal_neuf", "nom": nom, "gabarit": comme, "dossier": d, "gestes": len(gestes), "gestes_inconnus": inconnus}
            ANIMAUX_AJOUTES.append({"valeur": nom, "code": stem, "nom": _texte(dn.get("nom")), "comme": comme, "dossier": d, "mesh": cle})
        elif dc is not None:
            base = str(dc.get("base") or "").lower()
            base = base if base.endswith(".cos") else base + ".cos"
            nom = stem + ".cos"
            if base not in jeu or nom in jeu:
                PORTES[cle] = {"usage": "costume", "erreur": ("costume_base_inconnue" if base not in jeu else "costume_nom_pris", base if base not in jeu else nom), "dossier": d}
                continue
            corps = msh.read_raw(base, jeu)
            corps = corps[12:corps.index(b"\0", 12)].decode("latin1").lower()
            mettre(cle, _octets_virtuels(cle, chemin, corps, modele=cle))
            ajouter_entree(nom, v)
            mettre(nom, _octets_virtuels(nom, chemin, None, cos=(base, cle, bool(dc.get("pieces"))), modele=cle))
            PORTES[cle] = {"usage": "costume", "nom": nom, "gabarit": corps, "base": base, "dossier": d}
            COSTUMES_AJOUTES.append({"valeur": nom, "code": stem, "nom": _texte(dc.get("nom")), "base": base, "dossier": d, "mesh": cle,
                                     "categorie": str(dc.get("categorie") or "").strip() or None})
        elif dh is not None:
            nom = stem + ".msh"
            genre = "f" if str(dh.get("genre") or "").lower()[:1] in ("f", "w") else "m"
            base = str(dh.get("base") or "").lower()
            base = (base if base.endswith(".msh") else base + ".msh") if base else COIFFURE_DEFAUT[genre]
            if nom in jeu or base not in jeu:
                PORTES[cle] = {"usage": "coiffure", "erreur": ("coiffure_nom_pris", nom) if nom in jeu else ("coiffure_base_inconnue", base), "dossier": d}
                continue
            ajouter_entree(nom, v)
            mettre(nom, _octets_virtuels(nom, chemin, base, modele=cle))
            PORTES[cle] = {"usage": "coiffure", "nom": nom, "gabarit": base, "dossier": d}
            COIFFURES_AJOUTEES.append({"valeur": nom, "code": stem, "nom": _texte(dh.get("nom")), "genre": genre, "dossier": d, "mesh": cle})
        elif da is not None:
            nom = stem + ".msh"
            sorte = SORTES.get(str(da.get("sorte") or "piece").lower(), 0)
            os_nom = str(da.get("os") or OS_DEFAUT.get(sorte, "chest")).lower()
            os_nom = ALIAS_OS.get(os_nom, os_nom)
            base = str(da.get("base") or "").lower()
            base = (base if base.endswith(".msh") else base + ".msh") if base else GABARIT_CHAPEAU if sorte == 1 and os_nom == "head" else GABARIT_CORPS
            if nom in jeu or base not in jeu or os_nom not in noms_os:
                PORTES[cle] = {"usage": "accessoire", "erreur": ("accessoire_nom_pris", nom) if nom in jeu else ("accessoire_base_inconnue", base) if base not in jeu else ("os_inconnu", os_nom, ", ".join(noms_os)), "dossier": d}
                continue
            numero = noms_os.index(os_nom)
            cache = da.get("cache_coiffure")
            ajouter_entree(nom, v)
            mettre(nom, _octets_virtuels(nom, chemin, base, numero, None if cache is None else bool(cache), modele=cle))
            PORTES[cle] = {"usage": "accessoire", "nom": nom, "gabarit": base, "dossier": d}
            if acteurs is not None:
                acteurs.PIECES_MODS[nom] = {"sorte": sorte, "os": numero}
            ACCESSOIRES_AJOUTES.append({"valeur": nom, "code": stem, "nom": _texte(da.get("nom")), "sorte": sorte, "os": os_nom, "dossier": d, "mesh": cle})
        elif stem + ".msh" in jeu and not cle.endswith(".obj") and not stem.startswith(PREFIXES_PORTES + ("set_",)) and modele_de(stem + ".msh", entries) == chemin \
                and acteurs is not None and _a_squelette(stem + ".msh", jeu) and gltf_import.squelette_propre(chemin):
            # Objet a squelette du jeu remplace (phase 5 : chien, cheval, parapluie...) par un modele qui a des os.
            nom = stem + ".msh"
            mettre(nom, _octets_anime(nom, chemin, nom, cle))
            ANIMES.add(nom)
            PORTES[cle] = {"usage": "animal", "nom": nom, "gabarit": nom, "dossier": d}
        elif stem + ".msh" not in jeu and stem + ".cos" not in jeu and not stem.startswith(PREFIXES_PORTES + ("set_",)) and not cle.endswith(".obj") \
                and gltf_import.animations(chemin) and not gltf_import._scene_animee(chemin)["peau"]:
            # Nouvel objet dont les morceaux bougent (animations glTF sans peau).
            mettre(cle, _octets_anime(cle, chemin, None, cle))
            ANIMES.add(cle)
            PORTES[cle] = {"usage": "objet_anime", "nom": cle, "gabarit": None, "dossier": d}
        elif stem + ".msh" in jeu and stem.startswith(PREFIXES_PORTES) and modele_de(stem + ".msh", entries) == chemin:
            mettre(stem + ".msh", _octets_virtuels(stem + ".msh", chemin, stem + ".msh", modele=cle))
            PORTES[cle] = {"usage": "remplace", "nom": stem + ".msh", "gabarit": stem + ".msh", "dossier": d}
        elif stem + ".cos" in jeu and stem + ".msh" not in jeu:
            # Corps d'un seul costume (export de la phase 2 : m_50s_2.glb) ; ses pieces restent.
            corps = msh.read_raw(stem + ".cos", jeu)
            corps = corps[12:corps.index(b"\0", 12)].decode("latin1").lower()
            mettre(cle, _octets_virtuels(cle, chemin, corps, modele=cle))
            mettre(stem + ".cos", _octets_virtuels(stem + ".cos", chemin, None, cos=(stem + ".cos", cle, True), modele=cle))
            PORTES[cle] = {"usage": "corps", "nom": stem + ".cos", "gabarit": corps, "dossier": d}
    # Costumes au format du jeu (.cos et ses .msh : anciens mods de The Movies), lus tels quels. Nom facultatif dans le
    # mod.json ("costumes": {"m_ma_tenue": {"nom": ...}}), sinon le code sans son prefixe.
    for cle, v in sorted(entries.items()):
        if not cle.endswith(".cos") or cle in jeu or not os.path.isabs(v[0]) or not v[0].lower().endswith(".cos"):
            continue
        try:
            d_ = msh.read_raw(cle, entries)
            corps = d_[12:d_.index(b"\0", 12)].decode("latin1").lower()
        except (OSError, ValueError):
            continue
        if corps not in entries:
            continue
        d, stem = (DERNIER["qui"].get(cle) or [""])[0], cle[:-4]
        info = ((fiches.get(d) or fiche(d)).get("costumes") or {}).get(stem) or {}
        nom = _texte(info.get("nom")) or re.sub(r"^[mfg]_", "", stem).replace("_", " ").capitalize()
        PORTES[cle] = {"usage": "costume", "nom": cle, "gabarit": corps, "dossier": d}
        COSTUMES_AJOUTES.append({"valeur": cle, "code": stem, "nom": nom, "base": cle, "dossier": d, "mesh": cle,
                                 "categorie": str(info.get("categorie") or "").strip() or None})


def _a_squelette(nom, jeu):
    try:
        import acteurs
        return bool(acteurs.animal_skeleton(nom, jeu))
    except Exception:
        return False


def porte(cle):
    """Usage d'un modele de mod porte par les acteurs (PORTES), ou None."""
    return PORTES.get((cle or "").lower())


MODELES = (".glb", ".gltf", ".obj", ".fbx")


def _avis_fichier(cle, chemin, entries=None):
    """Defauts visibles d'un fichier du mod (texture illisible, taille changee...) : liste de (code, ...)."""
    out = []
    # Modeles 3D (phase 3) : FBX a passer par Blender ; un decor neuf (set_*) attend son decor de base.
    ext = os.path.splitext(chemin)[1].lower()
    if ext == ".fbx":
        out.append(("fbx",))
    elif ext in MODELES:
        out += gltf_import.avis(chemin)
        # Modele porte par les acteurs (phase 4) : son squelette sert ; os inconnus, declaration fautive.
        p = PORTES.get(cle)
        if p is not None and (DERNIER["qui"].get(cle) or [None])[0] == p.get("dossier"):
            out = [a for a in out if a[0] != "modele_peau"]
            if p.get("erreur"):
                out.append(p["erreur"])
            elif entries is not None:
                try:
                    import msh
                    bilan = getattr(msh.read(cle if p["usage"] in ("costume", "corps") else p["nom"], entries), "bilan", None) or {}
                except Exception as e:
                    bilan = {}
                    out.append(("modele_illisible", str(e) or type(e).__name__))
                if bilan.get("os_inconnus"):
                    out.append(("os_inconnus", len(bilan["os_inconnus"]), ", ".join(bilan["os_inconnus"][:8])))
                # Modeles qui bougent (phase 5) : trop d'os pour la vue ; autre squelette que celui de l'animal du jeu.
                if bilan.get("erreur_os"):
                    out.append(bilan["erreur_os"])
                if p.get("gestes_inconnus"):
                    out.append(("gestes_inconnus", ", ".join(p["gestes_inconnus"][:6])))
                if p.get("gestes"):
                    out.append(("espece", p["gestes"]))
                elif p["usage"] in ("animal", "animal_neuf") and bilan.get("propre"):
                    out.append(("squelette_propre", len(bilan.get("animations") or [])))
                if p["usage"] in ("animal", "animal_neuf", "objet_anime") and bilan.get("animations"):
                    out.append(("animations", len(bilan["animations"]), ", ".join(bilan["animations"][:6]) + ("…" if len(bilan["animations"]) > 6 else "")))
                    # Animations passees par une scene Blender a 24 images/s (sa cadence par defaut) : mouvements adoucis.
                    c = gltf_import.cadence_cles(chemin)
                    if c is not None and c < 29:
                        out.append(("cadence_cles", round(c)))
                # Articulations a plus de 2 cm de celles du jeu : le modele n'est pas fait sur le squelette exporte.
                if (bilan.get("ecart_repos") or 0) > 0.02:
                    out.append(("repos_different", round(bilan["ecart_repos"] * 100, 1)))
        elif any(a[0] == "modele_peau" for a in out) and not cle.startswith("set_"):
            # Nom d'un objet a squelette du jeu (mod inactif : p_aa_dog.glb) : il remplacera cet animal une fois actif.
            jeu_ = _JEU_AVIS or {}
            st_ = cle.rsplit(".", 1)[0]
            out = [a for a in out if a[0] != "modele_peau"] + ([] if st_ + ".msh" in jeu_ and _a_squelette(st_ + ".msh", jeu_) else [("modele_peau_non_declare",)])
        stem = cle.rsplit(".", 1)[0]
        info = next((x for x in DECORS_DECLARES.values() if x.get("_cle") == cle), None)
        if info is not None:
            if str(info.get("base") or "").lower() not in BASES_DECORS:
                out.append(("decor_base_inconnue", str(info.get("base") or "")))
        elif cle.startswith("set_") and stem + ".msh" not in (_JEU_AVIS or {}):
            out.append(("decor_sans_base", stem))
    elif est_image(chemin):
        try:
            rgba, taille = image(chemin)
            if rgba.size != taille:
                out.append(("taille", f"{taille[0]} x {taille[1]}", f"{rgba.size[0]} x {rgba.size[1]}"))
        except Exception as e:
            out.append(("image", str(e)))
    elif cle.endswith(".dds"):
        try:
            with open(chemin, "rb") as f:
                if f.read(4) != b"DDS ":
                    out.append(("pas_dds",))
        except OSError as e:
            out.append(("lecture", str(e)))
    return out


_JEU_AVIS = None


def remplace(cle, jeu):
    """Fichier du jeu remplace par le fichier cle d'un mod : lui-meme, ou le .msh d'un modele 3D de meme nom."""
    if cle in jeu:
        return cle
    if gltf_import.est_modele(cle) and cle.rsplit(".", 1)[0] + ".msh" in jeu:
        return cle.rsplit(".", 1)[0] + ".msh"
    # Corps d'un seul costume (phase 4 : m_50s_2.glb, nom de l'export du costume m_50s_2.cos).
    if gltf_import.est_modele(cle) and cle.rsplit(".", 1)[0] + ".cos" in jeu:
        return cle.rsplit(".", 1)[0] + ".cos"
    return None


def modele_de(nom, entries):
    """Chemin du modele 3D d'un mod (.glb, .gltf, .obj) qui remplace le .msh nom, ou qui est l'objet nom lui-meme."""
    nom = (nom or "").lower()
    cles = [nom] if gltf_import.est_modele(nom) else [nom[:-4] + e for e in gltf_import.MODELES] if nom.endswith(".msh") else []
    for c in cles:
        v = entries.get(c)
        if v and os.path.isabs(v[0]) and gltf_import.est_modele(v[0]):
            # Un .msh du meme nom dans un mod plus haut dans la liste gagne (comme deux fichiers de meme nom).
            msh_v = entries.get(nom) if nom.endswith(".msh") else None
            if msh_v and os.path.isabs(msh_v[0]):
                ordre = actifs()
                qui_msh, qui_mod = (DERNIER["qui"].get(nom) or [None])[0], (DERNIER["qui"].get(c) or [None])[0]
                if qui_msh in ordre and qui_mod in ordre and ordre.index(qui_msh) < ordre.index(qui_mod):
                    return None
            return v[0]
    return None


def remplace_par(nom, entries):
    """Dossier du mod actif qui remplace le fichier du jeu nom (.msh, .cos, ou son modele 3D .glb / .gltf / .obj), sinon None."""
    nom = (nom or "").lower()
    cles = [nom] + ([nom[:-4] + e for e in gltf_import.MODELES] if nom.endswith((".msh", ".cos")) else [])
    for c in cles:
        v = entries.get(c)
        if v and os.path.isabs(v[0]):
            # Corps d'un costume (m_50s_2.glb) ou objet : le modele doit etre lu a la place du fichier du jeu.
            if c != nom and nom.endswith(".msh") and not modele_de(nom, entries):
                continue
            return (DERNIER["qui"].get(c) or [None])[0]
    return None


def modele_utilise(nom, entries):
    """Comme modele_de, mais seulement si la vue s'en sert (pas un modele a squelette, illisible ou vide)."""
    chemin = modele_de(nom, entries)
    # Modele a squelette lu par la phase 5 (animal remplace ou nouveau, objet anime) : la vue s'en sert aussi.
    anime = chemin and any(p.get("usage") in ("animal", "animal_neuf", "objet_anime") and not p.get("erreur") and (entries.get(k) or [None])[0] == chemin
                           for k, p in PORTES.items())
    if chemin and not any(a[0] in (("modele_illisible", "modele_vide") if anime else ("modele_peau", "modele_illisible", "modele_vide")) for a in gltf_import.avis(chemin)):
        return chemin
    return None


# Cles du catalogue des decors du jeu (creer.CATALOGUE["decors"], donnees par l'atelier) : bases possibles d'un nouveau decor.
BASES_DECORS = set()
DECORS_DECLARES = {}


def decors_ajoutes(entries):
    """Nouveaux decors des mods actifs : modeles declares dans "decors" du mod.json de leur mod, sur un decor du jeu.
    [{mesh, code, dossier, nom, base, place [x, y, z, angle], sol ("modele" ou "base")}] ; base inconnue : laisses de cote."""
    out, fiches = [], {}
    DECORS_DECLARES.clear()
    for cle, v in sorted(entries.items()):
        if not gltf_import.est_modele(cle) or not os.path.isabs(v[0]):
            continue
        d = (DERNIER["qui"].get(cle) or [""])[0]
        f = fiches.setdefault(d, fiche(d) if d else {})
        stem = cle.rsplit(".", 1)[0]
        info = (f.get("decors") or {}).get(stem)
        if info is None:
            continue
        DECORS_DECLARES[(d, stem)] = {**info, "_cle": cle}
        base = str(info.get("base") or "").lower()
        if base not in BASES_DECORS:
            continue
        try:
            dec = [float(x) for x in (list(info.get("decalage") or []) + [0, 0, 0])[:3]]
            rot = float(info.get("rotation") or 0)
        except (TypeError, ValueError):
            dec, rot = [0.0, 0.0, 0.0], 0.0
        out.append({"mesh": cle, "code": stem, "dossier": d, "nom": info.get("nom"), "base": base, "place": dec + [rot],
                    "sol": "base" if str(info.get("sol") or "").lower() in ("base", "jeu") else "modele"})
    return out


def decor_ajoute(cle, entries):
    return next((x for x in decors_ajoutes(entries) if x["mesh"] == (cle or "").lower()), None)


def objets_ajoutes(entries):
    """Nouveaux objets des mods actifs (modeles sans .msh du jeu de meme nom, hors decors et modeles a squelette) :
    [{mesh, code, nom, categorie, dossier}]."""
    jeu, out, fiches = _base(entries), [], {}
    for cle, v in sorted(entries.items()):
        # Nouveaux animaux et objets animes (phase 5) : poses dans le decor, ils jouent leur attente.
        anime = (PORTES.get(cle) or {}).get("usage") in ("animal_neuf", "objet_anime") and not PORTES[cle].get("erreur")
        if not gltf_import.est_modele(cle) or not os.path.isabs(v[0]) or remplace(cle, jeu) or cle.startswith("set_") or (cle in PORTES and not anime):
            continue
        if any(a[0] in (("modele_illisible", "modele_vide") if anime else ("modele_peau", "modele_illisible", "modele_vide")) for a in gltf_import.avis(v[0])):
            continue
        d = (DERNIER["qui"].get(cle) or [""])[0]
        f = fiches.setdefault(d, fiche(d) if d else {})
        stem = cle.rsplit(".", 1)[0]
        if stem in (f.get("decors") or {}):
            continue
        info = (f.get("objets") or {}).get(stem) or (f.get("animaux") or {}).get(stem) or {}
        out.append({"mesh": cle, "code": stem, "dossier": d, "nom": info.get("nom"), "categorie": info.get("categorie")})
    return out


def lister(entries):
    """Ecran Mods : chaque mod dans l'ordre, avec son bilan (remplacements, ajouts, fichiers ecrases par un autre mod)."""
    global _JEU_AVIS
    jeu = _base(entries)
    _JEU_AVIS = jeu
    decors_ajoutes(entries)
    off = inactifs()
    out = []
    for d in dossiers():
        f = fiche(d)
        table, avis = fichiers(d, jeu)
        lignes = []
        for cle, chemin in sorted(table.items()):
            gagnant = (DERNIER["qui"].get(cle) or [None])[0]
            lignes.append({"nom": cle, "fichier": os.path.relpath(chemin, os.path.join(RACINE, d)),
                           "sorte": "remplace" if remplace(cle, jeu) else "ajout", "remplace": remplace(cle, jeu), "image": est_image(chemin),
                           "usage": (PORTES.get(cle) or {}).get("usage") if not (PORTES.get(cle) or {}).get("erreur") and (DERNIER["qui"].get(cle) or [None])[0] == d else None,
                           "battu_par": gagnant if d not in off and gagnant and gagnant != d else None,
                           "avis": _avis_fichier(cle, chemin, entries)})
        out.append({"dossier": d, "actif": d not in off, "apercu": apercu(d) is not None, **{k: f[k] for k in ("nom", "auteur", "version", "description")},
                    "erreur": f["erreur"], "avis": avis + [a for a in DERNIER["avis"].get(d, []) if a[0] == "star"], "fichiers": lignes,
                    "remplacements": sum(1 for x in lignes if x["sorte"] == "remplace"), "ajouts": sum(1 for x in lignes if x["sorte"] == "ajout"),
                    "battus": sum(1 for x in lignes if x["battu_par"])})
    return out


# Contenu d'un mod en vignettes (ecran Mods, 2026-12-21) : un element par modele 3D, ses textures rangees avec lui.
SECTIONS_TYPES = {"objets": "objet", "animaux": "animal", "decors": "decor", "costumes": "costume", "coiffures": "coiffure", "accessoires": "accessoire"}
TYPES_PAR_USAGE = {"animal": "animal", "animal_neuf": "animal", "objet_anime": "objet", "costume": "costume", "corps": "costume",
                   "coiffure": "coiffure", "accessoire": "accessoire"}


def elements(mod, entries):
    """Elements d'un mod de lister() : [{type, mode ("nouveau" | "remplacement"), code, nom (declare, texte ou
    {"fr", "en"}), fichier (relatif), cle (du modele ou de l'image), dessin (nom que la vue dessine), textures (nombre),
    battu_par (mod plus haut qui donne le meme fichier)}]. Modele : type d'apres sa declaration dans le mod.json, son usage ou le fichier du jeu qu'il remplace.
    Image dont le nom commence par le code d'un nouvel element : une de ses textures ; les autres : elements Texture."""
    import gltf_export
    jeu = _base(entries)
    f = fiche(mod["dossier"])
    decl = {}
    for sec, t in SECTIONS_TYPES.items():
        for code, info in (f.get(sec) or {}).items():
            decl[code] = (t, info)
    out, images = [], []
    for x in mod["fichiers"]:
        cle = x["nom"]
        stem, ext = os.path.splitext(cle)
        if not (gltf_import.est_modele(cle) or ext in (".msh", ".cos")):
            if x["image"]:
                images.append(x)
            continue
        t, info = decl.get(stem, (None, {}))
        g = x["remplace"]
        if t is None:
            t = TYPES_PAR_USAGE.get(x["usage"])
        if t is None:
            try:
                s = gltf_export.sorte(g, jeu) if g else None
            except Exception:
                s = None
            t = {"decor": "decor", "animal": "animal", "costume": "costume"}.get(s) or ("decor" if stem.startswith("set_") else "coiffure" if stem.startswith("hair_")
                 else "costume" if stem.startswith("cos_") else "accessoire" if s == "porte" or stem.startswith(PREFIXES_PORTES) else "objet")
        nouveau = g is None
        out.append({"type": t, "mode": "nouveau" if nouveau else "remplacement", "code": stem, "nom": (info or {}).get("nom"), "fichier": x["fichier"],
                    "cle": cle, "dessin": g if g and g.endswith(".msh") else cle, "textures": 0, "battu_par": x["battu_par"],
                    "remplace": g})
    codes = sorted((e for e in out if e["mode"] == "nouveau"), key=lambda e: -len(e["code"]))
    for x in images:
        stem = os.path.splitext(x["nom"])[0]
        e = next((e for e in codes if stem == e["code"] or stem.startswith(e["code"] + "_")), None)
        if e:
            e["textures"] += 1
            continue
        out.append({"type": "texture", "mode": "remplacement" if x["remplace"] else "nouveau", "code": stem, "nom": None, "fichier": x["fichier"],
                    "cle": x["nom"], "dessin": None, "textures": 0, "battu_par": x["battu_par"], "remplace": x["remplace"]})
    # Deux fichiers du meme nom (set_bar.glb et set_bar.msh) : chacun montre son nom de fichier.
    vus = [e["code"] for e in out]
    for e in out:
        if vus.count(e["code"]) > 1:
            e["code"] = os.path.basename(e["fichier"])
    ordre = ["decor", "objet", "animal", "costume", "coiffure", "accessoire", "texture"]
    out.sort(key=lambda e: (ordre.index(e["type"]), e["code"]))
    return out


def nom_dossier(nom):
    n = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", (nom or "").strip()).rstrip(". ")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)", n):
        n = "_" + n
    return n[:80] or "Mod"


def _libre(nom):
    base, k, essai = nom_dossier(nom), 1, nom_dossier(nom)
    while os.path.exists(os.path.join(RACINE, essai)):
        k += 1
        essai = f"{base} ({k})"
    return essai


def creer(nom, auteur=""):
    """Nouveau mod vide (dossier et mod.json) ; renvoie son dossier."""
    with _verrou:
        d = _libre(nom)
        os.makedirs(os.path.join(RACINE, d))
        with open(os.path.join(RACINE, d, "mod.json"), "w", encoding="utf-8") as f:
            json.dump({"nom": (nom or "").strip() or d, "auteur": auteur, "version": "1.0", "description": ""}, f, ensure_ascii=False, indent=1)
        regler([d] + [x for x in dossiers() if x != d])
        return d


def supprimer(dossier):
    """Mod envoye a la Corbeille de Windows (on peut l'en sortir) et retire des reglages (ordre, mods desactives)."""
    import projets
    d = os.path.basename(dossier or "")
    chemin = os.path.join(RACINE, d)
    if not d or d in (".", "..") or d != dossier or not os.path.isdir(chemin):
        raise ValueError(("mods.introuvable", {"nom": dossier or ""}))
    with _verrou:
        projets.corbeille(chemin)
        regler([x for x in dossiers() if x != d], sorted(inactifs() - {d}))


def installer(nom_zip, donnees):
    """Installe un mod zippe (octets ou adresse data:base64) : un seul dossier en tete du zip = le mod, sinon le nom du zip.
    Jamais d'ecrasement : un nom deja pris recoit (2), (3)... Renvoie le dossier cree."""
    if isinstance(donnees, str):
        donnees = base64.b64decode(donnees.split(",", 1)[1] if donnees.startswith("data:") else donnees)
    with _verrou, zipfile.ZipFile(io.BytesIO(donnees)) as z:
        noms = [i for i in z.infolist() if not i.is_dir()]
        if not noms:
            raise ValueError("zip vide")
        parties = [i.filename.replace("\\", "/").split("/") for i in noms]
        tete = {p[0] for p in parties}
        seul = len(tete) == 1 and all(len(p) > 1 for p in parties)
        d = _libre(next(iter(tete)) if seul else os.path.splitext(os.path.basename(nom_zip or "Mod"))[0])
        cible = os.path.join(RACINE, d)
        os.makedirs(cible)
        for info, p in zip(noms, parties):
            p = p[1:] if seul else p
            # Chemin sur dans le dossier du mod (ni lecteur, ni "..", ni chemin absolu).
            p = [x for x in p if x not in ("", ".", "..") and ":" not in x]
            if not p:
                continue
            chemin = os.path.join(cible, *p)
            if not os.path.normcase(os.path.abspath(chemin)).startswith(os.path.normcase(os.path.abspath(cible)) + os.sep):
                continue
            os.makedirs(os.path.dirname(chemin), exist_ok=True)
            with z.open(info) as src, open(chemin, "wb") as dst:
                dst.write(src.read())
        regler([d] + [x for x in dossiers() if x != d])
        return d


def textures_du_modele(nom, entries):
    """Textures citees par un .msh (noms de 32 octets apres l'en-tete), celles qui existent."""
    import msh, struct
    try:
        d = msh.read(nom, entries)
        n = struct.unpack_from("<I", d, 4)[0]
        h = msh.header_size(d)
        out = []
        for i in range(min(n, 4096)):
            t = d[h + i * 32:h + (i + 1) * 32].split(b"\0")[0].decode("latin1").lower()
            if t and t in entries and t not in out:
                out.append(t)
        return out
    except Exception:
        return []


def chercher(texte, entries, limite=60):
    """Fichiers du jeu dont le nom contient le texte (textures et modeles d'abord)."""
    t = (texte or "").strip().lower()
    if len(t) < 2:
        return []
    jeu = _base(entries)
    rang = {".dds": 0, ".msh": 1}
    trouves = sorted((k for k in jeu if t in k and not k.startswith("ud_")), key=lambda k: (rang.get(os.path.splitext(k)[1], 2), len(k), k))
    return trouves[:limite]


def copier_du_jeu(nom, dossier, entries, en_png=True):
    """Copie un fichier du jeu dans un mod (texture en PNG pour la retoucher, le reste tel quel). Renvoie le chemin relatif.
    Un fichier deja present dans le mod n'est pas ecrase."""
    import msh
    jeu = _base(entries)
    if nom not in jeu or not os.path.isdir(os.path.join(RACINE, dossier)):
        raise KeyError(nom)
    data = msh.read(nom, jeu)
    if en_png and nom.endswith(".dds"):
        from PIL import Image
        sortie = os.path.join(RACINE, dossier, os.path.splitext(nom)[0] + ".png")
        if os.path.exists(sortie):
            raise FileExistsError(os.path.basename(sortie))
        Image.open(io.BytesIO(data)).convert("RGBA").save(sortie, "PNG")
    else:
        sortie = os.path.join(RACINE, dossier, nom)
        if os.path.exists(sortie):
            raise FileExistsError(nom)
        with open(sortie, "wb") as f:
            f.write(data)
    return os.path.relpath(sortie, os.path.join(RACINE, dossier))


def exporter_glb(nom, dossier, entries, geometrie=None):
    """Element du jeu en .glb dans un mod (gltf_export) ; jamais d'ecrasement. Renvoie (chemin relatif, bilan)."""
    import gltf_export
    jeu = _base(entries)
    base = os.path.join(RACINE, dossier)
    if not os.path.isdir(base):
        raise KeyError(dossier)
    sortie = os.path.join(base, os.path.splitext(nom)[0] + ".glb")
    if os.path.exists(sortie):
        raise FileExistsError(os.path.basename(sortie))
    data, bilan = gltf_export.exporter(nom, jeu, geometrie)
    tmp = sortie + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, sortie)
    bilan["taille"] = len(data)
    return os.path.relpath(sortie, base), bilan


# ----- Creation d'un mod depuis l'ecran Mods (2026-12-21) -----
# Un type (objet, animal, decor, costume, coiffure, accessoire), un modele du jeu et un mode :
#   - Remplacement : le .glb exporte sous le nom du jeu (comme le bouton Modifier), ou ses textures seules en PNG sous
#     leur nom du jeu (elles remplacent alors la texture partout ou le jeu s'en sert) ;
#   - Nouveau : le .glb sous un nouveau code et sa declaration dans le mod.json ("objets", "animaux", "decors",
#     "costumes", "coiffures", "accessoires"). Ses textures sont renommees d'apres le code dans le .glb (materiau, image),
#     et rangees a cote en PNG : une texture repeinte ne touche pas celle du jeu (un PNG au nom d'une texture du jeu la
#     remplacerait partout). Sauf pour les costumes et les decors : leurs textures gardent le nom du jeu, qui porte des
#     regles (decors : toile bd_ qui recoit le fond, fond qui defile, taches de terre, eclairage ; costumes : le .cos de
#     la base choisit les textures par leur nom, regle supposee, pas verifiee). Coiffure : variantes de couleur (_bd, _bk...) et reflet (_sp)
#     suivent sous le nouveau nom, qui commence par hair_ (acteurs : regles des noms des cheveux).
PREFIXES_NOUVEAU = {"objet": "p_", "animal": "p_", "decor": "set_", "coiffure": "hair_", "accessoire": "acc_"}
SORTES_NOMS = {0: "piece", 1: "chapeau", 3: "cravate", 4: "masque", 5: "lunettes"}
MAX_CODE = 24
GARDE_NOMS_TEXTURES = ("costume", "decor")


def code_nouveau(sorte, base, texte):
    """Code de fichier d'un nouvel element : prefixe du type (celui du sexe pour un costume, hat_ pour un chapeau), puis le
    texte en minuscules sans accents ni espaces."""
    import unicodedata
    t = unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9]+", "_", t).strip("_")
    if sorte == "costume":
        pre = base[:2] if base[:2] in ("m_", "f_", "g_") else "g_"
    elif sorte == "accessoire" and base.startswith(("hat_", "headdress_")):
        pre = "hat_"
    else:
        pre = PREFIXES_NOUVEAU.get(sorte, "")
    if t.startswith(pre):
        t = t[len(pre):]
    return (pre + t)[:MAX_CODE].rstrip("_") if t else ""


def _lire_glb(data):
    import struct
    n = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + n].decode("utf-8"))
    binaire = data[20 + n + 8:] if len(data) > 20 + n else b""
    return g, binaire


def _ecrire_glb(g, binaire):
    import struct
    j = json.dumps(g, ensure_ascii=False, separators=(",", ":")).encode()
    j += b" " * (-len(j) % 4)
    return struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(j) + 8 + len(binaire)) + struct.pack("<II", len(j), 0x4E4F534A) + j \
        + struct.pack("<II", len(binaire), 0x004E4942) + bytes(binaire)


def _images_couleur(g):
    """Indices des images de couleur (baseColorTexture) du glTF, sans les textures d'eclairage (occlusion)."""
    out = set()
    for m in g.get("materials", []):
        t = (m.get("pbrMetallicRoughness") or {}).get("baseColorTexture")
        if t is not None and t.get("index") is not None and t["index"] < len(g.get("textures", [])):
            s = g["textures"][t["index"]].get("source")
            if s is not None:
                out.add(s)
    return out


def _octets_image(g, binaire, i):
    v = g["bufferViews"][g["images"][i]["bufferView"]]
    return binaire[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]]


def fabriquer(sorte, mode, fichier, entries, geometrie=None, dossier=None, nouveau_mod=None, code=None, nom=None,
              contenu="modele", png=True, base_decor=None, categorie=None):
    """Cree un element de mod (voir plus haut). Renvoie {dossier, fichiers (chemins relatifs ecrits), code}.
    Erreurs : ValueError((cle de texte, valeurs)) ; jamais d'ecrasement (rien n'est ecrit si un fichier existe deja)."""
    import gltf_export, msh
    jeu = _base(entries)
    fichier = (fichier or "").lower()
    if fichier not in jeu:
        raise ValueError(("mods.fab_inconnu", {"nom": fichier}))
    nouveau = mode == "nouveau"
    if nouveau:
        code = code_nouveau(sorte, fichier, code)
        if not code:
            raise ValueError(("mods.fab_code_vide", {}))
        if any(code + e in jeu for e in (".msh", ".cos", ".dds")):
            raise ValueError(("mods.fab_code_pris", {"code": code}))
    # Tout est prepare en memoire avant d'ecrire quoi que ce soit.
    a_ecrire, declaration = [], None
    if not nouveau and contenu == "textures":
        data, _ = gltf_export.exporter(fichier, jeu, geometrie)
        g, binaire = _lire_glb(data)
        for i in sorted(_images_couleur(g)):
            n = (g["images"][i].get("name") or "").lower()
            if n and n + ".dds" in jeu:
                a_ecrire.append((n + ".png", _octets_image(g, binaire, i)))
                if sorte == "coiffure" and n.startswith("hair_"):
                    import acteurs
                    for c in ("",) + acteurs.COLOR_SUFFIXES:
                        for s in ("", "_sp"):
                            if (c or s) and n + c + s + ".dds" in jeu:
                                a_ecrire.append((n + c + s + ".png", ("jeu", n + c + s + ".dds")))
        if not a_ecrire:
            raise ValueError(("mods.fab_sans_texture", {"nom": fichier}))
    else:
        data, _ = gltf_export.exporter(fichier, jeu, geometrie)
        if not nouveau:
            a_ecrire.append((os.path.splitext(fichier)[0] + ".glb", data))
        else:
            g, binaire = _lire_glb(data)
            textures = []
            if sorte not in GARDE_NOMS_TEXTURES:
                for i in sorted(_images_couleur(g)):
                    ancien = (g["images"][i].get("name") or "").lower()
                    neuf = code if len(_images_couleur(g)) == 1 else f"{code}_{ancien}"
                    if len(neuf) > 31:
                        neuf = f"{code}_{len(textures) + 1}"
                    g["images"][i]["name"] = neuf
                    for t in g.get("textures", []):
                        if t.get("source") == i:
                            t["name"] = neuf + ".dds"
                    for m in g.get("materials", []):
                        bc = (m.get("pbrMetallicRoughness") or {}).get("baseColorTexture")
                        if bc is not None and g["textures"][bc["index"]].get("source") == i:
                            m["name"] = neuf
                    textures.append((ancien, neuf, i))
            if g.get("asset", {}).get("extras", {}).get("machinimax"):
                g["asset"]["extras"]["machinimax"]["base"] = fichier
            a_ecrire.append((code + ".glb", _ecrire_glb(g, binaire)))
            if png:
                for ancien, neuf, i in textures:
                    a_ecrire.append((neuf + ".png", _octets_image(g, binaire, i)))
                    if sorte == "coiffure" and ancien.startswith("hair_"):
                        import acteurs
                        for c in ("",) + acteurs.COLOR_SUFFIXES:
                            for s in ("", "_sp"):
                                if (c or s) and ancien + c + s + ".dds" in jeu:
                                    a_ecrire.append((neuf + c + s + ".png", ("jeu", ancien + c + s + ".dds")))
            stem = os.path.splitext(fichier)[0]
            nom = {k: str(v).strip() for k, v in (nom or {}).items() if str(v or "").strip()} or None
            info = {"nom": nom} if nom else {}
            if sorte in ("objet", "animal"):
                if gltf_export.sorte(fichier, jeu) == "animal":
                    declaration = ("animaux", code, {**info, "comme": stem})
                else:
                    declaration = ("objets", code, {**info, **({"categorie": categorie} if categorie and categorie != "autres" else {})})
            elif sorte == "decor":
                declaration = ("decors", code, {**info, "base": base_decor or stem})
            elif sorte == "costume":
                declaration = ("costumes", code, {**info, "base": stem, "pieces": True})
            elif sorte == "coiffure":
                g_ = re.search(r"_([mf])\d", stem)
                declaration = ("coiffures", code, {**info, "base": stem, **({"genre": g_.group(1)} if g_ else {})})
            elif sorte == "accessoire":
                import acteurs
                declaration = ("accessoires", code, {**info, "base": stem, "sorte": SORTES_NOMS.get(acteurs.piece_kind(fichier, jeu), "piece")})
    # Destination : un mod existant, ou un nouveau mod (cree seulement si tout le reste est pret).
    if not dossier:
        dossier = None
    elif not os.path.isdir(os.path.join(RACINE, os.path.basename(dossier))):
        raise ValueError(("mods.introuvable", {"nom": dossier}))
    if dossier:
        dossier = os.path.basename(dossier)
        pris = [n for n, _ in a_ecrire if os.path.exists(os.path.join(RACINE, dossier, n))]
        if pris:
            raise ValueError(("mods.deja_la", {"nom": ", ".join(pris)}))
        f_json = os.path.join(RACINE, dossier, "mod.json")
        if declaration and os.path.isfile(f_json):
            try:
                with open(f_json, encoding="utf-8-sig") as f:
                    d = json.load(f)
                if not isinstance(d, dict):
                    raise ValueError
            except (OSError, ValueError):
                raise ValueError(("mods.fab_json_illisible", {"mod": dossier}))
            if code in (d.get(declaration[0]) or {}):
                raise ValueError(("mods.fab_code_pris", {"code": code}))
    else:
        dossier = creer(nouveau_mod or (nom or {}).get("fr") or code or os.path.splitext(fichier)[0])
    base = os.path.join(RACINE, dossier)
    ecrits = []
    for n, octets in a_ecrire:
        if isinstance(octets, tuple):
            from PIL import Image
            Image.open(io.BytesIO(msh.read(octets[1], jeu))).convert("RGBA").save(os.path.join(base, n), "PNG")
        else:
            tmp = os.path.join(base, n + ".tmp")
            with open(tmp, "wb") as f:
                f.write(octets)
            os.replace(tmp, os.path.join(base, n))
        ecrits.append(n)
    if declaration:
        f_json = os.path.join(base, "mod.json")
        d = {}
        if os.path.isfile(f_json):
            with open(f_json, encoding="utf-8-sig") as f:
                d = json.load(f)
        else:
            d = {"nom": dossier, "version": "1.0"}
        section, cle, info = declaration
        if not isinstance(d.get(section), dict):
            d[section] = {}
        d[section][cle] = info
        tmp = f_json + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, f_json)
        ecrits.append("mod.json")
    return {"dossier": dossier, "fichiers": ecrits, "code": code if nouveau else os.path.splitext(fichier)[0]}


if __name__ == "__main__":
    import analyse_lib
    e = analyse_lib.pak_entries()
    for m in lister(e):
        print(("[x] " if m["actif"] else "[ ] ") + m["dossier"], m["remplacements"], "remplacement(s),", m["ajouts"], "ajout(s)", m["battus"] and f"({m['battus']} battu(s))" or "")
