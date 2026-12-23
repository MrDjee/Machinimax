"""Escaliers des decors, pour vue3d.emprunter_escaliers (regle propre au logiciel, demande de l'utilisateur le 2026-11-18).

Les animations d'escalier du jeu (walk_stairs_up / walk_stairs_down et leurs entrees / sorties) sont faites pour des marches
de 20 cm de haut et 25 cm de profondeur. Ce module trouve, dans le sol de marche de chaque decor (msh.walk_floor), les volees
droites de ce gabarit et les ecrit dans escaliers.json, lu par vue3d.py :

    python escaliers.py            tous les decors du catalogue
    python escaliers.py set_bar    un decor (les autres entrees du fichier sont gardees)

Methode : sol de marche rasterise a 5 cm, zones en terrasses (pente moyenne 0,45 a 1,3, paliers plats et sauts nets) ; pour
chaque zone, axe de montee (plan ajuste), redresse pour que les contremarches lui soient perpendiculaires ; profil du sol le
long de l'axe (pas de 1 cm) : contremarches = sauts de 15 a 25 cm ; volee = suite de 3 contremarches ou plus espacees de
20 a 30 cm (un palier, un ecart ou une hauteur hors gabarit coupe la volee) ; largeur = cotes ou le profil garde les memes
contremarches. Noeud d'entree de la montee : 52 cm avant la 1re contremarche, comme le figurant du jeu dans l'escalier du
Saloon (sous-scene 032_x_u_stairs_1 : entree (4,663 ; 1,529), 1re contremarche a 0,52 m) ; entree de la descente : 10,5 cm
apres la derniere (meme escalier, verifie en image). Choix du logiciel, pas lus dans le jeu.
"""
import json, math, os, sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
FICHIER = os.path.join(HERE, "escaliers.json")
RESOLUTION = 0.05
HAUTEUR = (0.17, 0.23)      # hauteur d'une marche
GIRON = (0.20, 0.30)        # ecart entre deux contremarches
AVANT_MONTEE = 0.52         # noeud d'entree de la montee -> 1re contremarche
APRES_DESCENTE = 0.105      # derniere contremarche -> noeud d'entree de la descente


def _raster(floor):
    tris, n, plane = floor
    lo = tris[:, :, :2].reshape(-1, 2).min(0)
    hi = tris[:, :, :2].reshape(-1, 2).max(0)
    W, H = int((hi[0] - lo[0]) / RESOLUTION) + 2, int((hi[1] - lo[1]) / RESOLUTION) + 2
    Z = np.full((H, W), np.nan)
    for t in range(len(tris)):
        if abs(n[t, 2]) < 0.3:
            continue
        a, b, c = tris[t]
        x0, y0 = np.minimum(np.minimum(a, b), c)[:2]
        x1, y1 = np.maximum(np.maximum(a, b), c)[:2]
        i0, i1 = int((x0 - lo[0]) / RESOLUTION), int((x1 - lo[0]) / RESOLUTION) + 1
        j0, j1 = int((y0 - lo[1]) / RESOLUTION), int((y1 - lo[1]) / RESOLUTION) + 1
        if (i1 - i0) * (j1 - j0) > 4e6:
            continue
        X, Y = np.meshgrid(lo[0] + (np.arange(i0, i1 + 1) + 0.5) * RESOLUTION, lo[1] + (np.arange(j0, j1 + 1) + 0.5) * RESOLUTION)
        d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(d) < 1e-12:
            continue
        l1 = ((b[1] - c[1]) * (X - c[0]) + (c[0] - b[0]) * (Y - c[1])) / d
        l2 = ((c[1] - a[1]) * (X - c[0]) + (a[0] - c[0]) * (Y - c[1])) / d
        inside = (l1 >= -1e-6) & (l2 >= -1e-6) & (1 - l1 - l2 >= -1e-6)
        if not inside.any():
            continue
        zz = -(n[t, 0] * X + n[t, 1] * Y + plane[t]) / n[t, 2]
        sub = Z[j0:j1 + 1, i0:i1 + 1]
        put = inside & (np.isnan(sub) | (zz > sub))
        sub[put] = zz[put]
    return Z, lo


