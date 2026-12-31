"""Scene creee a partir d'une scene du jeu (Scene Creator, etape 6, 2026-12-22).

convertir() ouvre la scene du jeu dans la vue, prend son deroulement (Vue.cast, flm.cast_timeline) et le traduit en blocs du Scene
Creator (scenes_creees.py), que l'utilisateur modifie ensuite librement :
- animations a la suite : un bloc chacune ; la meme en boucle : un seul bloc ; attentes debout du jeu (idle_male, idle_male_half1,
  idle_male_half2) reunies ; trajets a la suite avec la meme demarche : un seul trajet a plusieurs points ;
- gestes a plusieurs : bloc du meneur (emplacement 0) et de ses partenaires ; un personnage dont le meneur n'est pas la garde
  son emplacement (champ place) ;
- visages, regards, hauteurs, pieces du decor, petits sauts de place : champs du bloc (scenes_creees._du_jeu) ;
- accessoires portes ou poses : tenus (accessoires_creees.py) ; effets : evenements ;
- animaux et vehicules (etape 7) : betes ; un vehicule est mene par les gestes de son conducteur, comme dans le jeu, chaque geste dit
  dans lequel il se joue (champ vehicule, "libre" : a son instant exact) ; ses animations propres : ses blocs, ou origine s'il roule ;
- plans de camera, etat du decor, effets orientes, sang : champ origine, lu tel quel par Vue.cast_creee.
Pas repris : objets animes par la scene elle-meme qui ne sont pas des vehicules, soucoupes (dits a l'utilisateur).

    python partir_du_jeu.py k P      ecart entre des scenes du jeu et leur conversion (1 scene sur 29 x P, a partir de la k-ieme)
"""
import collections, copy, json, math, re, uuid
import creer, evenements_crees, flm, langues, machinima as m, scenes_creees, vehicules_crees, vue3d

ATTENTES = {"idle_male.anm", "idle_male_half1.anm", "idle_male_half2.anm"}
TOUT = flm.ALL_DECOR


def _id():
    return uuid.uuid4().hex[:8]


def _tour(nom, entries):
    return max((flm.clip_ticks(nom, entries) - 1) * 0.1, 0.1)


def _depart(pas):
    """(x, y, cap) d'un personnage au debut d'un pas."""
    if "trajet" in pas:
        p = pas["trajet"]
        return p[0][0], p[0][1], next((math.atan2(q[1] - p[0][1], q[0] - p[0][0]) for q in p[1:] if math.dist(q[:2], p[0][:2]) > 1e-3), pas["cap"])
    return scenes_creees._lieu({"deplacement": (0, 0, 0, 0), **pas}, 0)


def _suite(a, b):
    """Vrai si le pas b repart d'ou finit le pas a, sans trou de temps."""
    if abs(b["debut"] - a["fin"]) > 1e-3:
        return False
    (x, y, h), (u, v, w) = scenes_creees._fin({"deplacement": (0, 0, 0, 0), **a}), _depart(b)
    return math.dist((x, y), (u, v)) < 0.02 and abs(scenes_creees._ecart_angle(h, w)) < 0.03


def _couper(p, part):
    """Debut d'une courbe de Bezier, jusqu'a la fraction `part` de sa longueur (de Casteljau)."""
    pts = [scenes_creees._bezier(p, i / 200) for i in range(201)]
    cum = [0.0]
    for a, b in zip(pts, pts[1:]):
        cum.append(cum[-1] + math.dist(a, b))
    t = next((i for i, v in enumerate(cum) if v >= part * cum[-1]), 200) / 200
    mix = lambda a, b: [x + (y - x) * t for x, y in zip(a, b)]
    a, b, c = mix(p[0], p[1]), mix(p[1], p[2]), mix(p[2], p[3])
    d, e = mix(a, b), mix(b, c)
    return [list(p[0]), a, d, mix(d, e)]


def _pas_utiles(steps, duree):
    """Pas joues pendant la prise ; chacun dure jusqu'au suivant."""
    steps = [dict(p) for p in steps if p["debut"] < duree - 0.02 and "position" in p or "trajet" in p and p["debut"] < duree - 0.02]
    for n, p in enumerate(steps):
        # Trou d'une image entre deux animations : la derniere pose est tenue (flm "tenu").
        p["jusque"] = steps[n + 1]["debut"] if n + 1 < len(steps) else min(max(p["fin"], p["debut"] + 0.1), duree)
        # Trajet que la fin de la prise interrompt : seulement le chemin parcouru.
        if "trajet" in p and p["fin"] > p["jusque"] + 0.02:
            p["trajet"] = _couper(p["trajet"], (p["jusque"] - p["debut"]) / (p["fin"] - p["debut"]))
    return [p for p in steps if p["jusque"] > p["debut"] + 0.04]


