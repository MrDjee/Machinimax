"""Fabrique de stars : le StarMaker (Jeu\\StarMaker.exe) refait dans l'atelier, avec les donnees du jeu.

Une star = un dossier Documents\\The Movies\\StarMaker\\<AAAA_MM_JJ_hh_mm_ss>\\ (star.hd, info.sm, thumb.dds), designe
dans les films par la tete "ud_<dossier>" (voir stars.py). Ce module calcule la tete d'apres les reglages, et lit / ecrit
les fichiers comme le StarMaker, pour que le jeu et l'atelier les voient comme les autres stars.

Regles (StarMaker.exe, MoviesSE.exe, verifiees sur deux stars du vrai StarMaker) :
- Tete de base : melange des deux tetes de depart A et B (.hd du jeu, 3 blocs : visage, ecart "gros", ecart "age")
  au dosage "fusion des formes" ; couleurs de peau et textures au dosage "melange des peaux".
- 43 curseurs du modelage avance (Data\\StarMaker\\starmaker.ini : groupe, nom, image, sorte) : poses des os du visage
  de sm_generic.msh (109 noeuds, os 0-107, 996 sommets dans l'ordre des .hd, 4 poids par sommet) dans
  mannequin_sm.anm (108 pistes, 134 images) : image n = pose minimale, n + 1 = repos, n + 2 = pose maximale ; curseur
  0 -> min, 0,5 -> neutre, 1 -> max. Les ecarts des curseurs au repos s'ADDITIONNENT (positions et quaternions
  normalises), puis chaque sommet suit ses os (pose x inverse du repos). Les melanges sequentiels ou un autre ordre des
  curseurs ne retrouvent pas les stars du StarMaker ; cette regle les retrouve a 2,7 mm (reste fixe de ~0,3 degre, le
  meme pour toutes les stars, invisible).
- star.hd (StarMaker FUN_004070b1) : tete rendue a age 0 / poids 0, au poids maximal, a l'age maximal ; blocs 1 et 2
  = ecarts. En-tete : version 4, drapeau 1, u16 dosage de peau B, couleurs jeune/agee (melange des .hd), textures de
  peau A/B (celles des .hd), tetes A/B, flottant fusion des formes.
- info.sm (lu par MoviesSE FUN_00a1d460 / FUN_00a1db90, version 2) : voir CHAMPS ci-dessous ; les 12 attributs de
  gestion (+0x18) et l'identifiant (+8) sont gardes tels quels.
"""
import datetime, io, os, random, re, struct

import numpy as np
from PIL import Image

import acteurs, jeu, msh, stars
from anm import parse as parse_anm

INI = os.path.join(jeu.DATA, "StarMaker", "starmaker.ini")
TETES_DEFAUT = {"m": "head_m_white_joe.hd", "f": "head_f_white_jane.hd"}
COUPES_DEFAUT = {"m": "hair_20s_m5.msh", "f": "hair_20s_f1.msh"}
NB_SOMMETS = 996
# Champs entiers de info.sm (style n -> texture v(n-1), 0 = rien ; couleurs passees telles quelles).
CHOIX = {"yeux": 0xB0, "couleur_cheveux": 0xB8, "sourcils": 0xBC, "maquillage": 0xC0, "couleur_fard": 0xC4,
         "pilosite": 0xC8, "levres": 0xCC}


# Libelles des curseurs (le StarMaker n'a que des boutons de groupe, SM_TOOLTIP_DETAILS_MORPH_<GROUPE>_BUTTON).
GROUPES = {"nose": "Nez", "eyes": "Yeux", "mouth": "Bouche", "jaw": "Mâchoire", "cheek": "Joues", "ear": "Oreilles",
           "brow": "Front", "eyebrow": "Sourcils", "head": "Tête"}