def _zones(floor):
    """Zones en terrasses du sol : (centre, axe de montee) de chacune."""
    from scipy import ndimage
    Z, lo = _raster(floor)
    valid = ~np.isnan(Z)
    k = int(0.5 / RESOLUTION)
    smooth = ndimage.uniform_filter(np.where(valid, Z, 0), k) / np.maximum(ndimage.uniform_filter(valid.astype(float), k), 1e-6)
    gy, gx = np.gradient(smooth, RESOLUTION)
    slope = np.hypot(gx, gy)
    ry, rx = np.gradient(np.nan_to_num(Z, nan=-99), RESOLUTION)
    raw = np.hypot(rx, ry)
    flat = ndimage.uniform_filter((raw < 0.05).astype(float), k)
    jump = ndimage.maximum_filter(((raw > 1.2) & (raw < 6)).astype(float), k)
    zone = valid & (slope > 0.45) & (slope < 1.3) & (flat > 0.4) & (jump > 0)
    labels, count = ndimage.label(ndimage.binary_closing(zone, iterations=2))
    found = []
    for L in range(1, count + 1):
        cells = np.argwhere(labels == L)
        if len(cells) * RESOLUTION ** 2 < 0.3:
            continue
        xs, ys = lo[0] + (cells[:, 1] + 0.5) * RESOLUTION, lo[1] + (cells[:, 0] + 0.5) * RESOLUTION
        zs = Z[cells[:, 0], cells[:, 1]]
        ok = ~np.isnan(zs)
        (a, b, _), *_ = np.linalg.lstsq(np.c_[xs[ok], ys[ok], np.ones(ok.sum())], zs[ok], rcond=None)
        if math.hypot(a, b) < 0.3:
            continue
        # Axe de montee : direction moyenne de la pente brute sur les cellules de contremarche (perpendiculaire aux
        # contremarches), orientee vers le haut du plan ajuste. Plus sur que le plan seul (Saloon : 2,24 au lieu de 2,275).
        gxs, gys = rx[cells[:, 0], cells[:, 1]], ry[cells[:, 0], cells[:, 1]]
        riser = (np.hypot(gxs, gys) > 1.2) & (np.hypot(gxs, gys) < 6)
        cap = math.atan2(b, a)
        if riser.sum() >= 5:
            ang = np.arctan2(gys[riser], gxs[riser])
            mean = math.atan2(np.sin(2 * ang).mean(), np.cos(2 * ang).mean()) / 2
            cap = mean if math.cos(mean - cap) > 0 else mean + math.pi
        found.append((np.array([xs.mean(), ys.mean()]), cap, float(np.ptp(xs) + np.ptp(ys))))
    return found


def _profile(floor, origin, u, d0, d1, lateral=0.0):
    import msh
    n = np.array([-u[1], u[0]])
    ds = np.arange(d0, d1, 0.01)
    return ds, np.array([msh.floor_at(floor, *(origin + u * d + n * lateral)) for d in ds])


def _risers(ds, zs):
    """Contremarches (position, hauteur) d'un profil : sauts de 15 a 25 cm en au plus 3 cm."""
    out, i = [], 0
    while i < len(zs) - 3:
        dz = zs[i + 3] - zs[i]
        if 0.15 <= dz <= 0.25 and zs[i + 1] - zs[i] < 0.26:
            j = i + np.argmax(np.diff(zs[i:i + 4]))
            out.append((float(ds[j] + 0.005), float(dz)))
            i += 4
        else:
            i += 1
    return out


def _flights(risers):
    runs, cur = [], []
    for r in risers:
        if cur and not (GIRON[0] <= r[0] - cur[-1][0] <= GIRON[1] and HAUTEUR[0] <= r[1] <= HAUTEUR[1]):
            runs.append(cur)
            cur = []
        if HAUTEUR[0] <= r[1] <= HAUTEUR[1]:
            cur.append(r)
    runs.append(cur)
    return [r for r in runs if len(r) >= 3]


