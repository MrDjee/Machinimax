"""Rejoue une scene .flm comme le jeu : automate image par image, lu dans MoviesSE.exe (FUN_00977c80, FUN_00a44320).

Le jeu avance par images de 0,1 s et remet sa graine a 0 a chaque lecture : a variables egales, une scene se deroule
toujours pareil. Les tirages suivent donc FUN_00972130, dans le meme ordre que le jeu.
Noeud : mots 0 type, 1 taille, 2 numero, 3 drapeau, 4-7 x y z cap, 8 emplacements et drapeaux, 9 et 10 nombres de
declencheurs d'entree et de sortie, 11 duree (-1 : boucle), 12 delai, 13 masque. Puis les donnees du type, puis pour chaque
emplacement {noeud suivant, emplacement, fondu}, puis les declencheurs.
  type 0 : passage.  1 : animation (mot 15).  2 : trajet (4 points aux mots 15-26, longueur 27, animation 28).
  3 : decision.  4 : ecrit une variable.  5, 6, 8 : acteurs et objets (noeud de depart au mot 5).  7 : camera.
"""
import collections, copy, json, math, os, re, struct, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memoire_disque
import msh
import anm

ACTORS = (5, 6, 8)
TICK = 0.1
LIMIT = 6000  # Comme FUN_00977590 : le jeu renonce a 6000 images.


def strings(d):
    a, _, c, _ = struct.unpack_from("<4I", d)
    return [s.decode("latin1") for s in d[a:a + c].split(b"\0")]


def records(d):
    """Blocs de la scene : le seul point du fichier d'ou ils s'enchainent jusqu'a la fin exacte."""
    for start in range(struct.unpack_from("<I", d)[0] & ~3, len(d) - 60, 4):
        out, q = [], start
        while q + 8 <= len(d):
            kind, size = struct.unpack_from("<II", d, q)
            if kind > 9 or size < 60 or size % 4 or q + size > len(d):
                break
            out.append((kind, size, q))
            q += size
        if q == len(d) and out:
            return out
    return []


def nodes(d):
    """Noeuds par numero : {numero: (type, taille, drapeau, adresse)}."""
    found = {}
    for kind, size, q in records(d):
        ident, flag = struct.unpack_from("<II", d, q + 8)
        found.setdefault(ident, (kind, size, flag, q))
    return found


class Sequence:
    """Une animation seule ou une sequence .seq (FUN_00aa9160) : probabilites cumulees et normalisees."""

    def __init__(self, name, entries):
        self.kind, self.clips, self.chances, self.extras, self.extra_chances = 0, [name], [1.0], [], []
        if name.endswith(".seq"):
            d = msh.read(name, entries)
            version, self.kind, count, extras, third = struct.unpack_from("<5I", d)
            # En-tete de 5 mots en version 2 (82 fichiers), 6 en version 3 (221) : lire toujours 6 mots tronquait le premier
            # nom des versions 2 (din_talk_a.anm de 1_diner_talk.seq lu "talk_a.anm", introuvable).
            q, texts = (20 if version <= 2 else 24), []
            for _ in range(count + extras + third):
                end = d.index(b"\0", q)
                texts.append(d[q:end].decode("latin1").lower())
                q = end + 1
            if version > 1 and q % 4:
                q += 4 - q % 4
            # soundman.seq et camera_man.seq finissent 2 octets avant leur derniere probabilite : completee par des zeros.
            if q + (count + extras) * 4 > len(d):
                d = d + bytes(q + (count + extras) * 4 - len(d))
            self.clips, self.extras = texts[:count], texts[count:count + extras]
            self.chances = self.cumulate(struct.unpack_from(f"<{count}f", d, q))
            self.extra_chances = self.cumulate(struct.unpack_from(f"<{extras}f", d, q + count * 4))

    @staticmethod
    def cumulate(values):
        total, out = sum(values) or 1.0, []
        for v in values:
            out.append((out[-1] if out else 0.0) + v / total)
        return out


class Node:
    def __init__(self, d, kind, size, q, names, entries):
        self.kind, self.q = kind, q
        words = self.words = struct.unpack_from(f"<{size // 4}I", d, q)
        self.floats = struct.unpack_from(f"<{size // 4}f", d, q)
        self.ident, self.flag = words[2], words[3]
        self.slots, flags = words[8] & 255, words[8] >> 8 & 255
        self.exit_on_duration = bool(flags & 4)
        self.triggers_in, self.triggers_out = words[9] & 255, words[10] & 255
        self.duration = struct.unpack_from("<i", d, q + 44)[0]
        self.delay, self.mask = words[12], words[13]
        at = size // 4 - self.triggers_in - self.triggers_out
        self.in_list, self.out_list = words[at:at + self.triggers_in], words[at + self.triggers_in:]
        self.table = [(words[at - (self.slots - i) * 3], words[at - (self.slots - i) * 3 + 1]) for i in range(self.slots)]
        # 3e champ de chaque lien : duree du fondu (ms) lance quand l'acteur part par ce lien (FUN_00a44xxx a 0xa443ea :
        # [lien + 8] -> FUN_00a3bfe0 -> FUN_00a017f0 ; 0 = pas de fondu). En scene, le fondu automatique de 200 ms de
        # FUN_00a019d0 est saute (objet de la scene : +0xd0 = la scene, bit 0x8000 de +0xc).
        self.blends = [words[at - (self.slots - i) * 3 + 2] for i in range(self.slots)]
        self.occupants = [None] * self.slots
        self.state, self.frame, self.elapsed, self.queued, self.leave = 0, 0, 0, False, False
        self.sequence, self.clip, self.index, self.repeats, self.done, self.speed, self.length = None, None, 0, 0, 0.0, 0.0, 0.0
        if kind == 3:
            self.variable = struct.unpack_from("<i", d, q + 60)[0]
            self.count = words[16] & 255
            self.compare = words[17:19] if words[16] >> 8 & 1 else None
            width = self.slots * 12 + 4
            rows = size - width * self.count
            self.rows = [[struct.unpack_from("<III", d, q + rows + r * (width - 4) + i * 12) for i in range(self.slots)] for r in range(self.count)]
            self.chances = struct.unpack_from(f"<{self.count}f", d, q + size - self.count * 4)
        elif kind == 7:
            # Camera (FUN_00a25460) : apres ses 10 flottants, drapeaux dont le debut et la fin de la prise visible.
            flags = words[25]
            self.take_start, self.take_end = bool(flags & 1), bool(flags >> 8 & 1)
        elif kind == 4:
            self.setting = struct.unpack_from("<HHf", d, q + 0x58)
        elif kind in (1, 2):
            index = words[15] if kind == 1 else words[28]
            name = names[index].lower() if 0 <= index < len(names) else ""
            if name in entries and name.endswith((".anm", ".seq")):
                self.sequence = Sequence(name, entries)
            if kind == 2:
                self.length = self.floats[27]
                if name.endswith(".anm") and name in entries:
                    pace = anim_pace(name, entries)
                    if pace > 0:
                        # Comme le jeu (0xa427b0) : le trajet dure un nombre entier d'images, arrondi(longueur / v x 10).
                        self.speed = self.length / (max(int(self.length / pace * 10 + 0.5), 1) * TICK)


TICKS = {}
MOVES = {}


OFFSETS = {}


def offset(name, slot, entries):
    """Place d'un emplacement par rapport au premier dans une animation a plusieurs acteurs : [x, y, z, rotation]."""
    key = (name, slot)
    if key not in OFFSETS:
        try:
            v = anm.parse(msh.read(name, entries), slot)["placement"]
            OFFSETS[key] = [round(v[9], 4), round(v[10], 4), round(v[11], 4), round(math.atan2(v[1], v[0]), 4)]
        except (KeyError, ValueError, IndexError, struct.error):
            OFFSETS[key] = [0.0, 0.0, 0.0, 0.0]
    return OFFSETS[key]


def displacement(name, slot, entries):
    """Deplacement propre d'une animation pour un emplacement : [avant, cote, haut, rotation]."""
    key = (name, slot)
    if key not in MOVES:
        try:
            MOVES[key] = [round(v, 4) for v in anm.parse(msh.read(name, entries), slot)["deplacement"]]
        except (KeyError, ValueError, IndexError, struct.error):
            MOVES[key] = [0.0, 0.0, 0.0, 0.0]
    return MOVES[key]


FX = {}
FANS = {}


def fx_events(anim, entries):
    """Evenements d'une animation (Data/Animations/FX/<anim>.fx, lu par FUN_00987bc0) : [(image, commande)].
    En-tete : version, nombre ; puis des blocs : 1 = son (FUN_00984240 : 40, 0x4C ou 0x50 octets), 3 = 12 octets,
    6 = commande {6, taille, -2, 0, image, 0, 0, texte} (forme courte {6, taille, image, 0, texte} si le 3e mot >= -1 :
    texte a +16 dans les 1224 commandes courtes du jeu ; lu a +12 avant le 2026-11-06, il sortait vide).
    La commande est jouee quand l'animation passe son image (FUN_00a05bb0 -> FUN_00a3e560) ; images a 30 par seconde."""
    name = anim[:-4] + ".fx"
    if name not in FX:
        out = []
        try:
            d = msh.read(name, entries) if name in entries else b""
            count = struct.unpack_from("<I", d, 4)[0] if len(d) >= 8 else 0
            q = 8
            for _ in range(count):
                kind = struct.unpack_from("<I", d, q)[0]
                if kind == 6:
                    size, third = struct.unpack_from("<Ii", d, q + 4)
                    frame, at = (struct.unpack_from("<i", d, q + 16)[0], q + 28) if third < -1 else (third, q + 16)
                    out.append((frame, d[at:q + size].split(b"\0")[0].decode("latin1")))
                    q += size
                elif kind == 1:
                    if struct.unpack_from("<i", d, q + 4)[0] == -1:
                        q += 0x50 if d[q + 10] & 1 else 0x4C
                    else:
                        q += 40
                elif kind == 3:
                    q += 12
                else:
                    break
        except (KeyError, struct.error, IndexError):
            pass
        FX[name] = out
    return FX[name]


def fan(name, entries):
    """Sequence de visage Data/Animations/Facials/<nom>.fan (FUN_00a316d0) : nombre, un mot, puis des cles de 20
    octets {expression, poids, debut, fin, ?} en dixiemes de seconde. None si le fichier manque."""
    key = name.lower() + ".fan"
    if key not in FANS:
        try:
            d = msh.read(key, entries)
            count = struct.unpack_from("<I", d, 0)[0]
            FANS[key] = [struct.unpack_from("<IfII", d, 8 + 20 * i) for i in range(count)]
        except (KeyError, struct.error):
            FANS[key] = None
    return FANS[key]


def fe_faces(command, start, entries):
    """Commande « fe <duree> <sequence> » d'un .fx (FUN_00a3e560 -> FUN_00a31bb0) : la sequence .fan joue ses cles en
    boucle pendant la duree, en dixiemes de seconde (FUN_00a31220 : temps ecoule en ms / 100), puis le visage revient au
    neutre. Rend des expressions [(debut, expression, poids, tenue)] ; « fe » seul (ou duree 0) arrete la sequence."""
    words = command.split()
    if len(words) < 3 or not words[1].lstrip("-").isdigit() or int(words[1]) <= 0:
        return [(start, 0, 0.0, 0.0)]
    duration, keys = int(words[1]), fan(words[2], entries)
    if not keys:
        # Sequence absente (« look », 84 commandes) : le jeu libere l'ancienne sans en charger (FUN_00a31bb0).
        return [(start, 0, 0.0, 0.0)]
    length = sum(max(end - begin, 0) for _, _, begin, end in keys) or 1
    out, u = [], 0
    while u < duration:
        # Comme FUN_00a31220 : la cle courante est la premiere dont la fin depasse le temps (modulo la longueur).
        local = u % length
        k = next((i for i, (_, _, _, end) in enumerate(keys) if local <= end), len(keys) - 1)
        expr, weight, _, end = keys[k]
        span = max(1, min(duration - u, end - local + 1, length - local))
        out.append((round(start + u * 0.1, 3), expr, round(weight, 3), round(span * 0.1, 3)))
        u += span
    return out


