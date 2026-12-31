"""Scenes creees par l'utilisateur (Scene Creator, demande du 2026-12-21, etape 1).

Une scene creee n'a pas de .flm : elle garde, pour chaque role, une suite de blocs (animations), que derouler() traduit dans
les memes pas que flm.cast_timeline ; la vue 3D, les lumieres, les cameras et l'export s'en servent sans difference. Elle
n'existe donc que dans Machinimax, pas dans le jeu.

Rangement, comme les projets : un dossier par scene, Documents\\Machinimax\\Scenes\\<nom>\\scene.json (+ vignette.jpg).
Supprimer une scene l'envoie a la Corbeille de Windows.

Format (memes champs qu'une scene de film, vue3d.Vue la lit telle quelle) :
    creee true, scene (nom), decor, decor_mod?, modele 1,
    acteurs [{role, nom, tete, costume..., position [x, y], angle (degres), blocs [{id, animation, duree, boucle, fondu}]}],
    objets, camera, lumiere, meteo, fond, filtre, etalonnage, eclairage : ecrits par la vue (Vue.store).
Bloc : duree en secondes (None : l'animation une fois) ; plus longue que l'animation : elle recommence (boucle) ou tient sa
derniere pose ; fondu en secondes vers ce bloc (0,2 par defaut, le fondu automatique du jeu FUN_00a019d0).
Etape 2 (2026-12-22), blocs avec un champ "type" :
    trajet   {points [[x, y]...] (places dans le decor), animation (allure), vitesse (0,5 a 2), pivot} : marche ou court jusque-la ;
    tour     {angle (degres, + vers la gauche) ou vers (id d'un role)} : se tourne sur place ;
    attente  {animation, duree ou attend {bloc, quand debut / fin} + delai} : attend un temps, ou un bloc d'un autre role.
Etape 4 (2026-12-22), gestes a plusieurs (baiser, bagarre, porter quelqu'un) et accessoires tenus :
    groupe      {animation, duree, boucle, venir} : bloc du personnage de l'emplacement 0 ; il attend ses partenaires, qui viennent
                se placer (venir) ou apparaissent a leur place ;
    partenaire  {de (id du bloc groupe), place (emplacement)} : le meme geste, dans la suite de chaque partenaire.
    tenus [...] : accessoires portes par les roles (accessoires_creees.py).
Etape 6 (2026-12-22), scene tiree d'une scene du jeu (partir_du_jeu.py) : champs facultatifs qui gardent ce que les blocs ne disent
pas. Role : debut (secondes ; negatif : la prise commence au milieu de son geste). Bloc : saut [avant, cote, rotation en degres]
(le jeu fait repartir le geste un peu plus loin), place (emplacement joue seul), hauteur (m, sans recalage au sol), masque (pieces du
decor bougees), visages, regards (instants comptes du debut du bloc), hors (animation absente du catalogue) ; trajet : courbes
exactes, gardees tant que leurs points n'ont pas bouge, et duree pour une demarche sans vitesse propre. Scene : origine {scene, camera, pas_decor,
sang, altitudes}, lue par vue3d.Vue.cast_creee.
Etape 7 (2026-12-22), animaux et vehicules : liste "betes", a part des acteurs (un film ne les distribue pas), memes champs qu'un role
(id, nom, position, angle, blocs, debut) plus espece (chien, cheval, vache, vehicule) et mesh au lieu de tete et costume. Un animal a
les blocs d'un personnage, avec les animations de son espece ; un geste mixte (caresser, monter a cheval) est un groupe dont une place
est tenue par l'animal, et un trajet peut aussi avoir un partenaire (cavalier et cheval, chien en laisse). Vehicules, et champ vehicule
{id, aller} des gestes qui s'y jouent : vehicules_crees.py. tous(scene) : roles puis betes, l'ordre des lignes de temps et des rangs.
Regards (2026-12-28) : champ regarde d'un personnage, [{id, debut, duree, cible, force, buste}] (regards_propres) : il suit une cible des
yeux par-dessus ses animations, dans les limites d'un corps humain (vue3d.html, regardBorne).

    python scenes_creees.py      liste les scenes et la repartition des animations par categorie
"""
import copy, json, math, os, re, sys, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import catalogue_animations, projets

DOSSIER = os.path.join(os.path.dirname(projets.PROJETS), "Scenes")
FICHIER = "scene.json"
VIGNETTE = "vignette.jpg"
FONDU = 0.2
POSE = 2.0           # duree par defaut d'une animation d'une seule pose (tenue)
DUREE_MAX = 600.0    # par bloc
ROLES_MAX = 12
BETES_MAX = 12
BLOCS_MAX = 300
# Categories d'animations, dans l'ordre d'essai : la premiere dont un mot du nom correspond. CHOIX du logiciel (d'apres les
# noms des fichiers du jeu), noms traduits par les cles creat.cat.<cle>.
CATEGORIES = [
    ("cheval", r"horse|rider|saddle|mount|gidup"),
    ("vehicule", r"car|van|heli|coach|drv|drvr|driver|pasg|pass|fpsg|blfpsg|brfpsg|pilot|bus|taxi|ambulance|stunt|coachman|steer|subw|train|min|ship|shuttle|plane"),
    ("tournage", r"dolly|cam|camera|director|dir|soundman|boom|crew|clapper|trailer|rehearse|rehearsal|cstm|staricon|actor|press|premiere|auction|wayward|photo|photographer|makeup"),
    ("monstre", r"zombie|zbi|undead|alien|robot|wolf|werewolf|mummy|ghost|vamp|vampire|monster|mds|nftu"),
    ("telephone", r"ph|phone|handset|mobil|mobile|mob|telephone|cell"),
    ("combat", r"fight|punch|kick|slap|jab|dodge|knife|knifefight|kfu|sword|blade|bat|strangle|stab|grapple|headbutt|struggle|axe|block|brawl"),
    ("arme", r"gun|guns|pistol|rifle|rfl|mgun|shotgun|uzi|shoot|shootout|shooting|shot|sniper|aim|grenade|bazooka|rocket|swat|handgun|reload|firebomb|holster|standoff|showdown|cover"),
    ("mort", r"death|dead|die|dying|killed|corpse|fall|falling|drown|hang|wounded|injured|collapse|faint|swoon|explosion|knocked"),
    ("guerre", r"wr|war|trench|soldier|salute|march|captive|surrender"),
    ("romance", r"rom|romance|kiss|kissing|hug|holdhands|hhands|sexy|flirt|flowers|wedding|love|swoony|bouquet"),
    ("danse", r"dance|dancing|disco|waltz|tango|sing|singing|guitar|band"),
    ("peur", r"scared|fear|panic|hysteria|scream|shock|terror|hide|creep|spy|sneak|cower|horrified|flee"),
    ("dispute", r"argue|argument|angry|anger|shout|protest|rage|furious|threat|threaten"),
    ("repas", r"eat|drink|din|dine|glass|bottle|cocktail|tray|waitress|waiter|smoke|smoking|cig|cigarette|brmn|barman|food|lunch|drunk|com|cook"),
    ("conversation", r"talk|chat|conv|conversation|speak|gesture|gest|nod|listen|lstn|whisper|discuss|explain|point|wave|greet|shake|handshake|stnd"),
    ("couche", r"bed|lie|lying|lay|sleep|recline|straptbl|sun|crawl|prone|floor"),
    ("assis", r"sit|sitting|seat|seated|chair|barstool|stool|sofa|couch|bench|desk|dsk|slouch|rocking|driving|bartable|table|tbl"),
    ("emotion", r"applaud|clap|happy|sad|cry|crying|laugh|laughing|think|bored|sigh|weary|tired|proud|joy|jump|cheer|celebrate|surprise|react|reaction|mourn|funeral|grave|kneel|pray|relax|shy"),
    ("marche", r"walk|wlk|run|running|jog|jogging|sprint|chase|stairs|step|limp|stroll|march|sneak"),
    ("porte", r"door|enter|exit|open|close|window|gate|climb|jail"),
    ("tourner", r"turn|rot|rotate"),
    ("attente", r"scratch|wipe|warm|queue|dust|jiggle|shift|yawn|stretch|idle|idl|stand|standing|wait|waiting|lean|look|watch|glance|pose|normal|neutral"),
    ("travail", r"write|read|book|bk|paper|letter|lab|potions|computer|radio|button|consol|console|sci|scan|scanner|search|doctor|surgery|firemen|fire|hose|police|inspc|check|pick|pickup|carry|lift|put|take|throw|push|pull|drop|get|hold|wash|clean|sweep|brush|brushdown|shower|bath|mirr|hair"),
    ("jeu", r"cards|card|ball|bball|play|fountain|swim|golf|orn"),
]
# Mots cherches en francais -> mots des noms du jeu (anglais) ; la recherche garde aussi le mot tel quel.
SYNONYMES = {
    "marche": "walk wlk", "marcher": "walk wlk", "course": "run jog sprint", "courir": "run jog sprint", "assis": "sit seated", "asseoir": "sit_down sit", "debout": "stand stnd idle",
    "attente": "idle wait", "attendre": "idle wait", "parler": "talk chat conv", "ecouter": "listen lstn", "colere": "angry anger rage", "enerve": "angry", "dispute": "argue", "pleurer": "cry sob",
    "rire": "laugh", "triste": "sad", "heureux": "happy", "content": "happy", "peur": "scared fear panic", "crier": "shout scream", "mort": "death dead die", "mourir": "death die", "tomber": "fall",
    "chute": "fall", "danser": "dance", "danse": "dance", "embrasser": "kiss", "baiser": "kiss", "bagarre": "fight", "combat": "fight", "frapper": "punch hit slap", "poing": "punch", "gifle": "slap",
    "tirer": "shoot shot fire", "arme": "gun pistol rifle", "pistolet": "pistol gun", "fusil": "rifle rfl shotgun", "couteau": "knife", "boire": "drink", "manger": "eat", "verre": "glass",
    "bouteille": "bottle", "telephone": "phone ph_", "lire": "read", "livre": "book bk", "ecrire": "write", "porte": "door", "ouvrir": "open", "fermer": "close clse", "entrer": "enter",
    "sortir": "exit out", "lit": "bed", "dormir": "sleep bed", "couche": "lie lay", "genou": "kneel knee", "accroupi": "crouch duck", "sauter": "jump", "tourner": "turn rot", "voiture": "car",
    "cheval": "horse", "escalier": "stairs", "monter": "up climb", "descendre": "down", "regarder": "look watch", "montrer": "point show", "saluer": "wave salute", "applaudir": "applaud clap",
    "fumer": "smok", "cigarette": "smok cig", "ivre": "drunk", "saoul": "drunk", "blesse": "wounded injured", "femme": "fem", "homme": "male man", "appuye": "lean", "cacher": "hide", "ramasser": "pick",
    "porter": "carry", "lancer": "throw", "pousser": "push", "prier": "pray", "soldat": "soldier wr_", "robot": "robot", "zombie": "zombie", "carte": "card", "douche": "shower", "bain": "bath",
    "main": "hand", "tete": "head", "fenetre": "window", "mur": "wall", "table": "table tbl", "chaise": "chair sit", "bureau": "desk dsk", "ordinateur": "computer", "feu": "fire", "fleurs": "flowers"}
_CATALOGUE = {}
_POSES = {}


def categorie(nom):
    mots = set(re.split(r"[_\d]+", nom[:-4]))
    return next((cle for cle, regle in _REGLES if mots & regle), "autres")


# Animaux : pose d'attente, allure d'un trajet, allure pour rejoindre sa place, pivots (animations du jeu les plus jouees).
ANIMAUX = {
    "chien": {"attente": "dog_idle.anm", "marche": "dog_walk.anm", "pivots": ["dog_turn_180.anm", "dog_turn_180_rgt.anm", "dog_turn_90_lft.anm", "dog_turn_90_rgt.anm"]},
    "cheval": {"attente": "wes_horse_idle.anm", "marche": "wes_horse_walk.anm", "pivots": ["wes_horse_turn_180.anm", "wes_horse_turn_180_r.anm", "wes_horse_turn_90_lft.anm", "wes_horse_turn_90_rgt.anm"]},
    "vache": {"attente": "cow_idle.anm", "marche": "cow_walk.anm", "pivots": []},
}
# Allures droites que le jeu n'emploie pas comme telles (aucune scene ne les joue).
ALLURES_EN_PLUS = {"walking_dog_leash.anm", "cow_walk.anm"}
# Animaux qui ne viennent pas a leur place : c'est le personnage qui va a eux (monter a cheval).
IMMOBILES = ("cheval", "vache")


def tous(scene):
    """Roles puis animaux et vehicules de la scene : l'ordre des lignes de temps."""
    return list(scene.get("acteurs") or []) + list(scene.get("betes") or [])


def poser_roles(scene, liste):
    """Verifie ensemble personnages, animaux et vehicules (ils se visent l'un l'autre) et les range dans la scene."""
    propres = nettoyer(liste)
    scene["acteurs"], scene["betes"] = [a for a in propres if not a.get("espece")], [a for a in propres if a.get("espece")]
    if not scene["betes"]:
        del scene["betes"]


def tient(fiche, place, espece):
    """Vrai si l'emplacement `place` d'une animation est pour cette espece (None : un personnage)."""
    return (fiche.get("a") or {}).get(place, fiche.get("e")) == espece


_REGLES = [(cle, set(regle.split("|"))) for cle, regle in CATEGORIES]


PIECES_VEHICULE = re.compile(r"(car|van|heli_)body|stagecoach|yoke|door\d*|door_[fr][lr]|(front|rear)_door_[lr]|.*wheels?|boot|window|object01|arrow0\d|steering_column|gear(stick|_shifter)|accelerator|acelpedal|pedal\d|joystick|"
                             r"(hand)?brake|(_sp_)?pass_engine|rear_small_hideon_1|(rear_|small_)?rotor.*")


