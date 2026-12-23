"""Catalogue des animations de personnages du jeu pour le Scene Creator (scenes_creees.py), calcule une fois et garde dans
catalogue_animations.json (comme portes_decor.json).

    python catalogue_animations.py       recalcule le fichier (4 processus, environ 1 min 30)

Une fiche par animation a squelette de personnage (30 os) ou d'animal (ESPECES), et par animation propre d'un vehicule (sans aucun
squelette) ; ni visages fe_*, ni autres objets seuls :
    n   nombre de personnages (emplacements)
    g   gestes a plusieurs (n > 1) : emplacements a pourvoir par des personnages ; [0] : un seul suffit (les autres emplacements
        sont des variantes de la meme demarche, ou un bebe, que son objet joue) ; absent : injouable sans rideau, corde...
    a   {emplacement: espece} : emplacements de g tenus par un animal (etape 7)
    e   espece de celui qui la joue seul : chien, cheval, vache, vehicule (absent : un personnage)
    h   vehicule qu'elle anime : [carrosserie, assis dedans au debut, assis dedans a la fin, 1 si la carrosserie avance]
    d   duree en secondes ((images - 1) x 0,1 s : la derniere pose tombe a cet instant, acteurs.cadence)
    b   1 si elle peut tourner en boucle : le jeu la joue en boucle (noeud de type 1 de duree -1, ou allure d'un trajet), ou sa
        derniere pose est la premiere, sur place (ecart moyen < 4 degres : seuil CHOISI, pas une regle du jeu ; un demi-tour
        ou un pas de cote revient a la meme pose mais ne se repete pas)
    m   1 si le jeu s'en sert comme allure (noeud de type 2)
    v   deplacement [avant, cote, rotation en degres] sur toute l'animation (absent s'il est nul)
    o   morceaux d'objet qu'elle anime (*_ca_, *_sa_), sans leur suffixe
    u   nombre de noeuds du jeu qui la jouent
    s   suites du jeu (rangs dans la liste du fichier) : animations qui viennent juste apres dans les .flm, la plus frequente d'abord (12 au plus)
    p   suites proches : animations d'un seul personnage dont la 1re pose ressemble le plus a la derniere de celle-ci (12)
Seuils des raccords (champ "raccord" du fichier) : ecart de pose des enchainements du jeu (9e decile, et le double).
Champ "modeles" du fichier : objets du jeu de chaque espece, vehicules compris (modeles techniques et doublons de travail exceptes).
"""
import collections, json, math, multiprocessing, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
FICHIER = os.path.join(HERE, "catalogue_animations.json")
PROCESSUS = 4
# Animaux du jeu, par nombre d'os de leur squelette (acteurs.animal_skeleton).
ESPECES = {52: "chien", 59: "cheval", 51: "vache"}
# Carrosserie (noeud qui porte la place de l'objet, acteurs.placed_node) : modele qui sert a la mesurer.
COQUES = {"carbody": "p_car_1950_std.msh", "vanbody": "p_van_delivery.msh", "heli_body": "p_heli_tran.msh", "stagecoach": "p_stagecoach.msh"}


def quats(angles):
    """Quaternions des angles (x, y, z) d'une image, ordre Rz * Ry * Rx (acteurs.euler)."""
    import numpy as np
    a = np.asarray(angles, dtype=np.float64) / 2
    cx, sx, cy, sy, cz, sz = np.cos(a[:, 0]), np.sin(a[:, 0]), np.cos(a[:, 1]), np.sin(a[:, 1]), np.cos(a[:, 2]), np.sin(a[:, 2])
    return np.stack([sx * cy * cz - cx * sy * sz, cx * sy * cz + sx * cy * sz, cx * cy * sz - sx * sy * cz, cx * cy * cz + sx * sy * sz], axis=1)


def poses(name, entries, slot=0):
    """(1re pose, derniere pose) d'un personnage ou d'un animal : (quaternions des os, hauteur du bassin). None si ce n'est pas un corps."""
    import anm, msh
    data = anm.parse(msh.read(name, entries), slot)
    if len(data["angles"]) != 30 and len(data["angles"]) not in ESPECES:
        return None
    out = []
    for f in (0, data["images"] - 1):
        root = data["positions"][0]
        height = float(root[f][2]) if root is not None else float(data["offsets"][0][2])
        out.append((quats([a[f] for a in data["angles"]]), height))
    return out


def ecart(a, b):
    """Ecart entre deux poses : moyenne des angles entre les os (degres), plus la difference de hauteur du bassin (1 cm = 1)."""
    import numpy as np
    d = np.clip(np.abs((a[0] * b[0]).sum(axis=1)), 0, 1)
    return float(np.degrees(2 * np.arccos(d)).mean() + abs(a[1] - b[1]) * 100)


