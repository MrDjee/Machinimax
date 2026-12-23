"""Meteo des scenes (menu Meteo du createur de films), telle que MoviesSE.exe la commande.

Menu : weather.ini (nom de l'effet et drapeaux). Le plan garde le nom (fin de scene du .trl +0x20, 32 octets) et les
drapeaux (+0x40). A la lecture (FUN_004ee510 -> FUN_009fe970 -> FUN_009fdde0) :
- l'effet <nom>.mfx est pose sur une grille de cases de 4 m couvrant le decor, sauf sous les toits (zone()) ;
- drapeaux & 3 : 1 pluie (pluie fine CRain si & 4), 2 brouillard du decor (brouillard()), 3 vent ;
- drapeaux & 0x10 (orage) : RPH_water_gutter le long des gouttieres et eclairs ;
- drapeaux & 8 : son d'ambiance (ignore : la vue ne joue pas de son).
"""
import math, os, re, struct, sys
from collections import Counter

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import acteurs, msh

CACHE = {}


def menu(entries, texts):
    """Entrees du menu (weather.ini) : cle (rubrique/choix), nom de l'effet, drapeaux, texte du jeu, type de la rubrique
    (1 pluie, 2 brouillard, 3 vent ; 0 clair) pour le grisage par decor (FUN_009de800)."""
    if "menu" not in CACHE:
        text = msh.read("weather.ini", entries).decode("latin1")
        out, section = [], None
        for line in text.splitlines():
            m = re.fullmatch(r"\s*\[([^\]]+)\]\s*", line)
            if m:
                section = {"cle": m.group(1)} if "/" in m.group(1) else None
                if section:
                    out.append(section)
                continue
            m = re.fullmatch(r"\s*(\w+)\s*=\s*(.*?)\s*", line)
            if m and section is not None:
                section[m.group(1)] = m.group(2)
        CACHE["menu"] = [{"cle": s["cle"], "nom": s.get("name", ""), "drapeaux": int(s.get("flag", 0)),
                          "texte_cle": s.get("key", ""), "type": {"rain": 1, "fog": 2, "wind": 3}.get(s["cle"].split("/")[0], 0)}
                         for s in out]
    # Textes : cle du .ini, ou la meme avec le prefixe ADDON1_ (choix ajoutes par Stunts & Effects).
    return [{**s, "texte": texts.get(s["texte_cle"].upper()) or texts.get("ADDON1_" + s["texte_cle"].upper()) or s["nom"]}
            for s in CACHE["menu"]]


def tags(mesh, entries):
    """Etiquettes texte du .inf du decor (bloc 13) : [weather: ...], [no rain], [no fog]..."""
    name = mesh[:-4] + ".inf"
    if name not in entries:
        return ""
    for kind, block in inf_blocks(msh.read(name, entries)):
        if kind == 13:
            # +0xc longueur, +0x14 le texte (FUN_00a727a0).
            size = struct.unpack_from("<I", block, 0xC)[0]
            return block[0x14:0x14 + size].split(b"\0")[0].decode("latin1").lower()
    return ""


def inf_blocks(d):
    """Blocs du .inf (FUN_00a72d60) : u32 1, nombre, puis {type, taille, ...}."""
    out, (_, count), p = [], struct.unpack_from("<II", d, 0), 8
    for _ in range(count):
        kind, size = struct.unpack_from("<II", d, p)
        out.append((kind, d[p:p + size]))
        p += size
    return out


def allowed(kind, mesh, entries):
    """Choix permis dans ce decor (FUN_009de800) : etiquette [weather: ...] absente : pluie sauf [no rain], brouillard sauf
    [no fog], pas de vent ; presente : "all" permet tout, sinon pluie si "rain", brouillard si "fog", vent si "wind"."""
    if kind == 0:
        return True
    t = tags(mesh, entries)
    m = re.search(r"\[weather:([^\]]*)\]", t)
    if not m:
        return (kind == 1 and "[no rain]" not in t) or (kind == 2 and "[no fog]" not in t)
    words = m.group(1)
    return "all" in words or {1: "rain", 2: "fog", 3: "wind"}[kind] in words


