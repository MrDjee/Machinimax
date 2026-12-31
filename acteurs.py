"""Acteurs pour la vue 3D : point de depart lu dans le .flm de la scene, modeles de corps et de tete.

.flm : marque de depart d'un acteur = bloc (6, 80, ...) avec 255 a +60 et x, y, z, cap a +64.
Chemin = bloc (2, 132, id, drapeau) avec 4 points de controle xyz a +60 ; drapeau 1 : entree de l'acteur sur le plateau.
.hd : 996 sommets (x, y, z, normale) a 0x94, dans l'ordre de generic_head.msh.
"""
import collections, io, math, os, re, struct, sys
import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import msh
import stars
from anm import extras as anm_extras, parse as parse_anm

# Sans coiffure choisie, le jeu prend la premiere de chaque genre.
DEFAULT_HAIR = {"m": "hair_20s_m3.msh", "f": "hair_20s_f1.msh"}


def is_head(name):
    """Tete du jeu (.hd) ou star du StarMaker ("ud_<dossier>", stars.py)."""
    return str(name).endswith(".hd") or stars.est_star(name)


def base_head(name, entries=None):
    """Tete du jeu qui donne le genre, l'origine, les expressions et la peau du corps : elle-meme, ou pour une star
    la tete dont elle est partie dans le StarMaker (star.hd +0x4C)."""
    return stars.tete_de_base(name, entries) if stars.est_star(name) else name


# Couleur des cheveux (couche 8 du costume) -> suffixe des textures de coupe et de barbe : table du jeu a 0xE68C00
# (FUN_00a176d0) : 0 la texture de base (chatain), 1 blond, 2 noir, 3 roux, 4 brun fonce, 5 blond platine.
HAIR_COLORS = {0: "", 1: "_bd", 2: "_bk", 3: "_rd", 4: "_db", 5: "_px"}
COLOR_SUFFIXES = ("_bd", "_bk", "_rd", "_db", "_px")


def grey_of(texture, entries):
    """Texture grise (_gy) d'une coupe ou d'une barbe, quelle que soit sa couleur ; None sans variante grise."""
    stem = texture[:-4]
    for s in COLOR_SUFFIXES:
        if stem.endswith(s):
            stem = stem[:-len(s)]
            break
    return stem + "_gy.dds" if stem + "_gy.dds" in entries else None


def greyed(image, texture, part, entries):
    """Comme le jeu (FUN_00a176d0, FUN_00a17300) : la texture grise _gy posee sur la couleur, a l'opacite de la part
    d'age ; la transparence reste celle de la couleur."""
    grey = grey_of(texture, entries) if part > 0 else None
    if not grey:
        return image
    rgba = np.asarray(image.convert("RGBA"), dtype=np.float32)
    g = np.asarray(dds_image(grey, entries).resize(image.size), dtype=np.float32)
    rgba[..., :3] = rgba[..., :3] * (1 - part) + g[..., :3] * part
    return Image.fromarray(rgba.round().astype(np.uint8), "RGBA")


def aged_eyes_png(name, entries):
    """Texture "eyes.dds|old<part>.png" : la planche des yeux fondue vers eyesold.dds (meme disposition, vieillie)."""
    part = float(name[:-4].partition("|old")[2])
    young = dds_image("eyes.dds", entries)
    old = dds_image("eyesold.dds", entries).resize(young.size)
    rgba = np.asarray(young, dtype=np.float32)
    rgba[..., :3] = rgba[..., :3] * (1 - part) + np.asarray(old, dtype=np.float32)[..., :3] * part
    out = io.BytesIO()
    Image.fromarray(rgba.round().astype(np.uint8), "RGBA").save(out, "PNG")
    return out.getvalue()


def grey_png(name, entries):
    """Texture "<coupe>.dds|gy<part>.png" (hair_parts) : la coupe grisonnante, en PNG."""
    texture, _, part = name[:-4].partition("|gy")
    out = io.BytesIO()
    greyed(dds_image(texture, entries), texture, float(part), entries).save(out, "PNG")
    return out.getvalue()


def scene_layout(flm, entries):
    """Renvoie (departs [(x, y, z, cap en degres)], chemins [4 points]) ; les departs sont dans l'ordre des roles."""
    d = msh.read(flm, entries)
    marks, entrances, paths, stands = [], [], [], []
    for q in range(0, len(d) - 140, 4):
        kind, size, _, flag = struct.unpack_from("<4I", d, q)
        if size == 80 and kind == 6 and flag == 0 and struct.unpack_from("<I", d, q + 60)[0] == 255:
            mark = struct.unpack_from("<3f", d, q + 64)
            if any(mark):
                marks.append(mark)
        elif kind == 2 and size == 132 and flag in (1, 2):
            points = [struct.unpack_from("<3f", d, q + 60 + i * 12) for i in range(4)]
            if all(abs(v) < 500 for p in points for v in p):
                (entrances if flag == 1 else paths).append(points)
        elif kind == 1 and size == 84 and flag in (1, 2):
            x, y, z, h = struct.unpack_from("<4f", d, q + 16)
            if abs(x) < 500 and abs(y) < 500 and abs(z) < 50 and abs(h) < 7 and (x or y):
                stands.append((x, y, z, math.degrees(h)))
    starts = []
    if marks:
        for mark in marks:
            path = next((p for p in entrances if max(abs(a - b) for a, b in zip(p[0][:2], mark[:2])) < 0.05), None)
            starts.append(end_of(path) if path else (*mark, 0.0))
    else:
        seen = []
        for path in entrances:
            if not any(max(abs(a - b) for a, b in zip(path[0][:2], s[:2])) < 0.05 for s in seen):
                seen.append(path[0])
                starts.append(end_of(path))
    starts = [facing(start, stands) for start in starts]
    for stand in stands:
        if not any(math.hypot(stand[0] - s[0], stand[1] - s[1]) < 0.3 for s in starts):
            starts.append(stand)
    return starts, paths


def facing(start, stands):
    """Le cap de jeu est celui que la scene repete le plus souvent a cet endroit."""
    near = [round(s[3]) for s in stands if math.hypot(s[0] - start[0], s[1] - start[1]) < 0.1]
    return (*start[:3], collections.Counter(near).most_common(1)[0][0]) if near else start


def end_of(path):
    """Arrivee d'un chemin, cap donne par son dernier segment."""
    a, b = path[2], path[3]
    return (*b, math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])))


def costume_mesh(costume, entries):
    """Le .cos commence par 12 octets puis le nom du modele du corps."""
    d = msh.read(costume, entries)
    return d[12:d.index(b"\0", 12)].decode("latin1").lower()


def skeleton(d):
    """Os du .msh : blocs de 84 octets (nom sur 32, parent, 3 colonnes de rotation, position), en repere global."""
    q = d.find(b"root\0")
    bones = []
    while 0 <= q and q + 84 <= len(d) and len(bones) < 30:
        name = d[q:q + 32].split(b"\0")[0]
        if not re.fullmatch(rb"[A-Za-z_][A-Za-z0-9_]*", name):
            break
        values = np.array(struct.unpack_from("<12f", d, q + 36), dtype=np.float64).reshape(4, 3)
        matrix = np.eye(4)
        matrix[:3, :3] = values[:3].T
        matrix[:3, 3] = values[3]
        bones.append((name.decode(), struct.unpack_from("<i", d, q + 32)[0], matrix))
        q += 84
    return bones


# Squelettes partages (MoviesSE.exe, LU 2026-11-15) : le chargeur de .msh (FUN_009deb10) lit {somme de controle, nombre
# d'os} juste avant les os (FUN_00a76d40) et FUN_00a739a0 rend le squelette DEJA CREE de meme somme (compteur + 1) ; seul
# le premier modele charge cree le sien (FUN_00a73750, repos et inverses). Les 1195 modeles humains ont la somme
# 0x1e449a00 ; leurs repos ont deux formes : corps (979, cos_m_50s_2) et "tete" (205 : generic_head, coiffures, une
# trentaine de corps ; cou tourne de 11,4 deg, tete 1,8 cm en avant), que la vue concilie deja (HEAD_BONES, head_fix).
# Un modele dont le repos n'a AUCUNE des deux formes est donc deforme dans le jeu par le squelette partage : ici la forme
# la plus proche. cos_m_pilot_police (repos bras le long du corps, sommets en croix : dessine en croix dans la vue avant),
# f_20s_1 (pouce 10 deg), m_bunny, robots tz2/tz3, f_war_china_mod_3, f_war_ussr_1. L'ordre de chargement du jeu (quelle
# forme est creee en premier) n'est pas lu.
SHARED_SKELETONS = {0x1E449A00: ("cos_m_50s_2.msh", "generic_head.msh")}
_SHAPES = {}


def shared_skeleton(d, entries):
    """Squelette de repos qui deforme ce modele dans le jeu (voir SHARED_SKELETONS)."""
    bones = skeleton(d)
    q = d.find(b"root\0")
    refs = SHARED_SKELETONS.get(struct.unpack_from("<I", d, q - 8)[0]) if q >= 8 else None
    if not refs:
        return bones
    shapes = []
    for ref in refs:
        if ref not in _SHAPES:
            _SHAPES[ref] = skeleton(msh.read(ref, entries)) if ref in entries else []
        if len(_SHAPES[ref]) == len(bones):
            shapes.append(_SHAPES[ref])
    gaps = [max(np.abs(a[2] - b[2]).max() for a, b in zip(bones, s)) for s in shapes]
    if not gaps or min(gaps) < 1e-3:
        return bones
    return shapes[int(np.argmin(gaps))]


def add_skin(d, batch, part):
    """Apres les sommets, 20 octets par sommet : 4 poids, 4 numeros d'os. Sans cela, pas de champ "os" (l'appelant choisit).
    Regle du jeu (MoviesSE.exe, LU 2026-11-15, FUN_009deb10 vers 0x9dfd40) : la table n'existe que si le bit 0x1 du type
    du lot est mis (lot marque 0x10000, dessine avec peau par FUN_00a71a80) ; elle suit les 2es uv d'eclairage (bit 0x100,
    4 octets par sommet). Avant : lue sans ce bit (cravate acc_wes_tie_1_v00 de m_wes_11 etiree jusqu'au sol, 60 lots de
    pieces) et au mauvais endroit pour les lots 0x171 (anneau acc_f_ring_v04 : maintenant sur le doigt, os 17)."""
    # Lot d'un modele de mod (msh.ModMsh, modding phase 4) : os du squelette du jeu et poids deja calcules.
    if "peau" in batch:
        if batch["peau"] is not None:
            part["os"], part["poids"] = batch["peau"][0].ravel().tolist(), batch["peau"][1].ravel().round(4).tolist()
        return part
    count = len(batch["raw"])
    at = batch["end"] + (count * 4 if batch.get("kind", 0) & 0x100 else 0)
    if d.find(b"root\0") >= 0 and batch.get("kind", 1) & 1 and at + count * 20 <= len(d):
        table = np.frombuffer(d, dtype=np.dtype([("w", "<f4", 4), ("b", "u1", 4)]), count=count, offset=at)
        # Modele fait sur le squelette du visage (generic_facialskin.msh : 30 os du corps puis 35 fa_*, enfants de la tete ;
        # tete propre d'un costume de mod) : le corps emporte ces sommets avec la tete, et les 35 os du visage (os_visage) les
        # deforment comme la tete d'un acteur (vue3d.html, faceParts) ; le jeu anime ces os de l'acteur quel que soit le modele
        # (FUN_00983100, FUN_00a321d0). Son cou au repos n'est pas celui du corps : os 33 (FACE_NECK, head_bone, head_fix).
        os_ = table["b"]
        if d.find(b"fa_jaw\0") >= 0:
            if (((os_ > 29) | (os_ == 4)) & (table["w"] > 0)).any():
                part["os_visage"] = os_.ravel().tolist()
            os_ = np.where(os_ > 29, 29, os_)
        part["os"] = os_.ravel().tolist()
        part["poids"] = table["w"].ravel().round(4).tolist()
    return part


# La tete (generic_head.msh) et les coiffures ont leur propre squelette de repos, different de celui des corps pour
# deux os : le cou (4), tourne de 11,35 degres, et la tete (29), 1,7 cm plus en avant. Comme un moteur qui donne a chaque
# maillage ses os de repos, leurs sommets suivent ces os du corps corriges de l'ecart (os 30 et 31, head_fix) ; sinon le
# bas du cou pivote de travers et glisse sur le corps des que la tete bouge.
HEAD_BONES = {4: 30, 29: 31}
# Cou des modeles faits sur le squelette du visage (65 os, add_skin) : corrige lui aussi (os 32 : lots sans peau).
FACE_NECK = 33


def head_bone(part):
    bones = {**HEAD_BONES, 4: FACE_NECK} if part.get("os_visage") else HEAD_BONES
    part["os"] = [bones.get(b, b) for b in part["os"]]
    return part


def same_head_bone(d, entries):
    bones = skeleton(d)
    reference = skeleton(msh.read("generic_head.msh", entries))
    return len(bones) > 29 and np.abs(bones[29][2] - reference[29][2]).max() < 1e-3


# Distance (m) au bord du cou sur laquelle la tete reprend peu a peu ses propres poids ; sur le bord, ceux du corps.
WELD_SPAN = 0.04


# Prolongement du bord du cou sous le col (m) ; mis a 0 par weld_collar, qui pose le col sur le bord non prolonge.
NECK_OVERLAP = [0.0]


def border_segments(parts):
    """Vrais bords ouverts de toutes les parties (indices globaux) et toutes les positions. Les sommets doubles des
    coutures de texture (meme position) sont confondus : sinon ces coutures passent pour des bords et seraient
    deplacees, ce qui ouvre une fente dans le corps lui-meme."""
    triangles, offset, positions = [], 0, []
    for p in parts:
        pos = np.array(p["positions"], dtype=np.float64).reshape(-1, 3)
        triangles.append(np.array(p["indices"]).reshape(-1, 3) + offset)
        positions.append(pos)
        offset += len(pos)
    positions, tri = np.concatenate(positions), np.concatenate(triangles)
    _, canon = np.unique(np.round(positions, 4), axis=0, return_inverse=True)
    canon = canon.ravel()
    count = collections.Counter(tuple(sorted((canon[a], canon[b]))) for t3 in tri.tolist() for a, b in ((t3[0], t3[1]), (t3[1], t3[2]), (t3[2], t3[0])))
    segments = {}
    for t3 in tri.tolist():
        for a, b in ((t3[0], t3[1]), (t3[1], t3[2]), (t3[2], t3[0])):
            key = tuple(sorted((canon[a], canon[b])))
            if count[key] == 1 and canon[a] != canon[b]:
                segments[key] = (a, b)
    return np.array(list(segments.values())).reshape(-1, 2), positions


def closest_on_segments(points, a, b):
    """Point le plus proche de chaque point sur un ensemble de segments [a, b]."""
    ab = b - a
    s = np.clip(np.einsum("nsk,sk->ns", points[:, None] - a[None], ab) / np.maximum((ab * ab).sum(axis=1), 1e-12), 0, 1)
    q = a[None] + s[..., None] * ab[None]
    best = np.linalg.norm(q - points[:, None], axis=2).argmin(axis=1)
    rows = np.arange(len(points))
    return q[rows, best], best, s[rows, best]


def weld_collar(parts, head, body, entries, value=60.0):
    """Pendant de weld_neck cote corps : les sommets du col qui ne tombent pas sur le bord du cou de la tete (le col du
    maillot cos_m_90s_swm_1 deborde jusqu'a 2,6 cm derriere la nuque, entre deux sommets de la tete) sont poses sur la
    ligne de ce bord. Les deux bords deviennent la meme ligne, sans fente. Modifie parts."""
    saved, NECK_OVERLAP[0] = NECK_OVERLAP[0], 0.0
    try:
        # Le bord du cou NON soude (sans corps) : weld_neck soudera ensuite la tete sur ce col ajuste.
        # Au poids de l'acteur : le cou grossit avec le visage (bloc 1 du .hd), le col avec le corps (morph_parts).
        face = [p for p in head_parts(f"{head}|30/{round(value)}", entries) if p["materiau"].endswith(".png")][0]
    except (IndexError, KeyError, ValueError):
        return parts
    finally:
        NECK_OVERLAP[0] = saved
    hv = np.array(face["positions"], dtype=np.float64).reshape(-1, 3)
    huv = np.array(face["uvs"]).reshape(-1, 2)
    tri = np.array(face["indices"]).reshape(-1, 3)
    count = collections.Counter(tuple(sorted(e)) for t3 in tri.tolist() for e in ((t3[0], t3[1]), (t3[1], t3[2]), (t3[2], t3[0])))
    hseg = np.array([e for e, n in count.items() if n == 1 and huv[e[0], 1] > 0.98 and huv[e[1], 1] > 0.98])
    if not len(hseg):
        return parts
    segments, positions = border_segments(parts)
    edge = hv[huv[:, 1] > 0.98]
    collar = np.unique(segments.ravel()) if len(segments) else np.array([], dtype=int)
    collar = collar[np.linalg.norm(positions[collar][:, None] - edge[None], axis=2).min(axis=1) < 0.03]
    if not len(collar):
        return parts
    target, _, _ = closest_on_segments(positions[collar], hv[hseg[:, 0]], hv[hseg[:, 1]])
    # Avec leurs doubles (meme position, autre couture de texture) : ils doivent bouger ensemble.
    move = {}
    for c, q in zip(collar.tolist(), target):
        for twin in np.nonzero(np.linalg.norm(positions - positions[c], axis=1) < 1e-4)[0].tolist():
            move[twin] = q
    # Les sommets voisins du col suivent en s'attenuant sur WELD_SPAN, comme ceux du cou dans weld_neck : un col deplace
    # seul ferait une marche dans le torse (le bord du cou d'une star du StarMaker est a 3,8 mm du col, ses curseurs
    # deplacent toute la tete ; 0,4 mm avec les tetes du jeu).
    moved = np.array(sorted(move), dtype=int)
    shift = np.array([move[i] for i in moved]) - positions[moved]
    gap = np.linalg.norm(positions[:, None] - positions[moved][None], axis=2)
    nearest = gap.argmin(axis=1)
    fade = np.clip(1 - gap[np.arange(len(positions)), nearest] / WELD_SPAN, 0, 1)
    offset = 0
    for p in parts:
        pos = np.array(p["positions"], dtype=np.float64).reshape(-1, 3)
        for i in range(len(pos)):
            if offset + i in move:
                pos[i] = move[offset + i]
            elif fade[offset + i] > 0:
                pos[i] = pos[i] + shift[nearest[offset + i]] * fade[offset + i]
        p["positions"] = pos.ravel().round(5).tolist()
        offset += len(pos)
    return parts


# Normales de la jonction cou / corps (choix PROPRE A LA VUE, 2026-11-16, demande de l'utilisateur : « trouve une solution
# qui ne soit pas dans le jeu » pour cette jonction). Les textures des deux cotes se raccordent (verifie sans eclairage) ; la
# marque venait des normales : bas du cou de la tete tourne vers le bas (plus sombre), cou du corps tourne vers l'avant
# (plus clair), d'ou une ligne a mi-cou (star actrice_test en f_70s_3, bar). Pres du bord du cou, des deux cotes, les
# normales tendent vers la direction horizontale du cou (perpendiculaire a son axe vertical, centre = milieu du bord du
# cou de la tete), pleinement au bord, plus du tout a NECK_NORMAL_SPAN : la tete (weld_neck) et le corps (neck_normals, sur
# la peau du masque du jeu skin_blend_body_<n>) ont la meme normale de part et d'autre de la couture.
NECK_NORMAL_SPAN = 0.06


def neck_radial(positions, axis):
    """Normale horizontale du cou en chaque point (depuis l'axe vertical passant par axis, x y)."""
    out = np.zeros_like(positions)
    out[:, :2] = positions[:, :2] - np.asarray(axis)[None, :2]
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-6)


def neck_normals(parts, head, costume, entries, value=60.0):
    """Normales de la peau du cou du corps tournees vers l'horizontale du cou pres de son bord (voir NECK_NORMAL_SPAN).
    Modifie parts."""
    try:
        if msh.read(costume, entries)[7] & 1:
            return parts
        mask = dds_image(f"skin_blend_body_{msh.read(costume, entries)[9]}.dds", entries).getchannel("A")
        face = [p for p in head_parts(f"{head}|30/{round(value)}", entries) if p["materiau"].endswith(".png")][0]
    except (IndexError, KeyError, ValueError, OSError):
        return parts
    alpha = np.asarray(mask, dtype=np.float32) / 255
    hv = np.array(face["positions"], dtype=np.float64).reshape(-1, 3)
    edge = hv[np.array(face["uvs"]).reshape(-1, 2)[:, 1] > 0.98]
    if not len(edge):
        return parts
    axis = edge[:, :2].mean(axis=0)
    h, w = alpha.shape
    for p in parts:
        if "normales" not in p or "uvs" not in p:
            continue
        pos = np.array(p["positions"], dtype=np.float64).reshape(-1, 3)
        nor = np.array(p["normales"], dtype=np.float64).reshape(-1, 3)
        uv = np.array(p["uvs"], dtype=np.float64).reshape(-1, 2)
        skin = alpha[np.clip((uv[:, 1] % 1) * h, 0, h - 1).astype(int), np.clip((uv[:, 0] % 1) * w, 0, w - 1).astype(int)]
        near = np.where(skin > 0.01)[0]
        if not len(near):
            continue
        t = np.clip(1 - np.linalg.norm(pos[near][:, None] - edge[None], axis=2).min(axis=1) / NECK_NORMAL_SPAN, 0, 1) * skin[near]
        mixed = nor[near] * (1 - t[:, None]) + neck_radial(pos[near], axis) * t[:, None]
        nor[near] = mixed / np.maximum(np.linalg.norm(mixed, axis=1, keepdims=True), 1e-6)
        p["normales"] = nor.ravel().round(3).tolist()
    return parts


