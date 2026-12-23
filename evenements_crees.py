"""Evenements d'une scene creee (Scene Creator, etape 5, 2026-12-22) : effets, sons et pieces du decor (portes).

Champ "evenements" de la scene (scenes_creees.py) :
    {id, sorte, delai (secondes), lien? {bloc, quand debut / fin}, ...}
Sans lien, delai compte depuis le debut de la scene ; avec, depuis le debut ou la fin de ce bloc (il suit donc la scene quand on
change une duree avant lui ; delai negatif : un peu avant). Le debut d'un geste a plusieurs est celui du geste, une fois tous en place.
    effet  {nom (effets.py, ou "feu" : le feu anime du jeu), position [x, y, hauteur au-dessus du sol], angle (degres), taille,
            duree (None : jusqu'a la fin), role + point (POINTS) : l'effet suit ce point du corps}
    son    {nom (declencheur des banques du jeu ; META_SEX_X : voix du role), volume, duree (None : une fois ; sinon il recommence), role, position}
           ni role ni position : entendu partout, au meme volume
    porte  {piece (noeud du decor), ouverture (en % du mouvement que le jeu donne a cette piece ; 0 : fermee), duree du mouvement}

Portes et gestes : une animation d'acteur a souvent la piste d'une porte (door_sa_). Le jeu la donne a toutes les pieces de ce nom
que la scene permet (acteurs.actor_set_tracks) ; ici, CHOIX DU LOGICIEL, a celle du bloc (porte.piece), sinon a la plus proche du
personnage, a moins de PORTEE metres. pieces_decor.json (pieces_decor.py) : mouvement de chaque piece et place du personnage
devant elle pour chaque geste, releves dans les scenes du jeu.
"""
import copy, functools, hashlib, json, math, os, re, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
EVENEMENTS_MAX = 80
PORTEE = 3.0      # metres (choisi)
SORTES = ("effet", "son", "porte")
# Points du corps qu'un effet peut suivre : os du squelette du jeu (main droite 8, gauche 16 : voir accessoires_creees).
POINTS = {"corps": 2, "tete": 4, "main_d": 8, "main_g": 16, "sol": -1, "avant": 2, "arriere": 2}      # avant, arriere : vehicules seulement
HAUTEURS = {"chien": 0.4, "cheval": 1.2, "vache": 1.0}      # milieu du corps, en metres (choix du logiciel)
FEU = "feu"


# ----- Effets du jeu proposes -----
# Familles par mots du nom (choix du logiciel), la premiere qui convient. Les effets reduits pour les maquettes (_min, _mid) sont a part.
FAMILLES = (
    ("maquettes", r"_(min|mid|miniature)|mini_|mid$|_mid_|_min_"),
    ("armes", r"muzzle|squib|laser|bullet|rocket|impact|grenade$|pass_laser"),
    ("explosions", r"explo|explsn|atomic|artillery|grenade"),
    ("eau", r"rain|water|shower|sprinkler|gutter|hose|petrol|extinguisher"),
    ("vent", r"wind|leaf|leaves|litter|ddraft|downdraft"),
    ("fumee", r"smoke|steam|dust|bdraft"),
    ("feu", r"fire|blaze|burn|flare|lighter|feu"),
    ("lumieres", r"light|flare|globe|plasma|electric|sensei"),
    ("espace", r"space|spce|mum"),
    ("debris", r"glass|rock|mud|sparks|spark|fender"),
)


def famille(nom):
    return next((f for f, rx in FAMILLES if re.search(rx, nom)), "autres")


@functools.lru_cache(maxsize=1)
def _noms_effets():
    import analyse_lib
    return sorted({n.rsplit(".", 1)[0].lower() for n in analyse_lib.pak_entries() if n.lower().endswith((".par", ".mfx"))})