def zone(mesh, entries):
    """Zone de la meteo du decor (maillage +0x80, construite au chargement, FUN_009deb10 a 0x9e0cdf).
    Boite du decor = min/max de tous ses sommets (FUN_009dd0d0) ; FUN_009f71f0 : origine = centre - (demi - 2), taille =
    2 x (demi - 2). Cases de 4 m, centres origine + 2 + 4 i. wea_<decor>.msh (le nom du decor, 3 premieres lettres
    remplacees par "wea") : seul son bloc sol est lu ; triangles |nz| > 0,087 (toits) agrandis x 1,3 autour de leur centre,
    en unites de case : cases bloquees ; triangles murs : gouttieres (FUN_009ff7e0)."""
    key = ("zone", mesh)
    if key in CACHE:
        return CACHE[key]
    pos = np.concatenate([b["positions"] for b in msh.load(mesh, entries)])
    lo, hi = pos.min(0), pos.max(0)
    centre, half = (lo + hi) / 2, (hi - lo) / 2
    origin, size = centre[:2] - (half[:2] - 2), 2 * (half[:2] - 2)
    nx, ny = max(0, int(size[0] * 0.25)), max(0, int(size[1] * 0.25))
    blocked = np.zeros((nx, ny), bool)
    gutters = []
    wea = "wea" + mesh[3:]
    if wea in entries:
        tris = sol_wea(msh.read(wea, entries))
        n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
        length = np.linalg.norm(n, axis=1)
        nz = np.abs(n[:, 2]) / np.where(length > 0, length, 1)
        ii, jj = np.meshgrid(np.arange(nx), np.arange(ny), indexing="ij")
        for tri in tris[(nz > 0.087) & (length > 0)]:
            p = (tri[:, :2] - (origin + 2)) * 0.25
            g = p.mean(0)
            p = (p - g) * 1.3 + g
            side = [(p[k][0] - ii) * (p[(k + 1) % 3][1] - jj) - (p[k][1] - jj) * (p[(k + 1) % 3][0] - ii) for k in range(3)]
            blocked |= ((side[0] >= 0) & (side[1] >= 0) & (side[2] >= 0)) | ((side[0] <= 0) & (side[1] <= 0) & (side[2] <= 0))
        gutters = gouttieres(tris, nz, length)
    CACHE[key] = {"origine": origin, "taille": size, "nx": nx, "ny": ny, "bloque": blocked, "gouttieres": gutters, "boite": (centre, half)}
    return CACHE[key]


def sol_wea(d):
    """Bloc sol d'un wea_*.msh (meme format que msh.walk_floor) : triangles (n, 3, 3), sommets dans l'ordre du fichier."""
    _, count, materials, _ = struct.unpack_from("<4I", d)
    q = msh.header_size(d) + count * 32 + materials * 24
    if d[0x13]:
        nv, _, nt, _ = struct.unpack_from("<4H", d, q)
        q = (q + 8 + nv * 12 + nt * 6 + 3) & ~3
    nv, _, nt, _ = struct.unpack_from("<4H", d, q)
    v = np.frombuffer(d, "<f4", nv * 3, q + 8).reshape(-1, 3).astype(np.float64)
    ix = np.frombuffer(d, "<u2", nt * 3, q + 8 + nv * 12).reshape(-1, 3)
    return v[np.sort(ix, axis=1)]


def gouttieres(tris, nz, length):
    """Gouttieres (FUN_009ff7e0) : triangles murs (|nz| <= 0,087), aretes (min, max) avec le sommet oppose ; une arete
    partagee par deux murs disparait (FUN_009ff5c0 la retire du groupe). Arete (a, b) gardee si z(a) > z(oppose) et si
    |dz| de (a - b) normalise < 0,577 (bord du haut) ; puis aretes enchainees bout a bout (ajout en tete ou en queue)."""
    walls = [t for t, k, L in zip(tris, nz, length) if L > 0 and k <= 0.087]
    pt = lambda p: tuple(np.round(p, 5))
    use = Counter()
    edges = []
    for t in walls:
        for a, b, c in ((t[0], t[1], t[2]), (t[1], t[2], t[0]), (t[0], t[2], t[1])):
            use[frozenset((pt(a), pt(b)))] += 1
            edges.append((a, b, c))
    kept, seen = [], set()
    for a, b, c in edges:
        key = frozenset((pt(a), pt(b)))
        if use[key] > 1 or key in seen:
            continue
        d = a - b
        L = np.linalg.norm(d)
        if a[2] > c[2] and L > 0 and abs(d[2] / L) < 0.577:
            seen.add(key)
            kept.append((pt(a), pt(b)))
    chains = []
    while kept:
        a, b = kept.pop(0)
        chain = [a, b]
        grown = True
        while grown:
            grown = False
            for i, (p, q) in enumerate(kept):
                if p == chain[-1] or q == chain[-1]:
                    chain.append(q if p == chain[-1] else p)
                elif p == chain[0] or q == chain[0]:
                    chain.insert(0, q if p == chain[0] else p)
                else:
                    continue
                kept.pop(i)
                grown = True
                break
        chains.append([list(map(float, p)) for p in chain])
    return chains