def catalogue():
    """Fiches de catalogue_animations.json : {raccord, noms, fiches}, categorie et nom affichable ajoutes."""
    if not _CATALOGUE:
        with open(catalogue_animations.FICHIER, encoding="utf-8") as f:
            data = json.load(f)
        for nom, fiche in data["animations"].items():
            fiche["c"] = "cache" if nom.startswith("aa_") else "vehicule" if fiche.get("h") else categorie(nom)
            if fiche.get("a"):
                fiche["a"] = {int(k): v for k, v in fiche["a"].items()}
            if nom in ALLURES_EN_PLUS:
                fiche["m"] = 1
            # Geste dans un vehicule : les morceaux du vehicule (portes, volant, pedales) ne sont pas des accessoires a donner.
            if fiche.get("h") and not fiche.get("e") and fiche.get("o"):
                fiche["o"] = [n for n in fiche["o"] if not PIECES_VEHICULE.fullmatch(n)]
                if not fiche["o"]:
                    del fiche["o"]
        _CATALOGUE.update(raccord=data["raccord"], fiches=data["animations"], noms=list(data["animations"]), modeles=data["modeles"])
        _CATALOGUE["jeu"] = (_CATALOGUE["fiches"], _CATALOGUE["noms"], _CATALOGUE["modeles"], tuple(ANIMAUX))
    import mods
    if _CATALOGUE.get("mods") != mods.VERSION_ESPECES[0]:
        # Verrou de mods.inscrire : jamais pendant que la liste des especes se refait (elle y est vide un instant, et le resterait ici).
        with mods._verrou:
            if _CATALOGUE.get("mods") != mods.VERSION_ESPECES[0]:
                _especes_des_mods(mods)
    return _CATALOGUE


def _especes_des_mods(mods):
    """Ajoute au catalogue les especes des mods actifs (mods.ESPECES) : leur modele, leurs allures, leurs gestes a la suite de ceux
    du jeu (les rangs des suites du jeu ne changent pas). Refait apres chaque changement des mods."""
    fiches, noms, modeles, jeu = _CATALOGUE["jeu"]
    fiches, noms, modeles = dict(fiches), list(noms), dict(modeles)
    categories = {c for c, _ in CATEGORIES}
    for code, e in mods.ESPECES.items():
        ANIMAUX[code] = {k: e[k] for k in ("attente", "marche", "pivots")}
        modeles[code] = [e["mesh"]]
        rangs = {n: len(noms) + i for i, n in enumerate(e["fiches"])}
        for n, f in e["fiches"].items():
            f = {**f, **({} if f.get("a") else {"e": code}), "c": f["c"] if f["c"] in categories else "autres"}
            f["s"] = [rangs[x] for x in f.pop("suites", []) if x in rangs]
            fiches[n] = f
        noms += e["fiches"]
    # Copies : la vue et la page lisent celles-ci, pas les listes de mods.py qui se vident a chaque relecture.
    _CATALOGUE.update(fiches=fiches, noms=noms, modeles=modeles, especes=dict(mods.ESPECES), saisies=dict(mods.SAISIES), sons=dict(mods.SONS), sang=dict(mods.SANG), mods=mods.VERSION_ESPECES[0])
    for code in [c for c in ANIMAUX if c not in jeu and c not in mods.ESPECES]:
        del ANIMAUX[code]


def seul(fiche):
    """Vrai si un personnage seul peut jouer cette animation (catalogue_animations : n, et g pour celles a plusieurs emplacements)."""
    return fiche["n"] == 1 or fiche.get("g") == [0]


def _nombre(v, defaut, bas, haut):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return defaut
    return min(haut, max(bas, v)) if math.isfinite(v) else defaut


def _du_jeu(b):
    """Champs d'un bloc tire d'une scene du jeu (partir_du_jeu.py), verifies ; absents d'un bloc ordinaire."""
    out, liste = {}, lambda c, n: [x for x in (b.get(c) if isinstance(b.get(c), list) else [])[:n] if isinstance(x, list)]
    if isinstance(b.get("saut"), list) and len(b["saut"]) == 3:
        out["saut"] = [round(_nombre(v, 0.0, -200.0, 200.0), 3) for v in b["saut"]]
    if b.get("plat"):
        out["plat"] = True          # trajet qui passe sur un escalier sans la sequence d'escalier du logiciel (vue3d.emprunter_escaliers)
    if b.get("hauteur") is not None:
        out["hauteur"] = round(_nombre(b["hauteur"], 0.0, -200.0, 200.0), 3)
    if isinstance(b.get("masque"), str) and re.fullmatch(r"[0-9a-f]{1,16}", b["masque"]):
        out["masque"] = b["masque"]
    visages = [[round(_nombre(v[0], 0.0, -600.0, 600.0), 3), int(_nombre(v[1], 0, 0, 999)), round(_nombre(v[2], 0.0, -10.0, 10.0), 3), None if v[3] is None else round(_nombre(v[3], 0.4, 0.0, 1e5), 3)]
               for v in liste("visages", 200) if len(v) >= 4]
    if visages:
        out["visages"] = visages
    regards = []
    for r in liste("regards", 100):
        if len(r) < 4 or r[1] is not None and not isinstance(r[1], dict):
            continue
        cible = None
        if r[1] and r[1].get("role"):
            cible = {"role": str(r[1]["role"])[:16]}
        elif r[1] and isinstance(r[1].get("point"), list) and len(r[1]["point"]) == 3:
            cible = {"point": [round(_nombre(v, 0.0, -500.0, 500.0), 3) for v in r[1]["point"]]}
        regards.append([round(_nombre(r[0], 0.0, -600.0, 600.0), 3), cible, round(_nombre(r[2], 0.0, 0.0, 1e5), 3), int(_nombre(r[3], 0, 0, 1 << 30))])
    if regards:
        out["regards"] = regards
    return out


def _commun(b):
    return {"id": str(b.get("id") or uuid.uuid4().hex[:8])[:16], "fondu": round(_nombre(b.get("fondu"), FONDU, 0.0, 2.0), 2), **_du_jeu(b)}


def _points(b, cle="points"):
    points = [p for p in (b.get(cle) if isinstance(b.get(cle), list) else [])[:POINTS_MAX] if isinstance(p, list) and len(p) >= 2]
    return [[round(_nombre(v, 0.0, -200.0, 200.0), 3) for v in p[:2]] for p in points]


def _attend(b):
    attend = b.get("attend") if isinstance(b.get("attend"), dict) and b["attend"].get("bloc") else None
    return {"delai": round(_nombre(b.get("delai"), 0.0, 0.0, 60.0), 2), **({"attend": {"bloc": str(attend["bloc"])[:16], "quand": "debut" if attend.get("quand") == "debut" else "fin"}} if attend else {})}


def bloc_vehicule(b, fiches):
    """Un bloc d'un vehicule, champs verifies (vehicules_crees) ; None s'il est inutilisable."""
    import vehicules_crees as vc
    if not isinstance(b, dict):
        return None
    sorte, duree = b.get("type"), None if b.get("duree") is None else round(_nombre(b["duree"], 1.0, 0.1, DUREE_MAX), 2)
    if sorte == "trajet":
        return {**_commun(b), "type": "trajet", "points": _points(b), "vitesse": round(_nombre(b.get("vitesse"), vc.VITESSE, *vc.VITESSES), 2), "passagers": bool(b.get("passagers", True)),
                **{k: True for k in ("arriere", "lance", "file") if b.get(k)}, **({} if b.get("hauteur") is None else {"hauteur": round(_nombre(b["hauteur"], 0.0, 0.0, vc.HAUTEUR_MAX), 2)})}
    if sorte == "attente":
        return {**_commun(b), "type": "attente", "duree": duree or POSE, **_attend(b)}
    nom = str(b.get("animation") or "").lower()
    if fiches.get(nom, {}).get("e") != "vehicule":
        return None
    return {**_commun(b), "animation": nom, "duree": duree, "boucle": bool(b.get("boucle", fiches[nom].get("b", 0)))}


def bloc_propre(b, fiches, espece=None):
    """Un bloc envoye par la page, champs verifies ; None s'il est inutilisable. espece : celle de l'animal qui le joue."""
    if espece == "vehicule":
        return bloc_vehicule(b, fiches)
    if not isinstance(b, dict):
        return None
    nom, sorte = str(b.get("animation") or "").lower(), b.get("type")
    marche, attente = (ANIMAUX[espece]["marche"], ANIMAUX[espece]["attente"]) if espece else (MARCHE, ATTENTE)
    # Emplacement d'un geste a plusieurs joue seul (partenaire hors de la scene), ou variante d'une demarche.
    place = int(b["place"]) if isinstance(b.get("place"), int) and nom in fiches and 0 <= b["place"] < fiches[nom]["n"] and sorte in (None, "trajet") and tient(fiches[nom], b["place"], espece) else None
    connue = nom in fiches and (seul(fiches[nom]) and tient(fiches[nom], 0, espece) or place is not None)
    # Animation absente du catalogue (journal, lettre : l'objet y a son propre squelette) : le personnage n'est pas toujours a l'emplacement 0.
    if nom not in fiches and b.get("hors") and isinstance(b.get("place"), int) and 0 < b["place"] < 20:
        place = b["place"]
    out = {**_commun(b), **({} if place is None else {"place": place})}
    duree = None if b.get("duree") is None else round(_nombre(b["duree"], 1.0, 0.1, DUREE_MAX), 2)
    # Geste qui anime une piece du decor (evenements_crees) : laquelle (absente : la plus proche), et y aller avant ou non.
    p = b.get("porte") if isinstance(b.get("porte"), dict) else {}
    porte = {"porte": {**({"piece": int(p["piece"])} if isinstance(p.get("piece"), int) else {}), "aller": bool(p.get("aller"))}} if p else {}
    # Geste qui se joue dans un vehicule ou a cote : lequel (absent : le premier qui convient), et y aller avant ou non.
    p = b.get("vehicule") if isinstance(b.get("vehicule"), dict) and fiches.get(nom, {}).get("h") else {}
    if p:
        porte["vehicule"] = {**({"id": str(p["id"])[:16]} if p.get("id") else {}), "aller": bool(p.get("aller", True)), **{k: True for k in ("libre", "aucun") if p.get(k)}}
    # Trajet a deux (cavalier et cheval, chien en laisse) : son partenaire le suit dans sa propre suite.
    a_deux = sorte == "trajet" and not espece and nom in fiches and bool(fiches[nom].get("a")) and allure(fiches[nom]) > 0
    connue = connue or a_deux
    if sorte == "trajet":
        # Demarche sans vitesse propre (porter quelqu'un, bras dessus bras dessous, cavalier) : c'est la duree du trajet qui est donnee.
        libre = connue and duree is not None and not allure(fiches[nom])
        courbes_jeu = [c for c in (b.get("courbes") if isinstance(b.get("courbes"), list) else [])[:POINTS_MAX] if isinstance(c, list) and len(c) == 4 and all(isinstance(p, list) and len(p) >= 2 for p in c)]
        return {**out, "type": "trajet", "animation": nom if connue and (libre or allure(fiches[nom])) else marche, "vitesse": round(_nombre(b.get("vitesse"), 1.0, *VITESSES), 4),
                "pivot": bool(b.get("pivot", True)), "points": _points(b), **({"duree": duree} if libre else {}), **({"vehicule": porte["vehicule"]} if "vehicule" in porte else {}), **({"venir": bool(b.get("venir", True))} if a_deux and place is None else {}),
                **({"courbes": [[[round(_nombre(v, 0.0, -200.0, 200.0), 4) for v in p[:2]] for p in c] for c in courbes_jeu]} if courbes_jeu else {})}
    if sorte == "tour":
        return {**out, "type": "tour", "angle": round(_nombre(b.get("angle"), 180.0, -180.0, 180.0), 1), **({"vers": str(b["vers"])[:16]} if b.get("vers") else {})}
    if sorte == "attente":
        return {**out, "type": "attente", "animation": nom if connue else attente, "duree": duree or POSE, **_attend(b), **({"vehicule": porte["vehicule"]} if "vehicule" in porte else {})}
    if sorte == "partenaire":
        return {**out, "type": "partenaire", "de": str(b.get("de") or "")[:16], "place": int(_nombre(b.get("place"), 1, 1, 20))}
    if sorte == "groupe":
        if espece or nom not in fiches or len(fiches[nom].get("g") or []) < 2:
            return None
        return {**out, "type": "groupe", "animation": nom, "duree": duree, "boucle": bool(b.get("boucle", fiches[nom].get("b", 0))), "venir": bool(b.get("venir", True)), **porte}
    if not connue and not (b.get("hors") and duree and re.fullmatch(r"[a-z0-9_\-]+\.anm", nom)):
        return None
    return {**out, "animation": nom, "duree": duree, "boucle": bool(b.get("boucle", fiches.get(nom, {}).get("b", 0))), **porte, **({} if connue else {"hors": True})}


REGARDS_MAX = 60


def regards_propres(liste):
    """Regards d'un personnage (champ regarde du role) : {id, debut, duree (secondes de la scene), cible, force, buste}, dans l'ordre
    et sans chevauchement. cible : {role} (personnage, animal ou vehicule), {tenu} (accessoire), {point: [x, y, z]} ou {camera}."""
    out = []
    for r in sorted((r for r in (liste if isinstance(liste, list) else [])[:REGARDS_MAX] if isinstance(r, dict) and isinstance(r.get("cible"), dict)), key=lambda r: _nombre(r.get("debut"), 0.0, -60.0, 600.0)):
        c, point = r["cible"], r["cible"].get("point")
        if c.get("camera"):
            cible = {"camera": True}
        elif isinstance(point, list) and len(point) == 3:
            cible = {"point": [round(_nombre(v, 0.0, -500.0, 500.0), 3) for v in point]}
        elif c.get("role") or c.get("tenu"):
            k = "role" if c.get("role") else "tenu"
            cible = {k: str(c[k])[:16]}
        else:
            continue
        debut, duree = round(_nombre(r.get("debut"), 0.0, -60.0, 600.0), 2), round(_nombre(r.get("duree"), 3.0, 0.1, DUREE_MAX), 2)
        if out and debut < out[-1]["debut"] + out[-1]["duree"]:
            out[-1]["duree"] = round(debut - out[-1]["debut"], 2)
            if out[-1]["duree"] < 0.1:
                out.pop()
        out.append({"id": str(r.get("id") or uuid.uuid4().hex)[:8], "debut": debut, "duree": duree, "cible": cible,
                    "force": round(_nombre(r.get("force"), 1.0, 0.05, 1.0), 2), "buste": bool(r.get("buste", True))})
    return out


def absente(a):
    """Vrai pour l'animal d'une espece de mod que le catalogue n'a pas (mod eteint ou retire)."""
    return bool(a.get("espece")) and a["espece"] not in catalogue()["modeles"] and isinstance(a["espece"], str) and re.fullmatch(r"[a-z0-9_]{1,40}", a["espece"]) is not None \
        and re.fullmatch(r"p_[a-z0-9_\-]{1,60}\.msh", str(a.get("mesh") or "").lower()) is not None and isinstance(a.get("position"), list) and isinstance(a.get("blocs"), list)