def grouped(data):
    """Octet 0x38 de l'en-tete (version >= 12), bit 1 : 3 poses par image du jeu (FUN_00984ad0 -> anim +0x34 bit 1)."""
    return struct.unpack_from("<I", data)[0] >= 0xC and len(data) > 0x38 and bool(data[0x38] & 2)


def clip_ticks(name, entries):
    """Images du jeu d'une animation (FUN_00a43230) : (poses - 1) / 3 + 1 si les poses sont groupees par 3, sinon les poses
    (86 animations, des expressions surtout)."""
    if name not in TICKS:
        if name in entries:
            data = msh.read(name, entries)
            poses = struct.unpack_from("<H", data, 6)[0]
            TICKS[name] = (poses - 1) // 3 + 1 if grouped(data) else max(poses, 1)
        else:
            TICKS[name] = 1
    return TICKS[name]


PACES = {}


def anim_pace(name, entries):
    """Vitesse d'un cycle (FUN_009859c0, bloc 0 que lit 0xa427b0) : longueur du deplacement (x, y, z) du bloc / (images x
    0,1 s), images = (poses du bloc - 1) / 3 + 1 si groupees. Avant : composante x du dernier bloc x 30 / (poses - 1), soit
    9,6 m/s au lieu de 8,25 pour run_action_fast (Course 1 trop rapide d'environ 0,2 s, mesure sur la video du jeu)."""
    if name not in PACES:
        data = msh.read(name, entries)
        at = 0x3C if struct.unpack_from("<I", data)[0] >= 0xC else 0x38
        # Animation a plusieurs acteurs : leurs matrices de placement (48 octets chacune, anm.parse) precedent le bloc 0.
        # Avant : une matrice lue comme bloc 0 -> vitesse nulle, walk_shlder_carry (2_enter_carry) durait 262 s.
        if data[4] > 1:
            at += (data[4] - 1) * 48
        pace = 0.0
        if len(data) >= at + 0x14:
            frames = struct.unpack_from("<I", data, at)[0] & 0x7FFF
            ticks = (frames - 1) // 3 + 1 if grouped(data) else frames
            vector = struct.unpack_from("<3f", data, at + 8)
            if ticks > 0:
                pace = math.sqrt(sum(v * v for v in vector)) / (ticks * TICK)
        PACES[name] = pace
    return PACES[name]


ALL_DECOR = (1 << 64) - 1


