"""Vue 3D d'une scene : un petit serveur local sert le decor et les objets a une page WebGL du navigateur."""
import collections, io, json, math, os, re, struct, sys, threading, time, urllib.parse, webbrowser, zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import acteurs, analyse_lib, creer, effets, export_video, flm, gltf_import, journal, langues, libelles, machinima_textes, memoire_disque, meteo, mods, msh, phares, stars

_SANS_MODELE_MOD = threading.local()
_DECORS = None        # modeles des decors du jeu (Vue.est_decor)


# Pantin d'un role sans acteur : le mannequin de bois du jeu (woodenman.msh, texture woody.dds, cite par MoviesSE.exe),
# meme squelette de 30 os que les corps : il joue les animations de la scene telles quelles.
PUPPET = {"tete": "head_m_white_man7.hd", "costume": "m_none.cos"}
PUPPET_MESH = "woodenman.msh"
# Morceaux d'objet que le logiciel tient immobiles pendant toute la scene, a leur place du debut de la prise (correction
# propre au logiciel, demandee le 2026-11-12 ; le jeu, lui, les bouge). Boitier du telephone mural (p_phone_wall_1-3,
# p_phone_booth_half) : phone_direct_left.anm (wall_phone_talk, 8 scenes) le met a 0,52 m devant l'acteur au lieu de sa
# place au mur (0,65 a 0,87 m, ou un autre lieu a plusieurs metres) : il sautait vers l'acteur puis revenait.
FIXED_PARTS = ("wallphone_ca_",)
# Pieces du decor rendues a un acteur pour une animation, dans UNE scene d'UN decor (propre au logiciel, demande de
# l'utilisateur le 2026-11-13 ; bug du jeu verifie en jeu) : (decor, scene) -> {animation: [bits des noeuds _sa_]}.
# firey_exit de set_citystreet : le role 0 passe par le noeud de type 4 N10845 (masque de decor NUL, FUN_00a41360) puis
# joue door_pull_rght_point_slam devant la porte rouge door_sa_ bit 4 (-15,83 ; 7,82) : dans le jeu la porte reste fermee.
DECOR_RENDU = {("set_citystreet", "firey_exit"): {"door_pull_rght_point_slam.anm": [4]}}
# Fondus ajoutes, dans UNE scene d'UN decor (propre au logiciel, demande de l'utilisateur le 2026-11-14) : (decor, scene)
# -> {animation : secondes}. monster_stalk_girl de set_corridortz1 (025_monster_stalk_girl.flm) : le personnage a terre
# passe de hor_p1_idle a hor_p1_2_p2 a 3,2 s par un lien SANS fondu (noeud 6 -> 7, duree 0 ; FUN_00a017f0 : 0 = pas de
# fondu) ; les deux poses different de 2 cm au bassin et 10 cm a la tete : saut, present aussi dans le jeu (video "Mon film
# fondu anm.mp4" : une seule image change fortement a 3,18 s). Ici : fondu de 0,2 s (duree du fondu par defaut du jeu).
# Meme saut mesure (101 mm a 3,2 s, meme raccord) dans les 23 autres decors de la scene (12 fichiers .flm) : tous ajoutes.
FONDUS_AJOUTES = {(decor, "monster_stalk_girl"): {"hor_p1_2_p2.anm": 0.2} for decor in (
    "set_alleyway", "set_bar", "set_citycorridor", "set_corridortz1", "set_corridortz2", "set_corridortz3", "set_corridortz3_v2",
    "set_corridortz4", "set_diner", "set_hotelbedroom", "set_hotelbedroom_shabby", "set_landscape_alienplanet",
    "set_landscape_battlefield", "set_landscape_desert", "set_landscape_field", "set_landscape_forest", "set_landscape_jungle",
    "set_livingroom", "set_livingroom_modern", "set_municipal", "set_office", "set_rooftop", "set_shackexterior",
    "set_subwaystation")}
# political_speech de set_municipal (2026-11-17, demande de l'utilisateur : figurant du role 6 qui saute a 2,1 s, angry_idle
# -> shake_fist par un lien sans fondu, comme dans le jeu). Ecart mesure entre la fin de l'animation quittee et le debut de la
# suivante (articulations du corps, tous reglages d'humeur) : 20,6 cm vers angry_into, shake_fist et angry_idle_shout
# (depuis shake_fist), 16,6 cm vers sad_cycle, funeral_male_tear, funeral_male_hedshake, funeral_male_idle,
# chat_sad_listen ; les autres enchainements de la scene restent sous 5 cm (non touches). Fondu de 0,2 s a ces entrees
# (sans effet quand la pose ne change pas : angry_idle -> angry_idle_shout, 0 cm).
FONDUS_AJOUTES[("set_municipal", "political_speech")] = {a: 0.2 for a in (
    "angry_into.anm", "shake_fist.anm", "angry_idle_shout.anm", "sad_cycle.anm", "funeral_male_tear.anm",
    "funeral_male_hedshake.anm", "funeral_male_idle.anm", "chat_sad_listen.anm")}
# Objets lâches a la fin de leur dernier pas, dans UNE scene d'UN decor (propre au logiciel, demande de l'utilisateur le
# 2026-11-13) : (decor, scene) -> numeros d'objet. van_drop_papers : le paquet de journaux, jete sur le trottoir a 4,4 s
# mais jamais decroche par la scene, disparait dans le jeu (verifie) ; ici il reste a sa derniere pose (meme figeage que
# les objets lâches, vue3d.html drawProp). Meme correction demandee pour set_citystreet_commercial le 2026-11-14 (meme
# 015_van_drop_papers.flm, meme disparition).
# cry_grave de set_graveyard (2026-11-15, seul decor qui la joue, 027_cry_grave.flm) : reglages Moyen et Long, le bouquet
# jete sur le cercueil par cry_throw_flowers (9,5 a 13,6 s) n'a plus de piste ensuite ni de place de repos : il disparait
# aussitot ; ici il reste sur le cercueil.
OBJETS_LACHES = {("set_citystreet", "van_drop_papers"): [0], ("set_citystreet_commercial", "van_drop_papers"): [0],
                 ("set_graveyard", "cry_grave"): [0]}
# mur_fall_door (2026-11-18, set_office, demande de l'utilisateur) : le couteau dans le dos du role 0 (objet 0, blade_fake)
# n'a de piste que dans la chute (mur_fall_flat / mur_fall_back / mur_fall_knees) ; la pose de mort qui suit
# (dead_front_idle_subtle_2, dead_back_idle_subtle) n'en a pas -> il disparaissait a 1,9 s (2,8 / 3,7 s selon le reglage),
# comme dans le jeu (regle de villain_dies). Le corps ne bouge plus (dos et bassin a moins de 4 mm au raccord) : fige a sa
# derniere pose, il reste plante. Memes 8 fichiers .flm (setid 3, 5, 13, 14, 16, 29, 33, 34), couteau = objet 0 partout.
OBJETS_LACHES.update({(decor, "mur_fall_door"): [0] for decor in (
    "set_bar", "set_office", "set_livingroom", "set_livingroom_modern", "set_bathroom", "set_bathroom_30s", "set_barracks",
    "set_shackinterior", "set_saloobedroom", "set_jail", "set_jail_modern")})
# brawl_break_up de set_saloon (2026-11-18, demande de l'utilisateur, seul decor qui la joue : 032_brawl_break_up.flm) : la
# chaise qui casse (objet 0, p_chair_breaking) n'a qu'un pas, wes_smashchair.anm de 4,5 a 7,8 s ; ensuite elle revenait
# intacte a sa place de repos et les debris disparaissaient. Figee a la fin de son pas : debris au sol jusqu'a la fin.
OBJETS_LACHES[("set_saloon", "brawl_break_up")] = [0]
# Parties de cartes (animations cards_*) : regle generale du logiciel, vue3d.Vue.regles_cartes (2026-11-18 ; relevee sur
# the_card_game compare a l'export du jeu "Mon film poker.mp4", puis etendue aux autres parties : poker de figurants
# 032_x_l_poker_dealer dans brawl_break_up). Les mecanismes ci-dessous restent pour d'autres cas.
# Objet cache jusqu'a ce que sa 1re piste le fasse bouger (vue3d.html "cache_avant") : (decor, scene) -> objets.
OBJETS_APPARUS = {}
# Cartes cachees quand l'eventail qui les ramasse apparait (vue3d.html "cache_apres") : (decor, scene) -> {eventail: cartes}.
OBJETS_RAMASSES = {}
# Piste d'un autre nom pour un objet (indice 1000 + objet, /piste) : (decor, scene) -> {objet: (animation, noeud, piste)}.
PISTES_RENOMMEES = {}
# Raccord d'un pas sur la pose ou l'objet a ete laisse (vue3d.html raccordPiste) : (decor, scene) -> {objet: animation}.
RACCORDS = {}
CARTE_SEULE = re.compile(r"p_card(_\d+)?\.msh$")
CARTES_EVENTAIL = re.compile(r"p_card_fan(_\d+)?\.msh$")
# Place de repos recalee sur la 1re image de la 1re piste de l'objet (propre au logiciel, demande de l'utilisateur le
# 2026-11-18) : (decor, scene) -> objets. brawl_break_up : la piste chair_ca_ de wes_smashchair.anm prend la chaise 9,7 cm
# plus loin (x monde, sans rotation) que sa place du .flm -> saut a 4,5 s, au debut du pas, quand le figurant l'attrape
# (il la bascule des 0,25 s). La chaise est posee des le debut la ou la piste la prend : plus de saut, mains justes.
# bar_brawl_ws (meme jour, meme decor, reglage Long seulement : role 0, wes_smashchair de 13,4 a 16,7 s, meme saut quand il
# attrape la chaise ; Rapide et Moyen ne l'animent pas, sex_dance de set_bar, l'autre scene qui la place, jamais).
REPOS_RECALES = {("set_saloon", "brawl_break_up"): [0], ("set_saloon", "bar_brawl_ws"): [0]}
# Figurants retires, dans UNE scene d'UN decor (propre au logiciel, demande de l'utilisateur le 2026-11-15) : (decor, scene)
# -> sous-scenes dont les figurants libres ne sont pas joues. Le jeu charge toutes les sous-scenes listees par la scene
# (FUN_0097b500). group_move et chat_up de set_diner listent 008_x_c_eat_talk (deux convives face a face, le 2e assis en
# -2,96 ; 1,98) ET 008_x_d_talk (un seul figurant, assis a la meme place) : deux pantins l'un dans l'autre. Seules ces deux
# scenes du decor chargent les deux. Ici : 008_x_d_talk retire (le couple de x_c_eat_talk reste complet). Un acteur attribue
# a ce role joue quand meme.
# Arrets ajoutes sur un trajet, dans UNE scene d'UN decor (propre au logiciel, BUG DU JEU corrige a la demande de
# l'utilisateur le 2026-11-17) : (decor, scene) -> {animation de marche du pas : reglage}. press de set_municipal (reglage
# Humeur marche Normal) : le role 0 suit de 4,3 a 7,8 s un trajet dont les points de controle montent de z 0 a 2,09 (sol
# pourtant plat) ; la course etant mesuree en 3D, il n'avance plus que de 0,13 a 0,3 m/s a plat de 4,9 a 6,7 s pendant que
# walk_v1_left_gesture.anm fait des pas de 0,83 m/s : il pietine (aussi dans le jeu). Le pas est coupe en trois : marche
# (meme animation, a sa vitesse) jusqu'au point le plus lent (instant "arret"), discours debout (animations "debout", fondu
# "fondu"), puis reprise par "sortie" a sa vitesse, arrivee au meme point a la meme fin. Trajets mis a plat (z = 0) : leur
# course est alors celle du sol.
ARRETS_AJOUTES = {("set_municipal", "press"): {"walk_v1_left_gesture.anm": {
    "arret": 5.8, "debout": ["chat_fdly_talk_gesture.anm", "idle_male.anm"], "sortie": "walk.anm", "fondu": 0.25}}}


def _bezier_split(p, u):
    """Courbe de Bezier cubique coupee au parametre u (de Casteljau) : (gauche, droite)."""
    import numpy as np
    p = np.asarray(p, dtype=float)
    a, b, c = p[:3] + (p[1:] - p[:3]) * u
    d, e = a + (b - a) * u, b + (c - b) * u
    f = d + (e - d) * u
    return [p[0], a, d, f], [f, e, c, p[3]]


def ajouter_arrets(timelines, specs, entries):
    """Exception ARRETS_AJOUTES : coupe chaque pas de marche concerne en marche / arret / reprise (sur place)."""
    import numpy as np
    if not specs:
        return timelines
    def speed(anim):
        b = acteurs.parse_anm(msh.read(anim, entries))
        return abs(b["deplacement"][0]) / max((b["images"] - 1) / 30.0, 1e-3)
    def flat(points):
        return [[round(float(q[0]), 5), round(float(q[1]), 5), 0.0] for q in points]
    def length(points):
        q = np.asarray(points, dtype=float)
        ts = np.linspace(0, 1, 257)[:, None]
        c = (1 - ts) ** 3 * q[0] + 3 * (1 - ts) ** 2 * ts * q[1] + 3 * (1 - ts) * ts ** 2 * q[2] + ts ** 3 * q[3]
        return float(np.sum(np.hypot(*np.diff(c[:, :2], axis=0).T)))
    for steps in timelines:
        out = []
        for step in steps:
            spec = specs.get(step.get("animation"))
            if not spec or "trajet" not in step or not step["debut"] < spec["arret"] < step["fin"]:
                out.append(step)
                continue
            # Point du trajet ou la vue (along : course 3D) se trouve a l'instant "arret".
            p = np.asarray(step["trajet"], dtype=float)
            ts = np.linspace(0, 1, 65)
            c = np.array([(1 - t) ** 3 * p[0] + 3 * (1 - t) ** 2 * t * p[1] + 3 * (1 - t) * t ** 2 * p[2] + t ** 3 * p[3] for t in ts])
            run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))])
            want = (spec["arret"] - step["debut"]) / (step["fin"] - step["debut"]) * run[-1]
            i = int(min(64, max(1, np.searchsorted(run, want))))
            u = (i - 1 + (want - run[i - 1]) / max(run[i] - run[i - 1], 1e-9)) / 64
            left, right = _bezier_split(p, u)
            left, right = flat(left), flat(right)
            tangent = np.asarray(right[1]) - np.asarray(right[0])
            if np.hypot(*tangent[:2]) < 1e-6:
                tangent = np.asarray(left[3]) - np.asarray(left[2])
            cap = float(np.arctan2(tangent[1], tangent[0]))
            t1 = step["debut"] + length(left) / speed(step["animation"])
            t2 = step["fin"] - length(right) / speed(spec["sortie"])
            if not t1 < t2:
                out.append(step)
                continue
            base = {k: v for k, v in step.items() if k not in ("trajet", "fin", "debut", "animation", "position", "cap", "fondu")}
            out.append({**base, "debut": step["debut"], "animation": step["animation"], "position": left[0], "cap": step["cap"], "trajet": left, "fin": round(t1, 3), "fondu": step.get("fondu", 0.2)})
            t = t1
            for k, anim in enumerate(spec["debout"]):
                if t >= t2 - 0.05:
                    break
                end = t2 if k == len(spec["debout"]) - 1 else min(t2, t + (lambda b: (b["images"] - 1) / 30.0)(acteurs.parse_anm(msh.read(anim, entries))))
                out.append({**base, "debut": round(t, 3), "animation": anim, "position": [left[3][0], left[3][1], step["trajet"][3][2]], "cap": cap, "deplacement": [0.0, 0.0, 0.0, 0.0], "fin": round(end, 3), "fondu": spec["fondu"]})
                t = end
            out.append({**base, "debut": round(t2, 3), "animation": spec["sortie"], "position": right[0], "cap": cap, "trajet": right, "fin": step["fin"], "fondu": spec["fondu"]})
        steps[:] = out
    return timelines