def nettoyer(acteurs):
    """Roles envoyes par la page : champs verifies, animations inconnues du catalogue retirees (animations d'un personnage)."""
    fiches, out, pris, compte = catalogue()["fiches"], [], set(), [0, 0]

    def unique(x):
        # Identifiant deja pris dans la scene : un neuf (les attentes et les regards visent un bloc ou un role par le sien).
        while not x or x in pris:
            x = uuid.uuid4().hex[:8]
        pris.add(x)
        return x

    for a in acteurs if isinstance(acteurs, list) else []:
        if not isinstance(a, dict):
            continue
        espece, mesh = a.get("espece"), str(a.get("mesh") or "").lower()
        if absente(a):
            # Espece d'un mod eteint ou retire : l'animal reste dans la scene tel quel, sans etre joue ; il revient avec son mod.
            compte[1] += 1
            if compte[1] <= BETES_MAX:
                out.append({**a, "id": unique(str(a.get("id") or "")[:16]), "role": compte[1] - 1, "nom": str(a.get("nom") or "")[:40]})
            continue
        if espece and (espece not in catalogue()["modeles"] or not re.fullmatch(r"p_[a-z0-9_\-]{1,60}\.msh", mesh)) or not espece and (not a.get("tete") or not a.get("costume")):
            continue
        compte[bool(espece)] += 1
        if compte[bool(espece)] > (BETES_MAX if espece else ROLES_MAX):
            continue
        place = a.get("position") if isinstance(a.get("position"), list) and len(a["position"]) >= 2 else [0, 0]
        blocs = [p for p in (bloc_propre(b, fiches, espece) for b in (a.get("blocs") if isinstance(a.get("blocs"), list) else [])[:BLOCS_MAX]) if p]
        for p in blocs:
            p["id"] = unique(p["id"])
        # Tenue : tous les champs de l'acteur (costume, coiffure, maquillage, pieces...) passent tels quels.
        out.append({**a, "id": unique(str(a.get("id") or "")[:16]), "role": len(out), "nom": str(a.get("nom") or "")[:40], "position": [round(_nombre(v, 0.0, -200.0, 200.0), 3) for v in place[:2]],
                    "angle": round(_nombre(a.get("angle"), 0.0, -3600.0, 3600.0) % 360, 2), "blocs": blocs})
        if espece:
            out[-1].update(role=compte[1] - 1, mesh=mesh)
            for k in ("tete", "costume", "hauteur", "rotors"):
                out[-1].pop(k, None)
            if espece == "vehicule" and a.get("hauteur"):
                out[-1]["hauteur"] = round(_nombre(a["hauteur"], 0.0, 0.0, 60.0), 2)
            if espece == "vehicule" and a.get("rotors") in ("oui", "non"):
                out[-1]["rotors"] = a["rotors"]
        out[-1].pop("regarde", None)
        if a.get("regarde") and not espece:
            out[-1]["regarde"] = regards_propres(a["regarde"])
        debut = round(_nombre(a.get("debut"), 0.0, -60.0, 600.0), 2)
        out[-1].pop("debut", None)
        if debut:
            out[-1]["debut"] = debut
    # Bloc ou role vise mais retire depuis : attente d'une duree fixe, demi-tour d'un angle fixe.
    roles, cibles, engins = {a["id"] for a in out}, {b["id"] for a in out for b in a["blocs"]}, {a["id"] for a in out if a.get("espece") == "vehicule"}
    for a in out:
        if "regarde" in a:
            a["regarde"] = [r for r in a["regarde"] if "role" not in r["cible"] or r["cible"]["role"] != a["id"] and r["cible"]["role"] in roles]
            if not a["regarde"]:
                del a["regarde"]
        for b in a["blocs"]:
            if b.get("vehicule") and b["vehicule"].get("id") not in engins:
                b["vehicule"].pop("id", None)
            if b.get("attend") and b["attend"]["bloc"] not in cibles:
                del b["attend"]
            if b.get("vers") and (b["vers"] not in roles or b["vers"] == a["id"]):
                del b["vers"]
            if b.get("regards"):
                b["regards"] = [r if not r[1] or r[1].get("role", a["id"]) != a["id"] and r[1]["role"] in roles or "point" in r[1] else [r[0], None, 0, r[3]] for r in b["regards"]]
    # Partenaire dont le geste n'existe plus, est deja dans ce role, ou dont la place est prise : retire.
    gestes, prises = {b["id"]: (a["id"], b) for a in out for b in a["blocs"] if b.get("type") == "groupe" or b.get("type") == "trajet" and "place" not in b and fiches.get(b.get("animation"), {}).get("a")}, set()
    for a in out:
        garde = []
        for b in a["blocs"]:
            if b.get("type") == "partenaire":
                meneur, geste = gestes.get(b["de"], (None, None))
                if geste is None or meneur == a["id"] or b["place"] not in fiches[geste["animation"]]["g"] or not tient(fiches[geste["animation"]], b["place"], a.get("espece")) or {(b["de"], b["place"]), (b["de"], a["id"])} & prises:
                    continue
                prises |= {(b["de"], b["place"]), (b["de"], a["id"])}
            garde.append(b)
        a["blocs"] = garde
    return out


def duree_bloc(bloc):
    """Duree jouee d'un bloc d'animation : la sienne, sinon l'animation une fois (une pose seule est tenue POSE secondes)."""
    if bloc.get("duree"):
        return bloc["duree"]
    fiche = catalogue()["fiches"][bloc["animation"]]
    return fiche["d"] if fiche["d"] > 0.1 else POSE


# ----- Deplacements (etape 2) -----
# Trajet : comme le jeu (noeud flm de type 2), des courbes de Bezier parcourues a vitesse constante, l'allure jouee en boucle
# et le corps tourne selon la courbe. Mesure sur 18 810 trajets du jeu : cap de depart = tangente (toujours), poignees = 0,32
# fois la corde (mediane) ; ici le tiers. Ecart voulu : la vitesse est celle du pas de l'animation (avance / duree d'un tour,
# walk 1,67 m/s) et non celle du jeu (1,52 : une image de trop dans la division, 0xa427b0), pour que les pieds ne glissent pas.
MARCHE, ATTENTE = "walk.anm", "idle_male.anm"
POINTS_MAX = 40
VITESSES = (0.5, 2.0)
# Animations dont le jeu se sert pour pivoter debout (stand_rot_* et turn_180*, 78 000 emplois), angle lu dans le catalogue.
PIVOTS = ["stand_rot_n22.anm", "stand_rot_p22.anm", "stand_rot_n45.anm", "stand_rot_p45.anm", "stand_rot_n90.anm", "stand_rot_p90.anm",
          "stand_rot_135_r.anm", "stand_rot_135_l.anm", "turn_180_stand_pos.anm", "turn_180r_stand_pos.anm"]
PIVOT_MIN = 10.0     # degres : en dessous, la courbe suffit (choisi)
VIRAGE_MAX = 90.0    # un personnage deja en marche tourne en marchant jusqu'a cet angle (choisi)


def allure(fiche):
    """Vitesse (m/s) d'une animation de marche ou de course du jeu, 0 pour les autres : droit devant, un tour assez court."""
    v = fiche.get("v")
    if fiche["n"] and not seul(fiche) and not fiche.get("a") or not fiche.get("m") or not v or v[0] < 0.2 or abs(v[1]) > 0.15 * v[0] or abs(v[2]) > 5 or fiche["d"] <= 0.1:
        return 0.0
    return v[0] / fiche["d"]


def allures():
    """Allures proposees pour un trajet : [{nom, v, c, o, u, e?, a?}], les plus jouees par le jeu d'abord ; sans les passagers de
    vehicule ni les cycles d'escalier (pris tout seuls quand le trajet emprunte un escalier). e : espece de l'animal, a : espece de
    l'animal mene ou monte."""
    out = [{"nom": n, "v": round(allure(f), 2), "c": f["c"], "o": bool(f.get("o")), "u": f["u"], **({"e": f["e"]} if f.get("e") else {}), **({"a": next(iter(f["a"].values()))} if f.get("a") else {})}
           for n, f in catalogue()["fiches"].items() if allure(f) and (f["c"] not in ("vehicule", "cheval") or f.get("a") or f.get("e")) and not f.get("h") and "stairs" not in n]
    return sorted(out, key=lambda a: -a["u"])


def grille_sol(floor, pas=0.25):
    """Hauteurs du sol de marche en grille, pour la vue (points d'un trajet poses sous la souris) : {x, y, pas, n [nx, ny], z
    (cm, ligne par ligne)}. Meme regle que msh.floor_at : premier triangle qui couvre le point, 0 hors du sol."""
    import numpy as np
    if floor is None or not len(floor[0]):
        return None
    tris, n, plan = floor
    bas, haut = tris[:, :, :2].reshape(-1, 2).min(0), tris[:, :, :2].reshape(-1, 2).max(0)
    while np.prod((haut - bas) / pas) > 90000:
        pas *= 1.25
    nx, ny = (np.ceil((haut - bas) / pas).astype(int) + 1).tolist()
    z = np.zeros((ny, nx))
    for i in range(len(tris) - 1, -1, -1):
        t = tris[i]
        x0, y0 = np.maximum(np.floor((t[:, :2].min(0) - bas) / pas).astype(int), 0)
        x1, y1 = np.ceil((t[:, :2].max(0) - bas) / pas).astype(int) + 1
        gx, gy = np.meshgrid(bas[0] + np.arange(x0, min(x1, nx)) * pas, bas[1] + np.arange(y0, min(y1, ny)) * pas)
        s = [(t[a, 0] - gx) * (t[b, 1] - gy) - (t[a, 1] - gy) * (t[b, 0] - gx) for a, b in ((0, 1), (1, 2), (2, 0))]
        dedans = np.logical_and.reduce([v <= 0 for v in s]) | np.logical_and.reduce([v >= 0 for v in s])
        h = np.minimum(-(n[i, 0] * gx + n[i, 1] * gy + plan[i]) / n[i, 2], t[:, 2].max())
        zone = z[y0:min(y1, ny), x0:min(x1, nx)]
        zone[dedans] = h[dedans]
    return {"x": round(float(bas[0]), 3), "y": round(float(bas[1]), 3), "pas": pas, "n": [nx, ny], "z": np.round(z * 100).astype(int).reshape(-1).tolist()}


def _ecart_angle(a, b):
    return math.atan2(math.sin(a - b), math.cos(a - b))


def _bezier(p, t):
    u = 1 - t
    return [u * u * u * p[0][i] + 3 * u * u * t * p[1][i] + 3 * u * t * t * p[2][i] + t * t * t * p[3][i] for i in (0, 1)]


def _longueur(p, n=48):
    pts = [_bezier(p, i / n) for i in range(n + 1)]
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def _reprendre(calculees, gardees):
    """Courbes calculees, ou chaque troncon dont les deux bouts n'ont pas bouge reprend celle du jeu ; ses voisins s'y raccordent."""
    if len(calculees) != len(gardees or []):
        return calculees
    proche = lambda a, b: math.dist(a[:2], b[:2]) < 0.03
    out = [[[*p[:2], 0.0] for p in g] if proche(c[0], g[0]) and proche(c[3], g[3]) else None for c, g in zip(calculees, gardees)]
    for i, c in enumerate(calculees):
        if out[i] is None:
            c = [list(p) for p in c]
            for voisin, pivot, main, a, b in ((i - 1, 0, 1, 2, 3), (i + 1, 3, 2, 1, 0)):
                if 0 <= voisin < len(out) and out[voisin] is not None and calculees[voisin] is not c:
                    g = out[voisin]
                    d, long = math.dist(c[pivot], c[main]), math.dist(g[a][:2], g[b][:2])
                    if long > 1e-3:
                        c[main] = [round(c[pivot][k] + (g[b][k] - g[a][k]) / long * d, 4) for k in (0, 1)] + [0.0]
            calculees[i] = c
    return [g or c for g, c in zip(out, calculees)]


def courbes(depart, points, cap=None):
    """Courbes de Bezier (points [x, y, 0]) qui passent par les points ; cap : direction de depart imposee (radians)."""
    pts = [list(depart)] + [p for i, p in enumerate(points) if math.dist(p, ([depart] + points)[i]) > 0.02]
    if len(pts) < 2:
        return []
    sens = lambda a, b: math.atan2(b[1] - a[1], b[0] - a[0])
    bout = lambda p, angle, d: [p[0] + math.cos(angle) * d, p[1] + math.sin(angle) * d]
    caps = [sens(pts[0], pts[1]) if cap is None else cap]
    for avant, p, apres in zip(pts, pts[1:], pts[2:]):
        a, b = sens(avant, p), sens(p, apres)
        caps.append(a + _ecart_angle(b, a) / 2)
    out = []
    for i, (p, q) in enumerate(zip(pts, pts[1:])):
        d = math.dist(p, q) / 3
        p1 = bout(p, caps[i], d)
        # Dernier point : on arrive dans le prolongement de la courbe.
        p2 = bout(q, caps[i + 1] if i + 1 < len(caps) else sens(p1, q), -d)
        out.append([[round(v, 4) for v in x] + [0.0] for x in (p, p1, p2, q)])
    return out


def sur_trajet(p, k):
    """(x, y, cap) a la fraction k de la longueur d'une courbe (vitesse constante, comme along() de la vue)."""
    pts = [_bezier(p, i / 48) for i in range(49)]
    reste = k * sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
    for a, b in zip(pts, pts[1:]):
        d = math.dist(a, b)
        if reste <= d and d or b is pts[-1]:
            q = min(1.0, reste / d) if d else 0.0
            return a[0] + (b[0] - a[0]) * q, a[1] + (b[1] - a[1]) * q, math.atan2(b[1] - a[1], b[0] - a[0])
        reste -= d


def _a_cheval(nom):
    """Vrai si cette animation finit avec un cavalier en selle (il ne doit pas se mettre debout pour attendre)."""
    return "cheval" in (catalogue()["fiches"].get(nom, {}).get("a") or {}).values() and not re.search(r"dismount|goodbye", nom)


