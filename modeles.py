"""Modeles de scenes du Scene Creator (etape 6, 2026-12-22) : une disposition de roles, de gestes, d'accessoires et d'effets a reprendre
dans n'importe quel decor.

Ceux du logiciel (FOURNIS) sont decrits ici, dans un repere sans decor : centre (0, 0), la camera regarde vers +x. Ceux de
l'utilisateur sont des copies de ses scenes, un dossier chacune dans Documents\\Machinimax\\Modeles (scene.json, vignette.jpg), avec
le plateau de leur decor (scenes_creees.plateau) : dans un autre decor, tout est deplace autour du plateau de celui-ci (transposer),
comme quand on change le decor d'une scene.
"""
import copy, json, os, uuid
import langues, machinima as m, projets, scenes_creees

HERE = os.path.dirname(os.path.abspath(__file__))
IMAGES = os.path.join(HERE, "vignettes_modeles")      # images tirees du jeu, non distribuees : sans elles, un signe
SIGNES = {"conversation": "💬", "dispute": "💢", "bagarre": "👊", "baiser": "💋", "rencontre": "🤝", "explosion": "💥"}
NEUTRE = {"centre": [0.0, 0.0], "regard": 0.0}
# Reglages qui n'ont de sens que dans leur decor (memes champs que createur.DU_DECOR).
DU_DECOR = ("objets", "camera", "lumiere", "meteo", "fond", "etalonnage", "eclairage", "montage", "origine", "decor_mod")


def _anim(nom, duree=None, boucle=None, **plus):
    return {"id": uuid.uuid4().hex[:8], "animation": nom + ".anm", "duree": duree, "fondu": 0.2, **({} if boucle is None else {"boucle": boucle}), **plus}


def _trajet(points, allure="walk", vitesse=1.0):
    return {"id": uuid.uuid4().hex[:8], "type": "trajet", "animation": allure + ".anm", "points": points, "vitesse": vitesse, "pivot": True, "fondu": 0.2}


def _groupe(nom, duree=None):
    """(bloc du meneur, bloc du partenaire) d'un geste a deux."""
    b = {**_anim(nom, duree), "type": "groupe", "venir": True}
    return b, {"id": uuid.uuid4().hex[:8], "type": "partenaire", "de": b["id"], "place": 1, "fondu": 0.2}


def _attend(bloc, quand="fin", pose="idle_male"):
    return {**_anim(pose, 2.0), "type": "attente", "delai": 0, "attend": {"bloc": bloc["id"], "quand": quand}}


def _conversation():
    a = [_anim("chat_fdly_talk_gesture", 4.0), _anim("chat_fdly_listen", 4.0), _anim("chat_neutral_talk"), _anim("chat_fdly_laugh")]
    b = [_anim("chat_fdly_listen", 4.0), _anim("chat_fdly_talk", 4.0), _anim("chat_fdly_think_nod"), _anim("chat_fdly_talk_gesture", 6.0)]
    return [((0, -0.55, 90), a), ((0, 0.55, 270), b)], []


def _dispute():
    a = [_anim("chat_argue_point"), _anim("chat_argue_short_shout", 4.0), _anim("chat_argue_shrug"), _anim("chat_argue_huff_turn_away")]
    b = [_anim("chat_argue_fold_arms"), _anim("chat_argue_nonono"), _anim("chat_argue_blame")]
    return [((0, -0.6, 90), a), ((0, 0.6, 270), b)], []


def _rencontre():
    marche, (serre, main) = _trajet([[0, 1.0]]), _groupe("chat_fdly_shake_hands")
    a = [_attend(marche), serre, _anim("chat_fdly_talk_gesture", 4.0)]
    b = [marche, main, _anim("chat_fdly_listen", 2.0), _anim("chat_fdly_think_nod")]
    return [((0, 0, 90), a), ((-0.8, 4.5, 270), b)], []


def _baiser():
    (g1, p1), (g2, p2), (g3, p3) = _groupe("rom_chat_to_hug"), _groupe("rom_hug_idle", 1.7), _groupe("rom_hug_to_kiss")
    (g4, p4), (g5, p5) = _groupe("rom_kiss_idle", 4.0), _groupe("rom_kiss_to_hug")
    return [((0, -0.5, 90), [_anim("chat_fdly_talk", 2.0), g1, g2, g3, g4, g5]), ((0, 0.5, 270), [_anim("chat_fdly_listen", 2.0), p1, p2, p3, p4, p5])], []


def _bagarre():
    (g1, p1), (g2, p2), (g3, p3) = _groupe("fight_left_swipe_hit"), _groupe("fight_uppercut_hit"), _groupe("fight_2punch_knockdown")
    return [((0, -0.6, 90), [_anim("chat_argue_short_shout", 2.0), g1, g2, g3, _anim("laugh_head_back")]), ((0, 0.6, 270), [_anim("chat_argue_nonono", 2.0), p1, p2, p3])], []


def _explosion():
    gens, fuites = [], [(-1.2, -1.0, 200, -4.5, -3.0), (-1.0, 0.4, 170, -5.0, 1.0), (-1.6, 1.6, 150, -4.0, 4.0)]
    for i, (x, y, cap, u, v) in enumerate(fuites):
        gens.append(((x, y, cap), [_anim(("chat_neutral_talk", "chat_fdly_listen", "chat_fdly_talk")[i], 2.0 + 0.2 * i), _trajet([[u, v]], "run_jog", 1.1), _anim("male_scared_look_around", 2.8)]))
    place = {"position": [2.5, 0.3, 0.0], "delai": 2.0}
    return gens, [{"sorte": "effet", "nom": "@explosion", "angle": 0, "taille": 1.0, "duree": None, **place}, {"sorte": "son", "nom": "@explosion", "volume": 1.0, "duree": None, **place}]


