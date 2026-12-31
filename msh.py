"""Lecture de la geometrie des .msh.

Entete : version, nombre de textures, de materiaux, de blocs de collision ; noms des textures sur 32 octets a 0x24,
puis materiaux de 24 octets : octet 0 texture, 1 reflet, 2 ombres precalculees, 3 masque du reflet (alpha de cette texture),
4 double face (suppose), 7 melange, 8 decoupe, 13 force du reflet, 14 type (5 sans texture : masque invisible, suppose), 16-18 couleur.
Noeud (h = son adresse) : h+52 materiau, h+56 triangles, h+60 sommets, h+64 112 ou 368, h+0x50 bornes du fichier,
h+0x68 bornes des textures (min u, v, max u, v), h+0x8C indices sur 16 bits, puis sommets de 16 octets :
x, y, z non signes sur 16 bits (0 = bas des bornes, 65535 = haut), 4e mot, 4 octets, u, v non signes sur 16 bits.
La position est deja dans le repere du decor.
"""
import os, re, struct, sys, zlib
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from analyse_lib import pak_entries
import libelles


# Modeles des mods portes par les acteurs (corps, coiffures, pieces ; modding phase 4, mods.py) : nom -> fonction(entries)
# qui rend un .msh "virtuel" (ModMsh : octets d'un .msh du jeu qui donne squelette et en-tete, lots tires du modele du mod),
# ou None si cette table n'a pas le mod (table du jeu sans les mods de l'envoi au jeu : le vrai fichier).
VIRTUELS = {}


class ModMsh(bytes):
    """Octets d'un .msh du jeu (gabarit) dont les lots viennent d'un modele de mod : lots (comme batches), formes (comme
    acteurs.morph_blocks), sol (comme walk_floor) ou None."""
    lots = None
    formes = None
    sol = None
    # Modeles qui bougent (phase 5) : squelette [(nom, parent, repos)], fonction animation -> matrices de la vue (ou None :
    # celle du jeu), nom de l'animation d'attente, noeud de l'objet du jeu ([matrice], [nom]).
    os = None
    animer = None
    attente = None
    noeuds = None


def read(name, entries):
    """Contenu du .msh, compresse parfois sur plusieurs niveaux dans le pak."""
    virtuel = VIRTUELS.get(name.lower())
    if virtuel is not None:
        d = virtuel(entries)
        if d is not None:
            return d
    return read_raw(name, entries)


def read_raw(name, entries):
    """Comme read, sans les modeles virtuels des mods."""
    pak, off, comp, _ = entries[name.lower()]
    # Fichier hors archive (star du StarMaker, stars.inscrire : chemin absolu) : lu tel quel, sans compression.
    # Mod de Machinimax (mods.py) aussi : une image .png / .jpg... y devient un DDS.
    if os.path.isabs(pak):
        import mods
        return mods.contenu(pak)
    with open(os.path.join(libelles.PAK, pak), "rb") as f:
        f.seek(off)
        d = f.read(comp)
    d = inflate(d)
    while d[:4] == b"zcmp":
        d = inflate(d)
    return d


def inflate(d):
    """Flux zlib d'un bloc : apres un en-tete (16 octets dans le pak, 20 pour 'zcmp' : taille compressee, taille, ...). Un champ
    de l'en-tete peut contenir par hasard 78 DA (p_rose_dozen.msh : 0xDA78 a +12) : on essaie chaque debut possible."""
    marker = bytes((0x78, 0xDA))
    at = d.find(marker)
    while at != -1 and at < 64:
        try:
            return zlib.decompress(d[at:])
        except zlib.error:
            at = d.find(marker, at + 1)
    return zlib.decompress(d[d.find(marker):])


def header_size(d):
    """Taille de l'en-tete d'un .msh (FUN_009dadd0, LU 2026-11-15) : 0x18 octets, puis un mot de plus pour chacun des bits
    0x02, 0x40 et 0x80 de l'octet 0x16 ; la table des noms de textures suit. Le plus souvent 0x24 (octet 0x16 = 0xc2...),
    0x20 pour 165 modeles (0x42 : cos_m_fut_robot_tz2, cos_m_fut_tz3_3...) : lus a 0x24, leurs noms perdaient 4 lettres
    ("tz2_head..." pour "rob_tz2_head...", textures introuvables, robots blancs) et la table des materiaux etait decalee."""
    flags = d[0x16]
    return 0x18 + 4 * (bool(flags & 0x02) + bool(flags & 0x40) + bool(flags & 0x80))