class Scene:
    def __init__(self, flm, entries, values=None, roles=None):
        self.entries, self.flm = entries, flm
        d = msh.read(flm, entries)
        self.names = strings(d)
        self.nodes, self.by_id, self.actors = [], {}, []
        for kind, size, q in records(d):
            if kind in ACTORS:
                ident, kindof, slot, start, label, needs = struct.unpack_from("<6I", d, q + 8)
                self.actors.append({"attend": needs, "vu": 0, "type": kindof, "joue": kind == 6 and kindof == 0, "emplacement": slot & 255, "depart": start, "noeud": None, "pas": [], "fini": False, "ident": ident, "fiche": kind,
                                    "nom": self.names[label].lower() if label < len(self.names) else ""})
            else:
                node = Node(d, kind, size, q, self.names, entries)
                self.nodes.append(node)
                self.by_id[node.ident] = node
        # Roles non distribues : ils n'entrent pas en scene et personne ne les attend.
        # roles : nombre de roles distribues (les premiers), ou ensemble de leurs numeros.
        players = [a for a in self.actors if a["joue"]]
        chosen = set(range(len(players))) if roles is None else set(range(roles)) if isinstance(roles, int) else set(roles)
        for i, actor in enumerate(players):
            actor["rang"] = i
            if i not in chosen:
                actor.update(joue=False, depart=None, attend=0)
        self.start_flag = self.end_flag = False
        self.shots = []
        self.set_masks = []
        # Altitude globale de la scene (commande set_global_altitude) : (tic, altitude, duree en s).
        self.altitudes = []
        # Defilement du fond (noeud de type 9, bit 1 du mot 17) : (tic, vitesse cible, duree du lissage en ms).
        self.scrolls = []
        # Sens du defilement du fond : commandes reverse / unreverse (FUN_00a3e560 0xa3fb75 : decor +0xa0 bit 0x2000).
        self.reverses = []
        # Filtre de camera (cam_binocular / cam_crosshair / cam_none) : (tic, texture ou None).
        self.overlays = []
        self.effects = []
        self.seed = 0
        self.queue, self.delayed, self.tick = [], [], 0
        self.values = {"endshoot": 1.0, "ai_director_mood": 0.5, "ai_actor_mood": 0.5, **(values or {})}
        # Conditions nommees (bit i = entree i) : d[0x34] entrees de 8 octets {indice du nom, octet A, octet B} juste apres
        # la derniere chaine, alignees sur 4 (chargeur vers 0x97bcc4). Elles synchronisent la scene et ses sous-scenes.
        self.cond_names = condition_names(d, self.names)
        self.children, self.parent = [], None

    # Tirages du jeu (FUN_00972130, FUN_009732d0, FUN_00a42d40)
    def advance(self):
        self.seed = (self.seed * 0x19660D + 0x3C6EF35F) & 0xFFFFFFFF
        return self.seed

    def uniform(self, low, high):
        return (high - low) * ((self.advance() >> 6) & 0x7FFFFF) * 1.192093e-7 + low

    def pick(self, chances, value):
        if len(chances) < 2:
            return 0
        for i, chance in enumerate(chances):
            if value <= chance:
                return i
        return self.advance() % (len(chances) - 1)

    def value(self, index):
        return self.values.get(self.names[index], 0.0) if 0 <= index < len(self.names) else 0.0

    def graded(self, count, value, exact):
        noise = self.uniform(-0.2, 0.2)
        if exact:
            noise = 0.0
        v = value + noise
        if not 0 <= v <= 1:
            v = value - noise
        return max(0, min(count - 1, int(count * max(0.0, min(1.0, v)))))

    # Animations (FUN_00a43110, FUN_00a42f30)
    def first_clip(self, node):
        seq = node.sequence
        if not seq:
            return None
        node.index = 0
        if seq.kind == 1:
            node.index = self.pick(seq.chances, self.uniform(0, 1))
        elif seq.kind in (2, 3):
            node.index = self.graded(len(seq.clips), self.value(node.words[16]), seq.kind == 3)
        return seq.clips[node.index]

    def variant(self, node):
        seq = node.sequence
        if node.repeats < 3 and seq.extras and self.uniform(0, 100) >= 30:
            return seq.extras[self.pick(seq.extra_chances, self.uniform(0, 1))]
        return None

    def next_clip(self, node):
        seq = node.sequence
        node.frame = 0
        stops = node.duration != -1 and node.duration <= node.elapsed or node.leave
        if seq.kind == 0:
            node.index += 1
            if node.index < len(seq.clips):
                node.clip = seq.clips[node.index]
                return 1
            node.index = 0
            if node.duration == -1:
                if node.leave:
                    node.leave = False
                    return 2
            elif stops:
                node.leave = False
                return 2
            node.clip = seq.clips[0]
            return 1
        node.index = 0
        if stops and not (seq.kind in (2, 3) and False):
            node.leave = False
            if seq.kind == 1:
                node.index = self.pick(seq.chances, self.uniform(0, 1))
                node.clip = seq.clips[node.index]
            return 2
        extra = self.variant(node)
        if extra:
            node.clip = extra
            node.repeats += 1
            return 1
        node.repeats = 0
        if seq.kind in (2, 3):
            node.index = self.graded(len(seq.clips), self.value(node.words[16]), seq.kind == 3)
        else:
            node.index = self.pick(seq.chances, self.uniform(0, 1))
        node.clip = seq.clips[node.index]
        return 1

    def record(self, node):
        name = node.clip
        step = {"debut": round(self.tick * TICK, 3), "animation": name, "position": list(node.floats[4:7]), "cap": node.floats[7]}
        # Noeud qui A une place, meme a l'origine du decor : mot 3 non nul (FUN_00a43d30, vfunc +0x20 des noeuds : renvoie
        # noeud +8 != 0 avec la place des mots 4-7). Les 5002 noeuds de type 1 a mot 3 nul sont tous a (0,0,0) cap 0 :
        # "sans place", l'occupant joue l'animation la ou il est (soucoupe d'aliens_exit, saucer_rotate_v2). Noeud place a
        # l'origine (mot 3 = 1) : navette de 040_shuttle_dock, pistes en coordonnees du decor (x de -16 a +10).
        if node.words[3] and not any(abs(v) > 1e-6 for v in node.floats[4:8]):
            step["origine"] = True
        if node.kind == 2:
            step["trajet"] = [list(node.floats[15 + i * 3:18 + i * 3]) for i in range(4)]
            step["fin"] = round((self.tick + max(int(round(node.length / max(node.speed, 0.01) / TICK)), 1)) * TICK, 3)
        else:
            step["fin"] = round((self.tick + clip_ticks(name, self.entries) - 1) * TICK, 3)
        for slot, actor in enumerate(node.occupants):
            if actor is not None:
                actor.setdefault("noeuds", set()).add(node.ident)
            # Joueurs, decor (type 15) et objets qui occupent les noeuds comme un acteur (le chien de dog_catch : dog_trot,
            # puis emplacement 1 de dog_catch_ball) ; les objets tenus (verres) n'occupent jamais de noeud.
            if actor is not None and (actor["joue"] or actor["type"] in (4, 15)) and name:
                extra = {} if "trajet" in step else {"deplacement": displacement(name, slot, self.entries)}
                # Hauteur interpolee sans recalage au sol (FUN_00a3d330 : z = noeud -> noeud + deplacement, le sol calcule
                # par FUN_00973350 est jete) quand le noeud a le drapeau +0x48 0x8000000. Dans le fichier : bit 0x10000 du mot 8
                # (octet +0x22 du noeud, bit 0). Il colle aux 3 cas mesures au debogueur : escalier de 013_vamphunt_stakewalk
                # (0x10001, interpole), fantome de shot_ghost_rush (0x10101, interpole), 2_enter_carry (0x802 / 0x2, recale) ; il
                # est aussi sur les animations de vehicule (voitures, diligence, fourgon) : le passager de bn2_at_scene_leaving,
                # dont le noeud passe au-dessus du trottoir et des marches, montait a 0,78 m a travers le toit. L'endroit du code
                # qui recopie ce bit dans +0x48 n'est pas lu. Avant : bit 0x100 OU deplacement vertical non nul (regle deduite),
                # gardee pour les objets et le decor (types 4 et 15 : helicopteres, aucune mesure en jeu).
                old = "trajet" not in step and (node.words[8] & 0x100 or abs(extra["deplacement"][2]) > 1e-4)
                if "trajet" not in step and (node.words[8] & 0x10000 or (actor["type"] != 0 and old)):
                    extra["interpole"] = True
                if slot and "trajet" not in step and any(offset(name, slot, self.entries)):
                    extra["decalage"] = offset(name, slot, self.entries)
                # Masque des pieces du decor : tous les bits par defaut (FUN_00a3b800 met +0x90/+0x94 a 0xffffffff a la remise a
                # zero de l'acteur), restreint ensuite par les noeuds de type 4 (stop_watch : porte du bar ouverte sans noeud).
                extra["decor"] = actor.get("masque_decor", ALL_DECOR)
                # Fondu vers ce pas : celui du dernier lien emprunte, moins le temps passe depuis (0 sans lien a fondu).
                pending = actor.pop("fondu_lien", None)
                extra["fondu"] = round(max(0.0, pending[1] / 1000 - (self.tick - pending[0]) * TICK), 3) if pending else 0.0
                actor["pas"].append({**step, **extra, "emplacement": slot})

    def update(self, node):
        """Image d'un noeud actif (entree 0x2c de sa table) : 1 il continue, 2 il rend la main."""
        if node.kind == 1:
            result = 1
            if not node.clip:
                result = 2
            elif clip_ticks(node.clip, self.entries) - 1 <= node.frame:
                result = self.next_clip(node)
                if result == 1:
                    self.record(node)
            if node.elapsed == node.duration and node.exit_on_duration:
                node.leave = True
            # FUN_00a43230 : mot 17 = nom d'une condition (-1 sinon) ; dans une sous-scene, le noeud quitte sa boucle des
            # que la scene mere est prete pour cette condition (FUN_009736f0 -> FUN_00971e10 : tous ses acteurs qui
            # l'attendent l'ont atteinte). Le clapman de l'equipe (003_crew_00, noeud 3074 "action") attend ainsi que les
            # acteurs du film soient en place.
            if self.parent is not None and len(node.words) > 17 and node.words[17] < len(self.names) and self.parent.ready(self.names[node.words[17]]):
                node.leave = True
            if node.leave:
                node.leave = False
                return 2
            return result
        if node.kind == 2:
            previous, node.done = node.done, node.done + node.speed * TICK
            return 2 if previous >= node.length - 0.001 or not node.speed else 1
        if node.kind == 3:
            return self.decide(node)
        if node.kind == 9:
            # Vitesse de defilement du fond (MoviesSE.exe : noeud de type 9 FUN_00a408b0 -> FUN_00a40590, execute par
            # FUN_00a40a10) : si le bit 1 du mot 17 (octet +0x44) est pose, vitesse cible = mot 15 (+0x3c, flottant), atteinte
            # en mot 16 ms (+0x40) par la valeur lissee de la scene (+0x150, FUN_00415910 / FUN_004137b0). Le jeu divise par
            # scene +0x1a8 s'il est non nul (toujours 0 : mis a 0 a la creation, jamais ecrit). 291 scenes : metro (019),
            # diligence (036), voitures (037), espace (040), miniatures (047), chute (041_falling).
            if len(node.words) > 17 and node.words[17] & 1:
                self.scrolls.append((self.tick, node.floats[15], node.floats[16]))
            # Commande nommee (mot 18 : indice de nom) ; "fclexp" pose l'expression du visage numero mot 19 (FUN_00a3e560 ->
            # FUN_00a304f0) sur les acteurs du noeud : c'est ainsi que les curseurs d'humeur changent le visage.
            # Arguments : expression, masque, duree du fondu, poids (0,39 assure, 0,72 en colere...), puis une 2e commande
            # eventuelle (mot 23 : "mumble", la parole). Une expression 0 suivie de la parole ne fait que lancer les levres :
            # l'humeur reste (015_walk_talk_listen, 003_2_critical_conversation : l'homme garde son sourire en jeu).
            # Deux emplacements de commande, mots 18 et 23 (nom puis 4 arguments ; -1 = vide), traites par FUN_00a3e560.
            # DELAI de chaque commande (2026-11-15, LU) : FUN_00a408b0 -> FUN_00a40590 copie les mots 18-22 (+0x6c) et 23-27
            # (+0x80) ; FUN_00a40a10 passe chaque bloc a FUN_00a3fc40, qui execute aussitot si son 3e mot (mot 20 / mot 25) est
            # < 1, sinon met la commande en file (FUN_00a3de70, scene +0x80) ; FUN_009747c0 (FUN_00977c80, chaque image de
            # 0,1 s) la decompte et l'execute a 0. Donc image d'execution = image du noeud + ce mot. 040_cap_ship_shoot : tirs
            # space_laser_on/off a 0,2 / 0,6 / 0,8 ... 4,4 s et moteurs eteints a 4,5 s (tout a -0,1 s avant : lasers et
            # moteurs allumes puis eteints aussitot). Aussi fclexp (mot 20 : 0,2 a 0,7 s le plus souvent), mumble, sons, fx_.
            for q in (18, 23):
                name = self.names[node.words[q]] if 0 <= node.words[q] < len(self.names) else ""
                wait = node.words[q + 2] if len(node.words) > q + 2 else 0
                at = self.tick + (wait if 0 < wait <= 0x7FFFFFFF else 0)
                if name:
                    # Toute commande, pour l'objet qui l'execute (space_engine_on de la soucoupe : effets.prop_effect_groups).
                    for actor in node.occupants:
                        if actor is not None and actor["type"] == 4:
                            actor.setdefault("commandes", []).append((at, name))
                # Filtre pose sur l'image (MoviesSE.exe FUN_00a3e560 -> FUN_00974ee0, scene +0x25c) : cam_binocular ->
                # fx_binocular.dds, cam_crosshair -> fx_crosshair.dds, cam_none -> rien. Seulement si la scene n'a pas d'autre
                # filtre choisi (champ +0x1f8 = "none", le cas des films de l'atelier).
                if name in ("cam_binocular", "cam_crosshair", "cam_none"):
                    self.overlays.append((at, {"cam_binocular": "fx_binocular.dds", "cam_crosshair": "fx_crosshair.dds"}.get(name)))
                order = re.fullmatch(r"(un)?hide_(\d+)|prop(un)?hide_(\d+)", name)
                if order and order.group(2):
                    # hide_N : masque du DECOR (scene +0x148, FUN_0097e730), quel que soit l'acteur qui l'execute.
                    self.set_masks.append((at, int(order.group(2)), order.group(1) is None))
                elif order:
                    # prophide_N : masque de l'objet qui execute la commande (rotors d'helicoptere).
                    for actor in node.occupants:
                        if actor is not None:
                            actor.setdefault("masque", []).append((at, int(order.group(4)), order.group(3) is None))
                elif name in ("blood_cloud", "blood_splash"):
                    # Sang (abandonne par le jeu : FUN_00a3db80, curseur sld_gore absent de toutes les scenes ; aucun code ne le
                    # dessine plus). Garde pour l'option "Sang" de la vue : arguments -1, delai (deja compte dans "at" ; pris
                    # a tort pour un numero d'os jusqu'au 2026-12-29), B (sens non lu), 0 ; pour chaque role du noeud.
                    signed = [w - (1 << 32) if w > 0x7FFFFFFF else w for w in node.words[q + 1:q + 5]]
                    for actor in node.occupants:
                        if actor is not None and actor.get("rang") is not None:
                            self.effects.append((at, f"{name} {signed[1]} {signed[2]} {self.flm}:{actor['rang']}"))
                elif name.startswith("fire v3("):
                    # Feu anime (FUN_00a3e560 a 0xa3f664 -> FUN_0097e180) : "fire v3(x,y,z) scale:s", meme repere que fx_.
                    self.effects.append((at, name))
                elif name.startswith("fx_"):
                    # Effet de particules (FUN_00a3e560 a 0xa3f104 : "fx_<nom> zangle(a) v3(x,y,z)", effets.command) : lance
                    # quand le noeud est joue, dans le repere du decor ; il dure ensuite selon son .par.
                    # 2e texte de la commande (mot q + 1) exactement "vehicle" (0xa3f486 : 8 octets compares, zero final compris ;
                    # "vehicle " avec espaces de car_jump_crash / car_jump_hero ne compte pas) et objet qui l'execute :
                    # FUN_00a95ac0 exprime l'effet dans le repere de l'objet a cet instant (inverse de sa place x place de
                    # l'effet) puis l'y accroche (FUN_00a95730) : l'effet suit ensuite la voiture (fumee des pneus de
                    # car_burnout, car_skid_stop, car_slide_roof, car_jay_turn, car_handbrake_park).
                    second = self.names[node.words[q + 1]] if len(node.words) > q + 1 and 0 <= node.words[q + 1] < len(self.names) else ""
                    holder = next((a for a in node.occupants if a is not None and a["type"] == 4), None) if second == "vehicle" else None
                    self.effects.append((at, name, holder))
                elif name.startswith("reverse") or name.startswith("unrever"):
                    # Defilement du fond a l'envers (FUN_00a3e560 0xa3fb9f : decor +0xa0 |= 0x2000 ; FUN_00a704b0 0xa70637 :
                    # bit pose -> u - decalage au lieu de u + decalage). 13 scenes (037 voitures, 040 espace).
                    self.reverses.append((at, name.startswith("reverse")))
                elif name.startswith("pos:"):
                    # Place de l'objet qui execute la commande (FUN_00a3e560 a 0xa3f72e) : "pos: v3(x,y,z) v3(rx,ry,rz)", nombres
                    # lus par atof x 0,001 (FUN_00a3df70) puis x 10, soit des centiemes (m et rad). FUN_00a3c960 range la place en
                    # +0xd0..+0xe4 (matrice FUN_00a3c870 : FUN_009ab3f0(rx, ry, rz) puis position, repere du decor) : elle
                    # remplace la place de repos. prop_focus : la banane sur la table du lieu choisi (sld_location).
                    # Rotation FACULTATIVE (0xa3f79c : resultat du 2e FUN_00a3df70 non teste, angles laisses a 0) : 023_prop_focus
                    # Lieux 1 et 2 n'ont que "pos: v3(233,-217,075)" ; exiger deux vecteurs laissait la banane sans place (absente).
                    found = re.findall(r"v3\(([^)]*)\)", name)
                    if found:
                        def num(text):
                            m = re.match(r"\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?", text)
                            return float(m.group(0)) * 0.01 if m else 0.0
                        (x, y, z), (rx, ry, rz) = [[num(v) for v in (f.split(",") + ["", "", ""])[:3]] for f in (found + ["0,0,0"])[:2]]
                        for actor in node.occupants:
                            if actor is not None:
                                actor.setdefault("places", []).append((at, [round(x, 3), round(y, 3), round(z, 3), round(rz, 4), round(rx, 4), round(ry, 4)]))
                elif name == "set_global_altitude":
                    # Altitude globale (FUN_00a3e560 0xa3f9cd) : 2e texte "(Datas): [altitude:4] [time:3]" lu par FUN_009ace70,
                    # FUN_00976850 (scene +0x218) : FUN_00415910(altitude, 0, duree) = polynome de degre 4 jusqu'a la valeur,
                    # vitesse et acceleration nulles a l'arrivee, avance du temps ecoule en ms x 0,001 (0x977f8e) : duree en s.
                    # Duree < 0,001 (ou ecart < 0,001) : valeur posee aussitot.
                    text = self.names[node.words[q + 1]] if len(node.words) > q + 1 and 0 <= node.words[q + 1] < len(self.names) else ""
                    found = re.search(r"altitude:\s*([-+]?\d*\.?\d+)", text)
                    lasting = re.search(r"time:\s*([-+]?\d*\.?\d+)", text)
                    if found:
                        self.altitudes.append((at, float(found.group(1)), float(lasting.group(1)) if lasting else 0.0))
                elif name.startswith("use_global_altitude"):
                    # use_global_altitude_on : bit 0x10 de acteur/objet +0x4c (0xa3fa37) ; tout autre suffixe l'efface.
                    # FUN_00973350 (placement) : z = sol + altitude globale de la scene (+0x218) si ce bit est pose.
                    # Helicopteres de 14 scenes (heli_establish_rear, heli_searchlight, heli_transit_chat...) : appareil,
                    # pilote et passager en vol stationnaire.
                    for actor in node.occupants:
                        if actor is not None:
                            actor.setdefault("altitude", []).append((at, name == "use_global_altitude_on"))
                elif name in ("noshadow", "fadeshadow"):
                    # Ombre retiree (noshadow) ou effacee en fondu (fadeshadow) pour les acteurs du noeud.
                    for actor in node.occupants:
                        if actor is not None:
                            actor.setdefault("sans_ombre", []).append(at)
            speaking = 0 <= node.words[23] < len(self.names) and self.names[node.words[23]].startswith("mumble")
            if 0 <= node.words[18] < len(self.names) and self.names[node.words[18]] == "fclexp" and not (node.words[19] == 0 and speaking):
                for actor in node.occupants:
                    if actor is not None:
                        # Poids borne a [0, 1] et expression a 0x35 par FUN_00980750 (0x98078a-0x9807e2) avant FUN_00a304f0 :
                        # explosion_run pose 10,0 (seul cas > 1), joue a 1 en jeu (visage du jeu froncé, pas deforme).
                        weight = min(1.0, max(0.0, node.floats[22])) if node.floats[22] == node.floats[22] else 0.0
                        expression = min(0x35, max(0, struct.unpack("<i", struct.pack("<I", node.words[19]))[0]))
                        # Delai de la commande (mot 20, voir plus haut) : l'expression part apres lui.
                        wait = node.words[20]
                        at = self.tick + (wait if 0 < wait <= 0x7FFFFFFF else 0)
                        actor.setdefault("visage", []).append((round(at * TICK, 3), f"{expression}:{round(weight, 3)}"))
                        # Enveloppe du jeu (FUN_00a304f0 / FUN_00a30280) : montee en 200 ms, duree = 3e argument x 10 ms
                        # (au moins 400 ms ; 99999 ~ tenue), puis descente en 200 ms vers le visage neutre.
                        hold = node.words[21]
                        actor.setdefault("visages", []).append((round(at * TICK, 3), expression, round(weight, 3), None if hold >= 99999 or hold > 0x7FFFFFFF else max(0.4, hold * 0.01)))
            return 2
        if node.kind == 4:
            variable, operation, amount = node.setting
            if variable < len(self.names):
                name = self.names[variable]
                self.values[name] = amount if operation == 0 else self.values.get(name, 0.0) + amount if operation == 1 else amount / 2
            return 2
        if node.kind == 7:
            self.start_flag = self.start_flag or node.take_start
            self.end_flag = self.end_flag or node.take_end
        # Noeuds sans animation : ils attendent leur duree, ou un declenchement si elle vaut -1 (FUN_00a43d00).
        if (node.duration == -1 or node.elapsed < node.duration) and not node.leave:
            return 1
        node.leave = False
        return 2

    def decide(self, node):
        """FUN_00a41970 : choisit la ligne de la table qui donne les noeuds suivants."""
        row = 0
        if node.variable == -1:
            row = self.pick(node.chances, self.uniform(0, 1))
        elif node.variable == -2:
            a, b = (self.value(i) for i in node.compare)
            row = 1 if a == b else 2 if b <= a else 0
        elif node.variable >= 0:
            row = max(0, min(node.count - 1, int(self.value(node.variable) * node.count)))
        chosen = node.rows[min(row, node.count - 1)]
        node.table = [(a, b) for a, b, _ in chosen]
        node.blends = [c for _, _, c in chosen]
        return 2

    def fire(self, targets):
        for ident in targets:
            node = self.by_id.get(ident)
            if node and node.state == 1:
                if node.delay:
                    self.delayed.append([node.delay, node])
                else:
                    node.leave = True
                    self.push(node)

    def push(self, node):
        if not node.queued:
            node.queued = True
            self.queue.append(node)

    def ready(self, name):
        """FUN_00971e10 par son nom (FUN_009736f0) : tous les acteurs de la scene qui attendent la condition l'ont atteinte."""
        if name not in self.cond_names:
            return False
        bit = 1 << self.cond_names.index(name)
        for actor in self.actors:
            # La camera est toujours attendue, meme sur un plan tenu (voir conditions).
            if actor["attend"] & bit and not actor["vu"] & bit:
                return False
        return True

    def condition_links(self):
        """Pour chaque bit, les sous-scenes qui ont une condition de meme nom et le bit de cette condition chez elles
        (ne change qu'avec la liste des sous-scenes : garde en memoire, la simulation l'interrogeait a chaque pas)."""
        key = tuple(id(c) for c in self.children)
        if getattr(self, "_links_key", None) != key:
            names = self.cond_names
            self._links = [[(c, 1 << c.cond_names.index(names[i])) for c in self.children if names[i] in c.cond_names] if i < len(names) and names[i] else []
                           for i in range(32)]
            self._links_key = key
        return self._links

    def conditions(self):
        """FUN_00975cf0 : quand tous les acteurs concernes ont touche un noeud marque d'un bit, les noeuds de ce bit sortent de leur boucle."""
        wanted = 0
        for actor in self.actors:
            wanted |= actor["attend"]
        links = self.condition_links()

        def waiting(actor, bit):
            # FUN_00971e10 : la camera (type 7) est TOUJOURS attendue, meme sur un plan tenu (duree -1) ; les autres
            # acteurs s'ils sont actifs. Avant (2026-11-12), la vue n'attendait pas une camera sur un plan tenu : dans les
            # scenes sans joueur de la scene principale (gas_tank_explode : camera seule, sur un plan tenu pendant toute la
            # prise), action / cut / take_end etaient liberees a chaque image et les figurants (zombie et cadavres de
            # 006_gas_tank_explode) tournaient dans leur boucle de 3 noeuds, une animation nouvelle toutes les 0,1 s.
            # Catalogue entier (9721 scenes) : aucune duree de prise changee ; 11 autres scenes perdent une sortie qui
            # commencait a la fin de la prise (put_gun_in_pocket de pistol_interact) : les acteurs attendent le cut.
            return actor["attend"] & bit and not actor["vu"] & bit

        def release(scene, bit):
            for actor in scene.actors:
                if actor["attend"] & bit:
                    actor["vu"] &= ~bit
            for node in scene.nodes:
                if node.mask & bit and node.state == 1:
                    node.leave = True

        # Seules les conditions nommees ou attendues par un acteur peuvent agir (pour les autres, "needed" est faux) :
        # on ne parcourt qu'elles, dans le meme ordre (la simulation passait les 32 a chaque pas, la moitie de son temps).
        named = getattr(self, "_named", None)
        if named is None or getattr(self, "_named_for", None) is not self.cond_names:
            named = self._named = [i for i in range(min(32, len(self.cond_names))) if self.cond_names[i] is not None]
            self._named_for = self.cond_names
        candidates = sorted(set(named).union(i for i in range(32) if wanted >> i & 1)) if wanted else named
        for i in candidates:
            bit = 1 << i
            name = self.cond_names[i] if i < len(self.cond_names) else None
            # Sous-scene : une condition dont la scene mere porte le nom (action, take_end...) n'est liberee que par elle,
            # quand tout le monde l'a atteinte (en jeu, le telephoniste attend le "action" de la scene pour composer et
            # parle jusqu'a take_end). dummy_extra : jamais liberee par une sous-scene seule.
            if self.parent is not None and name and (name in self.parent.cond_names or name == "dummy_extra"):
                continue
            # FUN_00975cf0 : la scene mere exige que chaque sous-scene qui a une condition de meme nom (FUN_009730c0)
            # l'ait atteinte, puis la libere partout (FUN_00971e70).
            linked = links[i]
            # FUN_00971e10 : une condition est prete si aucun acteur qui l'attend ne manque ; si personne ne l'attend, elle est
            # prete tout de suite et liberee (bar_throw : noeuds actor_wait que personne n'attend, sinon les deux acteurs y
            # restaient pour toujours). Le jeu ne parcourt que les conditions nommees de la scene (octet +0x4f).
            needed = wanted & bit or any(a["attend"] & b for c, b in linked for a in c.actors) or name is not None
            if not needed or any(waiting(actor, bit) for actor in self.actors):
                continue
            if any(waiting(a, b) for c, b in linked for a in c.actors):
                continue
            if name == "dummy_extra" and not self.children:
                continue
            release(self, bit)
            for c, b in linked:
                release(c, b)

    def characters(self):
        """Personnages de la scene (blocs de genre 6 : joueurs et animaux, dans l'ordre du fichier) : la liste dans laquelle
        les noeuds de type 4 designent a qui accrocher un objet (FUN_00402e80) ; dog_catch : 0 l'acteur, 1 le chien."""
        return [a for a in self.actors if a.get("fiche") == 6]

    def enter(self, node, actor, slot):
        if node.kind == 4 and len(node.words) > 32 and node.words[32] & 255:
            # Pieces du decor que l'acteur peut animer (FUN_00a41030 / FUN_00a41360 -> modele +0x90/+0x94, lu par
            # FUN_009850c0) : masque de 64 bits, mots 30 (haut) et 31 (bas), applique si l'octet 0 du mot 32 est pose. Bit du
            # noeud : acteurs.node_bits (son numero, ou [smi:noeud,bit] du .inf). Par defaut tous les bits (FUN_00a3b800) ; cpr : le figurant qui sort a le bit 27 seul, la porte du bar.
            actor["masque_decor"] = (node.words[30] << 32) | node.words[31]
        if actor["type"] == 4 and node.kind == 4 and len(node.words) > 18:
            # Comme le jeu (FUN_00a41360 -> FUN_00a40d40) : hors mode 1, accrocher au personnage du mot 17, decrocher de
            # celui du mot 18. La balle de dog_catch passe ainsi de l'acteur au chien, puis revient.
            mode, attach, detach = [struct.unpack_from("<i", struct.pack("<I", w))[0] for w in node.words[16:19]]
            people = self.characters()
            if mode != 1 and (0 <= attach < len(people) or 0 <= detach < len(people)):
                actor.setdefault("accroches", []).append((self.tick, people[attach] if 0 <= attach < len(people) else None,
                                                          people[detach] if 0 <= detach < len(people) else None))
        if node.kind == 4 and actor["type"] == 0 and actor.get("fiche") == 6 and len(node.words) > 29:
            # Regard (FUN_00a41360 -> FUN_00a411d0) : tout personnage qui passe par un noeud de type 4 recoit la commande
            # look_at (-10) visant ce noeud ; 0xa3ef00 lit mot 24 = personnage regarde (FUN_00971c80, -1 : aucun), mot 25 =
            # duree en ms, mots 26-28 = point dans le repere du decor, octet 0 du mot 29 : bit 0 regarder le point, bit 1
            # tourner aussi le buste. Sans cible ni point : rien. Se regarder soi-meme : fin du regard (FUN_00a01be0).
            who = struct.unpack_from("<i", struct.pack("<I", node.words[24]))[0]
            duration = max(struct.unpack_from("<i", struct.pack("<I", node.words[25]))[0], 0)
            flags = node.words[29] & 255
            # Delai (u16 haut du mot 29, +0xa6 en memoire) : FUN_00a411d0 le met dans le champ delai de la commande,
            # FUN_00a3fc40 la differe (liste +0x80 de la scene) d'autant d'images de 0,1 s. Verifie au debogueur sur
            # 002_farewell (0xa0001 : 10 images) : le regard du jeu part 1,0 s apres le noeud, quand l'actrice a deja
            # tourne de 58 deg (cap de sa matrice 33 deg au lieu de 91). Sans ce delai, la tete visait la voiture dans son dos.
            when = self.tick + (node.words[29] >> 16)
            target = next((a for a in self.actors if a["ident"] == who), None) if who != -1 else None
            if flags & 1:
                actor.setdefault("regards", []).append((when, ("point", list(node.floats[26:29])), duration, flags))
            elif target is actor:
                actor.setdefault("regards", []).append((when, None, 0, flags))
            elif target is not None:
                actor.setdefault("regards", []).append((when, ("acteur", target), duration, flags))
        actor["noeud"] = node
        if actor["type"] == 7 and node.kind == 7:
            self.shots.append((self.tick, node))
        actor["vu"] |= node.mask
        if slot < node.slots:
            node.occupants[slot] = actor
        if node.kind == 1:
            node.clip = self.first_clip(node)
        elif node.kind == 2:
            seq = node.sequence
            node.clip = seq.clips[0] if seq else None

    def run_node(self, node):
        """FUN_00a44320."""
        if node.state == 0:
            node.elapsed = 0
            if node.kind == 2:
                node.done = 0.0
            if None in node.occupants:
                return
            node.state, node.frame = 1, 0
            self.fire(node.in_list)
            if node.kind in (1, 2) and node.clip:
                self.record(node)
        if node.state == 1:
            node.state = self.update(node)
        if node.state == 2:
            for slot, (target, into) in enumerate(node.table):
                actor = node.occupants[slot]
                node.occupants[slot] = None
                if actor is None:
                    continue
                following = self.by_id.get(target)
                blend = node.blends[slot] if slot < len(getattr(node, "blends", [])) else 0
                if 0 < blend < 100000:
                    # Fondu lance au depart par ce lien (un lien a 0 ne l'annule pas) : il fige la pose en cours.
                    actor["fondu_lien"] = (self.tick, blend)
                if following:
                    self.enter(following, actor, into)
                    self.push(following)
                else:
                    actor["noeud"] = None
                    actor["fini"] = True
            node.state = 0
            self.fire(node.out_list)
        node.elapsed += 1

    def step(self):
        """FUN_00977c80 : les sous-scenes avancent d'abord, puis les conditions de la scene, puis ses noeuds."""
        for child in self.children:
            child.step()
        for item in self.delayed:
            item[0] -= 1
            if item[0] == 0 and item[1].state == 1:
                item[1].leave = True
        self.delayed = [item for item in self.delayed if item[0] > 0]
        self.conditions()
        for node in self.nodes:
            node.queued = False
            if node.occupants.count(None) != len(node.occupants):
                self.push(node)
                node.frame += 1
        guard = 0
        while self.queue and guard < 2000:
            guard += 1
            node = self.queue.pop()
            node.queued = False
            self.run_node(node)
        crew = getattr(self, "crew", None)
        if self.start_flag and crew in self.children:
            self.children.remove(crew)
        self.tick += 1

    def adopt(self, child):
        """Sous-scene jouee avec la scene : memes variables (globales dans le jeu), conditions synchronisees."""
        child.parent = self
        child.values = self.values
        self.children.append(child)

    def prepare(self):
        for child in self.children:
            child.prepare()
        for node in self.nodes:
            if node.kind == 1:
                self.first_clip(node)
        for actor in self.actors:
            node = self.by_id.get(actor["depart"])
            if node:
                self.enter(node, actor, actor["emplacement"])

    def play(self, ticks, ended_at=None):
        """Sous-scene de figurants : elle tourne autant d'images que la scene principale. ai_ended_by_user est une variable
        globale du jeu (FUN_009722e0), partagee avec la scene principale : 0 pendant le tournage, 1 a partir de l'image
        ended_at, quand la scene principale la pose (noeud de type 4 apres endshoot, a la fin de la prise). Les boucles
        des figurants (telephone mural, barman...) tournent donc jusqu'a la fin de la prise."""
        self.prepare()
        while self.tick < ticks:
            if ended_at is not None and self.tick >= ended_at:
                self.values["ai_ended_by_user"] = 1.0
            self.step()

    def run(self, limit=LIMIT):
        self.prepare()
        players = [a for a in self.actors if a["joue"]]
        self.take = None
        first = None
        # Sans acteur (plans de decor), seule la camera peut finir la scene.
        while self.tick < limit and (not players or not all(a["noeud"] is None for a in players)):
            self.step()
            # Comme FUN_00977590 : la prise va du premier noeud de camera marque "debut" a celui marque "fin".
            if self.start_flag and first is None:
                first = self.tick
            if self.end_flag:
                break
        if first is not None or self.end_flag:
            self.take = (first or 0, self.tick - 1)
        return self.tick