def collar_skirt(parts, head, entries, value=60.0, depth=0.008):
    """Pendant de neck_skirt cote corps (choix de la vue, 2026-12-11) : une bande qui prolonge le bord du col (bords ouverts
    du corps a moins de 3 cm du bord du cou de la tete) au-dela de lui, vers l'interieur du cou, cachee sous la tete. La jupe
    de la tete ne bouche que les fentes vues depuis le cote du corps (ses rayons tombent sur elle) ; vus depuis le cote de
    la tete (camera au-dessus, actrice lady7 en f_90s_17 du bar), les rayons passent sous le corps et voyaient le decor :
    celle-ci les arrete. Matiere, poids et normales du bord du col ; deux faces. Modifie parts."""
    try:
        face = [p for p in head_parts(f"{head}|30/{round(value)}", entries) if p["materiau"].endswith(".png")][0]
    except (IndexError, KeyError, ValueError, OSError):
        return parts
    hv = np.array(face["positions"], dtype=np.float64).reshape(-1, 3)
    edge = hv[np.array(face["uvs"]).reshape(-1, 2)[:, 1] > 0.98]
    if not len(edge):
        return parts
    axis = edge[:, :2].mean(axis=0)
    segments, positions = border_segments(parts)
    if not len(segments):
        return parts
    near = np.linalg.norm(positions[segments].mean(axis=1)[:, None] - edge[None], axis=2).min(axis=1) < 0.03
    segments = segments[near]
    if not len(segments):
        return parts
    border = {tuple(np.round(positions[i], 4)) for i in np.unique(segments.ravel()).tolist()}
    sizes = {"uvs": 2, "normales": 3, "os": 4, "poids": 4}
    offset = 0
    for p in parts:
        count = len(p["positions"]) // 3
        mine = segments[(segments[:, 0] >= offset) & (segments[:, 0] < offset + count)] - offset
        if len(mine) and all(k in p for k in sizes):
            pos = np.array(p["positions"], dtype=np.float64).reshape(-1, 3)
            tri = np.array(p["indices"]).reshape(-1, 3)
            new, added, rim = {}, [], sorted(set(mine.ravel().tolist()))
            for i in rim:
                inward = np.append(axis - pos[i, :2], 0.0)
                inward /= max(np.linalg.norm(inward), 1e-6)
                # Prolongement du corps au-dela du bord du col (depuis ses voisins hors du bord), vers l'interieur du cou.
                ring = [j for j in np.unique(tri[(tri == i).any(axis=1)].ravel()).tolist() if tuple(np.round(pos[j], 4)) not in border]
                away = pos[i] - pos[ring].mean(axis=0) if ring else np.array([0, 0, 1.0])
                # Jamais vers l'exterieur du cou (cols montants evases : f_war_ger_1, m_hor_doctor) : elle doit rester sous la tete.
                away -= inward * min(0.0, float(away @ inward))
                away /= max(np.linalg.norm(away), 1e-6)
                out = away * 0.7 + inward * 0.7
                new[i] = count + len(added)
                added.append(pos[i] + out / max(np.linalg.norm(out), 1e-6) * depth)
            p["positions"] = np.vstack([pos, np.array(added)]).ravel().round(5).tolist()
            for key, n in sizes.items():
                arr = np.array(p[key]).reshape(-1, n)
                arr = np.vstack([arr, arr[rim]])
                p[key] = arr.ravel().tolist() if key == "os" else arr.ravel().round(4).tolist()
            extra = []
            for i, j in mine.tolist():
                extra += [i, j, new[j], i, new[j], new[i], j, i, new[i], j, new[i], new[j]]
            p["indices"] = tri.ravel().tolist() + extra
        offset += count
    return parts


def neck_skirt(part, depth=0.008):
    """Jupe sous le bord du cou : une bande de triangles qui part du bord vers l'interieur du torse, de la peau et avec
    les poids du bord. Elle reste cachee sous le corps et ne se voit qu'a travers les fissures d'un pixel qui restent
    entre deux maillages aux sommets differents (bord du cou et col du maillot) : elle les bouche avec la peau."""
    positions = np.array(part["positions"], dtype=np.float64).reshape(-1, 3)
    uv = np.array(part["uvs"]).reshape(-1, 2)
    tri = np.array(part["indices"]).reshape(-1, 3)
    count = collections.Counter(tuple(sorted(e)) for t3 in tri.tolist() for e in ((t3[0], t3[1]), (t3[1], t3[2]), (t3[2], t3[0])))
    segments = [e for e, n in count.items() if n == 1 and uv[e[0], 1] > 0.98 and uv[e[1], 1] > 0.98]
    edge = sorted({i for e in segments for i in e})
    if not edge:
        return part
    axis = positions[edge, :2].mean(axis=0)
    on_edge = np.zeros(len(positions), bool)
    on_edge[edge] = True
    base, new, added = len(positions), {}, []
    for i in edge:
        inward = np.append(axis - positions[i, :2], 0.0)
        inward /= max(np.linalg.norm(inward), 1e-6)
        # Prolongement de la surface du cou au-dela de son bord (depuis ses voisins hors du bord), perpendiculaire au bord :
        # la jupe part vers le bas sous la gorge et sur le cote la ou le bord descend. Avant (2026-12-11) : toujours vers le
        # bas ; le long d'un bord vertical (cote du cou de f_90s_17) elle restait dans la ligne du bord et ne bouchait rien.
        ring = np.unique(tri[(tri == i).any(axis=1)].ravel())
        ring = ring[~on_edge[ring]]
        away = positions[i] - positions[ring].mean(axis=0) if len(ring) else np.array([0, 0, -1.0])
        # Jamais vers l'exterieur du cou : la jupe doit rester sous l'autre maillage.
        away -= inward * min(0.0, float(away @ inward))
        away /= max(np.linalg.norm(away), 1e-6)
        out = away * 0.7 + inward * 0.7
        new[i] = base + len(added)
        added.append(positions[i] + out / max(np.linalg.norm(out), 1e-6) * depth)
    positions = np.vstack([positions, np.array(added)])
    keys = ("uvs", "normales", "os", "poids")
    sizes = {"uvs": 2, "normales": 3, "os": 4, "poids": 4}
    for key in keys:
        if key in part:
            arr = np.array(part[key]).reshape(-1, sizes[key])
            part[key] = np.vstack([arr, arr[edge]]).ravel().tolist() if key in ("os",) else np.vstack([arr, arr[edge]]).ravel().round(4).tolist()
    # Les deux faces : le sens des aretes du bord (indices tries) ne dit pas de quel cote est l'exterieur, et la vue cache
    # les faces arriere des acteurs (drawActor, depuis le 2026-11-16) : une jupe a une seule face disparaissait sur environ
    # la moitie du bord, et vue d'en haut (elle part vers le bas et l'interieur) elle se presentait de dos -> fentes ou l'on
    # voyait le decor (2026-12-11, actrice lady7 en f_90s_17, Critical Talk du bar). Choix de la vue.
    extra = []
    for i, j in segments:
        extra += [i, j, new[j], i, new[j], new[i]]
        extra += [j, i, new[i], j, new[i], new[j]]
    part["positions"] = positions.ravel().round(5).tolist()
    part["indices"] = tri.ravel().tolist() + extra
    return part


def weld_neck(part, body, entries, head=None, field="30"):
    """Soude le bas du cou au col du corps. Chaque sommet du bord du cou (bas de la texture, v = 1) est pose sur le bord
    du col (aretes d'un seul triangle du corps), au point le plus proche, et prend les poids et la normale du corps en ce
    point (interpoles entre les deux sommets du col) : les deux bords sont la meme ligne et bougent ensemble. Les sommets
    voisins (WELD_SPAN) reprennent peu a peu leur place, leurs poids et leur normale.
    Avant : chaque sommet allait au sommet du corps le plus proche, parfois hors du col ; deux sommets de la tete
    pouvaient tomber sur le meme et laisser des fentes en triangle."""
    positions = np.array(part["positions"], dtype=np.float64).reshape(-1, 3)
    edge_index = np.nonzero(np.array(part["uvs"]).reshape(-1, 2)[:, 1] > 0.98)[0]
    if not len(edge_index):
        return part
    edge = positions[edge_index]
    t = np.clip(1 - np.linalg.norm(positions[:, None] - edge[None], axis=2).min(axis=1) / WELD_SPAN, 0, 1)
    sel = np.nonzero(t > 0)[0]
    # Le corps tel que la vue le dessine : deforme selon le poids et la poitrine de l'acteur (morph_suffix).
    parts = body_parts(body, entries, morph_suffix(field))
    # Le col tel que la vue le dessine : deja pose sur le bord du cou de cette tete (weld_collar). Souder la tete sur le
    # col d'origine laissait des trous la ou le col a bouge (2,6 cm derriere la nuque du maillot cos_m_90s_swm_1).
    if head:
        weld_collar(parts, head, body, entries, age_fields(field)[1])
    if not sel.size or any("os" not in p for p in parts):
        return part
    bpos = np.concatenate([np.array(p["positions"], dtype=np.float64).reshape(-1, 3) for p in parts])
    bos = np.concatenate([np.array(p["os"]).reshape(-1, 4) for p in parts])
    bw = np.concatenate([np.array(p["poids"]).reshape(-1, 4) for p in parts])
    bn = np.concatenate([np.array(p["normales"]).reshape(-1, 3) for p in parts])
    # Bord du col : vrais bords ouverts du corps (coutures de texture exclues), pres du cou.
    segments, _ = border_segments(parts)
    if not len(segments):
        return part
    near_neck = np.linalg.norm(bpos[segments].mean(axis=1)[:, None] - edge[None], axis=2).min(axis=1) < 0.04
    segments = segments[near_neck]
    if not len(segments):
        return part
    a, b = bpos[segments[:, 0]], bpos[segments[:, 1]]
    ab = b - a
    # Point du col le plus proche de chaque sommet du bord du cou, et sa position s sur l'arete.
    s_all = np.clip(np.einsum("nsk,sk->ns", edge[:, None] - a[None], ab) / np.maximum((ab * ab).sum(axis=1), 1e-12), 0, 1)
    q_all = a[None] + s_all[..., None] * ab[None]
    best = np.linalg.norm(q_all - edge[:, None], axis=2).argmin(axis=1)
    rows = np.arange(len(edge))
    target, s = q_all[rows, best], s_all[rows, best]
    ia, ib = segments[best, 0], segments[best, 1]
    target_weights = []
    for k in range(len(edge)):
        mix = collections.defaultdict(float)
        for bone, w in zip(bos[ia[k]], bw[ia[k]]):
            mix[int(bone)] += w * (1 - s[k])
        for bone, w in zip(bos[ib[k]], bw[ib[k]]):
            mix[int(bone)] += w * s[k]
        target_weights.append(mix)
    target_normals = bn[ia] * (1 - s[:, None]) + bn[ib] * s[:, None]
    snap = target - edge
    # Chaque sommet voisin suit le sommet du bord le plus proche.
    owner = np.linalg.norm(positions[sel][:, None] - edge[None], axis=2).argmin(axis=1)
    bones, weights = np.array(part["os"]).reshape(-1, 4), np.array(part["poids"]).reshape(-1, 4)
    normals = np.array(part["normales"]).reshape(-1, 3)
    for i, k in zip(sel, owner):
        mix = collections.defaultdict(float)
        for bone, w in zip(bones[i], weights[i]):
            mix[int(bone)] += w * (1 - t[i])
        for bone, w in target_weights[k].items():
            mix[bone] += w * t[i]
        top = sorted(mix.items(), key=lambda kv: -kv[1])[:4]
        total = sum(w for _, w in top) or 1
        top += [(0, 0.0)] * (4 - len(top))
        bones[i] = [bone for bone, _ in top]
        weights[i] = [w / total for _, w in top]
        positions[i] += snap[k] * t[i]
    # Normales : vers l'horizontale du cou pres de son bord, comme le corps (neck_normals ; choix de la vue). Avant : celles
    # du col du corps sur WELD_SPAN, plus claires que le bas du cou de la tete et differentes du cou du corps plus bas.
    reach = np.clip(1 - np.linalg.norm(positions[:, None] - edge[None], axis=2).min(axis=1) / NECK_NORMAL_SPAN, 0, 1)
    close = np.nonzero(reach > 0)[0]
    mixed = normals[close] * (1 - reach[close, None]) + neck_radial(positions[close], edge[:, :2].mean(axis=0)) * reach[close, None]
    normals[close] = mixed / np.maximum(np.linalg.norm(mixed, axis=1, keepdims=True), 1e-6)
    # Les sommets du col tombent au milieu des aretes du bord du cou (jonction en T) : fissure d'un pixel au rendu. Le
    # bord du cou est prolonge de 1,5 mm dans sa propre pente, vers le bas : il chevauche le col sans faire de pli.
    tri = np.array(part["indices"]).reshape(-1, 3)
    on_edge = np.zeros(len(positions), bool)
    on_edge[edge_index] = True
    for i in edge_index:
        ring = np.unique(tri[(tri == i).any(axis=1)].ravel())
        ring = ring[~on_edge[ring]]
        if len(ring):
            step = positions[i] - positions[ring].mean(axis=0)
            positions[i] += step / max(np.linalg.norm(step), 1e-6) * NECK_OVERLAP[0]
    part["os"], part["poids"] = bones.ravel().tolist(), weights.ravel().round(4).tolist()
    part["normales"] = normals.ravel().round(3).tolist()
    part["positions"] = positions.ravel().round(5).tolist()
    return part


# Os corriges : seulement celui de la tete. Corriger aussi le cou (tourne de 11 degres) reculait le bas des coupes de
# 1,5 cm (hair_70s_m1 evasee, capture du jeu de dos) ; sans la tete, la frange de hair_20s_f1 remontait sur le front.
CORRECTED = (29,)


def head_fix(body, entries):
    """Pour le cou, la tete, puis le cou des modeles a 65 os (FACE_NECK) : matrice (en colonnes) corps @ inv(tete) entre
    les deux squelettes de repos (identite pour les os non corriges)."""
    try:
        own = shared_skeleton(msh.read(body, entries), entries)
        generic = skeleton(msh.read("generic_head.msh", entries))
        fix = {bone: own[bone][2] @ np.linalg.inv(generic[bone][2]) for bone in HEAD_BONES}
        return [v for m in [fix[b] if b in CORRECTED else np.eye(4) for b in HEAD_BONES] + [fix[4]] for v in m.T.ravel().round(5).tolist()]
    except (KeyError, IndexError, ValueError):
        return np.eye(4).ravel().tolist() * (len(HEAD_BONES) + 1)


# Os 32 de la palette des acteurs (vue3d.html : matrice identite) : lot SANS PEAU d'un modele d'acteur. Le jeu le dessine
# sans squelette (FUN_00a71a80 -> FUN_00a71490), avec la matrice de l'element de rendu (FUN_009d58b0 -> FUN_009a1480) ;
# ses sommets sont deja dans le repere de l'acteur. Accroche des pieces par sorte (FUN_009d20c0, LU) : sortes 1 (chapeau)
# et 5 (lunettes) a l'os 29 de la tete, sorte 3 (cravate) a l'os 3 de la POITRINE, repere code en dur Euler
# (1,5708 ; -1,6537 ; 0) + (0,028 ; 0 ; 1,216) = exactement le repos de la poitrine (verifie a 1e-4) : rigide sur l'os 3.
# Verifie contre une capture du jeu (2026-11-15, m_wes_11 assis "Assis chaise") : cravate western au col ; avec l'os 32
# elle restait a hauteur debout, 40 cm au-dessus de la tete. Os 32 (repere de l'acteur) : seulement les autres sortes,
# DEDUIT et sans cas utilise par un costume (armure de lezard, niveaux de detail _l1-_l4).
STILL_BONE = 32
CHEST_BONE = 3
_PIECE_KINDS = {}
# Accessoires des mods (mods.py, modding phase 4) : modele -> {"sorte" (comme +0x20 d'une fiche), "os" (numero de l'os)}.
PIECES_MODS = {}


def piece_kind(mesh, entries):
    """Sorte d'une piece dans les .cos du jeu (+0x20 de sa fiche : 0 piece, 1 chapeau, 3 cravate, 4 masque, 5 lunettes),
    variante _vNN comprise (acc_m_hor_tie_1_v01 -> fiche acc_m_hor_tie_1_v00). None si aucun costume ne la nomme."""
    if mesh.lower() in PIECES_MODS:
        return PIECES_MODS[mesh.lower()]["sorte"]
    if not _PIECE_KINDS:
        for cos in (k for k in entries if k.endswith(".cos")):
            d = msh.read(cos, entries)
            for q in range(0xA8, len(d) - 0x77, 0x78):
                name = d[q:q + 32].split(b"\0")[0].decode("latin1").lower()
                _PIECE_KINDS.setdefault(re.sub(r"_v\d\d(?=\.msh$)", "", name), d[q + 0x20])
        _PIECE_KINDS.setdefault("", None)
    return _PIECE_KINDS.get(re.sub(r"_v\d\d(?=\.msh$)", "", mesh.lower()))


def rigid_skin(part, bone=29):
    count = len(part["positions"]) // 3
    part["os"] = [bone, 0, 0, 0] * count
    part["poids"] = [1, 0, 0, 0] * count
    return part


HEAD_SKIN = {}


def glue_to_scalp(part, positions, entries, reach=0.003):
    """Sommets de coupe poses sur le crane (a moins de 3 mm d'un sommet de generic_head.msh, dans le repere de la tete
    generique ou la coupe est modelee) dont la peau suit la tete seule : ils suivent la tete seule, comme elle.
    Pourquoi (2026-11-14, hair_20s_m3, alien_ambush de set_corridortz1) : la rangee du bas de la coupe est collee au crane
    (ecart 0 mm) mais suit le cou a 15 % (.msh), alors que la nuque de la tete suit la tete a 100 % ; des que la tete
    s'incline sur le cou, le bas des meches rentre de 4 a 9,5 mm dans le crane et le bord visible fait une bosse.
    En jeu (capture de l'utilisateur), le bord reste la diagonale droite de la rangee du bas : rendu identique quand ces
    sommets suivent la tete. Regle PROVISOIRE, deduite de la capture : le morph du jeu (FUN_009d8320) ne reecrit que les
    positions, la facon dont le jeu attache la coupe aux os n'est pas lue. 47 coupes sur 95 ont de tels sommets ;
    les meches qui tombent sur la nuque ou les epaules (loin du crane) gardent leurs propres poids."""
    if "os" not in part or "poids" not in part:
        return part
    if "head" not in HEAD_SKIN:
        d = msh.read("generic_head.msh", entries)
        b = msh.batches(d)[0]
        table = np.frombuffer(d, dtype=np.dtype([("w", "<f4", 4), ("b", "u1", 4)]), count=len(b["raw"]), offset=b["end"])
        HEAD_SKIN["head"] = (b["positions"].astype(np.float64), table["b"].astype(int), table["w"].astype(np.float64))
    head, bones, weights = HEAD_SKIN["head"]
    p = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
    dist = np.linalg.norm(p[:, None] - head[None], axis=2)
    nearest, close = dist.argmin(axis=1), dist.min(axis=1) < reach
    # Seulement sur la peau qui suit la tete seule : au bas de la nuque, la peau suit aussi le cou ; lui donner ces poids
    # etirait les meches voisines (jusqu'a 3 cm, hair_40s_f2), on y garde les poids de la coupe.
    close &= np.where(bones[nearest] == 29, weights[nearest], 0).sum(axis=1) > 0.999
    if not close.any():
        return part
    os_ = np.array(part["os"]).reshape(-1, 4)
    w = np.array(part["poids"], dtype=np.float64).reshape(-1, 4)
    # Et seulement si tous ses voisins suivent deja la tete seule (ou sont recolles avec lui) : un sommet recolle au
    # milieu de meches qui suivent le cou les etirait (hair_70s_m4, hair_80s_m3, hair_60s_m1 : jusqu'a 2,5 cm).
    alone = np.where(os_ == 29, w, 0).sum(axis=1) > 0.999
    tri = np.array(part["indices"]).reshape(-1, 3)
    for a, b in ((0, 1), (1, 2), (2, 0)):
        for i, j in ((tri[:, a], tri[:, b]), (tri[:, b], tri[:, a])):
            bad = close[i] & ~(alone[j] | close[j])
            close[i[bad]] = False
    if not close.any():
        return part
    os_[close], w[close] = bones[nearest[close]], weights[nearest[close]]
    part["os"], part["poids"] = os_.ravel().tolist(), w.ravel().round(4).tolist()
    return part


def body_parts(name, entries, shape=""):
    """Lots du corps ; shape = "~gros:muscle" (morph_suffix) : deforme selon le poids et la poitrine (morph_parts)."""
    d = msh.read(name, entries)
    if shape:
        fat, enh = (float(v) for v in shape.lstrip("~").split(":"))
        return morph_parts(body_parts(name, entries), name, fat, enh, entries)
    batches = msh.batches(d)
    digits = msh.position_digits([b["positions"] for b in batches])
    parts = [add_skin(d, b, {**msh.light_fields(b), "materiau": b["material"], "alpha": b["alpha"], "positions": b["positions"].ravel().round(digits).tolist(), "uvs": b["uvs"].ravel().round(4).tolist(), "indices": b["indices"].tolist()}) for b in batches]
    # Lot sans peau (STILL_BONE) : immobile dans le repere de l'acteur, comme le jeu.
    return [p if "os" in p else rigid_skin(p, STILL_BONE) for p in parts]


