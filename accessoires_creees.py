"""Accessoires tenus par les personnages d'une scene creee (Scene Creator, etape 4, 2026-12-22).

Comme le jeu, un objet n'est anime que par les gestes de son porteur : une animation porte des pistes au nom des morceaux de
l'objet (gun_ca_, glass_ca_...), dans le repere du personnage. Le jeu ne dit rien de plus : entre deux gestes, l'objet revient a
sa place de repos ou disparait (chaque scene du jeu est ecrite pour que cela ne se voie pas). Une scene creee enchaine les gestes
librement, donc le LOGICIEL ajoute sa regle (choisie, pas lue dans le jeu) : a chaque trou, on mesure si l'objet touche une main (ou
le corps : etui, bandouliere) a la derniere image du geste ; s'il la touche il reste dans cette main, sinon il est pose et
reste ou il est. L'utilisateur peut imposer autre chose (avant, entre, apres).

Champ "tenus" de la scene : [{id, mesh, prises [{role, de?, a?}], avant, entre, apres, place [x, y, hauteur, cap en degres]}]
    prises  qui le porte, du bloc `de` (sinon le debut) au bloc `a` (sinon la fin) ; aucune : objet pose a `place` ;
    avant   avant son premier geste (ou le bloc de) : auto, main, place, cache ;
    entre   entre deux gestes qui l'animent : auto, main, pose ;
    apres   apres le dernier (ou le bloc a) : auto, pose, sol, cache.

suivre() en tire des phases pour la vue : {debut, fin, etat} avec etat = "piste" (n : rang du pas), "main" (porteur, os, ref ou
prise), "fige" (ref), "sol" (ref), "place", "cache" ; ref = instant de la scene dont la pose est gardee.
"""
import collections, json, math, os, re, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np

TENUS_MAX = 40
PRISES_MAX = 6
CHOIX = {"avant": ("auto", "main", "place", "cache"), "entre": ("auto", "main", "pose"), "apres": ("auto", "pose", "sol", "cache")}
# Distances du logiciel, mesurees sur les gestes du jeu (fusils, pistolets, verres, telephones, livres, mallettes) : la main est a
# moins de 12 cm de la boite de l'objet quand il est tenu, a plus de 25 cm quand il est pose ; presque rien entre les deux.
MAIN, CORPS = 0.12, 0.17
MAINS = {8: (8, 9, 10), 16: (16, 17, 18)}          # os des mains : la main et ses doigts
TRONC = {29: (29,), 3: (2, 3, 4), 0: (0, 1, 21, 25)}
LOIN = 1e9
IMAGE = 1 / 60
_TABLES, _MESURES, _GESTES, _PRISES, _BOITES = {}, {}, {}, {}, {}


def noeud(nom):
    """Nom de morceau sans son suffixe, comme dans le catalogue des animations (gun_ca_ -> gun)."""
    return re.sub(r"_(ca|sa)_.*$", "", nom.lower())


def tables(entries):
    """{modele: morceaux animables} de tous les objets du jeu et des mods."""
    if id(entries) not in _TABLES:
        import acteurs, memoire_disque
        cle = sorted((k, str(v)) for k, v in entries.items() if re.fullmatch(r"p_.*\.msh", k))
        out = memoire_disque.lire_objet("tenus", cle)
        if out is None:
            out = {}
            for mesh, _ in cle:
                try:
                    names = acteurs.prop_nodes(mesh, entries)[4]
                except (KeyError, TypeError, ValueError, IndexError, struct.error):
                    continue
                found = sorted({noeud(n) for n in names if "_ca_" in n.lower()})
                if found:
                    out[mesh] = {"noeuds": found, "vehicule": acteurs.placed_node(mesh, entries) is not None}
            memoire_disque.ecrire_objet("tenus", cle, out)
        _TABLES.clear()
        _GESTES.clear()
        _TABLES[id(entries)] = out
    return _TABLES[id(entries)]


def _faveurs():
    """Nombre de scenes du jeu dont l'objet propose d'abord est ce modele : les plus courants passent devant."""
    import creer
    out = collections.Counter()
    for s in creer.CATALOGUE["scenes"].values():
        for meta in s.get("accessoires") or []:
            options = creer.CATALOGUE["accessoires"].get(meta.lower()) or []
            for rang, mesh in enumerate(options):
                out[mesh.lower()] += 1 if rang == 0 else 0.01
    return out