def _equipes(lignes, fiches):
    """{(role, rang du pas): (meneur, {role: emplacement})} des gestes joues ensemble : meme animation, meme instant, meme noeud."""
    noeuds = collections.defaultdict(list)
    for r, steps in enumerate(lignes):
        for n, p in enumerate(steps):
            if "trajet" not in p and len(fiches.get(p["animation"], {}).get("g") or []) > 1:
                noeuds[p["animation"], round(p["debut"], 2), round(p["position"][0], 2), round(p["position"][1], 2), round(p["cap"], 2)].append((r, n, p))
    out = {}
    for (anim, *_), membres in noeuds.items():
        places = {p["emplacement"]: r for r, _, p in membres}
        fins = [p["jusque"] for _, _, p in membres]
        # Un partenaire qui part avant les autres : chacun joue sa part seul (champ place), aux instants exacts.
        if len(membres) > 1 and len(places) == len(membres) and 0 in places and set(places) <= set(fiches[anim]["g"]) and max(fins) - min(fins) < 0.05:
            for r, n, p in membres:
                out[r, n] = places[0], {q: x for x, q in places.items()}
    return out


def _regulier(segs):
    """Vrai si ces troncons, parcourus d'une seule allure, passent a leurs jointures a moins de 10 cm de l'instant du jeu."""
    longs, t0, t1 = [scenes_creees._longueur(q["trajet"]) for q in segs], segs[0]["debut"], segs[-1]["jusque"]
    v, fait = sum(longs) / max(t1 - t0, 0.1), 0.0
    for long, q in zip(longs, segs[1:]):
        fait += long
        if abs((q["debut"] - t0) * v - fait) > 0.1:
            return False
    return True


def _blocs(r, steps, equipes, entries, fiches, vises, gestes):
    """Blocs d'un role. vises : ou chacun commence ; gestes : bloc du meneur de chaque geste a plusieurs, par (meneur, instant)."""
    out, n = [], 0
    while n < len(steps):
        p, nom = steps[n], steps[n]["animation"]
        b = {"id": _id(), "fondu": round(min(2.0, max(0.0, p.get("fondu", 0.2) or 0.0)), 2)}
        fin, k = p["jusque"], n + 1
        equipe = equipes.get((r, n))
        if "trajet" in p:
            v = scenes_creees.allure(fiches.get(nom, {"n": 0}))
            segs = [p]
            while k < len(steps) and "trajet" in steps[k] and steps[k]["animation"] == nom and _suite(segs[-1], steps[k]) and _regulier(segs + [steps[k]]) and len(segs) < scenes_creees.POINTS_MAX:
                segs.append(steps[k])
                k += 1
            fin = segs[-1]["jusque"]
            long, duree = sum(scenes_creees._longueur(q["trajet"]) for q in segs), round(fin - p["debut"], 2)
            if long < 0.05:
                v, segs = 0.0, []
            b.update(type="trajet", animation=nom, points=[[round(x, 3) for x in q["trajet"][3][:2]] for q in segs], pivot=False, vitesse=1.0,
                     courbes=[[[round(x, 4) for x in c[:2]] for c in q["trajet"]] for q in segs])
            if v and scenes_creees.VITESSES[0] <= long / duree / v <= scenes_creees.VITESSES[1]:
                b["vitesse"] = round(long / duree / v, 4)
            else:
                b["duree"] = duree
            if p.get("emplacement") and p["emplacement"] < fiches.get(nom, {"n": 0})["n"] or nom in fiches and not scenes_creees.seul(fiches[nom]):
                b["place"] = p.get("emplacement") or 0
            if not segs or v and "duree" in b or nom not in fiches:
                # Sur place, ou demarche a une vitesse impossible : l'animation jouee la.
                b = {"id": b["id"], "fondu": b["fondu"], "animation": nom, "duree": duree, "boucle": True, **({"place": p.get("emplacement") or 0} if p.get("emplacement") else {}), **({} if nom in fiches else {"hors": True})}
        else:
            tour = _tour(nom, entries)
            meme = lambda a, q: (q["animation"] == a["animation"] or {a["animation"], q["animation"]} <= ATTENTES) and "trajet" not in q and q.get("emplacement", 0) == p.get("emplacement", 0) \
                and _suite(a, q) and equipes.get((r, k)) == equipe and q.get("decor") == p.get("decor") and bool(q.get("interpole")) == bool(p.get("interpole"))
            entier = lambda q: abs(q["jusque"] - q["debut"] - _tour(q["animation"], entries)) < 0.02
            while k < len(steps) and entier(steps[k - 1]) and meme(steps[k - 1], steps[k]) and (not equipe or all(_continue(lignes_de, equipes, steps[k]) for lignes_de in gestes["suites"](equipe, steps[k]))):
                k += 1
            fin = steps[k - 1]["jusque"]
            duree = round(fin - p["debut"], 2)
            if nom in ATTENTES and k > n + 1:
                nom = "idle_male.anm"
            b.update(animation=nom, duree=None if k == n + 1 and abs(duree - fiches.get(nom, {"d": 0})["d"]) < 0.01 else duree, boucle=k > n + 1 or bool(fiches.get(nom, {}).get("b")) and duree <= tour + 0.01)
            if equipe and equipe[0] == r:
                b.update(type="groupe", venir=False)
                gestes[r, round(p["debut"], 2)] = b["id"]
            elif equipe:
                b.pop("duree"), b.pop("boucle"), b.pop("animation")
                b.update(type="partenaire", meneur=(equipe[0], round(p["debut"], 2)), place=p["emplacement"])
            elif nom not in fiches:
                b.update(hors=True, duree=duree, **({"place": p["emplacement"]} if p.get("emplacement") else {}))
            elif p.get("emplacement") or not scenes_creees.seul(fiches[nom]):
                b["place"] = p.get("emplacement") or 0
            if p.get("interpole"):
                b["hauteur"] = round(p["position"][2], 3)
            if evenements_crees.pieces_du_geste(nom, entries):
                b["masque"] = "%x" % (int(p.get("decor", TOUT)) & TOUT)
                if b.get("type") != "partenaire":
                    b["porte"] = {"aller": False}
        if b.get("type") != "partenaire":
            x, y, h = _depart(p)
            vises[b["id"]] = (p["position"][0], p["position"][1], p["cap"]) if b.get("type") == "groupe" else (x, y, None if b.get("type") == "trajet" else h)
        out.append((p["debut"], b))
        n = k
    return out


