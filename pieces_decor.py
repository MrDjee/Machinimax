"""Fabrique pieces_decor.json (Scene Creator, etape 5) : pour chaque piece mobile (_sa_) des decors, le mouvement que le jeu lui donne
et, pour chaque geste qui l'anime, la place du personnage devant elle. Releve dans toutes les scenes du jeu (2026-12-22).

    python pieces_decor.py part K P sortie.pkl    relever une partie K des scenes (P parties a lancer en meme temps, 5 min a 4)
    python pieces_decor.py assembler a.pkl b.pkl...    ecrire pieces_decor.json
"""
import collections, json, math, os, pickle, sys

import numpy as np

import acteurs, analyse_lib, creer, flm, msh

HERE = os.path.dirname(os.path.abspath(__file__))
SORTIE = os.path.join(HERE, "pieces_decor.json")


def relever(k, parties, sortie):
    entries = analyse_lib.pak_entries()
    scenes = {n.lower(): n for n in entries}
    decors, pistes, out = collections.defaultdict(list), {}, []
    for d, infos in sorted(creer.CATALOGUE["decors"].items()):
        if not infos.get("setid") or not infos.get("mesh"):
            continue
        try:
            noms = acteurs.set_nodes(infos["mesh"], entries)[3]
        except Exception:
            continue
        pieces = {i: n for i, n in enumerate(noms) if "_sa_" in n}
        if pieces:
            decors[int(float(infos["setid"]))].append((d, infos["mesh"].lower(), pieces, acteurs.node_bits(infos["mesh"], entries, len(noms))))

    def noms_pistes(anim):
        if anim not in pistes:
            try:
                pistes[anim] = {n for n in acteurs.anm_extras(msh.read(anim, entries)) if "_sa_" in n}
            except Exception:
                pistes[anim] = set()
        return pistes[anim]

    for c in [c for c in sorted(creer.CATALOGUE["scenes"]) if int(c[:3]) in decors and (c + ".flm").lower() in scenes][k::parties]:
        roles = creer.CATALOGUE["scenes"][c].get("roles", 1)
        try:
            timeline, _, pas_decor, _ = flm.cast_timeline(scenes[(c + ".flm").lower()], entries, list(range(max(roles if isinstance(roles, int) else len(roles), 1))))
        except Exception:
            continue
        for d, mesh, pieces, bits in decors[int(c[:3])]:
            for source, steps in [("decor", pas_decor)] + [("role", x) for x in timeline]:
                for p in steps:
                    anim = p.get("animation", "")
                    if not anim.endswith(".anm") or anim not in entries or not noms_pistes(anim):
                        continue
                    permis = acteurs.masque_pieces(mesh, anim, p.get("decor", -1))
                    touches = [i for i, n in pieces.items() if n in noms_pistes(anim) and permis >> bits[i] & 1]
                    if touches:
                        out.append((c, d, mesh, source, anim, touches, p.get("position"), p.get("cap"), p.get("decalage"), p.get("emplacement"), p["debut"], p.get("fin")))
    with open(sortie, "wb") as f:
        pickle.dump(out, f)


def mouvement(images):
    """Plus grand deplacement d'une suite de matrices (4 x 4 a plat, repere du decor) : {tourne: axe, angle} ou {glisse: [x, y, z]} ;
    None si la piece ne bouge presque pas."""
    tour, glisse = (0.0, None), (0.0, None)
    for m in images:
        m = np.asarray(m, float).reshape(4, 4).T
        r = m[:3, :3]
        a = math.acos(max(-1.0, min(1.0, (np.trace(r) - 1) / 2)))
        if a > tour[0]:
            axe = np.array([r[2, 1] - r[1, 2], r[0, 2] - r[2, 0], r[1, 0] - r[0, 1]])
            tour = (a, axe / max(np.linalg.norm(axe), 1e-9))
        t = float(np.linalg.norm(m[:3, 3]))
        if t > glisse[0]:
            glisse = (t, m[:3, 3])
    if tour[0] > math.radians(3):
        return {"tourne": [round(float(v), 3) for v in tour[1]], "angle": round(math.degrees(tour[0]), 1)}
    if glisse[0] > 0.03:
        return {"glisse": [round(float(v), 3) for v in glisse[1]]}
    return None