def batches(d):
    """Liste des noeuds : on les reconnait a leurs bornes, identiques dans tout le fichier. Premier lot avec une vraie matrice
    de rotation ; a defaut (axe.msh : pas de matrice lisible), comme avant sans ce test."""
    if getattr(d, "lots", None) is not None:
        return [dict(b) for b in d.lots]
    try:
        found = _batches(d, True)
    except (TypeError, ValueError, struct.error):
        found = []
    return found or _batches(d, False)


def _batches(d, strict):
    _, count, materials, _ = struct.unpack_from("<4I", d)
    head = header_size(d)
    names = [d[head + i * 32:head + (i + 1) * 32].split(b"\0")[0].decode("latin1") for i in range(count)]
    table = head + count * 32
    out, q = [], table + materials * 24
    bounds = None
    limit = len(d) - 0x8C
    while q < limit:
        material, nt, nv, kind = struct.unpack_from("<4I", d, q + 52)
        # En-tete de lot de taille variable (MoviesSE.exe FUN_009dcb40, LU 2026-11-16) : materiau, triangles, sommets, type,
        # puis 3 mots si le bit 0x10 du type, le bloc de FUN_009dad00 (0x38 octets : bornes, uv a +0x18, uv2 a +0x28) si 0x20,
        # 1 mot si 0x40, puis les indices. Avant : tout suppose present (0x71) ; un lot 0x31 (sans le mot 0x40,
        # acc_fut_tz3_alien_1_v00 : tete et bras de f_fut_alien_tz3_2) n'etait pas lu.
        block, indices = q + 52 + 0x10 + (12 if kind & 0x10 else 0), None
        if kind & 0x20:
            indices = block + 0x38 + (4 if kind & 0x40 else 0)
        # Le dernier mot vaut 112 ou 368 dans les decors, mais autre chose sur les objets : les bornes suffisent ensuite.
        if indices and (bounds is not None or kind) and 0 < nv <= 65536 and 0 < nt <= 200000 and material < max(materials, 1) and indices + nt * 6 <= len(d):
            here = struct.unpack_from("<6f", d, block)
            sane = all(v == v and abs(v) < 5000 for v in here) and all(here[i] <= here[i + 3] for i in range(3))
            # Les sommets sont alignes sur 4 octets : 2 octets de bourrage si le nombre de triangles est impair.
            vertices = (indices + nt * 6 + 3) & ~3
            # Premier lot : il porte la matrice du noeud 0, une vraie rotation (determinant 1). Sans ce test, un faux depart
            # 4 octets trop tot passait (p_bottle_whiskey : "1 triangle, 88 sommets" au lieu de 88 / 128, bouteille invisible).
            # Noeud (FUN_009deb10) : mot (octet 3 = drapeaux), matrice de 12 flottants, puis 1 mot seulement si le drapeau 0x10
            # du noeud : la matrice est 52 octets avant le materiau, ou 48 sans ce mot.
            at = q
            if sane and bounds is None and strict:
                def rotation(o):
                    m3 = np.array(struct.unpack_from("<9f", d, o), dtype=np.float64).reshape(3, 3)
                    return bool(np.all(np.isfinite(m3))) and abs(abs(np.linalg.det(m3)) - 1) < 0.05
                if rotation(q):
                    pass
                elif q + 4 >= 4 and not d[q + 3] & 0x10 and rotation(q + 4):
                    at = q + 4
                else:
                    sane = False
            if sane and (bounds is None or here == bounds) and vertices + nv * 16 <= len(d):
                ix = np.frombuffer(d, dtype="<u2", count=nt * 3, offset=indices)
                if int(ix.max()) < nv:
                    bounds = here
                    raw = np.frombuffer(d, dtype="<i2", count=nv * 8, offset=vertices).reshape(-1, 8)
                    record = d[table + material * 24:table + material * 24 + 24]
                    out.append({"at": at, "bloc": block, "material": names[record[0]] if record[0] < count else "", "alpha": bool(record[7]), "kind": kind, "materiau_index": material, "indices": ix.copy(), "raw": raw, "end": vertices + nv * 16, "uvmap": struct.unpack_from("<4f", d, block + 0x18)})
                    # Un lot sans matrice commence 52 octets avant son materiau : il peut chevaucher la fin de celui-ci.
                    q = vertices + nv * 16 - 52
                    continue
        q += 2
    # Eclairage precalcule : 4 octets par sommet apres les sommets (bit 0x100 du type).
    for i, b in enumerate(out):
        record = d[table + b["materiau_index"] * 24:table + b["materiau_index"] * 24 + 24]
        b["lightmap"] = None
        b["cache"] = record[0] >= count and record[14] == 5
        # Octet 7 -> materiau de type 5 (melange), octet 8 -> test alpha 0x20000000 en plus (FUN_009deb10) : les deux ensemble
        # = pixels d'alpha > 100/255 gardes ET melanges (vitres window_04/05 de set_bombedstreet, scene sniper : verre
        # semi-transparent dans le jeu ; la vue les rendait opaques en ne gardant que la decoupe).
        # Couleur du materiau (octets 16-19, D3DCOLOR B, G, R, A ; LU 2026-11-15) : FUN_009deb10 la range a +0 du materiau
        # du jeu, et FUN_009911b0 ne la passe (D3DRS_TEXTUREFACTOR) qu'aux materiaux de type 0 (sans texture : octet 0 =
        # 0xff, sans melange, octet 12, bit 0 de l'octet 14 ni bit 2 de l'octet 4), ou elle multiplie l'eclairage (couleur
        # / 255) ; SetMaterial est blanc pour tout (une seule fois au demarrage). Un materiau texture (type 3 : texture x
        # eclairage, puis eclairage precalcule) l'ignore. Avant : "0x96 = neutre" (suppose) applique a tous les lots gris,
        # textures compris : corps de f_70s_3 a 0,49 (trop sombre, capture de l'utilisateur), set_bar x 1,53, chien x 0,61.
        plain = record[0] == 0xFF and not record[7] and not record[12] and not record[14] & 1 and not record[4] & 4
        # Decoupe sans melange (octet 8 sans octet 7 ; LU 2026-12-28) : le materiau reste de type 3, ou FUN_009911b0 coupe l'alpha
        # de la texture (ALPHAOP = DISABLE) ; le test alpha porte alors sur l'alpha de l'eclairage (1) et garde tout : lot plein.
        # 39 materiaux sur 1 119 : carrosseries de p_car_1990_sprt et p_car_1960_300f (leur alpha n'est que le masque du
        # reflet), lp_tree_pine02/03, set_bank... Avant : decoupes par la vue, voiture de sport 1990 sans carrosserie.
        b["rendu"] = {"melange": bool(record[7]), "decoupe": bool(record[7] and record[8]), "double": bool(record[4]), "couleur": [round(v / 255, 3) for v in record[18:15:-1]] if plain else None,
                      # Ecriture de profondeur (FUN_009deb10 : bit 0x40000000 = pas de bit 2 de l'octet 14 ; FUN_009911b0 -> ZWRITEENABLE).
                      "profondeur": not record[14] & 2,
                      # Eclairage D3D coupe (FUN_009deb10 0x9def7f : bit 0x1000000 = LIGHTING, pose si PAS de bit 3 de l'octet
                      # 14) : vitres 0x4C de 13 voitures (1940, 1970, 1980, 2000...), 110 materiaux en 0x0C/0x4C.
                      "sans_eclairage": bool(record[14] & 8),
                      # Lot qui recoit l'ombre des acteurs (FUN_009deb10 0x9df9a0 : bit 0x80 du type -> lot +8 bit 0x40000, et
                      # decor +0xe4 bit 0x4000 ; FUN_00a49770 le redessine en multiplication par la texture d'ombre).
                      "recoit_ombre": bool(b["kind"] & 0x80)}
        # Defilement de la texture (FUN_009a3870, chaque image : decalage += octet x duree en ms / 256 000, partie
        # fractionnaire ; FUN_00a704b0 l'ajoute aux u, v) : octet 20 en u, 21 en v, soit octet / 256 par seconde. Eau de la
        # douche (5, 100), boues de set_corridortz2 / set_bridgetz3 (0, 30). L'octet 22 (rotation) n'est pas rendu.
        if record[20] or record[21]:
            b["rendu"]["defile"] = [record[20] / 256, record[21] / 256]
        # Eau (FUN_009deb10 : octet 10 ou 11 -> FUN_00995ab0, materiau de type 0x16 = D3DTOP_BUMPENVMAP, FUN_009911b0) : relief
        # Water.raw (vue3d "water.raw.png") lu a la position monde x 0,2, eau a la position monde x 0,02 decalee par le relief
        # tourne de 4 rad/s (FUN_00995640). Octet 11 (drapeau 0x20, eau du bain water2.dds) : sans translation ; octet 10 seul :
        # relief + 0,09 / s et eau + 0,00667 / s.
        if record[10] or record[11]:
            b["rendu"]["eau"] = {"fixe": bool(record[11])}
        if record[1] < count and record[13]:
            b["rendu"].update(reflet=names[record[1]], force=round(record[13] / 255, 3), masque=record[3] == record[0])
            # Masque du reflet pris a une AUTRE texture (37 materiaux : taxi 1970 -> alpha de p_car_police_70.dds, meme
            # modele) : sans lui, reflet a pleine force partout (taxi delave).
            if record[3] < count and record[3] != record[0] and names[record[3]].lower().endswith(".dds") and len(names[record[3]]) > 4:
                b["rendu"]["masque_texture"] = names[record[3]].lower()
        if b["kind"] & 0x100 and record[2] < count and b["end"] + len(b["raw"]) * 4 <= len(d):
            rect = struct.unpack_from("<4f", d, b["bloc"] + 0x28)
            raw = np.frombuffer(d, dtype="<u2", count=len(b["raw"]) * 2, offset=b["end"]).reshape(-1, 2) / 65535.0
            b["lightmap"] = names[record[2]]
            b["uv2"] = np.column_stack((rect[0] + raw[:, 0] * (rect[2] - rect[0]), rect[1] + raw[:, 1] * (rect[3] - rect[1]))).astype("<f4")
    # Noeud invisible (MoviesSE.exe FUN_009deb10 0x9df7a2 : bits 0x0c du 4e octet du noeud -> noeud +0x28 x 2 ;
    # FUN_00a46a70 : noeud +0x28 & 0x10, soit le bit 0x08 du fichier, -> jamais dessine, sauf option de debogage 0x105bea0).
    # Pose sur tous les noeuds _invisible_ des decors (boite grise de 25 x 17 m sous le sol de set_bridgetz1, a fleur du sol).
    # Un lot sans matrice propre reste sur le noeud precedent.
    hidden = False
    for b in out:
        values = struct.unpack_from("<12f", d, b["at"])
        if all(v == v for v in values) and abs(sum(v * v for v in values[:3]) - 1) < 0.02 and abs(sum(v * v for v in values[3:6]) - 1) < 0.02:
            hidden = b["at"] >= 4 and bool(d[b["at"] - 1] & 0x08)
        if hidden:
            b["cache"] = True
    center = np.array([(bounds[i] + bounds[i + 3]) / 2 for i in range(3)])
    half = np.array([(bounds[i + 3] - bounds[i]) / 2 for i in range(3)])
    for b in out:
        # Entiers non signes, de 0 au bas des bornes jusqu'a 65535 en haut.
        b["positions"] = ((b["raw"][:, :3].astype(np.int32) & 0xFFFF) / 65535.0 * (half * 2) + center - half).astype("<f4")
        # Bornes des textures : minimum u, v puis maximum u, v, comme le rectangle de l'eclairage juste apres.
        low_u, low_v, high_u, high_v = b["uvmap"]
        uv = (b["raw"][:, 6:8].astype(np.int32) & 0xFFFF) / 65535.0
        b["uvs"] = np.column_stack((low_u + uv[:, 0] * (high_u - low_u), low_v + uv[:, 1] * (high_v - low_v))).astype("<f4")
    return out