FOURNIS = {"conversation": _conversation, "dispute": _dispute, "rencontre": _rencontre, "baiser": _baiser, "bagarre": _bagarre, "explosion": _explosion}
EXPLOSION = {"effet": "rph_explosion_car", "son": "EXPLOSION_01"}


def dossier():
    return os.path.join(os.path.dirname(scenes_creees.DOSSIER), "Modeles")


def _fourni(cle):
    gens, evs = FOURNIS[cle]()
    acteurs = [{"id": uuid.uuid4().hex[:8], "nom": langues.t("creat.role_n", n=i + 1), "tete": m.DEFAULT_ACTORS[i % len(m.DEFAULT_ACTORS)][0], "costume": m.DEFAULT_ACTORS[i % len(m.DEFAULT_ACTORS)][1],
                "position": [x, y], "angle": cap, "blocs": blocs} for i, ((x, y, cap), blocs) in enumerate(gens)]
    return {"acteurs": acteurs, "evenements": [{**e, "id": uuid.uuid4().hex[:8], "nom": EXPLOSION[e["sorte"]] if e["nom"] == "@explosion" else e["nom"]} for e in evs], "plateau": NEUTRE}


def lister():
    """[{cle, nom, fourni, vignette, decor?, roles, modifie?}] : ceux de l'utilisateur, le plus recent d'abord, puis ceux du logiciel."""
    miens = []
    for nom in os.listdir(dossier()) if os.path.isdir(dossier()) else []:
        chemin = os.path.join(dossier(), nom, scenes_creees.FICHIER)
        try:
            scene = _lire(nom)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        miens.append({"cle": nom, "nom": scene["scene"], "fourni": False, "decor": scene["decor"], "decor_mod": scene.get("decor_mod"), "roles": len(scene["acteurs"]), "modifie": os.path.getmtime(chemin),
                      "vignette": os.path.isfile(os.path.join(dossier(), nom, scenes_creees.VIGNETTE))})
    return sorted(miens, key=lambda x: -x["modifie"]) + [{"cle": c, "nom": langues.t("creat.modele." + c), "fourni": True, "signe": SIGNES.get(c, ""), "roles": len(f()[0]), "vignette": os.path.isfile(os.path.join(IMAGES, c + ".jpg"))}
                                                         for c, f in FOURNIS.items()]


def _lire(nom):
    with open(os.path.join(dossier(), os.path.basename(nom), scenes_creees.FICHIER), encoding="utf-8") as f:
        scene = json.load(f)
    if not isinstance(scene, dict) or not scene.get("decor") or not isinstance(scene.get("acteurs"), list):
        raise ValueError(nom)
    scene["scene"] = str(scene.get("scene") or nom)
    return scene


def vignette(cle, fourni):
    chemin = os.path.join(IMAGES, os.path.basename(cle) + ".jpg") if fourni else os.path.join(dossier(), os.path.basename(cle), scenes_creees.VIGNETTE)
    if not os.path.isfile(chemin):
        return None
    with open(chemin, "rb") as f:
        return f.read()


def garder(nom, entries):
    """La scene `nom` de la bibliotheque devient un modele (copie) ; renvoie son nom."""
    scene = scenes_creees.lire(nom)
    scene.pop("uid", None)
    scene["plateau"] = scenes_creees.plateau(scene["decor"], entries) or NEUTRE
    pris = {n.lower() for n in os.listdir(dossier())} if os.path.isdir(dossier()) else set()
    k, titre = 1, scene["scene"]
    while projets.nom_dossier(titre).lower() in pris:
        k += 1
        titre = "%s_%02d" % (scene["scene"], k)
    lieu = os.path.join(dossier(), projets.nom_dossier(titre))
    os.makedirs(lieu)
    with open(os.path.join(lieu, scenes_creees.FICHIER), "w", encoding="utf-8") as f:
        json.dump(scenes_creees.contenu({**scene, "scene": titre}), f, ensure_ascii=False, indent=1)
    image = scenes_creees.vignette(nom)
    if image:
        with open(os.path.join(lieu, scenes_creees.VIGNETTE), "wb") as f:
            f.write(image)
    return titre


def supprimer(cle):
    lieu = os.path.join(dossier(), os.path.basename(cle or ""))
    if not cle or not os.path.isfile(os.path.join(lieu, scenes_creees.FICHIER)):
        raise ValueError(cle)
    projets.corbeille(lieu)


def scene(cle, fourni, decor, entries):
    """Contenu d'une scene neuve faite d'apres un modele, dans ce decor (sans nom ni identifiant)."""
    source = _fourni(cle) if fourni else _lire(cle)
    out = {k: copy.deepcopy(v) for k, v in source.items() if k not in ("plateau", "scene", "uid", "duree", "decor")}
    out.update(creee=True, decor=decor, modele=1)
    scenes_creees.poser_roles(out, scenes_creees.tous(source))
    if fourni or source["decor"] != decor:
        out = {k: v for k, v in out.items() if k not in DU_DECOR}
        plateaux = scenes_creees.centrer(source.get("plateau") or NEUTRE, scenes_creees.tous(out)), scenes_creees.plateau(decor, entries) or NEUTRE
        out["tenus"] = scenes_creees.transposer_tenus(out.get("tenus") or [], *plateaux)
        out["evenements"] = scenes_creees.transposer_evenements(out.get("evenements") or [], *plateaux)
        scenes_creees.poser_roles(out, scenes_creees.transposer(scenes_creees.tous(out), *plateaux))
    scenes_creees.poser_tenus(out, out.get("tenus"))
    scenes_creees.poser_evenements(out, out.get("evenements"))
    return out