def sliders(flm, entries):
    """Curseurs de la scene (sld_*) et nombre de crans : lignes des decisions ou animations qu'ils commandent."""
    scene = Scene(flm, entries)
    found = {}
    for node in scene.nodes:
        if node.kind == 3 and 0 <= node.variable < len(scene.names):
            name, count = scene.names[node.variable], node.count
        elif node.kind == 1 and node.sequence and node.sequence.kind in (2, 3) and node.words[16] < len(scene.names):
            name, count = scene.names[node.words[16]], len(node.sequence.clips)
        else:
            continue
        if name.startswith("sld_"):
            found[name] = max(found.get(name, 1), count)
    return found


def slider_labels(flm, entries, counts=None):
    """Nom de chaque cran des curseurs (cles de texte FLT_*) : la table de noms de la scene range tous les sld_*, puis
    les noms de leurs crans a la suite, dans le meme ordre (001_2_conv_walk : sld_direction, FLT_DIRECTION_LEFT,
    FLT_DIRECTION_RIGHT ; gun_fire : 4 armes puis 2 directions). Verifie sur 718 scenes sur 761 a curseurs."""
    counts = counts if counts is not None else sliders(flm, entries)
    names = Scene(flm, entries).names
    order = [n for n in names if n.startswith("sld_")]
    if not order:
        return {}
    # Bloc des curseurs du fichier : pour chaque sld_*, dans l'ordre de la table, nombre de crans puis numero (dans la
    # table de noms) du texte de chaque cran ; deux curseurs peuvent partager les memes textes (015_walk_talk_listen :
    # humeur de l'orateur et de l'auditeur, 6 FLT_REACTION_*). On le cherche apres la table de noms.
    d = msh.read(flm, entries)
    label = lambda i: 0 <= i < len(names) and re.fullmatch(r"[A-Z][A-Z0-9_]+", names[i] or "") is not None
    start = d.find(order[-1].encode() + b"\0")
    for at in range((start + 3) & ~3 if start >= 0 else 0, len(d) - 8, 4):
        out, q = {}, at
        for name in order:
            c = struct.unpack_from("<i", d, q)[0] if q + 4 <= len(d) else 0
            if not 1 <= c <= 16 or q + 4 + 4 * c > len(d):
                break
            ids = struct.unpack_from(f"<{c}i", d, q + 4)
            if not all(label(i) for i in ids) or (name in counts and counts[name] != c):
                break
            out[name] = [names[i] for i in ids]
            q += 4 + 4 * c
        if len(out) == len(order):
            return out
    pool = []
    for s in names[max(names.index(n) for n in order) + 1:]:
        if not re.fullmatch(r"[A-Z][A-Z0-9_]+", s):
            break
        pool.append(s)
    out, at = {}, 0
    for name in order:
        n = counts.get(name)
        # Un curseur sans crans connus ou une liste trop courte : la suite ne serait plus alignee.
        if n is None or at + n > len(pool):
            break
        out[name] = pool[at:at + n]
        at += n
    return out