def liste_effets(entries):
    """[{nom, famille, vignette, photo}] des effets que la vue sait dessiner."""
    import effets, vignettes
    out = [{"nom": FEU, "famille": "feu"}]
    for n in _noms_effets():
        if n.startswith("test_") or not effets.load(n, entries):
            continue
        out.append({"nom": n, "famille": famille(n)})
    for e in out:
        e["vignette"] = vignettes.adresse("effets", e["nom"])
        e["photo"] = vignettes.cle("effets", e["nom"])
    return out


# ----- Sons du jeu proposes -----
# Sons de l'interface du jeu (menus, editeur, studio) : laisses de cote.
INTERFACE = re.compile(r";|MOUSE|STATUS|^(HUD|ADVMOVIE|AWARDS_S|MM_|UI|PIP|PLACE|PICKUP_(ASSET|BLANK|GENERIC|INFO|CHAR|INITIAL)|BUILD|FRONTEND|LEAGUE|STUDIOLEAGUE|RELEASE_|STAR_CHARTS|LOGO|GAME_START|LIFETIME|"
                       r"FEEDBACK|FILM_RELEASE|PROJECT|PR_COMPLETE|SHOOTING_|STUNT_(FAIL|SUCCESS)|CHECKBOX|SLIDER|TIMELINE|TRAILEREDITOR|TE_|NR_|HIGHLIGHT|SCREENSHOT|BUILDING_|FANFARE)")
FAMILLES_SONS = (
    ("voix", r"^META_SEX_|HUBUB|CROWD|CHEER|BOOING|PROTEST|SCREAM|LAUGH|MUMBLE|HAILING"),
    ("armes", r"^(GUN|PISTOL|ROCKET|GRENADE|BULLETS|SHELL|MISSILE|CATAPULT)|EXPLOSION|LASER|DEATH_RAY"),
    ("coups", r"PUNCH|^BASHING|BODY|HIT|SLAP|STAB|AXE|BONE|CRASH|SMASH|BREAK|BANG|IMPACT|FACESLAP|SPADE|CRUNCH"),
    ("pas", r"FOOT|CRAWL|SKID"),
    ("portes", r"DOOR|LOCK|HATCH|CUPBOARD|ELEVATOR|MAILBOX|CURTAIN|SAFE|CHEST_OPEN|^TRAILER|KEYS"),
    ("vehicules", r"^(CAR|HELI|SUBWAY|SPACE|FLYING)|SIREN|MOTOR|ENGINE|SHIP"),
    ("feu_eau", r"FIRE|FLAME|RAIN|THUNDER|WATER|SPLASH|SHOWER|TAP|FOUNTAIN|WIND_|BACKDRAFT|HOSE|EXTINGUISH|TOILET|POUR|DIRT"),
    ("animaux", r"DOG|HORSE|WOLF|CLUCK|MONSTER|ZOMBIE|GORILLA|ALIEN|MARSH"),
    ("telephone", r"PHONE|MOBILE|MOTOROLA|RADIO|TV|ALARM|BELL|CAMERA|COMPUTER|KEYBOARD|TYPEWRITER|MICROWAVE|BUTTON|SWITCH|BEEP|SCANNER|TANNOY|BUZZ|CPR|ATM|VEND|PINBALL"),
)


@functools.lru_cache(maxsize=1)
def liste_sons():
    """[{nom, famille, banque, i, duree, boucle, variantes}] : un par declencheur ; les voix (X_MALE_n, X_FEMALE_n) en un seul nom META_SEX_X."""
    import ambiance
    noms, voix = set(), set()
    for b in ambiance.BRUITAGES:
        for n in ambiance._banque(b)[2]:
            if INTERFACE.search(n):
                continue
            m = re.fullmatch(r"(.+)_(MALE|FEMALE)_\d+", n)
            if m:
                voix.add(m.group(1))
            else:
                noms.add(n)
    out = []
    for n in sorted(noms) + ["META_SEX_" + v for v in sorted(voix)]:
        exemple = n if not n.startswith("META_SEX_") else next((n[9:] + s for s in ("_MALE_1", "_FEMALE_1", "_MALE_2", "_FEMALE_2") if ambiance.declencheur(n[9:] + s)), "")
        trouve = ambiance.declencheur(exemple)
        if not trouve:
            continue
        f = ambiance.fiche(trouve[0], trouve[1][0])
        out.append({"nom": n, "famille": next((k for k, rx in FAMILLES_SONS if re.search(rx, n)), "autres"), "banque": trouve[0], "i": trouve[1][0],
                    "duree": round(f["duree"] / (f["hauteur"] or 1), 1), "boucle": f["boucle"], "variantes": len(trouve[1])})
    return out