def walk_floor(d):
    if getattr(d, "lots", None) is not None:
        return d.sol
    return _walk_floor(d)


def _walk_floor(d):
    """Sol de marche du decor, tel que le jeu le lit (MoviesSE.exe) : FUN_009deb10 lit apres les materiaux des maillages
    simples (FUN_009e7270 : u16 sommets, u16, u16 triangles, u16, sommets x y z flottants, indices u16, aligne sur 4) ;
    le 1er si l'octet 0x13 de l'en-tete est pose, puis le sol si le bit 0x10 de l'octet 0x16 l'est. FUN_00a488c0 en fait
    des triangles (sommet le plus haut en premier, FUN_00a48670), FUN_00a487c0 les trie du plus haut au plus bas (somme
    des z) et retire les murs (normale |z| < 0,1) ainsi que le dernier triangle garde, s'il y a des murs. Hauteur d'un
    point (FUN_00a48310) : 1er triangle qui le contient en x, y ; aucun = 0. Renvoie (sommets (n, 3, 3), normales, d)."""
    _, count, materials, _ = struct.unpack_from("<4I", d)
    q = header_size(d) + count * 32 + materials * 24
    blocks = []
    for present in (d[0x13], d[0x16] & 0x10):
        if not present:
            blocks.append(None)
            continue
        nv, _, nt, _ = struct.unpack_from("<4H", d, q)
        v = np.frombuffer(d, dtype="<f4", count=nv * 3, offset=q + 8).reshape(-1, 3).astype(np.float64)
        ix = np.frombuffer(d, dtype="<u2", count=nt * 3, offset=q + 8 + nv * 12).reshape(-1, 3)
        blocks.append(v[ix])
        q = (q + 8 + nv * 12 + nt * 6 + 3) & ~3
    tris = blocks[1]
    if tris is None or not len(tris):
        return None
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    size = np.linalg.norm(n, axis=1)
    n = n / np.where(size > 0, size, 1)[:, None]
    good = (np.linalg.norm(n, axis=1) >= 0.99) & (np.abs(n[:, 2]) >= 0.1)
    # Tri a bulles du jeu : murs en fin de liste, triangles hauts d'abord (stable a egalite).
    order = sorted(range(len(tris)), key=lambda i: (not good[i], -float(tris[i, :, 2].sum())))
    keep = [i for i in order if good[i]]
    if len(keep) < len(tris):
        keep = keep[:-1]
    tris, n = tris[keep], n[keep]
    plane = -(n * tris[:, 0]).sum(1)
    return tris, n, plane