LIBELLES = {
    "nose_length": "Longueur du nez", "nose_width": "Largeur du nez", "nostril_width": "Largeur des narines",
    "nose_bridge": "Arête du nez", "nose_top": "Haut du nez", "nose_tip_up_down": "Pointe (haut / bas)",
    "nose_tip_in_out": "Pointe (avant / arrière)", "nose_lower_rotate": "Rotation du bas du nez", "nose_broken": "Nez cassé",
    "eyes_open": "Ouverture des yeux", "eye_right_open": "Ouverture de l'œil droit", "eye_left_open": "Ouverture de l'œil gauche",
    "eyes_rotate": "Inclinaison des yeux", "eye_right_rotate": "Inclinaison de l'œil droit", "eye_left_rotate": "Inclinaison de l'œil gauche",
    "mouth_width": "Largeur de la bouche", "mouth_fullness": "Épaisseur des lèvres", "mouth_move_up_down": "Hauteur de la bouche",
    "mouth_move_back_forward": "Bouche (avant / arrière)", "mouth_smile": "Sourire", "mouth_pout": "Moue",
    "mouth_odd": "Bouche de travers", "teeth_move_in_out": "Dents (avant / arrière)",
    "jaw_pivot_up_down": "Mâchoire (haut / bas)", "jaw_pivot_in_out": "Mâchoire (avant / arrière)", "jaw_chin_width": "Largeur du menton",
    "jaw_chin_in_out": "Menton (avant / arrière)", "jaw_rotate": "Rotation de la mâchoire", "jaw_jowl": "Bajoues",
    "cheek_front_in": "Joues (devant)", "cheek_top_in": "Pommettes", "cheek_side_in": "Joues (côtés)",
    "ear_bottom_up": "Bas des oreilles", "ear_top_up": "Haut des oreilles", "ear_rotate": "Rotation des oreilles",
    "brow_forward": "Avancée du front", "brow_height": "Hauteur du front",
    "eyebrow_arch": "Arc des sourcils", "eyebrow_inner": "Sourcils (intérieur)", "eyebrow_outer": "Sourcils (extérieur)",
    "head_width": "Largeur de la tête", "head_length": "Longueur de la tête", "head_height": "Hauteur de la tête"}


def curseurs():
    """Les 43 curseurs du modelage avance, dans l'ordre du .ini (celui de info.sm) : (groupe, nom, image, sorte)."""
    texte = open(INI, encoding="latin1").read()
    return [(g, n, int(i), int(k)) for g, n, i, k in re.findall(r"\[(\w+)\]\s*\[(\w+)\]\s*\[(\d+)\]\[(\d+)\]", texte)]


_RIG = {}


def rig(entries):
    """Squelette et poses du StarMaker : repos de chaque os (matrice monde), inverse du repos, poids et os des 996
    sommets, et pour chaque image de mannequin_sm.anm la pose locale de chaque os (quaternion, position)."""
    if "rig" in _RIG:
        return _RIG["rig"]
    d = msh.read("sm_generic.msh", entries)
    q, binds = d.find(b"root\0"), []
    while q + 84 <= len(d) and len(binds) < 108 and re.fullmatch(rb"[A-Za-z_][A-Za-z0-9_]*", d[q:q + 32].split(b"\0")[0]):
        v = np.array(struct.unpack_from("<12f", d, q + 36), dtype=np.float64).reshape(4, 3)
        m = np.eye(4)
        m[:3, :3], m[:3, 3] = v[:3].T, v[3]
        binds.append(m)
        q += 84
    skin = [np.frombuffer(d, dtype=np.dtype([("w", "<f4", 4), ("b", "u1", 4)]), count=len(b["raw"]), offset=b["end"]) for b in msh.batches(d)]
    weights = np.concatenate([s["w"] for s in skin]).astype(np.float64)
    bones = np.concatenate([s["b"] for s in skin]).astype(int)
    anim = parse_anm(msh.read("mannequin_sm.anm", entries), 0)
    frames = anim["images"] if isinstance(anim["images"], int) else len(anim["angles"][0])
    quats = np.zeros((frames, 108, 4))
    pos = np.zeros((frames, 108, 3))
    for i in range(108):
        track = anim["positions"][i]
        for f in range(frames):
            quats[f, i] = acteurs.quat_of(acteurs.euler(np.array(anim["angles"][i][f])))
            pos[f, i] = np.array(track[f]) if track is not None else np.array(anim["offsets"][i])
    _RIG["rig"] = {"binds": np.array(binds), "inv": np.linalg.inv(np.array(binds)), "poids": weights, "os": bones,
                   "quats": quats, "pos": pos}
    return _RIG["rig"]


def poses(valeurs, entries):
    """Matrices de deformation des 108 os (pose monde x inverse du repos) pour les valeurs des 43 curseurs."""
    r = rig(entries)
    q0, p0 = r["quats"][0].copy(), r["pos"][0].copy()
    dq, dp = np.zeros_like(q0), np.zeros_like(p0)
    for (groupe, nom, image, sorte), v in zip(curseurs(), valeurs):
        v = float(v)
        if abs(v - 0.5) < 1e-6:
            continue
        f, w = (image, (0.5 - v) * 2) if v < 0.5 else (image + 2, (v - 0.5) * 2)
        q1 = r["quats"][f].copy()
        q1[(q1 * q0).sum(1) < 0] *= -1
        dq += (q1 - q0) * w
        dp += (r["pos"][f] - p0) * w
    q = q0 + dq
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    local = np.zeros((108, 4, 4))
    for i in range(108):
        local[i] = np.eye(4)
        local[i, :3, :3] = acteurs.matrix_of(q[i])
        local[i, :3, 3] = p0[i] + dp[i]
    world = local.copy()
    world[1:] = local[0] @ local[1:]
    return world @ r["inv"]