def detect(mesh, entries):
    """Volees du gabarit dans le sol de marche du decor : liste de dicts (voir le fichier)."""
    import acteurs, msh
    floor = acteurs.walk_floor(mesh, entries)
    if floor is None:
        return []
    out = []
    for centre, cap, size in _zones(floor):
        u = np.array([math.cos(cap), math.sin(cap)])
        reach = max(3.0, size)
        # Axe redresse : 1re contremarche cherchee a 30 cm de chaque cote ; rotation qui les aligne, si elle reste petite
        # (sur un escalier etroit, les profils de cote peuvent attraper une autre marche : Ruelle, 24 degres faux).
        for _ in range(2):
            firsts = []
            for lat in (-0.3, 0.3):
                ds, zs = _profile(floor, centre, u, -reach, reach, lat)
                fl = _flights(_risers(ds, zs))
                firsts.append(fl[0][0][0] if fl else None)
            if None in firsts:
                break
            turn = math.atan2(firsts[1] - firsts[0], 0.6)
            if abs(turn) > 0.08:
                break
            cap -= turn
            u = np.array([math.cos(cap), math.sin(cap)])
        n = np.array([-u[1], u[0]])
        ds, zs = _profile(floor, centre, u, -reach, reach)
        for flight in _flights(_risers(ds, zs)):
            first, last = flight[0][0], flight[-1][0]
            mid = (first + last) / 2
            # Largeur : cotes ou la 1re et la derniere contremarche sont au meme endroit (a 6 cm pres).
            def same(lat):
                d2, z2 = _profile(floor, centre, u, first - 0.4, last + 0.4, lat)
                r2 = [r for f in _flights(_risers(d2, z2)) for r in f]
                return bool(r2) and abs(r2[0][0] - first) < 0.06 and abs(r2[-1][0] - last) < 0.06 and len(r2) == len(flight)
            lats = [lat for lat in np.arange(-3.0, 3.01, 0.1) if same(lat)]
            if not lats:
                continue
            # Plage continue autour de l'axe (0 compris).
            lo_l = hi_l = min(lats, key=abs)
            while round(lo_l - 0.1, 3) in [round(x, 3) for x in lats]:
                lo_l -= 0.1
            while round(hi_l + 0.1, 3) in [round(x, 3) for x in lats]:
                hi_l += 0.1
            axis = centre + n * (lo_l + hi_l) / 2
            bottom = axis + u * (first - AVANT_MONTEE)
            out.append({"bas": [round(float(bottom[0]), 3), round(float(bottom[1]), 3)], "cap": round(cap, 4), "marches": len(flight),
                        "z_bas": round(float(msh.floor_at(floor, *(axis + u * (first - 0.1)))), 3),
                        "z_haut": round(float(msh.floor_at(floor, *(axis + u * (last + 0.1)))), 3),
                        "largeur": round(float(hi_l - lo_l + 0.1), 2),
                        "haut_descente": round(float(last - first + AVANT_MONTEE + APRES_DESCENTE), 4),
                        "giron": round(float((last - first) / (len(flight) - 1)), 3)})
    # Doublons (zone d'ensemble et zones de chaque volee, Cave : 16 marches et 8 marches sur le meme axe) : volees de meme axe
    # (15 degres) qui se recouvrent le long de l'axe et dans la largeur ; la plus longue est gardee.
    def span(s):
        u = np.array([math.cos(s["cap"]), math.sin(s["cap"])])
        a = np.array(s["bas"]) + u * AVANT_MONTEE
        return a, a + u * s["giron"] * (s["marches"] - 1), u
    def overlap(s, t):
        if abs(math.remainder(s["cap"] - t["cap"], 2 * math.pi)) > 0.26:
            return False
        a, b, u = span(s)
        n = np.array([-u[1], u[0]])
        c, d, _ = span(t)
        if abs((c - a) @ n) > (s["largeur"] + t["largeur"]) / 2:
            return False
        lo, hi = sorted(((c - a) @ u, (d - a) @ u))
        return hi > -0.1 and lo < (b - a) @ u + 0.1
    unique = []
    for s in sorted(out, key=lambda s: (-s["marches"], -s["largeur"])):
        if not any(overlap(s, t) for t in unique):
            unique.append(s)
    return unique


# Escaliers releves dans le jeu lui-meme (prioritaires sur la detection, a 50 cm pres) : decor -> volees. Saloon : place du
# figurant de 032_x_u_stairs_1 (axe 5 degres de biais par rapport aux contremarches, detection : 2,275 rad), validee dans
# stairs_walk par l'utilisateur.
REFERENCES = {"set_saloon": [{"bas": [4.663, 1.529], "cap": 2.187, "marches": 9, "z_bas": 0.2, "z_haut": 2.0, "largeur": 1.4,
                              "haut_descente": 2.6247, "giron": 0.25, "jeu": "032_x_u_stairs_1"}]}


def main(args):
    sys.path.insert(0, HERE)
    import creer, msh
    entries = msh.pak_entries()
    decors = {k: d["mesh"] for k, d in creer.CATALOGUE["decors"].items()}
    wanted = args or sorted(decors)
    try:
        with open(FICHIER, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    for key in wanted:
        if key not in decors:
            continue
        try:
            found = detect(decors[key], entries)
        except (KeyError, ValueError, IndexError) as error:
            print(key, "erreur", error)
            continue
        for ref in REFERENCES.get(key, []):
            found = [ref] + [s for s in found if math.dist(s["bas"], ref["bas"]) > 0.5]
        if found:
            data[key] = found
        else:
            data.pop(key, None)
        print(key, len(found), [(s["marches"], s["bas"], s["cap"], s["largeur"]) for s in found], flush=True)
    with open(FICHIER, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(data.items())), f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(sys.argv[1:])