SOLS = {"earth": 1, "sand": 2, "water": 3, "grass": 4, "metal": 5, "wood": 6, "carpet": 7, "concrete": 8, "tile": 9}


def rooms(d):
    """Zones de sol du decor (bruits de pas), lues comme le jeu (FUN_009deb10) : apres les maillages simples du sol
    (FUN_009e7270, dans l'ordre : octet 0x13 ; bit 0x10, 0x08 de l'octet 0x16 ; bit 0x04 de 0x15 ; 0x04 de 0x16 ; 0x02 de
    0x15 ; 0x01 de 0x16), le mot +0x20 de l'en-tete donne le nombre de zones : nom sur 32 octets puis maillage simple.
    Decors (nom set_...) : zones triees par le numero de "room_<n>_<sol>" (FUN_009b7af0, tri a bulles), sol lu apres le
    2e "_" (FUN_00a14510 : earth 1, sand 2, water 3, grass 4, metal 5, wood 6, carpet 7, concrete 8, tile 9 ; nom exact).
    Renvoie [(numero, nom, sol, triangles (n, 3, 3))]."""
    _, count, materials, _ = struct.unpack_from("<4I", d)
    q = header_size(d) + count * 32 + materials * 24

    def simple(q):
        nv, _, nt, _ = struct.unpack_from("<4H", d, q)
        v = np.frombuffer(d, dtype="<f4", count=nv * 3, offset=q + 8).reshape(-1, 3).astype(np.float64)
        ix = np.frombuffer(d, dtype="<u2", count=nt * 3, offset=q + 8 + nv * 12).reshape(-1, 3)
        return v[ix], (q + 8 + nv * 12 + nt * 6 + 3) & ~3

    for present in (d[0x13], d[0x16] & 0x10, d[0x16] & 0x08, d[0x15] & 0x04, d[0x16] & 0x04, d[0x15] & 0x02, d[0x16] & 0x01):
        if present:
            q = simple(q)[1]
    out = []
    for _ in range(struct.unpack_from("<I", d, 0x20)[0]):
        name = d[q:q + 32].split(b"\0")[0].decode("latin1")
        tris, q = simple(q + 32)
        m = re.match(r"\D*(\d+)", name[5:])
        number = int(m.group(1)) if m else 0
        under = name.find("_", 5)
        out.append((number, name, SOLS.get(name[under + 1:], 0) if under >= 0 else 0, tris))
    out.sort(key=lambda r: r[0])
    return out