def quat_of(m):
    """Quaternion (x, y, z, w) d'une matrice de rotation 3 x 3."""
    t = m[0, 0] + m[1, 1] + m[2, 2]
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        return np.array([(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s])
    i = int(np.argmax([m[0, 0], m[1, 1], m[2, 2]]))
    j, k = (i + 1) % 3, (i + 2) % 3
    s = math.sqrt(max(1e-12, 1.0 + m[i, i] - m[j, j] - m[k, k])) * 2
    q = np.zeros(4)
    q[i] = 0.25 * s
    q[j] = (m[j, i] + m[i, j]) / s
    q[k] = (m[k, i] + m[i, k]) / s
    q[3] = (m[k, j] - m[j, k]) / s
    return q


def matrix_of(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def game_slerp(a, b, t):
    """Slerp du jeu (FUN_009a9cf0), t non borne : produit scalaire negatif -> a oppose ; sin((1-t)O)/sinO et sin(tO)/sinO,
    lineaire si les deux sont presque egaux. Un poids > 1 tourne donc t fois l'ecart autour du meme axe."""
    d = float(np.dot(a, b))
    if d > 1.0:
        d = 1.0
    elif d < 0:
        a, d = -a, -d
    if 1.0 - d >= 1e-4:
        o = math.acos(min(1.0, d))
        s0, s1 = math.sin((1 - t) * o) / math.sin(o), math.sin(t * o) / math.sin(o)
    else:
        s0, s1 = 1 - t, t
    return s0 * a + s1 * b


def euler(angles):
    """Rotation du jeu : Rz * Ry * Rx (verifie sur une pose debout : cou, mains et pieds a la bonne hauteur)."""
    x, y, z = angles
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    return np.array([[cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx], [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx], [-sy, cy * sx, cy * cx]])


def composite(mesh, entries):
    """Modele assemble (les 20 chevaux p_horse_vNN : selle + animal_horse_vNN) : fichier de 100 octets, nombre de
    morceaux en +0x1C, noms de 32 octets a partir de +0x24. Liste des .msh, ou None pour un modele ordinaire."""
    try:
        d = msh.read(mesh, entries)
    except KeyError:
        return None
    # Modele d'un mod (selle et cheval dans un seul .glb) : jamais assemble.
    if isinstance(d, msh.ModMsh) or not 0x44 <= len(d) < 2000:
        return None
    count = struct.unpack_from("<H", d, 0x1C)[0]
    names = [d[0x24 + 32 * i:0x44 + 32 * i].split(b"\0")[0].decode("latin1").lower() + ".msh" for i in range(count) if 0x44 + 32 * i <= len(d)]
    return names if names and all(n in entries for n in names) else None


def animal_skeleton(mesh, entries):
    """Squelette d'un animal (chien 52 os, cheval 59, pris a son corps s'il est assemble) ; [] si l'objet n'en a pas."""
    for part in composite(mesh, entries) or [mesh]:
        try:
            bones = prop_skeleton(msh.read(part, entries))
        except (KeyError, ValueError, IndexError, TypeError, struct.error):
            bones = []
        if bones:
            return bones
    return []


def cadence(anim, poses, entries):
    """Vitesse de lecture d'une animation par rapport a 30 poses/s, comme le jeu (FUN_00985c70) : pose = (poses - 1) x ms /
    ((images - 1) x 100), images = flm.clip_ticks ; la derniere pose tombe a la fin des images (box_fall_front : 101
    intervalles sur 33 images = 30,6 poses/s ; jouee a 30, la chute s'arretait 2 poses avant sa fin et l'acteur reculait
    de 5,6 cm au raccord de fall_land_boxes). Animations sans groupes de 3 (86) : 10 poses/s. Boucle sur poses - 1."""
    import flm
    ticks = flm.clip_ticks(anim, entries)
    return round((poses - 1) / ((ticks - 1) * 3), 6) if ticks > 1 and poses > 1 else 1.0


def rest_fields(binds, parents):
    """Repos (matrice globale de chaque os) et parents : la vue en tire les transformations locales de chaque os pour le
    fondu entre deux animations, que le jeu fait os par os dans le repere du parent (FUN_009872a0)."""
    return {"repos": [v for b in binds for v in np.asarray(b).T.ravel().round(5).tolist()], "parents": list(parents)}


def animation_frames(anim, mesh, entries, role=0):
    """Pour chaque image, la matrice de chaque os : du corps au repos vers la pose. Renvoie {images, matrices}."""
    d = msh.read(mesh, entries)
    # Animal d'un mod (phase 5) : animation de son .glb, ou None pour celle du jeu (meme squelette).
    own = mod_frames(anim, d)
    if own is not None:
        return own
    data = parse_anm(msh.read(anim, entries), role)
    bones = shared_skeleton(d, entries)
    animal = False
    if len(data["angles"]) != len(bones):
        # Animal (chien, cheval...) : objet a peau qui joue le bloc de son emplacement, comme un acteur (FUN_00a43310).
        bones = animal_skeleton(mesh, entries) if mesh.startswith("p_") else []
        animal = True
        if not bones or len(data["angles"]) != len(bones) or len(bones) > 64:
            raise ValueError("animation d'objet")
    inverse = [np.linalg.inv(b[2]) for b in bones]
    offsets = [np.linalg.inv(bones[b[1]][2]) @ b[2] if b[1] >= 0 else b[2] for b in bones]
    # Place de cet acteur dans une animation a plusieurs (baiser, bagarre...).
    # Le placement d'un 2e role par rapport au 1er est applique par la vue, avec le deplacement de l'animation (flm.offset).
    placement = np.eye(4)
    frames = []
    for f in range(data["images"]):
        world, flat = [], []
        for i, (_, parent, _) in enumerate(bones):
            local = np.eye(4)
            local[:3, :3] = euler(data["angles"][i][f])
            moved = data["positions"][i]
            # Os sans piste : sa position est dans le fichier, pour la racine (assis, bien plus basse qu'au repos) comme pour les
            # autres os. Le jeu prend celle de l'animation pour chaque os (FUN_009880c0 / FUN_00984bc0), pas celle du costume :
            # les epaules (control2_arm) de actor_ahhcute_baby sont 2 a 4 cm ailleurs, d'ou des bras trop bas autour du bebe.
            fixed = data["offsets"][i]
            local[:3, 3] = moved[f] if moved is not None else fixed if fixed is not None else offsets[i][:3, 3]
            world.append(placement @ local if parent < 0 else world[parent] @ local)
            flat += (world[i] @ inverse[i]).T.ravel().round(4).tolist()
        frames.append(flat + (np.eye(4).ravel().tolist() * (64 - len(bones)) if animal else []))
    return {"images": data["images"], "matrices": frames, "cadence": cadence(anim, data["images"], entries), **rest_fields([b[2] for b in bones], [b[1] for b in bones])}


def mod_frames(anim, d):
    """Matrices de peau d'un modele de mod qui bouge (msh.ModMsh.animer, modding phase 5) pour l'animation anim : celles de
    son .glb ; None : pas d'animation propre, celle du jeu sert (meme squelette que l'animal du jeu)."""
    animer = getattr(d, "animer", None) if isinstance(d, msh.ModMsh) else None
    return animer(anim.lower()) if callable(animer) else None


def placed_node(mesh, entries, lus=None):
    """Noeud qui porte la place de l'objet (MoviesSE.exe FUN_009deb10 : bit 0x02 de l'octet 2 du mot avant la matrice du noeud),
    None s'il n'en a pas : seulement la carrosserie des vehicules. lus : prop_nodes(mesh) deja lu."""
    d, batches, index = (lus or prop_nodes(mesh, entries))[:3]
    starts = [b["at"] for i, b in enumerate(batches) if i < len(index) and index[i] != (index[i - 1] if i else -1)]
    return next((i for i, at in enumerate(starts) if at >= 4 and d[at - 2] & 2), None)


def prop_nodes(mesh, entries):
    """Morceaux d'un objet : numero de noeud par lot, position de repos de chaque noeud, noms *_ca_ de la table de fin de fichier."""
    d = msh.read(mesh, entries)
    batches = msh.batches(d)
    if isinstance(d, msh.ModMsh) and d.lots is not None:
        # Modele d'un mod : un seul noeud, celui de l'objet du jeu qu'il remplace s'il en a un (ses pistes *_ca_ servent).
        binds, names = getattr(d, "noeuds", None) or ([np.eye(4)], [])
        return d, batches, [0] * len(batches), list(binds[:1]), list(names)
    binds, index, last = [], [], None
    for b in batches:
        values = struct.unpack_from("<12f", d, b["at"])
        # Un lot sans matrice (autre materiau du meme morceau) reste sur le noeud precedent. Chaque lot qui a une matrice est
        # un noeud, meme si elle egale la precedente : sur les 570 objets nommes du jeu, il y a autant de noms *_ca_ que de
        # lots a matrice (p_burgerfood : segments 1 et 3 a la meme place, avant fusionnes, ce qui decalait tous les noms).
        real = all(v == v for v in values) and abs(sum(v * v for v in values[:3]) - 1) < 0.02 and abs(sum(v * v for v in values[3:6]) - 1) < 0.02
        if real:
            matrix = np.eye(4)
            raw = np.array(values, dtype=np.float64).reshape(4, 3)
            matrix[:3, :3] = raw[:3].T
            matrix[:3, 3] = raw[3]
            binds.append(matrix)
            last = values
        index.append(len(binds) - 1)
    # Un nom peut continuer apres _ca_ (burgerboxlid_ca_01, side_ca_04) : les pistes des animations portent le meme nom complet.
    tail = d[batches[-1]["end"]:]
    names = [m.group(1).decode("latin1").lower() for m in re.finditer(rb"([A-Za-z0-9_]+_ca_[A-Za-z0-9_]*)\0", tail)]
    # Table des noeuds : un nom par noeud, en cases de 32 octets a partir du premier nom. Certains noeuds n'ont pas de nom
    # en _ca_ ("crane" de p_flyingsaucer_crane_v2, "object01" de p_car_1960_std) : les sauter decalait tous les noms
    # suivants (coque de la soucoupe animee par la piste d'un bras, carrosserie de la voiture prise pour une portiere).
    # Gardee seulement si chaque case est un nom propre ; sinon (table d'un autre format), les noms en _ca_ comme avant.
    if names and binds:
        at = tail.find(names[0].encode("latin1") + b"\0")
        slots = [tail[at + 32 * k:at + 32 * k + 32].split(b"\0")[0] for k in range(len(binds))]
        if at >= 0 and all(re.fullmatch(rb"[A-Za-z_][A-Za-z0-9_]*", n) for n in slots):
            slots = [n.decode("latin1").lower() for n in slots]
            names = slots + [n for n in names if n not in slots]
    return d, batches, index, binds, names


def prop_skeleton(d):
    """Squelette d'un objet a peau (p_baby.msh : bone01-03, os de repos tourne de 180 degres) : apres les poids du dernier
    lot (20 octets par sommet), 4 octets, le nombre d'os, puis des blocs de 84 octets comme ceux des corps. Les noms ne
    commencent pas par root : skeleton() ne les trouvait pas. [] si l'objet n'a pas de peau."""
    # Modele d'un mod qui bouge (phase 5) : squelette du jeu ou le sien (msh.ModMsh.os).
    if isinstance(d, msh.ModMsh):
        return list(d.os or [])
    batches = msh.batches(d)
    if not batches:
        return []
    q = batches[-1]["end"] + len(batches[-1]["raw"]) * 20
    if q + 8 > len(d):
        return []
    count = struct.unpack_from("<I", d, q + 4)[0]
    if not 0 < count <= 64 or q + 8 + count * 84 > len(d):
        return []
    bones, q = [], q + 8
    for _ in range(count):
        name = d[q:q + 32].split(b"\0")[0]
        if not re.fullmatch(rb"[A-Za-z_][A-Za-z0-9_]*", name):
            return []
        values = np.array(struct.unpack_from("<12f", d, q + 36), dtype=np.float64).reshape(4, 3)
        matrix = np.eye(4)
        matrix[:3, :3], matrix[:3, 3] = values[:3].T, values[3]
        bones.append((name.decode(), struct.unpack_from("<i", d, q + 32)[0], matrix))
        q += 84
    return bones


def auto_animation(mesh, entries):
    """Animation d'attente d'un objet (MoviesSE.exe : "aa_%s_v0%d.anm", dossier AutoAnimated, FUN_00984460) : chiens,
    chevaux, grue de soucoupe... La variante 0, si son nombre d'os est celui du squelette de l'objet."""
    try:
        d = msh.read(mesh, entries)
    except KeyError:
        d = None
    # Modele d'un mod qui a sa propre attente (msh.ModMsh.attente, phase 5).
    if isinstance(d, msh.ModMsh) and getattr(d, "attente", None):
        return d.attente
    name = "aa_" + mesh[:-4] + "_v00.anm"
    if name not in entries:
        return None
    try:
        bones = prop_skeleton(msh.read(mesh, entries))
        return name if bones and len(parse_anm(msh.read(name, entries), 0)["angles"]) == len(bones) else None
    except (KeyError, ValueError, IndexError, struct.error):
        return None


def auto_frames(anim, mesh, entries):
    """Matrices de peau, image par image, d'un objet qui joue son animation d'attente (jusqu'a 64 os)."""
    own = mod_frames(anim, msh.read(mesh, entries))
    if own is not None:
        return own
    bones = prop_skeleton(msh.read(mesh, entries))
    block = parse_anm(msh.read(anim, entries), 0)
    inverse = [np.linalg.inv(b[2]) for b in bones]
    frames = []
    for f in range(block["images"]):
        world, flat = [], []
        for i, (_, parent, _) in enumerate(bones):
            local = np.eye(4)
            local[:3, :3] = euler(block["angles"][i][f])
            local[:3, 3] = block["positions"][i][f] if block["positions"][i] is not None else block["offsets"][i]
            world.append(local if parent < 0 else world[parent] @ local)
            flat += (world[i] @ inverse[i]).T.ravel().round(4).tolist()
        frames.append(flat + np.eye(4).ravel().tolist() * (64 - len(bones)))
    return {"images": len(frames), "matrices": frames, "cadence": cadence(anim, len(frames), entries), **rest_fields([b[2] for b in bones], [b[1] for b in bones])}


def prop_parts(mesh, entries, skinned=False):
    parts = composite(mesh, entries)
    if parts:
        # Modele assemble : chaque morceau (la selle et le cheval partagent le meme squelette de 59 os).
        return [p for part in parts for p in prop_parts(part, entries, skinned)]
    d, batches, index, binds, names = prop_nodes(mesh, entries)
    # Peau pour un objet d'un seul noeud (le bebe) ou pour un objet qui joue son animation d'attente (skinned) ; les
    # autres objets a plusieurs noeuds (voitures...) restent animes noeud par noeud.
    bones = prop_skeleton(d) if len(binds) == 1 or skinned else []
    # Morceaux montres ou caches selon le masque de l'objet (rotors d'helicoptere : commandes prophide_N, msh.hide_fields).
    masks = msh.hide_fields(d, batches, index) if not isinstance(d, msh.ModMsh) else [(0, 0)] * len(batches)
    # Morceaux que l'utilisateur peut retirer (MORCEAUX_A_CHOIX) : caches par leur bit du masque.
    choix = {i: MORCEAUX_A_CHOIX[(mesh.lower(), n)] for i, n in enumerate(names) if (mesh.lower(), n) in MORCEAUX_A_CHOIX}
    masks = [(m[0], choix[n]) if n in choix else m for n, m in zip(index, masks)]
    parts = []
    for b, node, mask in zip(batches, index, masks):
        # Lot sans texture et de type 5 (msh "cache") : invisible, comme dans les decors (p_nomerge_rappel, repere des
        # cordes de rappel : rectangle gris sous l'helicoptere de heli_rappel_out).
        if b["cache"]:
            continue
        count = len(b["raw"])
        part = {**msh.light_fields(b), "materiau": b["material"], "alpha": b["alpha"], "positions": b["positions"].ravel().round(msh.position_digits([x["positions"] for x in batches])).tolist(), "uvs": b["uvs"].ravel().round(4).tolist(), "indices": b["indices"].tolist(),
                "os": [node, 0, 0, 0] * count, "poids": [1, 0, 0, 0] * count, "montre_si": mask[0], "cache_si": mask[1]}
        if bones and "peau" in b:
            # Modele d'un mod (phase 5) : os et poids de son .glb (gltf_import.lots).
            if b["peau"] is not None:
                part["os"], part["poids"] = b["peau"][0].ravel().tolist(), b["peau"][1].ravel().round(4).tolist()
        elif bones and skin_offset(b) + count * 20 <= len(d):
            # Objet a peau : chaque sommet suit ses os avec ses poids, comme un acteur.
            table = np.frombuffer(d, dtype=np.dtype([("w", "<f4", 4), ("b", "u1", 4)]), count=count, offset=skin_offset(b))
            part["os"], part["poids"] = table["b"].ravel().tolist(), table["w"].ravel().round(4).tolist()
        parts.append(part)
    return parts


# Morceau sans piste ni nom en _ca_ qui suit un autre morceau (exception propre au logiciel, demande de l'utilisateur le
# 2026-11-18) : (objet, noeud) -> noeud suivi. p_chair_breaking (brawl_break_up de set_saloon, wes_smashchair.anm) : le noeud
# 1 "leg3" porte les deux pieds arriere, prolongement du dossier ; aucune animation n'a de piste leg3 et le .msh ne donne pas
# de parent : les pieds restaient a la place de la chaise pendant que le figurant l'emportait. Ils suivent le dossier
# (chair_ca_) : meme matrice que lui, pose comprise apres la casse.
MORCEAUX_SUIVEURS = {("p_chair_breaking.msh", "leg3"): "chair_ca_"}

# Morceau d'un objet de scene que l'on peut retirer seul (propre au logiciel, demande de l'utilisateur le 2026-12-28) :
# (objet, noeud) -> bit du masque qui le cache (msh.hide_fields, le jeu n'emploie pas le 16). p_ramp_roadworks (Car Leap,
# 015_car_jump_hero) : le tremplin est le noeud "gravelbase" du meme objet que les barrieres et les cones. Choix propose par
# creer.VARIANTES_ACCESSOIRES, pose par vue3d.prop_masks.
MORCEAUX_A_CHOIX = {("p_ramp_roadworks.msh", "gravelbase"): 16}

# Matrices de noeuds par objet : 30 comme les os d'un corps, plus si l'objet a plus de morceaux (64 au plus, la limite du
# dessin, vue3d.html "uniform mat4 os[64]"). p_ramp_roadworks en a 38 : jusqu'au 2026-12-28 les 8 derniers etaient perdus
# (tremplin invisible, une barriere suivait une lampe et une autre la voiture).
def places_noeuds(binds):
    return min(max(30, len(binds)), 64)


def prop_frames(anim, mesh, entries, index=0, renomme=None):
    """Pour chaque image, la matrice de chaque noeud de l'objet (30 places, comme les os, ou plus : places_noeuds). index : numero de l'objet
    (setpropindexN), qui choisit sa piste quand plusieurs portent le meme nom (anm.extras)."""
    _, _, _, binds, names = prop_nodes(mesh, entries)
    data = msh.read(anim, entries)
    tracks = anm_extras(data, index)
    # renomme {noeud: piste} (vue3d.py PISTES_RENOMMEES) : le noeud prend la piste d'un autre nom.
    if renomme:
        tracks = dict(tracks)
        for node, other in renomme.items():
            if other in tracks:
                tracks[node] = tracks[other]
    count = len(next(iter(tracks.values()))[0])
    # Le bebe (actor_rock_baby, actor_give_baby...) n'est pas anime par sa piste baby_ca_ (un point fixe pres du sol) mais
    # comme un role de plus : un bloc de 3 os apres ceux des acteurs, place par rapport au 1er role (matrice d'en-tete).
    # p_baby.msh a la peau et le squelette (bone01-03) qui vont avec.
    small = None
    for role in range(max(data[4], 1)):
        # Animation propre a un objet sans bloc d'acteur (saucer_rotate_v2.anm : 0 role, pistes *_ca_ seules).
        try:
            block = parse_anm(data, role)
        except struct.error:
            break
        if 0 < len(block["angles"]) < 30:
            small = block
    bones = prop_skeleton(msh.read(mesh, entries))
    # Un objet a squelette joue le bloc qui a autant d'os (sa piste *_ca_ n'est alors qu'un repere a peu pres fixe : dans
    # actor_ahhcute_baby elle bouge de quelques mm, d'ou l'ancienne condition "piste figee" qui laissait le bebe au sol).
    if small is not None and len(bones) == len(small["angles"]):
        # Comme un acteur (FUN_00a43310 : chaque occupant joue le bloc de son emplacement) : chaine des os du bloc, placee
        # par la matrice d'en-tete du bloc, puis matrice de peau = pose * repos^-1 du squelette de l'objet (bone01-03).
        v = small["placement"]
        place = np.eye(4)
        place[:3, :3] = np.array(v[:9], dtype=np.float64).reshape(3, 3).T
        place[:3, 3] = v[9:12]
        inverse = [np.linalg.inv(b[2]) for b in bones]
        frames = []
        for f in range(min(count, small["images"])):
            world, flat = [], []
            for i, (_, parent, _) in enumerate(bones):
                local = np.eye(4)
                local[:3, :3] = euler(small["angles"][i][f])
                local[:3, 3] = small["positions"][i][f] if small["positions"][i] is not None else small["offsets"][i]
                world.append(place @ local if parent < 0 else world[parent] @ local)
                flat += (world[i] @ inverse[i]).T.ravel().round(4).tolist()
            frames.append(flat + np.eye(4).ravel().tolist() * (30 - len(bones)))
        return {"images": len(frames), "matrices": frames, "cadence": cadence(anim, len(frames), entries), "corps": None, "suivis": list(range(len(bones))), "relatives": [],
                **rest_fields([b[2] for b in bones], [b[1] for b in bones])}
    main = next((n for n in names if "body" in n and n in tracks), next((n for n in names if n in tracks), None))
    # Une meme animation sert a des voitures d'empattements differents : seule la carrosserie suit sa position ;
    # les roues restent a leur place sur l'objet et ne prennent de la piste que leur rotation (les autres morceaux : toute leur piste).
    body = names.index(main) if main and "body" in main else None
    # Noeuds que l'animation fait vraiment bouger sur l'objet (une portiere qui s'ouvre) : chaque acteur n'ouvre que
    # la sienne, meme si son animation porte des pistes immobiles pour toutes les autres.
    moved = []
    follow = {}
    for i, name in enumerate(names[:len(binds)]):
        target = MORCEAUX_SUIVEURS.get((mesh.lower(), name))
        if name not in tracks and target in tracks and target in names[:len(binds)]:
            follow[i] = names.index(target)
            moved.append(i)
        if name not in tracks:
            continue
        if body is None or i == body:
            moved.append(i)
            continue
        rel = [euler(tracks[main][1][f]).T @ euler(tracks[name][1][f]) for f in range(count)]
        if max(np.arccos(np.clip((np.trace(rel[0].T @ r) - 1) / 2, -1, 1)) for r in rel) > math.radians(1):
            moved.append(i)
    # Objet a peau d'un seul noeud sans bloc a sa mesure : tous ses os suivent le noeud (sinon ses sommets restent au repos).
    rigid_skin = len(binds) == 1 and len(bones) > 1
    places = places_noeuds(binds)
    frames, relatives = [], []
    for f in range(count):
        flat = []
        for i in range(places):
            matrix = np.eye(4)
            if i in follow:
                # MORCEAUX_SUIVEURS : la matrice du morceau suivi (meme deplacement que lui depuis le repos).
                j = follow[i]
                key = np.eye(4)
                key[:3, :3] = euler(tracks[names[j]][1][f])
                key[:3, 3] = tracks[names[j]][0][f]
                flat += (key @ np.linalg.inv(binds[j])).T.ravel().round(4).tolist()
                continue
            if i < len(binds) and main:
                # Noeud nomme sans _ca_ ("crane" de p_flyingsaucer_crane_v2) : la piste du meme nom suivi de _ca_ (crane_ca_).
                own = names[i] if i < len(names) else None
                name = own if own in tracks else own + "_ca_" if own and own + "_ca_" in tracks else main
                # Morceau sans piste d'un objet a plusieurs noeuds, sans carrosserie animee : le jeu (FUN_00a46cf0 ->
                # FUN_0097e3c0) garde sa derniere matrice, sinon sa place sur l'objet ; il ne prend pas la piste d'un autre
                # morceau (heli_rotors_start : la carrosserie et le rotor de queue tournaient avec rotor_small_hideoff_1_ca_).
                if body is None and name == main and own != main and len(binds) > 1:
                    flat += matrix.T.ravel().round(4).tolist()
                    continue
                key = np.eye(4)
                key[:3, :3] = euler(tracks[name][1][f])
                key[:3, 3] = tracks[name][0][f]
                if body is not None:
                    carrier = np.eye(4)
                    carrier[:3, :3] = euler(tracks[main][1][f])
                    carrier[:3, 3] = tracks[main][0][f]
                    # Comme le jeu (FUN_00a46cf0) : chaque morceau _ca_ prend toute sa piste (porte coulissante de p_heli_tran,
                    # ouverte par translation) ; seules les roues (flwheel_ca_, frwheel_ca_, rearwheels_ca_ : drapeaux 0x40 / 0x80 /
                    # 0x100 du noeud, FUN_009deb10) sont recalees sur l'objet (empattements differents) : ici a leur place de repos.
                    if "wheel" in (own or "") or name != own:
                        key[:3, 3] = (carrier @ np.linalg.inv(binds[body]) @ binds[i])[:3, 3]
                    if name == main:
                        key = carrier @ np.linalg.inv(binds[body]) @ binds[i]
                matrix = key @ np.linalg.inv(binds[i])
            flat += matrix.T.ravel().round(4).tolist()
        if rigid_skin:
            flat = flat[:16] * 30
        frames.append(flat)
        # Place des noeuds bouges par rapport a la carrosserie : posee ensuite sur la carrosserie de l'acteur qui tient l'objet.
        if body is not None:
            carrier = np.array(flat[body * 16:body * 16 + 16]).reshape(4, 4).T
            inverse = np.linalg.inv(carrier)
            relatives.append([v for i in moved for v in (inverse @ np.array(flat[i * 16:i * 16 + 16]).reshape(4, 4).T).T.ravel().round(4).tolist()])
    # Morceaux que l'animation pose SANS les faire bouger (portieres fermees de van_psngr_idle) : leur place par rapport a la
    # carrosserie (image 0). Servent seulement aux exceptions PORTES_FIXES de vue3d.py (2026-11-14).
    fixes = {}
    if body is not None and frames:
        carrier = np.array(frames[0][body * 16:body * 16 + 16]).reshape(4, 4).T
        inverse = np.linalg.inv(carrier)
        for i, name in enumerate(names[:min(len(binds), places)]):
            if i != body and i not in moved and name in tracks:
                fixes[i] = (inverse @ np.array(frames[0][i * 16:i * 16 + 16]).reshape(4, 4).T).T.ravel().round(4).tolist()
    # Noeuds independants : chacun tourne autour de son origine de repos (tous celle du noeud 0 pour une peau rigide).
    rest = [binds[0]] * 30 if rigid_skin else list(binds[:places])
    return {"images": count, "matrices": frames, "cadence": cadence(anim, count, entries), "corps": body, "suivis": moved, "relatives": relatives, "fixes": fixes, **rest_fields(rest, [-1] * len(rest))}


def set_nodes(mesh, entries):
    """Noeuds nommes *_sa_ d'un decor : table de fin de fichier, dans l'ordre des noeuds apres ses 3 premiers mots de tete."""
    d, batches, index, binds, _ = prop_nodes(mesh, entries)
    tail = d[batches[-1]["end"]:]
    found = list(re.finditer(rb"([A-Za-z0-9_]{3,})\0", tail))
    names = [m.group(1).decode("latin1").lower() for m in found][:len(binds)]
    # Table des noeuds (FUN_009deb10 : 32 octets par noeud, dans l'ordre des noeuds). Un decor a squelette (rideau de
    # douche de set_bathroom : os de 84 octets avant la table) a d'autres noms avant elle : on prend le premier nom d'ou
    # partent autant de cases de 32 octets valides que de noeuds (un octet de donnees colle parfois au premier nom :
    # "i_land_" de set_bridgetz2, d'ou les departs essayes dans le nom).
    def table(found):
        for m in found:
            for at in range(m.start(), m.end()):
                cases = [tail[at + 32 * k:at + 32 * k + 32] for k in range(len(binds))]
                slots = [c.split(b"\0")[0] for c in cases]
                # Un nom peut commencer par un chiffre (2hatch_sa_ de set_diner), pas le premier de la table ; chaque case
                # finit par des zeros (sinon "zw", morceau de donnees de set_rearprojection, passait pour un nom).
                if re.match(rb"[A-Za-z_]", slots[0]) and all(re.fullmatch(rb"[A-Za-z0-9_]+", n) and len(c) == 32 and not c[len(n):].strip(b"\0") for n, c in zip(slots, cases)):
                    return [n.decode("latin1").lower() for n in slots]
        return None
    names = table(found) or names
    # Les vitres sont rangees en fin de fichier, sans noeud propre : celle qui tient dans une piece mobile la suit.
    boxes = {}
    for b, node in zip(batches, index):
        if 0 <= node < len(names) and names[node].endswith("_sa_") and not b["alpha"]:
            low, high = b["positions"].min(0), b["positions"].max(0)
            old = boxes.get(node)
            boxes[node] = (np.minimum(low, old[0]), np.maximum(high, old[1])) if old else (low, high)
    index = list(index)
    for i, b in enumerate(batches):
        if b["alpha"] and not (0 <= index[i] < len(names) and names[index[i]].endswith("_sa_")):
            for node, (low, high) in boxes.items():
                if (b["positions"].min(0) >= low - 0.05).all() and (b["positions"].max(0) <= high + 0.05).all():
                    index[i] = node
                    break
    return batches, index, binds, names


FLOORS = {}


def floor_triangles(mesh, entries):
    """Triangles tournes vers le haut du decor, ranges par case de 1 m : le sol sur lequel marchent les acteurs."""
    if mesh not in FLOORS:
        grid = {}
        for b in msh.load(mesh, entries):
            if b["cache"]:
                continue
            p = b["positions"].astype(np.float64)
            t = b["indices"].reshape(-1, 3)
            a, u, v = p[t[:, 0]], p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]
            n = np.cross(u, v)
            up = np.abs(n[:, 2]) > 0.7 * (np.linalg.norm(n, axis=1) + 1e-12)
            for i in np.nonzero(up)[0]:
                tri = np.array([a[i], a[i] + u[i], a[i] + v[i]])
                low, high = np.floor(tri[:, :2].min(0)).astype(int), np.floor(tri[:, :2].max(0)).astype(int)
                for gx in range(low[0], high[0] + 1):
                    for gy in range(low[1], high[1] + 1):
                        grid.setdefault((gx, gy), []).append(tri)
        FLOORS[mesh] = grid
    return FLOORS[mesh]


def floor_height(grid, x, y, top):
    """Plus haut sol sous (x, y) qui ne depasse pas top, ou None."""
    best = None
    for a, b, c in grid.get((int(np.floor(x)), int(np.floor(y))), []):
        d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(d) < 1e-9:
            continue
        l1 = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / d
        l2 = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / d
        l3 = 1 - l1 - l2
        if min(l1, l2, l3) >= -1e-4:
            z = l1 * a[2] + l2 * b[2] + l3 * c[2]
            if z <= top and (best is None or z > best):
                best = z
    return best


WALK_FLOORS = {}


# Sols des decors de mods (phase 3 du modding) : nom du modele -> (sol de marche comme msh.walk_floor ou None = plat, triangles
# a plat dessines), donnes par vue3d.Vue.sol_mesh.
SOLS_MODS = {}


def walk_floor(mesh, entries):
    """Sol de marche du decor (msh.walk_floor), garde en memoire."""
    if mesh in SOLS_MODS:
        return SOLS_MODS[mesh][0]
    if mesh not in WALK_FLOORS:
        WALK_FLOORS[mesh] = msh.walk_floor(msh.read(mesh, entries))
    return WALK_FLOORS[mesh]


VISIBLE_FLOORS = {}


def visible_floor(mesh, entries):
    """Triangles a plat (|normale z| > 0,9) des lots dessines du decor (sans les noeuds invisibles), gardes en memoire :
    le sol que l'on voit, pour l'exception SOL_VISIBLE de vue3d.py."""
    if mesh in SOLS_MODS:
        return SOLS_MODS[mesh][1]
    if mesh not in VISIBLE_FLOORS:
        found = []
        for b in msh.batches(msh.read(mesh, entries)):
            if b.get("cache"):
                continue
            t = b["positions"].astype(np.float64)[b["indices"].reshape(-1, 3)]
            n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
            size = np.linalg.norm(n, axis=1)
            flat = (size > 1e-9) & (np.abs(n[:, 2]) > 0.9 * np.where(size > 0, size, 1))
            found.append(t[flat])
        VISIBLE_FLOORS[mesh] = np.concatenate(found) if found else np.zeros((0, 3, 3))
    return VISIBLE_FLOORS[mesh]


def visible_floor_at(tris, x, y, ref, reach=0.15):
    """Hauteur du sol visible sous (x, y) : surface a plat la plus haute a moins de reach du sol de marche ref ; aucune =
    ref."""
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    def side(p, q):
        return (p[:, 0] - x) * (q[:, 1] - y) - (p[:, 1] - y) * (q[:, 0] - x)
    s1, s2, s3 = side(a, b), side(b, c), side(c, a)
    hit = np.nonzero(((s1 <= 0) & (s2 <= 0) & (s3 <= 0)) | ((s1 >= 0) & (s2 >= 0) & (s3 >= 0)))[0]
    if not len(hit):
        return ref
    n = np.cross(b[hit] - a[hit], c[hit] - a[hit])
    z = a[hit, 2] - ((x - a[hit, 0]) * n[:, 0] + (y - a[hit, 1]) * n[:, 1]) / n[:, 2]
    z = z[np.abs(z - ref) <= reach]
    return float(z.max()) if len(z) else ref


_SOLS = {}


def ground_paths(timeline, mesh, entries, visible=False):
    """Voir _ground_paths. Resultat garde en memoire (chargement plus rapide, 2026-11-11) : il ne depend que du decor et
    des pas, identiques d'une ouverture a l'autre (simulations gardees par flm.cast_timeline). Les listes recues sont
    remplies sur place, comme avant. visible : acteurs poses sur le sol que l'on voit (exception SOL_VISIBLE de vue3d.py)."""
    import copy, json
    try:
        cle = (mesh, json.dumps(timeline, sort_keys=True, default=str)) + (("visible",) if visible else ())
    except (TypeError, ValueError):
        return _ground_paths(timeline, mesh, entries, visible)
    if cle not in _SOLS:
        import memoire_disque
        garde = memoire_disque.lire_objet("sol", cle)
        if garde is None:
            garde = copy.deepcopy(_ground_paths(copy.deepcopy(timeline), mesh, entries, visible))
            memoire_disque.ecrire_objet("sol", cle, garde)
        _SOLS[cle] = garde
        while len(_SOLS) > 60:
            _SOLS.pop(next(iter(_SOLS)))
    for steps, faits in zip(timeline, copy.deepcopy(_SOLS[cle])):
        steps[:] = faits
    return timeline


def _ground_paths(timeline, mesh, entries, visible=False):
    """Le jeu pose les acteurs sur le sol de marche du decor (FUN_00a3c720 -> FUN_00973350 : z = FUN_0097f880, sauf
    commande above_ground) : la hauteur des noeuds et des trajets n'est pas lue. Sol = maillage dedie du .msh, triangle
    le plus haut sous les pieds (msh.floor_at), sans limite de hauteur : 003_enter_with_axe, dessine a z = 0, entre par le
    trottoir du bar a 0,6 m puis descend ses marches. Pour chaque trajet, hauteur en 65 points regulierement espaces le
    long de la courbe (comme along() de la vue). visible (correction propre au logiciel, vue3d.SOL_VISIBLE) : hauteur du
    sol dessine sous le meme point (visible_floor_at) au lieu du sol de marche."""
    try:
        floor = walk_floor(mesh, entries)
        seen = visible_floor(mesh, entries) if visible else None
    except (KeyError, ValueError, IndexError, struct.error):
        return timeline
    def floor_at(x, y):
        z = msh.floor_at(floor, x, y)
        return visible_floor_at(seen, x, y, z) if visible else z
    for steps in timeline:
        for step in steps:
            if "trajet" not in step:
                # Animation : le jeu place l'acteur au noeud plus le deplacement propre (FUN_00a43310), puis remplace
                # z par le sol sous ce point (017_fem_smoke : noeuds a 0,5 m, rue a 0 ; escaliers du saloon : le sol monte
                # marche par marche sous walk_stairs_up). Memes points que poseAt de la vue (k de 0 a 1).
                if "position" not in step:
                    continue
                if step.get("interpole"):
                    # Hauteur du noeud du fichier, puis l'animation la deplace (fz), sans recalage au sol (flm "interpole").
                    fz = (step.get("deplacement") or (0, 0, 0))[2]
                    step["sol"] = [round(float(step["position"][2] + fz * k), 3) for k in np.linspace(0, 1, 65)]
                    continue
                x0, y0 = step["position"][0], step["position"][1]
                ox, oy, _, oh = step.get("decalage") or (0, 0, 0, 0)
                fx, fy = (step.get("deplacement") or (0, 0))[:2]
                c, sn = math.cos(step.get("cap", 0)), math.sin(step.get("cap", 0))
                h = step.get("cap", 0) + oh
                ch, sh = math.cos(h), math.sin(h)
                heights = []
                for k in np.linspace(0, 1, 65):
                    x = x0 + c * ox - sn * oy + (ch * fx - sh * fy) * k
                    y = y0 + sn * ox + c * oy + (sh * fx + ch * fy) * k
                    heights.append(round(floor_at(x, y), 3))
                step["sol"] = heights
                continue
            p = np.array(step["trajet"], dtype=np.float64)
            ts = np.linspace(0, 1, 129)[:, None]
            curve = (1 - ts) ** 3 * p[0] + 3 * (1 - ts) ** 2 * ts * p[1] + 3 * (1 - ts) * ts ** 2 * p[2] + ts ** 3 * p[3]
            run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(curve, axis=0), axis=1))])
            heights = []
            for want in np.linspace(0, run[-1], 65):
                x, y, _ = curve[min(np.searchsorted(run, want), 128)]
                heights.append(round(floor_at(x, y), 3))
            step["sol"] = heights
    for steps in timeline:
        smooth_floor(steps)
    return timeline