class Joueur:
    """Un role pendant le deroulement : ou il en est (temps, place, cap) et ses pas deja ecrits."""

    def __init__(self, numero, acteur, entries, decor):
        self.numero, self.acteur, self.entries, self.decor = numero, acteur, entries, decor
        self.x, self.y = acteur["position"]
        self.cap, self.t, self.rang, self.steps = math.radians(acteur.get("angle") or 0), acteur.get("debut") or 0.0, 0, []
        self.espece = acteur.get("espece")
        animal = ANIMAUX.get(self.espece) or {"attente": ATTENTE, "marche": MARCHE, "pivots": PIVOTS}
        self.attente, self.marche, self.pivots = animal["attente"], animal["marche"], animal["pivots"]
        # bord {v, rel} : dans un vehicule (rel : sa place dans le repere du vehicule) ; lien : ce qui y attache les pas ajoutes (vehicules_crees.attacher).
        self.bord = self.lien = None

    def fini(self):
        return self.rang >= len(self.acteur["blocs"])

    def ajouter(self, bloc, nom, duree, fondu, **plus):
        import flm
        pas = {"debut": round(self.t, 3), "fin": round(self.t + duree, 3), "animation": nom, "position": [round(self.x, 4), round(self.y, 4), 0.0], "cap": round(self.cap, 5),
               "emplacement": 0, "fondu": fondu if self.steps else 0.0, "bloc": bloc["id"], "decor": flm.ALL_DECOR, **plus}
        if self.lien:
            pas["attache"] = {**self.lien, "tour": max((flm.clip_ticks(nom, self.entries) - 1) * 0.1, 0.1)}
        self.steps.append(pas)
        self.t += duree
        return pas

    def avancer(self, avant, cote, rotation):
        c, s = math.cos(self.cap), math.sin(self.cap)
        self.x, self.y, self.cap = self.x + c * avant - s * cote, self.y + s * avant + c * cote, self.cap + rotation

    def deplacer(self, x, y, cap):
        """Le dernier pas finit exactement a cette place : son deplacement propre est corrige."""
        pas = self.steps[-1]
        dx, dy, c, s = x - pas["position"][0], y - pas["position"][1], math.cos(pas["cap"]), math.sin(pas["cap"])
        tour = pas["deplacement"][3]
        pas["deplacement"] = [round(c * dx + s * dy, 4), round(c * dy - s * dx, 4), 0.0, round(tour + _ecart_angle(cap, pas["cap"] + tour), 5)]
        self.x, self.y, self.cap = x, y, cap

    def patienter(self, bloc, jusque, fondu):
        """Attend un partenaire : dans une pose d'attente qui suit le geste d'avant s'il en a une (memes suites que la page,
        poseAttente), sinon debout. Moins de 0,15 s : la derniere pose est tenue."""
        reste = jusque - self.t
        if reste < 1e-3:
            return
        dernier = self.steps[-1] if self.steps else None
        if dernier and reste < 0.15:
            self.t = jusque
            dernier["tenu"] = round(self.t, 3)
            return
        nom, fiches = self.attente, catalogue()["fiches"]
        if self.bord:
            # Assis dans un vehicule : une animation d'attente au meme siege, sinon la derniere pose.
            v, (x, y, cap) = self.bord["v"], (self.x, self.y, self.cap)
            nom = self.assis(dernier)
            if nom is None:
                self.t = jusque
                if dernier:
                    dernier["tenu"] = round(self.t, 3)
                return
            self.lien = v.lien(nom)
            self.animer(bloc, nom, reste, True, fondu)
            self.lien, self.x, self.y, self.cap = None, x, y, cap
            return
        if dernier and (_a_cheval(dernier["animation"]) and (self.espece == "cheval" or not self.espece)):
            self.t = jusque
            dernier["tenu"] = round(self.t, 3)
            return
        ATTENTE = self.attente
        if dernier and "trajet" not in dernier and not dernier["emplacement"] and dernier["animation"] not in self.pivots and dernier["animation"] in fiches:
            noms, f = catalogue()["noms"], fiches[dernier["animation"]]
            # Apres un geste avec un animal : seulement les suites du jeu (les poses proches sont peu sures : aucun raccord mesure).
            bonnes = [n for n in [dernier["animation"]] + [noms[i] for i in (f.get("s") or []) + ([] if f.get("a") else f.get("p") or [])] if fiches[n]["n"] == 1 and fiches[n]["c"] != "cache" and fiches[n].get("e") == self.espece and fiches[n].get("b") and not fiches[n].get("o") and not fiches[n].get("h") and not fiches[n].get("v")]
            nom = ATTENTE if not bonnes or ATTENTE in bonnes and bonnes[0] != dernier["animation"] else bonnes[0]
        self.animer(bloc, nom, reste, True, fondu)

    def assis(self, dernier):
        """Animation en boucle au meme siege que le dernier geste, d'apres les suites du jeu ; None s'il n'y en a pas."""
        noms, fiches = catalogue()["noms"], catalogue()["fiches"]
        vues, file = set(), [dernier["animation"]] if dernier and dernier["animation"] in fiches else []
        while file and len(vues) < 40:
            nom = file.pop(0)
            f = fiches[nom]
            if f["n"] == 1 and f.get("b") and f.get("h") == [self.bord["v"].fiche["coque"], 1, 1, 0]:
                return nom
            vues.add(nom)
            if f.get("h") and f["h"][2]:
                file += [noms[i] for i in (f.get("s") or []) + (f.get("p") or [])[:3] if noms[i] not in vues and (fiches[noms[i]].get("h") or [0, 0])[1]]
        return None

    def rejoindre(self, bloc, x, y, cap, meneur=None, autour=None):
        """Le partenaire vient a sa place [x, y, cap] : il marche, contourne le meneur s'il est sur le chemin, puis se tourne.
        Sans meneur : un personnage va se placer devant une porte."""
        if math.dist((self.x, self.y), (x, y)) > 0.25:
            points, (mx, my) = [[x, y]], (meneur.x, meneur.y) if meneur else (1e6, 1e6)
            if autour is not None:
                points = autour.contourner((self.x, self.y), (x, y)) + points
            dx, dy = x - self.x, y - self.y
            k = min(1.0, max(0.0, ((mx - self.x) * dx + (my - self.y) * dy) / (dx * dx + dy * dy)))
            ex, ey = self.x + dx * k - mx, self.y + dy * k - my
            # Le meneur a moins de 45 cm de la ligne droite, loin des deux bouts : un detour a 80 cm de lui (distances choisies).
            if 0.1 < k < 0.9 and math.hypot(ex, ey) < 0.45 and math.dist((mx, my), (x, y)) > 0.3:
                n = math.hypot(ex, ey)
                ux, uy = (ex / n, ey / n) if n > 0.02 else (-dy / math.hypot(dx, dy), dx / math.hypot(dx, dy))
                points.insert(0, [mx + ux * 0.8, my + uy * 0.8])
            self.marcher({"id": bloc["id"], "animation": self.marche, "points": points, "vitesse": 1.0, "pivot": True, "fondu": bloc["fondu"]})
        angle = _ecart_angle(cap, self.cap)
        if abs(angle) > math.radians(PIVOT_MIN):
            self.pivoter(bloc, angle, bloc["fondu"])
        elif math.dist((self.x, self.y), (x, y)) > 0.02 or abs(angle) > 0.02:
            self.ajouter(bloc, self.attente, 0.3, bloc["fondu"], deplacement=[0.0, 0.0, 0.0, 0.0])
        else:
            return
        self.deplacer(x, y, cap)

    def tenir_place(self, bloc, nom, place, noeud, duree, k, fondu):
        """Un tour d'un geste a plusieurs, a l'emplacement `place` : comme le jeu, tous ont la place du noeud (celle du meneur), et
        chacun part de son decalage (flm.offset) puis avance de son propre deplacement."""
        import flm
        place = place if place < flm.msh.read(nom, self.entries)[4] else 0
        ox, oy, oz, oh = flm.offset(nom, place, self.entries) if place else (0.0, 0.0, 0.0, 0.0)
        f = [v * k for v in flm.displacement(nom, place, self.entries)]
        pas = self.ajouter(bloc, nom, duree, fondu, deplacement=[round(v, 5) for v in f], position=[round(noeud[0], 4), round(noeud[1], 4), 0.0], cap=round(noeud[2], 5), emplacement=place)
        if any((ox, oy, oz, oh)):
            pas["decalage"] = [ox, oy, oz, oh]
        if pas.get("attache") and place:
            pas["attache"]["deplacement0"] = [v * k for v in flm.displacement(nom, 0, self.entries)]
        self.x, self.y, self.cap = _fin(pas)
        self.hausser(bloc, pas)

    def hausser(self, bloc, pas):
        """Champ hauteur : hauteur donnee par la scene du jeu, sans recalage au sol (flm "interpole") ; le geste la fait ensuite varier."""
        if bloc.get("hauteur") is None:
            return
        import flm
        avant = self.steps[-2] if len(self.steps) > 1 and self.steps[-2]["bloc"] == bloc["id"] else None
        pas["position"][2] = round(avant["position"][2] + avant["deplacement"][2] if avant else bloc["hauteur"], 4)
        pas["deplacement"][2] = round(flm.displacement(pas["animation"], pas["emplacement"], self.entries)[2] * min(1.0, (pas["fin"] - pas["debut"]) / max((flm.clip_ticks(pas["animation"], self.entries) - 1) * 0.1, 0.1)), 4)
        pas["interpole"] = True

    def seul_a(self, bloc, nom, place):
        """Place du noeud d'un geste a plusieurs joue sans les autres, pour que ce personnage reste ou il est."""
        import flm
        ox, oy, _, oh = flm.offset(nom, place, self.entries) if place else (0.0, 0.0, 0.0, 0.0)
        cap = self.cap - oh
        c, s = math.cos(cap), math.sin(cap)
        return self.x - c * ox + s * oy, self.y - s * ox - c * oy, cap

    def animer(self, bloc, nom, duree, boucle, fondu):
        """L'animation part de l'endroit et du cap ou la precedente s'arrete (deplacement propre des .anm, applique lineairement
        comme le jeu, FUN_00a43310)."""
        import flm
        if nom not in self.entries:
            return
        tour = max((flm.clip_ticks(nom, self.entries) - 1) * 0.1, 0.1)
        avant, cote, haut, rotation = flm.displacement(nom, 0, self.entries)
        reste = duree
        while reste > 1e-6:
            # Un tour de l'animation, coupe a la fin du bloc : le deplacement est lineaire, donc coupe dans la meme proportion.
            joue = min(tour, reste)
            k = joue / tour
            if bloc.get("place") is not None:
                self.tenir_place(bloc, nom, bloc["place"], self.seul_a(bloc, nom, bloc["place"]), joue, k, fondu)
                pas = self.steps[-1]
            else:
                pas = self.ajouter(bloc, nom, joue, fondu, deplacement=[round(avant * k, 4), round(cote * k, 4), round(haut * k, 4), round(rotation * k, 5)])
                self.avancer(avant * k, cote * k, rotation * k)
                self.hausser(bloc, pas)
            reste, fondu = reste - joue, 0.0
            if not boucle and reste > 1e-6:
                # Sans boucle : la derniere pose est tenue (poseAt : un pas fini garde sa derniere image et sa place).
                self.t += reste
                pas["tenu"] = round(self.t, 3)
                reste = 0.0

    def pivoter(self, bloc, angle, fondu):
        """Tourne sur place de `angle` radians avec le pivot du jeu le plus proche ; sa rotation est ajustee a l'angle exact."""
        import flm
        fiches = catalogue()["fiches"]
        # turn_180* : 180 et -180 sont le meme demi-tour, dans les deux sens.
        tours = {n: math.radians(fiches[n]["v"][2]) for n in self.pivots if n in fiches and n in self.entries}
        if not tours:
            # Espece sans animation de pivot (vache) : elle marche en tournant sur place, un quart de tour en 1,3 s (choisi).
            if self.marche in self.entries and abs(angle) > 0.02:
                tour = max((flm.clip_ticks(self.marche, self.entries) - 1) * 0.1, 0.1)
                self.ajouter(bloc, self.marche, max(0.4, abs(angle) / 1.2), fondu, deplacement=[0.0, 0.0, 0.0, round(angle, 5)])
                self.steps[-1]["boucle"] = True
            self.cap += angle
            return
        def loin(n):
            return abs(tours[n] - angle) if abs(tours[n]) < 3 else abs(math.pi - abs(angle)) + 1e-3 * (n != (self.pivots[-2 if not self.espece else 1] if angle > 0 else self.pivots[-1 if not self.espece else 0]))
        nom = min(tours, key=loin)
        avant, cote, _, _ = flm.displacement(nom, 0, self.entries)
        self.ajouter(bloc, nom, max((flm.clip_ticks(nom, self.entries) - 1) * 0.1, 0.1), fondu, deplacement=[round(avant, 4), round(cote, 4), 0.0, round(angle, 5)])
        self.avancer(avant, cote, angle)

    def marcher(self, bloc):
        """Trajet : pivot de depart si le personnage est arrete et tourne ailleurs, puis une courbe par point."""
        points, fiche = bloc["points"], catalogue()["fiches"][bloc["animation"]]
        points = [p for p in points if math.dist(p, (self.x, self.y)) > 0.05 or p is not points[0]]
        if not points or bloc["animation"] not in self.entries:
            return
        vers = lambda: math.atan2(points[0][1] - self.y, points[0][0] - self.x)
        dernier = self.steps[-1] if self.steps else None
        en_marche = bool(dernier) and "tenu" not in dernier and ("trajet" in dernier or allure(catalogue()["fiches"].get(dernier["animation"], {"n": 0})) > 0)
        ecart, fondu = _ecart_angle(vers(), self.cap), bloc["fondu"]
        if bloc["pivot"] and abs(ecart) > math.radians(VIRAGE_MAX if en_marche else 45.0 if self.espece else PIVOT_MIN) and not _a_cheval(bloc["animation"]):
            self.pivoter(bloc, ecart, fondu)
        # Depart dans l'axe du personnage (le corps ne tourne jamais d'un coup) : la courbe rejoint ensuite le premier point.
        parts = _reprendre(courbes((self.x, self.y), points, self.cap), bloc.get("courbes"))
        longueurs = [max(_longueur(p), 1e-4) for p in parts]
        # Duree en images entieres, comme le jeu (0xa427b0) ; demarche sans vitesse propre : la duree du bloc, l'animation a son rythme.
        libre = allure(fiche) <= 0
        total = max(round(bloc.get("duree") or 1.0, 2), 0.1) if libre else max(round(sum(longueurs) / (allure(fiche) * bloc["vitesse"]) * 10), 1) * 0.1
        depart, debut, pas = self.t, len(self.steps), 0.0
        rythme = 1.0 if libre else sum(longueurs) / (allure(fiche) * total)
        for p, long in zip(parts, longueurs):
            duree = total * long / sum(longueurs)
            # "image" : image de l'allure au debut du troncon, pour que le pas continue d'un troncon a l'autre.
            tangente = math.atan2(p[1][1] - p[0][1], p[1][0] - p[0][0])
            self.x, self.y, self.cap = p[0][0], p[0][1], tangente
            self.ajouter(bloc, bloc["animation"], duree, fondu if not pas else 0.0, trajet=p, image=round((self.t - depart) * 30 * rythme, 2), vitesse=round(rythme, 4), emplacement=bloc.get("place") or 0)
            pas += duree
            self.x, self.y, self.cap = p[3][0], p[3][1], math.atan2(p[3][1] - p[2][1], p[3][0] - p[2][0])
        if not bloc.get("plat") and not self.espece:
            self.escaliers(debut)

    def escaliers(self, debut):
        """Marche qui emprunte un escalier du decor : sequence d'escalier du jeu, meme regle que les films (vue3d.ESCALIERS)."""
        import flm, vue3d
        neufs = [dict(p) for p in self.steps[debut:]]
        lignes, retard = vue3d.emprunter_escaliers([[] for _ in range(self.numero)] + [neufs], self.decor, self.entries)
        if not any(p.get("escalier") for p in lignes[-1]):
            return
        for p in lignes[-1]:
            if p.get("escalier"):
                p.pop("image", None)
                p["vitesse"] = round((flm.clip_ticks(p["animation"], self.entries) - 1) * 0.1 / max(p["fin"] - p["debut"], 0.01), 4)
        self.steps[debut:] = lignes[-1]
        self.t = self.steps[-1]["fin"]
        self.x, self.y, self.cap = _fin(self.steps[-1])

    def place(self, t):
        """[x, y] a l'instant t (deja deroule jusque-la)."""
        pas = next((p for p in reversed(self.steps) if p["debut"] <= t), None)
        if pas is None:
            return self.acteur["position"]
        k = min(1.0, max(0.0, (t - pas["debut"]) / max(pas["fin"] - pas["debut"], 0.01)))
        if "trajet" in pas:
            pts = [_bezier(pas["trajet"], i / 48) for i in range(49)]
            reste = k * sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
            for a, b in zip(pts, pts[1:]):
                d = math.dist(a, b)
                if reste <= d:
                    return [a[i] + (b[i] - a[i]) * (reste / d if d else 0) for i in (0, 1)]
                reste -= d
            return pts[-1]
        x, y, _ = _lieu(pas, k)
        return [x, y]