def ground_at(zones, x, y):
    """Sol sous (x, y) (FUN_00973fb0) : la premiere zone (par numero) dont un triangle contient le point vu de dessus
    (FUN_009e8300) ; 0 hors des zones (le jeu garde alors le son FOOTSTEP)."""
    for _, _, ground, tris in zones or []:
        if not len(tris):
            continue
        a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
        def side(p, q):
            return (p[:, 0] - x) * (q[:, 1] - y) - (p[:, 1] - y) * (q[:, 0] - x)
        s1, s2, s3 = side(a, b), side(b, c), side(c, a)
        if np.any(((s1 <= 0) & (s2 <= 0) & (s3 <= 0)) | ((s1 >= 0) & (s2 >= 0) & (s3 >= 0))):
            return ground
    return 0


def floor_at(floor, x, y):
    """Hauteur du sol du jeu sous (x, y) (FUN_00a48310), 0 hors du sol."""
    if floor is None:
        return 0.0
    tris, n, plane = floor
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    def side(p, q):
        return (p[:, 0] - x) * (q[:, 1] - y) - (p[:, 1] - y) * (q[:, 0] - x)
    s1, s2, s3 = side(a, b), side(b, c), side(c, a)
    inside = ((s1 <= 0) & (s2 <= 0) & (s3 <= 0)) | ((s1 >= 0) & (s2 >= 0) & (s3 >= 0))
    hit = np.nonzero(inside)[0]
    if not len(hit):
        return 0.0
    i = hit[0]
    z = -(n[i, 0] * x + n[i, 1] * y + plane[i]) / n[i, 2]
    return float(min(z, tris[i, :, 2].max()))