def smooth_floor(steps, T=0.16, dt=1 / 60):
    """Hauteur lissee comme le jeu : FUN_00a3d580 ne pose pas z = sol directement, il le poursuit avec FUN_00415910(sol, 0,
    160 ms) a chaque image : polynome de degre 4 parti de la hauteur et de la vitesse actuelles, arrive au sol a vitesse et
    acceleration nulles en 160 ms (a = 6d - 3w, b = 3w - 8d, c = 3d - w, w = v0 T). Les marches de 20 cm deviennent une descente
    douce (2_enter_carry, 2_enter_cold). Pas de 1/60 s : releve du jeu (cave.txt, bp 00A3D8FB) = ce modele a 1,4 cm pres (2,07 cm de marche par image, 1,24 m/s). Premier pas : pose directe (+0x50 = -11111, FUN_00413780). Les pas "interpole"
    (FUN_00a3d330) ne sont pas lisses ; la poursuite repart de leur hauteur."""
    timed = [st for st in steps if st.get("sol") and "debut" in st]
    if not timed:
        return
    def raw(t):
        cur = timed[0]
        for st in timed:
            if st["debut"] <= t:
                cur = st
        n = len(cur["sol"]) - 1
        k = min(max((t - cur["debut"]) / max(cur.get("fin", cur["debut"]) - cur["debut"], 1e-3), 0.0), 1.0)
        return float(np.interp(k * n, np.arange(n + 1), cur["sol"])), cur
    t0, t1 = timed[0]["debut"], max(st.get("fin", st["debut"]) for st in timed)
    times = np.arange(t0, t1 + dt, dt)
    x, v, out = None, 0.0, []
    for t in times:
        target, cur = raw(t)
        if x is None or cur.get("interpole"):
            x, v = target, 0.0
        else:
            d, w = target - x, v * T
            if abs(d) > 1e-4 or abs(v) > 1e-4:
                a, b, c = 6 * d - 3 * w, 3 * w - 8 * d, 3 * d - w
                u = dt / T
                x, v = x + w * u + a * u * u + b * u ** 3 + c * u ** 4, (w + 2 * a * u + 3 * b * u * u + 4 * c * u ** 3) / T
        out.append(x)
    out = np.array(out)
    for st in timed:
        if st.get("interpole"):
            continue
        n = len(st["sol"]) - 1
        ts = st["debut"] + np.linspace(0, 1, n + 1) * (st.get("fin", st["debut"]) - st["debut"])
        st["sol"] = [round(float(z), 3) for z in np.interp(ts, times, out)]


def node_bits(mesh, entries, count):
    """Bit du masque d'acteur de chaque noeud du decor (champ +0x2c du noeud, lu par FUN_00a46cf0 -> FUN_009850c0) :
    son numero par defaut (FUN_00a4aee9), remplace par les etiquettes du .inf "[smi:noeud,bit]" (FUN_009dab70 ; "[sli:"
    dans l'autre mode du jeu, DAT_0105be08 nul, celui sans eclairage precalcule a 2 textures). Verifie sur les scenes du jeu :
    vault_enter (bit 3 = coffre, noeud 4 de set_wwbank), prisons et ascenseurs de la mairie ; bar et rue Far West sans smi."""
    import meteo
    bits = list(range(count))
    for a, b in re.findall(r"\[smi:\s*(-?\d+)\s*,\s*(-?\d+)\s*\]", meteo.tags(mesh, entries)):
        a, b = int(a), int(b)
        if 0 <= a < count and b >= 0:
            bits[a] = b
    return bits


# Exception PROPRE AU LOGICIEL (correction d'un bug du jeu, demandee par l'utilisateur le 2026-11-17) : noeuds du decor qui
# jouent leur piste en miroir. La double porte de set_municipal a deux noeuds du meme nom door_sa_ (2 : charniere a gauche,
# x -0,919 ; 3 : charniere a droite, x 0,961, repos tourne de 180 degres) : le jeu leur donne la meme piste (FUN_009850c0,
# recherche par nom), la meme rotation de +96 degres autour de chaque charniere ; la porte gauche s'ouvre vers l'interieur,
# la droite vers la rue (door_opening, door_closing...). Le miroir (symetrie dans l'epaisseur de la porte, axe y local) les
# ouvre toutes deux vers l'interieur.
# SEULEMENT si la piste ferait sortir le battant vers la rue : rotation monde autour de z (a l'image ou elle est la plus
# grande) du signe donne (+1 pour la porte droite). angry_protest reglage Hache (meme jour) : axe_door_right.anm, faite
# pour la porte droite (masque 0x8 = noeud 3), l'ouvre de -75 degres, vers l'interieur ; le miroir systematique la
# retournait vers la rue.
MIRRORED_SET_NODES = {"set_municipal.msh": {3: 1}}
_MIRROR_Y = np.diag([1.0, -1.0, 1.0, 1.0])