def _lieu(pas, k):
    """(x, y, cap) d'un pas sans trajet a la fraction k de sa duree (memes calculs que poseAt de la vue)."""
    ox, oy, _, oh = pas.get("decalage") or (0.0, 0.0, 0.0, 0.0)
    fx, fy, _, tour = pas["deplacement"]
    c, s, h = math.cos(pas["cap"]), math.sin(pas["cap"]), pas["cap"] + oh
    ch, sh = math.cos(h), math.sin(h)
    return pas["position"][0] + c * ox - s * oy + (ch * fx - sh * fy) * k, pas["position"][1] + s * ox + c * oy + (sh * fx + ch * fy) * k, h + tour * k


def _fin(pas):
    if "trajet" in pas:
        p = pas["trajet"]
        return p[3][0], p[3][1], math.atan2(p[3][1] - p[2][1], p[3][0] - p[2][0])
    return _lieu(pas, 1.0)


def jouer(scene, entries, vises=None):
    """Deroule tous les roles ensemble : un bloc attend que ce dont il depend (bloc d'un autre role, place d'un autre role a cet
    instant) soit connu. Renvoie (joueurs, {bloc: {debut, fin, place, note?}}). note : "vide" (trajet sans point), "cercle"
    (deux roles s'attendent l'un l'autre : l'attente est sautee), "passe" (ce qu'on attend est deja arrive).
    vises (partir_du_jeu) : {bloc: (x, y, cap ou None)}, ou chaque bloc doit partir ; l'ecart devient son champ saut."""
    import vehicules_crees as vc
    joueurs = [vc.creer(i, a, entries, scene.get("decor")) if a.get("espece") == "vehicule" else Joueur(i, {**a, "blocs": []} if absente(a) else a, entries, scene.get("decor")) for i, a in enumerate(tous(scene))]
    par_id, blocs, engins, fiches = {j.acteur.get("id"): j for j in joueurs}, {}, [j for j in joueurs if j.espece == "vehicule"], catalogue()["fiches"]
    # Partenaires de chaque geste a plusieurs : {bloc groupe: [(joueur, bloc partenaire)]}.
    equipes = {}
    for j in joueurs:
        for b in j.acteur["blocs"]:
            if b.get("type") == "partenaire":
                equipes.setdefault(b["de"], []).append((j, b))

    def aborder(j, bloc, info):
        """Geste sur une piece du decor : laquelle, et le personnage va d'abord a sa place devant elle si le bloc le demande."""
        import evenements_crees
        if bloc["animation"] in entries and evenements_crees.pieces_du_geste(bloc["animation"], entries):
            info["piece"], lieu = evenements_crees.devant(bloc, bloc["animation"], j.x, j.y, scene.get("decor"), entries)
            if lieu:
                j.rejoindre(bloc, *lieu)
                info["cible"] = [round(lieu[0], 3), round(lieu[1], 3), round(math.degrees(lieu[2]) % 360, 1)]
            if (bloc.get("porte") or {}).get("aller"):
                info["geste"] = round(j.t, 3)

    # ----- Vehicules (etape 7, vehicules_crees) -----
    def engin(j, bloc):
        """(vehicule, monte, descend) du geste d'un bloc ; (None, ...) s'il ne s'y joue pas ou si aucun vehicule ne convient."""
        if bloc.get("type") == "partenaire":
            bloc = next((b for q in joueurs for b in q.acteur["blocs"] if b["id"] == bloc["de"]), {})
        coque = fiches.get(bloc.get("animation"), {}).get("h")
        if not coque or not engins or j.espece or (bloc.get("vehicule") or {}).get("aucun"):
            return None, 0, 0
        v = par_id.get((bloc.get("vehicule") or {}).get("id"))
        if v is None or v.espece != "vehicule" or v.fiche["coque"] != coque[0]:
            v = next((e for e in engins if e.fiche["coque"] == coque[0]), None)
        return v, not coque[1] and coque[2], coque[1] and not coque[2]

    def attendus(v):
        """Vrai si quelqu'un doit encore monter dans ce vehicule (avant d'en redescendre)."""
        for j in joueurs:
            for b in j.acteur["blocs"][j.rang:] if not j.espece else []:
                w, monte, descend = engin(j, b)
                if w is v and (monte or descend):
                    if monte:
                        return True
                    break
        return False

    def conducteurs(v, j):
        """Les autres, qui ont encore un geste a jouer qui fait avancer ce vehicule."""
        return [q for q in joueurs if q is not j and not q.espece and any(fiches.get(b.get("animation"), {}).get("h", [0, 0, 0, 0])[3] and engin(q, b)[0] is v for b in q.acteur["blocs"][q.rang:])]

    def a_partir(v, j):
        """Vrai si ce vehicule doit encore emmener j : un trajet qui attend ses passagers, ou un conducteur qui n'a pas demarre."""
        attend = v.acteur["blocs"][v.rang:v.rang + 1]
        if attend and (attend[0].get("attend") or {}).get("bloc") in {b["id"] for b in j.acteur["blocs"][j.rang:]}:
            return False
        return any(b.get("type") == "trajet" and b.get("passagers") for b in v.acteur["blocs"][v.rang:]) or bool(conducteurs(v, j))

    def retenu(v, j):
        """Vrai si le vehicule reste ou il est jusqu'a ce que j ait avance : il attend un passager, ou un bloc de j."""
        if v.fini():
            return not any(q.t < j.t - 1e-6 for q in conducteurs(v, j))
        b = v.acteur["blocs"][v.rang]
        if b.get("type") == "trajet":
            return b.get("passagers") and attendus(v)
        return b.get("type") == "attente" and bool(b.get("attend")) and any(x["id"] == b["attend"]["bloc"] for x in j.acteur["blocs"][j.rang:])

    def embarquer(j, bloc, nom, info, force):
        """Avant un geste qui se joue dans un vehicule ou a cote : le personnage a sa place par rapport a lui. Faux : il faut attendre de
        savoir ou sera le vehicule."""
        v, monte, descend = engin(j, {**bloc, "animation": nom})
        s = vc.coque(nom, v.acteur["mesh"], entries) if v is not None else None
        if s is None:
            j.bord = None
            return True
        _, dedans, reste, _ = fiches[nom]["h"]
        # libre : geste d'une scene du jeu, a son instant exact, vehicule arrete ou non.
        libre = (bloc.get("vehicule") or {}).get("libre")
        connu, deja = lambda t: force or v.t >= t - 1e-6 or retenu(v, j), j.bord is not None and j.bord["v"] is v
        info["vehicule"] = v.acteur["id"]
        for essai in range(4):
            if not connu(j.t):
                return False
            if descend and deja and not libre and "monte" in j.bord:
                # Monte puis descend : le voyage est entre les deux.
                apres = [t for t in v.voyages if t > j.bord["monte"] + 1e-6]
                if apres:
                    j.patienter(bloc, apres[0], bloc["fondu"])
                elif not force and a_partir(v, j):
                    return False
            if (not dedans or not reste) and not libre:
                # Il monte, descend, ou reste dehors : le vehicule doit etre a l'arret.
                arret = v.a_l_arret(j.t)
                if not connu(arret + 0.05):
                    return False
                j.patienter(bloc, arret, bloc["fondu"])
            x, y, _, cap = vc.plan(v.lieu(j.t) @ vc.np.linalg.inv(s[0]))
            if dedans or deja or (bloc.get("vehicule") or {}).get("aller") is False or math.dist((x, y), (j.x, j.y)) < 0.02 and abs(_ecart_angle(cap, j.cap)) < 0.02:
                break
            avant = j.t
            j.rejoindre(bloc, x, y, cap, autour=v)
            info["cible"] = [round(x, 3), round(y, 3), round(math.degrees(cap) % 360, 1)]
            if j.t - avant < 1e-6:
                break
        j.x, j.y, j.cap = x, y, cap
        info["geste"] = round(j.t, 3)
        j.bord = {"v": v, "rel": None, **({"monte": j.bord["monte"]} if deja and "monte" in j.bord else {})}
        return True

    def installer(q, v, m, reste):
        """Apres un geste : dans le vehicule (place gardee par rapport a lui) ou descendu."""
        q.lien, monte = None, (q.bord or {}).get("monte", q.t)
        q.bord = {"v": v, "rel": vc.np.linalg.inv(m) @ vc.matrice(q.x, q.y, 0.0, q.cap), "monte": monte} if reste else None

    def a_bord(j, bloc, nom, info, force, jouer_geste, equipe=()):
        """Joue un geste (jouer_geste) avec le vehicule ou il se passe, s'il y en a un."""
        if j.espece or not fiches.get(nom, {}).get("h"):
            if j.bord:
                # Geste ordinaire dans un vehicule (telephoner) : il y reste ; un geste a plusieurs ou un trajet l'en fait sortir.
                if bloc.get("type") in ("groupe", "trajet", "tour"):
                    j.bord = None
                else:
                    v = j.bord["v"]
                    j.bord["rel"] = vc.np.linalg.inv(v.lieu(j.t)) @ vc.matrice(j.x, j.y, 0.0, j.cap)
                    j.lien = {"v": v.numero, "rel": j.bord["rel"].tolist()}
            garde = j.x, j.y, j.cap
            jouer_geste()
            if j.lien:
                j.lien, (j.x, j.y, j.cap) = None, garde
            return
        v, (_, _, reste, bouge) = j.bord and j.bord["v"], fiches[nom]["h"]
        if v is None:
            return jouer_geste()
        premier, conduit = len(j.steps), bouge and (v.t <= j.t + 1e-6 or v.fini()) and retenu(v, j)
        m = v.lieu(j.t)
        for q in (j, *equipe):
            q.lien = v.lien(nom)
        jouer_geste()
        if conduit:
            v.conduire(j, premier)
            m = v.m
        for q in (j, *equipe):
            installer(q, v, m, reste)
        if not reste or not fiches[nom]["h"][1]:
            v.pret = max(v.pret, j.t)

    def faire_vehicule(v, force):
        bloc = v.acteur["blocs"][v.rang]
        sorte, info = bloc.get("type"), blocs.setdefault(bloc["id"], {"debut": round(v.t, 3), "depart": [round(v.x, 3), round(v.y, 3)], "cap": round(math.degrees(v.cap) % 360, 1)})
        if bloc.get("saut") and not info.get("saute"):
            info["saute"] = True
            v.sauter(*bloc["saut"])
        suivant = v.acteur["blocs"][v.rang + 1] if v.rang + 1 < len(v.acteur["blocs"]) else None
        if sorte == "trajet":
            if bloc.get("passagers"):
                if attendus(v) and not force:
                    return False
                v.patienter(bloc, v.pret)
                info["geste"] = round(v.t, 3)
            if not v.rouler(bloc, suivant):
                info["note"] = "vide"
        elif sorte == "attente":
            duree = attendre(v, bloc, info, force)
            if duree is None:
                return False
            v.patienter(bloc, v.t + duree)
            v.vitesse = 0.0
        elif bloc["animation"] in entries:
            v.animer(bloc, bloc["animation"], duree_bloc(bloc), bloc.get("boucle"))
        info["fin"], info["arrivee"] = round(v.t, 3), [round(v.x, 3), round(v.y, 3)]
        v.rang += 1
        return True

    def attendre(j, bloc, info, force):
        """Duree d'une attente ; None : le signal attendu n'est pas encore connu."""
        duree, but = bloc["duree"], bloc.get("attend")
        if but:
            # Geste a plusieurs : son debut est celui du geste, une fois tous les partenaires en place.
            cible, cle = blocs.get(but["bloc"], {}), but["quand"]
            if cle == "debut" and but["bloc"] in communs and not ("fin" in cible and "geste" not in cible):
                cle = "geste"
            vu = cible.get(cle)
            if vu is None and not force:
                return None
            duree = 0.0 if vu is None else max(0.0, vu + bloc["delai"] - j.t)
            if duree < 0.05:
                info["note"], duree = "cercle" if vu is None else "passe", 0.0
        return duree

    def a_deux(j, bloc, info, force):
        """Trajet mene avec un animal (cavalier et cheval, chien en laisse) : tous y sont, puis chacun suit la courbe a sa place."""
        import flm
        prets = equipe_prete(bloc, force)
        if prets is None:
            return False
        nom = bloc["animation"]
        for q, b in prets:
            decale = flm.offset(nom, b["place"], entries)
            suivi = blocs.setdefault(b["id"], {"debut": round(q.t, 3), "depart": [round(q.x, 3), round(q.y, 3)], "cap": round(math.degrees(q.cap) % 360, 1)})
            if not bloc.get("venir", True):
                q.x, q.y, q.cap = _lieu({"position": (j.x, j.y), "cap": j.cap, "decalage": decale, "deplacement": (0, 0, 0, 0)}, 0)
            elif q.espece in IMMOBILES:
                placer(j, bloc, q, decale, info)
            else:
                x, y, h = _lieu({"position": (j.x, j.y), "cap": j.cap, "decalage": decale, "deplacement": (0, 0, 0, 0)}, 0)
                suivi["cible"] = [round(x, 3), round(y, 3), round(math.degrees(h) % 360, 1)]
                q.rejoindre(b, x, y, h, j)
        t0 = max([j.t] + [q.t for q, _ in prets])
        for q, b in [(j, bloc)] + prets:
            q.patienter(b, t0, b["fondu"])
            q.t = t0
        info["geste"], premier = round(t0, 3), len(j.steps)
        j.marcher(bloc)
        for q, b in prets:
            ox, oy, _, oh = flm.offset(nom, b["place"], entries)
            for n, pas in enumerate(j.steps[premier:]):
                q.t = pas["debut"]
                if "trajet" not in pas:
                    # Le meneur pivote : l'animal l'attend.
                    q.animer(b, q.attente, pas["fin"] - pas["debut"], True, b["fondu"])
                    continue
                p, bouts = pas["trajet"], []
                for i, (a, c) in ((0, (0, 1)), (1, (0, 1)), (2, (2, 3)), (3, (2, 3))):
                    cap = math.atan2(p[c][1] - p[a][1], p[c][0] - p[a][0])
                    bouts.append([round(p[i][0] + math.cos(cap) * ox - math.sin(cap) * oy, 4), round(p[i][1] + math.sin(cap) * ox + math.cos(cap) * oy, 4), 0.0])
                q.x, q.y, q.cap = _fin({"trajet": bouts})
                q.ajouter(b, nom, pas["fin"] - pas["debut"], b["fondu"] if not n else 0.0, trajet=bouts, image=pas.get("image", 0), vitesse=pas.get("vitesse", 1), emplacement=b["place"])
            q.t = j.t
            blocs[b["id"]].update(geste=round(t0, 3), fin=round(q.t, 3), arrivee=[round(q.x, 3), round(q.y, 3)])
            q.rang += 1
        if len(prets) < len(fiches[nom]["g"]) - 1:
            info["note"] = "seul"
        return True

    def equipe_prete(bloc, force):
        equipe = [(q, b) for q, b in equipes.get(bloc["id"], []) if "fin" not in blocs.get(b["id"], {})]
        prets = [(q, b) for q, b in equipe if not q.fini() and q.acteur["blocs"][q.rang] is b]
        return prets if len(prets) == len(equipe) or force else None

    def placer(j, bloc, q, decale, info):
        """Le personnage j va a sa place d'apres celle de l'animal q, qui ne bouge pas (monter a cheval) : inverse du decalage."""
        ox, oy, _, oh = decale
        cap = q.cap - oh
        c, s = math.cos(cap), math.sin(cap)
        x, y = q.x - c * ox + s * oy, q.y - s * ox - c * oy
        if math.dist((x, y), (j.x, j.y)) > 0.02 or abs(_ecart_angle(cap, j.cap)) > 0.02:
            if bloc.get("venir", True) and not (j.steps and _a_cheval(j.steps[-1]["animation"])):
                j.rejoindre(bloc, x, y, cap, q)
                info["cible"] = [round(x, 3), round(y, 3), round(math.degrees(cap) % 360, 1)]
            j.x, j.y, j.cap = x, y, cap

    def geste(j, bloc, info, force):
        """Geste a plusieurs, joue quand tous y sont arrives : les partenaires viennent a leur place, le premier pret attend."""
        import flm
        prets = equipe_prete(bloc, force)
        if prets is None:
            return False
        aborder(j, bloc, info)
        nom = bloc["animation"]
        if nom not in entries:
            info["note"] = "vide"
            return True
        if not embarquer(j, bloc, nom, info, force):
            return False
        for q, b in prets:
            if q.espece in IMMOBILES and bloc["venir"]:
                placer(j, bloc, q, flm.offset(nom, b["place"], entries), info)
        noeud, tous = (j.x, j.y, j.cap), [(j, bloc, 0, info)]
        for q, b in prets:
            x, y, h = _lieu({"position": noeud[:2], "cap": noeud[2], "decalage": flm.offset(nom, b["place"], entries), "deplacement": (0, 0, 0, 0)}, 0)
            suivi = blocs.setdefault(b["id"], {"debut": round(q.t, 3), "depart": [round(q.x, 3), round(q.y, 3)], "cap": round(math.degrees(q.cap) % 360, 1)})
            suivi["cible"] = [round(x, 3), round(y, 3), round(math.degrees(h) % 360, 1)]
            if bloc["venir"] and not q.bord:
                q.rejoindre(b, x, y, h, j)
            q.bord = None
            tous.append((q, b, b["place"], suivi))
        t0 = max(q.t for q, *_ in tous)
        for q, b, _, suivi in tous:
            q.patienter(b, t0, b["fondu"])
            q.t = t0
            suivi["geste"] = round(t0, 3)

        def ensemble():
            tour, reste, premier = max((flm.clip_ticks(nom, entries) - 1) * 0.1, 0.1), duree_bloc(bloc), True
            while reste > 1e-6:
                joue = min(tour, reste)
                noeud = (j.x, j.y, j.cap)
                for q, b, place, _ in tous:
                    q.tenir_place(b, nom, place, noeud, joue, joue / tour, b["fondu"] if premier else 0.0)
                reste, premier = reste - joue, False
                if not bloc["boucle"] and reste > 1e-6:
                    for q, *_ in tous:
                        q.t += reste
                        q.steps[-1]["tenu"] = round(q.t, 3)
                    reste = 0.0

        a_bord(j, bloc, nom, info, force, ensemble, [q for q, *_ in tous[1:]])
        if len(tous) < len(catalogue()["fiches"][nom]["g"]):
            info["note"] = "seul"
        for q, b, _, suivi in tous[1:]:
            suivi["fin"], suivi["arrivee"] = round(q.t, 3), [round(q.x, 3), round(q.y, 3)]
            q.rang += 1
        return True

    def faire(j, force=False):
        if j.fini():
            return False        # son dernier bloc vient d'etre joue par le meneur d'un geste a plusieurs
        if j.espece == "vehicule":
            return faire_vehicule(j, force)
        bloc = j.acteur["blocs"][j.rang]
        if j.bord:
            # Dans un vehicule : sa place d'apres celle du vehicule a cet instant.
            v = j.bord["v"]
            if not (force or v.t >= j.t - 1e-6 or retenu(v, j)):
                return False
            j.x, j.y, _, j.cap = vc.plan(v.lieu(j.t) @ j.bord["rel"])
        sorte, info = bloc.get("type"), blocs.setdefault(bloc["id"], {"debut": round(j.t, 3), "depart": [round(j.x, 3), round(j.y, 3)], "cap": round(math.degrees(j.cap) % 360, 1)})
        if vises and bloc["id"] in vises and not info.get("saute") and engin(j, bloc)[0] is None:
            x, y, h = vises[bloc["id"]]
            c, s, ecart = math.cos(j.cap), math.sin(j.cap), 0.0 if h is None else _ecart_angle(h, j.cap)
            if math.dist((x, y), (j.x, j.y)) > 0.01 or abs(ecart) > 0.01:
                bloc["saut"] = [round(c * (x - j.x) + s * (y - j.y), 3), round(c * (y - j.y) - s * (x - j.x), 3), round(math.degrees(ecart), 2)]
            else:
                bloc.pop("saut", None)
        if bloc.get("saut") and not info.get("saute"):
            info["saute"] = True
            j.avancer(bloc["saut"][0], bloc["saut"][1], math.radians(bloc["saut"][2]))
        if sorte == "trajet":
            if not bloc["points"]:
                info["note"] = "vide"
            nom = bloc["animation"]
            if "place" not in bloc and fiches.get(nom, {}).get("a"):
                j.bord = None
                if not a_deux(j, bloc, info, force):
                    return False
            else:
                if fiches.get(nom, {}).get("h") and not embarquer(j, bloc, nom, info, force):
                    return False
                a_bord(j, bloc, nom, info, force, lambda: j.marcher(bloc))
        elif sorte == "groupe":
            if not geste(j, bloc, info, force):
                return False
        elif sorte == "partenaire":
            # Joue par le bloc du meneur (geste) ; deja joue sans lui, ou attente en cercle : saute.
            if "fin" not in blocs.get(bloc["de"], {}) and not force:
                return False
            info["note"] = "cercle"
        elif sorte == "tour":
            j.bord = None
            angle, autre = math.radians(bloc["angle"]), par_id.get(bloc.get("vers"))
            if autre is not None:
                if autre.t < j.t - 1e-6 and not autre.fini() and not force or autre.bord and not force and autre.bord["v"].t < j.t - 1e-6 and not autre.bord["v"].fini():
                    return False
                x, y = autre.place(j.t)
                angle = _ecart_angle(math.atan2(y - j.y, x - j.x), j.cap) if math.hypot(x - j.x, y - j.y) > 0.05 else 0.0
            if abs(angle) > math.radians(3):
                j.pivoter(bloc, angle, bloc["fondu"])
        elif sorte == "attente":
            duree, nom = attendre(j, bloc, info, force), bloc["animation"]
            if duree is None:
                return False
            if j.bord and nom == j.attente:
                # Attente debout demandee dans un vehicule : il attend assis.
                j.patienter(bloc, j.t + duree, bloc["fondu"])
            else:
                if fiches.get(nom, {}).get("h") and not embarquer(j, bloc, nom, info, force):
                    return False
                # Boucle toujours : une pose d'attente courte recommence jusqu'au signal.
                a_bord(j, bloc, nom, info, force, lambda: j.animer(bloc, nom, duree, True, bloc["fondu"]))
        else:
            aborder(j, bloc, info)
            nom = bloc["animation"]
            if nom in entries and fiches.get(nom, {}).get("h") and not embarquer(j, bloc, nom, info, force):
                return False
            a_bord(j, bloc, nom, info, force, lambda: j.animer(bloc, nom, duree_bloc(bloc), bloc.get("boucle"), bloc["fondu"]))
        info["fin"], info["arrivee"] = round(j.t, 3), [round(j.x, 3), round(j.y, 3)]
        j.rang += 1
        return True

    communs = {b["id"] for j in joueurs for b in j.acteur["blocs"] if b.get("type") in ("groupe", "partenaire") or (b.get("porte") or {}).get("aller")
              or b.get("passagers") or fiches.get(b.get("animation"), {}).get("a") or not j.espece and engins and fiches.get(b.get("animation"), {}).get("h")}
    while True:
        restants = [j for j in joueurs if not j.fini()]
        if not restants:
            return joueurs, blocs
        if not any([faire(j) for j in restants]):
            # Plus personne n'avance : attente en cercle, sautee chez le role le moins avance.
            faire(min(restants, key=lambda j: j.t), force=True)