def assembler(fichiers):
    entries, vus = analyse_lib.pak_entries(), []
    for f in fichiers:
        with open(f, "rb") as g:
            vus += pickle.load(g)
    modeles, bouge = {}, {}
    mouvements = collections.defaultdict(lambda: collections.defaultdict(list))          # (decor, piece) -> clef -> [mouvement]
    places = collections.defaultdict(list)                                               # (decor, piece, geste) -> [x, y, cap]
    for c, d, mesh, source, anim, touches, position, cap, decalage, *_ in vus:
        if mesh not in modeles:
            modeles[mesh] = acteurs.set_nodes(mesh, entries)[2:4]
        binds, noms = modeles[mesh]
        for i in touches:
            if (mesh, i, anim) not in bouge:
                pistes = acteurs.anm_extras(msh.read(anim, entries))
                bouge[mesh, i, anim] = mouvement(acteurs._set_node_frames(binds[i], *pistes[noms[i]], acteurs.MIRRORED_SET_NODES.get(mesh, {}).get(i, 0)))
            m = bouge[mesh, i, anim]
            if m:
                cle = ("g",) + tuple(round(v) for v in m["glisse"]) if "glisse" in m else ("t",) + tuple(round(v) for v in m["tourne"])
                mouvements[mesh, i][cle].append(m)
        if source != "role" or position is None:
            continue
        # Place du personnage : celle du noeud et le decalage de son emplacement (flm.offset). Piece : la plus proche des touchees.
        x, y, h = position[0], position[1], cap or 0.0
        if decalage:
            x, y, h = x + math.cos(h) * decalage[0] - math.sin(h) * decalage[1], y + math.sin(h) * decalage[0] + math.cos(h) * decalage[1], h + decalage[3]
        i = min(touches, key=lambda i: math.dist((x, y), binds[i][:2, 3]))
        b = np.asarray(binds[i], float)
        dx, dy, hp = x - b[0, 3], y - b[1, 3], math.atan2(b[1, 0], b[0, 0])
        if math.hypot(dx, dy) > 4:
            continue
        places[mesh, i, anim].append((math.cos(hp) * dx + math.sin(hp) * dy, math.cos(hp) * dy - math.sin(hp) * dx, h - hp))

    def milieu(l):
        """Place la plus courante : celle qui a le plus de voisines a 15 cm et 10 degres."""
        ecart = lambda a, b: abs((a - b + math.pi) % (2 * math.pi) - math.pi)
        voisines = lambda p: [q for q in l if math.dist(p[:2], q[:2]) < 0.15 and ecart(p[2], q[2]) < 0.18]
        groupe = max((voisines(p) for p in l), key=len)
        x, y = (float(np.median([q[k] for q in groupe])) for k in (0, 1))
        h = math.atan2(sum(math.sin(q[2]) for q in groupe), sum(math.cos(q[2]) for q in groupe))
        return [round(x, 3), round(y, 3), round(h, 4)], len(groupe)

    decors, tous = {}, collections.defaultdict(lambda: collections.defaultdict(list))
    for (mesh, i), l in mouvements.items():
        # Porte battante : une rotation franche passe avant les petits deplacements plus frequents (portes du saloon tenues).
        battante = modeles[mesh][1][i].startswith("door")
        francs = [x for c, x in l.items() if c[0] == "t" and max(m["angle"] for m in x) > 20] if battante else []
        if battante and not francs:
            continue
        plus = max(francs or l.values(), key=len)
        plus.sort(key=lambda m: m.get("angle") or math.hypot(*m["glisse"]))
        decors.setdefault(mesh, {})[str(i)] = {"mouvement": plus[len(plus) // 2]}
    for (mesh, i, anim), l in places.items():
        decors.setdefault(mesh, {}).setdefault(str(i), {}).setdefault("gestes", {})[anim] = milieu(l)[0]
        tous[anim][modeles[mesh][1][i]] += l
    gestes = {anim: {nom: milieu(l)[0] for nom, l in noms.items()} for anim, noms in tous.items()}
    # Pieces que font bouger les animations du catalogue, jouees ou non par une scene du jeu.
    import scenes_creees
    connues, animations = {n for l in modeles.values() for n in l[1] if "_sa_" in n}, {}
    for anim in sorted(scenes_creees.catalogue()["fiches"]):
        try:
            touches = sorted(n for n in acteurs.anm_extras(msh.read(anim, entries)) if n in connues)
        except Exception:
            continue
        if touches:
            animations[anim] = touches
    with open(SORTIE, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"animations": animations, "decors": {m: decors[m] for m in sorted(decors)}, "gestes": {a: gestes[a] for a in sorted(gestes)}}, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    return tous, milieu, modeles, decors


if __name__ == "__main__":
    if sys.argv[1:2] == ["part"]:
        relever(int(sys.argv[2]), int(sys.argv[3]), sys.argv[4])
    elif sys.argv[1:2] == ["assembler"]:
        tous, milieu, modeles, decors = assembler(sys.argv[2:])
        for anim, noms in sorted(tous.items()):
            for nom, l in noms.items():
                p, n = milieu(l)
                print(f"{anim:42} {nom:22} {n:4}/{len(l):<4} {p}")
        for mesh, l in sorted(decors.items()):
            print(mesh, {i: (modeles[mesh][1][int(i)], x.get("mouvement")) for i, x in l.items()})