def _continue(steps, equipes, q):
    return any(x["animation"] == q["animation"] and abs(x["debut"] - q["debut"]) < 0.01 for x in steps)


def _humeurs(suite, premier, roles):
    """Visages (humeur de la scene) et regards du premier pas, ranges dans le bloc en cours a leur instant."""
    def bloc(t):
        return next(((d, b) for d, b in reversed(suite) if d <= t + 1e-3), suite[0])

    for v in premier.get("visages") or []:
        if len(v) == 4:          # 5e champ : visage porte par l'animation elle-meme, rejoue par scenes_creees.humeurs
            d, b = bloc(v[0])
            b.setdefault("visages", []).append([round(v[0] - d, 3), *v[1:]])
    for t, cible, duree, drapeaux in premier.get("regards") or []:
        d, b = bloc(t)
        if cible and "role" in cible:
            cible = {"role": roles[cible["role"]]} if cible["role"] in roles else None
        b.setdefault("regards", []).append([round(t - d, 3), cible, duree, drapeaux])


def _ensemble(suites, humains):
    """Un cavalier et son cheval qui suivent la meme courbe : un seul trajet, l'animal en partenaire."""
    for suite in suites[humains:]:
        for d, b in suite:
            if b.get("type") != "trajet" or not b.get("place"):
                continue
            meneur = next((c for autre in suites[:humains] for t, c in autre if c.get("type") == "trajet" and c.get("place") == 0 and c["animation"] == b["animation"] and abs(t - d) < 0.02
                           and len(c["points"]) == len(b["points"]) and c.get("duree") == b.get("duree") and abs(c["vitesse"] - b["vitesse"]) < 0.002
                           and all(math.dist(p, q) < 0.02 for p, q in zip(c["points"], b["points"]))), None)
            if meneur:
                meneur["venir"] = False
                garde = {"id": b["id"], "fondu": b["fondu"], "type": "partenaire", "de": meneur["id"], "place": b["place"]}
                b.clear(), b.update(garde)
    for suite in suites[:humains]:
        for _, c in suite:
            if c.get("type") == "trajet" and "venir" in c:
                del c["place"]