def accorder_hauteurs(timeline):
    """Personnage saisi par un animal (mods.SAISIES, copie du catalogue) : chacun est pose sur le sol sous ses pieds ; une fois saisi, il prend la hauteur
    de l'animal, sinon il sort de sa gueule sur un terrain en pente. Appele apres acteurs.ground_paths."""
    saisies = catalogue().get("saisies")
    if not saisies:
        return
    pas = [p for steps in timeline for p in steps if p.get("animation") in saisies and p.get("sol")]
    for p in pas:
        if p.get("emplacement"):
            continue
        porteur = next((q for q in pas if q.get("emplacement") and q["animation"] == p["animation"] and q["debut"] == p["debut"] and q["position"][:2] == p["position"][:2]), None)
        if porteur is None:
            continue
        (a, b), n = saisies[p["animation"]], len(p["sol"]) - 1
        for i in range(n + 1):
            u = min(1.0, max(0.0, (i / n - a) / max(b - a, 1e-6)))
            p["sol"][i] = round(p["sol"][i] + (porteur["sol"][min(i, len(porteur["sol"]) - 1)] - p["sol"][i]) * u, 3)


def derouler(scene, entries, infos=False):
    """(pas de chaque role, duree de la scene) ; la scene dure autant que son role le plus long ou son dernier evenement qui a une
    fin, 1 s au moins. infos : debut et fin de chaque bloc (jouer) et les joueurs en plus ; les pas sont ceux des personnages puis des
    animaux et vehicules (tous)."""
    import evenements_crees
    joueurs, blocs = jouer(scene, entries)
    humeurs([j for j in joueurs if not j.espece], blocs, entries, {j.acteur.get("id"): j.numero for j in joueurs}, {t["id"]: n for n, t in enumerate(scene.get("tenus") or [])})
    out = [j.steps for j in joueurs], round(max([1.0, evenements_crees.fin(scene.get("evenements"), blocs)] + [j.t for j in joueurs]), 2)
    return (*out, blocs, joueurs) if infos else out


REGARD_BORNE = 256      # drapeau d'un regard cree dans le logiciel : limites d'un corps humain (vue3d.html, regardBorne)