def blocs_hd(d):
    return np.frombuffer(d, "<f4", NB_SOMMETS * 18, 0x94).reshape(3, NB_SOMMETS, 6).astype(np.float64)


def _texte(d, debut, n=32):
    return d[debut:debut + n].split(b"\0")[0].decode("latin1")


def tete(reglages, entries):
    """Les 3 blocs de star.hd (visage, ecart gros, ecart age ; position puis normale par sommet) d'apres les reglages."""
    a = blocs_hd(msh.read(reglages["tete_a"], entries))
    b = blocs_hd(msh.read(reglages["tete_b"], entries)) if reglages.get("tete_b") else a
    m = float(reglages.get("forme", 0.5)) if reglages.get("tete_b") else 0.0
    base = a * (1 - m) + b * m
    for k in range(3):
        base[k, :, 3:] /= np.linalg.norm(base[k, :, 3:], axis=1, keepdims=True) + 1e-12
    r = rig(entries)
    mv = (poses(reglages["curseurs"], entries)[r["os"]] * r["poids"][:, :, None, None]).sum(1)
    rot, dep = mv[:, :3, :3], mv[:, :3, 3]
    out = np.zeros_like(base)
    out[0, :, :3] = np.einsum("vij,vj->vi", rot, base[0, :, :3]) + dep
    for k in (1, 2):
        # Etat gros ou age rendu puis relu : l'ecart au visage = la partie lineaire appliquee a l'ecart.
        out[k, :, :3] = np.einsum("vij,vj->vi", rot, base[k, :, :3])
    for k in range(3):
        n = np.einsum("vij,vj->vi", rot, base[k, :, 3:])
        out[k, :, 3:] = n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)
    return out.astype(np.float32)


def defaut(genre="m"):
    """Reglages d'une nouvelle star, comme le StarMaker (tete Joe / Jane, curseurs au neutre, fusions a 0,5)."""
    return {"nom": "", "genre": genre, "tete_a": TETES_DEFAUT[genre], "tete_b": "", "forme": 0.5, "peau": 0.5,
            "age": 0.0, "minceur": 1.0, "poitrine": 0.0, "coiffure": COUPES_DEFAUT[genre],
            "yeux": 1, "couleur_cheveux": 0, "sourcils": 1, "maquillage": 0, "couleur_fard": 1, "pilosite": 0, "levres": 0,
            "curseurs": [0.5] * len(curseurs()), "dossier": None, "identifiant": None, "attributs": None, "reste": 0.0}


def lire(nom):
    """Reglages d'une star existante ("ud_<dossier>"), y compris celles du vrai StarMaker."""
    dossier = os.path.join(stars.DOSSIER, nom[3:])
    sm = open(os.path.join(dossier, "info.sm"), "rb").read()
    hd = open(os.path.join(dossier, "star.hd"), "rb").read(0x94)
    if struct.unpack_from("<I", sm, 0)[0] != 2:
        raise ValueError("info.sm : version inconnue")
    n = len(curseurs())
    valeurs = list(struct.unpack_from("<44f", sm, 0xD0))
    out = {"nom": sm[0x180:].decode("utf-16-le", "replace").split("\0")[0], "genre": "m" if struct.unpack_from("<I", sm, 0xC)[0] == 1 else "f",
           "tete_a": _texte(sm, 0x48).lower(), "tete_b": _texte(sm, 0x68).lower(), "coiffure": _texte(sm, 0x88).lower(),
           "forme": struct.unpack_from("<f", sm, 0xA8)[0], "peau": struct.unpack_from("<f", sm, 0xAC)[0],
           "age": struct.unpack_from("<f", sm, 0xB4)[0], "minceur": struct.unpack_from("<f", sm, 0x14)[0],
           "poitrine": struct.unpack_from("<f", sm, 0x10)[0], "curseurs": valeurs[:n], "reste": valeurs[n] if n < 44 else 0.0,
           "dossier": nom[3:], "identifiant": struct.unpack_from("<I", sm, 8)[0], "attributs": sm[0x18:0x48].hex()}
    for cle, o in CHOIX.items():
        out[cle] = struct.unpack_from("<I", sm, o)[0]
    # Tetes de depart : celles de star.hd si info.sm n'en dit rien.
    out["tete_a"] = out["tete_a"] or _texte(hd, 0x4C).lower()
    out["tete_b"] = out["tete_b"] or _texte(hd, 0x6C).lower()
    return out