def _vehicules(props, suites, ids, entries, sol, fiches):
    """(betes, champs d'origine, {objet du jeu: vehicule}) : sa place de depart d'apres le premier geste qui le porte."""
    betes, garde, vers, liens = [], {"propres": {}, "masques": {}, "altitudes": {}}, {}, {}
    for p in props:
        mesh = (p.get("mesh") or "").lower()
        f = vehicules_crees.fiche(mesh, entries) if "noeud_place" in p and mesh in entries else None
        if not f or p["objet"] in vers or len(betes) >= scenes_creees.BETES_MAX:
            continue
        m = None
        for s in sorted((p.get("pas") or []) + ([] if p.get("pas") else p.get("propres") or []), key=lambda s: s["debut"]):
            piste = vehicules_crees.coque(s["animation"], mesh, entries)
            if piste is not None and not s.get("emplacement"):
                x, y, h = _depart(s)
                m = vehicules_crees.matrice(x, y, 0.0, h) @ piste[0]
                break
        repos = p.get("place_repos") or p.get("repos")
        if m is None and repos:
            m = vehicules_crees.matrice(repos[0], repos[1], repos[2] - sol(repos[0], repos[1]), repos[3] if len(repos) > 3 else 0.0)
        if m is None:
            continue
        (cx, cy), ident = f["centre"], _id()
        x, y, h, cap = float(m[0, 0] * cx + m[0, 1] * cy + m[0, 3]), float(m[1, 0] * cx + m[1, 1] * cy + m[1, 3]), float(m[2, 3]), vehicules_crees.plan(m)[3] + f["avant"]
        b = {"id": ident, "nom": "", "espece": "vehicule", "mesh": mesh, "position": [round(x, 3), round(y, 3)], "angle": round(math.degrees(cap) % 360, 2), "blocs": [], **({"hauteur": round(h, 2)} if h > 0.05 else {})}
        betes.append(b)
        vers[p["objet"]] = ident
        for s in (p.get("pas") or []) + (p.get("autres") or []):
            if s.get("porteur") is not None and s["porteur"] < len(ids):
                liens.setdefault((s["porteur"], round(s["debut"], 1)), []).append((ident, f["coque"]))
        if p.get("masque"):
            garde["masques"][ident] = p["masque"]
        if p.get("altitude"):
            garde["altitudes"][ident] = p["altitude"]
        garde["propres"][ident] = [{"debut": q["debut"], "fin": q["fin"], "animation": q["animation"]} for q in p.get("propres") or []]
    menes = set()
    for r, suite in enumerate(suites[:len(ids)]):
        for d, b in suite:
            coque = fiches.get(b.get("animation"), {}).get("h")
            if not coque:
                continue
            ident = next((i for i, c in liens.get((r, round(d, 1)), []) if c == coque[0]), None)
            b["vehicule"] = {"id": ident, "aller": False, "libre": True} if ident and not b.get("place") else {"aucun": True}
            if ident and (coque[3] or b.get("type") == "trajet"):
                menes.add(ident)
    for b in betes:
        propres = garde["propres"].pop(b["id"])
        if b["id"] in menes or any(fiches.get(q["animation"], {}).get("e") != "vehicule" for q in propres):
            if propres:
                garde["propres"][b["id"]] = propres
            continue
        t = 0.0
        for q in sorted(propres, key=lambda q: q["debut"]):
            dernier = b["blocs"][-1] if b["blocs"] else None
            if dernier and dernier.get("animation") == q["animation"] and abs(q["debut"] - t) < 0.05:
                dernier["duree"], dernier["boucle"] = round(dernier["duree"] + q["fin"] - t, 2), True
            else:
                if q["debut"] > t + 0.05:
                    b["blocs"].append({"id": _id(), "type": "attente", "duree": round(q["debut"] - t, 2)})
                b["blocs"].append({"id": _id(), "animation": q["animation"], "duree": round(q["fin"] - max(0.0, q["debut"]), 2), "boucle": False})
            t = max(t, q["fin"])
    return betes, garde, vers


def _accessoires(props, suites, ids, entries, sol, repris):
    """(tenus, modeles laisses de cote, {objet du jeu: tenu})."""
    tenus, laisses, vers = [], [], {}
    for p in props:
        mesh = (p.get("mesh") or "").lower()
        if not mesh or mesh not in entries or p["objet"] in vers or p["objet"] in repris:
            continue
        pas = [s for s in p.get("pas") or [] if s.get("porteur") is not None]
        if "noeud_place" in p or p.get("propres") or not pas and not p.get("repos") or len(mesh) > 60:
            if "noeud_place" in p or p.get("propres"):
                laisses.append(mesh)
            continue
        t = {"id": _id(), "mesh": mesh, "prises": [], "avant": "auto", "entre": "auto", "apres": "auto"}
        repos = p.get("repos")
        if repos:
            t["place"] = [round(repos[0], 3), round(repos[1], 3), round(repos[2] - sol(repos[0], repos[1]), 3), round(math.degrees(repos[3] if len(repos) > 3 else 0.0), 1)]
        dernier = None
        for s in sorted(pas, key=lambda s: s["debut"]):
            if s["porteur"] == dernier or s["porteur"] >= len(ids):
                continue
            dernier = s["porteur"]
            prise = {"role": ids[dernier]}
            if t["prises"]:
                prise["de"] = next((b["id"] for d, b in reversed(suites[dernier]) if d <= s["debut"] + 0.02), suites[dernier][0][1]["id"])
            t["prises"].append(prise)
        if pas and not t["prises"]:
            continue             # porte par quelqu'un qui n'est pas dans la scene
        if t["prises"] and repos and min(s["debut"] for s in pas) > 0.3:
            t["avant"] = "place"
        vers[p["objet"]] = t["id"]
        tenus.append(t)
    return tenus, laisses, vers