def ground(mesh, entries, x, y):
    """Hauteur du sol du jeu (FUN_0097f880 : sol de marche du decor)."""
    try:
        return msh.floor_at(acteurs.walk_floor(mesh, entries), x, y)
    except (KeyError, ValueError, IndexError, struct.error):
        return 0.0


def brouillard(mesh, entries):
    """Brouillard du decor (FUN_00a4b420, dessin FUN_00a4b6d0 / FUN_00996020) : points du bloc 10 du .inf (nombre +0x10,
    bornes x0 y0 x1 y1 +0x14, positions +0x30, puis demi-tailles). Bouffees face camera de fx_smoky.dds (atlas 8 x 8, images
    0 a 15 : depart au hasard, +1 toutes les 110 ms), alpha 64 +- 20, blanc ; multipliees par fog<decor sans "set">.dds
    projetee vue de dessus entre les bornes (u = (x - x0) / (x1 - x0), v = 1 - (y - y0) / (y1 - y0))."""
    name = mesh[:-4] + ".inf"
    texture = "fog" + mesh[3:-4] + ".dds"
    if name not in entries or texture not in entries:
        return None
    for kind, d in inf_blocks(msh.read(name, entries)):
        if kind != 10:
            continue
        count = struct.unpack_from("<I", d, 0x10)[0]
        bounds = struct.unpack_from("<4f", d, 0x14)
        p = np.frombuffer(d, "<f4", count * 3, 0x30).reshape(-1, 3)
        s = np.frombuffer(d, "<f4", count, 0x30 + count * 12)
        rng = np.random.default_rng(count)
        frames = rng.integers(0, 16, count)
        alpha = np.clip(64 + rng.integers(-20, 21, count), 0, 255) / 255
        points = [[*map(lambda v: round(float(v), 3), p[i]), round(float(s[i]), 3), int(frames[i]), round(float(alpha[i]), 3)] for i in range(count)]
        return {"texture": texture, "bornes": [round(float(b), 3) for b in bounds], "points": points}
    return None


def pluie_fine(mesh, entries, z):
    """Pluie fine (MV::CRain, FUN_00a57c10 / FUN_00a578d0). Gouttes : cases libres x 16 x 4,096 (sans zone : demi-x x demi-y
    x 4,096), de 100 a 2048 ; case libre au hasard, +-2 m autour de son centre, z 0 (repere du decor). Trait : ligne de la
    goutte a goutte + (5, 5, 30) m. Eclaboussures (250) : case libre au hasard, sol + 0,05 m."""
    free = [(i, j) for i in range(z["nx"]) for j in range(z["ny"]) if not z["bloque"][i, j]]
    count = int(len(free) * 16 * 4.096) if free else int(z["boite"][1][0] * z["boite"][1][1] * 4.096)
    count = max(100, min(2048, count))
    rng = np.random.default_rng(count)
    def point():
        if free:
            i, j = free[rng.integers(len(free))]
            cx, cy = z["origine"][0] + 2 + 4 * i, z["origine"][1] + 2 + 4 * j
            return cx + rng.uniform(-2, 2), cy + rng.uniform(-2, 2)
        c, h = z["boite"]
        return c[0] + rng.uniform(-h[0], h[0]), c[1] + rng.uniform(-h[1], h[1])
    drops = [[round(float(v), 3) for v in point()] for _ in range(count)]
    # Places des eclaboussures (une nouvelle a chaque fin de vie, 500 ms) : la vue en tire parmi celles-ci.
    spots = []
    for _ in range(1024):
        x, y = point()
        spots.append([round(float(x), 3), round(float(y), 3), round(ground(mesh, entries, x, y) + 0.05, 3)])
    return {"gouttes": drops, "places": spots}