# Escaliers (regle propre au logiciel, demande de l'utilisateur le 2026-11-18 ; ecart volontaire avec le jeu) : decor ->
# escaliers. Le jeu fait monter et descendre les escaliers avec une marche ordinaire sur un trajet (stairs_walk :
# walk_v1, walk_f_sexy_2) : le corps suit le sol de marche, les pieds, animes pour un sol plat, rentrent dans les marches
# (capture du jeu de l'utilisateur). Il a pourtant des animations d'escalier, faites pour des marches de 20 x 25 cm :
# walk_stairs_up_in / walk_stairs_up (2 marches : 0,5 m, +0,4 m, 1,2 s) / walk_stairs_up_even_out (+0,2 m) et
# walk_stairs_down_in (-0,2 m) / walk_stairs_down (-0,4 m) / walk_stairs_down_odd_out (0 m). Le figurant de la sous-scene
# 032_x_u_stairs_1 (bar_brawl_ws) monte l'escalier du Saloon avec : entree au noeud (4,663 ; 1,529 ; 0,2) cap 2,187,
# 4 cycles, sortie even_out, puis marche depuis (3,146 ; 3,671 ; 2,0) : pieds poses sur les marches dans la vue. Contremarches
# mesurees le long de cet axe (sol dessine) : tous les 25 cm de d = 0,52 a 2,52 m, 9 marches de 20 cm, plus de 1,2 m de large.
# Ici : une marche (trajet, animation walk* sans objet tenu) qui passe par les deux bouts d'un escalier y prend la sequence du jeu, a la
# vitesse de ses animations (choix de l'utilisateur), dans l'axe de l'escalier, avec l'ecart de cote du trajet (borne a
# "cote") ; la suite du role est decalee d'autant et la prise rallongee (vue3d.Vue.cast).
# bas : noeud d'entree de la montee ; longueur : avance de la sequence de montee (0,231 + 4 x 0,4995 + 0,3955) ; descente :
# entree a "haut_descente" le long de l'axe depuis bas, cap oppose (voir VERIFIE plus bas).
# z_bas / z_haut : hauteur du sol aux deux bouts ; ecart : distance de cote voulue entre deux roles dans l'escalier en meme
# temps (2026-11-18 : la femme de stairs_walk, plus rapide au depart, rattrapait l'homme a 42 cm de cote, epaules l'une dans
# l'autre).
# Hauteur du corps (2026-11-18, "trop saccade" pour l'utilisateur) : le jeu pose chaque pas sur le sol de marche (z = sol sous
# le noeud + deplacement, FUN_00973350), qui est en marches : sur chaque cycle le corps restait a plat puis montait de 20 cm en
# 0,15 s. Ici : montee reguliere du deplacement de l'animation (+0,4 m par cycle sur toute sa duree), comme les pas
# "interpole" (acteurs._ground_paths), depuis z_bas (montee) ou z_haut (descente).
# Escaliers de tous les decors (2026-11-18, demande de l'utilisateur) : escaliers.json, ecrit par escaliers.py (volees droites
# de 3 marches ou plus au gabarit 20 x 25 cm, trouvees dans le sol de marche ; Saloon : place du figurant du jeu). Par volee :
# bas, cap, marches, z_bas, z_haut, largeur, haut_descente. Ici : cote (ecart de cote permis) = demi-largeur - 25 cm,
# proche (distance aux deux bouts pour qu'un trajet compte) = 60 cm ou la demi-largeur, ecart entre deux roles 60 cm.
def charger_escaliers():
    try:
        with open(os.path.join(HERE, "escaliers.json"), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for decor, flights in data.items():
        out[decor] = [{**s, "bas": tuple(s["bas"]), "cote": max(0.0, s["largeur"] / 2 - 0.25), "proche": max(0.6, s["largeur"] / 2), "ecart": 0.6}
                      for s in flights if s.get("marches", 0) >= 3]
    return out


ESCALIERS = charger_escaliers()


def sequence_escalier(marches, up):
    """Animations d'une volee de "marches" marches : entree, cycles (2 marches chacun), sortie. Montee : entree 0 marche,
    sortie even_out 1 / odd_out 2 ; descente : entree 1 marche, sortie odd_out 0 / even_out 1."""
    names = ESCALIER_MONTEE if up else ESCALIER_DESCENTE
    odd = marches % 2 == 1
    if up:
        return [names[0]] + [names[1]] * ((marches - 1) // 2 if odd else (marches - 2) // 2) + ["walk_stairs_up_even_out.anm" if odd else "walk_stairs_up_odd_out.anm"]
    return [names[0]] + [names[1]] * ((marches - 1) // 2 if odd else (marches - 2) // 2) + ["walk_stairs_down_odd_out.anm" if odd else "walk_stairs_down_even_out.anm"]
# Rythme de chaque role dans l'escalier (2026-11-18, propre au logiciel) : une seule animation d'escalier, faite pour un homme ;
# deux roles cote a cote la jouaient a l'identique et au meme instant ("parfaitement synchronise, pas naturel" pour
# l'utilisateur). Vitesse de lecture par role (pas "vitesse", vue3d.html poseAtSol), duree des pas d'autant.
ESCALIER_RYTHMES = (1.0, 0.93, 1.06, 0.96, 1.03)
# Marches remplacees dans un escalier (2026-11-18, 2_enter_cold : les deux roles frigorifies, walk_cold_cycle, descendaient
# normalement ; demande de l'utilisateur) : seulement les marches ordinaires, sans etat a jouer. Les marches qui jouent quelque
# chose (froid, blessure, ivresse, peur, tristesse, furtivite, zombie, robot, age, colere, regards et gestes en marchant, et
# walk_sexy, la marche vedette de walk_sexy_fem) gardent la marche du jeu. walk_f_sexy_2 (femme de stairs_walk) : gardee.
ESCALIER_MARCHES = {"walk.anm", "walk_v1.anm", "walk_v1_fem.anm", "walk_male.anm", "walk_male_2.anm", "walk_male_variant.anm",
                    "walk_male_variant_2.anm", "walk_fem_2.anm", "walk_fem_cycle.anm", "walk_fem_variant.anm", "walk_female_middle.anm",
                    "walk_fem_dress.anm", "walk_fem_short_skirt.anm", "walk_casual.anm", "walk_casual_stroll.anm", "walk_f_sexy_2.anm",
                    "walk_fem_mature.anm", "walk_male_mature.anm", "walk_cowboy_normal.anm"}
ESCALIER_MONTEE = ("walk_stairs_up_in.anm", "walk_stairs_up.anm", "walk_stairs_up_even_out.anm")
ESCALIER_DESCENTE = ("walk_stairs_down_in.anm", "walk_stairs_down.anm", "walk_stairs_down_odd_out.anm")


def emprunter_escaliers(timelines, decor, entries):
    """Exception ESCALIERS : remplace la traversee d'un escalier par une marche par la sequence d'escalier du jeu.
    Renvoie (timelines, retard le plus grand d'un role, en s)."""
    import numpy as np
    stairs = ESCALIERS.get(decor)
    if not stairs:
        return timelines, 0.0
    infos = {}
    def info(anim):
        if anim not in infos:
            b = acteurs.parse_anm(msh.read(anim, entries))
            ticks = flm.clip_ticks(anim, entries)
            infos[anim] = (list(b["deplacement"]), (ticks - 1) / 10.0 if ticks > 1 else (b["images"] - 1) / 30.0)
        return infos[anim]
    def curve(p, n=129):
        q = np.asarray(p, dtype=float)
        ts = np.linspace(0, 1, n)[:, None]
        return (1 - ts) ** 3 * q[0] + 3 * (1 - ts) ** 2 * ts * q[1] + 3 * (1 - ts) * ts ** 2 * q[2] + ts ** 3 * q[3], ts[:, 0]
    def length(p):
        c, _ = curve(p, 257)
        return float(np.sum(np.hypot(*np.diff(c[:, :2], axis=0).T)))
    import copy
    # Garde-fou (2026-11-18, revue des 3 400 scenes des decors a escaliers) : apres le debut de la traversee, aucune animation a
    # plusieurs acteurs ne doit suivre dans la scene (le retard ferait arriver le role trop tard a l'interaction).
    def actors(anim):
        return msh.read(anim, entries)[4] if anim in entries else 1
    multi = sorted(st["debut"] for steps in timelines for st in steps if st.get("animation") and actors(st["animation"]) > 1)
    records = []
    passe(copy.deepcopy(timelines), stairs, info, curve, length, {}, records, entries, multi)
    # Roles dans le meme escalier en meme temps : ecartes de "ecart", autour de leur milieu, dans la largeur ("cote").
    sides = {}
    for a in range(len(records)):
        for b in range(a + 1, len(records)):
            ra, rb = records[a], records[b]
            if ra["escalier"] != rb["escalier"] or ra["fin"] <= rb["debut"] or rb["fin"] <= ra["debut"]:
                continue
            st = stairs[ra["escalier"]]
            sa, sb = sides.get(ra["cle"], ra["cote"]), sides.get(rb["cle"], rb["cote"])
            if abs(sa - sb) >= st["ecart"]:
                continue
            mid = max(-st["cote"] + st["ecart"] / 2, min(st["cote"] - st["ecart"] / 2, (sa + sb) / 2))
            lo, hi = mid - st["ecart"] / 2, mid + st["ecart"] / 2
            sides[ra["cle"]], sides[rb["cle"]] = (lo, hi) if sa <= sb else (hi, lo)
    return passe(timelines, stairs, info, curve, length, sides, [], entries, multi)


def passe(timelines, stairs, info, curve, length, sides, records, entries, multi=()):
    """Une passe de emprunter_escaliers : sides {(role, pas): cote impose} ; records recoit chaque traversee."""
    import numpy as np
    worst = 0.0
    for role, steps in enumerate(timelines):
        out, shift = [], 0.0
        for index, step in enumerate(steps):
            step = dict(step)
            for key in ("debut", "fin", "tenu"):
                if key in step and step[key] is not None:
                    step[key] = round(step[key] + shift, 3)
            anim = step.get("animation") or ""
            # Marche sans objet tenu : une marche qui porte un objet (walk_scanner : piste du scanner) le perdrait, les
            # animations d'escalier n'ont aucune piste d'objet.
            # Marche a un seul acteur (2_enter_carry : walk_shlder_carry, deux acteurs, l'un porte l'autre).
            if ("trajet" not in step or anim not in ESCALIER_MARCHES or step.get("fin") is None
                    or anim not in entries or msh.read(anim, entries)[5] or msh.read(anim, entries)[4] > 1
                    or any(t > step["debut"] - shift - 1e-6 for t in multi)):
                out.append(step)
                continue
            done = False
            for which, st in enumerate(stairs):
                u = np.array([np.cos(st["cap"]), np.sin(st["cap"])])
                n = np.array([-u[1], u[0]])
                bottom = np.array(st["bas"], dtype=float)
                top = bottom + u * sum(info(name)[0][0] for name in sequence_escalier(st["marches"], True))
                c, ts = curve(step["trajet"])
                xy = c[:, :2]
                i_bas = int(np.argmin(np.linalg.norm(xy - bottom, axis=1)))
                i_haut = int(np.argmin(np.linalg.norm(xy - top, axis=1)))
                # Passe par les deux bouts (a moins de "proche" de l'axe a chaque bout) et monte ou descend franchement.
                lat_bas, lat_haut = float((xy[i_bas] - bottom) @ n), float((xy[i_haut] - top) @ n)
                if abs(lat_bas) > st["proche"] or abs(lat_haut) > st["proche"] or abs(float((xy[i_bas] - bottom) @ u)) > st["proche"] \
                        or abs(float((xy[i_haut] - top) @ u)) > st["proche"] or i_bas == i_haut:
                    continue
                up = i_bas < i_haut
                side = float(np.clip((lat_bas + lat_haut) / 2, -st["cote"], st["cote"]))
                # Cote vu de la montee ; en descente le meme cote (n ne change pas : axe de montee).
                side = sides.get((role, index), side)
                names = ESCALIER_MONTEE if up else ESCALIER_DESCENTE
                start = (bottom + n * side) if up else (bottom + u * st["haut_descente"] + n * side)
                heading = st["cap"] if up else st["cap"] + np.pi
                sequence = sequence_escalier(st["marches"], up)
                # Bout de la sequence : ou la marche reprend.
                pos, travel = start.copy(), 0.0
                for name in sequence:
                    travel += info(name)[0][0]
                end = start + np.array([np.cos(heading), np.sin(heading)]) * travel
                # Coupe du trajet aux points les plus proches de l'entree et de la sortie de l'escalier.
                i_in = int(np.argmin(np.linalg.norm(xy - start, axis=1)))
                i_out = int(np.argmin(np.linalg.norm(xy - end, axis=1)))
                if not i_in < i_out:
                    continue
                total = length(step["trajet"])
                speed = total / max(step["fin"] - step["debut"], 1e-3)
                left, rest = _bezier_split(step["trajet"], ts[i_in])
                middle, right = _bezier_split(rest, (ts[i_out] - ts[i_in]) / max(1 - ts[i_in], 1e-9))
                # Bouts recales sur l'entree et la sortie (le trajet passe a quelques cm), poignees deplacees d'autant.
                def recale(points, k, target):
                    points = [np.asarray(q, dtype=float).copy() for q in points]
                    delta = np.array([target[0] - points[k][0], target[1] - points[k][1], 0.0])
                    points[k] += delta
                    points[1 if k == 0 else 2] += delta
                    return [[round(float(q[0]), 5), round(float(q[1]), 5), round(float(q[2]), 5)] for q in points]
                left, right = recale(left, 3, start), recale(right, 0, end)
                t_in = step["debut"] + length(left) / speed
                walk_after = length(right) / speed
                base = {k: v for k, v in step.items() if k not in ("trajet", "sol", "fin", "debut", "animation", "position", "cap", "fondu", "tenu", "deplacement")}
                pieces = []
                # Marche d'approche quasi nulle, ou qui part a contresens de l'escalier (plus de 60 degres) : pas de marche,
                # l'escalier commence au debut du pas. stairs_walk : l'homme part au pied de l'escalier ; ecarte de 18 cm, il
                # faisait 22 cm de marche presque a reculons, tourne de 45 degres, puis faisait face d'un coup a l'escalier (vu
                # par l'utilisateur). La femme garde ses 57 cm d'approche (et son retard : sans eux, les deux demarraient
                # l'escalier au meme instant).
                approach = np.asarray(left[3][:2], dtype=float) - np.asarray(left[0][:2], dtype=float)
                aligned = np.hypot(*approach) > 1e-6 and (approach / np.hypot(*approach)) @ np.array([np.cos(heading), np.sin(heading)]) > 0.5
                if length(left) > 0.15 and aligned:
                    pieces.append({**step, "trajet": left, "fin": round(t_in, 3)})
                else:
                    t_in = step["debut"]
                t, pos, z = t_in, start.copy(), st["z_bas"] if up else st["z_haut"]
                rate = ESCALIER_RYTHMES[role % len(ESCALIER_RYTHMES)]
                for k, name in enumerate(sequence):
                    move, dur = info(name)
                    dur = dur / rate
                    pieces.append({**base, "debut": round(t, 3), "animation": name, "position": [round(float(pos[0]), 5), round(float(pos[1]), 5), round(z, 4)],
                                   "cap": round(float(heading), 5), "deplacement": move, "fin": round(t + dur, 3), "fondu": step.get("fondu", 0.2) if k == 0 else 0.0,
                                   "escalier": True, "interpole": True, **({"vitesse": rate} if rate != 1 else {})})
                    pos = pos + np.array([np.cos(heading), np.sin(heading)]) * move[0]
                    z += move[2]
                    t += dur
                records.append({"cle": (role, index), "escalier": which, "cote": side, "debut": t_in, "fin": t})
                if length(right) > 0.05:
                    tangent = np.asarray(right[1]) - np.asarray(right[0])
                    pieces.append({**base, "debut": round(t, 3), "animation": anim, "position": right[0], "cap": step.get("cap") if np.hypot(*tangent[:2]) < 1e-6 else round(float(np.arctan2(tangent[1], tangent[0])), 5),
                                   "trajet": right, "fin": round(t + walk_after, 3), "fondu": 0.2})
                    t += walk_after
                extra = t - step["fin"]
                out.extend(pieces)
                shift += extra
                done = True
                break
            if not done:
                out.append(step)
        steps[:] = out
        worst = max(worst, shift)
    return timelines, round(worst, 3)


FIGURANTS_RETIRES = {("set_diner", "group_move"): ["008_x_d_talk.flm"], ("set_diner", "chat_up"): ["008_x_d_talk.flm"]}
# Objets figes entre deux pistes, dans UNE scene d'UN decor (propre au logiciel, demande de l'utilisateur le 2026-11-15) :
# (decor, scene). Entre deux pas, le porteur joue une animation sans piste pour l'objet ; le jeu (et la vue) le remettent a
# sa place de repos, avec la forme propre du modele. card_write (meme fichier dans 7 decors) : la carte, fermee par
# dsk_idle_card_closed jusqu'a 2,1 s, s'ouvre d'un coup pendant dsk_sit_idle (2,1 a 4,3 s, gros plan sur la carte : le
# modele p_card_* est ouvert au repos) puis se referme au debut de dsk_open_card ; bug aussi dans le jeu (verifie par
# l'utilisateur). Ici : jusqu'a son pas suivant, l'objet garde la pose de la fin de son pas (meme figeage que "lache").
TROUS_FIGES = {(decor, "card_write") for decor in ("set_bar", "set_office", "set_diner", "set_schoollibrary", "set_saloon",
                                                    "set_jail", "set_jail_modern")}
# Portieres posees par les animations, dans UNE scene d'UN decor (propre au logiciel, demande de l'utilisateur le
# 2026-11-14) : (decor, scene). van_pull_away : de 0 a 1 s le conducteur joue van_drvr_idle_parked, sans piste de portiere ;
# comme le jeu (FUN_00a46cf0 / FUN_0097e3c0 : piste, sinon derniere matrice, sinon place propre), les portieres sont a leur
# place de repos du modele, ~1 cm a cote de celle des pistes ; a 1 s van_pull_away_fast_drvr les pose sur sa piste : petit
# saut de la portiere conducteur. Ici, tant qu'aucune piste ne les fait bouger, elles prennent la place que leur donnent les
# animations deja commencees (van_psngr_idle du passager les pose fermees, a la place des pistes ; acteurs "fixes").
# set_suburbanstreet joue 012_van_pull_away.flm : meme saut mesure a 1 s (portiere avant gauche 10 mm).
# van_skid_stop (2026-11-14, set_citystreet et _commercial, 015_van_skid_stop.flm) : meme defaut a 4 s (portiere avant
# gauche 3,3 mm), le conducteur passant a van_drvr_idle_parked a 3,9 s.
PORTES_FIXES = {("set_citystreet", "van_pull_away"), ("set_citystreet_commercial", "van_pull_away"), ("set_suburbanstreet", "van_pull_away"),
                ("set_citystreet", "van_skid_stop"), ("set_citystreet_commercial", "van_skid_stop")}
# Mesure de toutes les scenes de fourgon (2026-11-14, 111 fichiers .flm, demande de l'utilisateur) : sauts isoles de portiere
# (> 2 mm en une image, immobile avant et apres, carrosserie immobile) seulement dans van_2_enter_cab (avant droite, 3 mm a
# 0,2 s, quand le passager commence a l'ouvrir : avant, aucune animation commencee ne la pose -> place de la premiere a venir)
# et van_swat_door_reveal (arriere droite, 4,8 mm a 10,4 s) : ajoutees pour chaque decor qui les joue.
PORTES_FIXES |= {(decor, scene) for scene in ("van_2_enter_cab", "van_swat_door_reveal") for decor in (
    "set_alleyway", "set_bombedstreet", "set_citystreet", "set_citystreet_commercial", "set_landscape_alienplanet",
    "set_landscape_battlefield", "set_landscape_desert", "set_landscape_field", "set_landscape_forest", "set_landscape_jungle",
    "set_suburbanstreet")} | {("set_shackexterior", "van_2_enter_cab")}
# Objets remontes dans UN decor (propre au logiciel, demande de l'utilisateur le 2026-11-13) : decor -> {modele : metres}.
# Traces de pneus p_skid_01.msh (car_burnout, car_handbrake_park) : bande a squelette que l'animation de la voiture courbe
# le long du trajet, posee a z ~ 0 (car_stunt_burnout.anm). La route de set_citystreet est a -0,0003 m, celle de
# set_citystreet_commercial a +0,0199 m (road_rk_v00, meme endroit) : les traces passent 2 cm SOUS l'asphalte et sont
# cachees par le test de profondeur, dans le jeu aussi (verifie par l'utilisateur). Le jeu ne recale pas l'objet sur le
# sol. Ici : + 0,0202 m, la difference des deux routes, pour retrouver l'ecart de citystreet (traces 0,16 mm au-dessus).
HAUSSE_OBJETS = {"set_citystreet_commercial": {"p_skid_01.msh": 0.0202}}
# Decors ou les acteurs sont poses sur le sol que l'on voit (propre au logiciel, demande de l'utilisateur le 2026-11-14),
# toutes scenes. Le jeu pose les acteurs sur le sol de marche (acteurs._ground_paths), plat a 0,304 m dans set_corridortz1,
# alors que le plancher dessine (steel_ph05e, steel_tz1_plate) est 1 a 4 cm plus bas presque partout. Debout, cela ne se
# voit pas ; le cadavre de shot_dead_open_eyes (025_shot_dead_open_eyes.flm, dead_front_idle_subtle) flotte 4 cm au-dessus
# du plancher (0,264 m), dans le jeu aussi (verifie par l'utilisateur). Ici : hauteur du plancher dessine sous l'acteur
# (acteurs.visible_floor_at). Mesure de cette scene dans les 50 decors qui la jouent : meme ecart dans les 5 couloirs (setid
# 25, memes fichiers 025_*.flm), nul ailleurs ou variable sur les terrains exterieurs (non corriges). Mesure des 276 scenes
# 025 (2026-11-14) : 96 ont un personnage au sol (cadavre de l'emplacement "corps", chutes, reptation, assis par terre),
# ecart sol de marche - plancher de -6 cm (corps enfonce, set_corridortz3_v2) a +4,8 cm (corps qui flotte) ; bosse
# invisible du sol de marche de 10 cm a trois endroits de set_corridortz2 et set_corridortz3 (0,386 m sur un plancher a
# 0,284 m). D'ou tout le decor, acteurs debout compris.
SOL_VISIBLE = {"set_corridortz1", "set_corridortz2", "set_corridortz3", "set_corridortz3_v2", "set_corridortz4"}
# Peinture du pantin selon son rang : les textures du jeu woody_<suffixe>.dds (citees ensemble dans MoviesSE.exe).
# Rouge role principal (hero), vert et bleu seconds roles (villan, love), gris role obligatoire, bois naturel figurant.
PUPPET_LOOKS = {"principal": "_hero", "second": "_villan", "second_bis": "_love", "obligatoire": "_required", "figurant": ""}
# Couleur moyenne de chaque texture, pour la pastille du role.
PUPPET_COLOURS = {"principal": [0.75, 0.12, 0.25], "second": [0.12, 0.6, 0.38], "second_bis": [0.3, 0.55, 0.8], "obligatoire": [0.66, 0.64, 0.6], "figurant": [0.84, 0.69, 0.4]}


FILM_RANKS = ["principal", "second", "second_bis"]


def film_rank(k):
    """Rang d'un role du film : principal, deux seconds roles, puis roles obligatoires (gris)."""
    return FILM_RANKS[k] if k < len(FILM_RANKS) else "obligatoire"


def role_rank(roles, r, required=None, links=None):
    """Rang d'un role, comme la peinture de son pantin dans le jeu : 1er role principal, 2e et 3e seconds roles,
    les autres roles obligatoires en gris, les roles facultatifs et figurants en bois naturel."""
    # Relie a un role du film : la peinture de ce role, comme les pantins du jeu apres la creation de film avancee.
    if links is not None:
        if str(r) in links:
            return film_rank(links[str(r)])
        return "obligatoire" if not roles[r]["figurant"] and (required is None or r < required) else "figurant"
    if roles[r]["figurant"]:
        return "figurant"
    if r < 3:
        return ("principal", "second", "second_bis")[r]
    return "obligatoire" if required is None or r < required else "figurant"


def role_name(roles, r):
    """Nom d'un pantin : role de la scene, ou figurant de telle sous-scene (003_x_lean_at_bar_1 -> lean at bar 1)."""
    role = roles[r]
    if not role["figurant"]:
        return langues.t("commun.role_n", n=r + 1)
    name = role["scene"][:-4].split("_x_", 1)[-1]
    name = name.split("_", 1)[1] if len(name) > 2 and name[1] == "_" or name[:3].isupper() else name
    return langues.t("commun.role_figurant", n=r + 1, nom=name.replace('_', ' '))


_TACHES = {}
# Decors sans aucun sol a eux : le jeu pose dessous, en mode film, un carre de sable (MoviesSE.exe FUN_00a00660, LU 2026-12-30) :
# shadaw_fp.msh etire de _fp_min a _fp_max du .inf (FUN_00a00830), texture land_sand00.dds repetee tous les 12 m (FUN_009e56f0), puis
# carte de lumiere lf<version>_<decor>.dds (materiau 9 : DESTCOLOR / SRCCOLOR, soit sable x carte x 2 = l'eclairage peint du decor
# dans la vue). Le jeu le fait pour tout decor qui a une carte lf ; ici seulement la rue Far West (ciel a la place du sol) : mesure
# sur les scenes de tous les decors, les autres ont leur plancher et le sable ne depasserait qu'autour du plateau (terre et sable
# du terrain caches a la demande de l'utilisateur, voir dirt_patch).
SOLS_SABLE = ("set_wwstreet.msh",)


def lot_sable(bornes, carte):
    """Le carre de sable, sous la forme d'un lot de decor (msh.batches). Recoit l'ombre des acteurs : propre au logiciel."""
    x0, y0, x1, y1 = bornes
    coins = np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], dtype=np.float64)
    raw = np.zeros((4, 8), dtype=np.uint16)
    raw[:, 3:6] = (32768, 32768, 65535)
    return {"material": "land_sand00.dds", "alpha": False, "kind": 0x1F0, "cache": False, "raw": raw, "indices": np.array([0, 1, 2, 0, 2, 3], dtype=np.uint16),
            "positions": np.column_stack((coins, np.zeros(4))).astype("<f4"), "uvs": (coins / 12).astype("<f4"),
            "lightmap": carte, "uv2": np.array([(0, 0), (1, 0), (1, 1), (0, 1)], dtype="<f4"),
            "rendu": {"melange": False, "decoupe": False, "double": False, "couleur": None, "profondeur": True, "sans_eclairage": False, "recoit_ombre": True}}


def dirt_patch(texture, entries):
    """Texture de tache de terre ou de sable posee autour d'un decor (grou_ph07a, sand_02...) : transparence en nuage,
    bord transparent (moyenne < 0,15 sur 4 % de la largeur) et centre opaque (> 0,8 sur la moitie du milieu). Ecarte les
    marquages (grou_ph45b), le passage pieton (grou_ph43f), la route (road_rk_v01), les gravats, les ornieres (grou_ph20)
    et le chemin (wwstreet_path), meme poses dans le noeud de sol. Mesure sur les 30 textures en melange de ce noeud.
    Exception : grou_ph19 (set_municipal) a cette forme mais c'est le relief de la pelouse du jardin, dans le decor."""
    if texture in ("grou_ph19.dds",):
        return False
    if texture not in _TACHES:
        try:
            a = np.asarray(acteurs.dds_image(texture, entries).convert("RGBA"))[:, :, 3] / 255.0
            h, w = a.shape
            r = max(1, int(0.04 * min(h, w)))
            ring = np.concatenate([a[:r].ravel(), a[-r:].ravel(), a[:, :r].ravel(), a[:, -r:].ravel()])
            _TACHES[texture] = bool(ring.mean() < 0.15 and a[h // 4:3 * h // 4, w // 4:3 * w // 4].mean() > 0.8)
        except (KeyError, OSError, ValueError, zlib.error):
            _TACHES[texture] = False
    return _TACHES[texture]


def first_backdrop(d):
    """Premiere texture de la table des noms du modele dont le nom commence par bd_ (FUN_009deb10, 0x9e0590), ou None."""
    try:
        count = struct.unpack_from("<I", d, 4)[0]
        for i in range(min(count, 4096)):
            n = d[msh.header_size(d) + i * 32:msh.header_size(d) + (i + 1) * 32].split(b"\0")[0].decode("latin1")
            if n.startswith("bd_"):
                return n
    except struct.error:
        pass
    return None


# Port du serveur : 0 = un port libre ; celui de l'ecran de premier lancement quand sa fenetre est deja ouverte (atelier.py).
PORT = 0


class Vue:
    """Une seule scene ouverte a la fois ; le serveur reste actif tant que la fenetre tourne."""

    def __init__(self, texts):
        self.entries = analyse_lib.pak_entries()
        self.texts = texts
        self.scene = None
        self.mesh = None
        self._decors_mods = None
        self.renommages = {}      # (animation, objet, indice >= 1000) -> noeud a lire sous un autre nom (/piste)
        self.flm = None
        self.token = 0
        # Banc de montage : l'etat d'une autre scene du film se calcule en prenant sa place un instant (state_for) ; le
        # verrou evite qu'une requete de l'atelier tombe pendant l'echange. Etats gardes (calcul de plusieurs secondes).
        self.lock = threading.RLock()
        self.state_cache = {}
        # Numero de version du film, augmente a chaque modification (reglage de la vue ou de l'atelier) : le banc de
        # montage voit ainsi que le film a change et propose de le recharger.
        self.version = 0
        self.meshes = {}
        self.faces = []
        self.props = None
        # Pages et requetes ajoutees par l'atelier : chemin -> fonction(requete, corps) -> (octets, type).
        self.routes = {}
        # Reponses deja calculees des animations et des pistes (chargement plus rapide, 2026-11-11) : elles ne dependent
        # que des fichiers du jeu ; une scene en demande des dizaines (32 animations, 7,5 Mo, 8 s de calcul pour la rue
        # commercante). Les plus anciennes sont oubliees au-dela de 500 Mo.
        self.reponses, self.reponses_taille = collections.OrderedDict(), 0
        self.export = export_video.Export()
        vue = self

        # Heure de la derniere requete, quelle qu'elle soit (vue 3D comprise) : signe de vie pour l'atelier.
        self.last_request = time.time()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def parse_request(self):
                vue.last_request = time.time()
                return super().parse_request()

            def reply(self, body, kind="application/json", status=200):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            # Journal (journal.py) : erreur de toute requete, et requete longue ou bloquee.
            def suivre(self, traiter):
                requete = f"{self.command} {self.path}"
                journal.debut(requete)
                try:
                    traiter()
                except Exception:
                    journal.erreur(requete)
                    raise
                finally:
                    journal.fin()

            def do_GET(self):
                self.suivre(self.get)

            def do_POST(self):
                self.suivre(self.post)

            def get(self):
                url = urllib.parse.urlparse(self.path)
                query = urllib.parse.parse_qs(url.query)
                name = query.get("nom", [""])[0].lower()
                if url.path == "/":
                    with open(os.path.join(HERE, "vue3d.html"), "rb") as f:
                        self.reply(f.read(), "text/html; charset=utf-8")
                elif url.path == "/langue.js":
                    # Textes de la langue choisie pour toutes les pages (langues.py), relu a chaque page.
                    self.reply(langues.script(), "text/javascript; charset=utf-8")
                elif url.path == "/etat":
                    with vue.lock:
                        data = json.dumps(vue.state()).encode()
                    self.reply(data)
                elif url.path == "/objets":
                    self.reply(json.dumps(vue.prop_list()).encode())
                elif url.path == "/modele":
                    data = vue.geometry(name)
                    self.reply(data) if data else self.reply(b"{}", status=404)
                elif url.path == "/animation":
                    try:
                        corps, role = query.get("corps", [""])[0].lower(), int(query.get("role", ["0"])[0])
                        self.reply(vue.memoire(("animation", name, corps, role), lambda: json.dumps(acteurs.animation_frames(name, corps, vue.entries, role)).encode()))
                    except (KeyError, ValueError, IndexError, struct.error, zlib.error):
                        self.reply(b"{}", status=404)
                elif url.path == "/piste":
                    try:
                        mesh = query.get("mesh", [""])[0].lower()
                        index = int(query.get("indice", ["0"])[0] or 0)
                        ren = getattr(vue, "renommages", {}).get((name, mesh, index))
                        cle = ("piste", name, mesh, index) + ((tuple(sorted(ren.items())),) if ren else ())
                        self.reply(vue.memoire(cle, lambda: json.dumps(acteurs.auto_frames(name, mesh, vue.entries) if name.startswith("aa_") else acteurs.prop_frames(name, mesh, vue.entries, index, ren)).encode()))
                    except (KeyError, ValueError, IndexError, StopIteration, struct.error, zlib.error):
                        self.reply(b"{}", status=404)
                elif url.path == "/effet":
                    # Effet de particules du jeu (.par de Data/FX/final, comme FUN_00a8e330), sprites resolus.
                    fx = effets.load(name, vue.entries)
                    self.reply(json.dumps(fx).encode()) if fx is not None else self.reply(b"null", status=404)
                elif url.path == "/visage":
                    # Gabarit et poses d'expression d'une tete : le navigateur deforme le visage lui-meme (acteurs.face_data).
                    try:
                        data = acteurs.face_data(name, vue.entries)
                    except (KeyError, ValueError, IndexError, struct.error, zlib.error):
                        data = None
                    self.reply(json.dumps(data).encode()) if data else self.reply(b"null", status=404)
                elif url.path == "/sprite":
                    data = vue.sprite(name)
                    self.reply(data, "image/png") if data else self.reply(b"", status=404)
                elif url.path == "/impact_balle.png":
                    # Trace de balle sur le corps (image de l'utilisateur) : lue a chaque demande ; fichier absent = pas de trace.
                    chemin = os.path.join(os.path.dirname(os.path.abspath(__file__)), "interface", "impact_balle.png")
                    data = open(chemin, "rb").read() if os.path.isfile(chemin) else None
                    self.reply(data, "image/png") if data else self.reply(b"", status=404)
                elif url.path == "/fond/miniature":
                    data = vue.backdrop_thumbnail(name)
                    self.reply(data, "image/jpeg") if data else self.reply(b"", status=404)
                elif url.path == "/texture":
                    data = vue.texture(name)
                    self.reply(data, "application/octet-stream") if data else self.reply(b"", status=404)
                elif url.path in vue.routes:
                    body, kind = vue.routes[url.path](query, None)
                    self.reply(body, kind) if body is not None else self.reply(b"", status=404)
                else:
                    self.reply(b"", status=404)

            def post(self):
                url = urllib.parse.urlparse(self.path)
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                # Export video (export_video.py) : images PNG en binaire, puis assemblage par ffmpeg.
                # Voix du film (banc) : un fichier audio (octets) -> copie dans machinima\voix (voix.py).
                if url.path == "/voix/ajouter":
                    try:
                        import voix
                        result = {"ok": True, **voix.ajouter(raw, urllib.parse.parse_qs(url.query).get("nom", [""])[0])}
                    except Exception as error:
                        result = {"ok": False, "erreur": str(error)}
                    self.reply(json.dumps(result, ensure_ascii=False).encode())
                    return
                if url.path.startswith("/export/"):
                    try:
                        if url.path == "/export/image":
                            result = vue.export.image(urllib.parse.parse_qs(url.query).get("n", ["0"])[0], raw)
                        elif url.path == "/export/debut":
                            result = vue.export.start(json.loads(raw or b"{}"))
                        elif url.path == "/export/film":
                            result = vue.export.begin_film(json.loads(raw or b"{}"))
                        elif url.path == "/export/assembler":
                            result = vue.export.assemble(json.loads(raw or b"{}"))
                        elif url.path == "/export/son":
                            result = vue.export.sound(json.loads(raw or b"{}"))
                        else:
                            result = vue.export.finish()
                    except Exception as error:
                        result = {"ok": False, "erreur": str(error)}
                    self.reply(json.dumps(result).encode())
                    return
                body = json.loads(raw or b"{}")
                if url.path in vue.routes:
                    data, kind = vue.routes[url.path](urllib.parse.parse_qs(url.query), body)
                    self.reply(data, kind)
                    return
                with vue.lock:
                    vue.store(body)
                self.reply(b"{}")

        self.server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
        journal.demarrer()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def url(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}/"

    def decor_id(self):
        """Nom du decor dans le catalogue (cle des exceptions DECOR_RENDU, OBJETS_LACHES, TROUS_FIGES, FIGURANTS_RETIRES, PORTES_FIXES, HAUSSE_OBJETS,
        FONDUS_AJOUTES, SOL_VISIBLE). Pas le nom du modele : set_livingroom joue set_livingroom_1930s.msh et set_livingroom_modern
        set_livingroom.msh (aussi set_bankww, set_hotelbedroom_shabby, set_jail_modern) ; avant 2026-11-14 les exceptions
        cherchaient le modele, monster_stalk_girl de set_livingroom et set_hotelbedroom_shabby restait sans son fondu."""
        return ((self.scene or {}).get("decor") or (self.mesh or "")).lower().replace(".msh", "")

    def dome(self):
        """Dome du decor (2026-11-17, MoviesSE.exe FUN_00a00810) : si le .inf du decor porte [proper dome] (set_mincity,
        set_mincity_destroyed), le jeu charge le modele de [dome model:...] (sky_box_city.msh), le place a la position du decor
        et le dessine apres lui (FUN_00a00660) ; il pose aussi le bit 13 du masque du decor (FUN_0097e730(13, ...)), qui cache
        la toile interieure et ses poutrelles (noeud _hideoff_13). Renvoie le nom du modele, sinon None."""
        inf = (self.mesh or "").lower()[:-4] + ".inf"
        if not self.mesh or inf not in self.entries:
            return None
        try:
            text = msh.read(inf, self.entries).decode("latin1")
        except (KeyError, OSError, ValueError, zlib.error):
            return None
        found = re.search(r"\[dome model:([^\]]+)\]", text)
        model = found.group(1).strip().lower() if found else None
        return model if "[proper dome]" in text and model in self.entries else None

    def dome_mask(self):
        """Etat de depart du masque du decor quand il a un dome (voir dome) : bit 13 pose. Le jeu le pose selon deux drapeaux
        de la scene (+0x50 bits 0x10000 ou 0x10000000). Origine LUE (2026-11-17) : FUN_00a21660 (mise en place d'une scene
        jouee) pose 0x10000 par FUN_00976050(1), mesure la prise, puis appelle FUN_00a00f10 -> FUN_00a00810 : le bit 13 est donc
        pose des qu'une scene est jouee. FUN_00978930 (dessin d'une image du monde) le pose aussi pendant le dessin ;
        0x10000000 vient de deux ecrans de l'interface (FUN_007239b0, FUN_00723f60). Hors scene (decor pose sur le terrain du
        studio), le bit reste a 0 : la toile interieure et ses poutrelles se voient. Confirme par l'export de l'utilisateur
        (city_explosions)."""
        return [{"debut": -1000.0, "cacher": 13, "etat": True}] if self.dome() else []

    def open(self, scene, mesh, flm, browser=True):
        # Pas pendant le calcul d'un etat (/etat, state_for) : il lirait la moitie de l'une et la moitie de l'autre scene.
        with self.lock:
            self.scene, self.mesh, self.flm = scene, mesh, flm
            self.token += 1
        if browser:
            webbrowser.open(self.url())

    def recharger_mods(self):
        """Ecran Mods (activer, ordre, Recharger) : table des fichiers refaite et tous les calculs tires des fichiers oublies
        (modeles, animations, sols, visages, effets...). La vue 3D, rechargee par l'atelier, redemande tout."""
        with self.lock:
            mods.inscrire(self.entries)
            mods.vider_caches()
            memoire_disque.reset()
            self.meshes.clear()
            self.reponses.clear()
            self.reponses_taille = 0
            self.state_cache.clear()
            self.props = None
            self._decors_mods = None
            self.__dict__.pop("_auto", None)
            acteurs.SOLS_MODS.clear()
            for module, noms in ((acteurs, ("_SHAPES", "_PIECE_KINDS", "HEAD_SKIN", "FLOORS", "WALK_FLOORS", "VISIBLE_FLOORS", "_SOLS", "MORPHS", "FACE_RIG",
                                            "FACE_DATA", "SHAPE_CACHE", "PAINTED_HAIR", "EAR", "SKIN_CACHE", "HEADS_BODY")),
                                 (flm, ("TICKS", "MOVES", "OFFSETS", "FX", "FANS", "PACES", "_SANS_ANIMATION")), (effets, ("CACHE",)), (meteo, ("CACHE",))):
                for n in noms:
                    c = getattr(module, n, None)
                    if isinstance(c, dict):
                        c.clear()
            self.version += 1

    def memoire(self, cle, calcul):
        """Reponse deja calculee pour cle, sinon calcul() gardee (voir self.reponses)."""
        with self.lock:
            if cle in self.reponses:
                self.reponses.move_to_end(cle)
                return self.reponses[cle]
        # Puis sur le disque (memoire_disque), sinon le calcul, range aux deux endroits.
        data = memoire_disque.lire("reponse", cle)
        if data is None:
            data = calcul()
            memoire_disque.ecrire("reponse", cle, data)
        with self.lock:
            if cle not in self.reponses:
                self.reponses[cle] = data
                self.reponses_taille += len(data)
                while self.reponses_taille > 500e6 and len(self.reponses) > 1:
                    self.reponses_taille -= len(self.reponses.popitem(last=False)[1])
        return data

    def state_for(self, scene, mesh, flm):
        """Etat complet (comme /etat) d'une scene du film qui n'est pas forcement celle ouverte dans l'atelier. Garde en
        memoire tant que la scene n'a pas change (cle = scene, decor, .flm)."""
        key = json.dumps([scene, mesh, flm], sort_keys=True, default=str)
        with self.lock:
            if key in self.state_cache:
                return self.state_cache[key]
            saved = self.scene, self.mesh, self.flm
            self.scene, self.mesh, self.flm = scene, mesh, flm
            try:
                data = json.dumps(self.state()).encode()
            finally:
                self.scene, self.mesh, self.flm = saved
            if len(self.state_cache) > 80:
                self.state_cache.pop(next(iter(self.state_cache)))
            self.state_cache[key] = data
            return data

    def state(self):
        s = self.scene or {}
        return {"decor": (self.decor_mod() or {}).get("mesh") or self.mesh, "scene": s.get("scene"), "objets": s.get("objets", []), "animations_objets": self.auto_list(s), "camera": s.get("camera"), "jeton": self.token, "fond": self.backdrop(), "dome": self.dome(), "fonds": self.backdrops(), "fond_decor": self.default_backdrop(), "projection": self.backdrop()[:-4] + ".msh" if self.backdrop()[:-4] + ".msh" in self.entries else None, "ambiance": self.ambience(), "lumiere_acteurs": self.actor_light(), "lumiere": self.safe_lighting(), "meteo": self.weather(), "sol": self.ground(), "filtres": self.overlays(), "filtre": self.overlay(), "etalonnage": s.get("etalonnage"), "eclairage": s.get("eclairage"), "filtre_images": self.overlay_frames(self.overlay()), "montage": s.get("montage"), **self.cast()}

    def cast(self):
        """Acteurs a leur point de depart et trajets de la scene."""
        if (self.scene or {}).get("creee"):
            return self.cast_creee()
        try:
            starts, _ = acteurs.scene_layout(self.flm, self.entries)
            info = creer.CATALOGUE["scenes"].get(self.flm[:-4].lower(), {})
            settings = (self.scene or {}).get("reglages", {})
            # La duree du catalogue vaut pour les curseurs a zero, le reglage du jeu par defaut.
            length = int(info["duree"]) if str(info.get("duree", "")).isdigit() and not any(settings.values()) else None
            specs = (self.scene or {}).get("acteurs", [])
            roles = flm.role_list(self.flm, self.entries)
            # Chaque acteur joue le role (pantin) qu'on lui a donne ; les roles en trop n'existent pas dans le jeu.
            specs = [a for i, a in enumerate(specs) if a.get("role", i) < len(roles)]
            cast = [a.get("role", i) for i, a in enumerate(specs)]
            animals, carriers = [], {}
            self.placed = {}
            free = [r for r in range(len(roles)) if r not in cast]
            # Les animaux viennent de la simulation complete (avec les pantins) s'il y en a une, sinon de celle-ci.
            # Scene sans aucun acteur distribue : seul le decor joue, mais la prise et la camera suivent le deroulement de la
            # scene (calcule avec ses roles, invisibles). Sans joueur, les noeuds camera qui attendent les acteurs sortaient
            # tout de suite : prise de 0 image, puis tout etait apres la prise (ecran noir).
            # Les roles de la scene principale jouent toujours, attribues ou non (pantins) : leurs noeuds a plusieurs
            # emplacements les attendent (dance_club : chaque couple danse dans un noeud a deux places ; sans le role 4, son
            # partenaire attendait sans fin, la prise ne commencait jamais et la camera restait sur la table vide). Seuls
            # les figurants des sous-scenes non attribues ne jouent pas (porte et objets de cpr).
            main = cast + [r for r in free if roles[r]["sous_scene"] == 0]
            commands = {}
            timeline, duration, set_steps, shots = flm.cast_timeline(self.flm, self.entries, main, values=settings, length=length, animals=None if free else animals, carriers=None if free else carriers, places=self.placed, commands=commands)
            timeline = timeline[:len(cast)]
            self.follow(shots, roles, cast)
            # Plan d'une seule image en fin de prise (propre au logiciel, demande de l'utilisateur le 2026-11-15) : il est
            # ignore, le plan d'avant va jusqu'au bout. establish_cap_ship (040) : le travelling de 600 images (noeud 10 vers
            # 18) finit a 59,9 s ; a la meme image le jeu entre dans le noeud 27 (autre cadrage, celui du noeud de fin 28,
            # atteint a 60,0 s) : la derniere image de la prise montrait soudain le vaisseau ailleurs. D'apres les regles lues
            # (noeuds enchaines dans la meme image), le jeu le montre aussi. Seul cas sur 811 scenes echantillonnees.
            inside = [k for k, seg in enumerate(shots) if not seg.get("hors_prise") and seg["debut"] < duration - 1e-6]
            if len(inside) >= 2:
                last, before = shots[inside[-1]], shots[inside[-2]]
                if duration - last["debut"] <= 0.1 + 1e-6 and before["fin"] >= last["debut"] - 1e-6:
                    before["fin"] = last["fin"]
                    shots.pop(inside[-1])
            # Sequence coupee a la fin de la prise (propre au logiciel, demande de l'utilisateur le 2026-11-18). Avec les
            # curseurs a zero, la duree du catalogue est parfois plus longue que la prise (~8 % des scenes ; 003_run_alone :
            # prise 0,7 s, catalogue 0,9 s) : le jeu montre du NOIR de la fin de la prise a la fin de la scene (export
            # "Course 1" : image jusqu'a 1,68 s, noir jusqu'a 3,7 s), et la vue le reproduisait depuis le 2026-11-04. La scene
            # finit maintenant au debut du 1er plan "hors_prise" (noeud de fin de prise, flm.camera_track) : ni noir ni camera
            # d'apres la prise dans le lecteur, le banc de montage et l'export.
            take_end = min((seg["debut"] for seg in shots if seg.get("hors_prise")), default=None)
            if take_end is not None and 0.1 <= take_end < duration - 1e-6:
                duration = round(take_end, 3)
                shots = [seg for seg in shots if not seg.get("hors_prise")]
                for seg in shots:
                    if seg.get("fin") is not None and seg["fin"] > duration:
                        seg["fin"] = duration
            # Exception propre au logiciel (SOL_VISIBLE) : acteurs, pantins et animaux poses sur le sol dessine.
            visible = self.decor_id() in SOL_VISIBLE
            # Depart d'une scene creee (partir_du_jeu.py) : le deroulement tel que le jeu le donne, avant les ajouts du logiciel.
            if self.__dict__.get("garder_brut"):
                import copy
                self.brut = {"pas": copy.deepcopy(timeline), "duree": duration, "decor": copy.deepcopy(set_steps), "camera": copy.deepcopy(shots)}
            # Exception propre au logiciel (ARRETS_AJOUTES) : arret sur place au lieu de pietiner sur un trajet.
            arrets = ARRETS_AJOUTES.get((self.decor_id(), (self.scene or {}).get("scene")), {}) if not settings.get("sld_walking") else {}
            # Exception propre au logiciel (ESCALIERS) : montee et descente avec les animations d'escalier du jeu ; la prise
            # est rallongee du plus grand retard pris par un role (camera : dernier plan tenu jusqu'a la nouvelle fin).
            timeline, retard = emprunter_escaliers(ajouter_arrets(timeline, arrets, self.entries), self.decor_id(), self.entries)
            if retard > 0:
                duration = round(duration + retard, 3)
                if shots:
                    last = max(shots, key=lambda seg: seg["debut"])
                    if last.get("fin") is not None:
                        last["fin"] = duration
            timeline = acteurs.ground_paths(timeline, self.sol_mesh(), self.entries, visible)
            free = [r for r in range(len(roles)) if r not in cast]
            # Exception propre au logiciel (FIGURANTS_RETIRES) : figurants libres de ces sous-scenes ni joues ni montres.
            retires = FIGURANTS_RETIRES.get((self.decor_id(), (self.scene or {}).get("scene")), [])
            if retires:
                subs = flm.sub_scenes(self.flm, self.entries)
                gone = {k + 1 for k, name in enumerate(subs) if name in retires}
                free = [r for r in free if roles[r]["sous_scene"] not in gone]
            # Les pantins sont simules avec la distribution reelle : la prise (debut, fin) reste celle de la scene.
            dummies = acteurs.ground_paths(emprunter_escaliers(ajouter_arrets(flm.cast_timeline(self.flm, self.entries, cast + free, values=settings, length=length, animals=animals, carriers=carriers)[0][len(cast):], arrets, self.entries), self.decor_id(), self.entries)[0], self.sol_mesh(), self.entries, visible) if free else []
            # Animaux (objets qui occupent les noeuds comme un acteur) : modele choisi pour cet accessoire, joue comme un acteur.
            meshes = self.scene_props()
            beasts, own, own_altitude = [], {}, {}
            try:
                fixed_from = flm.metaprop_count(self.flm, self.entries)
            except (KeyError, ValueError, IndexError, struct.error):
                fixed_from = len(meshes)
            for animal in animals:
                k = animal["objet"]
                mesh = meshes[k] if k < len(meshes) else ""
                # Objet sans squelette qui joue ses propres noeuds d'animation (grue de soucoupe de aliens_exit :
                # saucer_rotate_v2.anm en boucle, noeud de type 1 de duree -1) : ses pistes *_ca_ sont dans son repere.
                # Un modele a squelette dont les animations n'ont aucun bloc d'os (p_flyingsaucer_crane_v2 : squelette root..
                # spinny_bone, mais saucer_rotate_v2.anm n'a que des pistes *_ca_, 0 bloc) n'est pas un animal : comme sans squelette.
                skeletal = bool(mesh and mesh in self.entries and acteurs.animal_skeleton(mesh, self.entries)) and any(
                    st.get("animation", "") in self.entries and msh.read(st["animation"], self.entries)[4] > 0 for st in animal["pas"][:3])
                if mesh and mesh in self.entries and not skeletal:
                    # Altitude globale suivie (flm : use_global_altitude_on, helicopteres en vol stationnaire).
                    if animal["pas"] and animal["pas"][0].get("altitude"):
                        own_altitude[k] = animal["pas"][0]["altitude"]
                    # Objet FIXE (nomme par son modele dans le .flm, numerote apres les [metaprops]) : ses pistes propres sont en
                    # coordonnees du decor, quelle que soit la place du noeud (regle DEDUITE des donnees, 2026-11-17 : seul cas
                    # du jeu sur un noeud place, 009_door_explode, p_doors_municipal ; a la 1re image de doors_explode_off.anm,
                    # doorl_ca_ / doorr_ca_ sont EXACTEMENT aux matrices des portes du decor set_municipal, (-0,919 ; 3,724 ;
                    # 2,093) et (0,961 ; 3,724 ; 2,093), alors que le noeud est a (0,036 ; -0,26 ; 2,095) : dans son repere,
                    # les portes s'envolaient 2 m trop haut). Le code du jeu qui choisit ce repere n'est pas trouve.
                    # Seulement sur un noeud qui A une place : sur un noeud sans place, l'objet joue a sa place de repos (soucoupe
                    # de 037_miniature_saucer, renes, metre ruban : inchanges).
                    placed = lambda st: bool(st.get("origine")) or any(abs(v) > 1e-6 for v in st["position"]) or abs(st["cap"]) > 1e-6
                    own[k] = [{"debut": st["debut"], "fin": st.get("fin", 1e9), "animation": st["animation"], "position": st["position"], "cap": st["cap"], **({"origine": True} if st.get("origine") else {}), **({"repere_decor": True} if k >= fixed_from and placed(st) else {})}
                              for st in animal["pas"] if st.get("animation", "").endswith(".anm") and st["animation"] in self.entries]
                # Seuls les objets a squelette sont des animaux (chien, cheval, bebe...) ; une camionnette qui occupe des
                # noeuds reste un vehicule anime par ses pistes *_ca_.
                if skeletal:
                    steps = acteurs.ground_paths([animal["pas"]], self.sol_mesh(), self.entries, visible)[0]
                    first = steps[0]
                    beasts.append({"objet": k, "mesh": mesh, "pas": steps, "defaut": first["animation"], "angle": first["cap"] * 180 / 3.14159265,
                                   "position": list(first["trajet"][0] if "trajet" in first else first["position"])})
            self.animal_props = {b["objet"] for b in beasts}
            # Objets accroches en cours de scene (noeud de type 4 atteint plus tard : verre glisse de glass_comedy, pris
            # par le barman puis par le client) : animes, meme sans porteur au depart.
            self.late_carried = {k for k, events in carriers.items() if any(who for _, who, _ in events)}
            # Porteurs au fil de la prise (noeuds de type 4) : place dans le deroulement des acteurs, pantins, puis animaux.
            order = cast + free
            owners = self.prop_owners(order, settings)
            for k, events in carriers.items():
                track = []
                def where(who):
                    if who and who[0] == "role" and who[1] in order:
                        return order.index(who[1])
                    if who and who[0] == "objet" and who[1] in self.animal_props:
                        return len(order) + [b["objet"] for b in beasts].index(who[1])
                    return None
                for start, who, held in events:
                    track.append((start, where(who), [p for p in map(where, held) if p is not None]))
                # Objet fixe a plusieurs porteurs (diligence) dont aucun ne l'anime pendant la prise : la regle du porteur unique,
                # plus bas, reste la bonne.
                if k >= fixed_from and k in owners and not any(self.anime_objet(meshes[k], (timeline + dummies)[p]) for p in {p for _, _, held in track for p in held}):
                    continue
                if any(place is not None for _, place, _ in track):
                    owners[k] = track
            # Accessoire sans animation propre et accroche a personne pendant cette prise (flm.without_own_animation) : le
            # jeu ne l'anime par aucun acteur ; liste de porteurs vide (acteurs.prop_tracks ne lui donne aucun pas).
            try:
                bare = flm.without_own_animation(self.flm, self.entries)
            except (KeyError, ValueError, IndexError, struct.error):
                bare = set()
            for k in bare:
                if not any(who for _, who, _ in carriers.get(k, [])):
                    owners[k] = []
            # Porteur designe qui n'anime jamais l'objet : 18 scenes de voiture (4_car_pull_up...) accrochent la voiture au
            # passager (mot 17 = 1) alors que seules les animations du conducteur ont ses pistes, et la voiture avance en jeu.
            # Comme sans porteur connu : le premier acteur dont une animation l'anime (acteurs.prop_tracks).
            everyone = timeline + dummies
            for k, place in list(owners.items()):
                if isinstance(place, list) or k >= len(meshes) or not meshes[k] or place >= len(everyone):
                    continue
                try:
                    nodes = set(acteurs.prop_nodes(meshes[k], self.entries)[4])
                except (KeyError, ValueError, IndexError, struct.error, TypeError):
                    continue
                if not any(st.get("animation") in self.entries and nodes & set(acteurs.anm_extras(msh.read(st["animation"], self.entries)))
                           for st in everyone[place]) and any(st.get("animation") in self.entries and nodes & set(acteurs.anm_extras(msh.read(st["animation"], self.entries)))
                                                              for steps in everyone for st in steps):
                    del owners[k]
            # Seuls les trajets parcourus pendant la prise visible.
            paths = [step["trajet"] for steps in timeline for step in steps if "trajet" in step]
            actors = []
            def start_of(steps, role):
                if steps:
                    first = steps[0]
                    return (*(first["trajet"][0] if "trajet" in first else first["position"]), first["cap"] * 180 / 3.14159265)
                return starts[role] if role < len(starts) else (*(starts[0][:2] if starts else (0, 0)), 0, 0)

            self.poser_flashs(timeline + dummies)
            for i, spec in enumerate(specs):
                actors.append({**acteurs.actor_view(spec, start_of(timeline[i], cast[i]), self.entries, self.age(self.sheet_index(spec), spec.get("tete"))), "numero": cast[i], "film": spec.get("film")})
            # Pantins : les roles libres, en gris, a leur place et avec leurs gestes, pour y deposer un acteur.
            puppets = []
            for j, r in enumerate(free):
                view = acteurs.actor_view(PUPPET, start_of(dummies[j], r), self.entries)
                rank = role_rank(roles, r, info.get("requis"), (self.scene or {}).get("liens"))
                view["modeles"], view["corps"] = [PUPPET_MESH + "|" + PUPPET_LOOKS[rank]], PUPPET_MESH
                view["correction_tete"] = acteurs.head_fix(PUPPET_MESH, self.entries)
                puppets.append({**view, "numero": r, "nom": role_name(roles, r), "pas": dummies[j], "rang": rank, "couleur": PUPPET_COLOURS[rank]})
            # Option du jeu "activer/desactiver roles non attribues" : desactivee, les pantins ne jouent pas (comme dans le film
            # tourne : la porte de cpr reste fermee si personne ne joue le figurant qui sort), ni leurs pieces du decor ni
            # leurs accessoires. Les listes vides gardent la place de chaque role dans le deroulement (porteurs).
            shown = (self.scene or {}).get("pantins", True) is not False
            played = dummies if shown else [[] for _ in dummies]
            if not shown:
                puppets = []
            # Objets des sous-scenes dont aucun figurant n'est attribue : absents du film, donc masques avec les pantins.
            absent = set()
            if not shown:
                playing_subs = {roles[r]["sous_scene"] for r in cast}
                where = flm.prop_scenes(self.flm, self.entries)
                absent = {k for k, sub in enumerate(where) if sub and sub not in playing_subs}
                # Animations du decor jouees par une sous-scene de figurant dont aucun role n'est attribue : absentes aussi. Une
                # sous-scene sans role (023_x_door_mechanism : portes de set_bridgetz2) joue toujours.
                with_roles = {roles[r]["sous_scene"] for r in range(len(roles))}
                set_steps = [m for m in set_steps if not (m.get("sous_scene") in with_roles and m.get("sous_scene") not in playing_subs)]
            # Exception propre au logiciel (DECOR_RENDU) : le masque de decor du pas recoit les bits des portes rendues.
            rendu = DECOR_RENDU.get((self.decor_id(), (self.scene or {}).get("scene")), {})
            for steps in timeline + played + [b["pas"] for b in beasts]:
                for step in steps:
                    for bit in rendu.get(step.get("animation"), []):
                        step["decor"] = step.get("decor", 0) | 1 << bit
            # Exception propre au logiciel (FONDUS_AJOUTES) : fondu donne a un pas qui n'en a pas.
            ajouts = FONDUS_AJOUTES.get((self.decor_id(), (self.scene or {}).get("scene")), {})
            for steps in timeline + played if ajouts else []:
                for step in steps:
                    if step.get("animation") in ajouts and not step.get("fondu"):
                        step["fondu"] = ajouts[step["animation"]]
            out = {"acteurs": actors, "pantins": puppets, "pantins_visibles": shown, "animaux": beasts, "roles": [role_name(roles, r) for r in range(len(roles))], "chemins": paths, "departs_connus": len(starts), "animations": acteurs.scene_animations(self.flm, self.entries), "deroulement": timeline, "duree": duration, "pistes_decor": acteurs.set_tracks(set_steps, self.mesh, self.entries) + acteurs.actor_set_tracks(timeline + played + [b["pas"] for b in beasts], self.mesh, self.entries), "camera_jeu": shots, "curseurs": self.slider_view(settings), "accessoires": self.prop_masks(self.prop_rests(acteurs.prop_tracks(timeline + played + [b["pas"] for b in beasts], self.moving_props(), self.entries, owners)), set_steps, absent),
                    "masque_decor": self.dome_mask() + [m for m in set_steps if "cacher" in m and "objet" not in m], "effets": self.effects(set_steps), "sang_possible": self.sang_possible(),
                    "defilement_fond": [m for m in set_steps if "defile" in m],
                    "filtre_camera": sorted([m for m in set_steps if "filtre" in m], key=lambda m: m["debut"]),
                    # Altitude globale de la scene (flm set_global_altitude) : ajoutee a la hauteur des acteurs et objets marques.
                    "altitudes": sorted([m for m in set_steps if "altitude" in m], key=lambda m: m["debut"]),
                    "sens_fond": sorted([m for m in set_steps if "inverse" in m], key=lambda m: m["debut"]),
                   "peau_decor": {"modele": self.mesh.lower() + "|peau", "pistes": acteurs.set_skin_tracks(set_steps, self.mesh, self.entries)} if acteurs.set_skeleton(self.mesh, self.entries) else None}
            # Animations propres des objets poses (own) : jouees a leur place de repos ; sans place de repos, a la place du
            # noeud d'animation (position et cap du pas). Un objet deja anime par un acteur garde ses pistes.
            for k, steps in own.items():
                if not steps or k in absent:
                    continue
                prop = next((p for p in out["accessoires"] if p["objet"] == k), None)
                if prop is None:
                    first = steps[0]
                    # Noeud a l'origine du decor (position et cap nuls) : place reelle, le jeu y pose l'objet (FUN_00a43310 :
                    # noeud + deplacement) et ses pistes *_ca_ le portent ou il faut. Jusqu'au 2026-11-15 la vue le prenait pour
                    # une place inconnue et ne le dessinait pas : 22 objets invisibles, tous dans les decors de maquettes
                    # (040 fond vert : cap_ship_shoot, cap_ship_under_fire, establish_cap_ship, establish_shuttle,
                    # shuttle_dogfight_1, ufos_launch ; 045/046 : heli_formation, heli_land_roof, heli_takeoff_roof, monster_shot).
                    prop = {"mesh": meshes[k], "objet": k, "pas": [], "autres": [], "repos": [*first["position"], first["cap"], 0.0, 0.0], "masque": []}
                    out["accessoires"].append(prop)
                prop["propres"] = steps
                if k in own_altitude:
                    prop["altitude"] = own_altitude[k]
            # Objet lache (noeud de type 4 qui le decroche de son porteur, flm carriers : dernier evenement sans porteur) :
            # instant transmis a la vue, qui le laisse a sa derniere pose (arme de l'actrice morte de shootout_cars, par terre
            # pres de sa main dans la video du jeu). FUN_00983060 ne fait que retirer le lien, sans deplacer l'objet.
            for prop in out["accessoires"]:
                track = owners.get(prop["objet"])
                if isinstance(track, list) and track and track[-1][1] is None and not track[-1][2]:
                    prop["lache"] = track[-1][0]
            # Objet TENU sans piste dans cette prise, mais anime avec un AUTRE reglage d'un curseur de la scene (2026-11-14,
            # REGLE DEDUITE DU JEU, pas lue dans le code) : absent. zombie_kill : le lance-roquettes est accroche au heros des
            # le debut dans les 3 reglages (meme chemin a l'image 0) ; reglage lance-roquettes, ramasse a 2,5 s, le jeu le
            # montre au sol des 0 s ; reglage pistolet ou couteau, le jeu ne le montre JAMAIS (captures de l'utilisateur) ; la
            # vue le posait a sa place de repos. La branche se decide a 11,2 s sur ai_choice (rempli par la scene) : seule la
            # simulation avec les autres reglages le voit (autre_reglage). Versions ecartees : "tout objet tenu jamais anime"
            # (verres, assiettes, chaises caches dans 66 scenes sur 343) et "anime ailleurs dans la scene" (chaises et
            # cigarettes de figurants qui servent apres la fin de la prise, 44 scenes) ; graphe parcouru sans simulation :
            # faux (boucles de fin de prise).
            for prop in out["accessoires"]:
                holder = owners.get(prop["objet"])
                held = isinstance(holder, int) or (isinstance(holder, list) and any(place is not None for _, place, _ in holder))
                if held and not prop.get("pas") and not prop.get("autres") and not prop.get("propres") and self.anime_ailleurs(prop["mesh"]) and self.autre_reglage(prop["mesh"], settings):
                    prop["autre_branche"] = True
            # Animations du porteur finies avant la prise (flm.visible "avant") : la vue y cherche la derniere matrice des morceaux
            # qu'aucune animation de la prise ne pilote (keepParts ; carlingue de heli_transport_int).
            carried = timeline + played
            for prop in out["accessoires"]:
                who = prop["pas"][0].get("porteur") if prop.get("pas") else None
                if isinstance(who, int) and 0 <= who < len(carried) and carried[who] and carried[who][0].get("avant"):
                    prop["avant"] = [{**st, "porteur": who} for st in carried[who][0]["avant"]]
                    # Objet dont la 1re piste de la prise vient apres le debut (2026-11-17, coach_conversation : diligence a sa
                    # place de repos jusqu'a 3,7 s, puis sur la piste de coach_sit_chat_idle_2, saut de position) : le jeu garde la
                    # derniere matrice donnee par une piste (FUN_00a46cf0 -> FUN_0097e3c0), meme avant la prise (coach_sit_chat_idle_1
                    # de -1,0 a -0,1 s). La derniere animation d'avant la prise qui anime l'objet devient son 1er pas, deja fini : la
                    # vue le traite comme un pas fini de la prise (pose gardee pour un vehicule, sinon regle d'apres le pas).
                    if prop["pas"][0]["debut"] > 0.05 and prop.get("mesh") in self.entries:
                        try:
                            nodes = set(acteurs.prop_nodes(prop["mesh"], self.entries)[4])
                            for st in reversed(prop["avant"]):
                                if st.get("animation") in self.entries and nodes & set(acteurs.anm_extras(msh.read(st["animation"], self.entries))):
                                    kept = acteurs.ground_paths([[{k: v for k, v in st.items() if k != "porteur"}]], self.sol_mesh(), self.entries, visible)[0][0]
                                    prop["pas"].insert(0, {**kept, "suivante": kept["position"], "cap_suivant": kept["cap"], "porteur": who})
                                    break
                        except (KeyError, ValueError, IndexError, struct.error, TypeError, zlib.error):
                            pass
            # Exception propre au logiciel (OBJETS_LACHES) : lache a la fin de son dernier pas.
            # Exception propre au logiciel (OBJETS_APPARUS) : cache jusqu'a ce que sa 1re piste l'amene dans la main (noeud 0
            # a plus de 5 cm de sa place de depart ; temps = image / (30 x cadence), comme sample dans vue3d.html).
            for prop in out["accessoires"]:
                if prop["objet"] in OBJETS_APPARUS.get((self.decor_id(), (self.scene or {}).get("scene")), []) and prop.get("pas"):
                    st = prop["pas"][0]
                    try:
                        clip = acteurs.prop_frames(st["animation"], prop["mesh"], self.entries, prop.get("indice", 0) or 0)
                    except (KeyError, ValueError, IndexError, StopIteration, struct.error):
                        continue
                    first = np.array(clip["matrices"][0][12:15])
                    # 1re image ou la carte est dans la main : sortie de sous le plateau en 1 ou 2 images (+8 a +12 cm) ; les
                    # images intermediaires (interpolees) la montraient dressee dans la paume (0,75 s), absente de l'export.
                    moved = next((f for f, m in enumerate(clip["matrices"]) if np.linalg.norm(np.array(m[12:15]) - first) > 0.05), None)
                    if moved:
                        prop["cache_avant"] = round(st["debut"] + moved / (30 * (clip.get("cadence") or 1)), 3)
            # Exception propre au logiciel (PISTES_RENOMMEES) : numero propre a l'objet (indice >= 1000, sans effet sur les
            # pistes numerotees, anm.extras) qui fait servir par /piste la piste d'un autre nom pour son noeud.
            # Jamais vide ici : le banc et l'export calculent toutes les scenes du film avant de demander leurs pistes.
            for prop in out["accessoires"]:
                choix = PISTES_RENOMMEES.get((self.decor_id(), (self.scene or {}).get("scene")), {}).get(prop["objet"])
                if choix:
                    prop["indice"] = 1000 + prop["objet"]
                    self.renommages[(choix[0], prop["mesh"].lower(), prop["indice"])] = {choix[1]: choix[2]}
            # Exception propre au logiciel (RACCORDS) : instant ou la piste du pas commence a deplacer l'objet (noeud 0, 3 mm).
            for prop in out["accessoires"]:
                anim = RACCORDS.get((self.decor_id(), (self.scene or {}).get("scene")), {}).get(prop["objet"])
                for st in prop.get("pas", []):
                    if anim and st.get("animation") == anim:
                        index = prop.get("indice", 0) or 0
                        try:
                            clip = acteurs.prop_frames(anim, prop["mesh"], self.entries, index, self.renommages.get((anim, prop["mesh"].lower(), index)))
                        except (KeyError, ValueError, IndexError, StopIteration, struct.error):
                            continue
                        first = np.array(clip["matrices"][0][12:15])
                        moved = next((f for f, m in enumerate(clip["matrices"]) if np.linalg.norm(np.array(m[12:15]) - first) > 0.003), None)
                        if moved:
                            start = round(st["debut"] + (moved - 1) / (30 * (clip.get("cadence") or 1)), 3)
                            st["raccord"] = [start, round(start + 0.4, 3)]
            laches = OBJETS_LACHES.get((self.decor_id(), (self.scene or {}).get("scene")), [])
            for prop in out["accessoires"]:
                if prop["objet"] in laches and prop.get("pas") and "lache" not in prop:
                    prop["lache"] = prop["pas"][-1]["fin"]
            # Exception propre au logiciel (OBJETS_RAMASSES) : cartes cachees quand l'eventail qui les ramasse apparait.
            par_objet = {prop["objet"]: prop for prop in out["accessoires"]}
            for fan, cards in OBJETS_RAMASSES.get((self.decor_id(), (self.scene or {}).get("scene")), {}).items():
                start = next((st["debut"] for st in par_objet.get(fan, {}).get("pas", []) if "hand_in" in st.get("animation", "")), None)
                for card in cards:
                    if start is not None and card in par_objet:
                        par_objet[card]["cache_apres"] = start
            # Regle propre au logiciel : parties de cartes (regles_cartes).
            self.regles_cartes(out)
            # Exception propre au logiciel (TROUS_FIGES) : objets figes entre deux de leurs pas.
            if (self.decor_id(), (self.scene or {}).get("scene")) in TROUS_FIGES:
                for prop in out["accessoires"]:
                    prop["trous_figes"] = True
            # Exception propre au logiciel (PORTES_FIXES) : portieres posees par les animations deja commencees.
            if (self.decor_id(), (self.scene or {}).get("scene")) in PORTES_FIXES:
                for prop in out["accessoires"]:
                    prop["portes_fixes"] = True
            # Exception propre au logiciel (HAUSSE_OBJETS) : objets de ce modele remontes dans ce decor (places, pas, trajets).
            hausses = HAUSSE_OBJETS.get(self.decor_id(), {})
            for thing in out["accessoires"] + out["animaux"] if hausses else []:
                dz = hausses.get((thing.get("mesh") or "").lower())
                if not dz:
                    continue
                for key in ("position", "repos", "place_repos"):
                    if thing.get(key):
                        thing[key] = [*thing[key][:2], thing[key][2] + dz, *thing[key][3:]]
                for step in thing.get("pas", []) + thing.get("propres", []):
                    if step.get("position"):
                        step["position"] = [*step["position"][:2], step["position"][2] + dz, *step["position"][3:]]
                    if step.get("trajet"):
                        step["trajet"] = [[*q[:2], q[2] + dz, *q[3:]] for q in step["trajet"]]
                    # Hauteur du sol de marche sous le pas (acteurs.ground_paths, comme FUN_00973350) : c'est elle qui pose
                    # l'objet. Le sol de marche de set_citystreet_commercial est a 0 sous la route dessinee a +0,0199 m.
                    if step.get("sol"):
                        step["sol"] = [round(z + dz, 4) for z in step["sol"]]
            # Effets d'objet allumes par commande (space_engine_on de la soucoupe : effets.prop_effect_groups) : chaque point
            # _sp_ du groupe present sur le modele recoit son effet, accroche a son noeud (effets.sp_node), d'un "_on" au
            # "_off" suivant.
            groups = effets.prop_effect_groups()
            for prop in out["accessoires"]:
                events = commands.get(prop["objet"], [])
                if not events or not groups:
                    continue
                try:
                    nodes = acteurs.prop_nodes(prop["mesh"], self.entries)[4]
                except (KeyError, ValueError, IndexError, struct.error, TypeError):
                    continue
                lit = []
                for group, pairs in groups.items():
                    spans, on = [], None
                    for start, text in events:
                        if not text.lower().startswith(group):
                            continue
                        if text.lower()[len(group):].startswith("_off"):
                            if on is not None:
                                spans.append((on, start))
                            on = None
                        elif on is None:
                            on = start
                    if on is not None:
                        spans.append((on, 1e9))
                    for effect, point in (pairs if spans else []):
                        found = effets.sp_points(prop["mesh"], self.entries, point)
                        if not found or not effets.load(effect, self.entries):
                            continue
                        node = effets.sp_node(point, nodes)
                        # Point qui ne nomme aucun noeud (pas fini par "a_" : FUN_00a95970 garde l'indice 0) : REGLE DEDUITE
                        # (2026-11-15, pas lue) : repere de la coque. Le noeud 0 du fichier est une roue (voitures de
                        # police), une portiere (fourgons), une pedale ou un manche (helicoptere, navettes) ou le plateau
                        # tournant de p_flyingsaucer_min (72 deg / 0,5 s) : rayons de shuttle_dogfight_1 dans tous les sens,
                        # alors que l'export du jeu ("Mon film green 07.mp4") les tire dans l'axe de heli_body_ca_.
                        # Coque = noeud qui porte la place de l'objet (noeud_place), sinon nom contenant "body", sinon 0.
                        n = len(point)
                        if n > 5 and not point.endswith("a_") and not (point[-1].isdigit() and point[n - 3:n - 1] == "a_"):
                            body = [i for i, name in enumerate(nodes) if "body" in name and not name.startswith("_sp_")]
                            node = prop["noeud_place"] if prop.get("noeud_place") is not None else body[0] if body else 0
                        for start, stop in spans:
                            lit += [{"debut": start, "fin": stop, "nom": effect, "noeud": node, "point": m} for m in found]
                if lit:
                    prop["moteurs"] = lit
            self.cigarettes_jetees(out["accessoires"])
            self.roues_continues(out["accessoires"])
            self.attelage_fluide(out)
            self.prop_effects(out["accessoires"])
            # Bruitages de la prise (banc de montage, export) : evenements son des animations.
            try:
                # Zones de sol du decor (bruits de pas, msh.rooms) : triangles vus de dessus, dans l'ordre du jeu.
                try:
                    zones = msh.rooms(msh.read(self.mesh, self.entries))
                except (KeyError, ValueError, IndexError, struct.error, TypeError):
                    zones = []
                out["zones_sol"] = [{"sol": g, "nom": name, "triangles": [round(float(v), 3) for v in tris[:, :, :2].reshape(-1)]} for _, name, g, tris in zones if g]
                self.ground_kinds = sorted({g for _, _, g, _ in zones if g})
                out["sons"] = self.scene_sounds(out, timeline, played, beasts, specs)
            except Exception:
                import traceback
                traceback.print_exc()
                out["sons"] = []
            return out
        except (KeyError, ValueError, TypeError, IndexError, OSError, zlib.error, struct.error):
            # Une scene qui ne se calcule pas : la cause dans la console, sinon la vue reste vide sans explication.
            import traceback
            traceback.print_exc()
            return {"acteurs": [], "pantins": [], "roles": [], "chemins": [], "departs_connus": 0, "animations": [], "deroulement": [], "duree": 0, "pistes_decor": [], "camera_jeu": [], "curseurs": [], "accessoires": [], "masque_decor": self.dome_mask(), "defilement_fond": [], "filtre_camera": []}

    def image_au_sol(self, animation, mesh, indice=0):
        """Cigarette jetee par une animation : (image ou elle touche le sol, image ou elle ne bouge plus, cadence), ou None. Au
        sol : ses deux bouts (noeud, et 8 cm plus loin sur son axe z) a moins de 5 cm. Si elle remonte ensuite de plus de 10 cm,
        2e valeur = l'image ou elle est le plus a plat entre les deux ; sinon None (sa piste est bonne jusqu'au bout)."""
        cle = (animation, mesh.lower(), indice)
        if not hasattr(self, "_au_sol"):
            self._au_sol = {}
        if cle not in self._au_sol:
            out = None
            try:
                clip = acteurs.prop_frames(animation, mesh, self.entries, indice)
                bouts = [(m[14], m[14] + 0.08 * m[10]) for m in clip["matrices"]]
                touche = next((n for n, b in enumerate(bouts) if max(b) < 0.05), None)
                if touche is not None:
                    monte = next((n for n in range(touche, len(bouts)) if max(bouts[n]) > 0.1), None)
                    plat = None if monte is None else min(range(touche, monte), key=lambda n: max(abs(b) for b in bouts[n]))
                    out = (touche, plat, 30 * (clip.get("cadence") or 1))
            except (KeyError, ValueError, IndexError, StopIteration, struct.error, TypeError):
                pass
            self._au_sol[cle] = out
        return self._au_sol[cle]

    def cigarettes_jetees(self, props, scene_du_jeu=True):
        """Cigarette jetee par terre (exception propre au logiciel, demande de l'utilisateur le 2026-12-30). Dans les fichiers du
        jeu, lean_wall_smoke_out la fait remonter de 41 cm une fois au sol, et le porteur ne la lache jamais : elle revient dans sa
        bouche des qu'une animation suivante a une piste de cigarette (highnoon_standoff2 : walk_cowboy_fast). Ici elle reste au
        sol : pas "au_sol" = instant ou la vue la fige ; scenes du jeu : ses pas d'apres sont retires et elle est "lachee" a la fin
        du sien. Aucune scene du jeu n'en rallume une autre. Scene Creator : la suite est celle que l'utilisateur a choisie."""
        for prop in props:
            try:
                if "cigarette_ca_" not in acteurs.prop_nodes(prop["mesh"], self.entries)[4]:
                    continue
            except (KeyError, ValueError, IndexError, struct.error, TypeError):
                continue
            for n, step in enumerate(prop.get("pas") or []):
                sol = self.image_au_sol(step["animation"], prop["mesh"], prop.get("indice", 0) or 0) if step.get("animation") else None
                if not sol:
                    continue
                touche, plat, rythme = sol
                instant = lambda image: round(step["debut"] + (image / rythme * 30 - (step.get("image") or 0)) / (30 * (step.get("vitesse") or 1)), 3)
                # Geste coupe avant la chute : la cigarette n'est pas jetee.
                if instant(touche) > step["fin"]:
                    continue
                if plat is not None:
                    step["au_sol"] = instant(plat)
                if scene_du_jeu:
                    del prop["pas"][n + 1:]
                    prop["lache"] = prop["jetee"] = step["fin"]
                    break

    def piste_roues(self, animation, mesh, indice=0):
        """Ce qu'il faut d'une piste pour ses roues (roues_continues) : matrices des morceaux, cadence, carrosserie, morceaux suivis."""
        cle = (animation, mesh.lower(), indice)
        if not hasattr(self, "_pistes_roues"):
            self._pistes_roues = {}
        if cle not in self._pistes_roues:
            try:
                clip = acteurs.prop_frames(animation, mesh, self.entries, indice)
                m = np.array(clip["matrices"], dtype=float)
                self._pistes_roues[cle] = {"m": m.reshape(len(m), -1, 4, 4).transpose(0, 1, 3, 2), "cadence": clip.get("cadence") or 1, "corps": clip.get("corps"),
                                           "suivis": set(clip.get("suivis") or []), "relatives": bool(clip.get("relatives"))}
            except (KeyError, ValueError, IndexError, StopIteration, struct.error, TypeError):
                self._pistes_roues[cle] = None
        return self._pistes_roues[cle]

    def attelage_fluide(self, out):
        """Diligence : depart et arret sans a-coup de vitesse (exception propre au logiciel, demande de l'utilisateur le 2026-12-30).
        Dans les fichiers du jeu, l'animation de depart finit a 0,7 m/s et la suivante roule a 1,33 m/s des sa 1re image
        (coach_pull_away a 1,8 s) ; a l'arret, 1,33 -> 0,73 (coach_pull_up a 3,2 s). Ici, tout l'attelage (diligence, cocher,
        passagers, chevaux) lit ses animations sur une meme courbe de temps, calculee pour que la vitesse monte (ou descende) en
        ligne droite et rejoigne la position du jeu au bout de la rampe : sabots et roues restent d'accord avec le sol, et rien ne
        change avant ni apres. "rythme" = [[instant de la scene, instant lu dans les animations], ...] (vue3d.html auRythme)."""
        for prop in out.get("accessoires") or []:
            pas = [s for s in prop.get("pas") or [] if s.get("animation") and s.get("deplacement")]
            if len(pas) < 2 or "stagecoach" not in prop["mesh"].lower():
                continue
            try:
                noms = [n or "" for n in acteurs.prop_nodes(prop["mesh"], self.entries)[4]]
            except (KeyError, ValueError, IndexError, struct.error, TypeError):
                continue
            pistes = [self.piste_roues(s["animation"], prop["mesh"], prop.get("indice", 0) or 0) for s in pas]
            if "stagecoach_ca_" not in noms or any(p is None for p in pistes):
                continue
            caisse, instants, lieux = noms.index("stagecoach_ca_"), [], []
            for s, p in zip(pas, pistes):
                c, sn, n = math.cos(s["cap"]), math.sin(s["cap"]), len(p["m"])
                for f in range(n):
                    t = s["debut"] + f / 30 / p["cadence"]
                    if t > s["fin"] + 1e-6 or (instants and t <= instants[-1]):
                        continue
                    x, y = (p["m"][f][caisse] @ np.array([-3.08, 0.02, 0.55, 1.0]))[:2] + np.array(s["deplacement"][:2]) * f / max(n - 1, 1)
                    instants.append(t)
                    lieux.append((s["position"][0] + c * x - sn * y, s["position"][1] + sn * x + c * y))
            lieux = np.array(lieux)
            course = lieux[-1] - lieux[0]
            if len(lieux) < 10 or np.linalg.norm(course) < 1:
                continue
            avance = (lieux - lieux[0]) @ (course / np.linalg.norm(course))
            grille = np.arange(instants[0], instants[-1], 1 / 120)
            X = np.interp(grille, instants, avance)
            vitesse = lambda t0, t1: float(np.interp(t1, grille, X) - np.interp(t0, grille, X)) / (t1 - t0)
            rythme = []
            for s, suivant in zip(pas, pas[1:]):
                j = suivant["debut"]
                if s["animation"] == suivant["animation"] or j - 0.1 < grille[0] or j + 0.15 > grille[-1]:
                    continue
                v0, v1 = vitesse(j - 0.1, j), vitesse(j + 0.02, j + 0.12)
                if abs(v1 - v0) < 0.3 or min(v0, v1) < 0.1:
                    continue
                part, haut = v1 > v0, max(v0, v1)
                # Cote lent : instant ou la diligence est encore (ou deja) arretee, dans l'animation de depart ou d'arret.
                lents = [t for t in grille if (s["debut"] <= t < j if part else j < t < suivant["fin"] - 0.05) and vitesse(t, t + 0.05) < 0.03 * haut]
                if not lents:
                    continue
                arret = max(lents) + 0.02 if part else min(lents)
                # Cote rapide : bout de la rampe, la ou la distance d'une vitesse en ligne droite egale celle du jeu.
                bout = None
                essais = [t for t in grille if (j < t < min(j + 0.7, grille[-1] - 0.1) if part else s["debut"] + 0.1 < t < j)]
                for t in essais if part else reversed(essais):
                    v = vitesse(t, t + 0.08) if part else vitesse(t - 0.08, t)
                    faite = abs(float(np.interp(t, grille, X) - np.interp(arret, grille, X)))
                    if abs(t - arret) * v / 2 <= faite:
                        bout = t
                        break
                if bout is None or bout == (essais[0] if part else essais[-1]):
                    continue
                ts = np.linspace(min(arret, bout), max(arret, bout), max(8, int(abs(bout - arret) * 60)))
                xa, xb = np.interp(ts[[0, -1]], grille, X)
                k = (ts - ts[0]) / (ts[-1] - ts[0])
                voulu = xa + (xb - xa) * (k * k if part else 1 - (1 - k) ** 2)
                dedans = (grille >= ts[0]) & (grille <= ts[-1])
                g = np.concatenate([[ts[0]], grille[dedans], [ts[-1]]])
                x = np.maximum.accumulate(np.interp(g, grille, X)) + np.arange(len(g)) * 1e-9
                lu = np.interp(voulu, x, g)
                lu[0], lu[-1] = ts[0], ts[-1]
                rythme += [[round(float(a), 4), round(float(b), 4)] for a, b in zip(ts, lu)]
            if not rythme or any(b[0] <= a[0] for a, b in zip(rythme, rythme[1:])):
                continue
            prop["rythme"] = rythme
            # Le reste de l'attelage : ceux dont une animation commence aux memes instants et avance de la meme distance.
            marques = [(s["debut"], float(np.hypot(*s["deplacement"][:2]))) for s in pas if np.hypot(*s["deplacement"][:2]) > 0.2]
            for h in [*(out.get("acteurs") or []), *(out.get("pantins") or []), *(out.get("animaux") or [])]:
                siens = [(s["debut"], float(np.hypot(*s["deplacement"][:2]))) for s in h.get("pas") or [] if s.get("deplacement")]
                if marques and all(any(abs(a - t) < 0.05 and abs(d - e) < 0.05 for t, e in siens) for a, d in marques):
                    h["rythme"] = rythme

    def roues_continues(self, props):
        """Roues des vehicules sans saut d'une animation a la suivante (exception propre au logiciel, demande de l'utilisateur le
        2026-12-30, coach_pull_away). Chaque animation du jeu a ses angles de roue : au raccord (1,8 s : 20 degres) ou quand la meme
        animation recommence (148 degres), la roue sautait. Ici elle repart de l'angle ou elle etait : prop["tours"] = pour chaque roue
        [morceau, centre, axe (0 = x, 1 = y), [[instant, angle ajoute]...]], deux points au meme instant = changement de piste.
        Diligence qui avance dans le decor : la roue tourne de la distance que parcourt son centre (les pistes s'arretaient de tourner
        avant 1,8 s et l'arriere tournait 30 % trop vite). Decor qui defile (036) : la diligence n'avance pas, sa piste est gardee.
        Voiture qui accelere roues immobiles (car_stunt_crash_street et _hit, 2 s avant le choc : 0 a 13 m/s, aucun tour dans le
        fichier du jeu ; demande de l'utilisateur le 2026-12-30) : la roue tourne aussi de la distance parcourue (elancees)."""
        def tour(d, u):
            # Part de la rotation d autour de l'axe u du modele (braquage et cahots laisses de cote).
            return math.atan2(d[0, 2] - d[2, 0], d[0, 0] + d[2, 2]) if u == 1 else math.atan2(d[2, 1] - d[1, 2], d[1, 1] + d[2, 2])

        for prop in props:
            pas = prop.get("pas") or []
            try:
                noeuds = acteurs.prop_nodes(prop["mesh"], self.entries)
            except (KeyError, ValueError, IndexError, struct.error, TypeError):
                continue
            noms = [n or "" for n in noeuds[4][:len(noeuds[3])]]
            roues = [i for i, n in enumerate(noms) if "wheel" in n and "steering" not in n]
            if len(roues) < 2 or not pas:
                continue
            indice = prop.get("indice", 0) or 0
            diligence = "stagecoach_ca_" in noms
            piste = lambda s: self.piste_roues(s["animation"], prop["mesh"], indice) if s.get("animation") else None
            tous = [s for s in [*pas, *(prop.get("autres") or []), *(prop.get("propres") or [])] if piste(s)]
            if not tous:
                continue
            a_corps = any(piste(s)["corps"] is not None for s in tous)
            principal = lambda t: next((s for s in reversed(pas) if s["debut"] <= t and piste(s)), None)

            def image(s, t):
                """Image (fractionnaire) de la piste a l'instant t, comme sample dans vue3d.html."""
                c, n = piste(s), len(piste(s)["m"])
                f = ((s.get("image") or 0) + max(0.0, t - s["debut"]) * 30 * (s.get("vitesse") or 1)) * c["cadence"]
                return f % max(n - 1, 1) if s.get("trajet") else min(n - 1, f)

            def source(i, t):
                """Pas dont la vue prend la roue i a l'instant t (vue3d.html drawProp, portesAutres, keepParts)."""
                choix = None
                for s in tous if a_corps else [s for s in pas if piste(s)]:
                    c = piste(s)
                    if s["debut"] <= t and i in c["suivis"] and (c["relatives"] or not a_corps) and (choix is None or s["debut"] >= choix["debut"]):
                        choix = s
                return choix or principal(t)

            def pose(s, i, f):
                """Rotation de la roue par rapport a la caisse, image f."""
                c = piste(s)
                m = c["m"][int(round(f))]
                b = noms.index("stagecoach_ca_") if diligence else c["corps"]
                return m[i][:3, :3] if b is None else m[b][:3, :3].T @ m[i][:3, :3]

            def lieu(s, i, f, centre):
                """Centre de la roue dans le decor, et direction de son essieu, image f."""
                c = piste(s)
                m, k = c["m"][f], min(1.0, f / max(len(c["m"]) - 1, 1))
                autour = lambda a: np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
                r = autour(s["cap"])
                p = np.array(s["position"], dtype=float)
                if s.get("deplacement"):
                    p = p + r @ np.array(s["deplacement"][:3]) * k
                    # Comme dans la vue : l'objet tourne avec le deplacement (voiture qui reste sur place quand l'acteur pivote).
                    r = autour(s["cap"] + (s["deplacement"][3] if len(s["deplacement"]) > 3 else 0) * k)
                elif s.get("suivante"):
                    p = p + (np.array(s["suivante"], dtype=float) - p) * k
                return p + r @ (m[i] @ np.array([*centre, 1.0]))[:3], r @ m[i][:3, 1 if diligence else 0]

            def elancees(s):
                """Images ou la voiture accelere sans qu'aucune roue tourne : impossible roues bloquees, c'est un oubli du fichier.
                Freinage roues bloquees (skid_stop), glissade de cote et voiture en l'air : laisses tels quels. Seuils CHOISIS."""
                c = piste(s)
                if diligence or c["corps"] is None or s.get("trajet") or "cap" not in s:
                    return set()
                if "elan" not in c or c["elan"][0] != (s.get("deplacement"), s["cap"]):
                    siennes = [i for i in roues if i in c["suivis"]]
                    n, bloquee = len(c["m"]) - 1, []
                    centres = {i: np.array(noeuds[3][i], dtype=float)[:3, 3] for i in siennes}
                    for f in range(n if siennes else 0):
                        i = siennes[-1]
                        (p0, e0), (p1, _) = lieu(s, i, f, centres[i]), lieu(s, i, f + 1, centres[i])
                        d = p1 - p0
                        va, travers = abs(float(d[0] * e0[1] - d[1] * e0[0])), abs(float(d[0] * e0[0] + d[1] * e0[1]))
                        fixe = all(abs(tour(pose(s, i, f).T @ pose(s, i, f + 1), 0)) < math.radians(0.5) for i in siennes)
                        bloquee.append(va if fixe and va > 0.005 and travers < 0.2 * va + 0.005 and abs(p0[2] - s["position"][2] - centres[i][2]) < 0.15 else None)
                    images, f = set(), 0
                    while f < n and bloquee:
                        g = f
                        while g < n and bloquee[g] is not None:
                            g += 1
                        course = bloquee[f:g]
                        if len(course) >= 6 and sum(course) > 0.5 and np.mean(course[-3:]) > 1.3 * np.mean(course[:3]):
                            images |= set(range(f, g))
                        f = g + 1
                    c["elan"] = ((s.get("deplacement"), s["cap"]), images)
                return c["elan"][1]

            tours = []
            for i in roues:
                centre = [round(float(v), 4) for v in np.array(noeuds[3][i], dtype=float)[:3, 3]]
                axe = 1 if diligence else 0
                # Diligence qui roule vraiment : ses pistes font tourner la roue (plus de 30 degres) et avancer la caisse (plus d'1 m).
                # Garee (coach_exit), le "deplacement" est celui de l'acteur, et la roue ne tourne pas.
                avance = False
                if diligence:
                    roule = [s for s in pas if piste(s) and i in piste(s)["suivis"]]
                    vire = sum(abs(tour(pose(s, i, f).T @ pose(s, i, f + 1), axe)) for s in roule for f in range(len(piste(s)["m"]) - 1))
                    va = sum(float(np.linalg.norm((lieu(s, i, len(piste(s)["m"]) - 1, centre)[0] - lieu(s, i, 0, centre)[0])[:2])) for s in roule)
                    # Au galop (coach_pull_away_fast) elle ferait 40 a 50 degres par image : avec ses rayons, elle paraitrait arretee ou
                    # a reculons. Le jeu l'a ralentie expres (16 degres) : sa vitesse est gardee, sans les sauts. Limite CHOISIE.
                    vite = max((float(np.linalg.norm((lieu(s, i, f + 1, centre)[0] - lieu(s, i, f, centre)[0])[:2])) for s in roule for f in range(len(piste(s)["m"]) - 1)), default=0)
                    avance = vire > 0.5 and va > 1.0 and vite / max(centre[2], 0.1) < math.radians(12)
                instants = {s["debut"] for s in tous if s["debut"] >= pas[0]["debut"]}
                for s in tous:
                    if s.get("trajet"):
                        boucle = (len(piste(s)["m"]) - 1) / (30 * piste(s)["cadence"] * (s.get("vitesse") or 1))
                        instants |= {round(s["debut"] + n * boucle, 4) for n in range(1, int((s["fin"] - s["debut"]) / max(boucle, 0.1)) + 1)}
                points, ajout, avant = [], 0.0, None
                instants = sorted(instants)
                for n, t in enumerate(instants):
                    s = source(i, t)
                    if s is None:
                        continue
                    if avant is not None:
                        points.append([t, ajout])
                        fin = image(avant, t - 1e-4)
                        ajout += tour(pose(s, i, image(s, t)).T @ pose(avant, i, fin), axe)
                        ajout = (ajout + math.pi) % (2 * math.pi) - math.pi
                    points.append([t, ajout])
                    suite = instants[n + 1] if n + 1 < len(instants) else s["fin"]
                    roulees = range(len(piste(s)["m"])) if avance else elancees(s)
                    if roulees and i in piste(s)["suivis"]:
                        f, pas_image = int(round(image(s, t))), 1 / (30 * piste(s)["cadence"] * (s.get("vitesse") or 1))
                        dernier = min(len(piste(s)["m"]) - 1, int(math.ceil(image(s, suite - 1e-4))))
                        while f < dernier:
                            (p0, e0), (p1, _) = lieu(s, i, f, centre), lieu(s, i, f + 1, centre)
                            d = p1 - p0
                            if f in roulees:
                                ajout += float(np.dot([-d[1], d[0], 0.0], e0)) / max(centre[2], 0.1) - tour(pose(s, i, f).T @ pose(s, i, f + 1), axe)
                            f += 1
                            points.append([round(s["debut"] + (f / piste(s)["cadence"] - (s.get("image") or 0)) / (30 * (s.get("vitesse") or 1)), 4), ajout])
                        # La derniere image deborde du pas (fin entre deux images) : la valeur au moment exact du changement.
                        if len(points) > 1 and points[-1][0] > suite:
                            (t0, a0), (t1, a1) = points[-2:]
                            ajout = a0 + (a1 - a0) * (suite - t0) / max(t1 - t0, 1e-6)
                            points[-1] = [suite, ajout]
                    avant = s
                if max((abs(a) for _, a in points), default=0) > 0.005:
                    tours.append([i, centre, axe, [[t, round(a, 4)] for t, a in points]])
            if tours:
                prop["tours"] = tours

    def prop_effects(self, props):
        """Tirs et fumee de cigarette des accessoires tenus, d'apres les evenements des animations de leurs pas."""
        # Fumee de cigarette (MV::FX::CCigarette, FUN_00a8efa0) : creee pour tout objet dont le maillage a un noeud
        # "cigarette_ca_" (p_cirarette.msh).
        for prop in props:
            # Tirs (FUN_00a057e0 -> FUN_00a04080) : evenement son META_PROP_PISTOL (ou META_PROP_GUN) des animations jouees
            # par l'arme, si un noeud de l'objet commence par "pistol" (ou "gun") ; effet au point _sp_gun_fx.
            try:
                nodes = acteurs.prop_nodes(prop["mesh"], self.entries)[4]
                point = effets.muzzle_point(prop["mesh"], self.entries)
            except (KeyError, ValueError, IndexError, struct.error, TypeError):
                nodes, point = [], None
            shots = []
            if point:
                for pistol, family in ((True, "pistol"), (False, "gun")):
                    if not any(n.startswith(family) for n in nodes):
                        continue
                    name = effets.muzzle_effect(prop["mesh"], pistol, self.entries) or "rph_muzzleflash_pistol"
                    if not effets.load(name, self.entries):
                        continue
                    for step in prop.get("pas", []):
                        for kind, frame, value in effets.anim_events(step.get("animation"), self.entries):
                            if kind == "son" and frame > 0 and value == ("META_PROP_PISTOL" if pistol else "META_PROP_GUN"):
                                shots.append({"debut": round(step["debut"] + frame * 0.1, 3), "nom": name, "point": point})
            prop["tirs"] = sorted(shots, key=lambda x: x["debut"])
            try:
                prop["cigarette"] = "cigarette_ca_" in acteurs.prop_nodes(prop["mesh"], self.entries)[4]
            except (KeyError, ValueError, IndexError, struct.error, TypeError):
                prop["cigarette"] = False
            # Allumage / arret (FUN_00a04190, evenements de type 3 des .fx des animations jouees par l'objet) : un
            # evenement part quand l'animation franchit son image (image precedente < image <= courante, jamais a
            # l'image de depart : ceux de l'image 0 ne partent pas) ; une image d'animation par image de 0,1 s du jeu
            # (sit_smoking_in : 107 images = 10,7 s, comme clip_ticks).
            if prop["cigarette"]:
                # Image 0 : seulement quand la meme animation reboucle (image courante < precedente), ou pour la boucle deja
                # en cours quand la prise commence (figurant qui fume avant la prise : son allumage n'est pas dans la prise).
                events, steps = [], prop.get("pas", [])
                for n, step in enumerate(steps):
                    again = n > 0 and steps[n - 1].get("animation") == step.get("animation")
                    for kind, frame, value in effets.anim_events(step.get("animation"), self.entries):
                        if kind == "fumee" and (frame > 0 or again or (n == 0 and step["debut"] <= 0)):
                            events.append([round(step["debut"] + frame * 0.1, 3), value == 0])
                # Cigarette jetee (cigarettes_jetees) dont l'animation n'a pas d'evenement d'arret (wes_showd_hero_stub, qui l'ecrase
                # pourtant du pied) : elle ne fume plus une fois le geste fini.
                if prop.get("jetee") is not None and sorted(events)[-1:] and sorted(events)[-1][1]:
                    events.append([prop["jetee"], False])
                prop["fumee"] = sorted(events)

    def sang_possible(self):
        """Un role de la scene peut-il etre touche par une balle, avec n'importe lequel de ses reglages ? D'apres les gestes et les
        commandes de sang cites par la scene : la vue montre alors l'option "Sang", meme si personne n'est touche avec les reglages
        du moment. Les figurants n'ont pas de reglage : leur sang est deja dans les effets de la prise, ou n'y sera jamais."""
        try:
            for s in flm.strings(msh.read(self.flm, self.entries)):
                s = s.lower()
                if s in ("blood_cloud", "blood_splash"):
                    return True
                suite = flm.Sequence(s, self.entries) if s.endswith(".seq") and s in self.entries else None
                if any(effets.impacts(a, self.entries) for a in (suite.clips + suite.extras if suite else [s] if s.endswith(".anm") else [])):
                    return True
        except (KeyError, ValueError, TypeError, IndexError, struct.error, zlib.error):
            pass
        return False

    def poser_flashs(self, timeline):
        """Flash d'appareil photo (FUN_00a05bb0 : commande "flash_photo" d'un .fx d'animation -> FUN_00a04fc0) : a l'image de
        l'evenement (une image d'animation par 0,1 s, comme les tirs), place au point de la main droite de l'acteur."""
        for steps in timeline:
            flashes = [round(step["debut"] + frame * 0.1, 3) for step in steps
                       for kind, frame, value in effets.anim_events(step.get("animation"), self.entries)
                       if kind == "commande" and value == "flash_photo" and frame > 0 and step["debut"] + frame * 0.1 < step.get("fin", 1e9)]
            if steps and flashes:
                steps[0]["flashs"] = sorted(flashes)

    def cast_creee(self):
        """Comme cast(), pour une scene du Scene Creator (scenes_creees.py) : pas de .flm, le deroulement vient de ses blocs.
        Dans un film (etape 3), les roles sont ceux de la copie (creation) et "acteurs" dit qui les joue ; un role sans
        acteur est un pantin, comme dans les scenes du jeu.
        Roles, animations, deplacements, gestes a plusieurs, accessoires tenus ; effets, sons et portes (evenements_crees, etape 5)."""
        import accessoires_creees, evenements_crees, scenes_creees, vehicules_crees
        plan, joues = self.scene, self.scene.get("acteurs", [])
        if self.scene.get("creation"):
            plan = {**self.scene, "acteurs": self.scene["creation"]["roles"], "tenus": self.scene["creation"].get("tenus") or [], "evenements": self.scene["creation"].get("evenements") or [], "origine": self.scene["creation"].get("origine"), "betes": self.scene["creation"].get("betes") or []}
            joues = [next((a for a in joues if a.get("role") == r), None) for r in range(len(plan["acteurs"]))]
        specs = plan["acteurs"]
        try:
            floor = acteurs.walk_floor(self.sol_mesh(), self.entries)
        except (KeyError, ValueError, IndexError, struct.error):
            floor = None
        sol = lambda x, y: round(msh.floor_at(floor, x, y), 3) if floor is not None else 0.0
        joueurs = []
        try:
            timeline, duration, infos, joueurs = scenes_creees.derouler(plan, self.entries, True)
            timeline = acteurs.ground_paths(timeline, self.sol_mesh(), self.entries, self.decor_id() in SOL_VISIBLE)
            scenes_creees.accorder_hauteurs(timeline)
            vehicules_crees.attacher(joueurs, timeline, sol, duration)
        except (KeyError, ValueError, TypeError, IndexError, OSError, zlib.error, struct.error):
            import traceback
            traceback.print_exc()
            timeline, duration, infos, joueurs = [[] for _ in specs], 1.0, {}, []
        # Animaux et vehicules (etape 7) : ranges apres les personnages.
        betes = [(len(specs) + n, a) for n, a in enumerate(plan.get("betes") or [])]
        pas_betes, timeline = dict(enumerate(timeline[len(specs):], len(specs))), timeline[:len(specs)]
        # Scene tiree d'une scene du jeu (partir_du_jeu.py) : ses plans, l'etat de son decor, ce que les blocs ne disent pas.
        origine = plan.get("origine") or {}
        pas_decor, numeros = origine.get("pas_decor") or [], {a["id"]: i for i, a in enumerate(specs)}
        for i, a in enumerate(specs):
            if timeline[i] and (origine.get("altitudes") or {}).get(a["id"]):
                timeline[i][0]["altitude"] = origine["altitudes"][a["id"]]
        self.poser_flashs(timeline)
        actors, puppets, free = [], [], []
        shown = self.scene.get("pantins", True) is not False
        for i, role in enumerate(specs):
            x, y = role["position"]
            z = timeline[i][0]["sol"][0] if timeline[i] and timeline[i][0].get("sol") else round(msh.floor_at(floor, x, y), 3) if floor is not None else 0.0
            place, spec = (x, y, z, role.get("angle") or 0), joues[i]
            if spec is not None:
                actors.append({**acteurs.actor_view(spec, place, self.entries, self.age(self.sheet_index(spec), spec.get("tete"))), "numero": i, "film": spec.get("film")})
                continue
            free.append(timeline[i] if shown else [])
            if shown:
                rank = role_rank([{"figurant": False}] * len(specs), i, 0, self.scene.get("liens") or {})
                view = acteurs.actor_view(PUPPET, place, self.entries)
                view["modeles"], view["corps"] = [PUPPET_MESH + "|" + PUPPET_LOOKS[rank]], PUPPET_MESH
                view["correction_tete"] = acteurs.head_fix(PUPPET_MESH, self.entries)
                puppets.append({**view, "numero": i, "nom": role.get("nom") or langues.t("commun.role_n", n=i + 1), "pas": timeline[i], "rang": rank, "couleur": PUPPET_COLOURS[rank]})
        # Accessoires tenus : porteurs ranges comme la vue les compte (acteurs, puis pantins) ; porteur cache : objet cache.
        rangs = {a["numero"]: n for n, a in enumerate(actors + puppets)}
        props = accessoires_creees.suivre(plan.get("tenus") or [], specs, timeline, infos, self.entries)
        for p in props:
            self.prop_pieces(p)
            perdus = {n for n, s in enumerate(p["pas"]) if s["porteur"] not in rangs}
            for s in p["pas"]:
                s["porteur"] = rangs.get(s["porteur"])
            for f in p["phases"]:
                if f.get("n") in perdus or f["etat"] == "main" and f["porteur"] not in rangs:
                    f["etat"] = "cache"
                elif "porteur" in f:
                    f["porteur"] = rangs.get(f["porteur"])
            if p["place"]:
                x, y, h, cap = p["place"]
                p["place"] = [x, y, round(h + (msh.floor_at(floor, x, y) if floor is not None else 0.0), 3), round(math.radians(cap), 5)]
        self.cigarettes_jetees(props, False)
        self.prop_effects(props)
        animaux = []
        for n, a in betes:
            (x, y), angle, z = a["position"], a.get("angle") or 0, sol(*a["position"])
            commun = {"mesh": a["mesh"], "numero": n, "nom": a.get("nom") or "", "position": [x, y, z], "angle": angle}
            if a["mesh"] not in self.entries:
                continue
            if a["espece"] != "vehicule":
                pas = pas_betes.get(n) or []
                animaux.append({**commun, "objet": len(plan.get("tenus") or []) + n, "pas": pas, "defaut": scenes_creees.ANIMAUX[a["espece"]]["attente"]})
                continue
            v = joueurs[n] if n < len(joueurs) else vehicules_crees.creer(n, a, self.entries, None)
            if v.fiche["coque"] is None:
                continue
            v.propres += (origine.get("propres") or {}).get(a["id"], [])
            morceaux, masque = v.morceaux(duration)
            masque = (origine.get("masques") or {}).get(a["id"], masque)
            item = {**commun, "id": a["id"], "altitude": (origine.get("altitudes") or {}).get(a["id"]), "objet": len(plan.get("tenus") or []) + n, "pas": [], "autres": [], "masque": masque, "rail": v.rail(sol), "morceaux": morceaux, "roulages": v.roulages, "traces": v.traces,
                    "roues": v.fiche["roues"], "lateral": v.fiche["avant"] + math.pi / 2, "centre": [*v.fiche["centre"], 0.9], "boite": v.fiche["boite"]}
            self.prop_pieces(item)
            props.append(item)
        evenements = plan.get("evenements") or []
        try:
            evenements_crees.masquer(specs, timeline, infos, self.mesh, self.entries)
            pistes = evenements_crees.pistes(evenements, infos, acteurs.actor_set_tracks([s for i, s in enumerate(timeline) if i in rangs], self.mesh, self.entries), self.mesh, self.entries)
        except (KeyError, ValueError, TypeError, IndexError, struct.error):
            import traceback
            traceback.print_exc()
            pistes = []
        effets_scene = evenements_crees.en_effets(evenements, infos, {a["id"]: rangs[i] for i, a in enumerate(specs) if i in rangs}, sol, {a["id"]: (n, a["espece"]) for n, a in betes})
        effets_scene = [e for e in effets_scene if e]
        try:
            pistes = acteurs.set_tracks([m for m in pas_decor if "animation" in m], self.mesh, self.entries) + pistes
            effets_scene += self.effects([m for m in pas_decor if "effet" in m])
        except (KeyError, ValueError, TypeError, IndexError, struct.error):
            import traceback
            traceback.print_exc()
        # Commandes de sang de la scene du jeu ; celles des gestes reviennent d'elles-memes (scene_sounds).
        effets_scene += [{"debut": s["debut"], "sang": s["sang"], "os": effets.OS_TOUCHE, "role": numeros[s["role"]]} for s in origine.get("sang") or [] if s["role"] in numeros]
        engins = {a["id"]: len(plan.get("tenus") or []) + n for n, a in betes if a["espece"] == "vehicule"}
        effets_scene += [{**e, "vehicule": engins[e["vehicule"]]} for e in origine.get("effets_engins") or [] if e["vehicule"] in engins]
        plans = []
        for p in origine.get("camera") or []:
            suivi = p.get("suivi")
            if suivi:
                n = rangs.get(numeros.get(suivi.get("role")))
                objet = next((x for x in props if x["id"] == suivi.get("tenu")), None)
                p = {**p, "suivi": {**suivi, "acteur": n}} if n is not None else {**p, "suivi": {**suivi, "accessoire": objet["objet"], "mesh": objet["mesh"]}} if objet else {k: v for k, v in p.items() if k != "suivi"}
            plans.append(p)
        pas_tous = [s for i, s in enumerate(timeline) if i in rangs]
        timeline = [steps for steps, spec in zip(timeline, joues) if spec is not None]
        out = {"acteurs": actors, "pantins": puppets, "pantins_visibles": shown, "animaux": animaux, "roles": [a.get("nom") or "" for a in specs], "chemins": [], "departs_connus": len(specs),
               "reperes": evenements_crees.reperes(evenements, sol, self.mesh, self.entries),
               "animations": [], "deroulement": timeline, "duree": duration, "pistes_decor": pistes, "camera_jeu": plans or scenes_creees.camera_defaut(plan, duration, self.entries), "curseurs": [],
               "accessoires": props, "masque_decor": self.dome_mask() + [m for m in pas_decor if "cacher" in m], "effets": effets_scene, "defilement_fond": [m for m in pas_decor if "defile" in m],
               "filtre_camera": sorted([m for m in pas_decor if "filtre" in m], key=lambda m: m["debut"]), "altitudes": sorted([m for m in pas_decor if "altitude" in m], key=lambda m: m["debut"]),
               "sens_fond": sorted([m for m in pas_decor if "inverse" in m], key=lambda m: m["debut"]),
               "peau_decor": {"modele": self.mesh.lower() + "|peau", "pistes": acteurs.set_skin_tracks([m for m in pas_decor if "animation" in m], self.mesh, self.entries) if pas_decor else []} if acteurs.set_skeleton(self.mesh, self.entries) else None}
        try:
            zones = msh.rooms(msh.read(self.mesh, self.entries))
        except (KeyError, ValueError, IndexError, struct.error, TypeError):
            zones = []
        out["zones_sol"] = [{"sol": g, "nom": name, "triangles": [round(float(v), 3) for v in tris[:, :, :2].reshape(-1)]} for _, name, g, tris in zones if g]
        self.ground_kinds = sorted({g for _, _, g, _ in zones if g})
        try:
            qui = {specs[p["numero"]]["id"]: [sorte, n] for sorte, l in (("acteur", actors), ("pantin", puppets)) for n, p in enumerate(l)}
            qui.update({a["id"]: next((["animal", k] for k, b in enumerate(animaux) if b["numero"] == n), ["objet", len(plan.get("tenus") or []) + n]) for n, a in betes})
            femmes = {specs[i]["id"] for i, a in enumerate(joues) if a is not None and str(a.get("costume", "")).lower().startswith("f_")}
            out["sons"] = self.scene_sounds(out, timeline, free, animaux, [a for a in joues if a is not None], lambda tirer: evenements_crees.en_sons(evenements, infos, qui, femmes, sol, tirer)
                                            + evenements_crees.sons_portes(evenements, infos, pas_tous, self.mesh, self.entries, tirer))
        except Exception:
            import traceback
            traceback.print_exc()
            out["sons"] = []
        return out

    def scene_sounds(self, out, timeline, played, beasts, specs, ajoutes=None):
        """Bruitages de la prise (pas, coups, armes, portes, voix...) : evenements son (type 1) des .fx des animations jouees,
        comme le jeu (FUN_00987bc0 a la lecture, FUN_00a057e0 puis FUN_00a04d30 au passage de l'image) :
        - l'evenement part quand l'animation franchit son image (une image d'animation = 0,1 s) ; image 0 seulement quand
          l'animation reboucle (ou suit la meme animation) ;
        - GUN_HANDGUN_* -> META_PROP_PISTOL ; FOOTSTEP (nom exact) -> FOOTSTEP_<sol> : zones de sol du decor NON lues, le jeu
          garde alors FOOTSTEP (beton) ;
        - META_SEX_X -> X_MALE_n / X_FEMALE_n (costume f_ = femme ; n = 1..5 : le jeu le tire d'un mot de l'acteur non lu,
          ici fixe par la tete de l'acteur) ;
        - META_PROP_X -> X_<numero de l'objet> pour l'objet tenu dont un noeud commence par x (numero du .inf, comme
          l'eclair de tir) ; joue par les pas de l'objet (animations de son porteur) ;
        - autre nom : declencheur des banques de bruitages tel quel.
        Un son tire parmi ceux du declencheur et un volume dans sa plage, toujours les memes pour une scene (regle du tirage
        du jeu non lue). Renvoie [{t, banque, i, volume, hauteur, duree, distance, qui, position}] ; qui = ["acteur", n],
        ["pantin", n], ["animal", n] ou ["objet", n] (pour situer le son par rapport a la camera)."""
        import ambiance, hashlib, scenes_creees
        sons = []
        # Sons des gestes des mods (mods.SONS) : a leur instant (secondes) dans le geste, sans fichier .fx.
        des_mods = scenes_creees.catalogue().get("sons") or {}
        # Et leur sang (mods.SANG), ajoute aux effets de la scene : la vue ne le dessine que si son option est active.
        du_sang = scenes_creees.catalogue().get("sang") or {}
        des_mods = {a: des_mods.get(a, []) + du_sang.get(a, []) for a in {**des_mods, **du_sang}}
        graine = (self.scene or {}).get("scene", "") + "|" + str(self.flm)

        def hasard(*cle):
            return int(hashlib.md5((graine + "|" + "|".join(map(str, cle))).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF

        def instants(steps, end_total):
            """(instant, nom, pas) des evenements son des pas donnes."""
            for n, step in enumerate(steps):
                anim = step.get("animation")
                if not anim or not anim.endswith(".anm"):
                    continue
                events = [(f, v) for k, f, v in effets.anim_events(anim, self.entries) if k == "son" and v] + [(s["temps"] * 10, s) for s in des_mods.get(anim, [])]
                events += [(f, {"impact": sorte, "os": bone, "balle": sorte == "blood_cloud" and effets.par_balle(anim, self.entries)}) for f, sorte, bone in effets.impacts(anim, self.entries)]
                if not events:
                    continue
                fin = step.get("fin")
                if fin is None:
                    fin = steps[n + 1]["debut"] if n + 1 < len(steps) else end_total
                longueur = max(0.1, flm.clip_ticks(anim, self.entries) * 0.1)
                if anim in des_mods:
                    longueur = max(0.1, longueur - 0.1)      # un tour = ce que montre la vue (images - 1)
                suite = n > 0 and steps[n - 1].get("animation") == anim
                if "image" in step:
                    # Troncon d'un trajet du Scene Creator : l'allure est deja a l'image "image" et va a sa vitesse "vitesse" ;
                    # un tour = ce que montre la vue (images - 1), pour que le bruit tombe sur le pas.
                    periode, rythme = longueur if anim in des_mods else max(0.1, longueur - 0.1), step.get("vitesse") or 1
                    phase = step["image"] / 30
                    for tour in range(int(phase / periode), int((phase + (fin - step["debut"]) * rythme) / periode) + 1):
                        for frame, name in events:
                            t = step["debut"] + (tour * periode + frame * 0.1 - phase) / rythme
                            if step["debut"] <= t < fin and (frame or tour):
                                yield round(t, 3), name, step
                    continue
                tour, debut = 0, step["debut"]
                while debut < fin and tour < 200:
                    for frame, name in events:
                        if frame == 0 and tour == 0 and not suite:
                            continue
                        t = debut + frame * 0.1
                        if t < fin and t >= 0:
                            yield round(t, 3), name, step
                    tour += 1
                    debut += longueur

        def tirer(t, name, cle):
            found = ambiance.declencheur(name)
            if not found:
                return None
            banque, choix = found
            i = choix[int(hasard(cle, t, name) * len(choix)) % len(choix)]
            s = ambiance.fiche(banque, i)
            volume = s["volume_min"] + hasard(cle, t, name, "v") * (s["volume_max"] - s["volume_min"])
            return {"nom": name, "banque": banque, "i": i, "volume": round(volume, 4), "hauteur": s["hauteur"], "duree": s["duree"], "distance": s["distance"]}

        def ajoute(t, name, qui, position, cle, categorie="bruitage"):
            son = tirer(t, name, cle)
            if not son:
                return
            son.update({"t": t, "qui": qui, "position": position, "categorie": categorie})
            # FOOTSTEP (nom exact, FUN_00987bc0 drapeau 0x40) : le jeu prend FOOTSTEP_<sol> du sol sous l'acteur a cet
            # instant (FUN_00a04d30). Le lecteur connait la position animee : il choisit parmi ces variantes (sols du decor).
            if name == "FOOTSTEP":
                variantes = {}
                for g in getattr(self, "ground_kinds", []):
                    v = tirer(t, "FOOTSTEP_" + {1: "EARTH", 2: "SAND", 3: "WATER", 4: "GRASS", 5: "METAL", 6: "WOOD", 7: "CARPET", 8: "CONCRETE", 9: "TILE"}[g], cle)
                    if v:
                        variantes[str(g)] = v
                if variantes:
                    son["variantes"] = variantes
            sons.append(son)

        total = out.get("duree") or 0
        voix = lambda spec: int(hashlib.md5(str((spec or {}).get("tete", "")).encode()).hexdigest()[:4], 16) % 5 + 1
        porteurs = []
        for kind, groups, extra in (("acteur", timeline, specs), ("pantin", played, [None] * len(played)), ("animal", [b["pas"] for b in beasts], [None] * len(beasts))):
            for n, steps in enumerate(groups):
                spec = extra[n] if n < len(extra) else None
                femme = str((spec or {}).get("costume", "")).lower().startswith("f_")
                for t, name, step in instants(steps, total):
                    if isinstance(name, dict) and "impact" in name:
                        # Balle recue (effets.impacts) : sang de ce personnage, dessine si l'option de la vue est active.
                        if kind != "animal":
                            out.setdefault("effets", []).append({"debut": t, "sang": name["impact"], "os": name["os"], "role": out["acteurs" if kind == "acteur" else "pantins"][n]["numero"], "geste": True, **({"balle": True} if name["balle"] else {})})
                        continue
                    if isinstance(name, dict) and "sang" in name:
                        noms_os = [b[0].lower() for b in acteurs.animal_skeleton(beasts[n]["mesh"], self.entries)] if kind == "animal" else []
                        if name["os"].lower() in noms_os:
                            out.setdefault("effets", []).append({"debut": t, "sang": name["sang"], "animal": n, "os": noms_os.index(name["os"].lower()), "point": name["point"], "hauteur": name["hauteur"], **({"reglage": name["reglage"]} if name.get("reglage") else {})})
                        continue
                    if isinstance(name, dict):
                        # Geste d'un animal avec un personnage : la voix est au personnage, le reste a l'animal.
                        if (name["voix"] is None) != (kind == "animal") or name["voix"] and (name["voix"] == "femme") != femme:
                            continue
                        banque, duree = name["choix"][int(hasard(kind + str(n), t, name["choix"][0][0]) * len(name["choix"])) % len(name["choix"])]
                        sons.append({"nom": banque.split(":")[1], "banque": banque, "i": 0, "volume": name["volume"], "hauteur": 1, "duree": duree, "distance": name["distance"],
                                     "t": t, "qui": [kind, n], "position": step.get("position"), "categorie": "voix" if name["voix"] else "bruitage"})
                        continue
                    if name.startswith("GUN_HANDGUN_"):
                        name = "META_PROP_PISTOL"
                    if name.startswith("META_PROP_"):
                        continue  # joue par l'objet tenu (pas de l'objet, plus bas)
                    if name.startswith("META_SEX_"):
                        if kind == "animal":
                            continue
                        # Voix (cris, rires, toux...) : classees a part, a couper quand la synchro labiale donnera la voix.
                        ajoute(t, "%s_%s_%d" % (name[9:], "FEMALE" if femme else "MALE", voix(spec)), [kind, n], step.get("position"), kind + str(n), "voix")
                        continue
                    elif name.startswith("META_"):
                        continue
                    ajoute(t, name, [kind, n], step.get("position"), kind + str(n))
        # Une commande de sang de la scene et l'impact du geste qu'elle accompagne (0,1 a 0,3 s d'ecart ; 0,7 s dans zombie_kill,
        # commande au debut de zombie_getting_shot) : une seule fois, a l'instant du geste.
        touches = [e for e in out.get("effets", []) if e.get("geste")]
        if touches:
            out["effets"] = [e for e in out["effets"] if not e.get("sang") or e.get("geste") or "role" not in e or not any(g["role"] == e["role"] and -0.6 <= g["debut"] - e["debut"] <= 1.0 for g in touches)]
        for prop in out.get("accessoires", []):
            try:
                nodes = [x.lower() for x in acteurs.prop_nodes(prop["mesh"], self.entries)[4]]
            except (KeyError, ValueError, IndexError, struct.error, TypeError):
                continue
            numero = effets.weapon_number(prop["mesh"], self.entries)
            numero = numero if isinstance(numero, int) and numero >= 0 else 0
            for t, name, step in instants(prop.get("morceaux") or prop.get("pas", []), total):
                if isinstance(name, dict):
                    continue
                if name.startswith("GUN_HANDGUN_"):
                    name = "META_PROP_PISTOL"
                # Les pas d'un objet sont les animations de son porteur : leurs autres sons sont deja comptes avec l'acteur.
                if not name.startswith("META_PROP_"):
                    continue
                objet = name[10:]
                prefixe = objet.split("_")[0].lower()
                if not any(nd.startswith(prefixe) for nd in nodes):
                    continue
                ajoute(t, "%s_%d" % (objet, numero), ["objet", prop.get("objet")], step.get("position"), "objet" + str(prop.get("objet")))
        if ajoutes:
            sons += ajoutes(tirer)      # sons choisis dans le Scene Creator
        sons.sort(key=lambda s: s["t"])
        return sons

    def lighting(self):
        """Versions d'eclairage du decor et celle de la scene. Le .msh cite lm_<decor>_0 ; le jeu prend lm_<decor>_<lumiere>."""
        names = sorted({b["lightmap"] for b in msh.load(self.mesh, self.entries) if b.get("lightmap")})
        choice = int((self.scene or {}).get("lumiere", 4))
        swap, available = {}, set()
        for name in names:
            stem = name[:-6] if name.endswith("_0.dds") else None
            if not stem:
                continue
            for n in range(10):
                if f"{stem}_{n}.dds" in self.entries:
                    available.add(n)
            if f"{stem}_{choice}.dds" in self.entries:
                swap[name] = f"{stem}_{choice}.dds"
        # Carre de sable (SOLS_SABLE) : sa carte lf0_ suit la meme version.
        sable = (self.mesh or "").lower()[3:-4]
        if (self.mesh or "").lower() in SOLS_SABLE and f"lf{choice}{sable}.dds" in self.entries:
            swap[f"lf0{sable}.dds"] = f"lf{choice}{sable}.dds"
        return {"choix": choice, "versions": sorted(available), "remplace": swap}

    def weather(self):
        """Meteo de la scene (meteo.scene) : choix du menu, effets en grille et gouttieres, brouillard, pluie fine, eclairs."""
        try:
            return meteo.scene(self.mesh, (self.scene or {}).get("meteo"), self.entries, self.texts)
        except (KeyError, ValueError, IndexError, TypeError, OSError, struct.error, zlib.error):
            import traceback
            traceback.print_exc()
            return {"choix": "clear", "options": [], "effets": [], "brouillard": None, "pluie": None, "eclairs": False}

    def safe_lighting(self):
        try:
            return self.lighting()
        except (KeyError, ValueError, TypeError, OSError, struct.error, zlib.error):
            return {"choix": 4, "versions": [], "remplace": {}}

    def sol_sable(self, name):
        """Morceau de sol en sable d'un decor (SOLS_SABLE), pret pour la vue, ou None."""
        carte = f"lf0{name[3:-4]}.dds"
        if name not in SOLS_SABLE or carte not in self.entries or "land_sand00.dds" not in self.entries:
            return None
        try:
            b = lot_sable(self.bornes_lumiere(name), carte)
        except (KeyError, ValueError, TypeError, OSError, struct.error, zlib.error):
            return None
        return {**msh.light_fields(b), "noeud": None, "terrain": False, "materiau": b["material"], "toile": False, "fond_defile": False, "alpha": False,
                "positions": b["positions"].ravel().round(4).tolist(), "uvs": b["uvs"].ravel().round(4).tolist(), "indices": b["indices"].tolist(), "montre_si": 0, "cache_si": 0}

    def bornes_lumiere(self, mesh):
        """Rectangle [x0, y0, x1, y1] de la carte de lumiere d'un decor : points _fp_min / _fp_max de son .inf, sinon ses sommets."""
        lo = hi = None
        inf = mesh.lower()[:-4] + ".inf"
        if inf in self.entries:
            d = msh.read(inf, self.entries)
            for key in (b"_fp_min\0", b"_fp_max\0"):
                i = d.find(key)
                if i >= 12:
                    xy = list(struct.unpack_from("<2f", d, i - 12))
                    lo, hi = (xy, hi) if key.startswith(b"_fp_min") else (lo, xy)
        if lo is None or hi is None:
            pos = np.concatenate([b["positions"] for b in msh.load(mesh, self.entries)])
            lo, hi = (lo or pos.min(0)[:2].tolist()), (hi or pos.max(0)[:2].tolist())
        return [round(float(v), 4) for v in (*lo, *hi)]

    def actor_light(self):
        """Lumiere des acteurs et des objets (MoviesSE.exe FUN_00976f50) : texture LightMap\\lf<version>_<decor sans "set">.dds
        (version = lumiere de la scene, comme lm_), projetee de dessus (FUN_009dd8d0) : u = (x - x0) / (x1 - x0), v = (y - y0) /
        (y1 - y0), bornes = points _fp_min / _fp_max du .inf (bloc 2), sinon boite de tous les sommets du decor. Renvoie la
        texture en RGB (liste a plat) pour lire la couleur sous chaque acteur. None si le decor n'en a pas."""
        try:
            stem = self.mesh.lower()[:-4]
            rest = stem[3:] if stem.startswith("set") else stem[3:]
            choice = self.lighting()["choix"]
            name = next((n for n in (f"lf{choice}{rest}.dds", f"lf0{rest}.dds") if n in self.entries), None)
            if not name:
                return None
            img = acteurs.dds_image(name, self.entries).convert("RGB")
            return {"texture": name, "bornes": self.bornes_lumiere(self.mesh), "largeur": img.size[0], "hauteur": img.size[1],
                    "rgb": np.asarray(img, dtype=np.uint8).ravel().tolist()}
        except (KeyError, ValueError, TypeError, OSError, struct.error, zlib.error):
            return None

    def ambience(self):
        """Lumiere generale du decor pour les acteurs et objets : la couleur moyenne de ses textures d'eclairage."""
        try:
            swap = self.lighting()["remplace"]
            names = {swap.get(b["lightmap"], b["lightmap"]) for b in msh.load(self.mesh, self.entries) if b.get("lightmap")}
            means = [np.asarray(acteurs.dds_image(n, self.entries).convert("RGB").resize((8, 8)), dtype=np.float64).mean((0, 1)) for n in names if n in self.entries]
            return np.clip(np.mean(means, axis=0) / 255 * 1.5, 0.2, 0.95).round(3).tolist() if means else [0.65, 0.65, 0.65]
        except (KeyError, ValueError, TypeError, OSError, struct.error, zlib.error):
            return [0.65, 0.65, 0.65]

    def backdrop(self):
        """Fond de la scene : celui choisi, sinon celui du decor (catalogue)."""
        chosen = (self.scene or {}).get("fond")
        if chosen and chosen.lower() + ".dds" in self.entries:
            return chosen.lower() + ".dds"
        return self.default_backdrop()

    def default_backdrop(self):
        """Fond du decor (catalogue)."""
        for info in creer.CATALOGUE["decors"].values():
            if (info.get("mesh") or "").lower() == (self.mesh or "").lower():
                return ((info.get("fond") or "bd_sky") + ".dds").lower()
        return "bd_sky.dds"

    def overlays(self):
        """Filtres du montage (MoviesSE.exe FUN_0097a970) : "none", puis chaque fichier *_v00.dds du dossier
        Data/Textures/Overlays (les overlay_* des archives), nom du jeu ADDON1_OVERLAY_<NOM>."""
        if not hasattr(self, "_overlays"):
            out = []
            for n in sorted(k for k in self.entries if k.startswith("overlay_") and k.endswith("_v00.dds")):
                key = "OVERLAY_" + n[8:-8].upper()
                out.append({"valeur": n, "nom": machinima_textes.lookup(self.texts, key) or n[8:-8].replace("_", " ")})
            self._overlays = sorted(out, key=lambda o: o["nom"].lower())
        return self._overlays

    def overlay(self):
        """Filtre choisi pour la scene (fichier _v00.dds), ou None ("none" du jeu)."""
        chosen = ((self.scene or {}).get("filtre") or "").lower()
        return chosen if chosen in self.entries else None

    def overlay_frames(self, name):
        """Images du filtre (FUN_00974ee0 / FUN_009ad870) : <base>_v00.dds, _v01... tant qu'elles existent."""
        if not name:
            return []
        base, out = name[:-8], []
        while f"{base}_v{len(out):02d}.dds" in self.entries:
            out.append(f"{base}_v{len(out):02d}.dds")
        return out or [name]

    def backdrops(self):
        """Fonds proposes, avec leur nom du jeu (textes BD_*) et leur groupe : "fond" (peints), "aerien" (bd_pax_*_v00, vues
        du ciel), "projection" (bd_f_ : plusieurs plans dans un .msh, qui defilent), "calque" (sans nom dans le jeu : plans
        des vues du ciel et images seules des projections). Un fond ajoute par un mod reste avec les fonds peints."""
        if not hasattr(self, "_backdrops"):
            out = []
            for name in sorted(k[:-4] for k in self.entries if k.startswith("bd_") and k.endswith(".dds") and k not in ("bd_canvas.dds", "bd_thumb.dds")):
                rear = name.startswith("bd_f_") and name + ".msh" in self.entries
                known = machinima_textes.lookup(self.texts, name.upper())
                group = "projection" if rear else "aerien" if known and name.startswith("bd_pax_") else "fond" if known or os.path.isabs(self.entries[name + ".dds"][0]) else "calque"
                out.append({"valeur": name, "nom": known or name[5 if name.startswith("bd_f_") else 3:].replace("_", " ").capitalize(), "projection": rear, "groupe": group})
            order = ("fond", "aerien", "projection", "calque")
            self._backdrops = sorted(out, key=lambda b: (order.index(b["groupe"]), b["nom"].lower()))
        return self._backdrops

    def backdrop_thumbnail(self, name):
        """Miniature JPEG 320 x 128 d'un fond, tiree de sa texture. L'image entiere est resserree en largeur (1024 x 256 ->
        2,5 pour 1), comme les vignettes th_bd_* du jeu (128 x 64) ; une texture moins large est coupee en hauteur. Un
        calque transparent est pose sur du gris. None si ce n'est pas un fond."""
        if not name.startswith("bd_") or name + ".dds" not in self.entries:
            return None

        def draw():
            im = acteurs.dds_image(name + ".dds", self.entries)
            w, h = im.size
            if w < 2.5 * h:
                cut = round(w / 2.5)
                im = im.crop((0, (h - cut) // 2, w, (h - cut) // 2 + cut))
            im = im.resize((320, 128), Image.LANCZOS)
            base = Image.new("RGBA", im.size, (70, 75, 86, 255))
            out = io.BytesIO()
            Image.alpha_composite(base, im).convert("RGB").save(out, "JPEG", quality=88)
            return out.getvalue()
        try:
            return self.memoire(("miniature_fond", name), draw)
        except (KeyError, ValueError, OSError, struct.error, zlib.error):
            return None

    def slider_view(self, settings):
        """Curseurs de la scene avec les textes du jeu : nom (SLD_*) et nom de chaque cran (FLT_*), comme l'ecran du montage."""
        counts = flm.sliders(self.flm, self.entries)
        try:
            labels = flm.slider_labels(self.flm, self.entries, counts)
        except (KeyError, ValueError, IndexError, struct.error):
            labels = {}
        out = []
        for name, count in sorted(counts.items()):
            title = machinima_textes.lookup(self.texts, name)
            steps = [machinima_textes.lookup(self.texts, k) or k[4:].replace("_", " ").capitalize() for k in labels.get(name, [])]
            out.append({"nom": name, "crans": count, "valeur": settings.get(name, 0), "titre": title, "noms_crans": steps})
        # Type de sol de l'ecran bleu (MoviesSE.exe FUN_009757a0) : le curseur sld_blue_ground est dans la table de noms
        # des scenes 041_ mais ne commande aucun noeud ; ses crans sont les variantes blue_ground_vNN.dds.
        grounds = self.ground_count()
        if grounds and "sld_blue_ground" not in counts and "sld_blue_ground" in self.flm_names():
            title = machinima_textes.lookup(self.texts, "sld_blue_ground")
            steps = [machinima_textes.lookup(self.texts, f"blue_ground_v{i:02d}") or langues.t("vue.sol_n", n=i + 1) for i in range(grounds)]
            out.append({"nom": "sld_blue_ground", "crans": grounds, "valeur": settings.get("sld_blue_ground", 0), "titre": title, "noms_crans": steps})
        return out

    def flm_names(self):
        try:
            return flm.Scene(self.flm, self.entries).names if self.flm else []
        except (KeyError, ValueError, IndexError, struct.error, zlib.error):
            return []

    def ground_count(self):
        """Nombre de variantes du sol de l'ecran bleu (FUN_009ad870("blue_ground_v00.dds")) ; 0 s'il y en a moins de 2."""
        n = 0
        while f"blue_ground_v{n:02d}.dds" in self.entries:
            n += 1
        return n if n >= 2 else 0

    def ground(self):
        """Texture du sol de l'ecran bleu (FUN_00972630) : cran = valeur du curseur x nombre de variantes, tronque, borne
        au dernier ; elle remplace blue_ground_v00.dds sur le decor. None sans curseur."""
        n = self.ground_count()
        value = ((self.scene or {}).get("reglages") or {}).get("sld_blue_ground")
        if not n or value is None or "sld_blue_ground" not in self.flm_names():
            return None
        return f"blue_ground_v{max(0, min(n - 1, int(float(value) * n))):02d}.dds"

    def anime_objet(self, mesh, steps):
        """Vrai si une de ces animations fait bouger un morceau de l'objet (pistes *_ca_)."""
        try:
            nodes = set(acteurs.prop_nodes(mesh, self.entries)[4])
        except (KeyError, ValueError, IndexError, struct.error, TypeError):
            return False
        return any(st.get("animation") in self.entries and nodes & set(acteurs.anm_extras(msh.read(st["animation"], self.entries))) for st in steps)

    def prop_owners(self, order, settings):
        """Pour chaque accessoire (numero dans la scene), la place dans le deroulement (cast + roles libres) du role qui le porte."""
        try:
            roles = flm.prop_holders(self.flm, self.entries, settings) + [h for _, h in flm.fixed_props(self.flm, self.entries, settings)]
        except (KeyError, ValueError, IndexError, struct.error):
            return {}
        return {i: order.index(r) for i, r in enumerate(roles) if r is not None and r in order}

    def auto_list(self, scene):
        """Animation d'attente (aa_*) de chaque modele d'objet qui en a une (chiens, chevaux...), calculee une fois."""
        if not hasattr(self, "_auto"):
            meshes = {k[3:].rsplit("_v", 1)[0] + ".msh" for k in self.entries if k.startswith("aa_") and k.endswith("_v00.anm")}
            # Modeles des mods qui bougent (phase 5) : leur animation d'attente (celle du .glb, ou du jeu).
            meshes |= set(mods.ANIMES)
            self._auto = {m: a for m in meshes if m in self.entries for a in [acteurs.auto_animation(m, self.entries)] if a}
        return self._auto

    def follow(self, shots, roles, cast):
        """Plans qui suivent un acteur (flm.camera_track) : numero de l'acteur dans la vue, ou modele de l'objet suivi."""
        info = creer.CATALOGUE["scenes"].get(self.flm[:-4].lower(), {})
        chosen = (self.scene or {}).get("accessoires", {})
        meshes = self.scene_props()
        for shot in shots:
            follow = shot.get("suivi")
            if not follow:
                continue
            if "joueur" in follow:
                follow["acteur"] = next((i for i, r in enumerate(cast) if r < len(roles) and roles[r]["sous_scene"] == 0 and roles[r]["joueur"] == follow["joueur"]), None)
            elif follow["objet"] < len(meshes):
                follow["mesh"] = meshes[follow["objet"]]
                follow["accessoire"] = follow["objet"]

    def anime_ailleurs(self, mesh):
        """Vrai si une animation citee par la scene ou ses sous-scenes a une piste pour un noeud de ce modele."""
        cache = self.__dict__.setdefault("_anime_ailleurs", {})
        key = (self.flm, (mesh or "").lower())
        if key not in cache:
            found = False
            try:
                nodes = {n for n in acteurs.prop_nodes(mesh, self.entries)[4] if n}
                for name in [self.flm] + flm.sub_scenes(self.flm, self.entries):
                    for anim in acteurs.scene_animations(name, self.entries):
                        if nodes & set(acteurs.anm_extras(msh.read(anim, self.entries))):
                            found = True
                            break
                    if found:
                        break
            except (KeyError, ValueError, IndexError, struct.error, TypeError):
                found = False
            cache[key] = found
        return cache[key]

    def autre_reglage(self, mesh, settings):
        """Vrai si, avec un autre reglage d'un curseur de la scene (les autres inchanges), une animation jouee par un acteur
        de la simulation (flm.Scene) a une piste pour un noeud de ce modele."""
        cache = self.__dict__.setdefault("_autre_reglage", {})
        key = (self.flm, (mesh or "").lower(), json.dumps(settings or {}, sort_keys=True, default=str))
        if key in cache:
            return cache[key]
        found = False
        try:
            nodes = {n for n in acteurs.prop_nodes(mesh, self.entries)[4] if n}

            def used(values):
                scene = flm.Scene(self.flm, self.entries, values)
                scene.run()
                anims = {st.get("animation") for a in scene.actors for st in a["pas"]}
                return any(nodes & set(acteurs.anm_extras(msh.read(n, self.entries))) for n in anims if n and n in self.entries)
            # Seulement si l'usage depend du curseur : avec le reglage actuel, la simulation entiere (au-dela de la prise) ne
            # l'anime pas. Sinon (voiture de rom_back_seat, chaise de crystal_ball : animees avec tous les reglages, apres la
            # fin de la prise) l'objet garde sa place.
            sliders = flm.sliders(self.flm, self.entries)
            if sliders and not used(settings or {}):
                for slider, count in sliders.items():
                    current = (settings or {}).get(slider)
                    for i in range(count):
                        if current is not None and int(current * count) == i:
                            continue
                        if used({**(settings or {}), slider: (i + 0.5) / count}):
                            found = True
                            break
                    if found:
                        break
        except (KeyError, ValueError, IndexError, struct.error, TypeError):
            found = False
        cache[key] = found
        return found

    def moving_props(self):
        """Modeles des objets que les animations peuvent deplacer : comme le jeu, un objet n'est anime que s'il est accroche a
        un acteur ; pose sans porteur (place de repos, mot 17 a -1), il reste a sa place ("" : exclu de prop_tracks).
        Sans porteur ni place connue, la regle d'avant (premier acteur dont l'animation l'anime)."""
        meshes = self.scene_props()
        try:
            holders = flm.prop_holders(self.flm, self.entries) + [h for _, h in flm.fixed_props(self.flm, self.entries)]
            rests = self.rests()
        except (KeyError, ValueError, IndexError, struct.error):
            return meshes
        # Les animaux sont dessines a part (comme des acteurs).
        late = getattr(self, "late_carried", set())
        return ["" if (k < len(holders) and holders[k] is None and k not in late and k < len(rests) and rests[k]) or k in getattr(self, "animal_props", ()) else m for k, m in enumerate(meshes)]

    def rests(self):
        """Places de repos du .flm (flm.prop_rests), remplacees par celle de la commande "pos:" (flm, FUN_00a3c960) : la
        derniere donnee avant le debut de la prise, sinon la premiere."""
        rests = list(flm.prop_rests(self.flm, self.entries))
        for k, events in getattr(self, "placed", {}).items():
            before = [p for t, p in events if t <= 0]
            if k < len(rests) and events:
                rests[k] = before[-1] if before else events[0][1]
        return rests

    def regles_cartes(self, out):
        """Parties de cartes : tout objet p_card*, p_card_deck, p_card_fan*, p_coin anime par une animation cards_* (regle propre
        au logiciel, relevee le 2026-11-18 sur the_card_game contre l'export du jeu ; voir CARTE_SEULE).
        - Paquet, eventails, jetons, cartes : restent a leur derniere pose apres leurs pistes et entre deux pistes ("lache",
          "trous_figes" ; la vue les cachait, ou renvoyait les jetons dans les piles).
        - Carte distribuee (cards_deal_deal*) : elle attend sous le plateau pres du donneur (z 0,92-0,94) et en sort en 1-2
          images ; cachee jusqu'a la 1re image a plus de 5 cm de sa place de depart ("cache_avant" : apparait dans la main).
        - Tas ramasse : chaque eventail commence cards_hand_in a plat sur le tas de son joueur (the_card_game : exactement ;
          poker de figurants de brawl_break_up : a 2-20 cm). Chaque carte (distribuee : sa place d'arrivee ; posee : sa place
          de repos) va a l'eventail le plus proche (moins de 30 cm) et disparait quand il apparait, pas avant d'etre arrivee
          ("cache_apres").
        - Ramassage des jetons (cards_win_collect_stack : pistes coin_ca_, coin_ca_02...) : les jetons n'ont qu'un noeud
          coin_ca_ ; chacun prend la piste qui part le plus pres de la ou il a ete laisse (indice 1000 + objet,
          self.renommages ; the_card_game : a 1 mm, 4 mm et 1,4 cm), puis raccord (pas "raccord" : ecart garde tant qu'il est
          immobile, ramene a zero en 0,4 s)."""
        props = out["accessoires"]
        if not any(st.get("animation", "").startswith("cards_") for p in props for st in p.get("pas", [])):
            return
        def lieu(st):
            c, sn = math.cos(st["cap"]), math.sin(st["cap"])
            m = np.eye(4)
            m[:3, :3] = [[c, -sn, 0], [sn, c, 0], [0, 0, 1]]
            m[:3, 3] = st["position"]
            return m
        def points(p, st, ren=None):
            """Positions monde du noeud 0 a chaque image de la piste, et images de piste par seconde."""
            try:
                clip = acteurs.prop_frames(st["animation"], p["mesh"], self.entries, p.get("indice", 0) or 0, ren)
            except (KeyError, ValueError, IndexError, StopIteration, struct.error, zlib.error):
                return None, 30.0
            place = lieu(st)
            return [(place @ np.array(m[:16]).reshape(4, 4).T)[:3, 3] for m in clip["matrices"]], 30 * (clip.get("cadence") or 1)
        def kind(p):
            mesh = p["mesh"].lower()
            if CARTE_SEULE.search(mesh):
                return "carte"
            if CARTES_EVENTAIL.search(mesh):
                return "eventail"
            return {"p_card_deck.msh": "paquet", "p_coin.msh": "jeton"}.get(mesh)
        jeu = [p for p in props if kind(p) and any(st.get("animation", "").startswith("cards_") for st in p.get("pas", []))]
        for p in jeu:
            p["trous_figes"] = True
            p.setdefault("lache", p["pas"][-1]["fin"])
        # Cartes distribuees : apparition dans la main, place et instant d'arrivee.
        tas = []
        for p in jeu:
            deal = [st for st in p["pas"] if st.get("animation", "").startswith("cards_deal_deal")]
            if kind(p) != "carte" or not deal:
                continue
            pts, rate = points(p, p["pas"][0])
            if pts:
                moved = next((f for f, q in enumerate(pts) if np.linalg.norm(q - pts[0]) > 0.05), None)
                if moved:
                    p["cache_avant"] = round(p["pas"][0]["debut"] + moved / rate, 3)
            pts, rate = points(p, deal[-1])
            if pts:
                still = max((f for f, q in enumerate(pts) if np.linalg.norm(q - pts[-1]) > 0.003), default=-1)
                tas.append((p, pts[-1], deal[-1]["debut"] + (still + 1) / rate))
        for p in props:
            if kind(p) == "carte" and not p.get("pas") and p.get("repos"):
                tas.append((p, np.array(p["repos"][:3], dtype=float), None))
        # Eventails : debut de cards_hand_in, a plat sur un tas.
        mains = []
        for p in jeu:
            st = next((st for st in p["pas"] if st.get("animation", "").startswith("cards_hand_in")), None)
            if kind(p) == "eventail" and st:
                pts, _ = points(p, st)
                if pts:
                    mains.append((pts[0], st["debut"]))
        for p, at, arrive in tas:
            near = min(mains, key=lambda m: float(np.hypot(*(m[0][:2] - at[:2]))), default=None)
            if near is not None and np.hypot(*(near[0][:2] - at[:2])) < 0.3:
                p["cache_apres"] = round(max(near[1], arrive or 0), 3)
        # Ramassage des jetons : une piste par jeton, la plus proche de sa pose laissee.
        par_anim = {}
        for p in jeu:
            for n, st in enumerate(p["pas"]):
                if kind(p) == "jeton" and st.get("animation", "").startswith("cards_win_collect"):
                    if n:
                        pts, _ = points(p, p["pas"][n - 1])
                        before = pts[-1] if pts else None
                    else:
                        rest = p.get("place_repos") or p.get("repos")
                        before = np.array(rest[:3], dtype=float) if rest else None
                    if before is not None:
                        par_anim.setdefault(st["animation"], []).append((p, st, before))
        for anim, coins in par_anim.items():
            try:
                names = sorted(n for n in acteurs.anm_extras(msh.read(anim, self.entries)) if re.fullmatch(r"coin_ca_\d*", n))
            except (KeyError, ValueError, IndexError, struct.error):
                continue
            pairs = []
            for p, st, before in coins:
                for name in names:
                    pts, _ = points(p, st, None if name == "coin_ca_" else {"coin_ca_": name})
                    if pts:
                        pairs.append((float(np.linalg.norm(pts[0] - before)), p["objet"], name, p, st))
            used_p, used_n = set(), set()
            for _, k, name, p, st in sorted(pairs, key=lambda x: x[:3]):
                if k in used_p or name in used_n:
                    continue
                used_p.add(k)
                used_n.add(name)
                ren = None
                if name != "coin_ca_":
                    p["indice"] = 1000 + p["objet"]
                    ren = {"coin_ca_": name}
                    self.renommages[(anim, p["mesh"].lower(), p["indice"])] = ren
                pts, rate = points(p, st, ren)
                moved = next((f for f, q in enumerate(pts) if np.linalg.norm(q - pts[0]) > 0.003), None) if pts else None
                if moved:
                    start = round(st["debut"] + (moved - 1) / rate, 3)
                    st["raccord"] = [start, round(start + 0.4, 3)]

    def repos_recale(self, p, rest):
        """REPOS_RECALES : place de repos [x, y, z, cap, roulis, tangage] deplacee sur la pose monde du noeud 0 de l'objet a
        la 1re image de son 1er pas (noeud du pas : position et cap ; piste : acteurs.prop_frames). Roulis et tangage gardes."""
        st = p["pas"][0]
        try:
            clip = acteurs.prop_frames(st["animation"], p["mesh"], self.entries, p.get("indice", 0) or 0)
        except (KeyError, ValueError, IndexError, StopIteration, struct.error):
            return rest
        key = np.array(clip["matrices"][0][:16]).reshape(4, 4).T
        c, s = math.cos(st["cap"]), math.sin(st["cap"])
        node = np.eye(4)
        node[:3, :3] = [[c, -s, 0], [s, c, 0], [0, 0, 1]]
        node[:3, 3] = st["position"]
        world = node @ key
        turn = math.atan2(world[1, 0], world[0, 0])
        return [round(float(v), 4) for v in world[:3, 3]] + [round(turn, 4)] + list(rest[4:6])

    def prop_pieces(self, p):
        """Champs d'un accessoire tires de ses noeuds : noeud_place, morceaux_fixes, noms_noeuds."""
        # Morceaux tenus immobiles par le logiciel (vue3d.html, fixParts) : voir FIXED_PARTS.
        try:
            lus = acteurs.prop_nodes(p["mesh"], self.entries)
            names, placed = lus[4], acteurs.placed_node(p["mesh"], self.entries, lus)
        except (KeyError, ValueError, IndexError, struct.error, TypeError):
            names, placed = [], None
        # Noeud qui porte la place de l'objet (MoviesSE.exe FUN_009deb10 : bit 0x02 de l'octet 2 du mot avant la matrice du
        # noeud -> noeud +0x28 bit 4 ; FUN_00a46cf0 : quand ce noeud suit une piste, sa pose monde devient la place de
        # l'objet, appel virtuel +0x24). Seulement la carrosserie des vehicules (carbody_ca_, vanbody_ca_) : apres ses pistes
        # la voiture reste ou elle s'est garee ; un pistolet (sans ce bit) retourne a sa place propre.
        if placed is not None:
            p["noeud_place"] = placed
            # Phares avant (phares.py) : la vue y accroche deux projecteurs.
            feux = phares.phares(p["mesh"], self.entries)
            if feux:
                p["phares"] = feux
        fixed = [i for i, name in enumerate(names[:30]) if name in FIXED_PARTS]
        if fixed:
            p["morceaux_fixes"] = fixed
        # Noms des noeuds _ca_ (vue3d.html reperePiste : une piste n'est "etrangere" que si un autre objet de la scene
        # a un noeud du meme nom, deux pistolets pistol_ca_ par exemple).
        p["noms_noeuds"] = [name.lower() for name in names if name.lower().endswith("_ca_")]

    def prop_rests(self, props):
        """Objets qu'aucune animation ne deplace : poses a leur place de repos du .flm (flm.prop_rests), comme dans le jeu."""
        try:
            rests = self.rests()
        except (KeyError, ValueError, IndexError, struct.error):
            return props
        meshes = self.scene_props()
        # Place de repos aussi pour les objets animes : leurs morceaux sans piste y restent tant qu'aucune animation ne les a
        # bouges (combine du telephone mural decroche, socle au mur).
        recales = REPOS_RECALES.get((self.decor_id(), (self.scene or {}).get("scene")), [])
        for p in props:
            if p["objet"] < len(rests) and rests[p["objet"]]:
                p["place_repos"] = rests[p["objet"]]
                if p["objet"] in recales and p.get("pas"):
                    p["place_repos"] = self.repos_recale(p, rests[p["objet"]])
            self.prop_pieces(p)
        moved ={p["objet"] for p in props} | getattr(self, "animal_props", set())
        for k, rest in enumerate(rests):
            if rest and k < len(meshes) and meshes[k] and k not in moved and meshes[k] in self.entries:
                props.append({"mesh": meshes[k], "objet": k, "pas": [], "autres": [], "repos": rest})
        return props

    def prop_masks(self, props, set_steps, absent=()):
        """Masque de chaque accessoire (prophide_N de la scene) : l'objet de type 4 numero k est l'accessoire k du catalogue."""
        info = creer.CATALOGUE["scenes"].get(self.flm[:-4].lower(), {})
        chosen = (self.scene or {}).get("accessoires", {})
        meshes = []
        for i, meta in enumerate(info.get("accessoires", [])):
            options = creer.CATALOGUE["accessoires"].get(meta.lower(), [])
            meshes.append((chosen.get(str(i)) or (options[0] if options else "")).lower())
        try:
            indices = dict(enumerate(flm.prop_indices(self.flm, self.entries)))
        except (KeyError, ValueError, IndexError, struct.error):
            indices = {}
        for prop in props:
            prop["masque"] = [m for m in set_steps if "objet" in m and m["objet"] == prop["objet"]]
            # Variante "<modele>|sans_..." (creer.VARIANTES_ACCESSOIRES) : son morceau a choix est cache toute la scene.
            if "|" in (chosen.get(str(prop["objet"])) or ""):
                prop["masque"] += [{"debut": -1000.0, "cacher": bit, "etat": True, "objet": prop["objet"]}
                                   for (mesh, _), bit in acteurs.MORCEAUX_A_CHOIX.items() if mesh == prop["mesh"].lower()]
            # Numero de l'objet (setpropindexN) : il choisit sa piste parmi celles du meme nom (2e bouteille du jongleur).
            if indices.get(prop["objet"]):
                prop["indice"] = indices[prop["objet"]]
        return [p for p in props if p["objet"] not in absent]

    def scene_props(self):
        """Modele choisi pour chaque accessoire de la scene, dans l'ordre (un verre par buveur : autant d'objets) ; a defaut,
        le premier possible."""
        info = creer.CATALOGUE["scenes"].get(self.flm[:-4].lower(), {})
        chosen = (self.scene or {}).get("accessoires", {})
        out = []
        for i, meta in enumerate(info.get("accessoires", [])):
            options = creer.prop_options(meta, self.decor_id())
            mesh = (chosen.get(str(i)) or (options[0] if options else "")).lower().partition("|")[0]
            # « Vide » : pas d'objet (place gardee pour la numerotation des accessoires).
            out.append("" if mesh == "blank.msh" else mesh)
        # Puis les objets fixes du .flm (diligence, renes...), toujours leur modele : numerotes apres les accessoires.
        try:
            out += [m for m, _ in flm.fixed_props(self.flm, self.entries)]
        except (KeyError, ValueError, IndexError, struct.error):
            pass
        return out

    def sheet_index(self, spec):
        """Rang de la fiche modele d'un acteur de la scene, (FICHES) : son role du film,
        sinon sa place parmi les acteurs de la scene."""
        everyone = (self.scene or {}).get("acteurs", [])
        return spec.get("film", next((k for k, a in enumerate(everyone) if a is spec), 0))

    # (age en annees, poids, poitrine) des deux fiches du film du jeu qui servait de modele (+4, +0xC et +0x10 de la fiche) : homme, femme.
    FICHES = ((24.31592559814453, 83.50918579101562, 0.1698358654975891), (23.323801040649414, 66.45996856689453, 0.347222238779068))

    def age(self, role, head=None):
        """(age en annees, poids, poitrine) d'un acteur (lus par le jeu dans sa fiche, MoviesSE.exe FUN_0074dd80) : FICHES, a tour
        de role ; une star du StarMaker a les siens (stars.fiche)."""
        sheet = self.FICHES[role % len(self.FICHES)]
        own = stars.fiche(head) if stars.est_star(head) else None
        if own:
            # Poitrine : celle de la star (info.sm +0x10), comme son import dans le jeu.
            return own[0], own[1], own[2] if len(own) > 2 else sheet[2]
        return sheet

    def store(self, body):
        # Un ancien onglet ouvert sur une autre scene ne doit pas ecraser celle-ci.
        if self.scene is None or body.get("jeton", self.token) != self.token:
            return
        self.version += 1
        # Scene Creator : l'etat d'avant est garde pour Annuler (createur.Createur.retenir).
        if self.__dict__.get("avant_store"):
            self.avant_store(next((k for k in body if k != "jeton"), ""))
        if "reglages" in body:
            self.scene["reglages"] = body["reglages"]
            return
        if "pantins" in body:
            self.scene["pantins"] = bool(body["pantins"])
            return
        if "lumiere" in body:
            self.scene["lumiere"] = int(body["lumiere"])
            return
        if "meteo" in body:
            self.scene["meteo"] = body["meteo"]
            return
        if "fond" in body:
            self.scene["fond"] = body["fond"]
            return
        if "filtre" in body:
            self.scene["filtre"] = body["filtre"] or None
            return
        if "etalonnage" in body:
            # Etalonnage de l'image (vue3d.html etalFinal, propre au logiciel) : exposition auto, luminosite, contraste,
            # saturation.
            self.scene["etalonnage"] = body["etalonnage"] or None
            return
        if "eclairage" in body:
            # Eclairage de la scene (vue3d.html lumiereScene, propre au logiciel) : lumiere du decor, principale, appoint,
            # ambiante ; absent = l'eclairage du jeu.
            self.scene["eclairage"] = body["eclairage"] or None
            return
        if "montage" in body:
            # Montage de la scene (export video sans le jeu) : entree et sortie dans la prise (s), transition vers la
            # scene suivante ("coupe", "noir", "enchaine") et sa duree (s).
            self.scene["montage"] = body["montage"]
            return
        self.scene["objets"] = body.get("objets", [])
        if body.get("camera"):
            self.scene["camera"] = body["camera"]
        else:
            self.scene.pop("camera", None)

    def prop_list(self):
        if self.props is None:
            self.props = [{"nom": f"{libelles.prop(m, self.texts)}  ({m[:-4]})", "mesh": m} for m in sorted(k for k in self.entries if re.fullmatch(r"p_.*\.msh", k))]
        return self.props

    def geometry(self, name):
        """Modele (parts en JSON) ; garde en memoire, et sur le disque (memoire_disque) sauf les tetes de stars (ud_,
        modifiables dans le StarMaker) et les visages d'expression (une centaine par prise). Un decor a ses noeuds en plus
        (portes, defilement, sol de sable), qu'il soit ouvert ou non : voir est_decor."""
        if name in self.meshes:
            return self.meshes[name]
        disque = "ud_" not in name and not re.search(r"\|\d+:[\d.]+(\+\d+:[\d.]+)*$", name)
        cle = (name, self.est_decor(name) or self._decor_mod_de(name) is not None)
        if disque:
            data = memoire_disque.lire("modele", cle)
            if data is not None:
                self.meshes[name] = data
                return data
        data = self._geometry(name)
        if disque and data is not None:
            memoire_disque.ecrire("modele", cle, data)
        return data

    @staticmethod
    def est_decor(name):
        """Le modele est-il celui d'un decor du jeu ? D'apres son nom seul, jamais d'apres la scene ouverte : le banc de montage et
        l'export d'un film chargent les decors de toutes ses scenes (2026-12-31 : les autres decors y perdaient leurs portes,
        le defilement du fond, le sol de sable, et montraient les taches de terre)."""
        global _DECORS
        if _DECORS is None:
            _DECORS = frozenset(d["mesh"].lower() for d in creer.CATALOGUE["decors"].values())
        return name in _DECORS

    def _decor_mod_de(self, cle):
        """Nouveau decor d'un mod d'apres le nom de son modele (mods.decors_ajoutes), scene ouverte ou non ; sinon None."""
        if self._decors_mods is None:
            self._decors_mods = {d["mesh"]: d for d in mods.decors_ajoutes(self.entries)}
        d = self._decors_mods.get(cle)
        return d if d and creer.CATALOGUE["decors"].get(d["base"], {}).get("mesh") and mods.modele_de(cle, self.entries) else None

    def decor_mod(self):
        """Nouveau decor d'un mod (phase 3 du modding) de la scene ouverte : {mesh, base, place, sol...} de mods.decors_ajoutes,
        si la scene le demande (champ "decor_mod") et qu'il est pose sur le decor du jeu ouvert ; sinon None. Le jeu, lui, recoit
        le decor de base (creer.py ne connait que "decor")."""
        cle = ((self.scene or {}).get("decor_mod") or "").lower()
        if not cle:
            return None
        d = self._decor_mod_de(cle)
        return d if d and creer.CATALOGUE["decors"][d["base"]]["mesh"].lower() == (self.mesh or "").lower() else None

    def sol_mesh(self):
        """Nom du sol de marche des acteurs : decor du jeu, ou decor de mod (son objet "sol", sinon sol plat ; "sol": "base" dans
        le mod.json garde celui du decor du jeu)."""
        d = self.decor_mod()
        if not d or d["sol"] == "base":
            return self.mesh
        cle = d["mesh"] + "|sol"
        if cle not in acteurs.SOLS_MODS:
            chemin = mods.modele_de(d["mesh"], self.entries)
            try:
                acteurs.SOLS_MODS[cle] = (gltf_import.sol(chemin, d["place"]), gltf_import.plats(chemin, d["place"]))
            except Exception as e:
                print("sol du decor de mod illisible :", chemin, e, file=sys.stderr)
                acteurs.SOLS_MODS[cle] = (None, np.zeros((0, 3, 3)))
        return cle

    def _modele_mod(self, name):
        """Modele 3D d'un mod (gltf_import, phase 3 du modding) a la place du .msh du jeu de meme nom, ou nouvel objet :
        objet pose (nom seul), objet de scene ("|objet", un noeud par morceau) ou decor ouvert (noeuds du decor). Les morceaux
        du modele du jeu servent de reference (reglages des materiaux, noeuds, masques). None : pas de modele de mod (ou un
        modele a squelette, lu plus tard), le .msh du jeu sert."""
        base, _, suite = name.partition("|")
        if suite not in ("", "objet", "apercu") or getattr(_SANS_MODELE_MOD, "actif", False):
            return None
        # Modele porte par les acteurs (phase 4 : corps, coupe, piece) : lu comme un .msh du jeu (msh.VIRTUELS).
        if base in msh.VIRTUELS and suite != "apercu":
            return None
        chemin = mods.modele_de(base, self.entries)
        if not chemin:
            return None
        # Nouveau decor de mod : pose sur le decor du jeu, dont les morceaux servent de reference.
        neuf = self._decor_mod_de(base) if suite == "" else None
        decor = self.est_decor(base) or neuf is not None
        mode = "decor" if decor else "objet" if suite == "objet" else "plat"
        reference, noeuds, jeu_nom = None, None, creer.CATALOGUE["decors"][neuf["base"]]["mesh"].lower() if neuf else base
        # Vignette d'un nouveau decor ("|apercu") ou decor ouvert : l'objet sol n'est jamais dessine.
        sans_sol = suite == "apercu" or neuf is not None
        if jeu_nom.endswith(".msh") and jeu_nom in self.entries:
            # Le decor du jeu calcule ici comme reference ne doit pas rester en memoire sous son nom (il peut etre remplace
            # par un autre mod : set_bar.glb).
            garde = jeu_nom in self.meshes
            _SANS_MODELE_MOD.actif = True
            try:
                ref = self._geometry(jeu_nom if neuf else name)
                noeuds = acteurs.set_nodes(jeu_nom, self.entries)[3] if decor else acteurs.prop_nodes(jeu_nom, self.entries)[4]
            except (KeyError, ValueError, IndexError, struct.error):
                ref = ref if "ref" in locals() else None
            finally:
                _SANS_MODELE_MOD.actif = False
                if neuf and not garde:
                    self.meshes.pop(jeu_nom, None)
            reference = json.loads(ref) if ref else None
        try:
            parts = gltf_import.parties(chemin, mods._base(self.entries), reference, mode, noeuds, neuf["place"] if neuf else None, sans_sol)
        except Exception as e:
            print("modele du mod illisible :", chemin, e, file=sys.stderr)
            return None
        if not parts:
            return None
        sable = self.sol_sable(name) if neuf is None else None
        self.meshes[name] = json.dumps([sable, *parts] if sable else parts).encode()
        return self.meshes[name]

    def _geometry(self, name):
        importe = self._modele_mod(name) if "~" not in name else None
        if importe is not None:
            return importe
        if "~" in name:
            # Modele deforme selon le poids et la poitrine (acteurs.morph_suffix) : corps et pieces marquees.
            key, _, shape = name.partition("~")
            if name not in self.meshes:
                if key.split("|")[0].endswith(".cos"):
                    if key.split("|")[0] not in self.entries:
                        return None
                    body = acteurs.costume_mesh(key.split("|")[0], self.entries)
                    parts = acteurs.body_parts(body, self.entries, "~" + shape)
                    head = key.split("|")[1] if len(key.split("|")) > 1 and not acteurs.own_head_costume(key.split("|")[0], self.entries) else ""
                    if head in self.entries:
                        acteurs.weld_collar(parts, head, body, self.entries, 60 + 40 * float(shape.split(":")[0]))
                    # Normales du cou du corps fondues vers celles de la tete (choix de la vue, acteurs.neck_normals).
                    if head and acteurs.is_head(head):
                        acteurs.neck_normals(parts, head, key.split("|")[0], self.entries, 60 + 40 * float(shape.split(":")[0]))
                        # Jupe du col sous la tete : bouche les fentes cou / corps vues d'en haut (acteurs.collar_skirt).
                        acteurs.collar_skirt(parts, head, self.entries, 60 + 40 * float(shape.split(":")[0]))
                    # Texture composee sur la seule texture "cos_*" qui la recoit dans le jeu (acteurs.body_textures).
                    acteurs.body_textures(parts, key, self.entries)
                else:
                    base = self.geometry(key)
                    if base is None:
                        return None
                    parts = json.loads(base)
                    fat, enh = (float(v) for v in shape.split(":"))
                    acteurs.morph_parts(parts, key.split("|")[0], fat, enh, self.entries)
                self.meshes[name] = json.dumps(parts).encode()
            return self.meshes[name]
        if name.split("|")[0] not in self.entries or not (name.split("|")[0].endswith((".msh", ".hd", ".cos")) or acteurs.is_head(name.split("|")[0]) or name.split("|")[0] in msh.VIRTUELS):
            return None
        if name not in self.meshes:
            try:
                if name.endswith("|objet"):
                    parts = acteurs.prop_parts(name.split("|")[0], self.entries)
                elif name.endswith("|anime"):
                    parts = acteurs.prop_parts(name.split("|")[0], self.entries, skinned=True)
                elif "|sans_" in name:
                    # Variante d'un accessoire (creer.VARIANTES_ACCESSOIRES), pour sa vignette : le modele sans son morceau a choix.
                    bits = {bit for (mesh, _), bit in acteurs.MORCEAUX_A_CHOIX.items() if mesh == name.split("|")[0]}
                    parts = [p for p in acteurs.prop_parts(name.split("|")[0], self.entries) if p["cache_si"] not in bits]
                # D'apres le premier element du nom : celui du corps (costume|tete|...) et de la coiffure
                # (coiffure|couleur|tete|age) contiennent aussi ".hd|".
                elif name.split("|")[0].endswith(".cos"):
                    body = acteurs.costume_mesh(name.split("|")[0], self.entries)
                    parts = acteurs.body_parts(body, self.entries)
                    # Le col du corps est ajuste au bord du cou de la tete de l'acteur (acteurs.weld_collar).
                    # Sauf si cette tete est cachee par celle du costume (own_head_costume).
                    head = name.split("|")[1] if len(name.split("|")) > 1 and not acteurs.own_head_costume(name.split("|")[0], self.entries) else ""
                    if head in self.entries:
                        acteurs.weld_collar(parts, head, body, self.entries)
                    if head and acteurs.is_head(head):
                        acteurs.neck_normals(parts, head, name.split("|")[0], self.entries)
                        acteurs.collar_skirt(parts, head, self.entries)
                    acteurs.body_textures(parts, name, self.entries)
                elif acteurs.is_head(name.split("|")[0]):
                    parts = acteurs.head_parts(name, self.entries)
                elif name.endswith("|peau"):
                    # Lots a peau du decor (rideau de douche de set_bathroom), animes par son squelette (acteurs.set_skin_tracks).
                    parts = acteurs.set_skin_parts(name.split("|")[0], self.entries)
                elif "|" in name and not name.endswith("|noeuds"):
                    parts = acteurs.hair_parts(name, self.entries)
                else:
                    # "<decor>|noeuds" : le decor du jeu avec ses noeuds sans etre ouvert (export .glb : ses portes restent a part).
                    complet, name = name, name.partition("|")[0]
                    ouvert = self.est_decor(name)
                    # Un decor garde le numero de noeud de chaque lot : ses portes s'animent (acteurs.set_tracks).
                    if ouvert:
                        batches, index, _, _ = acteurs.set_nodes(name, self.entries)
                    else:
                        batches = msh.load(name, self.entries)
                        index = [None] * len(batches)
                    # Lots caches ou montres selon le masque du decor (commandes hide_N des scenes, msh.hide_fields).
                    # Numero de noeud brut de chaque lot (acteurs.prop_nodes, avant le rattachement des vitres) : deux noeuds voisins
                    # de meme matrice gardent chacun leur masque (petit portique _hideon_1 de l'ecran bleu).
                    masks = msh.hide_fields(msh.read(name, self.entries), batches, acteurs.prop_nodes(name, self.entries)[2] if ouvert else None)
                    # Exception ECRITE DANS LE JEU (MoviesSE.exe FUN_009e0dae, apres le chargement d'un modele) : si le modele se
                    # nomme exactement "set_municipal", chaque noeud "door_sa_" recoit +0x26 (cache_si) = 4. hide_4 de
                    # 009_door_explode cache ainsi les portes du decor quand celles de l'objet p_doors_municipal s'envolent
                    # (2026-11-17 ; avant, elles restaient dans l'encadrement, vide dans le jeu). Le fichier n'a aucun masque.
                    if name == "set_municipal.msh" and index and index[0] is not None:
                        node_names = acteurs.set_nodes(name, self.entries)[3]
                        masks = [(m[0], 4) if index[i] is not None and index[i] < len(node_names) and node_names[index[i]] == "door_sa_" else m for i, m in enumerate(masks)]
                    # Les lots a peau d'un decor a squelette sont dans le modele "<decor>|peau".
                    skin = ouvert and complet == name and bool(acteurs.set_skeleton(name, self.entries))
                    # Lots qui suivent le defilement du fond de la scene (MoviesSE.exe FUN_009deb10 : bit 0x20000 pour la 1re texture
                    # du modele dont le nom commence par bd_ ; decalage applique par FUN_00a71490, seulement au decor).
                    scrolled = first_backdrop(msh.read(name, self.entries)) if ouvert else None
                    # Toile qui defile : 1re texture bd_ du modele ET lot sans le bit 0x800 de son type (FUN_009deb10 0x9e08ac :
                    # "test ah, 8") ; l'ecran face au conducteur de set_car (lot 5, type 0x970) reste fixe dans le jeu.
                    # Terre et sable du terrain du studio (lots en melange du noeud de sol, msh.land_batches, a texture de tache, dirt_patch) : le jeu les dessine,
                    # la vue les marque "terrain" pour les cacher (choix propre au logiciel, demande de l'utilisateur le 2026-11-17 :
                    # inutiles en machinima, ils servent a poser le decor dans la partie gestion). Les lots opaques du noeud (route,
                    # trottoir, sol du saloon) et les marquages au sol (grou_ph45b de set_citystreet) restent.
                    land = msh.land_batches(msh.read(name, self.entries), batches) if ouvert else set()
                    digits = msh.position_digits([b["positions"] for b in batches])
                    # Lots plats superposes a la meme hauteur (msh.coplanar_ranks) : rang pour departager leur profondeur (choix de la vue).
                    # Sol en sable du mode film (SOLS_SABLE), avant tout le reste comme dans le jeu ; pas dans la reference d'un mod.
                    sable = self.sol_sable(name) if ouvert and complet == name and not getattr(_SANS_MODELE_MOD, "actif", False) else None
                    ranks = msh.coplanar_ranks([lot_sable(self.bornes_lumiere(name), None), *batches])[1:] if sable else msh.coplanar_ranks(batches)
                    parts = [{**msh.light_fields(b), "noeud": node, "terrain": i in land and bool(b["rendu"].get("melange")) and dirt_patch(b["material"], self.entries), "materiau": b["material"], "toile": b["material"].startswith("bd_") and not name.startswith("bd_"), "fond_defile": b["material"] == scrolled and not b["kind"] & 0x800, "alpha": b["alpha"], "positions": b["positions"].ravel().round(digits).tolist(), "uvs": b["uvs"].ravel().round(4).tolist(),
                          "indices": b["indices"].tolist(), "montre_si": mask[0], "cache_si": mask[1], **({"rang_sol": ranks[i]} if ranks[i] else {})} for i, (b, node, mask) in enumerate(zip(batches, index, masks)) if not b["cache"] and not (skin and b["kind"] & 0x10000)]
                    if sable:
                        parts.insert(0, sable)
                    name = complet
            except (ValueError, TypeError, IndexError, KeyError, OSError, zlib.error, struct.error):
                parts = []
            data = json.dumps(parts).encode()
            # Tetes deformees (expressions, clignements : nom de .hd suivi d'une expression "e:p") : une centaine par acteur
            # et par prise, 142 Ko chacune. On n'en garde que les 300 dernieres ; les autres modeles restent tous en memoire.
            if acteurs.is_head(name.split("|")[0]) and re.search(r"\|\d+:[\d.]+(\+\d+:[\d.]+)*$", name):
                self.faces.append(name)
                if len(self.faces) > 300:
                    self.meshes.pop(self.faces.pop(0), None)
            self.meshes[name] = data
            return data
        return self.meshes[name]

    def sprite(self, name):
        """Sprite d'effet (.dds du jeu, compresse ou non) en PNG, agrandi aux puissances de 2 pour WebGL 1."""
        if name not in self.entries or not name.endswith(".dds"):
            return None
        try:
            image = Image.open(io.BytesIO(msh.read(name, self.entries))).convert("RGBA")
        except (OSError, ValueError, zlib.error):
            return None
        w, h = image.size
        pot = lambda n: 1 << max(0, (n - 1).bit_length())
        if (pot(w), pot(h)) != (w, h):
            image = image.resize((pot(w), pot(h)), Image.BILINEAR)
        out = io.BytesIO()
        image.save(out, "PNG")
        return out.getvalue()

    def effects(self, set_steps):
        """Effets lances par les commandes fx_ (flm set_steps) : nom, instant, position et angle (effets.command)."""
        out = []
        for m in set_steps:
            if "effet" not in m:
                continue
            blood = re.fullmatch(r"(blood_cloud|blood_splash) (-?\d+) (-?\d+) (\S+):(\d+)", m["effet"])
            if blood:
                # Sang (option de la vue, absent du jeu) : role touche = role de cette (sous-)scene a ce rang de joueur.
                kind, _, _, scene_name, rank = blood.groups()
                names = [self.flm] + flm.sub_scenes(self.flm, self.entries)
                sub = names.index(scene_name) if scene_name in names else -1
                roles = flm.role_list(self.flm, self.entries)
                role = next((r for r, info in enumerate(roles) if info["sous_scene"] == sub and info["joueur"] == int(rank)), None)
                if role is not None:
                    out.append({"debut": m["debut"], "sang": kind, "os": effets.OS_TOUCHE, "role": role})
                continue
            fire = re.match(r"fire v3\((-?\d+),(-?\d+),(-?\d+)\)(?:.*?scale:(-?\d+))?", m["effet"])
            if fire:
                # Feu anime du jeu (FUN_00a3e560 a 0xa3f664) : v3 en centimetres (FUN_00a3df70 x 0,001, puis x 10), scale x 0,1
                # (FUN_00a3dd60 x 0,001, puis x 100 ; 1 sans scale:) = demi-taille des sprites (FUN_00a45670).
                x, y, z, k = fire.groups()
                out.append({"debut": m["debut"], "feu": True, "position": [int(x) * 0.01, int(y) * 0.01, int(z) * 0.01],
                            "taille": int(k) * 0.1 if k else 1.0})
                continue
            parsed = effets.command(m["effet"])
            if parsed and parsed[2] is not None and effets.load(parsed[0], self.entries):
                # Sol sous l'effet a sa creation (FUN_00a7e1d0 -> FUN_0097f880) : les particules qui touchent le sol y rebondissent.
                try:
                    ground = msh.floor_at(acteurs.walk_floor(self.sol_mesh(), self.entries), parsed[2][0], parsed[2][1])
                except (KeyError, ValueError, IndexError, struct.error):
                    ground = 0.0
                fx = {"debut": m["debut"], "nom": parsed[0].lower(), "angle": parsed[1], "position": parsed[2], "sol": round(ground, 3)}
                # Effet accroche a un vehicule (flm : commande "vehicle", FUN_00a95ac0) : il suit la place de cet accessoire.
                # Repere de lancement = place de REPOS de l'objet dans le .flm (objet +0x100 -> +4, rempli par FUN_00a4ca10
                # avec FUN_00a3c9c0 : mots 9-14 de l'acteur, sans la commande "pos:"), pas sa place courante : car_jay_turn
                # lance la fumee a 2,4 s, la voiture a deja recule de 16 m, les points v3 sont aux roues de la voiture garee.
                if m.get("vehicule") is not None:
                    fx["vehicule"] = m["vehicule"]
                    try:
                        rests = flm.prop_rests(self.flm, self.entries)
                    except (KeyError, ValueError, IndexError, struct.error):
                        rests = []
                    fx["repos_vehicule"] = rests[m["vehicule"]] if m["vehicule"] < len(rests) else None
                frame = effets.normal_frame(m["effet"])
                if frame:
                    fx["matrice"] = frame
                # Trou d'impact (FUN_00a7dde0 / FUN_00a7dbe0) : effet dont le nom contient "squib" et qui a sa texture
                # FX\<nom>.dds ; carre pose sur la surface, demi-cote = nombre apres "squib" x 0,001 m (0,02 sans nombre),
                # centre releve de 5 mm le long de la normale (position - axe y x 0,005).
                hole = re.search(r"squib(\d*)", fx["nom"])
                if hole and fx["nom"] + ".dds" in self.entries:
                    size = int(hole.group(1)) * 0.001 if hole.group(1) and int(hole.group(1)) else 0.02
                    fx["trou"] = {"texture": fx["nom"] + ".dds", "taille": round(size, 4)}
                out.append(fx)
        return out

    def texture(self, name):
        if name == "water.raw.png":
            # Relief de l'eau (MoviesSE.exe FUN_0099b680) : Water.raw = hauteurs 256 x 256 (cote = racine de la taille), converties en
            # V8U8 : u = (gauche - droite) / 2, v = (dessus - dessous) / 2, bords raccordes. Ici + 128 dans le rouge et le vert.
            h = np.frombuffer(msh.read("water.raw", self.entries), np.uint8).astype(np.int32)
            side = int(round(len(h) ** 0.5))
            h = h[:side * side].reshape(side, side)
            du = np.trunc((np.roll(h, 1, axis=1) - np.roll(h, -1, axis=1)) / 2).astype(np.int32)
            dv = np.trunc((np.roll(h, 1, axis=0) - np.roll(h, -1, axis=0)) / 2).astype(np.int32)
            rgba = np.stack([du + 128, dv + 128, np.full_like(h, 128), np.full_like(h, 255)], axis=-1).clip(0, 255).astype(np.uint8)
            out = io.BytesIO()
            Image.fromarray(rgba, "RGBA").save(out, "PNG")
            return out.getvalue()
        # Yeux vieillis (acteurs.head_parts : eyesold.dds fondu selon l'age).
        if name.startswith("eyes.dds|old") and name.endswith(".png"):
            return acteurs.aged_eyes_png(name, self.entries)
        # Coupe grisonnante (acteurs.hair_parts, regle du jeu : _gy.dds a l'opacite de l'age).
        if "|gy" in name and name.endswith(".png") and name.split("|")[0] in self.entries:
            return acteurs.grey_png(name, self.entries)
        if name.endswith("a.dds.png") and name.count("|") == 1:
            colour, mask = name[:-4].split("|")
            return acteurs.masked_texture(colour, mask, self.entries)
        if name.split("|")[0].endswith(".cos") and name.endswith(".png"):
            costume, head, *rest = name[:-4].split("|")
            return acteurs.costume_texture(costume, head, self.entries, (rest[0] or None) if rest else None, rest[1] if len(rest) > 1 else "",
                                           rest[2] if len(rest) > 2 else "", rest[3] if len(rest) > 3 else "")
        if acteurs.is_head(name.split("|")[0]) and name.endswith(".png"):
            return acteurs.head_texture(name[:-4], self.entries)
        entry = self.entries.get(name)
        if not entry or not name.endswith(".dds"):
            return None
        pak, off, comp, _ = entry
        # Texture d'un mod (mods.py) : une image part en PNG (la vue la decode elle-meme, bien plus vite qu'un DDS non
        # compresse) ; un .dds du mod part tel quel.
        if os.path.isabs(pak):
            try:
                data = mods.png(pak) if mods.est_image(pak) else mods.contenu(pak)
            except Exception:
                return None
            return data if data[:4] in (b"DDS ", b"\x89PNG") else None
        with open(os.path.join(libelles.PAK, pak), "rb") as f:
            f.seek(off)
            raw = f.read(comp)
        try:
            data = msh.inflate(raw)
        except zlib.error:
            return None
        return data if data[:4] == b"DDS " else None