def _decor(brut, effets, sous_scenes, entries):
    """(evenements, pas_decor) : effets simples modifiables ; ce que le decor joue tout seul (animations, morceaux caches, fond, filtre)
    et les effets orientes restent tels quels."""
    import effets as fx
    evs, garde, rates = [], [], 0
    for s in brut:
        if s.get("sous_scene") and s["sous_scene"] not in sous_scenes or "objet" in s:
            continue
        s = {k: v for k, v in s.items() if k != "sous_scene"}
        if "effet" not in s:
            garde.append(s)
            continue
        if re.match(r"blood_", s["effet"]):
            continue
        if s.get("vehicule") is not None:
            rates += 1
            continue
        lu = None if s["effet"].startswith("fire v3") else fx.command(s["effet"])
        if lu and (lu[2] is None or not fx.load(lu[0], entries)):
            continue
        nom = lu and lu[0].lower()
        if not lu or fx.normal_frame(s["effet"]) or nom + ".dds" in entries and "squib" in nom or len(evs) >= evenements_crees.EVENEMENTS_MAX:
            garde.append(s)
            continue
        evs.append({"id": _id(), "sorte": "effet", "nom": nom, "delai": s["debut"], "position": list(lu[2]), "angle": round(math.degrees(lu[1] - math.pi / 2) % 360, 1), "taille": 1.0, "duree": None})
    return evs, garde, rates


def _nommer(betes, entries):
    """Nom des animaux et des vehicules, comme ceux que la page ajoute : Cheval 1, Voiture 2..."""
    n = collections.Counter()
    for b in betes:
        f = vehicules_crees.fiche(b["mesh"], entries) if b["espece"] == "vehicule" else None
        famille = b["espece"] if not f else "navette" if b["mesh"].startswith("p_space") else {"carbody": "voiture", "vanbody": "camionnette", "heli_body": "helico", "stagecoach": "diligence"}[f["coque"]]
        n[famille] += 1
        b["nom"] = "%s %d" % (langues.t("creat.esp_" + famille), n[famille])