def position_digits(arrays):
    """Decimales des positions envoyees a la vue : un dix-millieme de la taille du modele, 1 mm au plus gros, 0,01 mm au
    plus fin (2026-11-17, voitures miniatures de set_mincity, 15 cm : arrondies au mm, le pneu (y 0,03175) et le flanc de la
    carrosserie (0,0316, roue peinte sur la texture) tombaient tous deux a 0,032 ; la roue peinte passait devant le pneu)."""
    import math
    pts = [np.asarray(a, dtype=np.float64).reshape(-1, 3) for a in arrays if len(a)]
    if not pts:
        return 3
    allp = np.concatenate(pts)
    size = float((allp.max(0) - allp.min(0)).max())
    return 3 if size <= 0 else min(5, max(3, math.ceil(-math.log10(size / 10000))))


def coplanar_ranks(batches):
    """Rang de chaque lot parmi les lots plus anciens qui ont des triangles horizontaux a la meme hauteur que les siens, avec
    des emprises qui se recouvrent (0 = aucun). Trottoirs et route de set_mincity (lots 5, 20, 21, 22 : triangles a z
    0,164752 exactement ; le lot 5 monte aussi jusqu'a 0,98 m) : le jeu les dessine dans l'ordre du fichier (ZFUNC
    LESSEQUAL) ; dans la vue, deux triangles differents du meme plan ne donnent pas exactement la meme profondeur et les
    textures se melaient en rayures. La vue avance chaque rang d'un cran (vue3d.html drawModel)."""
    levels, ranks = [], []
    for b in batches:
        p = b["positions"].astype(np.float64)
        tri = b["indices"].reshape(-1, 3) if len(b["indices"]) >= 3 else np.zeros((0, 3), dtype=int)
        mine = {}
        if len(tri):
            z = p[tri][:, :, 2]
            flat = (z.max(1) - z.min(1)) < 1e-5
            for t in tri[flat]:
                key = round(float(p[t[0], 2]), 4)
                lo, hi = p[t, :2].min(0), p[t, :2].max(0)
                old = mine.get(key)
                mine[key] = (np.minimum(lo, old[0]), np.maximum(hi, old[1])) if old else (lo, hi)
        rank = sum(1 for other in levels if any(key in other and (lo < other[key][1]).all() and (other[key][0] < hi).all()
                                                  for key, (lo, hi) in mine.items()))
        levels.append(mine)
        ranks.append(rank)
    return ranks


def land_batches(d, batches):
    """Lots du noeud de sol d'un decor (noeud "_land_" des fichiers) : MoviesSE.exe FUN_009deb10, si le 1er noeud a le bit
    0x4 de son 4e octet (-> noeud +0x28 bit 8), marque le modele (+0xe4 |= 0x1000) et passe ses lots (nombre = 1er octet du
    noeud) a FUN_00a6c130 ; FUN_0097e5e0 dessine ce noeud a part, avant le reste. Renvoie les numeros de ces lots."""
    if not batches or batches[0]["at"] < 4:
        return set()
    head = d[batches[0]["at"] - 4:batches[0]["at"]]
    return set(range(min(head[0], len(batches)))) if head[3] & 0x4 else set()


