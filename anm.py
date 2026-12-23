"""Lecture des animations .anm (decodeur du jeu : FUN_00a4db20).

Fichier : +4 nombre d'acteurs, +5 nombre d'objets attaches, +6 images, +8 placement du 1er acteur (4 x 3 flottants),
+0x38 un mot, puis placement des autres acteurs ; ensuite, pour chaque acteur, un bloc :
  u32 images ; +0 nombre d'os ; +4 distance parcourue ; +0x10 cap ; +0x18 echelle des positions ; +0x1C parents ; +0x3C os.
Os : u16 drapeau et 2 octets. Drapeau 1 : 3 pistes d'angles, alignement sur 4, puis decalage en 3 flottants.
Drapeau 0 (racine, epaules) : 3 pistes d'angles, alignement, 3 pistes de position, alignement.
Piste : u16 masque, puis mots jusqu'au nombre d'images : sans le bit du masque, valeur simple ;
avec ce bit, on l'enleve pour obtenir une repetition, et le mot suivant est repete.
Angle = (valeur / 32767 - 1) * pi. Position = (valeur / 32767.5 - 1) * echelle.
"""
import math, os, struct, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import msh


def read_track(d, q, frames):
    mask = struct.unpack_from("<H", d, q)[0]
    q += 2
    out = []
    while len(out) < frames:
        w = struct.unpack_from("<H", d, q)[0]
        q += 2
        if mask & w == 0:
            out.append(w)
        else:
            count = (((w - mask) >> 1) & 0xFFFF & ((~(mask - 1)) >> 1) & 0xFFFF) | ((mask - 1) & 0xFFFF & w)
            out += [struct.unpack_from("<H", d, q)[0]] * count
            q += 2
    return out[:frames], q


def triple(d, q, frames):
    out = []
    for _ in range(3):
        values, q = read_track(d, q, frames)
        out.append(values)
    return np.array(out, dtype=np.float64).T, (q + 3) & ~3


def _euler(a):
    """Rz * Ry * Rx, comme acteurs.euler et le jeu (FUN_009ab3f0)."""
    cx, sx, cy, sy, cz, sz = math.cos(a[0]), math.sin(a[0]), math.cos(a[1]), math.sin(a[1]), math.cos(a[2]), math.sin(a[2])
    return np.array([[cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx], [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx], [-sy, cy * sx, cy * cx]])


def _log(m):
    c = max(-1.0, min(1.0, (np.trace(m) - 1) / 2))
    t = math.acos(c)
    w = np.array([m[2, 1] - m[1, 2], m[0, 2] - m[2, 0], m[1, 0] - m[0, 1]])
    return w * (0.5 if t < 1e-9 else t / (2 * math.sin(t))) if t < math.pi - 1e-6 else w * 0 + np.sqrt(np.maximum(np.diag(m) + 1, 0) / 2) * math.pi


def _exp(v):
    t = float(np.linalg.norm(v))
    if t < 1e-12:
        return np.eye(3)
    k = v / t
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(t) * K + (1 - math.cos(t)) * K @ K


def reparer_cardan(A):
    """Images bloquees en cardan (2026-11-14) : l'exportateur des animations ecrit l'angle du milieu a +-pi/2 PILE (0x4000 /
    0xBFFF) et le 3e a 0 quand l'os est presque a la verticale de l'axe ; la petite inclinaison reelle (cos de l'angle du
    milieu ~ 0,01) est perdue. Le bassin vit souvent la (repos a ~ -89 degres) : din_waitress_idle (role 4 de
    murder_scene, images 21-24 et 44-47) bascule de 0,8 degre d'un coup, pieds et tete sautent de ~1 cm pendant 4 images.
    1442 animations ont au moins un os touche (sauts jusqu'a 20 degres). Le jeu lit ces valeurs telles quelles
    (FUN_009860b0 -> FUN_009856f0 : angles -> matrice -> quaternion par image) et montre donc les memes saccades ;
    reparation voulue par l'utilisateur, partout.
    A ce blocage seule la torsion (x + z a -pi/2, x - z a +pi/2) a un sens ; on la garde et on remet l'inclinaison perdue,
    interpolee entre les images non bloquees voisines (residu = rotation de l'image voisine par rapport a sa propre torsion
    bloquee). Les images ou l'os est vraiment a la verticale gardent un residu nul."""
    A = np.array(A, dtype=np.float64)
    lock = np.abs(np.abs(A[:, 1]) - math.pi / 2) < 1e-4
    if not lock.any() or lock.all():
        return A
    good = np.flatnonzero(~lock)
    for i in np.flatnonzero(lock):
        sign = 1.0 if A[i, 1] > 0 else -1.0

        def residu(j):
            return _log(_euler((A[j, 0] - sign * A[j, 2], A[i, 1], 0.0)).T @ _euler(A[j]))
        k = np.searchsorted(good, i)
        p = good[k - 1] if k > 0 else None
        q = good[k] if k < len(good) else None
        if p is None or q is None:
            v = residu(q if p is None else p)
        else:
            w = (i - p) / (q - p)
            v = residu(p) * (1 - w) + residu(q) * w
        m = _euler(A[i]) @ _exp(v)
        A[i] = (math.atan2(m[2, 1], m[2, 2]), math.asin(max(-1.0, min(1.0, -m[2, 0]))), math.atan2(m[1, 0], m[0, 0]))
    return A