def groupe(name, entries):
    """Emplacements d'une animation a plusieurs que des personnages doivent tenir (champ g), None si elle est injouable ainsi.
    REGLES DU LOGICIEL : un emplacement de 30 os est un personnage ; deux bassins au meme endroit (moins de 10 cm) sont des
    variantes de la meme demarche (walk_female.anm : 11 emplacements), pas des partenaires ; un emplacement de 9 os ou plus qui
    n'est ni un personnage ni un animal (rideau 56, corde 9 a 18...) manquerait trop a l'image. Jusqu'a 8 os (lettre,
    voiture de cascade) le geste a deux se joue sans lui ; seul, un personnage n'a que le bebe ou le drapeau (3 os)."""
    import anm, flm, msh
    d = msh.read(name, entries)
    blocks = [anm.parse(d, i) for i in range(d[4])]
    people, others = [i for i, b in enumerate(blocks) if len(b["angles"]) == 30], [len(b["angles"]) for b in blocks if len(b["angles"]) != 30 and len(b["angles"]) not in ESPECES]
    beasts = {i: ESPECES[len(b["angles"])] for i, b in enumerate(blocks) if len(b["angles"]) in ESPECES}
    if not people or people[0] != 0:
        return None

    def pelvis(i):
        b, (x, y, z, turn) = blocks[i], flm.offset(name, i, entries) if i else (0, 0, 0, 0)
        px, py, pz = (float(v) for v in (b["positions"][0][0] if b["positions"][0] is not None else b["offsets"][0])[:3])
        return x + math.cos(turn) * px - math.sin(turn) * py, y + math.sin(turn) * px + math.cos(turn) * py, z + pz

    if len(people) > 1 and all(math.dist(pelvis(0), pelvis(i)) < 0.1 for i in people[1:]):
        people = [0]
    if max(others or [0]) > (8 if len(people) + len(beasts) > 1 else 3):
        return None
    return sorted(people + list(beasts)), beasts


def coque(name, entries, d):
    """Champ h : vehicule que l'animation anime, None s'il n'y en a pas (ou piste abimee : quelques-unes finissent a des millions de
    metres). Assis dedans : bassin au-dessus de la carrosserie, a 15 cm de ses bords au moins (choisi)."""
    import acteurs, anm, flm, msh, vehicules_crees as vc
    import numpy as np
    tracks = acteurs.anm_extras(d) or {}
    key = next((k for k in COQUES if k + "_ca_" in tracks), None)
    if key is None:
        # Rotors et portes d'helicoptere : morceaux sans la carrosserie.
        return ["heli_body", 1, 1, 0] if any("rotor" in t for t in tracks) and d[4] == 0 and not any("ufo" in t or t.startswith("pass") for t in tracks) else None
    s = vc.coque(name, COQUES[key], entries)
    if s is None:
        return None
    if d[4] == 0:
        return [key, 1, 1, int(vc.avance(s, None))]
    root, (low, high) = anm.parse(d, 0), vc.fiche(COQUES[key], entries)["boite"]

    def inside(f):
        p = root["positions"][0][f] if root["positions"][0] is not None else root["offsets"][0]
        q = np.linalg.inv(s[f]) @ np.array([*[float(v) for v in p[:3]], 1.0])
        return int(low[0] + 0.15 < q[0] < high[0] - 0.15 and low[1] + 0.15 < q[1] < high[1] - 0.15)
    return [key, inside(0), inside(-1), int(vc.avance(s, flm.displacement(name, 0, entries)))]


def _animations(names):
    import acteurs, flm, msh
    from analyse_lib import pak_entries
    entries, out = pak_entries(mods_actifs=False), []
    for name in names:
        try:
            d = msh.read(name, entries)
            seconds, hull = round(max(flm.clip_ticks(name, entries) - 1, 1) * 0.1, 1), coque(name, entries, d)
            parts = sorted({re.sub(r"_(ca|sa)_.*$", "", x) for x in (acteurs.anm_extras(d) or [])})
            if d[4] < 1:
                if hull:
                    out.append((name, [0, None, "vehicule", hull], seconds, (0.0, 0.0, 0.0, 0.0), parts, None))
                continue
            p = poses(name, entries)
            if p is None:
                continue
            species = ESPECES.get(len(p[0][0]))
            if species and d[4] > 1:
                continue
            out.append((name, [d[4], groupe(name, entries) if d[4] > 1 else None, species, hull], seconds, flm.displacement(name, 0, entries), parts, p))
        except Exception:
            continue
    return out


def _scenes(names):
    import flm
    from analyse_lib import pak_entries
    entries = pak_entries(mods_actifs=False)
    used, gaits, loops, follow = collections.Counter(), set(), set(), collections.defaultdict(collections.Counter)
    for name in names:
        try:
            nodes = flm.Scene(name, entries).nodes
        except Exception:
            continue
        nodes = nodes if isinstance(nodes, dict) else {n.ident: n for n in nodes}
        clips = {i: [c for c in n.sequence.clips if c.endswith(".anm")] for i, n in nodes.items() if n.kind in (1, 2) and n.sequence}
        for i, list_ in clips.items():
            n = nodes[i]
            used.update(list_)
            if n.kind == 2:
                gaits.update(list_)
            elif n.duration == -1:
                loops.update(list_)
            for j, _ in n.table:
                for a in list_:
                    for b in clips.get(j, []):
                        if a != b:
                            follow[a][b] += 1
    return used, gaits, loops, {k: dict(v) for k, v in follow.items()}