def camera_track(scene, begin, stop):
    """Camera de base de la scene : segments {debut, fin, de, vers, lineaire}, d'apres les noeuds de type 7 parcourus.

    Mots 16-18 position, 19-21 cible, 22 angle de vue ; moitie haute du mot 25 : images du mouvement vers le noeud suivant
    (FUN_00a25a10). Un noeud tout a zero garde le cadrage en cours.
    """
    def key(node):
        values = node.floats[16:25]
        # Mot 24 : roulis (radians, camera de l'objet +0x24 -> FUN_009a2830 ; 003_shot_ghost_rush : -0,123).
        # Mot 23 : plan de coupe proche (0,5 m le plus souvent ; camera du jeu +0x20, passe a FUN_009a6070, minimum 0,1).
        # Sans lui, un decor colle a l'objectif (porte du bar dans 2_hard_conv) masque tout le plan.
        return {"position": list(values[:3]), "cible": list(values[3:6]), "angle_vue": values[6], "proche": max(0.1, values[7] or 0.1), "roulis": values[8] if abs(values[8]) < 3.2 else 0.0} if any(values[:6]) else None

    out, current = [], None
    shots = scene.shots
    # Amplitude de la secousse aleatoire (camera +0x138) : 0,01 a la creation (0xa3fdd2), 0,004 apres un plan en mode 2
    # (0xa4049c), pour toute la suite.
    amplitude = 0.01
    for i, (tick, node) in enumerate(shots):
        current = key(node) or current
        shake = 1 if node.words[25] & 8 else 2 if node.words[25] & 0x20 else 0
        start = tick * TICK - begin
        end = shots[i + 1][0] * TICK - begin if i + 1 < len(shots) else stop - begin
        tracked = node.words[25] & 4 and 0 <= node.words[30] < len(scene.names) and scene.names[node.words[30]].endswith(".cam")
        if (current is None and not tracked) or start >= stop - begin or end < start or (end == start and i + 1 < len(shots)):
            continue
        current = current or {"position": [0.0, 0.0, 2.0], "cible": [1.0, 0.0, 2.0], "angle_vue": 0.8, "proche": 0.5, "roulis": 0.0}
        frames = node.words[25] >> 16
        target = key(shots[i + 1][1]) if i + 1 < len(shots) else None
        segment = {"debut": round(start, 3), "fin": round(max(end, start + TICK), 3), "de": current, "vers": target if frames and target else current, "lineaire": bool(node.words[25] & 2)}
        # Camera secouee (FUN_00a25460 : mot 25 bit 0x8 -> +0x88 0x100000, bit 0x20 -> 0x200000 ; FUN_00a40200) : mode 1, a
        # chaque image la direction de visee (unitaire) + hasard(-a, a) par axe ; mode 2, + 0,004 x (cos p, cos 0,9p, cos 0,7p),
        # p = ticks x 0,2. explosion_run : 8 plans d'1-2 ticks alternes apres l'explosion.
        if shake:
            segment["secousse"] = shake
            segment["amplitude"] = amplitude
            if shake == 2:
                amplitude = 0.004
        # Apres le noeud de fin de prise (FUN_00977590) : la scene du film dure encore jusqu'a sa duree du catalogue, mais
        # le jeu n'y montre que du noir (export de Course 1 : image 1,68 s puis noir jusqu'a 3,68 s), pas le plan suivant.
        if scene.take and tick >= scene.take[1]:
            segment["hors_prise"] = True  # bit 1 -> +0x88 0x80000 (FUN_00a25460), teste par FUN_00a25a10
        # Duree du mouvement : images x 100 ms (FUN_00a25f80, constante 100), pas l'ecart jusqu'au noeud suivant.
        if frames:
            segment["mouvement"] = round(frames * TICK, 3)
        # Drapeau 4 du mot 25 (FUN_00a251e0) : mot 26 = identifiant de l'acteur suivi (-1 aucun), 27-29 = decalage. Sans
        # mouvement (images = 0), la camera garde sa position et vise cet acteur (FUN_00a25a10 ; personnage : +1,5 m).
        # 11 noeuds du catalogue, scenes de vehicules.
        # Mot 30 (meme bloc) : nom de la piste .cam a jouer (FUN_009acc20) : 16 octets d'en-tete (nombre d'images a +8), puis
        # par image position, cible, angle de vue. 5 cascades de voitures (car_stunt_*.cam).
        if node.words[25] & 4 and 0 <= node.words[30] < len(scene.names) and scene.names[node.words[30]].endswith(".cam"):
            try:
                data = msh.read(scene.names[node.words[30]], scene.entries)
                count = struct.unpack_from("<I", data, 8)[0]
                if 16 + count * 28 <= len(data):
                    values = struct.unpack_from(f"<{count * 7}f", data, 16)
                    segment["piste"] = [round(v, 3) for v in values]
            except (KeyError, struct.error):
                pass
        if node.words[25] & 4 and node.words[26] != 0xFFFFFFFF and not frames:
            followed = next((a for a in scene.actors if a.get("ident") == node.words[26]), None)
            if followed is not None:
                props = [a for a in scene.actors if is_metaprop(a)] + [None] * (metaprop_count(scene.flm, scene.entries) - sum(map(is_metaprop, scene.actors))) + [a for a in scene.actors if is_fixed_prop(a) and a["nom"] in scene.entries]
                if followed["type"] == 4 and followed in props:
                    segment["suivi"] = {"objet": props.index(followed)}
                elif followed.get("joue"):
                    segment["suivi"] = {"joueur": followed["rang"]}
                if "suivi" in segment:
                    segment["suivi"]["decalage"] = [round(v, 3) for v in node.floats[27:30]]
        out.append(segment)
    return out