@functools.lru_cache(maxsize=1)
def _durees_sons():
    return {s["nom"]: max(s["duree"], 0.1) for s in liste_sons()}


def titre(nom):
    """Nom lisible d'un effet ou d'un son, dans la langue du logiciel."""
    import langues, mots_jeu
    return mots_jeu.titre(nom, langues.choisie())


# ----- Pieces du decor -----
@functools.lru_cache(maxsize=1)
def releve():
    try:
        with open(os.path.join(HERE, "pieces_decor.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"decors": {}, "gestes": {}}


_PIECES = {}


def pieces(mesh, entries):
    """{noeud: {nom, repos (matrice 4 x 4), place [x, y, z] (milieu de la piece), mouvement}} des pieces mobiles (_sa_) d'un decor."""
    import numpy as np
    import acteurs
    cle = (mesh or "").lower()
    if cle not in _PIECES:
        out = {}
        try:
            _, batches, index, _, _ = acteurs.prop_nodes(mesh, entries)
            _, _, binds, names = acteurs.set_nodes(mesh, entries)
            connus = releve()["decors"].get(cle, {})
            for i, n in enumerate(names):
                if "_sa_" not in n:
                    continue
                lots = [b["positions"] for b, k in zip(batches, index) if k == i and len(b["positions"])]
                if not lots:
                    continue
                pts = np.concatenate(lots)
                milieu, repos = (pts.min(0) + pts.max(0)) / 2, np.asarray(binds[i], float)
                # Sommets ranges dans le repere du decor (le noeud ne les deplace pas au repos).
                mouvement = connus.get(str(i), {}).get("mouvement")
                out[i] = {"nom": n, "repos": repos, "place": [round(float(v), 3) for v in milieu], "taille": [round(float(v), 2) for v in pts.max(0) - pts.min(0)],
                          "mouvement": mouvement or {"tourne": [0.0, 0.0, 1.0], "angle": 90.0}, "connu": bool(mouvement)}
        except (KeyError, ValueError, IndexError, TypeError):
            out = {}
        _PIECES[cle] = out
    return _PIECES[cle]


AUTRE_BATTANT = (("doorl", "doorr"), ("ltrapdoor", "rtrapdoor"), ("door1", "door2"), ("door3", "door4"), ("door5", "door6"))


def jumelle(i, toutes):
    """Second battant d'une porte double (nom symetrique, a moins de 4 m), ou None : ils s'ouvrent ensemble."""
    for a, b in AUTRE_BATTANT:
        for x, y in ((a, b), (b, a)):
            if x in toutes[i]["nom"]:
                nom = toutes[i]["nom"].replace(x, y)
                l = sorted((math.dist(q["place"], toutes[i]["place"]), k) for k, q in toutes.items() if q["nom"] == nom)
                return l[0][1] if l and l[0][0] < 4 else None
    return None


def liste_pieces(mesh, entries):
    """Pour la page : [{piece, jumelle, nom, sorte, n (rang parmi celles de cette sorte), place, main}]. main : on peut l'ouvrir a la
    main (mouvement releve dans le jeu, ou porte qui tourne sur ses gonds) ; les autres (chaises, tables...) ne servent qu'aux gestes.
    Porte double : une seule ligne."""
    toutes, out, vues, rangs = pieces(mesh, entries), [], set(), {}
    for i, p in sorted(toutes.items()):
        porte = re.match(r"(locker)?door", p["nom"])
        if i in vues:
            continue
        if not (p["connu"] or porte) or re.match(r"chair|dumpster_|fragment|stick|plank", p["nom"]):
            sorte = re.sub(r"_+", " ", p["nom"].replace("_sa_", "").replace("off_", "")).strip()
            rangs[sorte] = rangs.get(sorte, 0) + 1
            out.append({"piece": i, "nom": p["nom"], "sorte": sorte, "n": rangs[sorte], "place": p["place"], "main": False})
            continue
        j = jumelle(i, toutes)
        vues |= {i, j}
        nom = p["nom"]
        sorte = next((s for s, rx in (("trappe", "trapdoor"), ("double", "door") if j is not None else ("", "^$"), ("casier", "locker"), ("glissante", "sliding|^sdoor"), ("porte", "door"), ("boite", "postbox"),
                                      ("abattant", "flap|hatch"), ("couvercle", "lid")) if re.search(rx, nom)), "piece")
        rangs[sorte] = rangs.get(sorte, 0) + 1
        q = toutes.get(j, p)["place"]
        out.append({"piece": i, "jumelle": j, "nom": nom, "sorte": sorte, "n": rangs[sorte], "main": True, "place": [round((a + b) / 2, 3) for a, b in zip(p["place"], q)]})
    for x in out:
        x["seule"] = rangs[x["sorte"]] == 1
    return out


_NOMS_GESTE = {}


def modele(decor):
    """Maillage du decor (creer.CATALOGUE)."""
    import creer
    return creer.CATALOGUE["decors"].get(decor, {}).get("mesh") or ""


def pieces_du_geste(anim, entries):
    """Noms des pieces de decor (_sa_) qu'une animation fait bouger."""
    import struct
    import acteurs, msh
    if anim not in _NOMS_GESTE:
        try:
            _NOMS_GESTE[anim] = tuple(n for n in acteurs.anm_extras(msh.read(anim, entries)) if "_sa_" in n)
        except (KeyError, ValueError, IndexError, TypeError, struct.error):
            _NOMS_GESTE[anim] = ()
    return _NOMS_GESTE[anim]


def place_devant(anim, piece, mesh, entries):
    """[x, y, cap (radians)] du personnage pour jouer ce geste sur cette piece, comme dans les scenes du jeu ; None si aucune ne le montre."""
    p, r = pieces(mesh, entries).get(piece), releve()
    if p is None:
        return None
    vu = r["decors"].get((mesh or "").lower(), {}).get(str(piece), {}).get("gestes", {}).get(anim) or r["gestes"].get(anim, {}).get(p["nom"])
    if not vu:
        return None
    x, y, cap = float(p["repos"][0, 3]), float(p["repos"][1, 3]), math.atan2(p["repos"][1, 0], p["repos"][0, 0])
    c, s = math.cos(cap), math.sin(cap)
    return [x + c * vu[0] - s * vu[1], y + s * vu[0] + c * vu[1], cap + vu[2]]


def piece_visee(bloc, anim, x, y, mesh, entries, portee=PORTEE):
    """Piece que ce geste anime : celle du bloc (porte.piece ; -1 : aucune), sinon la plus proche ; None sans piece."""
    noms = pieces_du_geste(anim, entries)
    if not noms:
        return None
    toutes = pieces(mesh, entries)
    voulue = (bloc.get("porte") or {}).get("piece")
    if voulue is not None:
        return voulue if voulue in toutes and toutes[voulue]["nom"] in noms else None
    def loin(i):
        # Distance a la place que le jeu donne pour ce geste devant cette piece, sinon a la piece.
        lieu = place_devant(anim, i, mesh, entries)
        return math.dist((x, y), lieu[:2] if lieu else toutes[i]["place"][:2])
    proches = sorted((loin(i), i) for i, p in toutes.items() if p["nom"] in noms)
    return proches[0][1] if proches and proches[0][0] <= portee else None


def devant(bloc, anim, x, y, decor, entries):
    """(piece visee, place du personnage devant elle si le bloc demande d'y aller) : le personnage y marche avant son geste (sans limite
    de distance), comme un partenaire (scenes_creees.Joueur.rejoindre)."""
    mesh = modele(decor)
    aller = bool((bloc.get("porte") or {}).get("aller"))
    i = piece_visee(bloc, anim, x, y, mesh, entries, 1e9 if aller else PORTEE)
    return i, place_devant(anim, i, mesh, entries) if aller and i is not None else None


def masquer(roles, timeline, infos, mesh, entries):
    """Champ "decor" des pas (masque des pieces, acteurs.actor_set_tracks) : seulement la piece visee par chaque geste. Autres pieces du
    meme geste (poignee, second battant) : la plus proche de la piece visee pour chaque nom. infos : piece deja connue de chaque bloc."""
    import acteurs
    toutes = pieces(mesh, entries)
    if not toutes:
        return
    bits = acteurs.node_bits(mesh, entries, max(toutes) + 1)
    blocs = {b["id"]: b for a in roles for b in a.get("blocs", [])}
    for steps in timeline:
        for pas in steps:
            noms = pieces_du_geste(pas["animation"], entries)
            if not noms:
                continue
            info, bloc = infos.get(pas["bloc"], {}), blocs.get(pas["bloc"], {})
            # Scene tiree du jeu : les memes pieces que dans sa scene, tant qu'une autre n'a pas ete choisie.
            if bloc.get("masque") and "piece" not in (bloc.get("porte") or {}) and not (bloc.get("porte") or {}).get("aller"):
                pas["decor"] = int(bloc["masque"], 16)
                continue
            i = info["piece"] if "piece" in info else piece_visee(blocs.get(pas["bloc"], {}), pas["animation"], *pas["position"][:2], mesh, entries)
            masque = 0
            if i is not None:
                for nom in noms:
                    memes = [k for k, p in toutes.items() if p["nom"] == nom]
                    if memes:
                        k = i if toutes[i]["nom"] == nom else min(memes, key=lambda k: math.dist(toutes[k]["place"], toutes[i]["place"]))
                        if math.dist(toutes[k]["place"], toutes[i]["place"]) <= PORTEE:
                            masque |= 1 << bits[k]
            pas["decor"] = masque


def _ouverture(piece, part):
    """Deplacement (matrice du decor) d'une piece ouverte a `part` (1 : le mouvement releve dans le jeu)."""
    import numpy as np
    m, repos, out = piece["mouvement"], piece["repos"], np.eye(4)
    if "glisse" in m:
        out[:3, 3] = [v * part for v in m["glisse"]]
        return out
    ax = np.asarray(m["tourne"], float)
    a, c = math.radians(m["angle"]) * part, None
    k = np.array([[0, -ax[2], ax[1]], [ax[2], 0, -ax[0]], [-ax[1], ax[0], 0]])
    r = np.eye(3) + math.sin(a) * k + (1 - math.cos(a)) * (k @ k)
    c = repos[:3, 3]
    out[:3, :3], out[:3, 3] = r, c - r @ c
    return out


def _part(piece, monde):
    """Ouverture (comme _ouverture) la plus proche d'une matrice : pour repartir de la ou un geste a laisse la piece."""
    import numpy as np
    m = piece["mouvement"]
    if "glisse" in m:
        g = np.asarray(m["glisse"], float)
        return float(monde[:3, 3] @ g / max(g @ g, 1e-9))
    ax, r = np.asarray(m["tourne"], float), monde[:3, :3]
    angle = math.atan2(float(ax @ np.array([r[2, 1] - r[1, 2], r[0, 2] - r[2, 0], r[1, 0] - r[0, 1]])) / 2, (float(np.trace(r)) - 1) / 2)
    return angle / math.radians(m["angle"])


def pistes(liste, blocs, gestes, mesh, entries):
    """Pistes du decor (comme acteurs.set_tracks) : celles des gestes (gestes) et des evenements "porte" ; chacun part de l'etat ou
    ce qui precede a laisse la piece. Mouvement adouci au depart et a l'arrivee."""
    import numpy as np
    toutes, out = pieces(mesh, entries), sorted(gestes, key=lambda p: p["debut"])
    ouvertures = [(instant(e, blocs), e, i) for e in liste if e["sorte"] == "porte" and e["piece"] in toutes for i in (e["piece"], jumelle(e["piece"], toutes)) if i is not None]
    for t, ev, i in sorted(ouvertures, key=lambda x: x[0]):
        p = toutes[i]
        avant = next((s for s in reversed(out) if s["debut"] <= t and i in s["noeuds"]), None)
        part = 0.0
        if avant:
            images = avant["noeuds"][i]
            k = min(len(images) - 1, int((t - avant["debut"]) * 30 * avant["cadence"]))
            part = _part(p, np.asarray(images[k], float).reshape(4, 4).T)
        n = max(1, round(ev["duree"] * 30))
        images = []
        for k in range(n + 1):
            u = k / n
            u = u * u * (3 - 2 * u)
            images.append(_ouverture(p, part + (ev["ouverture"] / 100 - part) * u).T.ravel().round(4).tolist())
        out.append({"debut": round(t, 3), "noeuds": {i: images}, "cadence": 1.0, "repos": {i: p["repos"].T.ravel().round(5).tolist()}})
        out.sort(key=lambda s: s["debut"])
    return out


# ----- Evenements -----
def _nombre(v, defaut, bas, haut):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return defaut
    return min(haut, max(bas, v)) if v == v else defaut


def nettoyer(liste, roles):
    """Evenements envoyes par la page : champs verifies ; lien vers un bloc retire : l'instant reste (page), role retire : l'effet se pose."""
    ids, cibles, out, pris = {a["id"] for a in roles}, {b["id"] for a in roles for b in a["blocs"]}, [], set()
    for e in (liste if isinstance(liste, list) else [])[:EVENEMENTS_MAX]:
        if not isinstance(e, dict) or e.get("sorte") not in SORTES:
            continue
        cle = str(e.get("id") or "")[:16]
        while not cle or cle in pris:
            cle = uuid.uuid4().hex[:8]
        pris.add(cle)
        lien = e.get("lien") if isinstance(e.get("lien"), dict) and e["lien"].get("bloc") in cibles else None
        x = {"id": cle, "sorte": e["sorte"], "delai": round(_nombre(e.get("delai"), 0.0, -60.0 if lien or e["sorte"] == "effet" else 0.0, 600.0), 2)}
        if lien:
            x["lien"] = {"bloc": lien["bloc"], "quand": "fin" if lien.get("quand") == "fin" else "debut"}
        duree = None if e.get("duree") is None else round(_nombre(e["duree"], 1.0, 0.1, 600.0), 2)
        place = e.get("position") if isinstance(e.get("position"), list) and len(e["position"]) >= 3 else None
        place = [round(_nombre(v, 0.0, -200.0, 200.0), 3) for v in place[:3]] if place else None
        role = e.get("role") if e.get("role") in ids else None
        if e["sorte"] == "porte":
            x.update(piece=int(_nombre(e.get("piece"), 0, 0, 999)), ouverture=round(_nombre(e.get("ouverture"), 100.0, -200.0, 200.0), 1), duree=duree or 1.0, bruit=bool(e.get("bruit", True)))
        else:
            nom = str(e.get("nom") or "")[:80]
            if not nom:
                continue
            x.update(nom=nom, duree=duree)
            if role:
                x["role"] = role
            if e["sorte"] == "effet":
                x.update(nom=nom.lower(), position=place or [0.0, 0.0, 0.0], angle=round(_nombre(e.get("angle"), 0.0, -3600.0, 3600.0) % 360, 1), taille=round(_nombre(e.get("taille"), 1.0, 0.05, 10.0), 2),
                         point=e.get("point") if e.get("point") in POINTS else "corps")
            else:
                x["volume"] = round(_nombre(e.get("volume"), 1.0, 0.0, 4.0), 2)
                if place and not role:
                    x["position"] = place
        out.append(x)
    return out


def instant(ev, blocs):
    """Instant de la scene (secondes) ou part un evenement ; blocs : scenes_creees.jouer."""
    base, lien = 0.0, ev.get("lien")
    if lien:
        b = blocs.get(lien["bloc"], {})
        base = b.get("fin", 0.0) if lien["quand"] == "fin" else b.get("geste", b.get("debut", 0.0))
    # Un effet place peut avoir commence avant la scene (feu qui brule deja, scenes du jeu).
    if not lien and ev["sorte"] == "effet" and ev["delai"] < 0:
        return round(ev["delai"], 3)
    return round(max(0.0, base + ev["delai"]), 3)


def duree(ev):
    """Secondes qu'occupe un evenement ; None : un effet sans fin (il dure autant que la scene)."""
    if ev.get("duree") is not None:
        return ev["duree"]
    return _durees_sons().get(ev["nom"], 1.0) if ev["sorte"] == "son" else None


def fin(liste, blocs):
    """Instant ou finit le dernier evenement qui a une fin : la scene dure au moins jusque-la."""
    return max([0.0] + [instant(e, blocs) + (duree(e) or 0.5) for e in liste or []])


# ----- Dans la vue -----
def reperes(liste, sol, mesh, entries):
    """Effets, sons et portes, pour les choisir et les tirer dans la vue : [{id, sorte, position, sol, angle, fixe (porte)}]."""
    toutes = pieces(mesh, entries) if any(e["sorte"] == "porte" for e in liste or []) else {}
    portes = [{"id": e["id"], "sorte": "porte", "position": toutes[e["piece"]]["place"], "sol": sol(*toutes[e["piece"]]["place"][:2]), "angle": 0, "fixe": True}
              for e in liste or [] if e["sorte"] == "porte" and e["piece"] in toutes]
    return portes + [{"id": e["id"], "sorte": e["sorte"], "position": [e["position"][0], e["position"][1], round(sol(*e["position"][:2]) + e["position"][2], 3)], "sol": sol(*e["position"][:2]),
             "angle": e.get("angle", 0)} for e in liste or [] if e.get("position") and not e.get("role") and e["sorte"] != "porte"]


def en_effets(liste, blocs, rangs, sol, betes=None):
    """Champ "effets" de la vue. rangs : role (id) -> rang du personnage dans la vue, absent s'il est cache ; betes : animal ou vehicule
    (id) -> (rang parmi tous les roles, espece) ; sol(x, y) : hauteur du sol."""
    betes = betes or {}
    out = []
    for e in liste or []:
        if e["sorte"] != "effet" or e.get("role") and e["role"] not in rangs and e["role"] not in betes:
            continue
        x, y, h = e["position"]
        z, t = 0.0 if e.get("role") else sol(x, y), instant(e, blocs)
        fx = {"debut": t, "position": [x, y, round(z + h, 3)], "sol": z, "angle": round(math.radians(e["angle"]) + math.pi / 2, 5), "evenement": e["id"], "graine": 40000 + int(hashlib.md5(e["id"].encode()).hexdigest()[:6], 16) % 50000}
        if e["nom"] == FEU:
            fx.update(feu=True, taille=round(0.5 * e["taille"], 3))
        else:
            fx.update(nom=e["nom"], grandeur=e["taille"])
        if e["duree"] is not None:
            fx["arret"] = round(t + e["duree"], 3)
        if e.get("role") in betes:
            n, espece = betes[e["role"]]
            fx["corps"] = {"numero": n, "point": e["point"], "haut": HAUTEURS.get(espece, 0.0), "decale": [x, y, h] if any((x, y, h)) else None}
        elif e.get("role"):
            fx["corps"] = {"n": rangs[e["role"]], "os": POINTS[e["point"]], "decale": [x, y, h] if any((x, y, h)) else None}
        out.append(fx)
    return out


def sons_portes(liste, blocs, timeline, mesh, entries, tirer):
    """Bruits des portes : evenements META_PROP_DOOR_OPEN / CLOSE des gestes, et portes ouvertes a la main (champ "bruit"). Numero du
    son : bloc 9 du .inf du decor, comme pour un objet (bar 5, prison 0 ; REGLE DEDUITE, pas lue pour un decor), 0 sans lui."""
    import effets
    toutes, out = pieces(mesh, entries), []
    numero = effets.weapon_number(mesh, entries) or 0

    def ajoute(t, nom, i, cle):
        son = tirer(round(t, 3), "%s_%d" % (nom, numero), cle) or tirer(round(t, 3), nom + "_0", cle)
        if son:
            out.append({**son, "t": round(t, 3), "qui": None, "position": toutes[i]["place"], "categorie": "bruitage"})
    for steps in timeline:
        for pas in steps:
            i = blocs.get(pas["bloc"], {}).get("piece")
            if i not in toutes or not pas.get("decor"):
                continue
            for sorte, image, nom in effets.anim_events(pas["animation"], entries):
                if sorte == "son" and nom and nom.startswith("META_PROP_DOOR") and image and pas["debut"] + image * 0.1 < pas["fin"]:
                    ajoute(pas["debut"] + image * 0.1, nom[10:], i, pas["bloc"])
    for e in liste or []:
        if e["sorte"] == "porte" and e["bruit"] and e["piece"] in toutes and toutes[e["piece"]]["nom"].startswith("door"):
            t = instant(e, blocs)
            ajoute(*((t, "DOOR_OPEN") if e["ouverture"] else (t + e["duree"] * 0.8, "DOOR_CLOSE")), e["piece"], e["id"])
    return out


def en_sons(liste, blocs, qui, femmes, sol, tirer):
    """Bruitages de la vue. qui : role (id) -> ["acteur" ou "pantin", n] ; femmes : ids ; tirer(t, declencheur, cle) : son choisi (vue3d)."""
    out = []
    for e in liste or []:
        if e["sorte"] != "son":
            continue
        t, nom = instant(e, blocs), e["nom"]
        if nom.startswith("META_SEX_"):
            nom = "%s_%s_%d" % (nom[9:], "FEMALE" if e.get("role") in femmes else "MALE", sum(map(ord, e.get("role") or e["id"])) % 5 + 1)
        son = tirer(t, nom, e["id"])
        if not son:
            continue
        p = e.get("position")
        son.update(t=t, qui=qui.get(e.get("role")), position=[p[0], p[1], round(sol(p[0], p[1]) + p[2], 3)] if p else None, categorie="voix" if e["nom"].startswith("META_SEX_") else "bruitage",
                   volume=round(son["volume"] * e["volume"], 4), evenement=e["id"])
        if e["duree"] is not None:
            # "duree" d'un bruitage : secondes du fichier, avant la hauteur ; "boucle" : il recommence jusque-la.
            son["boucle"] = e["duree"] > son["duree"] / (son["hauteur"] or 1)
            son["duree"] = e["duree"] * (son["hauteur"] or 1)
        if not son["qui"] and not p:
            son["distance"] = [0, 0]
        out.append(son)
    return out


def transposer(liste, deplacer):
    """[evenements] apres un changement de decor : effets et sons places suivent les roles (deplacer(x, y, angle) -> [x, y, angle]) ; les pieces de l'ancien
    decor n'existent plus."""
    out = []
    for e in copy.deepcopy(liste or []):
        if e["sorte"] == "porte":
            continue
        # Effet attache : sa place est un decalage dans le repere du personnage.
        if e.get("position") and not e.get("role"):
            x, y, angle = deplacer(e["position"][0], e["position"][1], e.get("angle", 0.0))
            e["position"] = [x, y, e["position"][2]]
            if "angle" in e:
                e["angle"] = angle
        out.append(e)
    return out


def resume(liste, blocs):
    return [{"id": e["id"], "debut": round(instant(e, blocs), 2), "duree": duree(e)} for e in liste or []]