def calculer():
    import numpy as np
    from analyse_lib import pak_entries
    entries = pak_entries(mods_actifs=False)
    anims, scenes = sorted(k for k in entries if k.endswith(".anm")), sorted(k for k in entries if k.endswith(".flm"))
    with multiprocessing.Pool(PROCESSUS) as pool:
        parts = pool.map(_animations, [anims[i::16] for i in range(16)], chunksize=1)
        found = pool.map(_scenes, [scenes[i::32] for i in range(32)], chunksize=1)
    sheets = {a[0]: a[1:] for part in parts for a in part}
    used, gaits, loops, follow = collections.Counter(), set(), set(), collections.defaultdict(collections.Counter)
    for u, g, l, f in found:
        used += u
        gaits |= g
        loops |= l
        for k, v in f.items():
            follow[k].update(v)
    names = sorted(sheets)
    # Suites proches : parmi les animations de la meme espece.
    kinds = {}
    for kind in [None, *ESPECES.values()]:
        solo = [n for n in names if sheets[n][0][0] == 1 and sheets[n][0][2] == kind]
        # animations x os x 4, hauteurs de bassin
        kinds[kind] = solo, np.stack([sheets[n][4][0][0] for n in solo]), np.array([sheets[n][4][0][1] for n in solo])
    out, links = {}, []
    for n in names:
        (count, people, species, hull), seconds, move, objects, both = sheets[n]
        item = {"n": count, "d": seconds, "u": used[n], **({"e": species} if species else {}), **({"h": hull} if hull else {})}
        if both is None:
            if n in loops or n.endswith("_idle.anm"):
                item["b"] = 1
            out[n] = {**item, "o": objects}
            continue
        start, end = both
        own = ecart(end, start)
        if people:
            item["g"] = people[0]
            if people[1]:
                item["a"] = people[1]
        still = math.hypot(move[0], move[1]) < 0.05 and abs(move[3]) < 0.09
        if n in loops or n in gaits or own < 4 and still:
            item["b"] = 1
        if n in gaits:
            item["m"] = 1
        if any(abs(v) > 1e-3 for v in (move[0], move[1], move[3])):
            item["v"] = [round(move[0], 3), round(move[1], 3), round(math.degrees(move[3]), 1)]
        if objects:
            item["o"] = objects
        after = [b for b, _ in follow[n].most_common() if b in sheets and sheets[b][0][2] == species]
        links += [ecart(end, sheets[b][4][0]) for b in after[:12] if count == 1 and sheets[b][0][0] == 1 and not species]
        if after:
            item["s"] = after[:12]
        solo, first, heights = kinds[species]
        d = np.degrees(2 * np.arccos(np.clip(np.abs((first * end[0][None]).sum(axis=2)), 0, 1))).mean(axis=1) + np.abs(heights - end[1]) * 100
        near = [solo[i] for i in np.argsort(d)[:26] if solo[i] != n and solo[i] not in after[:12]]
        item["p"] = near[:12]
        out[n] = item
    ninth = float(np.percentile(links, 90))
    print("animations", len(out), "| un personnage", len(kinds[None][0]), "| enchainements du jeu", len(links), "ecart median %.1f, 9e decile %.1f" % (np.median(links), ninth))
    return {"raccord": [round(ninth, 1), round(2 * ninth, 1)], "modeles": modeles(entries), "animations": out}


def modeles(entries):
    """{espece: [objets du jeu]}, vehicules compris. Ecartes : aa_* (reperes techniques), lod_*, *_rig (doubles de cascade), ombres."""
    import acteurs, msh
    out = {k: [] for k in [*ESPECES.values(), "vehicule"]}
    for n in sorted(entries):
        if not n.startswith("p_") or not n.endswith(".msh") or re.search(r"^p_(aa|lod)_|_rig\.msh$|^p_car_2000_cfire_coup\.msh$|^p_car_1990_ptconv\.msh$", n):
            continue
        try:
            species = ESPECES.get(len(acteurs.animal_skeleton(n, entries)))
            if species:
                out[species].append(n)
            elif any(x[:-4] in COQUES for x in acteurs.prop_nodes(n, entries)[4]) and acteurs.placed_node(n, entries) is not None:
                out["vehicule"].append(n)
        except Exception:
            continue
    return out


def ecrire(data):
    """Une fiche par ligne ; les suites s et p sont ecrites par le rang de l'animation dans la liste (fichier 3 fois plus petit)."""
    rank = {n: i for i, n in enumerate(data["animations"])}
    with open(FICHIER, "w", encoding="utf-8", newline="\n") as f:
        f.write('{"raccord": %s, "modeles": %s, "animations": {\n' % (json.dumps(data["raccord"]), json.dumps(data["modeles"])))
        f.write(",\n".join(json.dumps(k) + ": " + json.dumps({**v, **{c: [rank[x] for x in v[c]] for c in "sp" if c in v}}, separators=(",", ":")) for k, v in data["animations"].items()))
        f.write("\n}}\n")


if __name__ == "__main__":
    data = calculer()
    ecrire(data)
    print(FICHIER, os.path.getsize(FICHIER), "octets")