def objets_du_geste(anim, entries):
    """Objets qu'une animation fait bouger : [{noeuds, meshes, auto}]. Un geste peut en animer plusieurs (verre et bouteille) : le
    modele qui a le plus de ses morceaux d'abord, puis un autre pour ceux qui restent. auto : petit objet que l'on peut
    ajouter sans demander (ni vehicule, ni porte)."""
    import scenes_creees
    voulus = frozenset(scenes_creees.catalogue()["fiches"].get(anim, {}).get("o") or [])
    table = tables(entries)
    if voulus not in _GESTES:
        faveurs, reste, out = _faveurs(), set(voulus), []
        while reste:
            notes = [(len(reste & set(t["noeuds"])), faveurs[m], m) for m, t in table.items() if reste & set(t["noeuds"])]
            if not notes:
                break
            notes.sort(key=lambda n: (-n[0], -n[1], n[2]))
            pris = reste & set(table[notes[0][2]]["noeuds"])
            meshes = [m for _, _, m in notes if pris & set(table[m]["noeuds"])]
            out.append({"noeuds": sorted(pris), "meshes": meshes[:80], "auto": not table[meshes[0]]["vehicule"] and not any("door" in n for n in pris)})
            reste -= pris
        _GESTES[voulus] = out
    return _GESTES[voulus]


# ----- Mesures -----
def _memo(cle, faire):
    if cle not in _MESURES:
        if len(_MESURES) > 600:
            _MESURES.clear()
        _MESURES[cle] = faire()
    return _MESURES[cle]


def _bloc(anim, slot, entries):
    import anm, msh
    return _memo(("bloc", anim, slot), lambda: anm.parse(msh.read(anim, entries), slot))


def _pistes(anim, entries):
    import anm, msh
    return _memo(("pistes", anim), lambda: anm.extras(msh.read(anim, entries)) if anim in entries else {})


def _matrice(angles, position):
    import acteurs
    m = np.eye(4)
    m[:3, :3], m[:3, 3] = acteurs.euler(angles), position
    return m


def _place(p):
    """Matrice d'une place [x, y, z, cap]."""
    c, s = math.cos(p[3]), math.sin(p[3])
    return np.array([[c, -s, 0, p[0]], [s, c, 0, p[1]], [0, 0, 1, p[2]], [0, 0, 0, 1]], dtype=np.float64)


def _os(anim, slot, k, entries):
    """Matrice de chacun des 30 os d'un personnage a la fraction k de l'animation, dans le repere de sa place."""
    import acteurs, msh
    parents = _memo("squelette", lambda: [b[1] for b in acteurs.skeleton(msh.read("woodenman.msh", entries))])
    b = _bloc(anim, slot, entries)
    f, out = int(round(k * (b["images"] - 1))), []
    for i, parent in enumerate(parents):
        m = _matrice(b["angles"][i][f], b["positions"][i][f] if b["positions"][i] is not None else b["offsets"][i])
        out.append(m if parent < 0 else out[parent] @ m)
    return out


def _boites(mesh, entries):
    """{morceau : boite (bas, haut) de ses sommets dans son repere}, et les dimensions de l'objet au repos."""
    if mesh not in _BOITES:
        import acteurs
        _, batches, index, binds, names = acteurs.prop_nodes(mesh, entries)
        out, tout = {}, []
        for b, i in zip(batches, index):
            if b.get("cache") or not 0 <= i < len(binds):
                continue
            p = np.asarray(b["positions"], dtype=np.float64)
            tout.append(p)
            v = (np.c_[p, np.ones(len(p))] @ np.linalg.inv(binds[i]).T)[:, :3]
            nom = names[i].lower() if i < len(names) else ""
            bas, haut = v.min(0), v.max(0)
            if nom in out:
                bas, haut = np.minimum(bas, out[nom][0]), np.maximum(haut, out[nom][1])
            out[nom] = bas, haut
        tout = np.concatenate(tout) if tout else np.zeros((1, 3))
        _BOITES[mesh] = out, sorted((tout.max(0) - tout.min(0)).tolist(), reverse=True)
    return _BOITES[mesh]


def _bebe(anim, mesh, entries):
    """Emplacement du petit squelette (le bebe, 3 os) que l'objet joue dans cette animation (acteurs.prop_frames), sinon None."""
    import acteurs, msh
    n = _memo(("os", mesh), lambda: len(acteurs.prop_skeleton(msh.read(mesh, entries))))
    if not 0 < n < 30:
        return None
    for slot in range(msh.read(anim, entries)[4]):
        if len(_bloc(anim, slot, entries)["angles"]) == n:
            return slot
    return None