def convertir(vue, decor, court, figurants=True, decor_mod=None):
    """Scene creee tiree de la scene du jeu `court` (cle du catalogue sans son numero de decor) : (scene, rapport). rapport : {laisses
    [modeles], figurants (laisses faute de place), effets (laisses)}. La vue est rendue comme elle etait. Appeler sous vue.lock."""
    cle = "%03d_%s" % (m.set_id(decor), court)
    if cle not in creer.CATALOGUE["scenes"]:
        raise ValueError(cle)
    entries, avant = vue.entries, (vue.scene, vue.mesh, vue.flm)
    roles = flm.role_list(cle + ".flm", entries)
    principaux = [r for r, x in enumerate(roles) if x["sous_scene"] == 0]
    autres = [r for r, x in enumerate(roles) if x["sous_scene"]]
    pris = (principaux + (autres if figurants else []))[:scenes_creees.ROLES_MAX]
    acteurs = [{"role": r, "tete": t, "costume": c} for r, (t, c) in ((r, m.DEFAULT_ACTORS[i % len(m.DEFAULT_ACTORS)]) for i, r in enumerate(pris))]
    source = {"scene": court, "decor": decor, "modele": 1, "acteurs": acteurs, "objets": [], "reglages": {}, "accessoires": {}, **({"decor_mod": decor_mod} if decor_mod else {})}
    try:
        vue.open(source, creer.CATALOGUE["decors"][decor]["mesh"], cle + ".flm", browser=False)
        vue.garder_brut, vue.brut = True, None
        joue, brut = vue.cast(), vue.brut
        if brut:
            brut["joue"] = joue["deroulement"], joue["duree"], [a for a in joue["animaux"] if a["mesh"].lower() in {x for e in ("chien", "cheval", "vache") for x in scenes_creees.catalogue()["modeles"][e]}], joue["accessoires"]
        import acteurs as pose
        import msh
        sol_marche = pose.walk_floor(vue.sol_mesh(), entries)
        sol = lambda x, y: msh.floor_at(sol_marche, x, y) if sol_marche is not None else 0.0
    finally:
        vue.garder_brut = False
        vue.open(*avant, browser=False)
    if not brut:
        raise ValueError(cle)
    # Duree montree par la vue : prise du jeu, rallongee par les escaliers du logiciel (vue3d.ESCALIERS).
    fiches, duree = scenes_creees.catalogue()["fiches"], joue["duree"]
    especes = {x: e for e, noms in scenes_creees.catalogue()["modeles"].items() for x in noms if e != "vehicule"}
    animaux = [(a, especes[a["mesh"].lower()]) for a in joue["animaux"] if a["mesh"].lower() in especes][:scenes_creees.BETES_MAX]
    # Escaliers : la regle du logiciel depend de toute la scene (vue3d.emprunter_escaliers) ; si un role n'emprunte pas les memes que dans la
    # vue de la scene du jeu, il marche tout droit et on recommence.
    montees = lambda steps: [p["animation"] for p in steps if p.get("escalier") and p["debut"] < duree - 0.05]
    plats = set()
    for essai in range(2):
        # Un role qui prend un escalier sera retarde d'autant par scenes_creees.marcher : ce retard est retire de sa fin.
        retards = [max(0.0, vus[-1]["fin"] - steps[-1]["fin"]) if steps and vus and any(p.get("escalier") for p in vus) else 0.0 for steps, vus in zip(brut["pas"], joue["deroulement"])]
        lignes = [_pas_utiles(steps, max(0.1, duree - (retards[i] if i < len(retards) and i not in plats else 0.0))) for i, steps in enumerate(brut["pas"][:len(pris)])]
        lignes += [_pas_utiles(a["pas"], duree) for a, _ in animaux]
        equipes, ids, vises = _equipes(lignes, fiches), [_id() for _ in lignes], {}
        gestes = {"suites": lambda equipe, q: [lignes[x] for x in equipe[1]]}
        suites = [_blocs(r, steps, equipes, entries, fiches, vises, gestes) for r, steps in enumerate(lignes)]
        for suite in suites:
            for d, b in list(suite):
                if "meneur" in b:
                    b["de"] = gestes.get(b.pop("meneur"), "")
        _ensemble(suites, len(pris))
        betes, garde, engins = _vehicules(joue["accessoires"], suites, ids[:len(pris)], entries, sol, fiches)
        for i in plats:
            for _, b in suites[i]:
                if b.get("type") == "trajet":
                    b["plat"] = True
        par_role = {r: ids[i] for i, r in enumerate(pris)}
        gens, premiers = [], brut["pas"]
        for i, r in enumerate(pris):
            suite = suites[i]
            if suite:
                _humeurs(suite, premiers[i][0], par_role)
                x, y, h = _depart(lignes[i][0])
                debut = lignes[i][0]["debut"]
            else:
                place = joue["acteurs"][i]
                (x, y), h, debut = place["position"][:2], math.radians(place["angle"]), 0.0
            gens.append({"id": ids[i], "role": i, "nom": vue3d.role_name(roles, r), "tete": acteurs[i]["tete"], "costume": acteurs[i]["costume"], "position": [round(x, 3), round(y, 3)],
                         "angle": round(math.degrees(h) % 360, 2), "blocs": [b for _, b in suite], **({"debut": round(debut, 2)} if abs(debut) > 0.005 else {})})
        for n, (a, espece) in enumerate(animaux):
            i = len(pris) + n
            (x, y, h), debut = _depart(lignes[i][0]) if lignes[i] else (*a["position"][:2], math.radians(a["angle"])), lignes[i][0]["debut"] if lignes[i] else 0.0
            gens.append({"id": ids[i], "nom": "", "espece": espece, "mesh": a["mesh"].lower(), "position": [round(x, 3), round(y, 3)], "angle": round(math.degrees(h) % 360, 2),
                         "blocs": [b for _, b in suites[i]], **({"debut": round(debut, 2)} if abs(debut) > 0.005 else {})})
        gens += betes
        scene = {"creee": True, "scene": court, "decor": decor, "modele": 1, **({"decor_mod": decor_mod} if decor_mod else {})}
        scenes_creees.poser_roles(scene, gens)
        # Ecarts de place entre deux gestes (scenes_creees.jouer, vises), ranges dans les blocs.
        joueurs, _ = scenes_creees.jouer(scene, entries, vises)
        scenes_creees.poser_roles(scene, scenes_creees.tous(scene))
        autres_pas = {j.numero for j in joueurs if not j.espece and j.numero < len(joue["deroulement"]) and montees(j.steps) != montees(joue["deroulement"][j.numero])}
        if not autres_pas:
            break
        plats = autres_pas
    tenus, laisses, vers = _accessoires(joue["accessoires"], suites, ids[:len(pris)], entries, sol, engins)
    vers.update(engins)
    evs, pas_decor, rates = _decor(brut["decor"], joue["effets"], {roles[r]["sous_scene"] for r in pris} | {k for k in range(1, 60) if k not in {x["sous_scene"] for x in roles}}, entries)
    # Effets accroches a un vehicule (fumee des pneus, poussiere) : rendus tels quels, sur ce vehicule.
    suivent = [{**e, "vehicule": engins[e["vehicule"]]} for e in joue["effets"] if e.get("vehicule") is not None and e["vehicule"] in engins]
    rates = max(0, rates - len(suivent))
    for e in evs:
        e["position"][2] = round(e["position"][2] - sol(*e["position"][:2]), 3)
    _nommer(scene.get("betes") or [], entries)
    scenes_creees.poser_tenus(scene, tenus)
    scenes_creees.poser_evenements(scene, evs)
    plans = []
    for p in copy.deepcopy(joue["camera_jeu"]):
        suivi = p.pop("suivi", None)
        if suivi and suivi.get("acteur") is not None and suivi["acteur"] < len(pris):
            p["suivi"] = {**{k: v for k, v in suivi.items() if k in ("decalage",)}, "role": ids[suivi["acteur"]]}
        elif suivi and vers.get(suivi.get("accessoire")):
            p["suivi"] = {**{k: v for k, v in suivi.items() if k in ("decalage",)}, "tenu": vers[suivi["accessoire"]]}
        plans.append(p)
    scene["origine"] = {"scene": court, "camera": plans, "pas_decor": pas_decor, "sang": [{**e, "role": par_role[e["role"]]} for e in joue["effets"] if e.get("sang") and not e.get("geste") and e.get("role") in par_role],
                        "altitudes": {ids[i]: s[0]["altitude"] for i, s in enumerate(brut["pas"][:len(pris)]) if s and s[0].get("altitude")}}
    if suivent:
        scene["origine"]["effets_engins"] = suivent
    for cle_garde, valeurs in garde.items():
        if valeurs:
            scene["origine"][cle_garde] = {**scene["origine"].get(cle_garde, {}), **valeurs}
    laisses += [b["mesh"] for b in joue["animaux"] if b["mesh"].lower() not in especes]
    return scene, {"laisses": sorted(set(laisses)), "figurants": len(autres) - sum(r in autres for r in pris) if figurants else 0, "effets": rates}