def set_steps(scene, begin, stop):
    """Animations du decor lui-meme (acteur de type 15 : portes...) : la derniere avant la prise compte, elle donne l'etat de depart."""
    out = []
    # Le decor peut etre joue par une SOUS-SCENE (set_bridgetz2 : 023_2_enter_war lance 023_x_door_mechanism.flm, dont
    # l'acteur de type 15 ouvre et ferme les portes coulissantes, only_bridge_door_open/close.anm) : avant, seules les
    # animations du decor de la scene principale etaient lues, les portes restaient fermees.
    # "sous_scene" = rang k de la sous-scene (1, 2... comme role_list) : la vue retire celles des figurants absents du film.
    def tree(scn, k=0):
        yield scn, k
        for n, child in enumerate(getattr(scn, "children", []), 1):
            yield from tree(child, k or n)
    own = []
    for scn, k in tree(scene):
        for actor in scn.actors:
            if actor["type"] == 15:
                mine = []
                for s in actor["pas"]:
                    if s["debut"] < stop and s["animation"].endswith(".anm") and not (mine and mine[-1]["animation"] == s["animation"]):
                        # Masque des pieces du decor que joue l'animation (comme pour les acteurs, FUN_009850c0 : mots 30-31
                        # des noeuds de type 4, tous les bits par defaut). carry_around (set_alleyway) : only_door_open_lft
                        # ne doit ouvrir qu'une des trois door_sa_ ; sans masque, les trois tournaient.
                        mine.append({"debut": round(s["debut"] - begin, 3), "animation": s["animation"], "decor": s.get("decor", ALL_DECOR), **({"sous_scene": k} if k else {})})
                own.extend(mine)
    out.extend(sorted(own, key=lambda m: m["debut"]))
    # Masque du decor (hide_N / unhide_N) et des objets (prophide_N, "objet" = rang parmi les acteurs de type 4, l'ordre
    # des accessoires de la scene). Les evenements d'avant la prise donnent l'etat de depart (debut negatif).
    # hide_N des SOUS-SCENES compris (2026-11-15) : le figurant de 008_x_m_phone_chat (47 scenes de set_diner) pose hide_1 et
    # hide_2, qui cachent le telephone mural du decor (wallphone_tz4, cache_si 2) remplace par l'accessoire phone_wall ;
    # seules les commandes de la scene principale etaient lues, les deux telephones se dessinaient l'un dans l'autre. Memes
    # commandes dans 005_x_a_sleeper, 005_x_a_computer_user (set_office) et 034_x_desk_lean_1/2, 034_x_sleeper_1/2 (set_jail).
    for scn, _ in tree(scene):
        for tick, number, on in getattr(scn, "set_masks", []):
            if tick * TICK < stop:
                out.append({"debut": round(tick * TICK - begin, 3), "cacher": number, "etat": on})
    # Altitude globale de la scene (set_global_altitude) : celles d'avant la prise donnent l'etat de depart (debut negatif).
    for tick, height, lasting in getattr(scene, "altitudes", []):
        if tick * TICK < stop:
            out.append({"debut": round(tick * TICK - begin, 3), "altitude": height, "duree": lasting})
    # Filtre de camera (jumelles, viseur) : celui d'avant la prise est deja pose (debut negatif).
    for scn in [scene] + list(getattr(scene, "children", [])):
        for tick, texture in scn.overlays:
            if tick * TICK < stop:
                out.append({"debut": round(tick * TICK - begin, 3), "filtre": texture})
    # Vitesse de defilement du fond (celles d'avant la prise donnent la vitesse de depart : debut negatif).
    for tick, speed, ms in scene.scrolls:
        if tick * TICK < stop:
            out.append({"debut": round(tick * TICK - begin, 3), "defile": round(speed, 4), "lissage": round(max(0.0, ms) / 1000, 3)})
    for tick, on in getattr(scene, "reverses", []):
        if tick * TICK < stop:
            out.append({"debut": round(tick * TICK - begin, 3), "inverse": on})
    # Effets de particules lances avant la fin de la prise (ceux d'avant la prise brulent deja : debut negatif).
    # Effet accroche a un vehicule ("vehicle") : "objet" = numero de l'accessoire, comme les commandes de cast_timeline
    # (metaprops de la scene puis de chaque sous-scene, dans l'ordre de sub_scenes).
    holders = {}
    for scn in [scene] + list(getattr(scene, "children", [])):
        for item in scn.effects:
            if len(item) > 2 and item[2] is not None:
                holders[id(item[2])] = None
    if holders:
        played = {getattr(scn, "flm", None): scn for scn, _ in tree(scene)}
        at = 0
        for name in [scene.flm] + sub_scenes(scene.flm, scene.entries):
            for actor in (played.get(name) or Scene(name, scene.entries)).actors:
                if is_metaprop(actor):
                    if id(actor) in holders:
                        holders[id(actor)] = at
                    at += 1
    for scn in [scene] + list(getattr(scene, "children", [])):
        for item in scn.effects:
            tick, text = item[0], item[1]
            if tick * TICK < stop:
                step = {"debut": round(tick * TICK - begin, 3), "effet": text}
                if len(item) > 2 and item[2] is not None and holders.get(id(item[2])) is not None:
                    step["vehicule"] = holders[id(item[2])]
                out.append(step)
    # Meme numerotation que les accessoires de la vue : les [metaprops] (prop_holders), puis les objets fixes (fixed_props).
    props = [a for a in scene.actors if is_metaprop(a)] + [None] * (metaprop_count(scene.flm, scene.entries) - sum(map(is_metaprop, scene.actors))) + [a for a in scene.actors if is_fixed_prop(a) and a["nom"] in scene.entries]
    for k, actor in enumerate(props):
        if actor is None:
            continue
        for tick, number, on in actor.get("masque", []):
            if tick * TICK < stop:
                out.append({"debut": round(tick * TICK - begin, 3), "cacher": number, "etat": on, "objet": k})
    return out


def condition_names(d, names):
    """Noms des conditions de la scene (bit i = nom i), lus dans la table qui suit les chaines."""
    count = d[0x34]
    # Comme le chargeur (0x97bae5..0x97bcc4) : en-tete de 0x3C octets, indices des sous-scenes (d[0x37] mots), deux
    # tableaux de d[0x2c] et d[0x2d] mots, bloc des chaines (mot 2 de l'en-tete : decalages puis texte), puis la table.
    at = 0x3C + 4 * (d[0x37] + d[0x2C] + d[0x2D]) + struct.unpack_from("<I", d, 8)[0]
    out = []
    for i in range(count):
        if at + 8 * i + 4 > len(d):
            break
        index = struct.unpack_from("<i", d, at + 8 * i)[0]
        out.append(names[index] if 0 <= index < len(names) else None)
    return out


def sub_scenes(flm, entries):
    """Sous-scenes de figurants que la scene charge (FUN_0097b500) : octet 0x37 de l'en-tete, indices de noms a 0x3C."""
    d = msh.read(flm, entries)
    names = strings(d)
    out = []
    for i in struct.unpack_from(f"<{d[0x37]}I", d, 0x3C):
        name = names[i].lower() + ".flm" if i < len(names) else ""
        if name in entries:
            out.append(name)
    return out


def prop_owners(flm, entries, values=None):
    """Role qui tient chaque accessoire, dans l'ordre des accessoires de la scene (acteurs de type 4). Le noeud de depart
    d'un accessoire envoie un signal (sa table) qu'attend l'animation ou un role le prend (wr_mgun_pick_up de
    003_2_enter_war) : l'accessoire est a ce role. None si aucun role ne passe par ce noeud."""
    scene = Scene(flm, entries, values)
    scene.run()
    players = [a for a in scene.actors if a["joue"]]
    out = []
    for actor in scene.actors:
        if actor["type"] != 4:
            continue
        start = scene.by_id.get(actor["depart"])
        signals = {target for target, _ in (start.table if start else [])}
        waiting = {n.ident for n in scene.nodes if signals & set(n.in_list)}
        owner = next((r for r, p in enumerate(players) if waiting & p.get("noeuds", set())), None)
        out.append(owner)
    return out


def is_metaprop(actor):
    """Accessoire de la liste [metaprops] de la scene : objet nomme par un metaprop (glass, horse...), pas par son modele."""
    return actor["type"] == 4 and bool(actor["nom"]) and not actor["nom"].endswith(".msh")


def is_fixed_prop(actor):
    """Objet nomme par son modele dans le .flm (p_stagecoach.msh, p_reins.msh...) : toujours ce modele, hors de [metaprops]."""
    return actor["type"] == 4 and actor["nom"].endswith(".msh")


def metaprop_count(flm, entries):
    """Nombre d'accessoires [metaprops] de la scene et de ses sous-scenes : les objets fixes sont numerotes apres eux."""
    return sum(1 for name in [flm] + sub_scenes(flm, entries) for a in Scene(name, entries).actors if is_metaprop(a))


def holder(scene, actor, players):
    """Joueur auquel le noeud de depart (type 4) de l'objet l'accroche : mots 16-18 {mode, accrocher a, decrocher de}.
    Les commandes (type 9, instantanees : setpropindex, prophide...) qui precedent ce noeud sont passees : la bouteille de
    glass_comedy part de deux commandes avant son noeud d'accroche au barman."""
    start, seen = scene.by_id.get(actor["depart"]), set()
    while start is not None and start.kind == 9 and start.ident not in seen and start.table:
        seen.add(start.ident)
        start = scene.by_id.get(start.table[0][0])
    if not start or start.kind != 4 or len(start.words) < 19:
        return None
    mode, attach = [struct.unpack_from("<i", struct.pack("<I", w))[0] for w in start.words[16:18]]
    # Le mot 17 designe un personnage (joueurs et animaux, blocs de genre 6) ; seul un joueur est un porteur de role.
    people = scene.characters()
    person = people[attach] if mode != 1 and 0 <= attach < len(people) else None
    return players.index(person) if person is not None and person in players else None


def fixed_props(flm, entries, values=None):
    """Objets fixes de la scene puis de ses sous-scenes : (modele, role porteur global ou None), dans l'ordre."""
    out, offset = [], 0
    for k, name in enumerate([flm] + sub_scenes(flm, entries)):
        scene = Scene(name, entries, values if k == 0 else None)
        players = [a for a in scene.actors if a["joue"]]
        for actor in scene.actors:
            if is_fixed_prop(actor) and actor["nom"] in entries:
                h = holder(scene, actor, players)
                out.append((actor["nom"], None if h is None else offset + h))
        offset += len(players)
    return out


_SANS_ANIMATION = {}


def without_own_animation(flm, entries):
    """Voir _without_own_animation ; resultat garde en memoire (il ne depend que de la scene et des fichiers du jeu)."""
    if flm not in _SANS_ANIMATION:
        garde = memoire_disque.lire_objet("sans_animation", flm)
        if garde is None:
            garde = _without_own_animation(flm, entries)
            memoire_disque.ecrire_objet("sans_animation", flm, garde)
        _SANS_ANIMATION[flm] = garde
    return set(_SANS_ANIMATION[flm])


def _without_own_animation(flm, entries):
    """Numeros (ordre des accessoires de la vue : [metaprops] de la scene puis de ses sous-scenes) des accessoires dont le
    chemin n'a aucun noeud d'animation propre (type 1). Le jeu n'anime les morceaux d'un objet que par les personnages de sa
    liste de porteurs (objet +0x84, FUN_00a46cf0 -> FUN_009850c0), remplie seulement par FUN_00a3b730 <- FUN_00a40d40, depuis
    les noeuds de type 4 de l'objet (mots 16-18, hors mode 1). Un tel objet qui n'est accroche a personne pendant la prise
    (flm.cast_timeline carriers) n'est donc anime par aucun acteur : make_it_up "Mettre fard", le mascara (accroche dans la
    branche "Mettre mascara" seulement) restait colle a la main de l'actrice. Les objets qui jouent leurs propres animations
    (journaux, bebe, fourgon du SWAT : noeuds de type 1) gardent les pas de l'acteur qui joue la meme animation."""
    out, offset = set(), 0
    for name in [flm] + sub_scenes(flm, entries):
        scene = Scene(name, entries)
        # Les liens des noeuds ne sont complets qu'une fois la scene jouee (chemin du mascara : 703 -> 702 -> 706 -> 689 -> 688).
        scene.run()
        props = [a for a in scene.actors if is_metaprop(a)]
        for n, actor in enumerate(props):
            todo, seen, own, known = [actor["depart"]], set(), False, False
            while todo:
                ident = todo.pop()
                node = scene.by_id.get(ident)
                if node is None or ident in seen:
                    continue
                seen.add(ident)
                known = True
                if node.kind == 1:
                    own = True
                    break
                todo += [t for t, _ in node.table]
            # Chemin introuvable (depart hors de la scene) : on ne conclut pas.
            if known and not own:
                out.add(offset + n)
        offset += len(props)
    return out


def prop_indices(flm, entries):
    """Numero de chaque accessoire (ordre de la vue), pose par une commande setpropindexN (FUN_00a3e560 -> objet +0x98,
    bits 24-27) d'un noeud de type 9 sur son chemin : il choisit la piste de son nom (anm.extras). 0 par defaut."""
    scenes = [Scene(name, entries) for name in [flm] + sub_scenes(flm, entries)]

    def index_of(s, actor):
        seen, todo = set(), [actor["depart"]]
        while todo:
            ident = todo.pop()
            node = s.by_id.get(ident)
            if node is None or ident in seen:
                continue
            seen.add(ident)
            if node.kind == 9:
                for q in (18, 23):
                    w = node.words[q]
                    m = re.fullmatch(r"setpropindex(\d+)", s.names[w]) if 0 <= w < len(s.names) else None
                    if m:
                        return int(m.group(1))
            todo += [t for t, _ in node.table]
        return 0

    out = [index_of(s, a) for s in scenes for a in s.actors if is_metaprop(a)]
    return out + [index_of(s, a) for s in scenes for a in s.actors if is_fixed_prop(a) and a["nom"] in entries]