def _morceaux(anim, mesh, k, entries):
    """[(matrice, bas, haut)] des morceaux de l'objet que l'animation pose, dans le repere de sa piste."""
    slot = _bebe(anim, mesh, entries)
    if slot is not None:
        b = _bloc(anim, slot, entries)
        f, v, m = int(round(k * (b["images"] - 1))), b["placement"], np.eye(4)
        m[:3, :3], m[:3, 3] = np.array(v[:9], dtype=np.float64).reshape(3, 3).T, v[9:12]
        return [(m @ _matrice(b["angles"][0][f], b["positions"][0][f] if b["positions"][0] is not None else b["offsets"][0]), np.full(3, -0.15), np.full(3, 0.15))]
    boites, out = _boites(mesh, entries)[0], []
    for nom, (positions, angles) in _pistes(anim, entries).items():
        if nom in boites:
            f = int(round(k * (len(positions) - 1)))
            out.append((_matrice(angles[f], positions[f]), *boites[nom]))
    return out


def _reperes(anim, slot, k, entries):
    """(place de l'emplacement, place du noeud) a la fraction k, dans le repere du noeud de l'animation."""
    import flm
    place = _place(flm.offset(anim, slot, entries)) if slot else np.eye(4)
    return place @ _place([v * k for v in flm.displacement(anim, slot, entries)]), _place([v * k for v in flm.displacement(anim, 0, entries)])