def entete_hd(reglages, entries):
    """En-tete de star.hd (0x94 octets)."""
    a = msh.read(reglages["tete_a"], entries)
    b = msh.read(reglages["tete_b"], entries) if reglages.get("tete_b") else None
    p = float(reglages.get("peau", 0.5))
    h = bytearray(0x94)
    h[0], h[1] = 4, 1
    # Valeurs tronquees comme le StarMaker (0,5 -> 32767 ; couleurs a l'entier inferieur), verifie sur ses stars.
    struct.pack_into("<H", h, 2, int(max(0.0, min(1.0, p)) * 65535))
    for o in (4, 8):
        ca = np.array(list(a[o:o + 4]), dtype=np.float64)
        cb = np.array(list(b[o:o + 4]), dtype=np.float64) if b is not None else ca
        h[o:o + 4] = bytes(int(x + 1e-6) for x in ca * (1 - p) + cb * p)
    h[0xC:0x2C] = a[0xC:0x2C]
    if b is not None:
        h[0x2C:0x4C] = b[0xC:0x2C]
    nom_a, nom_b = reglages["tete_a"].encode("latin1"), (reglages.get("tete_b") or "").encode("latin1")
    h[0x4C:0x4C + len(nom_a)] = nom_a
    h[0x6C:0x6C + len(nom_b)] = nom_b
    struct.pack_into("<f", h, 0x8C, float(reglages.get("forme", 0.5)))
    return bytes(h)


def info_sm(reglages):
    """Contenu de info.sm."""
    nom = (reglages.get("nom") or "").encode("utf-16-le") + b"\0\0"
    d = bytearray(0x180 + len(nom))
    struct.pack_into("<III", d, 0, 2, len(d), reglages.get("identifiant") or random.getrandbits(32))
    struct.pack_into("<Iff", d, 0xC, 1 if reglages.get("genre") == "m" else 0, float(reglages.get("poitrine", 0.0)), float(reglages.get("minceur", 1.0)))
    if reglages.get("attributs"):
        d[0x18:0x48] = bytes.fromhex(reglages["attributs"])[:0x30].ljust(0x30, b"\0")
    for o, cle in ((0x48, "tete_a"), (0x68, "tete_b"), (0x88, "coiffure")):
        t = (reglages.get(cle) or "").encode("latin1")[:31]
        d[o:o + len(t)] = t
    struct.pack_into("<ff", d, 0xA8, float(reglages.get("forme", 0.5)), float(reglages.get("peau", 0.5)))
    for cle, o in CHOIX.items():
        struct.pack_into("<I", d, o, int(reglages.get(cle) or 0))
    struct.pack_into("<f", d, 0xB4, float(reglages.get("age", 0.0)))
    valeurs = list(reglages["curseurs"])[:44] + [float(reglages.get("reste", 0.0))]
    valeurs += [0.5] * (44 - len(valeurs))
    struct.pack_into("<44f", d, 0xD0, *valeurs[:44])
    d[0x180:] = nom
    return bytes(d)


def _dxt1(image):
    """Compression DXT1 simple (128 x 128) : par bloc de 4 x 4, les deux couleurs extremes le long de l'axe principal."""
    px = np.asarray(image.convert("RGB").resize((128, 128)), dtype=np.float64)
    out = bytearray()
    for by in range(0, 128, 4):
        for bx in range(0, 128, 4):
            blk = px[by:by + 4, bx:bx + 4].reshape(16, 3)
            moy = blk.mean(0)
            axe = np.linalg.svd(blk - moy)[2][0] if np.ptp(blk, axis=0).max() > 0 else np.array([1.0, 0, 0])
            t = (blk - moy) @ axe
            c0, c1 = moy + axe * t.max(), moy + axe * t.min()
            enc = lambda c: (int(np.clip(c[0], 0, 255)) >> 3 << 11) | (int(np.clip(c[1], 0, 255)) >> 2 << 5) | (int(np.clip(c[2], 0, 255)) >> 3)
            e0, e1 = enc(c0), enc(c1)
            if e0 < e1:
                e0, e1, c0, c1 = e1, e0, c1, c0
            if e0 == e1:
                out += struct.pack("<HHI", e0, e1, 0)
                continue
            dec = lambda e: np.array([(e >> 11 & 31) * 255 / 31, (e >> 5 & 63) * 255 / 63, (e & 31) * 255 / 31])
            pal = [dec(e0), dec(e1)]
            pal += [(2 * pal[0] + pal[1]) / 3, (pal[0] + 2 * pal[1]) / 3]
            idx = np.argmin(((blk[:, None] - np.array(pal)[None]) ** 2).sum(2), axis=1)
            out += struct.pack("<HHI", e0, e1, sum(int(i) << (2 * k) for k, i in enumerate(idx)))
    return bytes(out)