def mesurer(k, P, secondes=30):
    """Ecart de place, de cap et d'animation entre des scenes du jeu et leur conversion."""
    import sys, time, traceback
    np = vehicules_crees.np
    import machinima_textes
    vue = vue3d.Vue(machinima_textes.load_texts())
    entries, decors, debut = vue.entries, {}, time.time()
    for d in creer.CATALOGUE["decors"]:
        try:
            decors.setdefault(m.set_id(d), d)
        except (KeyError, ValueError, TypeError):
            pass
    c, pires, rates = collections.Counter(), [], []
    sortes, places = collections.Counter(), collections.Counter()

    def lieu(steps, t):
        p = next((p for p in reversed(steps) if p["debut"] <= t + 1e-6), steps[0])
        f = min(1.0, max(0.0, (t - p["debut"]) / max(p["fin"] - p["debut"], 0.01)))
        if "trajet" in p:
            pts = [scenes_creees._bezier(p["trajet"], i / 60) for i in range(61)]
            cum = [0.0]
            for a, b in zip(pts, pts[1:]):
                cum.append(cum[-1] + math.dist(a, b))
            i = next((i for i, v in enumerate(cum) if v >= f * cum[-1] - 1e-9), 60)
            return p, pts[i][0], pts[i][1], None
        return (p, *scenes_creees._lieu({"deplacement": (0, 0, 0, 0), **p}, f))

    choix = sorted(creer.CATALOGUE["scenes"])[k * 29::P * 29]
    if len(sys.argv) > 3:
        choix = [n for n in sorted(creer.CATALOGUE["scenes"]) if re.search(sys.argv[3], n)][k::P]
    for nom in choix:
        if time.time() - debut > secondes:
            break
        decor = decors.get(int(nom[:3]))
        if decor is None:
            continue
        try:
            vue.garder_brut = False
            scene, rapport = convertir(vue, decor, nom[4:])
            jeu_animaux, jeu_objets = vue.brut["joue"][2:4]
            vus = scenes_creees.derouler(scene, entries, True)
            vue.open(scene, creer.CATALOGUE["decors"][decor]["mesh"], None, browser=False)
            joue = vue.cast()
            acteurs = [{"role": r, "tete": a["tete"], "costume": a["costume"]} for r, a in enumerate(scene["acteurs"])]
        except Exception:
            rates.append((nom, traceback.format_exc().strip().splitlines()[-3:]))
            continue
        # Compare a ce que la vue montre de la scene du jeu (escaliers du logiciel compris).
        brut = {"pas": vue.brut["joue"][0], "duree": vue.brut["joue"][1]}
        c["scenes"] += 1
        c["laisses"] += len(rapport["laisses"])
        c["duree>0,15"] += abs(vus[1] - max(1.0, brut["duree"])) > 0.15
        for a in scene["acteurs"]:
            sortes.update((b.get("type") or ("hors" if b.get("hors") else "simple")) + ("+saut" if b.get("saut") else "") for b in a["blocs"])
        # Vehicules : leur place d'apres le dernier geste commence du jeu, et dans la scene creee.
        engins = [j for j in vus[3] if j.espece == "vehicule"]
        for v, p in zip(engins, [p for p in jeu_objets if "noeud_place" in p]):
            c["vehicules"] += 1
            t = 0.0
            while t < brut["duree"]:
                s = next((s for s in sorted(p.get("pas") or [], key=lambda s: -s["debut"]) if s["debut"] <= t and t <= s["fin"] and not s.get("emplacement") and vehicules_crees.coque(s["animation"], v.acteur["mesh"], entries) is not None), None)
                if s:
                    piste, tour = vehicules_crees.coque(s["animation"], v.acteur["mesh"], entries), _tour(s["animation"], entries)
                    _, x, y, h = lieu([s], t)
                    if h is None:
                        h = scenes_creees.sur_trajet(s["trajet"], min(1.0, (t - s["debut"]) / max(s["fin"] - s["debut"], 0.01)))[2]
                    k0 = ((t - s["debut"]) / tour) % 1.0 if "trajet" in s else min(1.0, (t - s["debut"]) / tour)
                    a = vehicules_crees.matrice(x, y, 0.0, h) @ vehicules_crees.a_la_pose(piste, k0)
                    b = v.lieu(t)
                    loin = float(np.linalg.norm(a[:2, 3] - b[:2, 3]))
                    c["v instants"] += 1
                    c["v>5cm"] += loin > 0.05
                    c["v>30cm"] += loin > 0.3
                    if loin > 0.3:
                        pires.append((round(loin, 2), nom, "vehicule " + v.acteur["mesh"], round(t, 1), s["animation"], s.get("porteur")))
                t += 0.25
        c["animaux"] += len(jeu_animaux)
        for r, (jeu, cree) in enumerate(zip([*brut["pas"][:len(scene["acteurs"])], *[a["pas"] for a in jeu_animaux]], vus[0])):
            jeu = [p for p in jeu if p["debut"] < brut["duree"] - 0.02]
            if not jeu:
                continue
            if not cree:
                rates.append((nom, r, "vide"))
                continue
            t = max(0.0, jeu[0]["debut"])
            while t < brut["duree"]:
                a, b = lieu(jeu, t), lieu(cree, t)
                loin = math.dist(a[1:3], b[1:3])
                c["instants"] += 1
                c["place>5cm"] += loin > 0.05
                c["place>30cm"] += loin > 0.3
                if a[3] is not None and b[3] is not None and abs(scenes_creees._ecart_angle(a[3], b[3])) > 0.1:
                    c["cap"] += 1
                autre = a[0]["animation"] != b[0]["animation"] and not {a[0]["animation"], b[0]["animation"]} <= ATTENTES and "stairs" not in b[0]["animation"]
                c["anim"] += autre
                if a[0].get("emplacement", 0) != b[0].get("emplacement", 0) and not autre:
                    c["emplacement"] += 1
                    places[a[0]["animation"], a[0]["emplacement"], b[0]["emplacement"], scenes_creees.catalogue()["fiches"].get(a[0]["animation"], {}).get("n")] += 1
                if loin > 0.3 or autre:
                    pires.append((round(loin, 2), nom, r, round(t, 1), a[0]["animation"], b[0]["animation"]))
                t += 0.25
    print(c.most_common(), "\n", sortes.most_common(), "\n", places.most_common(8))
    vus = set()
    for x in sorted(pires, key=lambda x: -x[0]):
        if x[1:3] not in vus and len(vus) < 12:
            vus.add(x[1:3])
            print(x)
    for x in rates[:8]:
        print("RATE", x)


if __name__ == "__main__":
    import sys
    mesurer(int(sys.argv[1]) if len(sys.argv) > 1 else 0, int(sys.argv[2]) if len(sys.argv) > 2 else 1)