def prop_scenes(flm, entries):
    """Sous-scene (0 = la scene) de chaque accessoire, dans l'ordre des accessoires de la vue : [metaprops] de la scene puis
    des sous-scenes, puis les objets fixes dans le meme ordre. Un figurant non attribue ne joue pas sa sous-scene : ses
    objets n'existent pas dans le film (AK-47 des gardes et telephone mural de cpr)."""
    names = [flm] + sub_scenes(flm, entries)
    scenes = [Scene(name, entries) for name in names]
    meta = [k for k, s in enumerate(scenes) for a in s.actors if is_metaprop(a)]
    fixed = [k for k, s in enumerate(scenes) for a in s.actors if is_fixed_prop(a) and a["nom"] in entries]
    return meta + fixed


def prop_rests(flm, entries):
    """Position de repos (x, y, z, cap, roulis, tangage) de chaque objet, dans l'ordre des accessoires de la vue ([metaprops]
    puis objets fixes, scene puis sous-scenes) : mots 9-11 position, 14 cap, 12 et 13 angles autour de x et de y (FUN_00a3bd10
    les copie en +0x98..+0xac ; FUN_00a3c9c0 en fait la matrice FUN_009ab3f0(mot 12, mot 13, mot 14) : rotation autour de x,
    puis de y, puis de z). Les mots 12-13 sont rarement non nuls : planche tombee de fire_leave_room_run (1,24 et 0,29 rad,
    appuyee en biais au mur dans le jeu). Verifie sur les donnees : verres sur la table de group_drinking (z 0,95), alarme au
    mur a 5 m, halteres au sol. None si tout est nul (objet tenu, sans place propre)."""
    meta, fixed = [], []
    for name in [flm] + sub_scenes(flm, entries):
        d = msh.read(name, entries)
        names = strings(d)
        for kind, size, q in records(d):
            if kind not in ACTORS or size < 60:
                continue
            ident, kindof, slot, start, label, needs = struct.unpack_from("<6I", d, q + 8)
            if kindof != 4:
                continue
            nom = names[label].lower() if label < len(names) else ""
            x, y, z, roll, pitch, cap = struct.unpack_from("<6f", d, q + 36)
            rest = [round(x, 3), round(y, 3), round(z, 3), round(cap, 4), round(roll, 4), round(pitch, 4)] if any((x, y, z, roll, pitch, cap)) else None
            if nom and not nom.endswith(".msh"):
                meta.append(rest)
            elif nom.endswith(".msh") and nom in entries:
                fixed.append(rest)
    return meta + fixed


def prop_holders(flm, entries, values=None):
    """Role (numero de role_list) qui porte chaque accessoire, dans l'ordre des accessoires de la scene : ceux de la scene
    puis ceux de chaque sous-scene. Comme le jeu (FUN_00a41360 -> FUN_00a40d40) : le noeud de depart de l'objet (type 4)
    porte aux mots 16-18 {mode, accrocher a, decrocher de} ; hors mode 1, il accroche l'objet au joueur du mot 17
    (FUN_00a3b730 -> FUN_00981a50), dont les animations le portent ensuite (-1 : objet pose, sans porteur). Mode 1 ou
    sans joueur : la regle du signal (prop_owners) pour la scene principale. None si aucun porteur connu."""
    out, offset = [], 0
    for k, name in enumerate([flm] + sub_scenes(flm, entries)):
        scene = Scene(name, entries, values if k == 0 else None)
        signals = prop_owners(name, entries, values) if k == 0 else []
        players = [a for a in scene.actors if a["joue"]]
        n = -1
        for actor in scene.actors:
            if actor["type"] != 4:
                continue
            n += 1
            # Objet sans nom ou nomme par son modele (p_reins.msh, p_stagecoach.msh) : pas un accessoire de la scene ([metaprops]).
            if not actor["nom"] or actor["nom"].endswith(".msh"):
                continue
            h = holder(scene, actor, players)
            if h is not None:
                out.append(offset + h)
            elif k == 0 and n < len(signals) and signals[n] is not None:
                out.append(signals[n])
            else:
                out.append(None)
        offset += len(players)
    return out


def role_list(flm, entries):
    """Tous les roles, comme les pantins du jeu : ceux de la scene, puis ceux de ses sous-scenes de figurants, dans l'ordre."""
    out = []
    for k, name in enumerate([flm] + sub_scenes(flm, entries)):
        players = [a for a in Scene(name, entries).actors if a["joue"]]
        for i in range(len(players)):
            out.append({"scene": name, "sous_scene": k, "joueur": i, "figurant": k > 0})
    return out


def animation_faces(steps, entries):
    """Sequences de visage des animations jouees (commandes « fe » de leur .fx) : [(debut, expression, poids, tenue)].
    Chaque commande part quand l'animation passe son image (30 par seconde, en boucle sur un trajet) ; une nouvelle
    sequence remplace la precedente (FUN_00a31bb0 libere l'ancienne)."""
    out = []
    for s in steps:
        name = s.get("animation", "")
        events = [(f, c) for f, c in fx_events(name, entries) if c == "fe" or c.startswith("fe ")] if name.endswith(".anm") else []
        if not events:
            continue
        cycle = None
        if "trajet" in s and name in entries:
            cycle = max(clip_ticks(name, entries) - 1, 1) * 0.1
        repeat = 0
        while True:
            fired = False
            for frame, command in events:
                # Une image d'evenement par 0,1 s, comme la fumee de cigarette et le flash (verifies contre les exports du
                # jeu) ; avant : image / 30, les sequences de visage partaient 3 fois trop tot.
                t = s["debut"] + frame * 0.1 + repeat * (cycle or 0)
                if t < s["fin"]:
                    fired = True
                    out.append((t, command))
            repeat += 1
            if not cycle or not fired:
                break
    faces = []
    for t, command in sorted(out):
        # La sequence d'avant s'arrete ici.
        # Les cles qui n'ont pas encore commence disparaissent (avant : tenue negative).
        faces = [(a, e, w, min(d, round(t - a, 3)), first) if a + d > t else (a, e, w, d, first) for a, e, w, d, first in faces if a < t]
        faces += [(*f, i == 0) for i, f in enumerate(fe_faces(command, round(t, 3), entries))]
    return faces


def visible(actor, begin, stop, entries=None):
    steps = actor["pas"]
    for a, b in zip(steps, steps[1:]):
        a["fin"] = min(a["fin"], b["debut"]) if b["debut"] > a["debut"] else a["fin"]
        # Animation tenue jusqu'a la suivante (2026-11-16, CODE DU JEU, tv_humour_res Choquant : telecommande absente de 0 a
        # 0,1 s) : le jeu ne change l'animation d'un personnage qu'a l'entree d'un noeud d'animation (FUN_00a439e0) ; la sortie
        # du noeud ne l'arrete pas. Une image passee dans un noeud de decision entre deux boucles de
        # sit_watch_tv_remote_idle garde donc l'animation et la piste remote_ca_ de l'objet tenu. Avant : le pas finissait a la
        # sortie du noeud, l'objet n'avait plus de piste pendant le trou (cache, regle d'avant sa 1re piste).
        # Champ "tenu" (et non "fin", qui regle le deplacement propre et les trajets dans la vue).
        if b["debut"] > a["fin"] and a["animation"].endswith(".anm") and b["animation"].endswith(".anm"):
            a["tenu"] = b["debut"]
    kept = []
    faces = actor.get("visage", [])
    envelope = [[round(t - begin, 3), e, w, d] for t, e, w, d in actor.get("visages", []) if t < stop]
    # Visage des animations (5e champ a 1) : par-dessus l'humeur de la scene tant que la sequence joue.
    if entries is not None:
        # 5e champ : 1 debut de sequence (montee de 200 ms), 2 cle suivante de la meme sequence (sans nouvelle montee).
        for t, e, w, d, first in animation_faces(steps, entries):
            if t < stop and t + d > begin:
                envelope.append([round(t - begin, 3), e, w, d, 1 if first else 2])
        envelope.sort(key=lambda x: x[0])
    for s in steps:
        # On garde le pas en cours au debut de la prise : il donne la pose de depart.
        if s["animation"].endswith(".anm") and s["debut"] < stop and s.get("tenu", s["fin"]) > begin:
            step = {**s, "debut": round(s["debut"] - begin, 3), "fin": round(s["fin"] - begin, 3)}
            if "tenu" in s:
                step["tenu"] = round(s["tenu"] - begin, 3)
            # Expression du visage en cours au debut du pas (posee juste avant, au meme instant).
            if any(t * TICK <= s["debut"] + TICK for t in actor.get("sans_ombre", [])):
                step["sans_ombre"] = True
            face = [e for t, e in faces if t <= s["debut"] + TICK]
            if face and not face[-1].startswith("0:"):
                step["visage"] = face[-1]
            kept.append(step)
    if kept and envelope:
        kept[0]["visages"] = envelope
    # Animations finies avant la prise (6 dernieres) : la vue y cherche la derniere matrice des morceaux d'objet qu'une
    # animation de la prise ne pilote pas (le jeu la garde, FUN_00a46cf0 -> FUN_0097e3c0). heli_transport_int : la
    # carlingue posee par heli_trans_close_door (-6,6 s) ; sans cela, place de repos 7,8 m plus loin jusqu'a 3,9 s.
    # Une entree par suite d'animations identiques (la derniere), 8 suites au plus : une attente repetee (slack_idle x 6)
    # ne doit pas cacher l'animation d'avant qui posait le morceau.
    before = []
    for s in steps:
        if s["animation"].endswith(".anm") and s.get("tenu", s["fin"]) <= begin:
            if before and before[-1]["animation"] == s["animation"]:
                before[-1] = s
            else:
                before.append(s)
    before = before[-8:]
    if kept and before:
        kept[0]["avant"] = [{k: v for k, v in s.items() if k in ("animation", "position", "cap", "deplacement", "decalage", "emplacement", "trajet")}
                            | {"debut": round(s["debut"] - begin, 3), "fin": round(s["fin"] - begin, 3)} for s in before]
    return kept


# Simulations deja faites (chargement plus rapide, 2026-11-11) : la meme scene avec la meme distribution, les memes
# reglages et la meme duree donne toujours le meme deroulement ; un costume, un maquillage ou une star changes ne le
# changent pas, mais la vue recalculait tout (2 a 8 s par scene). Les conteneurs que la simulation remplit (animaux,
# porteurs, emplacements, commandes) sont gardes avec le resultat et recopies ; chaque appel recoit sa propre copie.
_SIMULATIONS = collections.OrderedDict()


def cast_timeline(flm, entries, cast, limit=1500, values=None, length=None, animals=None, carriers=None, places=None, commands=None):
    """Voir _cast_timeline (meme resultat, garde en memoire)."""
    remplis = [c for c in (animals, carriers, places, commands) if c is not None]
    if any(remplis):
        # Conteneurs deja remplis : cas non prevu, on calcule sans memoire.
        return _cast_timeline(flm, entries, cast, limit, values, length, animals, carriers, places, commands)
    cle = json.dumps([flm, list(cast), limit, values, length, [c is not None for c in (animals, carriers, places, commands)]], sort_keys=True, default=str)
    if cle not in _SIMULATIONS:
        # Sur le disque (memoire_disque : premiere ouverture apres un redemarrage), sinon la simulation.
        garde = memoire_disque.lire_objet("simulation", cle)
        if garde is None:
            boites = [[] if animals is not None else None, {} if carriers is not None else None, {} if places is not None else None, {} if commands is not None else None]
            garde = (_cast_timeline(flm, entries, cast, limit, values, length, *boites), boites)
            memoire_disque.ecrire_objet("simulation", cle, garde)
        _SIMULATIONS[cle] = garde
        while len(_SIMULATIONS) > 40:
            _SIMULATIONS.popitem(last=False)
    _SIMULATIONS.move_to_end(cle)
    resultat, boites = copy.deepcopy(_SIMULATIONS[cle])
    for cible, source in zip((animals, carriers, places, commands), boites):
        if cible is not None:
            cible.extend(source) if isinstance(cible, list) else cible.update(source)
    return resultat