def scene(mesh, choice, entries, texts):
    """Ce que la vue dessine pour la meteo choisie (nom de l'effet du menu) dans ce decor."""
    items = {s["nom"].lower(): s for s in menu(entries, texts)}
    # Rubriques du menu : textes du jeu (MM_WEATHER_RAIN "Pluie"... ; le vent vient de Stunts & Effects).
    heading = lambda r: texts.get("MM_WEATHER_" + r.upper()) or texts.get("ADDON1_MM_WEATHER_" + r.upper()) or r
    out = {"choix": choice or "clear", "options": [{"nom": s["nom"], "texte": s["texte"], "rubrique": heading(s["cle"].split("/")[0]),
                                                   "permis": allowed(s["type"], mesh, entries)} for s in menu(entries, texts)],
           "effets": [], "brouillard": None, "pluie": None, "eclairs": False}
    item = items.get((choice or "clear").lower())
    if not item or not item["drapeaux"]:
        return out
    flags, name = item["drapeaux"], item["nom"].lower()
    z = zone(mesh, entries)
    identity = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    # Le jeu cree la meteo en preparant le plan (FUN_004ee510), avant la lecture : dans ses exports la pluie d'orage est deja
    # pleine a 0,5 s (elle tombe de 10 m en ~0,6 s) et les feuilles du vent sont encore peu nombreuses a 0,1 s, donc une avance
    # courte. Avance retenue : 1 s (supposee, duree reelle non lue).
    start = -1.0
    if name + ".mfx" in entries:
        # Effet de la meteo au centre de chaque case libre, au sol (FUN_009fdde0 -> FUN_0097f880), sans rotation.
        for i in range(z["nx"]):
            for j in range(z["ny"]):
                if z["bloque"][i, j]:
                    continue
                x, y = z["origine"][0] + 2 + 4 * i, z["origine"][1] + 2 + 4 * j
                h = ground(mesh, entries, x, y)
                out["effets"].append({"debut": start, "nom": name, "angle": math.pi / 2, "matrice": identity,
                                      "position": [round(float(x), 3), round(float(y), 3), round(h, 3)], "sol": round(h, 3)})
        if flags & 0x10 and "rph_water_gutter.mfx" in entries:
            # Gouttieres : un effet tous les 2 m, le 1er a 1 m ; l'espacement continue d'un segment au suivant.
            rest = -1.0
            for chain in z["gouttieres"]:
                for a, b in zip(chain, chain[1:]):
                    a, b = np.array(a), np.array(b)
                    d = b - a
                    L = float(np.linalg.norm(d))
                    if L == 0:
                        continue
                    d /= L
                    up = np.array([-d[0] * d[2], -d[1] * d[2], 1 - d[2] * d[2]])
                    up /= np.linalg.norm(up)
                    side = np.cross(-d, up)
                    side /= np.linalg.norm(side)
                    p = a - d * rest
                    rest += L
                    while rest > 0:
                        out["effets"].append({"debut": start, "nom": "rph_water_gutter", "angle": math.pi / 2,
                                              "matrice": [d.round(4).tolist(), side.round(4).tolist(), up.round(4).tolist()],
                                              "position": p.round(3).tolist(), "sol": round(ground(mesh, entries, p[0], p[1]), 3)})
                        rest -= 2
                        p = p + 2 * d
    if flags & 3 == 2:
        out["brouillard"] = brouillard(mesh, entries)
    if flags & 3 == 1 and flags & 4:
        out["pluie"] = pluie_fine(mesh, entries, z)
    # Eclairs (FUN_009f7270) : orage, et seulement si l'objet du plan a +0x52 & 1 quand la meteo est creee (FUN_009fdde0) ;
    # ce bit n'est pose que pendant une passe de rendu (FUN_00978930 -> FUN_00976050(1), remis ensuite). L'export du jeu
    # "Mon film orage" (24,7 s, decor bleu) n'a aucun eclair : la vue n'en montre pas (drawLightning garde la regle).
    out["eclairs"] = False
    return out