def distances(anim, mesh, k, slot, repere, slots, entries):
    """({(emplacement, os): distance a l'objet}, hauteur du bas de l'objet) a la fraction k ; slot : emplacement du porteur, repere : la
    piste est dans celui de sa place ("place") ou du noeud ("noeud"), slots : les personnages de l'animation."""
    place, node = _reperes(anim, slot, k, entries)
    base, out, bas = place if repere == "place" else node, {}, 9.0
    morceaux = [(base @ m, lo, hi) for m, lo, hi in _morceaux(anim, mesh, k, entries)]
    for m, lo, hi in morceaux:
        coins = np.array([[x, y, z, 1] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        bas = min(bas, float((coins @ m.T)[:, 2].min()))
    inverses = [(np.linalg.inv(m), lo, hi) for m, lo, hi in morceaux]
    for q in slots:
        monde = _reperes(anim, q, k, entries)[0]
        corps = _os(anim, q, k, entries)
        for cle, groupe in {**MAINS, **TRONC}.items():
            best = 9.0
            for b in groupe:
                p = (monde @ corps[b])[:, 3]
                for inv, lo, hi in inverses:
                    x = (inv @ p)[:3]
                    best = min(best, float(np.linalg.norm(np.maximum(0, np.maximum(lo - x, x - hi)))))
            out[q, cle] = best
    return out, bas


def contact(anim, mesh, k, slot, repere, slots, entries, force=False):
    """(emplacement, os) qui tient l'objet a la fraction k de l'animation, None s'il est pose. force : la main la plus proche quoi
    qu'il en soit."""
    if tables(entries).get(mesh, {}).get("vehicule") and not force:
        return None
    def faire():
        d, bas = distances(anim, mesh, k, slot, repere, slots, entries)
        mains = min(((v, c) for c, v in d.items() if c[1] in MAINS), default=(9.0, None))
        if force:
            return mains[1]
        # Meuble (deux dimensions de plus de 35 cm) qui touche le sol : une main dessus ne le porte pas (chaise ou l'on s'assoit).
        if _boites(mesh, entries)[1][1] > 0.35 and bas < 0.06 and _bebe(anim, mesh, entries) is None:
            return None
        if mains[0] < MAIN:
            return mains[1]
        corps = min(((v, c) for c, v in d.items() if c[1] not in MAINS), default=(9.0, None))
        return corps[1] if corps[0] < CORPS and bas > 0.06 else None
    return _memo(("contact", anim, mesh, round(k, 3), slot, repere, tuple(slots), force), faire)


def repere_piste(anim, mesh, slot, slots, entries):
    """(repere, slot le plus proche, distances mini par emplacement) de la piste d'un objet dans une animation a plusieurs : comme la
    vue (reperePiste), les deux reperes sont essayes et le plus proche des mains du porteur est garde (mediane de 5 instants)."""
    def faire():
        best = None
        for repere in ("place", "noeud"):
            suite = []
            for i in range(5):
                d, _ = distances(anim, mesh, (i + 0.5) / 5, slot, repere, slots, entries)
                suite.append({q: min(v for (e, _), v in d.items() if e == q) for q in slots})
            note = sorted(min(s.values()) for s in suite)[2]
            if best is None or note < best[0] - 0.01:
                best = note, repere, {q: min(s[q] for s in suite) for q in slots}
        proche = min(best[2], key=best[2].get)
        return best[1], proche, best[2]
    return _memo(("repere", anim, mesh, slot, tuple(slots)), faire)


def prise_defaut(mesh, entries):
    """Comment tenir un objet qu'aucun geste de la scene n'anime : la prise du geste du jeu le plus joue ou il est dans une main,
    {animation, t (secondes), os}. None si le jeu ne le tient jamais."""
    if mesh not in _PRISES:
        import flm, scenes_creees
        noeuds, out = set(tables(entries).get(mesh, {}).get("noeuds", [])), None
        fiches = scenes_creees.catalogue()["fiches"]
        for nom in sorted((n for n, f in fiches.items() if f["n"] == 1 and noeuds & set(f.get("o") or [])), key=lambda n: -fiches[n]["u"])[:40]:
            try:
                tient = contact(nom, mesh, 0.5, 0, "place", (0,), entries)
            except (KeyError, ValueError, IndexError, struct.error):
                continue
            if tient and tient[1] in MAINS:
                out = {"animation": nom, "t": round((flm.clip_ticks(nom, entries) - 1) * 0.05, 3), "os": tient[1]}
                break
        _PRISES[mesh] = out
    return _PRISES[mesh]


# ----- Champ "tenus" -----
def nettoyer(tenus, roles):
    """Accessoires envoyes par la page ou lus dans un fichier : champs verifies, porteurs et blocs disparus retires."""
    blocs, out, pris = {a["id"]: {b["id"] for b in a["blocs"]} for a in roles}, [], set()
    for t in (tenus if isinstance(tenus, list) else [])[:TENUS_MAX]:
        if not isinstance(t, dict) or not re.fullmatch(r"[A-Za-z0-9_\-.]+\.msh", str(t.get("mesh") or "")):
            continue
        cle = str(t.get("id") or "")[:16]
        if not cle or cle in pris:
            import uuid
            cle = uuid.uuid4().hex[:8]
        pris.add(cle)
        prises = []
        for p in (t.get("prises") if isinstance(t.get("prises"), list) else [])[:PRISES_MAX]:
            if isinstance(p, dict) and p.get("role") in blocs:
                prises.append({"role": p["role"], **{c: p[c] for c in ("de", "a") if p.get(c) in blocs[p["role"]]}})
        item = {"id": cle, "mesh": t["mesh"].lower(), "prises": prises, **{c: t.get(c) if t.get(c) in v else "auto" for c, v in CHOIX.items()}}
        place = t.get("place")
        if isinstance(place, list) and len(place) >= 3:
            try:
                v = [float(x) for x in (place + [0])[:4]]
                if all(math.isfinite(x) and abs(x) < 5000 for x in v):
                    item["place"] = [round(x, 3) for x in v]
            except (TypeError, ValueError):
                pass
        out.append(item)
    return out


# ----- Deroulement -----
def _bornes(tenu, roles, infos):
    """[(role, debut ou None, fin ou None)] des prises, dans l'ordre du temps."""
    rang, out = {a["id"]: r for r, a in enumerate(roles)}, []
    for p in tenu["prises"]:
        de, a = infos.get(p.get("de")), infos.get(p.get("a"))
        out.append((rang[p["role"]], de and de.get("geste", de["debut"]), a and a.get("fin")))
    return sorted(out, key=lambda x: x[1] or 0.0)


def suivre(tenus, roles, timeline, infos, entries):
    """Pour chaque accessoire : {id, mesh, objet, pas, phases, prise?, place}. timeline : pas de chaque role (scenes_creees.jouer) ;
    infos : debut et fin de chaque bloc. Chaque morceau d'une animation ne sert qu'a un objet, le premier de la liste."""
    table, pris, out = tables(entries), collections.defaultdict(set), []
    for k, tenu in enumerate(tenus):
        mesh = tenu["mesh"]
        item = {"id": tenu["id"], "mesh": mesh, "objet": k, "pas": [], "autres": [], "phases": [], "place": tenu.get("place")}
        out.append(item)
        if mesh not in entries:
            continue
        try:
            _suivre(tenu, item, set(table.get(mesh, {}).get("noeuds", [])), roles, timeline, infos, pris, entries)
        except (KeyError, ValueError, IndexError, TypeError, struct.error):
            import traceback
            traceback.print_exc()
            item["pas"], item["phases"] = [], []
    return out


def _suivre(tenu, item, noeuds, roles, timeline, infos, pris, entries):
    mesh, phases = tenu["mesh"], item["phases"]
    fixe = {"etat": "place"} if tenu.get("place") else {"etat": "cache"}

    def phase(debut, fin, **etat):
        if fin > debut + 1e-3:
            phases.append({"debut": round(debut, 3), "fin": round(fin, 3), **etat})

    def equipe(pas):
        """{emplacement: role} des personnages qui jouent ce geste ensemble."""
        return {s["emplacement"]: r for r, steps in enumerate(timeline) for s in steps
                if s["animation"] == pas["animation"] and s["debut"] == pas["debut"] and s["position"][:2] == pas["position"][:2] and s["cap"] == pas["cap"] and "trajet" not in s and "trajet" not in pas} or {pas["emplacement"]: None}

    def geste(r, t, limite):
        """Prochain pas du role r qui anime l'objet a partir de t : (pas de la vue, equipe), None s'il n'y en a plus."""
        steps = timeline[r]
        for i, pas in enumerate(steps):
            if pas["fin"] <= t + 0.02 or pas["debut"] >= limite - 0.02:
                continue
            anim = pas["animation"]
            voulus = {noeud(n) for n in _pistes(anim, entries)} & noeuds
            groupe = {q: r if x is None else x for q, x in equipe(pas).items()}
            # Un geste a plusieurs n'a qu'une piste par objet, quel que soit le porteur : la cle est la meme pour toute l'equipe.
            cle = anim, pas["debut"], min(groupe.values())
            voulus -= pris[cle]
            if not voulus:
                continue
            slot, repere = pas["emplacement"], "place"
            if len(groupe) > 1 or slot:
                repere, _, pres = repere_piste(anim, mesh, slot, tuple(sorted(groupe)), entries)
                if pres[slot] > 0.3 and min(pres.values()) < MAIN:
                    continue        # la piste est celle de l'arme d'un partenaire (shootout_both_in)
            pris[cle] |= voulus
            suivant = steps[i + 1] if i + 1 < len(steps) else pas
            return {**pas, "suivante": suivant["position"], "cap_suivant": suivant["cap"], "porteur": r, "repere": repere}, groupe
        return None

    def tenu_par(pas, groupe, k, force=False):
        """(role, os) qui a l'objet en main a la fraction k du pas, None s'il est pose."""
        c = contact(pas["animation"], mesh, k, pas["emplacement"], pas["repere"], tuple(sorted(groupe)), entries, force)
        return c and (groupe[c[0]], c[1])

    def coupe(pas, t=None):
        """Fraction de l'animation atteinte a l'instant t, sinon a la fin du pas (bloc plus court que l'animation)."""
        import flm
        tour = max((flm.clip_ticks(pas["animation"], entries) - 1) * 0.1, 0.1)
        duree = pas.get("image", 0) / 30 + ((pas["fin"] if t is None else t) - pas["debut"]) * pas.get("vitesse", 1)
        return (duree / tour) % 1.0 if "trajet" in pas else min(1.0, duree / tour)

    prises = _bornes(tenu, roles, infos)
    if not prises:
        phase(0.0, LOIN, **fixe)
        return
    etat, libre = None, 0.0           # etat garde depuis `libre`, une fois l'objet lache ou entre deux gestes
    for n, (r, de, a) in enumerate(prises):
        t0 = de or 0.0
        limite = min(LOIN if a is None else a, prises[n + 1][1] or LOIN if n + 1 < len(prises) else LOIN)
        if limite <= t0 + 0.02:
            continue
        premier = geste(r, t0, limite)
        if n and etat is not None:
            phase(libre, t0, **etat)
        # Avant le premier geste.
        if premier:
            pas, groupe = premier
            debut = max(pas["debut"], t0)
            ref = round(debut + IMAGE, 3)
            k0 = 0.0 if pas["debut"] >= t0 - 0.02 else coupe(pas, t0)
            main = tenu_par(pas, groupe, k0, not n and tenu["avant"] == "main")
            depart = {"etat": "main", "porteur": main[0], "os": main[1], "ref": ref} if main else {"etat": "fige", "ref": ref}
        else:
            prise = prise_defaut(mesh, entries)
            debut, depart = limite, {"etat": "main", "porteur": r, "os": prise["os"], "prise": prise} if prise else fixe
        if not n:
            avant = {"place": fixe, "cache": {"etat": "cache"}}.get(tenu["avant"])
            if avant is None and de is not None and depart["etat"] == "main" and tenu["avant"] == "auto":
                avant = {"etat": "cache"}       # il le sort de sa poche a ce bloc
            phase(0.0, t0 if de is not None else debut if premier else 0.0, **(avant or depart))
            if de is not None or not premier:
                phase(t0, debut, **depart)
        else:
            phase(t0, debut, **depart)
        etat, libre = depart, debut
        # Les gestes, et ce que l'objet devient entre eux.
        while premier:
            pas, groupe = premier
            fin = min(pas.get("tenu", pas["fin"]), limite)
            debut = max(pas["debut"], t0)
            tient = tenu_par(pas, groupe, 0.0)
            if tient and tient[0] == pas["porteur"]:
                pas["main"] = tient[1]      # deja en main au debut : il suit la main pendant le fondu
            item["pas"].append(pas)
            phase(debut, fin, etat="piste", n=len(item["pas"]) - 1)
            ref = round(max(debut, min(fin, pas["fin"]) - IMAGE), 3)
            main = tenu_par(pas, groupe, coupe(pas), tenu["entre"] == "main")
            if tenu["entre"] == "pose":
                main = None
            porteur = main[0] if main else r
            suite = geste(porteur, fin - 0.02, limite)
            etat, libre = {"etat": "main", "porteur": main[0], "os": main[1], "ref": ref} if main else {"etat": "fige", "ref": ref}, fin
            # Donne a un partenaire : c'est lui qui le porte ensuite.
            r = porteur
            if suite:
                phase(fin, suite[0]["debut"], **etat)
            premier = suite
        # Lache au bloc `a`, ou apres le dernier geste si l'utilisateur a choisi ce qu'il devient.
        dernier = n + 1 == len(prises)
        if a is not None and a < LOIN:
            phase(libre, limite, **etat)
            libre = limite
            etat = {"etat": "fige", "ref": round(limite - IMAGE, 3)} if etat["etat"] == "main" else etat
        if dernier and tenu["apres"] in ("cache", "sol") and (item["pas"] or a is not None):
            etat = {"etat": "cache"} if tenu["apres"] == "cache" else {"etat": "sol", "porteur": r, "ref": round(libre - IMAGE, 3)}
        elif dernier and tenu["apres"] == "pose" and etat["etat"] == "main" and "ref" in etat:
            etat = {"etat": "fige", "ref": etat["ref"]}
        if dernier:
            phase(libre, LOIN, **etat)


def manques(roles, timeline, suivis, infos, entries):
    """Pour la page : {bloc: [{noeuds, meshes, auto, tenu?, role?}]} des gestes qui animent un objet. tenu : l'accessoire de la scene
    qui le joue ; role : a qui le donner (geste a plusieurs : celui dont les mains en sont le plus pres)."""
    joue, out = collections.defaultdict(list), {}
    for s in suivis:
        for pas in s["pas"]:
            joue[pas["animation"], pas["debut"]].append((s["id"], s["mesh"]))
    table = tables(entries)
    for r, (role, steps) in enumerate(zip(roles, timeline)):
        for b in role["blocs"]:
            if b.get("type") in ("tour", "partenaire", "attente"):
                continue
            objets = objets_du_geste(b["animation"], entries)
            if not objets:
                continue
            siens = [p for p in steps if p["bloc"] == b["id"] and p["animation"] == b["animation"]]
            for o in objets:
                fiche = {"noeuds": o["noeuds"], "auto": o["auto"], "meshes": o["meshes"], "role": role["id"]}
                tenu = next((i for p in siens for i, m in joue[p["animation"], p["debut"]] if set(o["noeuds"]) & set(table.get(m, {}).get("noeuds", []))), None)
                if tenu:
                    fiche["tenu"] = tenu
                elif siens and b.get("type") == "groupe":
                    groupe = {p["emplacement"]: a["id"] for a, l in zip(roles, timeline) for p in l if p["animation"] == b["animation"] and p["debut"] == siens[0]["debut"]}
                    try:
                        fiche["role"] = groupe[repere_piste(b["animation"], o["meshes"][0], 0, tuple(sorted(groupe)), entries)[1]]
                    except (KeyError, ValueError, IndexError, TypeError, struct.error):
                        pass
                out.setdefault(b["id"], []).append(fiche)
    return out