def _cast_timeline(flm, entries, cast, limit=1500, values=None, length=None, animals=None, carriers=None, places=None, commands=None):
    """Deroulement de la prise visible pour une distribution : cast = numero de role de chaque acteur (role_list).

    Renvoie (pas de chaque acteur dans l'ordre de cast, duree, pistes du decor, camera). Les figurants jouent leur
    sous-scene en meme temps que la scene, avec leur propre graine (FUN_00976370 : +1000 par sous-scene).
    """
    roles = role_list(flm, entries)
    # Le jeu mesure la prise avec ai_ended_by_user a 1 (FUN_00977590).
    values = {"ai_ended_by_user": 1.0, **(values or {})}
    wanted = {}
    for order, r in enumerate(cast):
        if 0 <= r < len(roles):
            wanted.setdefault(roles[r]["sous_scene"], {})[roles[r]["joueur"]] = order
    names = sub_scenes(flm, entries)

    def build(ended):
        # Toutes les sous-scenes jouent avec la scene (FUN_00977c80), memes si leur figurant n'est pas distribue (pantin
        # en jeu) : leurs conditions action / take_end sont synchronisees avec celles de la scene (FUN_00975cf0).
        scene = Scene(flm, entries, {**values, "ai_ended_by_user": ended}, set(wanted.get(0, {})))
        subs = {}
        for k, name in enumerate(names, 1):
            sub = Scene(name, entries)
            sub.seed = 1000 * k
            scene.adopt(sub)
            subs[k] = sub
        # Equipe de tournage (<decor>_crew_00.flm, FUN_005b4d40) : elle joue avec la scene, invisible dans le film, mais
        # ses conditions (action, take_end...) sont synchronisees avec celles de la scene. Verifie au debogueur
        # (003_fire_keeping_low) : "action" n'est liberee qu'au tick 194, quand l'equipe est prete (clap, realisateur), pas
        # au tick 31 ou les acteurs sont en place ; les effets lances avant ont donc ~17 s a la prise.
        # Seul son role avant la prise est verifie : apres, la vue ne lit pas la duree des plans de camera tenus (.cam) et
        # l'equipe n'y atteindrait jamais take_end (decor 040 : prise sans fin) ; elle est donc retiree au debut de la prise
        # (Scene.step), la fin de prise restant celle d'avant.
        crew = flm[:3] + "_crew_00.flm"
        if crew in entries and crew != flm:
            scene.crew = Scene(crew, entries)
            scene.adopt(scene.crew)
        return scene, subs

    # FUN_00977590 mesure la prise avec ai_ended_by_user a 1 (variable globale : pour les sous-scenes aussi), puis remet
    # la valeur d'avant (0) : en jeu, les figurants la voient a 0 jusqu'a ce que la scene principale la pose, a la fin.
    scene, _ = build(values["ai_ended_by_user"])
    scene.run(limit + (length or 0))
    start, end = scene.take or (0, scene.tick)
    if length:
        end = start + length
    begin, stop = start * TICK, end * TICK
    out = [[] for _ in cast]
    groups = {0: scene}
    if wanted.keys() - {0}:
        playback, subs = build(0.0)
        playback.play(end + 1, ended_at=end)
        groups.update({k: subs[k] for k in wanted if k})
    for k, group in groups.items():
        for actor in group.actors:
            if actor["joue"] and actor["rang"] in wanted.get(k, {}):
                out[wanted[k][actor["rang"]]] = visible(actor, begin, stop, entries)
                # Regards : [debut, cible, duree (s), drapeaux], cible = {"role": numero du role regarde} ou {"point": xyz}.
                looks = []
                for tick, target, duration, flags in actor.get("regards", []):
                    if tick * TICK >= stop:
                        continue
                    if target is None:
                        aim = None
                    elif target[0] == "point":
                        aim = {"point": [round(v, 4) for v in target[1]]}
                    else:
                        person = target[1]
                        place = wanted.get(k, {}).get(person.get("rang")) if person.get("rang") is not None else None
                        if place is None:
                            continue
                        aim = {"role": cast[place]}
                    looks.append([round(tick * TICK - begin, 3), aim, duration / 1000, flags])
                looks.sort(key=lambda x: x[0])  # le delai peut changer l'ordre des regards
                if looks and out[wanted[k][actor["rang"]]]:
                    out[wanted[k][actor["rang"]]][0]["regards"] = looks
                # Altitude globale suivie ou non (use_global_altitude_on / _off) : [[debut, vrai/faux], ...].
                if actor.get("altitude") and out[wanted[k][actor["rang"]]]:
                    out[wanted[k][actor["rang"]]][0]["altitude"] = [[round(tick * TICK - begin, 3), on] for tick, on in actor["altitude"]]
    if animals is not None:
        # Objets animes comme des acteurs (animaux) : numero d'accessoire ([metaprops] de la scene puis des sous-scenes).
        offsets, at = {}, 0
        for k, name in enumerate([flm] + sub_scenes(flm, entries)):
            offsets[k] = at
            at += sum(map(is_metaprop, (groups[k] if k in groups else Scene(name, entries)).actors))
        # Objets fixes (nommes par leur modele : soucoupe p_flyingsaucers_crane de 037_miniature_saucer) : memes noeuds
        # propres, numerotes apres tous les [metaprops], dans l'ordre des scenes (comme prop_indices / fixed_props).
        fixed_at, fixed = {}, at
        for k, name in enumerate([flm] + sub_scenes(flm, entries)):
            fixed_at[k] = fixed
            fixed += sum(1 for a in (groups[k] if k in groups else Scene(name, entries)).actors if is_fixed_prop(a) and a["nom"] in entries)
        for k, group in groups.items():
            numbered = [(offsets[k] + n, a) for n, a in enumerate(a for a in group.actors if is_metaprop(a))]
            numbered += [(fixed_at[k] + n, a) for n, a in enumerate(a for a in group.actors if is_fixed_prop(a) and a["nom"] in entries)]
            for number, actor in numbered:
                steps = visible(actor, begin, stop, entries) if actor["pas"] else []
                if not steps:
                    # Derniere animation finie avant la prise : l'objet garde sa derniere pose (le jeu garde la derniere
                    # matrice, FUN_0097e3c0). heli_rappel_out : la 1re corde finit heli_trans_pilot_rapp_idle (place 1) a
                    # 47,8 s, la prise commence a 48,8 s ; sans ce pas elle revenait a sa place de repos.
                    done = [s for s in actor["pas"] if s["animation"].endswith(".anm") and s["debut"] < begin]
                    if done:
                        last = done[-1]
                        steps = [{**last, "debut": round(last["debut"] - begin, 3), "fin": round(last["fin"] - begin, 3)}]
                if steps:
                    if actor.get("altitude"):
                        steps[0] = {**steps[0], "altitude": [[round(tick * TICK - begin, 3), on] for tick, on in actor["altitude"]]}
                    animals.append({"objet": number, "pas": steps})
    if carriers is not None:
        # Porteur de chaque accessoire au fil de la prise : [(debut, ("role", numero global) | ("objet", numero) | None)].
        offsets, at, role_at = {}, 0, {}
        for k, name in enumerate([flm] + sub_scenes(flm, entries)):
            offsets[k] = at
            at += sum(map(is_metaprop, (groups[k] if k in groups else Scene(name, entries)).actors))
        for r, info in enumerate(roles):
            role_at[(info["sous_scene"], info["joueur"])] = r
        # Objets fixes : numerotes apres tous les [metaprops], comme ci-dessus.
        fixed_at, fixed = {}, at
        for k, name in enumerate([flm] + sub_scenes(flm, entries)):
            fixed_at[k] = fixed
            fixed += sum(1 for a in (groups[k] if k in groups else Scene(name, entries)).actors if is_fixed_prop(a) and a["nom"] in entries)
        for k, group in groups.items():
            props = [a for a in group.actors if is_metaprop(a)]
            def ref(person):
                if person is None:
                    return None
                if person.get("rang") is not None and person["type"] == 0:
                    return ("role", role_at.get((k, person["rang"])))
                return ("objet", offsets[k] + props.index(person)) if person in props else None
            fixes = [a for a in group.actors if is_fixed_prop(a) and a["nom"] in entries]
            for number, actor in [(offsets[k] + n, a) for n, a in enumerate(props)] + [(fixed_at[k] + n, a) for n, a in enumerate(fixes)]:
                # Un accrochage ne decroche pas le porteur precedent (seul "decrocher de" le fait) : l'objet peut etre porte
                # par plusieurs personnages a la fois, chacun l'animant par les pistes de ses animations. 4_car_pull_up : la
                # voiture est accrochee au passager, au conducteur et aux deux passagers arriere ; seul le conducteur a ses
                # pistes, et elle avance en jeu. Evenement : (debut, dernier accroche, tous les porteurs).
                events, holder, held = [], None, []
                for tick, attach, detach in actor.get("accroches", []):
                    if detach is not None and holder is detach:
                        holder = None
                    if detach is not None:
                        held = [h for h in held if h is not detach]
                    if attach is not None:
                        holder = attach
                        if not any(h is attach for h in held):
                            held.append(attach)
                    events.append((round(tick * TICK - begin, 3), ref(holder), [r for r in map(ref, held) if r is not None]))
                # Objet fixe : seulement s'il a plusieurs porteurs a la fois (diligence de 035_coach_pull_up, accrochee par trois
                # noeuds de suite au passager gauche, au passager droit puis au conducteur, seul a avoir la piste de la caisse), ou
                # des porteurs successifs PENDANT la prise (036_coach_two_enter : lachee par le role 2, prise a 2,8 s par le role 1,
                # qui referme la portiere ; ceux d'avant la prise ne comptent pas, 035_coach_conversation) ; avec un seul porteur,
                # celui du noeud de depart suffit (fixed_props).
                ends = [x[0] for x in events[1:]] + [stop - begin]
                during = {p for (start, _, h), end in zip(events, ends) if end > max(start, 0) and start < stop - begin for p in h}
                if events and (number < at or any(len(h) > 1 for _, _, h in events) or len(during) > 1):
                    carriers[number] = events
    if places is not None:
        # Places donnees par la commande "pos:" : {numero d'accessoire : [(debut, [x, y, z, cap, roulis, tangage])]}.
        offsets, at = {}, 0
        for k, name in enumerate([flm] + sub_scenes(flm, entries)):
            offsets[k] = at
            at += sum(map(is_metaprop, (groups[k] if k in groups else Scene(name, entries)).actors))
        for k, group in groups.items():
            for n, actor in enumerate(a for a in group.actors if is_metaprop(a)):
                if actor.get("places"):
                    places[offsets[k] + n] = [(round(tick * TICK - begin, 3), place) for tick, place in actor["places"] if tick * TICK < stop]
    if commands is not None:
        # Commandes executees par chaque accessoire : {numero d'accessoire : [(debut, texte)]} (avant la fin de la prise).
        offsets, at = {}, 0
        for k, name in enumerate([flm] + sub_scenes(flm, entries)):
            offsets[k] = at
            at += sum(map(is_metaprop, (groups[k] if k in groups else Scene(name, entries)).actors))
        for k, group in groups.items():
            for n, actor in enumerate(a for a in group.actors if is_metaprop(a)):
                if actor.get("commandes"):
                    commands[offsets[k] + n] = [(round(tick * TICK - begin, 3), text) for tick, text in actor["commandes"] if tick * TICK < stop]
    return out, round(stop - begin, 3), set_steps(scene, begin, stop), camera_track(scene, begin, stop)


def timeline(flm, entries, limit=1500, values=None, roles=None, length=None):
    """Les premiers roles distribues (roles : leur nombre) : voir cast_timeline."""
    count = roles if roles is not None else len(role_list(flm, entries))
    tl, duration, steps, shots = cast_timeline(flm, entries, list(range(count)), limit, values, length)
    return [p for p in tl], duration, steps, shots


if __name__ == "__main__":
    from analyse_lib import pak_entries
    e = pak_entries()
    for name in sys.argv[1:]:
        scene = Scene(name, e)
        ticks = scene.run()
        print("==", name, "noeuds", len(scene.nodes), "images", ticks, "soit", ticks * TICK, "s")
        for actor in scene.actors:
            if actor["joue"]:
                print(" acteur, pas", len(actor["pas"]))
                for s in actor["pas"][:40]:
                    print("  ", s["debut"], s["fin"], s["animation"], [round(v, 2) for v in s["position"]], round(s["cap"], 2), "trajet" if "trajet" in s else "")