def hide_fields(d, batches, nodes=None):
    """Visibilite de chaque lot selon un masque de 16 bits (MoviesSE.exe : FUN_009deb10 lit, si le bit 0x10 du 4e octet
    du noeud est pose, deux u16 apres sa matrice ; FUN_00a46a70 decide) : (montre_si, cache_si). montre_si N : visible
    seulement si le bit N est pose (rotor flou rotor_main_hideon_1_ca_) ; cache_si N : cache quand il l'est (chaises
    _hideoff_N_sa_ du bar, rotor a l'arret). Le masque est pose par les commandes hide_N / prophide_N des scenes. Les lots
    sans matrice propre restent sur le noeud precedent. nodes (numero de noeud de chaque lot, acteurs.set_nodes) : deux
    noeuds voisins de meme matrice (identite des deux portiques de set_blue_screen, le petit est _hideon_1) restent
    distincts."""
    out, last, previous, node = [], (0, 0), None, None
    for i, b in enumerate(batches):
        values = struct.unpack_from("<12f", d, b["at"])
        real = all(v == v for v in values) and abs(sum(v * v for v in values[:3]) - 1) < 0.02 and abs(sum(v * v for v in values[3:6]) - 1) < 0.02
        here = nodes[i] if nodes is not None and i < len(nodes) else None
        changed = here is not None and here != node
        if here is not None:
            node = here
        if real and (values != previous or changed):
            on = off = 0
            if b["at"] >= 4 and d[b["at"] - 1] & 0x10 and b["at"] + 52 <= len(d):
                on, off = struct.unpack_from("<2H", d, b["at"] + 48)
            last, previous = (on if on <= 16 else 0, off if off <= 16 else 0), values
        out.append(last)
    return out


def light_fields(b):
    """Normales (3 u16 apres la position) et, s'il y en a, texture d'eclairage pour la vue 3D."""
    normals = (b["raw"][:, 3:6].astype(np.int32) & 0xFFFF) / 65535.0 * 2 - 1
    out = {"normales": normals.ravel().round(3).tolist(), **b["rendu"]}
    if b.get("lightmap"):
        out["lightmap"] = b["lightmap"]
        out["uv2"] = b["uv2"].ravel().round(4).tolist()
    return out


def load(name, entries=None):
    return batches(read(name, entries or pak_entries()))


if __name__ == "__main__":
    found = load(sys.argv[1])
    print("noeuds", len(found), "triangles", sum(len(b["indices"]) // 3 for b in found), "sommets", sum(len(b["raw"]) for b in found))
    for b in found[:10]:
        print(hex(b["at"]), b["material"], b["kind"], len(b["raw"]), [round(float(v), 2) for v in b["positions"].min(0)], [round(float(v), 2) for v in b["positions"].max(0)], "uv", [round(float(v), 2) for v in b["uvs"].min(0)], [round(float(v), 2) for v in b["uvs"].max(0)], [round(v, 2) for v in b["uvmap"]])
    if len(sys.argv) > 2:
        from PIL import Image, ImageDraw
        eye, target, fov = np.array([-16, -6, 6.0]), np.array([-8, 2, 1.0]), 0.9
        f = target - eye
        f /= np.linalg.norm(f)
        r = np.cross(f, [0, 0, 1])
        r /= np.linalg.norm(r)
        u = np.cross(r, f)
        W, H = 1000, 562
        image = Image.new("RGB", (W, H), "white")
        draw = ImageDraw.Draw(image)
        k = (H / 2) / np.tan(fov / 2)
        for b in found:
            p = b["positions"] - eye
            x, y, z = p @ r, p @ u, p @ f
            for t in b["indices"].reshape(-1, 3):
                if (z[t] > 0.3).all():
                    pts = [(W / 2 + x[i] / z[i] * k, H / 2 - y[i] / z[i] * k) for i in t]
                    if all(abs(a) < 4000 and abs(c) < 4000 for a, c in pts):
                        draw.line(pts + [pts[0]], fill=(90, 90, 90))
        image.save(sys.argv[2])