def _charger_portes_decor():
    """portes_decor.json (portes_decor.py) : {modele du decor: {animation: {"masque": ...}}}."""
    import json
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "portes_decor.json"), encoding="utf-8") as f:
            return {m.lower(): {a: v["masque"] for a, v in anims.items()} for m, anims in json.load(f).items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


# Pieces de meme nom jouees sans masque (regle du logiciel, portes_decor.py) : une animation que la scene ne restreint a
# aucune piece (tous les bits) ne va qu'a celles que les autres scenes du decor lui donnent le plus souvent. carry_around
# (set_alleyway) : only_door_open_lft ouvrait les trois door_sa_, celle de droite vers l'interieur (comme le jeu).
PORTES_DECOR = _charger_portes_decor()
_TOUS_BITS = (1 << 64) - 1


def masque_pieces(mesh, anim, allowed):
    """Masque des pieces du decor pour une animation : celui de la scene, ou celui de PORTES_DECOR s'il les prend toutes."""
    # Decors a pieces en miroir (MIRRORED_SET_NODES, double porte de la mairie) : les deux battants s'ouvrent ensemble, voulu.
    if (mesh or "").lower() in MIRRORED_SET_NODES:
        return allowed
    if allowed == -1 or allowed >= _TOUS_BITS:
        return PORTES_DECOR.get((mesh or "").lower(), {}).get(anim, allowed)
    return allowed


def _set_node_frames(bind, positions, angles, mirror=0):
    """Matrices monde par image d'un noeud du decor anime (rotation autour de son repos). mirror (+1/-1) : la piste est jouee
    en miroir (MIRRORED_SET_NODES) si sa plus grande rotation monde autour de z a ce signe."""
    inverse = np.linalg.inv(bind)
    keys = []
    for pos, ang in zip(positions, angles):
        key = np.eye(4)
        key[:3, :3] = euler(ang)
        key[:3, 3] = pos
        keys.append(key)
    worlds = [bind @ k @ inverse for k in keys]
    if mirror and worlds:
        turns = [math.atan2(w[1, 0], w[0, 0]) for w in worlds]
        peak = max(turns, key=abs)
        if abs(peak) > 0.05 and (peak > 0) == (mirror > 0):
            worlds = [bind @ (_MIRROR_Y @ k @ _MIRROR_Y) @ inverse for k in keys]
    return [w.T.ravel().round(4).tolist() for w in worlds]


def actor_set_tracks(timelines, mesh, entries):
    """Pieces du decor animees par les animations des acteurs (4854 usages : door_open_pull_rightside a une piste door_sa_,
    portes coulissantes, chaises...). Meme convention que les animations du decor (rotation autour du repos du noeud).
    Le decor du bar a trois door_sa_ : la scene donne a l acteur un masque des noeuds qu il anime (flm masque_decor, mots 30-32
    des noeuds de type 4 ; cpr : bit 27 = la porte du bar). timelines : pas de chaque acteur, pantin ou animal."""
    _, _, binds, names = set_nodes(mesh, entries)
    bits = node_bits(mesh, entries, len(names))
    by_name = {}
    for i, name in enumerate(names):
        if name.endswith("_sa_") or "_sa_" in name:
            by_name.setdefault(name, []).append(i)
    if not by_name:
        return []
    cache, out = {}, []
    for steps in timelines:
        for step in steps:
            anim = step.get("animation", "")
            if not anim.endswith(".anm") or anim not in entries:
                continue
            if anim not in cache:
                try:
                    tracks = anm_extras(msh.read(anim, entries))
                except (KeyError, ValueError, IndexError, struct.error):
                    tracks = {}
                cache[anim] = {n: tr for n, tr in tracks.items() if n in by_name}
            if not cache[anim]:
                continue
            allowed = masque_pieces(mesh, anim, step.get("decor", 0))
            nodes = {}
            for name, (positions, angles) in cache[anim].items():
                # Comme le jeu (FUN_009850c0) : chaque noeud du decor de ce nom prend la piste si son bit (node_bits) est dans le masque
                # de l acteur (tous par defaut, restreint par la scene : flm masque_decor).
                mirrored = MIRRORED_SET_NODES.get((mesh or "").lower(), {})
                for i in [j for j in by_name[name] if allowed >> bits[j] & 1]:
                    nodes[i] = _set_node_frames(binds[i], positions, angles, mirrored.get(i, 0))
            if nodes:
                out.append({"debut": step["debut"], "noeuds": nodes, "cadence": cadence(step["animation"], max(len(f) for f in nodes.values()), entries),
                            "repos": {i: np.asarray(binds[i]).T.ravel().round(5).tolist() for i in nodes}})
    return out


def skin_offset(b):
    """Debut des poids d'un lot a peau (20 octets par sommet : 4 poids, 4 os) : apres ses sommets, et apres son eclairage
    precalcule (4 octets par sommet) si le type a le bit 0x100 (rideau de douche de set_bathroom : type 0x10171)."""
    return b["end"] + (len(b["raw"]) * 4 if b["kind"] & 0x100 else 0)


def set_skeleton(mesh, entries):
    """Squelette d'un decor (rideau de douche de set_bathroom : 56 os, root...) : dans la fin du fichier, un nombre puis
    des blocs de 84 octets comme ceux des objets (prop_skeleton), cherche la ou ils commencent. [] sans squelette."""
    d = msh.read(mesh, entries)
    batches = msh.batches(d)
    if not batches or not any(b["kind"] & 0x10000 for b in batches):
        return []
    tail = batches[-1]["end"]
    for q in range(tail, len(d) - 8 - 84):
        count = struct.unpack_from("<I", d, q + 4)[0]
        if not 0 < count <= 64 or q + 8 + count * 84 > len(d) or struct.unpack_from("<i", d, q + 8 + 32)[0] != -1:
            continue
        bones, ok = [], True
        for k in range(count):
            at = q + 8 + 84 * k
            name, parent = d[at:at + 32].split(b"\0")[0], struct.unpack_from("<i", d, at + 32)[0]
            if not re.fullmatch(rb"[A-Za-z_][A-Za-z0-9_]*", name) or not -1 <= parent < k:
                ok = False
                break
            values = np.array(struct.unpack_from("<12f", d, at + 36), dtype=np.float64).reshape(4, 3)
            matrix = np.eye(4)
            matrix[:3, :3], matrix[:3, 3] = values[:3].T, values[3]
            bones.append((name.decode(), parent, matrix))
        if ok:
            return bones
    return []


def set_skin_parts(mesh, entries):
    """Lots a peau d'un decor (bit 0x10000 du type) : dessines comme un objet anime, avec leurs os et leurs poids."""
    d = msh.read(mesh, entries)
    batches = msh.batches(d)
    masks = msh.hide_fields(d, batches)
    parts = []
    for b, mask in zip(batches, masks):
        if not b["kind"] & 0x10000 or b["cache"]:
            continue
        count = len(b["raw"])
        table = np.frombuffer(d, dtype=np.dtype([("w", "<f4", 4), ("b", "u1", 4)]), count=count, offset=skin_offset(b))
        parts.append({**msh.light_fields(b), "materiau": b["material"], "alpha": b["alpha"], "positions": b["positions"].ravel().round(msh.position_digits([x["positions"] for x in batches])).tolist(),
                      "uvs": b["uvs"].ravel().round(4).tolist(), "indices": b["indices"].tolist(), "os": table["b"].ravel().tolist(),
                      "poids": table["w"].ravel().round(4).tolist(), "montre_si": mask[0], "cache_si": mask[1]})
    return parts


def set_skin_tracks(steps, mesh, entries):
    """Animations du decor (acteur de type 15, flm.set_steps) qui animent son squelette : le bloc de l'.anm qui a autant
    d'os (shower_close_curtain.anm : bloc 1, 56 os), chaine des os dans le repere du decor (verifie : le 1er os tombe sur
    son repos), matrices de peau = pose x repos^-1 par image."""
    bones = set_skeleton(mesh, entries)
    if not bones:
        return []
    inverse = [np.linalg.inv(b[2]) for b in bones]
    out = []
    for step in steps:
        anim = step.get("animation")
        if not anim or anim not in entries:
            continue
        data = msh.read(anim, entries)
        block = None
        for role in range(max(data[4], 1)):
            try:
                found = parse_anm(data, role)
            except (struct.error, IndexError, ValueError):
                break
            if len(found["angles"]) == len(bones):
                block = found
                break
        if block is None:
            continue
        frames = []
        for f in range(block["images"]):
            world, flat = [], []
            for i, (_, parent, _) in enumerate(bones):
                local = np.eye(4)
                local[:3, :3] = euler(block["angles"][i][f])
                local[:3, 3] = block["positions"][i][f] if block["positions"][i] is not None else block["offsets"][i]
                world.append(local if parent < 0 else world[parent] @ local)
                flat += (world[i] @ inverse[i]).T.ravel().round(4).tolist()
            frames.append(flat)
        out.append({"debut": step["debut"], "animation": anim, "images": len(frames), "matrices": frames, "cadence": cadence(anim, len(frames), entries)})
    return out


def set_tracks(steps, mesh, entries):
    """Pour chaque animation du decor : {noeud: matrices par image}, autour de la position de repos du noeud."""
    _, _, binds, names = set_nodes(mesh, entries)
    bits = node_bits(mesh, entries, len(names))
    out = []
    for step in steps:
        if "animation" not in step or step["animation"] not in entries:
            continue
        tracks = anm_extras(msh.read(step["animation"], entries))
        nodes = {}
        mirrored = MIRRORED_SET_NODES.get((mesh or "").lower(), {})
        # Comme actor_set_tracks (FUN_009850c0) : seuls les noeuds dont le bit est dans le masque du decor (flm.set_steps).
        # REGLE DEDUITE (2026-12-15), pas lue pour l'acteur de type 15. Sauf les decors en miroir (double porte de la mairie) :
        # door_opening y pose 0x4 (battant gauche seul), les deux battants restent ouverts ensemble comme valide le 2026-11-17.
        allowed = -1 if (mesh or "").lower() in MIRRORED_SET_NODES else masque_pieces(mesh, step["animation"], step.get("decor", -1))
        for i, name in enumerate(names):
            if name in tracks and allowed >> bits[i] & 1:
                nodes[i] = _set_node_frames(binds[i], *tracks[name], mirrored.get(i, 0))
        if nodes:
            # Repos de chaque noeud : la vue melange deux images en slerp autour de l'origine du noeud (comme le jeu).
            out.append({"debut": step["debut"], "noeuds": nodes, "cadence": cadence(step["animation"], max(len(f) for f in nodes.values()), entries),
                            "repos": {i: np.asarray(binds[i]).T.ravel().round(5).tolist() for i in nodes}})
    return out


def prop_tracks(timeline, meshes, entries, owners=None):
    """Pour chaque accessoire de la scene (meshes : son modele, dans l'ordre des accessoires ; plusieurs verres d'un meme
    modele sont des objets distincts) : ses pas, pris aux animations d'acteurs qui l'animent. owners : place dans le
    deroulement de l'acteur qui le porte (flm.prop_holders). Sans animation, pas de place connue."""
    tables, single = {}, {}
    for m in set(meshes):
        # Certains objets n'ont pas de geometrie lisible : ils ne doivent pas priver la scene de ses acteurs.
        try:
            nodes = prop_nodes(m, entries)
            tables[m] = set(nodes[4])
            single[m] = len(nodes[3]) == 1
        except (KeyError, TypeError, ValueError, IndexError, struct.error):
            pass
    items = [k for k, m in enumerate(meshes) if m in tables]
    out = {k: [] for k in items}
    # Les autres acteurs qui animent un morceau du meme objet (portiere arriere, passager) : leurs pas a part.
    others = {k: [] for k in items}
    # Acteur qui porte chaque objet d'apres la scene (flm.prop_holders) ; a defaut, le premier qui l'anime.
    known = {k: r for k, r in (owners or {}).items() if k in out and r is not None}
    owner = {k: r for k, r in known.items() if not isinstance(r, list)}
    primary = {}

    def holder_at(k, t):
        # Porteur fixe, ou porteur au fil de la prise [(debut, place)] : le dernier accroche avant ce pas.
        who = known[k]
        if not isinstance(who, list):
            return who
        current = None
        for start, place, *_ in who:
            if start <= t + 0.05:
                current = place
        return current

    def holders_at(k, t):
        # Tous les porteurs a cet instant (flm : un accrochage ne decroche pas le porteur precedent).
        who = known[k]
        if not isinstance(who, list):
            return {who}
        current = set()
        for start, place, *rest in who:
            if start <= t + 0.05:
                current = set(rest[0]) if rest else {place}
        return current
    # Plusieurs porteurs a la fois : l'objet est porte par le premier dont une animation a la piste du noeud qui porte sa place
    # (carrosserie, placed_node : FUN_00a46cf0 pose l'objet sur ce noeud), meme si un autre anime une portiere avant lui.
    # 035_coach_pull_up : les passagers n'ont que les portieres, le conducteur la caisse, les roues et l'attelage.
    for k in known:
        if not isinstance(known[k], list) or not any(len(rest[0]) > 1 for _, _, *rest in known[k] if rest):
            continue
        try:
            lus = prop_nodes(meshes[k], entries)
            place = placed_node(meshes[k], entries, lus)
            corps = lus[4][place] if place is not None and place < len(lus[4]) else None
        except (KeyError, TypeError, ValueError, IndexError, struct.error):
            corps = None
        if corps is None:
            continue
        for actor, steps in enumerate(timeline):
            # Memes conditions que plus bas : porteur au debut du pas ou accroche pendant, et plusieurs porteurs a cet instant.
            if any(len(holders_at(k, s["debut"])) > 1 and (actor in holders_at(k, s["debut"]) or any(p == actor and s["debut"] < start < s["fin"] for start, p, *_ in known[k]))
                   and s["animation"] in entries and corps in anm_extras(msh.read(s["animation"], entries)) for s in steps):
                primary[k] = actor
                break
    # Les objets portes d'abord : ils prennent les noeuds *_ca_ de leur porteur avant les objets sans porteur.
    order = sorted(items, key=lambda k: k not in known)
    names = {}
    for actor, steps in enumerate(timeline):
        for i, step in enumerate(steps):
            animation = step["animation"]
            if animation not in names:
                # Une animation citee par la scene peut manquer dans les fichiers du jeu (talk_a.anm d'un figurant de
                # barstool_seated) : elle n'anime aucun objet, au lieu de vider toute la scene.
                names[animation] = set(anm_extras(msh.read(animation, entries))) if animation in entries else set()
            wanted = names[animation]
            if not wanted:
                continue
            # Chaque noeud *_ca_ d'une animation ne sert qu'a un objet (deux armes gun_ca_), mais une animation peut animer
            # plusieurs objets par des noeuds differents (bar_brmn_pour_whsky : glass_ca_ et bottle_ca_).
            claimed = set()
            for k in order:
                mesh = meshes[k]
                table = tables[mesh]
                if k in known:
                    # Objet accroche a un acteur : il ne suit que les animations de son porteur (deux armes au meme noeud
                    # gun_ca_, un verre par buveur de group_drinking).
                    # Porteur au debut du pas, ou accroche pendant le pas (le barman prend le 2e verre de glass_comedy au
                    # milieu de com_glass_barman_swap) : l'objet suit cette animation.
                    gained = isinstance(known[k], list) and any(place == actor and step["debut"] < start < step["fin"] for start, place, *_ in known[k])
                    holding = holders_at(k, step["debut"])
                    if (actor in holding or gained) and table & wanted:
                        claimed |= table & wanted
                        # Plusieurs porteurs a la fois (vehicule accroche a tous ses occupants) : le premier dont une animation
                        # l'anime le porte ; les animations des autres n'animent que leurs morceaux (portiere du passager de
                        # medics_arrive : l'ambulance passait sur l'animation du passager, puis le suivait).
                        if len(holding) > 1 and primary.setdefault(k, actor) != actor:
                            others[k].append({"animation": animation, "debut": step["debut"], "fin": step["fin"]})
                            continue
                        after = steps[i + 1] if i + 1 < len(steps) else step
                        out[k].append({**step, "suivante": after["position"], "cap_suivant": after["cap"], "porteur": actor})
                    continue
                if not table & wanted - claimed:
                    continue
                claimed |= table & wanted
                if table & wanted and single.get(mesh):
                    # Objet d'un seul morceau passe de main en main (le bebe d'admire_baby : pris ensemble, puis berce par
                    # l'actrice) : il suit chaque animation qui l'anime, la derniere commencee l'emportant. Une animation
                    # jouee a deux n'est gardee qu'une fois, celle du 1er emplacement (repere de la piste).
                    if not any(o["animation"] == animation and o["debut"] == step["debut"] and o.get("emplacement", 0) <= step.get("emplacement", 0) for o in out[k]):
                        out[k] = [o for o in out[k] if not (o["animation"] == animation and o["debut"] == step["debut"])]
                        after = steps[i + 1] if i + 1 < len(steps) else step
                        out[k].append({**step, "suivante": after["position"], "cap_suivant": after["cap"], "porteur": actor})
                    continue
                if owner.get(k, actor) == actor:
                    owner[k] = actor
                    after = steps[i + 1] if i + 1 < len(steps) else step
                    out[k].append({**step, "suivante": after["position"], "cap_suivant": after["cap"], "porteur": actor})
                else:
                    others[k].append({"animation": animation, "debut": step["debut"], "fin": step["fin"]})
    return [{"mesh": meshes[k], "objet": k, "pas": sorted(p, key=lambda s: s["debut"]), "autres": sorted(others[k], key=lambda s: s["debut"])} for k, p in out.items() if p]


def scene_animations(flm, entries):
    """Animations citees par la scene ; celles de repos d'abord."""
    names = sorted({m.decode("latin1").lower() for m in re.findall(rb"[A-Za-z0-9_]+\.anm", msh.read(flm, entries))})
    return [n for n in names if n in entries]


def aging(age):
    """Part du vieillissement selon l'age en annees (fiche d'acteur du film +4), comme le jeu (MoviesSE.exe
    FUN_009d63a0) : rien avant 30 ans (ni avant 18), (age - 30) x 0,025 ensuite, plein a 70 ans. Elle dose le bloc 2
    des sommets du .hd (FUN_009db5f0) et la peau _old.dds (FUN_00a1a0a0, opacite x 255)."""
    if age < 18:
        return 0.0
    return max(0.0, min(1.0, (min(age, 70.0) - 30.0) * 0.025))


def weight(value):
    """Part du poids selon la fiche d'acteur du film (+0xC, de 60 a 100), comme le jeu (FUN_009d6470) :
    (valeur - 60) x 0,025, bornee de 0 a 1. Elle dose le bloc 1 des sommets du .hd."""
    return max(0.0, min(1.0, (min(max(value, 60.0), 100.0) - 60.0) * 0.025))


def chest(value):
    """Part de la poitrine (fiche d'acteur du film +0x10), comme le jeu (FUN_009d6530) : bornee de 0 a 1."""
    return max(0.0, min(1.0, float(value)))


def relook_age(base, spec):
    """Curseurs Age et Poids de la salle de relookage (cle d'acteur "vieillir" et "grossir", de 0 a 1), comme le jeu
    (MoviesSE.exe FUN_00436c00, salle de l'extension) : ils partent de l'age et du poids propres de l'acteur et ne font
    que vieillir et grossir : age + (70 - age) x curseur, borne a 70 ans ; poids + (100 - poids) x curseur, borne a 100.
    base = (age, poids, ...) -> meme tuple avec les deux premieres valeurs ajustees."""
    years, value = float(base[0]), float(base[1])
    s = spec.get("vieillir") or 0
    if s:
        years = min(70.0, years + (70.0 - years) * float(s))
    s = spec.get("grossir") or 0
    if s:
        value = min(100.0, value + (100.0 - value) * float(s))
    return (years, value) + tuple(base[2:])


MORPHS = {}


def morph_blocks(mesh, entries):
    """Formes du poids d'un modele (corps cos_*.msh, pieces acc_*), dans son .inf (Data\\Meshes\\ExtraInfo) :
    enregistrement de type 1 (CMorphBodyPart, FUN_00a72d60), nombre de sommets puis 3 blocs de nombre x 6 flottants
    (position, normale) : base, ecart "gros" (_fat), ecart "muscle" (_enh), sommets dans l'ordre des lots du .msh
    (construits par FUN_00a6b520). None sans formes."""
    if mesh in MORPHS:
        return MORPHS[mesh]
    found = None
    # Modele d'un mod (msh.ModMsh) : ses formes "poids" et "poitrine" (cles de forme du .glb), dans l'ordre de ses lots.
    if mesh in msh.VIRTUELS:
        MORPHS[mesh] = msh.read(mesh, entries).formes
        return MORPHS[mesh]
    inf = mesh[:-4] + ".inf"
    if mesh.endswith(".msh") and inf in entries:
        try:
            d = msh.read(inf, entries)
            q = 8
            for _ in range(struct.unpack_from("<I", d, 4)[0]):
                kind, size = struct.unpack_from("<2I", d, q)
                if kind == 1:
                    count = struct.unpack_from("<I", d, q + 8)[0]
                    found = np.frombuffer(d, "<f4", count * 18, q + 16).reshape(3, count, 6).astype(np.float64)
                    break
                q += size
        except (struct.error, ValueError):
            found = None
    MORPHS[mesh] = found
    return found


def morph_parts(parts, mesh, fat, enh, entries):
    """Deforme les lots d'un modele comme le jeu (FUN_009dbd30) : sommet = base + part du poids x ecart gros + part de
    la poitrine x ecart muscle (normales recalculees par la vue). Le jeu le fait pour le corps (FUN_00a6ac00) et pour
    les pieces marquees 8 a l'octet +0x21 de leur fiche du .cos (FUN_009d20c0). Modifie parts."""
    blocks = morph_blocks(mesh, entries)
    if blocks is None or not (fat or enh):
        return parts
    sizes = [len(p["positions"]) // 3 for p in parts]
    if sum(sizes) != blocks.shape[1]:
        return parts
    move = fat * blocks[1][:, :3] + enh * blocks[2][:, :3]
    at = 0
    digits = msh.position_digits([p["positions"] for p in parts])
    for p, n in zip(parts, sizes):
        p["positions"] = (np.array(p["positions"], dtype=np.float64).reshape(-1, 3) + move[at:at + n]).ravel().round(digits).tolist()
        at += n
    return parts


def morph_suffix(field):
    """"~gros:muscle" ajoute au nom d'un modele a deformer (vue3d.geometry), d'apres le champ "age/poids/yeux/poitrine"."""
    parts = str(field).split("/")
    fat = weight(age_fields(field)[1])
    enh = chest(parts[3]) if len(parts) > 3 and parts[3] else 0.0
    return f"~{fat:.3f}:{enh:.3f}" if fat or enh else ""


def age_fields(field):
    """Champ "age/poids/yeux" du nom d'un modele de tete (actor_view) -> (age en annees, poids). Un nombre seul : l'age."""
    parts = str(field).split("/")
    return float(parts[0]), float(parts[1]) if len(parts) > 1 and parts[1] else 60.0


def eye_colour(field):
    """Couleur des yeux du champ "age/poids/yeux" ; sans choix, la case 1 (bleu) des acteurs du jeu."""
    parts = str(field).split("/")
    return int(parts[2]) if len(parts) > 2 and parts[2].lstrip("-").isdigit() else 1


def face_vertices(d, field):
    """Sommets du visage comme le jeu (FUN_009db5f0) : bloc 0 + bloc 1 x poids + bloc 2 x age."""
    age, value = age_fields(field)
    blocks = np.frombuffer(d, dtype="<f4", count=996 * 6 * 3, offset=0x94).reshape(3, -1, 6)[:, :, :3]
    return blocks[0] + blocks[1] * weight(value) + blocks[2] * aging(age)


def head_parts(name, entries):
    """generic_head.msh donne les triangles et les textures ; le .hd donne les sommets de ce visage, dans le meme ordre."""
    name, age, *rest = name.split("|")
    makeup = [rest[0]] if rest and rest[0] else []
    body = rest[1] if len(rest) > 1 and rest[1] in entries else None
    hair = rest[2] if len(rest) > 2 else ""
    d = msh.read(name, entries)
    # Bloc 0 : le visage ; bloc 1 : deplacements dus au poids ; bloc 2 : dus a l'age (face_vertices).
    vertices = face_vertices(d, age)
    normals = np.frombuffer(d, dtype="<f4", count=996 * 6, offset=0x94).reshape(-1, 6)[:, 3:]
    # 5e champ du nom : expression du visage choisie par la scene (humeur).
    if len(rest) > 3 and rest[3][:1].isdigit():
        vertices, normals = face_expression(name, rest[3], vertices, normals, entries)
    # Yeux (iris, bouche, dents) : le jeu ajoute eyesold.dds aux deux lots des yeux (FUN_00a17070), seconde
    # texture fondue selon l'age comme la peau _old.dds : texture "eyes.dds|old<part>.png" (aged_eyes_png).
    old = round(aging(age_fields(age)[0]), 3)
    parts, at = [], 0
    generic = msh.read("generic_head.msh", entries)
    batches = msh.batches(generic)
    for b in batches:
        count = len(b["raw"])
        skin = b["material"].startswith("head_") and (name[:-3] + ".dds" in entries or stars.est_star(name))
        uvs, triangles = b["uvs"].copy(), b["indices"].reshape(-1, 3)
        if b["material"] == "eyes.dds" and not b["alpha"]:
            # Planche de 4 x 3 iris : la couleur n (couche 9) decale les iris de (n mod 4, n div 4) x 0,25 comme le jeu
            # (FUN_00a17250) ; sans choix, la case 1 (bleu) des acteurs du jeu.
            colour = eye_colour(age)
            uvs[:, 0] += (colour % 4) * 0.25
            uvs[:, 1] += (colour // 4) * 0.25
        elif b["material"] == "eyes.dds":
            # Bouche et dents (bas de la planche) ; les sommets au-dela de 1 retombent sur les iris : les paupieres, a ne pas dessiner.
            triangles = triangles[(uvs[triangles, 1] <= 1.0).all(axis=1)]
            # Bandes de cils (24 triangles, 2 a 9 mm devant la peau) posees sur le coin noir opaque de la planche
            # (u < 0,37, v 0,81-0,92) : invisibles en jeu (capture de 2_hard_conv), des ailes noires ici. On les retire.
            centre = uvs[triangles].mean(axis=1)
            triangles = triangles[~((centre[:, 0] < 0.4) & (centre[:, 1] > 0.75))]
        material = (f"{name}|{age}|{makeup[0] if makeup else ''}|{hair}.png" if hair else f"{name}|{age}{''.join('|' + m for m in makeup)}.png") if skin else f"eyes.dds|old{old}.png" if old > 0 and b["material"] == "eyes.dds" else b["material"]
        # sommet0 / sommets : place de ces sommets dans les 996 de la tete generique (le navigateur y deforme le visage).
        parts.append({"normales": normals[at:at + count].ravel().round(3).tolist(), "materiau": material, "alpha": False, "positions": vertices[at:at + count].ravel().round(4).tolist(), "uvs": uvs.ravel().round(4).tolist(), "indices": triangles.ravel().tolist(),
                      "sommet0": at, "sommets": count})
        # Le bas du cou suit le cou et le torse (poids de generic_head.msh), sinon il se detache du corps quand la tete tourne.
        if "os" not in add_skin(generic, b, parts[-1]):
            rigid_skin(parts[-1])
        head_bone(parts[-1])
        if body and b["material"].startswith("head_"):
            weld_neck(parts[-1], body, entries, name, age)
            neck_skirt(parts[-1])
        at += count
    return parts


FACE_RIG = {}


def face_rig(entries):
    """Squelette du visage de generic_facialskin.msh : 65 os (30 du corps puis 35 fa_*, enfants de la tete) et, pour
    ses 996 sommets (meme ordre que generic_head.msh et les .hd), 4 poids et 4 numeros d'os."""
    if "rig" not in FACE_RIG:
        d = msh.read("generic_facialskin.msh", entries)
        q, binds = d.find(b"root\0"), []
        while q + 84 <= len(d) and re.fullmatch(rb"[A-Za-z_][A-Za-z0-9_]*", d[q:q + 32].split(b"\0")[0]):
            values = np.array(struct.unpack_from("<12f", d, q + 36), dtype=np.float64).reshape(4, 3)
            matrix = np.eye(4)
            matrix[:3, :3], matrix[:3, 3] = values[:3].T, values[3]
            binds.append(matrix)
            q += 84
        skin = [np.frombuffer(d, dtype=np.dtype([("w", "<f4", 4), ("b", "u1", 4)]), count=len(b["raw"]), offset=b["end"]) for b in msh.batches(d)]
        FACE_RIG["rig"] = (binds, np.concatenate([s["w"] for s in skin]).astype(np.float64), np.concatenate([s["b"] for s in skin]).astype(int))
    return FACE_RIG["rig"]


# Masques d'os des canaux d'ambiance (FUN_00984560, numero de piste fa_ de fe_*.anm) : groupe 3 = yeux, sourcils,
# paupieres ; 4 = le reste ; 5 = groupe 3 sans les yeux (clignement).
FACE_EYES = {20, 21, 23, 24, 25, 26, 29, 31, 32, 33}


FACE_DATA = {}


def face_data(head, entries):
    """Ce qu'il faut au navigateur pour deformer lui-meme le visage (vue3d.html, faceDeform), sans charger une tete par
    expression : poses des 35 os fa_* pour chaque image de fe_<tete>.anm (angles x y z puis position, image 0 = repos),
    os de tete au repos et inverses des os fa_ au repos (generic_facialskin.msh), puis 4 os et 4 poids par sommet des
    996 de la tete generique. Meme calcul que face_expression (verifie sommet par sommet)."""
    head = base_head(head, entries)
    gender = "f" if "_f_" in head else "m"
    name = next((n for n in ("fe_" + head[5:-3] + ".anm", f"fe_{gender}_white_{'lady1' if gender == 'f' else 'joe'}.anm") if n in entries), None)
    if not name:
        return None
    if name not in FACE_DATA:
        binds, weights, bones = face_rig(entries)
        anim = parse_anm(msh.read(name, entries), 0)
        count = min(len(anim["angles"]), len(binds) - 30)
        poses = []
        for f in range(anim["images"]):
            frame = []
            for i in range(count):
                track = anim["positions"][i]
                position = track[f] if track is not None else anim["offsets"][i]
                frame += [round(float(v), 6) for v in anim["angles"][i][f]] + [round(float(v), 6) for v in position]
            poses.append(frame)
        FACE_DATA[name] = {"images": anim["images"], "os": count, "poses": poses,
                           "tete": [round(float(v), 6) for v in np.asarray(binds[29]).T.ravel()],
                           "inverses": [round(float(v), 6) for i in range(count) for v in np.linalg.inv(binds[30 + i]).T.ravel()],
                           "poids": weights.ravel().round(5).tolist(), "osv": bones.ravel().tolist()}
    return FACE_DATA[name]


def face_expression(head, expression, vertices, normals, entries):
    """Expression du visage (fclexp des scenes, 0 _NONE_ a 52) : image `expression` de fe_<tete>.anm, 35 pistes pour les
    os fa_* (image 0 = repos). Chaque os bouge par rapport a la tete au repos ; on deforme les sommets au repos, que
    l'os de tete du corps emporte ensuite. Liste des noms dans MoviesSE.exe (FUN_00a32bb0), appliquee par FUN_00a304f0."""
    head = base_head(head, entries)
    gender = "f" if "_f_" in head else "m"
    name = next((n for n in ("fe_" + head[5:-3] + ".anm", f"fe_{gender}_white_{'lady1' if gender == 'f' else 'joe'}.anm") if n in entries), None)
    # Plusieurs expressions a la fois, "e:p+e:p", dans l'ordre du jeu (FUN_00a321d0) : sequence .fan (et celle qui s'efface),
    # humeur fclexp (et celle qui s'efface), puis les 4 canaux d'ambiance (FUN_00a30990).
    wanted = []
    groups = {"3": lambda i: i in FACE_EYES, "4": lambda i: i not in FACE_EYES, "5": lambda i: i in FACE_EYES and i not in (20, 21)}
    for item in str(expression).split("+"):
        item, _, group = item.partition("@")
        number, _, weight = item.partition(":")
        weight = float(weight) if weight else 1.0
        if number.strip().isdigit() and int(number) and weight > 0:
            wanted.append((int(number), weight, groups.get(group)))
    if not name or not wanted:
        return vertices, normals
    binds, weights, bones = face_rig(entries)
    anim = parse_anm(msh.read(name, entries), 0)
    moves = [np.eye(4) for _ in binds]
    for i in range(min(len(anim["angles"]), len(binds) - 30)):
        # Poids du noeud : la pose va du repos (image 0) a l'expression pleine.
        rest = np.array(anim["angles"][i][0])
        rotation = quat_of(euler(rest))
        track = anim["positions"][i]
        position = np.array(track[0], dtype=np.float64) if track is not None else np.array(anim["offsets"][i], dtype=np.float64)
        # Comme le jeu (FUN_009880c0 en mode 0x10 sans 0x20, appele dans l'ordre par FUN_00a321d0) : chaque expression
        # MELANGE la pose courante vers la sienne, pose = pose + (sienne - pose) x poids (rotations : plus court chemin).
        # Additionner les ecarts doublait la deformation quand deux expressions fortes se superposaient (rictus).
        for number, weight, in_group in wanted:
            if in_group and not in_group(i):
                continue
            f = min(number, anim["images"] - 1)
            # Rotations en slerp de quaternions comme le jeu (FUN_009a9cf0, poids non borne : explosion_run a 10).
            rotation = game_slerp(rotation, quat_of(euler(np.array(anim["angles"][i][f]))), weight)
            if track is not None:
                position = position + (np.array(track[f]) - position) * weight
        local = np.eye(4)
        local[:3, :3] = matrix_of(rotation)
        local[:3, 3] = position
        moves[30 + i] = binds[29] @ local @ np.linalg.inv(binds[30 + i])
    moves = np.array(moves)
    n = min(len(vertices), len(weights))
    m = (moves[bones[:n]] * weights[:n, :, None, None]).sum(axis=1)
    out_v, out_n = vertices.astype(np.float64).copy(), normals.astype(np.float64).copy()
    out_v[:n] = np.einsum("vij,vj->vi", m[:, :3, :3], out_v[:n]) + m[:, :3, 3]
    out_n[:n] = np.einsum("vij,vj->vi", m[:, :3, :3], out_n[:n])
    out_n[:n] /= np.linalg.norm(out_n[:n], axis=1, keepdims=True) + 1e-12
    return out_v.astype(np.float32), out_n.astype(np.float32)


# Maquillages peints sur le visage (cles des fiches d'acteur) ; les ongles sont sur le corps.
# Champs du maquillage dans le nom de la tete ; "couleur_maquillage" = couche 2 (teinte du maquillage des yeux).
MAKEUP_LAYERS = ("masque", "maquillage_yeux", "levres", "tatouage", "barbe", "sourcils", "couleur_maquillage")


SHAPE_CACHE = {}


PAINTED_HAIR = {}


def hair_texture(mesh, suffix, entries):
    """Texture de la coupe dans sa couleur : celle du materiau du .msh, sinon hair_<coupe>.dds. Quatre coupes tres
    courtes (hair_20s_m4, m5, m9, m11) n'ont aucune geometrie, seulement un squelette : le jeu ne les dessine qu'en
    peinture sur la tete."""
    try:
        batches = msh.batches(msh.read(mesh, entries)) if mesh in entries else None
    except (TypeError, ValueError, KeyError):
        batches = None
    base = batches[0]["material"] if batches else mesh[:-4] + ".dds"
    if base not in entries:
        return None
    return base[:-4] + suffix + ".dds" if base[:-4] + suffix + ".dds" in entries else base


EAR = {}


def ear_mask(entries):
    """Oreilles dans le repere du visage : triangles de generic_head.msh a plus de 7,8 cm du plan du milieu."""
    if "mask" not in EAR:
        from PIL import ImageDraw
        face = msh.batches(msh.read("generic_head.msh", entries))[0]
        p, uv, tri = face["positions"], face["uvs"], face["indices"].reshape(-1, 3)
        img = Image.new("L", (512, 512))
        draw = ImageDraw.Draw(img)
        for t in tri[(np.abs(p[:, 1]) > 0.078)[tri].all(axis=1)]:
            draw.polygon([(uv[i, 0] * 512, uv[i, 1] * 512) for i in t], fill=255)
        img = img.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(3))
        EAR["mask"] = np.asarray(img, dtype=np.float32) / 255
    return EAR["mask"]


def painted_hair(mesh, entries, ear=True):
    """Transparence avec laquelle la texture de la coupe est peinte sur le visage (repere du visage) : la sienne propre,
    plus longue sur la nuque que le masque hair_<coupe>a.dds qui decoupe la coupe elle-meme. Compare au jeu sur
    hair_20s_m3 (nuque couverte jusqu'au col) et hair_20s_m10. None si elle couvrirait les yeux.
    ear=False : sans le retrait de l'oreille (choix de la vue), pour la texture des meches (hair_parts, texture_tete) :
    le jeu peint l'oreille comme le reste ; sinon une oreille couleur peau se voit sur les meches (hair_20s_f1)."""
    if not ear:
        result = painted_hair(mesh, entries)
        return None if result is None else PAINTED_HAIR[mesh + "|brut"]
    if mesh not in PAINTED_HAIR:
        result = None
        texture = hair_texture(mesh, "", entries)
        if texture:
            alpha = np.asarray(dds_image(texture, entries).getchannel("A").resize((512, 512)), dtype=np.float32) / 255
            face = msh.batches(msh.read("generic_head.msh", entries))[0]
            p, uv = face["positions"], face["uvs"]
            front = (p[:, 0] > 0.12) & (p[:, 2] > 1.60) & (p[:, 2] < 1.76)
            u, v = np.clip((uv[front, 0] * 511).astype(int), 0, 511), np.clip((uv[front, 1] * 511).astype(int), 0, 511)
            if alpha[v, u].mean() < 0.2:
                # L'oreille reste nue (en jeu, elle se voit sous les cheveux peints).
                result = alpha * (1 - ear_mask(entries))
                PAINTED_HAIR[mesh + "|brut"] = alpha
        PAINTED_HAIR[mesh] = result
    return PAINTED_HAIR[mesh]


def scalp_hair(image, hair, entries, old_part=0.0, ear=True):
    """hair = "coupe.msh:suffixe". La texture de la coupe dans sa couleur (grisonnante selon l'age), avec sa
    transparence, peinte sur le visage."""
    mesh, _, suffix = hair.partition(":")
    texture = hair_texture(mesh, suffix, entries)
    if not texture:
        return image
    rgb = np.asarray(image.convert("RGB"), dtype=np.float32)
    pixels = np.asarray(greyed(dds_image(texture, entries), texture, old_part, entries).resize(image.size), dtype=np.float32)
    alpha = painted_hair(mesh, entries, ear)
    if alpha is not None:
        strands = pixels[..., :3]
        a = np.asarray(Image.fromarray((alpha * 255).astype(np.uint8)).resize(image.size), dtype=np.float32)[..., None] / 255
        rgb = rgb * (1 - a) + strands * a
    return Image.fromarray(rgb.astype(np.uint8), "RGB").convert("RGBA")


def masked_texture(colour, mask, entries):
    """Texture de coupe : couleurs de la variante, transparence du masque hair_<coupe>a.dds ; renvoie un PNG."""
    image = dds_image(colour, entries)
    image.putalpha(dds_image(mask, entries).getchannel("A").resize(image.size))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def shape_triangles(entries):
    """Triangles de head_shape.dat, refaits comme le jeu les fabrique (MoviesSE.exe, FUN_009d7880) : ceux de la calotte
    generic_head_hair_b.msh, chaque sommet remplace par le sommet le plus proche de la tete generique. Renvoie les
    triangles (indices des sommets du visage) et les sommets de la tete generique."""
    if "tri" not in SHAPE_CACHE:
        generic = msh.batches(msh.read("generic_head.msh", entries))[0]["positions"].astype(np.float64)
        tris = []
        for b in msh.batches(msh.read("generic_head_hair_b.msh", entries)):
            nearest = np.linalg.norm(b["positions"][:, None] - generic[None], axis=2).argmin(axis=1)
            tris.append(nearest[b["indices"].reshape(-1, 3)])
        tri = np.concatenate(tris)
        # Triangles aplatis (deux sommets confondus) : pas de repere, ecartes.
        area = np.linalg.norm(np.cross(generic[tri[:, 1]] - generic[tri[:, 0]], generic[tri[:, 2]] - generic[tri[:, 0]]), axis=1)
        SHAPE_CACHE["tri"], SHAPE_CACHE["generic"] = tri[area > 1e-8], generic
    return SHAPE_CACHE["tri"], SHAPE_CACHE["generic"]


def triangle_frames(v, tri):
    """Repere de chaque triangle : origine, deux aretes et la normale unitaire."""
    o, e1, e2 = v[tri[:, 0]], v[tri[:, 1]] - v[tri[:, 0]], v[tri[:, 2]] - v[tri[:, 0]]
    n = np.cross(e1, e2)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    return o, np.stack([e1, e2, n], axis=2)


def head_shape(head, age, entries):
    """Sommets du visage de la tete de l'acteur (.hd, age compris), dans l'ordre de la tete generique."""
    d = msh.read(head, entries)
    tri, generic = shape_triangles(entries)
    own = face_vertices(d, age)[:len(generic)].astype(np.float64)
    return tri, generic, own


def morph_hair(positions, shape, flat=False):
    """Comme le jeu (FUN_009d8320, "hair morph") : chaque sommet de la coupe, faite pour la tete generique, est rattache
    a ses deux triangles de head_shape les plus proches par ses coordonnees dans leur repere ; il est refait dans les
    memes triangles de la tete de l'acteur, et les deux resultats sont moyennes."""
    tri, generic, own = shape
    o0, f0 = triangle_frames(generic, tri)
    o1, f1 = triangle_frames(own, tri)
    centres = generic[tri].mean(axis=1)
    p = positions.astype(np.float64)
    near = np.argsort(np.linalg.norm(p[:, None] - centres[None], axis=2), axis=1)[:, :2]
    out = np.zeros_like(p)
    for k in range(2):
        t = near[:, k]
        local = np.linalg.solve(f0[t], (p - o0[t])[..., None])
        if flat:
            # Ecart le long de la normale du triangle mis a zero : le sommet pose sur la surface de la tete
            # (FUN_009d8320, sommets sous un chapeau).
            local[:, 2] = 0
        out += o1[t] + (f1[t] @ local)[..., 0]
    out /= 2
    if flat:
        return out.astype(np.float32)
    # Loin du crane (anneaux, chignons), le repere des triangles extrapole et deux sommets voisins divergent : l'ecart
    # passe de celui du sommet (a 1 cm du crane) au decalage moyen de la coupe (a 3 cm et plus), qui la deplace d'un bloc.
    move = out - p
    gap = np.linalg.norm(p[:, None] - generic[None], axis=2).min(axis=1)
    near_skull = gap < 0.01
    mean = move[near_skull].mean(axis=0) if near_skull.any() else move.mean(axis=0)
    f = np.clip((gap - 0.01) / 0.02, 0, 1)[:, None]
    return (p + move * (1 - f) + mean * f).astype(np.float32)


def head_texture(key, entries):
    """Un tiers des tetes ont un vrai visage en 512x512 ; les autres fichiers ne sont que des vignettes (portrait sur fond bleu).
    Pour celles-ci, on emprunte le visage le plus proche et on l'ajuste a la couleur de peau du .hd."""
    name, age, *rest = key.split("|")
    makeup = [rest[0]] if rest and rest[0] else []
    hair = rest[1] if len(rest) > 1 else ""
    # 5e champ : masque <coupe>a.dds -> la meme texture, avec ce masque en transparence (texture des meches, hair_parts).
    mask = rest[2] if len(rest) > 2 else ""
    star = stars.est_star(name)
    stem = base_head(name, entries)[:-3]
    declared = msh.read(name, entries)[12:44].split(b"\0")[0].decode("latin1").lower()
    if entries.get(declared, (0, 0, 0, 0))[3] > 100000:
        source = declared
    elif entries[stem + ".dds"][3] > 100000:
        source = stem + ".dds"
    else:
        parts = stem.split("_")
        full = sorted(k for k in entries if k.endswith(".dds") and entries[k][3] > 100000 and k.replace(".dds", "") + ".hd" in entries)
        source = next((k for prefix in ("_".join(parts[:3]) + "_", "_".join(parts[:2]) + "_") for k in full if k.startswith(prefix)), "head_generic.dds")
    image = dds_image(source, entries).convert("RGB")
    old_part = aging(age_fields(age)[0])
    second, mix = "", 0.0
    if star and source == declared:
        info = stars.info(name)
        second, mix = info["peau_b"], info["melange_peau"]
        if second and mix > 0 and entries.get(second, (0, 0, 0, 0))[3] > 100000:
            image = Image.blend(image, dds_image(second, entries).convert("RGB").resize(image.size), mix)
        else:
            second = ""
    reference = source[:-4] + ".hd"
    if source not in (declared, stem + ".dds") and reference in entries:
        ratio = np.array(list(msh.read(name, entries)[4:7])[::-1], dtype=np.float32) / np.maximum(list(msh.read(reference, entries)[4:7])[::-1], 1)
        image = Image.fromarray(np.clip(np.asarray(image, dtype=np.float32) * ratio, 0, 255).astype(np.uint8), "RGB")
    # Peau agee par-dessus, opaque, a l'opacite de la part d'age (FUN_00a1a0a0 : age x 255) ; deux peaux : chacune la sienne.
    aged = source[:-4] + "_old.dds"
    if old_part > 0 and aged in entries and entries[aged][3] > 100000:
        layer = dds_image(aged, entries).convert("RGB").resize(image.size)
        aged_b = second[:-4] + "_old.dds" if second else ""
        if aged_b in entries and entries[aged_b][3] > 100000:
            layer = Image.blend(layer, dds_image(aged_b, entries).convert("RGB").resize(image.size), mix)
        image = Image.blend(image, layer, old_part)
    # Jonction avec le corps, comme le jeu : le bas du cou (masque skin_blend_head) fond vers la peau du .hd,
    # couleur jeune (+4) fondue vers la couleur agee (+8) selon l'age (FUN_00a1a0a0, 0xa1a4d0).
    image = skin_blend(image, "skin_blend_head.dds", name, entries, old_part)
    # Les cheveux de la coupe sont aussi peints sur le crane (nuque, tempes), sous la coupe.
    if hair:
        # Texture des meches (masque donne) : cheveux peints aussi sur l'oreille, comme le jeu.
        image = scalp_hair(image.convert("RGBA"), hair, entries, old_part, ear=not mask)
    # Maquillage peint sur le visage, comme le jeu (FUN_00a17300, emplacements de FUN_009cd5e0) : couches 512x512 a
    # transparence dans le repere du visage, dans l'ordre yeux, levres, barbe (grisonnante), tatouage, sourcils, masque.
    # Maquillage des yeux (emplacements 0 et 1, FUN_00a17300) : deux textures mup_eyes melangees en un passage, la
    # teinte de la couche « Couleur maquillage » (2, emplacement 1 ; mup_eyes_v00 par defaut, comme creer) et la forme,
    # la transparence, de la couche « Style maquillage » (3, emplacement 0). Chaque mup_eyes a sa couleur partout et sa
    # forme dans l'alpha. Sans couleur (« aucun ») ou sans style : rien.
    chosen = dict(zip(MAKEUP_LAYERS, makeup[0].split(","))) if makeup else {}
    image = image.convert("RGBA")
    shape, tint = chosen.get("maquillage_yeux"), chosen.get("couleur_maquillage") or "mup_eyes_v00.dds"
    if shape and shape in entries and tint in entries:
        painted = dds_image(tint, entries).convert("RGB").resize(image.size)
        painted.putalpha(dds_image(shape, entries).getchannel("A").resize(image.size))
        image.alpha_composite(painted)
    # Sourcils : ceux choisis, « aucun », sinon les premiers (v00), ecrits par creer.
    brow = chosen.get("sourcils") or ("mup_feyebrow_v00.dds" if "_f_" in base_head(name, entries) else "mup_meyebrow_v00.dds")
    layers = [chosen.get("levres"), chosen.get("barbe"), chosen.get("tatouage"), brow, chosen.get("masque")]
    for layer in layers:
        if layer and layer in entries:
            picture = dds_image(layer, entries)
            if layer == chosen.get("barbe"):
                picture = greyed(picture, layer, old_part, entries)
            image.alpha_composite(picture.resize(image.size))
    out = io.BytesIO()
    if mask and mask in entries:
        image = image.convert("RGB")
        image.putalpha(dds_image(mask, entries).getchannel("A").resize(image.size))
        image.save(out, "PNG")
    else:
        image.convert("RGB").save(out, "PNG")
    return out.getvalue()


def skin_blend(image, mask, head, entries, old_part=0.0, colour=None):
    """Fond l'image vers la couleur de peau du .hd (octets 4-6, BGR ; agee : octets 8-10) la ou le masque du jeu est opaque.
    colour (r, g, b) : vers cette couleur a la place (peinture du corps)."""
    d = msh.read(head, entries)
    blue, green, red = (np.array(list(d[4:7]), dtype=np.float32) * (1 - old_part) + np.array(list(d[8:11]), dtype=np.float32) * old_part).round()
    if colour is not None:
        red, green, blue = colour
    alpha = np.asarray(dds_image(mask, entries).getchannel("A").resize(image.size), dtype=np.float32)[..., None] / 255
    pixels = np.asarray(image.convert("RGB"), dtype=np.float32)
    mixed = pixels * (1 - alpha) + np.array([red, green, blue], dtype=np.float32) * alpha
    return Image.fromarray(mixed.astype(np.uint8), "RGB").convert("RGBA")


# Ordre des pieces dans la salle de relookage du jeu (captures de l'utilisateur, m_40s_4.cos) : du haut vers le bas.
PIECE_ORDER = ("cos_latex_head", "cos_hat", "cos_glasses", "cos_jacket", "cos_waistcoat", "cos_tie", "cos_shirt", "cos_belt",
               "cos_ring", "cos_trousers", "cos_shoes")


def piece_variants(name, entries):
    """(nombre de variantes, numero de celle-ci) d'un nom en _vNN.ext, comme le jeu (FUN_009ad890 : les fichiers
    _v00, _v01... qui existent ; le numero ecrit dans le nom est la variante par defaut). Sans _vNN : (1, 0)."""
    m = re.search(r"_v(\d\d)\.(dds|msh)$", name)
    if not m:
        return 1, 0
    stem, ext = name[:m.start()], m.group(2)
    count = 0
    while f"{stem}_v{count:02d}.{ext}" in entries:
        count += 1
    base = int(m.group(1))
    return max(count, 1), base if base < max(count, 1) else 0


def piece_variant(name, k, entries):
    """Nom de la variante k (_vNN) d'une piece ; le nom lui-meme si k est hors des variantes (FUN_009ad980)."""
    count, _ = piece_variants(name, entries)
    m = re.search(r"_v(\d\d)\.(dds|msh)$", name)
    if not m or not 0 <= k < count:
        return name
    return f"{name[:m.start()]}_v{k:02d}.{m.group(2)}"


def costume_pieces(costume, entries):
    """Pieces du .cos (fiches de 0x78 octets a partir de 0xA8 : +0 nom, +0x20 sorte, +0x21 drapeaux, +0x28 nombre,
    +0x2C choix, +0x30 place), dans les deux listes du jeu : textures (couche de type 0, cle "t<n>") et modeles (couche
    de type 1, cle "m<n>"). Regles du jeu :
    - texture : valeur k = variante _vkk (FUN_009ad980) ; par defaut celle du nom ;
    - modele : 0 = absent, k >= 1 = variante (k - 1 + numero du nom) modulo le nombre de variantes (FUN_009d20c0) ;
      par defaut absent, sauf drapeau 0x10 de l'octet +0x21 (cravates, chaussures, certains masques latex)."""
    d = msh.read(costume, entries)
    out, counts = [], {"t": 0, "m": 0}
    for o in range(0xA8, len(d) - 0x77, 0x78):
        name = d[o:o + 32].split(b"\0")[0].decode("latin1").lower()
        if not name.endswith((".dds", ".msh")):
            continue
        kind = "m" if name.endswith(".msh") else "t"
        index = counts[kind]
        counts[kind] += 1
        place = d[o + 0x30:o + 0x50].split(b"\0")[0].decode("latin1").lower()
        count, base = piece_variants(name, entries)
        if kind == "t":
            options = [piece_variant(name, k, entries) for k in range(count)]
            default = base
            # Couche facultative (bit 0 de l'octet +0x50 de la fiche ; MoviesSE.exe FUN_009cd880, LU 2026-11-15) : le jeu met
            # le choix au nombre de variantes, une de plus que la derniere, et FUN_00a6aea0 ne dessine pas une couche dont
            # le choix vaut ce nombre : absente par defaut (logo de f_90s_4 : t-shirt rouge uni dans le jeu, lapin avant).
            if d[o + 0x50] & 1:
                options.append(None)
                default = count
        else:
            options = [None] + [piece_variant(name, (k + base) % count, entries) for k in range(count)]
            default = 1 if d[o + 0x21] & 0x10 else 0
        out.append({"cle": f"{kind}{index}", "liste": kind, "index": index, "place": place, "nom": name, "options": options, "defaut": default,
                    "sorte": d[o + 0x20], "deforme": bool(d[o + 0x21] & 8)})
    # Masque latex : le jeu (FUN_009ced70, chargement du .cos) ajoute a la fin des modeles une piece de sorte 4,
    # latex_<m|f>_head_v00.msh (f si l'octet 8 du .cos, le genre, n'est pas nul), place COS_LATEX_HEAD, absente par
    # defaut, sauf si l'octet 7 vaut 1 (anges, robots, morts-vivants...) ou si le bit 4 de l'octet 4 est pose ("[no
    # latex]" dans le .inf du corps, FUN_00a6bc40) avec des modeles dans le .cos. Celle ecrite dans quelques .cos
    # (karate) n'est plus la derniere : c'est la piece ajoutee qui compte (FUN_009ccb60), l'autre n'est pas proposee.
    latex = f"latex_{'f' if d[8] else 'm'}_head_v00.msh"
    if not d[7] & 1 and (counts["m"] == 0 or not d[4] & 4) and latex in entries:
        out = [p for p in out if not (p["place"] == "cos_latex_head" and p["sorte"] == 4)]
        count, _ = piece_variants(latex, entries)
        out.append({"cle": f"m{counts['m']}", "liste": "m", "index": counts["m"], "place": "cos_latex_head", "nom": latex,
                    "options": [None] + [piece_variant(latex, k, entries) for k in range(count)], "defaut": 0, "sorte": 4,
                    "deforme": False, "latex": True})
    rank = {p: i for i, p in enumerate(PIECE_ORDER)}
    out.sort(key=lambda p: (rank.get(p["place"], len(PIECE_ORDER)), p["liste"], p["index"]))
    return out


def hair_tags(hair, entries):
    """Marqueurs de la coupe, dans son .inf (Data\\Meshes\\ExtraInfo, texte lu par FUN_009daa10) : "no hat" (20 coupes,
    pas de chapeau avec elles) et "no hair morph" (2 coupes : ni chapeau ni ajustement a la forme de la tete)."""
    inf = (hair or "")[:-4] + ".inf"
    if not hair or inf not in entries:
        return set()
    d = msh.read(inf, entries)
    return {tag for tag in ("no hat", "no hair morph") if f"[{tag}]".encode() in d}


def hat_allowed(hair, entries):
    """Comme le jeu (FUN_009d20c0) : pas de chapeau (piece de sorte 1) avec une coupe marquee [no hat] ou [no hair morph]."""
    return not hair_tags(hair, entries)


def worn_hat(costume, code, entries, hair=None):
    """Chapeau porte (piece modele de sorte 1, FUN_009d20c0 le garde a +0x20 de l'acteur) : son modele, ou ""."""
    if hair and not hat_allowed(hair, entries):
        return ""
    chosen = dict(item.split("=") for item in code.split(",") if "=" in item) if code else {}
    for p in costume_pieces(costume, entries):
        value = int(chosen[p["cle"]]) if p["cle"] in chosen else p["defaut"]
        if p["liste"] == "m" and p["sorte"] == 1 and 1 <= value < len(p["options"]) and p["options"][value] in entries:
            return p["options"][value]
    return ""


def piece_code(pieces):
    """Choix des pieces d'un acteur ({"t1": 2, "m0": 1}) dans le nom d'un modele : "t1=2,m0=1"."""
    return ",".join(f"{k}={int(v)}" for k, v in sorted((pieces or {}).items()) if v is not None)


def latex_choice(costume, code, entries):
    """Masque latex porte : (numero 1-5, couleur, piece) ou (0, 0, piece ou None). Couleur = cle "<piece>c" du code,
    rangee par le jeu a +0x50 de la fiche (couche de type 1 : valeur a +12, couleur a +16, FUN_009ce200)."""
    chosen = dict(item.split("=") for item in code.split(",") if "=" in item) if code else {}
    piece = next((p for p in costume_pieces(costume, entries) if p.get("latex")), None)
    if not piece:
        return 0, 0, None
    value = int(chosen.get(piece["cle"], 0))
    return (value, int(chosen.get(piece["cle"] + "c", 0)), piece) if 1 <= value < len(piece["options"]) else (0, 0, piece)


def latex_colours(mask, entries):
    """Couleurs d'un masque latex : la 1re texture de son .msh qui a des variantes _vNN (FUN_009da470) et leur nombre
    (fut_alien_tz1_1_head_x0 : 4 ; lthead_hockey : 5...). (texture, nombre) ou (None, 1)."""
    d = msh.read(mask, entries)
    _, count, _, _ = struct.unpack_from("<4I", d)
    for i in range(count):
        name = d[msh.header_size(d) + i * 32:msh.header_size(d) + (i + 1) * 32].split(b"\0")[0].decode("latin1").lower()
        if name.endswith(".dds") and piece_variants(name, entries)[0] > 1:
            return name, piece_variants(name, entries)[0]
    return None, 1


def latex_skin(number, colour, entries):
    """Peau du corps sous un masque latex (FUN_00a6aea0) : mup_latex_v(numero - 1), suivie de _t<couleur> si la couleur
    n'est pas 0 ; None si elle ne peint rien (masque de hockey : textures vides de 1 pixel, la peau reste visible)."""
    name = f"mup_latex_v{number - 1:02d}" + (f"_t{colour}" if colour > 0 else "") + ".dds"
    if name not in entries:
        return None
    image = dds_image(name, entries)
    return name if image.size[0] > 1 and image.getchannel("A").getextrema()[1] > 0 else None


def piece_choices(costume, code, entries, hair=None):
    """(textures du costume -> texture choisie, modeles de pieces affiches) pour un code de piece_code. Avec la coupe :
    pas de chapeau si elle l'interdit (hat_allowed). Sous un masque latex, ni chapeau (sorte 1) ni lunettes (sorte 5),
    comme FUN_009d20c0."""
    no_hat = bool(hair) and not hat_allowed(hair, entries)
    masked = latex_choice(costume, code, entries)[0] > 0
    chosen = dict(item.split("=") for item in code.split(",") if "=" in item) if code else {}
    textures, meshes = {}, []
    for p in costume_pieces(costume, entries):
        value = int(chosen[p["cle"]]) if p["cle"] in chosen else p["defaut"]
        if p["liste"] == "t":
            if 0 <= value < len(p["options"]):
                textures[p["nom"]] = p["options"][value]
        elif 1 <= value < len(p["options"]) and p["options"][value] in entries and not (no_hat and p["sorte"] == 1) and not (masked and p["sorte"] in (1, 5)):
            meshes.append(p["options"][value])
    return textures, meshes


def costume_options(costume, entries):
    """Noms de .dds et .msh du .cos, chacun suivi de son emplacement (cos_top, cos_shoes...)."""
    # Fiches de 0x78 octets a partir de 0xA8 (nom sur 32 octets, place a +0x30), comme FUN_009cd880 ; avant, une expression
    # reguliere coupait les noms a l'espace ("com_f_90s_t shirt_v00.dds" -> "shirt_v00.dds" : t-shirt de f_90s_4 absent).
    d = msh.read(costume, entries)
    out = []
    for o in range(0xA8, len(d) - 0x77, 0x78):
        word = d[o:o + 32].split(b"\0")[0].decode("latin1").lower()
        if word.endswith((".dds", ".msh")):
            out.append((word, d[o + 0x30:o + 0x50].split(b"\0")[0].decode("latin1").lower()))
    return out


def dds_image(name, entries):
    return Image.open(io.BytesIO(msh.read(name, entries))).convert("RGBA")


SKIN_CACHE = {}


HEADS_BODY = {}


def heads_body(entries):
    """Data/Heads/heads_body.txt : texture du visage -> peau du corps (skin_*.dds), lue par le jeu (FUN_00a1c5b0)."""
    if not HEADS_BODY and "heads_body.txt" in entries:
        import analyse_lib
        for line in analyse_lib.read_entry(entries["heads_body.txt"]).decode("latin1").splitlines():
            words = line.split()
            if len(words) >= 2 and words[0].lower().startswith("head_"):
                HEADS_BODY[words[0].lower()] = words[1].lower()
    return HEADS_BODY


def body_skin(head, entries):
    """Peau du corps de l'acteur, comme le jeu (FUN_009d1650) : celle que heads_body.txt donne a la texture de son
    visage (.hd +0x0C). Sinon (texture absente de la table) : la texture skin_<sexe>_<type>_* dont la teinte est la
    plus proche de la peau du .hd (choix suppose)."""
    face = msh.read(head, entries)[12:44].split(b"\0")[0].decode("latin1").lower()
    listed = heads_body(entries).get(face)
    if listed and listed in entries:
        return listed
    parts = base_head(head, entries)[:-3].split("_")
    if len(parts) < 3:
        return None
    if not SKIN_CACHE:
        for k in entries:
            if k.startswith("skin_") and k.endswith(".dds") and "blend" not in k and not k.endswith(("_old.dds", "_enh.dds")):
                SKIN_CACHE[k] = np.asarray(dds_image(k, entries).convert("RGB").resize((1, 1)), dtype=np.float32).ravel()
    family = [k for k in SKIN_CACHE if k.startswith(f"skin_{parts[1]}_{parts[2]}")] or [k for k in SKIN_CACHE if k.startswith(f"skin_{parts[1]}_")]
    if not family:
        return None
    colour = np.array(list(msh.read(head, entries)[4:7][::-1]), dtype=np.float32)
    return min(family, key=lambda k: np.linalg.norm(SKIN_CACHE[k] - colour))


def body_makeup(tattoo, paint, entries):
    """Maquillage peint sur la peau du corps (FUN_00a6ac80, apres la peau, avant le latex et le costume) : tatouage
    mup_tatoo_vNN -> mup_bodytatoo_vNN s'il existe (00 a 03 ; leurs textures du visage sont vides), puis maquillage sur
    corps mup_mask_vNN -> mup_body_vNN s'il existe (04, 05, 07, 08, 11, 12, 13). Liste des textures, dans cet ordre."""
    out = []
    for word, pattern, body in ((tattoo, r"mup_tatoo_v(\d\d)\.dds", "mup_bodytatoo_v{}.dds"), (paint, r"mup_mask_v(\d\d)\.dds", "mup_body_v{}.dds")):
        m = re.fullmatch(pattern, word or "")
        if m and body.format(m.group(1)) in entries:
            out.append(body.format(m.group(1)))
    return out


# Textures du corps d'un costume (MoviesSE.exe, LU 2026-11-15) :
# - FUN_009ced70 range l'octet 4 du .cos (bit 0) et l'octet 5 (bit 0) aux bits 0 et 1 du costume +0xa4.
# - Chargement du corps (dump447) : bit 0 nul -> modele charge tel quel, toutes ses textures depuis leurs fichiers (pas de
#   texture composee : 49 costumes, figurants de l'equipe, scenaristes, robots tz3, m_sensei...). Bit 0 pose -> FUN_009deb10
#   remplace la PREMIERE texture du modele nommee "cos_*" (ordre de la table des textures) par la texture composee de
#   l'acteur ; les autres (tete d'alien, jupons, glands, noeud papillon, yeux...) restent les leurs.
# - Composition (FUN_00a6aea0) : peau de l'acteur, fondu du cou (skin_blend_body), latex, ongles... seulement si le bit 1
#   (octet 5) est pose ; les creatures (aliens, poulet, gorille, fantomes...) n'en ont pas.
# Avant : la texture composee sur tous les lots du corps, base = premier materiau (tete d'alien de f_fut_alien_tz3_3 : corps
# avec la texture de tete, taches noires).
def costume_flags(costume, entries):
    """(premiere texture "cos_*" du corps qui recoit la composition, ou None ; peau de l'acteur dans la composition)."""
    d = msh.read(costume, entries)
    body = costume_mesh(costume, entries)
    slot = None
    if d[4] & 1 and body in entries:
        m = msh.read(body, entries)
        count = struct.unpack_from("<I", m, 4)[0]
        names = [m[msh.header_size(m) + i * 32:msh.header_size(m) + (i + 1) * 32].split(b"\0")[0].decode("latin1").lower() for i in range(count)]
        slot = next((n for n in names if n.startswith("cos_")), None)
    return slot, bool(d[5] & 1)


def body_textures(parts, name, entries):
    """Texture de chaque lot du corps (voir costume_flags) ; name = "costume|tete|ongles|pieces|..." (sans "~")."""
    fields = name.split("|")
    costume = fields[0]
    slot, _ = costume_flags(costume, entries)
    swap = {k.lower(): v.lower() for k, v in piece_choices(costume, fields[3] if len(fields) > 3 else "", entries)[0].items() if v}
    # Groupe de textures (MoviesSE.exe FUN_009ce200 / FUN_009cd2d0 / FUN_009cd330 / FUN_009cd380, LU 2026-11-16) : une
    # fiche nommee "..._x<N>_v00.dds" change, dans la variante choisie, TOUTES les textures du modele du corps du meme
    # groupe "_x<N>_v00" (corps, tete et feuilles de hor_marshcreature : body_x0, head_x0, leaf_x0). Avant : la seule
    # texture du nom de la fiche changeait, tete et feuilles restaient vertes (variantes « fusionnees »).
    groups = {}
    for key, chosen in swap.items():
        found, picked = re.search(r"_x(\d)_v00\.dds$", key), re.search(r"_v(\d\d)\.dds$", chosen)
        if found and picked:
            groups[found.group(1)] = picked.group(1)
    for part in parts:
        own = (part.get("materiau") or "").lower()
        found = re.search(r"_x(\d)_v00\.dds$", own)
        if found and found.group(1) in groups and own not in swap:
            variant = own[:-8] + "_v" + groups[found.group(1)] + ".dds"
            part["materiau"] = variant if variant in entries else own
            continue
        part["materiau"] = name + ".png" if slot is not None and own == slot else swap.get(own, own)
    return parts


def costume_texture(costume, head, entries, nails=None, pieces="", tattoo="", paint=""):
    """Comme le jeu : la peau du corps de l'acteur (skin_*), puis les vetements du costume (com_*) par-dessus ; renvoie
    un PNG. Les couches a l'alpha tres faible (*_a.dds) sont des masques du vetement, pas un corps nu : ignorees.
    pieces : choix des pieces (piece_code) ; chaque texture de piece prend la variante choisie. tattoo, paint : tatouage
    et maquillage sur corps (body_makeup), peints sur la peau."""
    slot, own_skin = costume_flags(costume, entries)
    # Sans peau de l'acteur (octet 5 nul, FUN_00a6aea0) : ni peau, ni fondu du cou, ni latex, ni ongles, ni tatouage.
    extras = body_makeup(tattoo, paint, entries) if own_skin else []
    if not own_skin:
        nails = None
    swap = piece_choices(costume, pieces, entries)[0]
    # Fiches de texture de sorte 1 (octet +0x20 ; MoviesSE.exe FUN_00a6aea0 vers 0xa6b3f8, LU 2026-11-16) : dessinees en
    # mode 1 de FUN_009a57d0 (materiau 0x13 : ALPHA seulement, multiplie par celui de la couche) ; sans aucune, le jeu finit
    # par le mode 1 sans texture (0x14, couleur 0xff000000 : alpha a 1). L'alpha de la texture composee est le masque du
    # reflet du corps (materiau a reflet + masque, envmap_cloth de cos_f_90s_10) : com_f_90s_10a.dds (0 sur la peau,
    # ~0,2 sur la robe). Avant : la couche passait pour un vetement (alpha > 128 : blanc sur la robe et les bottes) et le
    # reflet couvrait tout (texture sans alpha) : robe grise et rayee au lieu de noire. 130 costumes ont de telles couches.
    raw = msh.read(costume, entries)
    sorts = {raw[o:o + 32].split(b"\0")[0].decode("latin1").lower(): raw[o + 0x20] for o in range(0xA8, len(raw) - 0x77, 0x78)}
    picked = [(swap.get(word, word), sorts.get(word, 0)) for word, _ in costume_options(costume, entries)]
    # Couche choisie « aucun » (None, couche facultative : costume_pieces) : pas dessinee, comme FUN_00a6aea0.
    # Texture qui ne commence pas par com_ (drapeau 2, FUN_009cd880 ; LU 2026-11-16, FUN_00a6aea0 0xa6b314-0xa6b397) : sans
    # piece-modele du meme nom dans le .cos (drapeau 4 pose par FUN_009ced70), pas dans la composition ; sinon peinte (dans
    # la variante choisie) seulement si l'acteur porte le modele de ce nom (FUN_0097e520 cherche dans ses modeles
    # accroches). acc_fut_tz3_alien_1_v00.dds de f_fut_alien_tz3_2 : peau d'alien des bras, des mains et du cou, avec la
    # tete acc_fut_tz3_alien_1_v00.msh (piece obligatoire). Avant : couche ignoree, bras a la peau de l'acteur.
    models = {raw[o:o + 32].split(b"\0")[0].decode("latin1").lower() for o in range(0xA8, len(raw) - 0x77, 0x78)}
    worn = set(piece_choices(costume, pieces, entries)[1])

    def usable(word):
        if not (word and word.endswith(".dds") and word in entries):
            return False
        if word.startswith("com_"):
            return True
        return any(m[:-4] == re.sub(r"_v\d\d$", "", word[:-4]) or re.sub(r"_v\d\d$", "", m[:-4]) == re.sub(r"_v\d\d$", "", word[:-4])
                   for m in models if m.endswith(".msh")) and word[:-4] + ".msh" in worn
    layers = [dds_image(word, entries) for word, sort in picked if usable(word) and sort != 1]
    masks = [dds_image(word, entries) for word, sort in picked if usable(word) and sort == 1]
    clothes = [layer for layer in layers if layer.getchannel("A").getextrema()[1] > 128]

    def finish(image):
        """PNG de la texture composee ; alpha = masque du reflet (produit des couches de sorte 1), opaque sans elles."""
        out = io.BytesIO()
        if masks:
            alpha = np.ones((image.size[1], image.size[0]), dtype=np.float32)
            for mask in masks:
                alpha *= np.asarray(mask.getchannel("A").resize(image.size), dtype=np.float32) / 255
            rgba = image.convert("RGB")
            rgba.putalpha(Image.fromarray((alpha * 255).round().astype(np.uint8), "L"))
            rgba.save(out, "PNG")
        else:
            image.convert("RGB").save(out, "PNG")
        return out.getvalue()
    # Texture de base du costume : au nom du modele du corps, sinon celle de son materiau (cos_m_40s_dress.msh ->
    # f_40s_2.dds), sinon une peau unie. Certains vetements n'existent que la (pompier, clown, combinaisons).
    body = costume_mesh(costume, entries)
    # Base : la texture "cos_*" que la composition remplace (costume_flags), sinon comme avant.
    names = ([slot] if slot else []) + [body[:-4] + ".dds"] + [b["material"].lower() for b in msh.batches(msh.read(body, entries))]
    base = next((n for n in names if n in entries), None)
    image = dds_image(base, entries).resize((512, 512)) if base else Image.new("RGBA", (512, 512), tuple(msh.read(head, entries)[4:7][::-1]) + (255,))
    skin = body_skin(head, entries) if (clothes or extras) and own_skin else None
    # Masque latex : sa peau (mup_latex) a la place de celle de l'acteur, peinte par le jeu avant le costume, donc
    # visible la ou le costume montre la peau (mains, bras, cou) ; ongles et fondu vers le visage dessous.
    number, colour, _ = latex_choice(costume, pieces, entries) if own_skin else (0, 0, None)
    rubber = latex_skin(number, colour, entries) if number else None
    if rubber:
        skin = rubber
    if skin:
        # La peau de l'acteur la ou la base montre de la peau que les vetements ne couvrent pas.
        cover = np.zeros((512, 512), dtype=np.float32)
        for layer in clothes:
            cover = np.maximum(cover, np.asarray(layer.resize((512, 512)).getchannel("A"), dtype=np.float32) / 255)
        rgb = np.asarray(image.convert("RGB"), dtype=np.float32)
        r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
        skinlike = ((r > g) & (g >= b * 0.85) & (r - b > 15) & (cover < 0.5)).astype(np.float32)
        mask = np.asarray(Image.fromarray((skinlike * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.5)), dtype=np.float32)[..., None] / 255
        own = np.asarray(dds_image(skin, entries).convert("RGB").resize((512, 512)), dtype=np.float32)
        if rubber:
            image = Image.fromarray((rgb * (1 - mask) + own * mask).astype(np.uint8), "RGB").convert("RGBA")
            for layer in clothes:
                image.alpha_composite(layer.resize(image.size))
            return finish(image)
        # Star a deux peaux : la peau du corps de la seconde, au meme dosage que le visage (FUN_00a6aea0).
        if stars.est_star(head):
            info = stars.info(head)
            second = heads_body(entries).get(info["peau_b"]) if info["peau_b"] else None
            if second and second in entries and info["melange_peau"] > 0:
                own = own * (1 - info["melange_peau"]) + np.asarray(dds_image(second, entries).convert("RGB").resize((512, 512)), dtype=np.float32) * info["melange_peau"]
        # Tatouage et maquillage sur corps, peints sur la peau (body_makeup) : visibles la ou le costume la montre.
        if extras:
            painted = Image.fromarray(own.astype(np.uint8), "RGB").convert("RGBA")
            for word in extras:
                painted.alpha_composite(dds_image(word, entries).resize(painted.size))
            own = np.asarray(painted.convert("RGB"), dtype=np.float32)
        image = Image.fromarray((rgb * (1 - mask) + own * mask).astype(np.uint8), "RGB").convert("RGBA")
    # Haut du cou du corps fondu vers la peau du .hd : masque skin_blend_body_<n>, n = octet 9 du .cos (FUN_009ced70 le
    # range a +0xbc du costume, lu par FUN_00a6aea0 ; FUN_00a6bc40 le reecrit au meme endroit). 0 pour 420 costumes sur
    # 464 ; l'octet 6 (pris avant par hypothese) est le nombre de textures. Meme couleur des deux cotes de la jonction.
    blend = f"skin_blend_body_{msh.read(costume, entries)[9]}.dds"
    if blend in entries and own_skin:
        # Avec un maquillage sur corps, le jeu refait ce fondu dans une couleur tiree de mup_body (FUN_00a5f090,
        # FUN_00a6aea0) : ici la couleur mediane de la peinture sous le masque du fondu (point exact du jeu non lu).
        colour = None
        if extras and extras[-1].startswith("mup_body_"):
            area = np.asarray(dds_image(blend, entries).getchannel("A").resize((512, 512))) > 128
            pixels = np.asarray(dds_image(extras[-1], entries).convert("RGBA").resize((512, 512)))
            pixels = pixels[area & (pixels[..., 3] > 128)]
            colour = tuple(np.median(pixels[:, :3], axis=0)) if len(pixels) else None
        image = skin_blend(image, blend, head, entries, colour=colour)
    # Ongles (mup_nails) : couche du repere du corps, sur les mains, sous les vetements (des gants les cachent).
    if nails and nails in entries:
        image = image.convert("RGBA")
        image.alpha_composite(dds_image(nails, entries).resize(image.size))
    for layer in clothes:
        image.alpha_composite(layer.resize(image.size))
    return finish(image)


def hair_parts(name, entries):
    """nom du modele | suffixe de couleur : la texture de base des cheveux n'est pas celle que le jeu affiche."""
    mesh, suffix, *head = name.split("|")
    # "^corps.msh" (actor_view) : corps du costume auquel souder le cou de cette tete apportee par un mod (weld_own_neck).
    suffix, _, own_body = suffix.partition("^")
    parts = []
    d = msh.read(mesh, entries)
    # Pas d'ajustement a la forme de la tete pour une coupe marquee [no hair morph] (FUN_009d8320 s'arrete).
    shape = head_shape(head[0], head[1] if len(head) > 1 else 30, entries) if head and head[0] in entries and mesh.startswith("hair_") and "no hair morph" not in hair_tags(mesh, entries) else None
    try:
        batches = msh.batches(d)
    except (TypeError, ValueError):
        batches = None
    # La coupe faite pour la tete generique suit la forme de cette tete (head_shape.dat, "hair morph"), calcule sur toutes
    # ses couches a la fois puis lisse entre sommets voisins (2 cm) : sinon deux couches superposees (masse et frange de
    # hair_70s_m1) ne bougent pas pareil et se separent sur une tete eloignee de la tete generique.
    moved = []
    if shape is not None and batches:
        allp = np.concatenate([b["positions"] for b in batches]).astype(np.float64)
        move = morph_hair(allp, shape).astype(np.float64) - allp
        dist = np.linalg.norm(allp[:, None] - allp[None], axis=2)
        w = np.exp(-(dist / 0.02) ** 2)
        move = (w @ move) / w.sum(axis=1, keepdims=True)
        final = allp + move
        # Sous un chapeau, comme le jeu (FUN_009d8320 avec la surface du chapeau, FUN_009d9da0 : bloc "sol" du .msh du
        # chapeau, lu par FUN_00a488c0 comme celui des decors ; hauteur FUN_00a483d0) : un sommet dont la surface du
        # chapeau est a moins de 3 cm au-dessus (ou en dessous) est pose sur la tete, a la hauteur de cette surface.
        hat = head[2] if len(head) > 2 else ""
        floor = msh.walk_floor(msh.read(hat, entries)) if hat and hat in entries else None
        if floor is not None:
            flat = morph_hair(allp, shape, flat=True).astype(np.float64)
            for i, (x, y, z) in enumerate(final):
                h = msh.floor_at(floor, x, y)
                if h != 0 and h <= z + 0.03:
                    final[i] = (flat[i, 0], flat[i, 1], h)
        at = 0
        for b in batches:
            moved.append(final[at:at + len(b["positions"])].astype(np.float32))
            at += len(b["positions"])
    # Coupe sans geometrie (hair_20s_m4...) : rien a dessiner, elle est peinte sur la tete (scalp_hair).
    # Masque latex : la texture a variantes (latex_colours) prend la couleur choisie (_vNN).
    tinted = latex_colours(mesh, entries)[0] if suffix.startswith("@") else None
    for index, b in enumerate(batches or []):
        variant = b["material"][:-4] + suffix + ".dds"
        if tinted and b["material"].lower() == tinted:
            variant = piece_variant(tinted, int(suffix[1:] or 0), entries)
        positions = moved[index] if moved else b["positions"]
        material = variant if variant in entries else b["material"]
        part = round(aging(age_fields(head[1])[0]), 3) if len(head) > 1 else 0.0
        if part > 0 and grey_of(material, entries):
            material = f"{material}|gy{part}.png"
        # Transparence propre de la texture : le masque hair_<coupe>a.dds n'est pas dans le repere de la coupe (il
        # effacerait jusqu'a 100 % des meches de 27 coupes sur 95, hair_90s_m7...).
        # Toute partie de coupe teste la transparence : la masse marquee opaque (hair_70s_m1...) deborde sur le bord
        # transparent de sa texture, sombre, qui ferait une bande au bas des cheveux.
        part = {**msh.light_fields(b), "materiau": material, "alpha": b["alpha"] or mesh.startswith("hair_"), "positions": positions.ravel().round(msh.position_digits([x["positions"] for x in batches])).tolist(), "uvs": b["uvs"].ravel().round(4).tolist(), "indices": b["indices"].tolist()}
        # Meches dessinees avec la texture composee de la TETE, comme le jeu (2026-11-14, lu dans MoviesSE.exe) :
        # FUN_009d60a0 charge la coupe avec DAT_0105ead0 = texture de tete composee (+0x24) et DAT_0105ead4 = 1 ; le
        # chargeur FUN_009deb10 remplace alors toute texture du .msh nommee "hair_" + [f|m] en 10e lettre (hair_20s_m3.dds,
        # hair_90s_f1.dds ; pas hair_f_band.dds, pas les coiffes headdress_) par cette texture. Ses couleurs : peau,
        # maquillage, cheveux peints (FUN_00a1a0a0, FUN_00a176d0) ; sa transparence : le masque <coupe>a.dds
        # (FUN_00a176d0 : FUN_009a57d0 mode 1 = types 0x14 puis 0x13 de FUN_009911b0, alpha = 1 puis x masque).
        # La vue (vue3d.html, drawActor) prend la texture de tete de l'acteur et demande cette transparence. Les lots
        # opaques ne testent pas la transparence (jeu : ni melange ni decoupe -> ni alpha, ni ALPHATEST).
        # Exception propre a la vue : hair_20s_f4, dont la vue ne peint pas les cheveux sur le crane (painted_hair : ils
        # couvriraient les yeux) ; ses meches seraient couleur peau, elles gardent leur texture.
        name_ = b["material"].lower()
        # Dessin des coupes, comme le jeu (2026-11-14, lu dans MoviesSE.exe et dans un enregistrement apitrace du jeu) :
        # - FUN_009d7080 (chargement d'une coupe) : tout materiau en double face ; en melange (types 5/6) : test alpha
        #   ALPHAREF 0x32 = 50/255 (ALPHAFUNC GREATER) et ecriture de profondeur (flags | 0x62000000).
        # - FUN_009deb10 : texture nommee "hair_..." dont Data\Textures\Hair\<nom>_sp.dds existe -> 2e texture du
        #   materiau = ce reflet, lot marque 0x400000 -> dessine par FUN_00a6e300 (FUN_00a6fad0) : passe 1 sans ecriture de
        #   profondeur, passe 2 avec (memes reglages), passe 3 (materiau 0x1f) : couleur du _sp, alpha = alpha du _sp x
        #   alpha de hair_gradiant.dds en u = (max(|regard . normale|, 0,9) - 0,9) x 10, ZFUNC EQUAL, sans profondeur.
        #   Verifie sur hair_20s_m2 (appels 2474558, 2474563, 2474576 de l'enregistrement).
        if mesh.startswith("hair_"):
            if b["rendu"].get("melange"):
                part["alpharef"] = 50
            reflet = name_[:-4] + "_sp.dds" if name_.startswith("hair_") and name_.endswith(".dds") else ""
            if reflet in entries:
                part["brillance"] = reflet
        if mesh.startswith("hair_") and name_.startswith("hair_") and len(name_) > 9 and name_[9] in "fm" and painted_hair(mesh, entries) is not None:
            mask = mesh[:-4] + "a.dds"
            part["texture_tete"] = mask if mask in entries else ""
            part["alpha"] = bool(b["alpha"])
        parts.append(add_skin(d, b, part) if d.find(b"root\0") >= 0 else rigid_skin(part))
        # Lot sans peau d'une piece a squelette (bit 0x1 du type, add_skin) : accroche par sorte (FUN_009d20c0, voir
        # STILL_BONE) : chapeaux, lunettes et masques sur l'os de tete, cravates sur la poitrine, le reste immobile.
        if "os" not in parts[-1]:
            kind = piece_kind(mesh, entries)
            on_head = kind in (1, 4, 5) or mesh.startswith(("hat_", "acc_glasses", "latex_"))
            rigid_skin(parts[-1], 29 if on_head else CHEST_BONE if kind == 3 else STILL_BONE)
        # Sommets colles au crane : poids de la peau sous eux (glue_to_scalp), positions de la coupe d'origine.
        if mesh.startswith("hair_"):
            glue_to_scalp(parts[-1], b["positions"], entries)
        if "poids" in parts[-1]:
            # Sommets sans poids (ou poids illisibles) : le jeu les laisse sur la tete (anneaux de hair_60s_m5_nr) ;
            # sans os, la vue les jetterait au pied de l'acteur.
            w = np.nan_to_num(np.array(parts[-1]["poids"], dtype=np.float64).reshape(-1, 4), nan=0, posinf=0, neginf=0)
            bones = np.array(parts[-1]["os"]).reshape(-1, 4)
            empty = w.sum(axis=1) < 0.01
            w[empty], bones[empty] = [1, 0, 0, 0], [29, 0, 0, 0]
            w /= w.sum(axis=1, keepdims=True)
            parts[-1]["poids"], parts[-1]["os"] = w.ravel().round(4).tolist(), bones.ravel().tolist()
        # Coiffures faites sur le squelette de la tete generique : meme os de tete corrige que la tete. Pieces sans
        # squelette (chapeaux...) : le jeu les accroche a l'os de tete dans le repere code en dur de FUN_009d20c0
        # (axes permutes, (0,0363 ; 0 ; 1,658)), qui est exactement l'os de tete de generic_head.msh, pas celui du corps.
        # Pieces a squelette de corps (lunettes acc_glasses_*, capuches) : dessinees a l'os de tete du corps, elles
        # tombaient 1,7 cm devant et 6 mm sous le visage (verre sur la joue) ; elles suivent le meme repere que la tete
        # (head_bone ne change que l'os 29 : montres, anneaux, chaussures ne bougent pas).
        if parts[-1].get("os_visage"):
            own_head_finish(parts[-1])
        head_bone(parts[-1])
        if parts[-1].get("os_visage") and own_body in entries:
            weld_own_neck(parts[-1], own_body, entries)
    return parts


def own_head_costume(costume, entries):
    """Costume a tete propre (octet 7 du .cos) : la tete de l'acteur est cachee (actor_view). Son col ne doit donc jamais etre
    ajuste a elle (weld_collar, neck_normals, collar_skirt) : celui des vieux mods en etait deplace jusqu'a 27 mm (2026-12-23)."""
    return bool(msh.read(costume, entries)[7] & 1)


def own_head_finish(part):
    """Tete propre d'un costume de mod (os_visage), retouche PROPRE A LA VUE (2026-12-23, demande de l'utilisateur) : trait sur
    le cou. Aux coutures de texture, les sommets de meme place ont des normales ecartees (jusqu'a 42 degres dans les vieux
    mods) : elles prennent leur moyenne. Au-dela de 60 degres, c'est une arete voulue (pli de l'oreille) : laissee."""
    if "normales" not in part:
        return part
    pos = np.array(part["positions"], dtype=np.float64).reshape(-1, 3)
    nor = np.array(part["normales"], dtype=np.float64).reshape(-1, 3)
    unit = nor / np.maximum(np.linalg.norm(nor, axis=1, keepdims=True), 1e-9)
    _, place = np.unique(np.round(pos, 4), axis=0, return_inverse=True)
    groups = collections.defaultdict(list)
    for i, g in enumerate(place.ravel().tolist()):
        groups[g].append(i)
    for twins in groups.values():
        if len(twins) > 1 and (unit[twins] @ unit[twins].T).min() > 0.5:
            mean = unit[twins].mean(axis=0)
            nor[twins] = mean / np.linalg.norm(mean)
    part["normales"] = nor.ravel().round(3).tolist()
    return part


# Ecart (m) sous lequel un sommet du bord du cou d'une tete de costume est pose sur le bord du col.
OWN_NECK_SNAP = 0.008


def weld_own_neck(part, body, entries):
    """Pendant de weld_neck pour la tete apportee par un costume de mod (choix de la vue, 2026-12-23). Au repos son cou touche
    le col (0,1 mm), mais les deux bords n'ont pas les memes poids (cou : poitrine seule ; col : jusqu'a 67 % d'os du cou) :
    ils s'ecartent des que la tete bouge. Pres du col (WELD_SPAN), les sommets prennent peu a peu les poids du corps, avec ses
    os a lui (apres head_bone). os_visage (faceParts) garde les memes places que os."""
    parts = [p for p in body_parts(body, entries) if "poids" in p]
    if not parts:
        return part
    segments, bpos = border_segments(parts)
    pos = np.array(part["positions"], dtype=np.float64).reshape(-1, 3)
    if not len(segments):
        return part
    segments = segments[np.linalg.norm(bpos[segments].mean(axis=1)[:, None] - pos[None], axis=2).min(axis=1) < WELD_SPAN]
    if not len(segments):
        return part
    bos = np.concatenate([np.array(p["os"]).reshape(-1, 4) for p in parts])
    bw = np.concatenate([np.array(p["poids"]).reshape(-1, 4) for p in parts])
    target, best, s = closest_on_segments(pos, bpos[segments[:, 0]], bpos[segments[:, 1]])
    gap = np.linalg.norm(target - pos, axis=1)
    rim, _ = border_segments([part])
    rim = {tuple(p) for p in np.round(pos[np.unique(rim.ravel())], 4).tolist()} if len(rim) else set()
    bones, face = np.array(part["os"]).reshape(-1, 4), np.array(part["os_visage"]).reshape(-1, 4)
    weights = np.array(part["poids"], dtype=np.float64).reshape(-1, 4)
    for i in np.nonzero(gap < WELD_SPAN)[0]:
        snap = gap[i] < OWN_NECK_SNAP and tuple(np.round(pos[i], 4).tolist()) in rim
        t = 1.0 if snap else 1 - gap[i] / WELD_SPAN
        mix = collections.defaultdict(float)
        for bone, own, w in zip(bones[i], face[i], weights[i]):
            mix[int(bone), int(own)] += w * (1 - t)
        for end, share in ((0, 1 - s[i]), (1, s[i])):
            for bone, w in zip(bos[segments[best[i], end]], bw[segments[best[i], end]]):
                mix[int(bone), int(bone)] += w * share * t
        top = sorted(mix.items(), key=lambda kv: -kv[1])[:4]
        total = sum(w for _, w in top) or 1
        top += [((0, 0), 0.0)] * (4 - len(top))
        bones[i], face[i], weights[i] = [k[0] for k, _ in top], [k[1] for k, _ in top], [w / total for _, w in top]
        if snap:
            pos[i] = target[i]
    part["os"], part["os_visage"], part["poids"] = bones.ravel().tolist(), face.ravel().tolist(), weights.ravel().round(4).tolist()
    part["positions"] = pos.ravel().round(5).tolist()
    return part


def actor_view(spec, start, entries, age=(30, 60)):
    """Modeles et position d'un acteur de la scene."""
    spec = stars.tenue(spec)
    gender = stars.genre(spec.get("tete", ""))
    costume = spec["costume"].lower()
    suffix = HAIR_COLORS.get(spec.get("couleur_cheveux"), "")
    # Maquillage du visage dans le nom de la tete : chaque combinaison a sa texture.
    layers = {key: (spec.get(key) or "").lower() for key in MAKEUP_LAYERS}
    # La barbe prend la couleur des cheveux (mup_beard_vNN_bd, _bk, _rd...), comme la coiffure.
    if layers["barbe"] and suffix and layers["barbe"][:-4] + suffix + ".dds" in entries:
        layers["barbe"] = layers["barbe"][:-4] + suffix + ".dds"
    makeup = ",".join(layers[key] for key in MAKEUP_LAYERS)
    nails = (spec.get("ongles") or "").lower()
    # La tete porte aussi le corps : son bas du cou prend les poids du corps a la jonction (weld_neck).
    hair = (spec.get('coiffure') or DEFAULT_HAIR[gender]).lower()
    # La tete porte la coiffure (coupes courtes peintes sur le crane), la coiffure porte la tete (ajustee a sa forme).
    # Age en annees et poids de la fiche d'acteur (fiche_age) : "age/poids" dans le nom des modeles de la tete et de la coiffure.
    # Curseurs Age et Poids de la salle de relookage (relook_age) ; poitrine de la fiche (+0x10).
    years, value, enh = (tuple(age) + (60.0, 0.0))[:3] if isinstance(age, (tuple, list)) else (age, 60.0, 0.0)
    years, value = relook_age((years, value), spec)
    eyes = spec.get("couleur_yeux")
    fields = [str(round(years)), str(round(value)), str(int(eyes)) if isinstance(eyes, int) and 0 <= eyes < 12 else "", f"{chest(enh):.2f}" if chest(enh) else ""]
    age = "/".join(fields).rstrip("/")
    shape = morph_suffix(age)
    # Pieces du costume (salle de relookage) : variante des textures dans le nom du corps, modeles affiches en plus.
    code = piece_code(spec.get("pieces"))
    # Corps : costume|tete|ongles|pieces|tatouage|maquillage sur corps (champs vides retires a la fin).
    body = "|".join([costume, spec["tete"].lower(), nails, code, layers["tatouage"], layers["masque"]]).rstrip("|")
    meshes = [body + shape, f"{spec['tete'].lower()}|{age}|{makeup if makeup.strip(',') else ''}|{costume_mesh(costume, entries)}|{hair}:{suffix}",
              f"{hair}|{suffix}|{spec['tete'].lower()}|{age}"]
    shown = piece_choices(costume, code, entries, hair)[1]
    # Pieces marquees 8 (octet +0x21 de leur fiche) : deformees comme le corps (FUN_009d20c0 -> FUN_009dbd30).
    fitted = {o for p in costume_pieces(costume, entries) if p["deforme"] for o in p["options"] if o}
    meshes += [word + "|" + (shape if word in fitted else "") for word in shown]
    # Accessoires des mods (modding phase 4, cle "accessoires_mods" de l'acteur) : portes en plus des pieces du costume,
    # deformes comme le corps s'ils ont des formes Poids / Poitrine. Chapeau (sorte 1) : comme une piece du jeu, pas avec
    # une coupe [no hat] ; il aplatit la coupe si le costume n'en porte pas.
    extras = [w.lower() for w in (spec.get("accessoires_mods") or []) if str(w).lower() in PIECES_MODS and str(w).lower() in entries]
    if not hat_allowed(hair, entries):
        extras = [w for w in extras if PIECES_MODS[w]["sorte"] != 1]
    meshes += [w + "|" + (shape if morph_blocks(w, entries) is not None else "") for w in extras]
    # Masque latex (FUN_009d20c0 : FUN_009ccb60 vrai -> modeles de la tete et de la coiffure caches) ; sa texture prend
    # la variante de la couleur choisie (FUN_00981ee0) : nom "masque|@couleur".
    number, colour, _ = latex_choice(costume, code, entries)
    if number:
        meshes = [m if not m.split("|")[0].startswith("latex_") else m.split("|")[0] + f"|@{colour}" for m in meshes
                  if not (m.startswith(spec["tete"].lower() + "|") or m.startswith(f"{hair}|"))]
        # Chapeaux et lunettes des mods caches sous le masque, comme ceux du costume (FUN_009d20c0).
        meshes = [m for m in meshes if PIECES_MODS.get(m.split("|")[0], {}).get("sorte") not in (1, 5)]
    # Costume a tete propre (octet 7 du .cos -> costume +0xa4 bit 0x1000, FUN_009ced70 ; MoviesSE.exe FUN_009d20c0, LU
    # 2026-11-16) : le jeu n'accroche a l'acteur ni le modele de la tete (+0x14) ni celui de la coiffure (+0x1c), FUN_00983100
    # saute. 64 costumes : aliens, robots, momies, squelette, fantomes, gorille, poulet, lapin, m_sensei, patients bandes...
    # Avant : tete et cheveux de l'acteur dessines a travers la tete du costume (alien m_fut_alien_tz2_1).
    if own_head_costume(costume, entries):
        meshes = [m for m in meshes if not (m.startswith(spec["tete"].lower() + "|") or m.startswith(f"{hair}|"))]
        # Tete faite sur le squelette du visage (mods) : son cou est soude au corps du costume (weld_own_neck).
        meshes = [m.replace("|", f"|^{costume_mesh(costume, entries)}", 1) if m.split("|")[0].endswith(".msh") and msh.read(m.split("|")[0], entries).find(b"fa_jaw\0") >= 0 else m for m in meshes]
    # Chapeau porte : la coiffure s'aplatit dessous (hair_parts).
    hat = worn_hat(costume, code, entries, hair) or next((w for w in extras if PIECES_MODS[w]["sorte"] == 1 and any(m.startswith(w + "|") for m in meshes)), "")
    if hat:
        meshes = [m + f"|{hat}" if m.startswith(f"{hair}|{suffix}|") else m for m in meshes]
    # Piece qui couvre la tete (capuche, casque...) : le jeu ne dessine plus le modele de la coiffure (FUN_009d20c0,
    # drapeau 0x400 du modele, pose par FUN_009deb10 d'apres le bit 0x10 de l'octet +0x15 du .msh).
    if any(msh.read(word, entries)[0x15] & 0x10 for word in list(shown) + [w for w in extras if any(m.startswith(w + "|") for m in meshes)]):
        meshes = [m for m in meshes if not m.startswith(f"{hair}|")]
    out = {"modeles": meshes, "corps": costume_mesh(costume, entries), "correction_tete": head_fix(costume_mesh(costume, entries), entries), "defaut": "idle_female.anm" if gender == "f" and "idle_female.anm" in entries else "idle_male.anm", "position": [round(v, 3) for v in start[:3]], "angle": round(start[3], 1)}
    # Tete dont les expressions (fe_*.anm) animent aussi une tete apportee par le costume (os_visage).
    out["tete_visage"] = spec["tete"].lower()
    # Zones de couleur des modeles des mods portes (gltf_import.ZONE_TEINTE) : couleur de depart et couleur choisie.
    zones = mod_zones(meshes, entries)
    if zones:
        out["zones"] = zones
        chosen = {}
        for k, v in (spec.get("teintes") or {}).items():
            m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(v))
            if str(k) in zones and m:
                n = int(m.group(1), 16)
                chosen[str(k)] = [round((n >> s & 255) / 255, 4) for s in (16, 8, 0)]
        if chosen:
            out["teintes"] = chosen
    return out


def mod_zones(meshes, entries):
    """{"n": couleur de depart} des zones de couleur des modeles virtuels (mods) parmi les modeles d'un acteur."""
    zones = {}
    for name in meshes:
        base = name.split("|")[0].split("~")[0]
        if base.endswith(".cos") and base in msh.VIRTUELS:
            base = costume_mesh(base, entries)
        if base not in msh.VIRTUELS:
            continue
        for b in getattr(msh.read(base, entries), "lots", None) or []:
            z = b["rendu"].get("zone_teinte")
            if z:
                zones.setdefault(str(z), b["rendu"].get("couleur") or [1, 1, 1])
    return zones