def meler_regards(jeu, crees):
    """Regards gardes d'une scene du jeu ([debut, cible, duree, drapeaux]) et ceux crees dans le logiciel (memes champs, force en plus) :
    pendant un regard cree, celui du jeu se tait ; il reprend apres s'il durait encore."""
    if not crees:
        return jeu
    plages, cours = [], None
    # Lecture de la vue (lookNow) : chaque regard remplace le precedent, une cible vide y met fin.
    for t, cible, duree, drapeaux in sorted(jeu, key=lambda x: x[0]):
        if cours and cours[1] > t:
            cours[1] = t
        cours = [t, t + duree, cible, drapeaux] if cible and duree > 0 else None
        if cours:
            plages.append(cours)
    out = [list(c) for c in crees]
    for d, f, cible, drapeaux in plages:
        for c in crees:
            a, b = c[0], c[0] + c[2]
            if b <= d or a >= f:
                continue
            if a > d:
                out.append([round(d, 3), cible, round(a - d, 3), drapeaux])
            d = b
        if f - d > 0.05:
            out.append([round(d, 3), cible, round(f - d, 3), drapeaux])
    return out


def humeurs(joueurs, blocs, entries, rangs, tenus):
    """Visages et regards, sur le premier pas de chaque role comme flm.cast_timeline : ceux que les animations portent elles-memes
    (commandes « fe » de leur .fx, flm.animation_faces : regle du jeu) et ceux gardes d'une scene du jeu (champs visages, regards) ;
    regards crees dans le logiciel (champ regarde du role). rangs, tenus : numero de chaque role et de chaque accessoire."""
    import flm
    for j in joueurs:
        if not j.steps:
            continue
        visages, regards, connus = [], [], [b for b in j.acteur["blocs"] if "fin" in blocs.get(b["id"], {})]
        for b in connus:
            info = blocs[b["id"]]
            t0 = info.get("geste", info["debut"])
            # Bloc raccourci : ce qui depasse sa fin n'arrive plus (la scene du jeu garde ses derniers instants : dernier bloc).
            passe = lambda x: x[0] <= info["fin"] - t0 + 0.05 or b is connus[-1]
            visages += [[round(t0 + v[0], 3), *v[1:]] for v in b.get("visages", []) if passe(v)]
            for t, cible, duree, drapeaux in filter(passe, b.get("regards", [])):
                if cible and "role" in cible:
                    cible = {"role": rangs[cible["role"]]} if cible["role"] in rangs else None
                regards.append([round(t0 + t, 3), cible, duree, drapeaux])
        crees = []
        for r in j.acteur.get("regarde") or []:
            c = r["cible"]
            if "role" in c or "tenu" in c:
                sorte, ou = ("role", rangs) if "role" in c else ("tenu", tenus)
                if c[sorte] not in ou:
                    continue
                c = {"role" if sorte == "role" else "objet": ou[c[sorte]]}
            crees.append([r["debut"], c, r["duree"], REGARD_BORNE | (2 if r["buste"] else 0), r["force"]])
        regards = meler_regards(regards, crees)
        visages += [[round(t, 3), e, w, d, 1 if premier else 2] for t, e, w, d, premier in flm.animation_faces(j.steps, entries) if t + d > 0]
        for cle, liste in (("visages", visages), ("regards", regards)):
            if liste:
                j.steps[0][cle] = sorted(liste, key=lambda x: x[0])


def resume(scene, entries):
    """Pour la ligne de temps : duree, et pour chaque role ses blocs [{id, debut, duree, ecart, note, depart, cap, pas}] ; ecart =
    difference de pose avec ce qui precede (catalogue_animations.ecart ; coupe en cours d'animation : non mesure, None) ; pivot :
    pivot de depart d'un trajet (secondes) ; echange : geste a deux dont les places s'enchaineraient bien mieux inversees.
    objets : pour chaque bloc, ce que son geste anime (accessoires_creees.manques) ; tenus : ce que devient chaque accessoire."""
    import accessoires_creees, evenements_crees, flm
    joueurs, blocs = jouer(scene, entries)
    roles = []
    for j in joueurs:
        ligne = []
        for b in j.acteur["blocs"]:
            info, ecart = blocs[b["id"]], None
            i = next((n for n, p in enumerate(j.steps) if p["bloc"] == b["id"]), None)
            # Geste de porte ou il va d'abord a pied : la marche fait le raccord.
            if i and not (b.get("porte") and info.get("geste", 0) > info["debut"] + 0.05):
                avant, pas = j.steps[i - 1], j.steps[i]
                tour = max((flm.clip_ticks(avant["animation"], entries) - 1) * 0.1, 0.1)
                if "trajet" not in avant and avant["fin"] - avant["debut"] >= tour - 2e-3:
                    poses = _pose(avant["animation"], entries, avant["emplacement"]), _pose(pas["animation"], entries, pas["emplacement"])
                    ecart = round(catalogue_animations.ecart(poses[0][1], poses[1][0]), 1) if all(poses) else None
            tourne = j.steps[i]["fin"] - j.steps[i]["debut"] if i is not None and b.get("type") == "trajet" and "trajet" not in j.steps[i] and not j.steps[i].get("escalier") else 0
            ligne.append({"id": b["id"], "debut": round(info["debut"], 2), "duree": round(info["fin"] - info["debut"], 2), "ecart": ecart, "note": info.get("note"),
                          "depart": info["depart"], "arrivee": info["arrivee"], "cap": info["cap"], "pivot": round(tourne, 2),
                          **({"geste": round(info["geste"] - info["debut"], 2)} if "geste" in info else {}), **({"cible": info["cible"]} if "cible" in info else {}),
                          **({"piece": info["piece"]} if "piece" in info else {}), **({"vehicule": info["vehicule"]} if "vehicule" in info else {})})
        roles.append(ligne)
    fiches = {x["id"]: x for ligne in roles for x in ligne}
    for j in joueurs:
        for b in j.acteur["blocs"]:
            if b.get("type") == "groupe" and _echange(b, joueurs, entries):
                fiches[b["id"]]["echange"] = True
    pas = [j.steps for j in joueurs if not j.espece]
    suivis = accessoires_creees.suivre(scene.get("tenus") or [], scene.get("acteurs", []), pas, blocs, entries)
    return {"duree": round(max([1.0, evenements_crees.fin(scene.get("evenements"), blocs)] + [j.t for j in joueurs]), 2), "roles": roles, "raccord": catalogue()["raccord"],
            "evenements": evenements_crees.resume(scene.get("evenements"), blocs),
            "objets": accessoires_creees.manques(scene.get("acteurs", []), pas, suivis, blocs, entries),
            "tenus": [{"id": s["id"], "blocs": [p["bloc"] for p in s["pas"]], "phases": s["phases"]} for s in suivis]}


def _echange(bloc, joueurs, entries):
    """Vrai si les deux partenaires d'un geste finissent leur geste d'avant dans la pose de l'autre : d'une animation a l'autre, le jeu
    echange parfois les emplacements (shlder_carry_in : le porteur est a l'emplacement 0, walk_shlder_carry : a l'emplacement 1)."""
    if catalogue()["fiches"][bloc["animation"]]["g"] != [0, 1] or catalogue()["fiches"][bloc["animation"]].get("a"):
        return False
    fins = {}
    for j in joueurs:
        for n, p in enumerate(j.steps):
            if p["animation"] == bloc["animation"] and p["bloc"] in {b["id"] for b in j.acteur["blocs"] if b["id"] == bloc["id"] or b.get("de") == bloc["id"]} and p["emplacement"] not in fins:
                avant = j.steps[n - 1] if n else None
                if avant is None or avant["bloc"] == p["bloc"] or "trajet" in avant:
                    return False
                fins[p["emplacement"]] = _pose(avant["animation"], entries, avant["emplacement"])[1]
    if set(fins) != {0, 1}:
        return False
    debuts = [_pose(bloc["animation"], entries, i)[0] for i in (0, 1)]
    droit, croise = (sum(catalogue_animations.ecart(fins[i], debuts[i ^ x]) for i in (0, 1)) for x in (0, 1))
    return croise < droit * 0.5 and droit > 40


def _pose(nom, entries, place=0):
    if (nom, place) not in _POSES:
        if len(_POSES) > 2000:
            _POSES.clear()
        _POSES[nom, place] = catalogue_animations.poses(nom, entries, place)
    return _POSES[nom, place]


_PLATEAUX = {}