def vignette(image, entries):
    """thumb.dds d'une image (PIL) : en-tete de Data\\Textures\\BluePrint\\thumb_hair.dds + DXT1 128 x 128 (StarMaker)."""
    modele = os.path.join(jeu.DATA, "Textures", "BluePrint", "thumb_hair.dds")
    entete = open(modele, "rb").read(0x80) if os.path.isfile(modele) else msh.read("thumb_hair.dds", entries)[:0x80]
    return entete + _dxt1(image)


def ecrire(reglages, entries, image=None, racine=None, vignette_auto=True):
    """Enregistre la star (nouveau dossier date si elle n'en a pas, sinon le sien : son nom ud_ ne change pas et les
    films qui l'utilisent prennent son nouveau visage). image : vignette (PIL) ; sans image, celle d'avant est gardee,
    sinon celle de la tete de depart. racine : autre dossier que celui du StarMaker (brouillon de l'atelier, sans
    vignette : vignette_auto=False). Renvoie le nom "ud_<dossier>"."""
    racine = racine or stars.DOSSIER
    if not reglages.get("dossier"):
        while True:
            dossier = datetime.datetime.now().strftime("%Y_%m_%d_%H_%M_%S")
            if not os.path.exists(os.path.join(racine, dossier)):
                break
            import time
            time.sleep(1)
        reglages = {**reglages, "dossier": dossier}
    chemin = os.path.join(racine, reglages["dossier"])
    os.makedirs(chemin, exist_ok=True)
    blocs = tete(reglages, entries)
    with open(os.path.join(chemin, "star.hd"), "wb") as f:
        f.write(entete_hd(reglages, entries) + blocs.astype("<f4").tobytes())
    with open(os.path.join(chemin, "info.sm"), "wb") as f:
        f.write(info_sm(reglages))
    vign = os.path.join(chemin, "thumb.dds")
    if image is not None:
        open(vign, "wb").write(vignette(image, entries))
    elif vignette_auto and not os.path.isfile(vign):
        source = "head_" + reglages["tete_a"][5:-3] + "_h.dds"
        try:
            img = acteurs.dds_image(source if source in entries else reglages["tete_a"][:-3] + ".dds", entries)
        except Exception:
            img = Image.new("RGB", (128, 128), (60, 60, 60))
        open(vign, "wb").write(vignette(img, entries))
    return "ud_" + reglages["dossier"]


def modeles_vue(reglages, nom, entries):
    """Noms des modeles a dessiner pour la star "nom" (brouillon) dans la page du StarMaker, comme la vue 3D de
    l'atelier (acteurs.actor_view) : tete (sans corps a souder : le StarMaker ne montre qu'un bouchon noir sous le cou),
    coiffure ajustee a la tete, bouchon cos_<sexe>_starmaker_neck.msh ; et les parts d'age et de poids du jeu (le
    StarMaker montre l'age et le poids sur la tete : sommet = visage + gros x poids + age x age)."""
    years = 18.0 + 47.0 * float(reglages.get("age", 0.0))
    weight = 60.0 + 20.0 * (1.0 - float(reglages.get("minceur", 1.0)))
    genre = reglages.get("genre", "m")
    view = acteurs.actor_view({"tete": nom, "costume": f"{genre}_none.cos"}, (0, 0, 0, 0), entries, (years, weight, float(reglages.get("poitrine", 0.0))))
    head = view["modeles"][1].split("|")
    if len(head) > 3:
        head[3] = ""
    hair = next((m for m in view["modeles"][2:] if m.startswith("hair_")), None)
    return {"modele_tete": "|".join(head), "modele_coiffure": hair, "buste": f"cos_{genre}_starmaker_neck.msh|objet",
            "age_part": acteurs.aging(years), "poids_part": acteurs.weight(weight), "age_ans": round(years), "poids_kg": round(weight)}