def actor_count(d):
    return d[4]


def parse_block(d, base, frames):
    bones = d[base]
    scale = struct.unpack_from("<f", d, base + 0x18)[0]
    # Apres l'en-tete du bloc (0x1C octets) : un octet de parent par os, aligne sur 4 (0x3C pour les 30 os d'un corps,
    # plus loin pour les 35 os du visage des fe_*.anm).
    q, angles, positions, offsets = (base + 0x1C + bones + 3) & ~3, [], [], []
    for _ in range(bones):
        flag = struct.unpack_from("<H", d, q)[0]
        q += 4
        first, q = triple(d, q, frames)
        angles.append(reparer_cardan((first / 32767.0 - 1.0) * math.pi))
        if flag == 0:
            second, q = triple(d, q, frames)
            positions.append((second / 32767.5 - 1.0) * scale)
            offsets.append(None)
        else:
            positions.append(None)
            offsets.append(struct.unpack_from("<3f", d, q))
            q += 12
    return {"images": frames, "angles": angles, "positions": positions, "offsets": offsets, "fin": q, "taille": len(d),
            "distance": struct.unpack_from("<f", d, base + 4)[0], "cap": struct.unpack_from("<f", d, base + 0x10)[0], "echelle": scale,
            # Deplacement de l'acteur sur toute l'animation (avant, cote, haut) et rotation : le jeu l'applique lineairement (FUN_00a43310).
            "deplacement": list(struct.unpack_from("<3f", d, base + 4)) + [struct.unpack_from("<f", d, base + 0x10)[0]]}


def parse(d, role=0):
    """Bloc du role demande (le dernier si l'animation a moins d'acteurs) et son placement dans la scene."""
    count = max(d[4], 1)
    frames = struct.unpack_from("<H", d, 6)[0]
    placements = [struct.unpack_from("<12f", d, 8)] + [struct.unpack_from("<12f", d, 0x3C + i * 48) for i in range(count - 1)]
    base = 0x40 + (count - 1) * 48
    block = None
    for i in range(min(role, count - 1) + 1):
        block = parse_block(d, base, frames)
        base = block["fin"] + 4
    # La matrice du 1er acteur ne sert pas au rendu (verifie : sans elle, aucun saut entre deux animations d'une scene) ;
    # celles des suivants les placent par rapport a lui.
    block["placement"] = placements[min(role, count - 1)] if min(role, count - 1) else (1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0)
    return block


def extras(d, index=0):
    """Objets animes par ce fichier (+5 : leur nombre) : apres les acteurs, nom sur 32 octets, un mot, echelle,
    puis par image 12 octets : position sur 3 u16, angles sur 3 u16, dans le repere du noeud de la scene.
    Plusieurs pistes peuvent porter le meme nom (cocktail_juggle : deux bottle_ca_). Le mot apres le nom les distingue :
    bit 0x40 = piste numerotee, numero = bits 2-5 (0x43 -> 0, 0x47 -> 1). Comme le jeu (FUN_009850c0) : un objet prend la
    premiere piste de son nom, sauf si elle est numerotee et que l'objet a un numero non nul (commande setpropindexN,
    flm.prop_indices) : il prend alors la piste de ce numero."""
    count, frames = d[5], struct.unpack_from("<H", d, 6)[0]
    if not count:
        return {}
    q = 0x3C
    if d[4]:
        base = 0x40 + (d[4] - 1) * 48
        for _ in range(d[4]):
            q = parse_block(d, base, frames)["fin"]
            base = q + 4
    out, first = {}, {}
    for _ in range(count):
        name = d[q:q + 32].split(b"\0")[0].decode("latin1").lower()
        word = struct.unpack_from("<I", d, q + 32)[0]
        scale = struct.unpack_from("<f", d, q + 36)[0]
        keys = np.frombuffer(d, dtype="<u2", count=frames * 6, offset=q + 40).reshape(frames, 6).astype(np.float64)
        track = ((keys[:, :3] / 32767.5 - 1.0) * scale, reparer_cardan((keys[:, 3:] / 32767.0 - 1.0) * math.pi))
        if name not in first:
            first[name] = word
            out[name] = track
        elif index and first[name] & 0x40 and word & 0x40 and (word >> 2) & 0xF == index:
            out[name] = track
        q += 40 + frames * 12
    return out


if __name__ == "__main__":
    from analyse_lib import pak_entries
    e = pak_entries()
    names = [k for k in e if k.endswith(".anm")]
    bad, shown, roles = 0, [], {}
    for name in names[::4]:
        d = msh.read(name, e)
        try:
            base = None
            for role in range(max(d[4], 1)):
                p = parse(d, role)
            roles[d[4]] = roles.get(d[4], 0) + 1
            rest = len(d) - p["fin"]
            if rest and not d[5]:
                bad += 1
                shown.append((name, d[4], rest))
        except Exception as x:
            bad += 1
            shown.append((name, d[4], d[5], repr(x)[:40]))
    print("testees", len(names[::4]), "problemes", bad, shown[:12], "acteurs", roles)
    p = parse(msh.read("kiss_1_into.anm", e), 1)
    print(p["placement"], p["echelle"], p["fin"], p["taille"])