def plateau(decor, entries):
    """Ou le jeu joue dans ce decor : {centre [x, y], regard (radians)}. Centre : le depart d'acteur le plus central des scenes
    du jeu (une vraie place debout, 150 au plus ; une moyenne tombait dans le comptoir du bar) ; regard : direction mediane de
    leurs cameras (noeuds de type 7). Depart de la camera de placement ; None si aucune scene du jeu n'y tourne."""
    import statistics
    import acteurs, flm, machinima as m
    if decor not in _PLATEAUX:
        eyes, aims, starts = [], [], []
        try:
            number = m.set_id(decor)
            names = [f"{number:03d}_{short}.flm" for short in sorted(m.SCENES_BY_SET.get(number, {}))]
        except (KeyError, TypeError, ValueError):
            names = []
        for name in names:
            if name not in entries or len(eyes) >= 150:
                continue
            try:
                nodes = flm.Scene(name, entries).nodes
            except Exception:
                continue
            try:
                starts += [(float(p[0]), float(p[1])) for p in acteurs.scene_layout(name, entries)[0] if p is not None]
            except Exception:
                pass
            for n in nodes.values() if isinstance(nodes, dict) else nodes:
                if n.kind == 7 and any(n.floats[16:22]):
                    eyes.append(n.floats[16:19])
                    aims.append(n.floats[19:22])
        out = None
        if eyes:
            (ex, ey), (ax, ay) = ([statistics.median(p[i] for p in points) for i in (0, 1)] for points in (eyes, aims))
            starts = starts[::max(1, len(starts) // 150)]
            if starts:
                ax2, ay2 = min(starts, key=lambda p: sum(math.dist(p, q) for q in starts))
            else:
                ax2, ay2 = ax, ay
            out = {"centre": [round(ax2, 2), round(ay2, 2)], "regard": round(math.atan2(ay - ey, ax - ex), 3), "yeux": [[round(v, 2) for v in p] for p in eyes[:300]]}
        _PLATEAUX[decor] = out
    return _PLATEAUX[decor]


def centrer(plateau_avant, acteurs):
    """Plateau de depart d'un changement de decor : si les personnages jouent a plus de 3 m de son centre (scene du jeu tournee dans un
    coin), leur milieu le remplace ; ils arrivent ainsi au centre du nouveau decor et non dans un mur. Distance choisie."""
    if not plateau_avant or not acteurs:
        return plateau_avant
    milieu = [sum(a["position"][i] for a in acteurs) / len(acteurs) for i in (0, 1)]
    return {**plateau_avant, "centre": milieu} if math.dist(milieu, plateau_avant["centre"]) > 3 else plateau_avant


def transposer(acteurs, avant, apres):
    """Roles deplaces d'un bloc d'un plateau a l'autre (changement de decor) : meme disposition autour du centre, vue du meme cote."""
    if not avant or not apres:
        return acteurs
    tour = apres["regard"] - avant["regard"]
    c, s, out = math.cos(tour), math.sin(tour), []

    def place(p):
        x, y = (p[i] - avant["centre"][i] for i in (0, 1))
        return [round(apres["centre"][0] + c * x - s * y, 3), round(apres["centre"][1] + s * x + c * y, 3)]

    for a in acteurs:
        # Une piece choisie n'existe que dans son decor : le geste prendra la plus proche dans le nouveau.
        blocs = [{**b, "points": [place(p) for p in b["points"]]} if b.get("type") == "trajet" else {**b, "porte": {"aller": b["porte"]["aller"]}} if b.get("porte") else b for b in a["blocs"]]
        # Champs d'une scene du jeu : courbes et points regardes tournent aussi ; hauteurs et pieces n'ont de sens que dans leur decor.
        for n, b in enumerate(blocs):
            if b.get("courbes") or b.get("regards") or "hauteur" in b or "masque" in b:
                b = blocs[n] = {k: v for k, v in b.items() if k not in ("hauteur", "masque")}
                if b.get("courbes"):
                    b["courbes"] = [[place(p) for p in c] for c in b["courbes"]]
                if b.get("regards"):
                    b["regards"] = [[t, {"point": [*place(r["point"]), r["point"][2]]} if r and "point" in r else r, *reste] for t, r, *reste in b["regards"]]
        out.append({**a, "position": place(a["position"]), "angle": round(((a.get("angle") or 0) + math.degrees(tour)) % 360, 1), "blocs": blocs})
        if a.get("regarde"):
            out[-1]["regarde"] = [{**r, "cible": {"point": [*place(r["cible"]["point"]), r["cible"]["point"][2]]}} if "point" in r["cible"] else r for r in a["regarde"]]
    return out


def transposer_tenus(tenus, avant, apres):
    """Accessoires poses : deplaces avec les roles (transposer)."""
    poses = [t for t in tenus or [] if t.get("place")]
    faits = transposer([{"position": t["place"][:2], "angle": t["place"][3], "blocs": []} for t in poses], avant, apres)
    for t, f in zip(poses, faits):
        t["place"] = [*f["position"], t["place"][2], f["angle"]]
    return tenus or []


def transposer_evenements(liste, avant, apres):
    """Effets et sons places : deplaces avec les roles (transposer) ; les portes de l'ancien decor sont retirees."""
    import evenements_crees

    def deplacer(x, y, angle):
        a = transposer([{"position": [x, y], "angle": angle, "blocs": []}], avant, apres)[0]
        return [*a["position"], a["angle"]]
    return evenements_crees.transposer(liste, deplacer)


_MURS = {}


def _caches(eye, cibles, decor, entries):
    """Combien de ces points le decor cache a la camera (triangles dessines du decor, sur le segment oeil - point)."""
    import numpy as np
    import evenements_crees, msh
    if decor not in _MURS:
        lots = [b["positions"].astype(np.float64)[b["indices"].reshape(-1, 3)] for b in msh.batches(msh.read(evenements_crees.modele(decor), entries)) if not b.get("cache")]
        _MURS.clear()
        _MURS[decor] = np.concatenate(lots) if lots else np.zeros((0, 3, 3))
    t, o, n = _MURS[decor], np.asarray(eye, float), 0
    e1, e2, s = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0], o - t[:, 0]
    q = np.cross(s, e1)
    for c in cibles:
        d = np.asarray(c, float) - o
        p = np.cross(d, e2)
        det = (e1 * p).sum(1)
        inv = 1 / np.where(np.abs(det) > 1e-9, det, np.inf)
        u, v, k = (s * p).sum(1) * inv, (q @ d) * inv, (e2 * q).sum(1) * inv
        n += bool(((u >= 0) & (v >= 0) & (u + v <= 1) & (k > 0.02) & (k < 0.97)).any())
    return n


def camera_defaut(scene, duree, entries):
    """camera_jeu (plans de la scene, flm.camera_track) tant que l'utilisateur n'a pas cree ses plans : un plan fixe assez
    loin pour les departs et les trajets de tous. L'oeil est une place de camera du jeu dans ce decor (donc pas dans un mur), la plus proche de
    la bonne distance et du devant du premier role ; a defaut, de face a hauteur d'homme. Sans role : aucun plan. Etape 6 : deux
    premiers roles face a face, vus de cote (sinon l'un cache l'autre) ; et une place d'ou le decor ne cache personne, si possible."""
    gens = tous(scene)
    if not gens:
        return []
    lieux = [a["position"] for a in gens] + [p for a in gens for b in a["blocs"] if b.get("type") == "trajet" for p in b["points"]]
    # Milieu de l'espace occupe ; pas plus de 6 m de demi-largeur (au-dela, un plan fixe ne montrerait plus personne).
    cx, cy = ((min(p[i] for p in lieux) + max(p[i] for p in lieux)) / 2 for i in (0, 1))
    large = min(12.0 if any(a.get("espece") == "vehicule" for a in gens) else 6.0, max(math.hypot(p[0] - cx, p[1] - cy) for p in lieux))
    # Un vehicule ou un cheval tient plus de place : camera reculee.
    cap, loin = math.radians(gens[0].get("angle") or 0), 4.5 + 2.2 * large + (4.0 if any(a.get("espece") == "vehicule" for a in gens) else 1.5 if any(a.get("espece") in IMMOBILES for a in gens) else 0.0)
    a, b = gens[0]["position"], gens[1]["position"] if len(gens) > 1 else gens[0]["position"]
    face = 0.2 < math.dist(a, b) < 3 and abs(_ecart_angle(math.atan2(b[1] - a[1], b[0] - a[0]), cap)) < 0.7
    cote = cap - math.pi / 2 if face else cap
    eye = [round(cx + math.cos(cote) * loin, 3), round(cy + math.sin(cote) * loin, 3), 1.7]

    def note(p):
        d, angle = math.hypot(p[0] - cx, p[1] - cy), math.atan2(p[1] - cy, p[0] - cx) - cote
        return abs(d - loin) / loin + 0.7 * (1 - (abs(math.cos(angle)) if face else math.cos(angle)))

    places = [p for p in (plateau(scene["decor"], entries) or {}).get("yeux", []) if large + 2 < math.hypot(p[0] - cx, p[1] - cy) < 2 * loin and 0.6 < p[2] < 3.5]
    # La place prevue de face sert aussi de choix si toutes celles du jeu sont bouchees.
    choix, cibles = sorted(places, key=note)[:40] + [eye], [[*g["position"], 1.2] for g in gens[:4]]

    def hors_cadre(p):
        """Roles dont le depart sort de l'image (0,4 rad de part et d'autre du point vise)."""
        vise = math.atan2(cy - p[1], cx - p[0])
        return sum(abs(_ecart_angle(math.atan2(c[1] - p[1], c[0] - p[0]), vise)) > 0.37 for c in cibles)
    try:
        vus = []
        for p in choix:
            vus.append((_caches(p, cibles, scene["decor"], entries) + hors_cadre(p) + (2 if p is choix[-1] and loin > 12 else 0), len(vus), p))      # place calculee et lointaine : souvent hors du plateau
            if not vus[-1][0]:
                break
        eye = min(vus)[2]
    except (KeyError, ValueError, IndexError, TypeError):
        eye = choix[0]
    if hors_cadre(eye):
        # Trop etendu pour un plan fixe : il montre les departs, un vehicule finit par sortir de l'image.
        cx, cy = (sum(c[i] for c in cibles) / len(cibles) for i in (0, 1))
    cle = {"position": eye, "cible": [round(cx, 3), round(cy, 3), 1.05],
           "angle_vue": 0.8, "proche": 0.1, "roulis": 0.0}
    return [{"debut": 0.0, "fin": duree, "de": cle, "vers": cle, "lineaire": True}]


# ----- Bibliotheque -----
def dossier(nom):
    nom = os.path.basename(nom or "")
    if not nom or nom in (".", ".."):
        raise ValueError("scene")
    return os.path.join(DOSSIER, nom)


def nom_libre(titre, sauf=None):
    """(nom, dossier) : le nom demande, ou avec _02, _03... si une scene le porte deja (sauf `sauf`, celle qu'on renomme)."""
    base = (titre or "").strip()[:60] or "Scene"
    pris = {n.lower() for n in os.listdir(DOSSIER)} if os.path.isdir(DOSSIER) else set()
    pris.discard((sauf or "").lower())
    k, essai = 1, base
    while projets.nom_dossier(essai).lower() in pris:
        k += 1
        essai = f"{base}_{k:02d}"
    return essai, projets.nom_dossier(essai)


def contenu(scene):
    return {k: v for k, v in scene.items() if v is not None}


def poser_tenus(scene, tenus):
    """Accessoires de la scene, verifies d'apres ses roles ; le champ n'existe que s'il y en a."""
    import accessoires_creees
    scene["tenus"] = accessoires_creees.nettoyer(tenus, scene["acteurs"])
    if not scene["tenus"]:
        del scene["tenus"]


def poser_evenements(scene, liste):
    """Effets, sons et portes de la scene, verifies d'apres ses roles ; le champ n'existe que s'il y en a."""
    import evenements_crees
    scene["evenements"] = evenements_crees.nettoyer(liste, tous(scene))
    if not scene["evenements"]:
        del scene["evenements"]


def lire(nom):
    with open(os.path.join(dossier(nom), FICHIER), encoding="utf-8") as f:
        scene = json.load(f)
    if not isinstance(scene, dict) or not scene.get("decor"):
        raise ValueError(nom)
    scene.update(creee=True, modele=1)
    poser_roles(scene, tous(scene))
    poser_tenus(scene, scene.get("tenus"))
    poser_evenements(scene, scene.get("evenements"))
    scene["scene"] = str(scene.get("scene") or nom)
    return scene


def lister():
    """Scenes, la plus recemment enregistree d'abord : [{dossier, nom, decor, roles, duree, modifie, vignette}]."""
    out = []
    for nom in os.listdir(DOSSIER) if os.path.isdir(DOSSIER) else []:
        chemin = os.path.join(DOSSIER, nom, FICHIER)
        try:
            scene = lire(nom)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        duree = scene.get("duree") if isinstance(scene.get("duree"), (int, float)) else max([0.0] + [sum(duree_bloc(b) for b in a["blocs"] if not b.get("type")) for a in scene["acteurs"]])
        out.append({"dossier": nom, "uid": scene.get("uid"), "nom": scene["scene"], "decor": scene["decor"], "decor_mod": scene.get("decor_mod"), "roles": len(scene["acteurs"]), "duree": round(duree, 1),
                    "modifie": os.path.getmtime(chemin), "vignette": os.path.isfile(os.path.join(DOSSIER, nom, VIGNETTE))})
    return sorted(out, key=lambda s: -s["modifie"])


def enregistrer(nom, scene, vignette=None):
    """Ecrit la scene (fichier temporaire puis remplacement, comme projets.enregistrer) et sa vignette (adresse data:)."""
    import base64
    os.makedirs(dossier(nom), exist_ok=True)
    # Identifiant stable (le dossier change avec le nom) : les films qui utilisent la scene la retrouvent par lui.
    scene.setdefault("uid", uuid.uuid4().hex)
    chemin = os.path.join(dossier(nom), FICHIER)
    with open(chemin + ".tmp", "w", encoding="utf-8") as f:
        json.dump(contenu(scene), f, ensure_ascii=False, indent=1)
    os.replace(chemin + ".tmp", chemin)
    if isinstance(vignette, str) and vignette.startswith("data:image/jpeg;base64,"):
        with open(os.path.join(dossier(nom), VIGNETTE), "wb") as f:
            f.write(base64.b64decode(vignette.split(",", 1)[1]))


# ----- Dans un film (etape 3) -----
# Une scene de film garde une COPIE de la scene creee : {"creee": True, "scene": nom, "creation": {uid, roles, ambiance}} ; le
# projet marche donc sans la bibliotheque. "acteurs" reste la distribution du film (atelier.apply_film) ; places et blocs
# viennent de creation.roles. La bibliotheque est relue par l'uid : le film sait si sa copie est ancienne et peut la refaire.
AMBIANCE = ("objets", "camera", "lumiere", "meteo", "fond", "filtre", "etalonnage", "eclairage")
# Autres champs de la scene copies dans le film : accessoires tenus ; effets, sons et portes.
EN_PLUS = ("tenus", "evenements", "origine", "betes")
_LUES = {}


def _lue(nom):
    """lire(), gardee tant que le fichier n'a pas change ; le resultat ne se modifie pas."""
    chemin = os.path.join(dossier(nom), FICHIER)
    date = os.stat(chemin).st_mtime_ns
    if nom not in _LUES or _LUES[nom][0] != date:
        _LUES[nom] = date, lire(nom)
    return _LUES[nom][1]


def trouver(uid):
    """Dossier de la scene de la bibliotheque qui porte cet identifiant, None si elle n'y est plus."""
    for nom in sorted(os.listdir(DOSSIER)) if uid and os.path.isdir(DOSSIER) else []:
        try:
            if _lue(nom).get("uid") == uid:
                return nom
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return None


def personnage(role, r):
    """Acteur d'un role sans acteur du film : le personnage choisi dans le Scene Creator."""
    return {**copy.deepcopy({k: v for k, v in role.items() if k not in ("id", "nom", "position", "angle", "blocs", "debut", "regarde", "film")}), "role": r}


def _ambiance(scene):
    return {k: scene[k] for k in AMBIANCE if scene.get(k)}


def entrer(s, nom):
    """Copie la scene `nom` de la bibliotheque dans la scene de film s. Meme scene deja la (mise a jour) : la distribution
    suit ses roles (par identifiant) et les reglages d'ambiance changes dans le film restent ceux du film."""
    source = lire(nom)
    if not source.get("uid"):
        # Scene d'avant l'etape 3 : elle recoit son identifiant (et ceux de ses roles et blocs) dans son fichier.
        enregistrer(nom, source)
    avant = s.get("creation") if s.get("creee") else None
    suite = bool(avant) and avant["uid"] == source["uid"]
    place = suite and (s["decor"], s.get("decor_mod")) == (source["decor"], source.get("decor_mod"))
    neuve = _ambiance(source)
    for k in AMBIANCE:
        if place and (s.get(k) or None) != avant["ambiance"].get(k):
            continue
        if k in neuve:
            s[k] = copy.deepcopy(neuve[k])
        else:
            s.pop(k, None)
    if suite:
        rang = {a["id"]: r for r, a in enumerate(source["acteurs"])}
        vers = {r: rang[a["id"]] for r, a in enumerate(avant["roles"]) if a["id"] in rang}
        s["liens"] = {str(vers[int(r)]): k for r, k in s.get("liens", {}).items() if int(r) in vers}
        s["retires"] = [vers[r] for r in s.get("retires", []) if r in vers]
        # Un personnage de la scene pas retouche dans le film reprend celui de la bibliotheque (atelier.apply_film).
        s["acteurs"] = [{**a, "role": vers[a["role"]]} for a in s.get("acteurs", []) if a["role"] in vers and a != personnage(avant["roles"][a["role"]], a["role"])]
    else:
        s["retires"] = []
        for k in ("liens", "reglages", "pantins"):
            s.pop(k, None)
    s.update(creee=True, scene=source["scene"], decor=source["decor"], accessoires={}, creation={"uid": source["uid"], "roles": copy.deepcopy(source["acteurs"]), "ambiance": copy.deepcopy(neuve)})
    for k in EN_PLUS:
        if source.get(k):
            s["creation"][k] = copy.deepcopy(source[k])
    if source.get("decor_mod"):
        s["decor_mod"] = source["decor_mod"]
    else:
        s.pop("decor_mod", None)


def perimee(s):
    """Vrai si la scene de la bibliotheque a change depuis sa copie dans la scene de film s."""
    nom = trouver(s["creation"]["uid"])
    if not nom:
        return False
    source, copie = _lue(nom), s["creation"]
    return (source["scene"], source["decor"], source.get("decor_mod"), source["acteurs"], [source.get(k) for k in EN_PLUS], _ambiance(source)) != (s["scene"], s["decor"], s.get("decor_mod"), copie["roles"], [copie.get(k) for k in EN_PLUS], copie["ambiance"])


def rendre_a_la_bibliotheque(s):
    """Dossier de la scene d'origine, pour la modifier ; disparue de la bibliotheque : refaite d'apres la copie du film."""
    nom = trouver(s["creation"]["uid"])
    if nom is None:
        titre, nom = nom_libre(s["scene"])
        scene = {"creee": True, "scene": titre, "uid": s["creation"]["uid"], "decor": s["decor"], "modele": 1, "acteurs": copy.deepcopy(s["creation"]["roles"]), **copy.deepcopy(s["creation"]["ambiance"])}
        if s.get("decor_mod"):
            scene["decor_mod"] = s["decor_mod"]
        for k in EN_PLUS:
            if s["creation"].get(k):
                scene[k] = copy.deepcopy(s["creation"][k])
        enregistrer(nom, scene)
    return nom


def renommer(ancien, nouveau):
    if ancien and ancien != nouveau and os.path.isdir(dossier(ancien)):
        os.rename(dossier(ancien), dossier(nouveau))


def supprimer(nom):
    if not os.path.isfile(os.path.join(dossier(nom), FICHIER)):
        raise ValueError(nom)
    projets.corbeille(dossier(nom))


def vignette(nom):
    chemin = os.path.join(dossier(nom), VIGNETTE)
    return open(chemin, "rb").read() if os.path.isfile(chemin) else None


if __name__ == "__main__":
    import collections
    print(DOSSIER)
    for s in lister():
        print(s)
    solo = {n: f for n, f in catalogue()["fiches"].items() if seul(f)}
    print(len(solo), collections.Counter(f["c"] for f in solo.values()).most_common())
    print("autres :", [n for n, f in solo.items() if f["c"] == "autres"][::12][:60])
