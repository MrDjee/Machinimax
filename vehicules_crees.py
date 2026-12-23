"""Vehicules des scenes creees (Scene Creator, etape 7, 2026-12-22) : ou ils sont a chaque instant, qui les conduit, qui est dedans.

Dans le jeu, un vehicule n'a pas de trajet a lui : ce sont les animations des personnages (le conducteur d'abord) qui portent une piste
de sa carrosserie (carbody_ca_...), lue dans le repere du personnage (FUN_00a46cf0). Mesure sur les 454 animations concernees : posee
sur le modele, cette piste donne toujours une voiture droite et au sol. D'ou, dans les deux sens (matrices, S = piste x repos^-1) :
    place du vehicule = place du personnage x S          (geste qui le conduit : demarrer, freiner, cascade)
    place du personnage = place du vehicule x S^-1       (monter, etre assis dedans, descendre)
Trajet d'un vehicule : INVENTION DU LOGICIEL (acceleration, freinage, roues qui tournent et braquent) ; ses passagers le suivent.

Un vehicule de la scene : {espece "vehicule", mesh, nom, position [x, y] (milieu de la carrosserie), angle (ou il regarde), hauteur?
(m au-dessus du sol, engins volants), rotors? ("oui" / "non"), blocs}. Ses blocs : trajet {points, vitesse (m/s), arriere, lance, file,
hauteur?, passagers}, attente, animation propre (portes, rotors).
"""
import bisect, math, struct
import numpy as np

AVANT = {"carbody": -math.pi / 2, "vanbody": -math.pi / 2, "heli_body": math.pi / 2, "stagecoach": 0.0}   # avant du modele, dans son repere
ACCELERE, FREINE = 3.0, 4.5            # m/s2 (choisis : depart et arret francs, sans crissement)
VITESSES = (0.5, 60.0)                 # m/s
VITESSE = 8.0                          # par defaut : 29 km/h
MONTEE = 2.0                           # m/s, decollage sur place
BRAQUE_MAX = math.radians(35)
HAUTEUR_MAX = 60.0
PAS = 0.1
ROTORS = ("heli_rotors_start.anm", "heli_rotors_idle.anm", "heli_rotors_stop.anm")
_FICHES, _COQUES = {}, {}


def fiche(mesh, entries):
    """Ce qu'il faut savoir d'un modele de vehicule, None si ce n'en est pas un : {coque, noeud, avant, centre, boite, roues, vole, rotors}."""
    import acteurs
    mesh = mesh.lower()
    if mesh not in _FICHES:
        out = None
        try:
            lus = acteurs.prop_nodes(mesh, entries)
            d, lots, index, repos, noms = lus
            n = acteurs.placed_node(mesh, entries, lus)
            cle = noms[n][:-4] if n is not None and n < len(noms) else None
            if cle in AVANT:
                sommets = lambda k: np.concatenate([b["positions"] for b, i in zip(lots, index) if i == k])
                corps = sommets(n)
                bas, haut = corps.min(0)[:2], corps.max(0)[:2]
                roues = []
                for i, nom in enumerate(noms[:min(len(repos), 30)]):
                    if "wheel" in nom and i in index:
                        r = sommets(i)
                        roues.append([i, *[round(float(v), 4) for v in repos[i][:3, 3]], round(float(r[:, 2].max() - r[:, 2].min()) / 2, 4), bool(nom.startswith(("fl", "fr")))])
                centre = [float(v) for v in (bas + haut) / 2]
                devant = [q for q in roues if q[5]]
                derriere = [q for q in roues if not q[5]]
                empattement = abs(devant[0][1 + (cle != "stagecoach")] - derriere[0][1 + (cle != "stagecoach")]) if devant and derriere else 3.0
                out = {"coque": cle, "noeud": n, "avant": AVANT[cle], "centre": centre, "boite": [bas.tolist(), haut.tolist()], "roues": roues, "empattement": empattement,
                       "vole": cle == "heli_body", "rotors": any("rotor" in x for x in noms)}
        except (KeyError, ValueError, IndexError, TypeError, struct.error):
            out = None
        _FICHES[mesh] = out
    return _FICHES[mesh]


def coque(nom, mesh, entries):
    """Place du modele dans le repere de celui qui joue l'animation, a chaque pose (tableau n x 4 x 4) ; None sans piste ou piste abimee."""
    import acteurs, msh
    cle = nom, mesh.lower()
    if cle not in _COQUES:
        out = None
        try:
            _, _, _, repos, noms = acteurs.prop_nodes(mesh, entries)
            n = acteurs.placed_node(mesh, entries)
            piste = (acteurs.anm_extras(msh.read(nom, entries)) or {}).get(noms[n])
            if piste is not None:
                places, angles = piste
                out = np.zeros((len(places), 4, 4))
                for f in range(len(places)):
                    out[f, :3, :3], out[f, :3, 3], out[f, 3, 3] = acteurs.euler(angles[f]), places[f], 1.0
                out = out @ np.linalg.inv(repos[n])
                if not np.isfinite(out).all() or np.abs(out).max() > 500:
                    out = None
        except (KeyError, ValueError, IndexError, TypeError, struct.error):
            out = None
        if len(_COQUES) > 1500:
            _COQUES.clear()
        _COQUES[cle] = out
    return _COQUES[cle]


def matrice(x, y, z, cap):
    c, s = math.cos(cap), math.sin(cap)
    return np.array([[c, -s, 0.0, x], [s, c, 0.0, y], [0.0, 0.0, 1.0, z], [0.0, 0.0, 0.0, 1.0]])


def plan(m):
    """(x, y, z, cap) d'une matrice."""
    return float(m[0, 3]), float(m[1, 3]), float(m[2, 3]), math.atan2(m[1, 0], m[0, 0])


def meler(a, b, k):
    """Entre deux matrices rigides : melange, puis axes remis d'equerre."""
    if k <= 0:
        return a
    if k >= 1:
        return b
    m = a + (b - a) * k
    x = m[:3, 0] / (np.linalg.norm(m[:3, 0]) or 1.0)
    y = m[:3, 1] - x * (x @ m[:3, 1])
    y /= np.linalg.norm(y) or 1.0
    m[:3, 0], m[:3, 1], m[:3, 2] = x, y, np.cross(x, y)
    return m


def a_la_pose(s, k):
    """S a la fraction k de l'animation."""
    f = min(max(k, 0.0), 1.0) * (len(s) - 1)
    i = min(int(f), max(len(s) - 2, 0))
    return meler(s[i], s[min(i + 1, len(s) - 1)], f - i)


def avance(s, deplacement):
    """Vrai si l'animation fait avancer le vehicule (plus de 5 cm) : sa piste, plus le deplacement propre de celui qui la joue."""
    fin = s[-1] if deplacement is None else matrice(deplacement[0], deplacement[1], 0.0, deplacement[3]) @ s[-1]
    return float(np.linalg.norm(fin[:3, 3] - s[0][:3, 3])) > 0.05


def creer(numero, acteur, entries, decor):
    return Vehicule(numero, acteur, entries, decor)


# Modele que le jeu n'a pas (mod retire) : il ne bouge pas et personne n'y monte.
INCONNU = {"coque": None, "noeud": 0, "avant": 0.0, "centre": [0.0, 0.0], "boite": [[-1.0, -1.0], [1.0, 1.0]], "roues": [], "empattement": 3.0, "vole": False, "rotors": False}


class Vehicule:
    """Un vehicule pendant le deroulement (memes champs que scenes_creees.Joueur, dont jouer se sert) : cles [(instant, matrice)]."""
    espece = "vehicule"

    def __init__(self, numero, acteur, entries, decor):
        self.numero, self.acteur, self.entries, self.decor = numero, acteur, entries, decor
        self.fiche = fiche(acteur["mesh"], entries) or INCONNU
        self.t, self.rang, self.steps, self.bord = acteur.get("debut") or 0.0, 0, [], None
        self.voyages = []       # instants d'arrivee : trajets, puis gestes du conducteur qui le font avancer
        self.traces = {}        # bloc : chemin suivi par le milieu de la carrosserie
        self.pret = self.t      # instant ou le dernier passager est monte ou descendu
        self.vitesse, self.gestes, self.roulages, self.propres = 0.0, [], [], []
        self.h = acteur.get("hauteur") or 0.0
        self.poser(*acteur["position"], math.radians(acteur.get("angle") or 0))
        self.cles = [(self.t, self.m)]

    # ----- Place : (x, y) du milieu de la carrosserie, cap = ou il regarde ; m = place du modele -----
    def poser(self, x, y, cap):
        f = self.fiche
        self.x, self.y, self.cap, tour = x, y, cap, cap - f["avant"]
        c, s, (cx, cy) = math.cos(tour), math.sin(tour), f["centre"]
        self.m = matrice(x - c * cx + s * cy, y - s * cx - c * cy, self.h, tour)

    def relire(self):
        """x, y, cap, h d'apres la matrice."""
        (cx, cy), m = self.fiche["centre"], self.m
        self.x, self.y = float(m[0, 0] * cx + m[0, 1] * cy + m[0, 3]), float(m[1, 0] * cx + m[1, 1] * cy + m[1, 3])
        self.cap, self.h = math.atan2(m[1, 0], m[0, 0]) + self.fiche["avant"], float(m[2, 3])

    def fini(self):
        return self.rang >= len(self.acteur["blocs"])

    def lieu(self, t):
        i = bisect.bisect_right(self.cles, t, key=lambda c: c[0])
        if i <= 0:
            return self.cles[0][1]
        if i >= len(self.cles):
            return self.cles[-1][1]
        (t0, a), (t1, b) = self.cles[i - 1], self.cles[i]
        return meler(a, b, (t - t0) / (t1 - t0) if t1 > t0 else 1.0)

    def place(self, t):
        m, (cx, cy) = self.lieu(t), self.fiche["centre"]
        return [float(m[i, 0] * cx + m[i, 1] * cy + m[i, 3]) for i in (0, 1)]

    def bouge(self, a, b):
        """Vrai si le vehicule bouge entre ces deux instants."""
        m = self.lieu(a)
        return any(np.abs(q - m).max() > 2e-3 for t, q in self.cles if a < t < b) or np.abs(self.lieu(b) - m).max() > 2e-3

    def a_l_arret(self, t):
        """Premier instant a partir de t ou il ne bouge plus (d'apres ce qui est deja deroule)."""
        for (_, a), (t1, b) in zip(self.cles, self.cles[1:]):
            if t1 <= t + 1e-6:
                continue
            if np.abs(b - a).max() > 2e-3:
                t = t1
            elif t1 - t > PAS * 1.5:
                break
        return t

    def lien(self, nom):
        """Champ "attache" des pas d'un geste joue dans ce vehicule ou a cote (attacher)."""
        import scenes_creees as sc
        _, dedans, reste, _ = sc.catalogue()["fiches"][nom]["h"]
        s = coque(nom, self.acteur["mesh"], self.entries)
        return {"v": self.numero, "nom": nom, "dedans": (dedans, reste), "h": self.h - float(s[0][2, 3]) if s is not None else 0.0}

    def sauter(self, avant, cote, tour):
        c, s = math.cos(self.cap), math.sin(self.cap)
        self.poser(self.x + c * avant - s * cote, self.y + s * avant + c * cote, self.cap + math.radians(tour))
        self.cle(self.t, self.m)

    def contourner(self, p, q):
        """Points de passage pour aller a pied de p a q sans traverser le vehicule : un ou deux de ses coins, a 50 cm (choisi)."""
        (x0, y0), (x1, y1) = self.fiche["boite"]
        inverse = np.linalg.inv(self.m)
        local = lambda a: tuple((inverse @ np.array([a[0], a[1], 0.0, 1.0]))[:2])
        monde = lambda a: [round(float(v), 3) for v in (self.m @ np.array([a[0], a[1], 0.0, 1.0]))[:2]]
        a, b = local(p), local(q)

        def libre(u, v):
            # Segment contre la carrosserie, retrecie de 5 cm (methode des bandes).
            t0, t1 = 0.0, 1.0
            for i, (bas, haut) in enumerate(((x0 + 0.05, x1 - 0.05), (y0 + 0.05, y1 - 0.05))):
                d = v[i] - u[i]
                if abs(d) < 1e-9:
                    if bas < u[i] < haut:
                        continue
                    return True
                lo, hi = sorted(((bas - u[i]) / d, (haut - u[i]) / d))
                t0, t1 = max(t0, lo), min(t1, hi)
            return t0 >= t1
        if libre(a, b):
            return []
        coins = [(x, y) for x in (x0 - 0.5, x1 + 0.5) for y in (y0 - 0.5, y1 + 0.5)]
        voies = [(c,) for c in coins] + [(c, d) for c in coins for d in coins if c != d]
        bonnes = [w for w in voies if all(libre(u, v) for u, v in zip((a, *w), (*w, b)))]
        if not bonnes:
            return []
        return [monde(c) for c in min(bonnes, key=lambda w: sum(math.dist(u, v) for u, v in zip((a, *w), (*w, b))))]

    def cle(self, t, m):
        if self.cles and t <= self.cles[-1][0] + 1e-6:
            self.cles[-1] = (self.cles[-1][0], m)
        else:
            self.cles.append((t, m))

    def patienter(self, bloc, jusque, fondu=0.0):
        if jusque > self.t:
            if jusque > self.t + 0.01:
                self.vitesse = 0.0
            self.t = jusque
            self.cle(jusque, self.m)

    # ----- Mouvements -----
    def rouler(self, bloc, suivant=None):
        """Trajet : la meme courbe que pour un personnage, parcourue en accelerant puis en freinant ; suivant : bloc d'apres, s'il roule aussi."""
        import scenes_creees as sc
        points = [p for p in bloc["points"] if math.dist(p, (self.x, self.y)) > 0.05]
        h0, h1 = self.h, bloc.get("hauteur", self.h) if self.fiche["vole"] else self.h
        t0, sens = self.t, math.pi if bloc.get("arriere") else 0.0
        if not points:
            if abs(h1 - h0) < 0.05:
                return False
            # Sur place : monte ou descend, doucement au depart et a l'arrivee.
            duree = max(1.5 * abs(h1 - h0) / MONTEE, 1.0)
            n = math.ceil(duree / PAS)
            for i in range(1, n + 1):
                k = i / n
                self.h = h0 + (h1 - h0) * k * k * (3 - 2 * k)
                self.poser(self.x, self.y, self.cap)
                self.cle(t0 + duree * k, self.m)
            self.t, self.vitesse = t0 + duree, 0.0
            self.voyages.append(self.t)
            return True
        lignes = []
        trace = self.traces[bloc["id"]] = []
        for p in sc.courbes((self.x, self.y), points, self.cap + sens):
            lignes += [sc._bezier(p, i / 40) for i in range(1 if lignes else 0, 41)]
        trace += [[round(x, 3), round(y, 3)] for x, y in lignes[::4]]
        cum = [0.0]
        for a, b in zip(lignes, lignes[1:]):
            cum.append(cum[-1] + math.dist(a, b))
        long, v = max(cum[-1], 0.01), bloc["vitesse"]
        # Vitesse au depart et a l'arrivee : 0, sauf deja lance, sans arret, ou trajet qui en suit un autre dans le meme sens.
        va = v if bloc.get("lance") and not self.vitesse else min(self.vitesse, v)
        enchaine = suivant is not None and suivant.get("type") == "trajet" and suivant.get("points") and bool(suivant.get("arriere")) == bool(bloc.get("arriere")) and not suivant.get("passagers")
        vb = v if bloc.get("file") else min(v, suivant["vitesse"]) if enchaine else 0.0
        d1, d2 = max(0.0, (v * v - va * va) / (2 * ACCELERE)), max(0.0, (v * v - vb * vb) / (2 * FREINE))
        if d1 + d2 > long:
            # Trop court pour atteindre la vitesse demandee : on freine avant ; vitesse d'arrivee impossible : baissee.
            v = math.sqrt(max((2 * ACCELERE * FREINE * long + FREINE * va * va + ACCELERE * vb * vb) / (ACCELERE + FREINE), 0.01))
            v = max(v, va, 0.3)
            vb = min(vb, v)
            d1, d2 = max(0.0, (v * v - va * va) / (2 * ACCELERE)), max(0.0, (v * v - vb * vb) / (2 * FREINE))
            if d1 + d2 > long:
                d1, d2 = 0.0, long
        t1 = (v - va) / ACCELERE if d1 > 0 else 0.0
        t3 = 2 * d2 / max(v + vb, 0.05)
        t2 = max(0.0, long - d1 - d2) / v
        duree = max(t1 + t2 + t3, 0.1)
        frein = (v - vb) / t3 if t3 > 0 else 0.0

        def fait(t):
            if t <= t1:
                return va * t + ACCELERE * t * t / 2
            if t <= t1 + t2:
                return d1 + v * (t - t1)
            u = min(t - t1 - t2, t3)
            return d1 + v * t2 + v * u - frein * u * u / 2

        n, roues, avant, i = max(1, math.ceil(duree / PAS)), [[round(t0, 3), 0.0, 0.0]], None, 0
        cap = self.cap
        for k in range(1, n + 1):
            t = duree * k / n
            s = long if k == n else min(long, fait(t))
            while i < len(cum) - 2 and cum[i + 1] < s:
                i += 1
            u = (s - cum[i]) / max(cum[i + 1] - cum[i], 1e-6)
            a, b = lignes[i], lignes[i + 1]
            x, y = a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u
            # Cap : la tangente, prise un peu avant et un peu apres pour ne pas marquer chaque petit segment de la courbe.
            j0, j1 = max(0, i - 1), min(len(lignes) - 1, i + 2)
            vise = math.atan2(lignes[j1][1] - lignes[j0][1], lignes[j1][0] - lignes[j0][0]) - sens
            tour, ds = sc._ecart_angle(vise, cap), s - (avant or 0.0)
            cap, avant = cap + tour, s
            q = k / n
            self.h = h0 + (h1 - h0) * q * q * (3 - 2 * q)
            self.poser(x, y, cap)
            self.cle(t0 + t, self.m)
            braque = math.atan(self.fiche["empattement"] * tour / ds) if ds > 0.02 else math.radians(roues[-1][2])
            braque = max(-BRAQUE_MAX, min(BRAQUE_MAX, braque)) * (-1 if sens else 1)
            roues.append([round(t0 + t, 3), round(-s if sens else s, 3), round(math.degrees(braque), 1)])
        self.cap = math.atan2(math.sin(cap), math.cos(cap))
        self.roulages.append(roues)
        self.t, self.vitesse = t0 + duree, vb
        self.voyages.append(self.t)
        return True

    def animer(self, bloc, nom, duree, boucle):
        """Animation propre (portes, rotors, vol) : ses morceaux, et sa place si sa carrosserie a une piste."""
        import flm
        s, tour, t0 = coque(nom, self.acteur["mesh"], self.entries), max((flm.clip_ticks(nom, self.entries) - 1) * 0.1, 0.1), self.t
        self.propres.append({"debut": round(t0, 3), "fin": round(t0 + duree, 3), "animation": nom, **({"boucle": True} if boucle else {})})
        if s is not None and avance(s, None):
            depart, inverse, n = self.m, np.linalg.inv(s[0]), max(1, math.ceil(min(duree, tour) / PAS))
            for i in range(1, n + 1):
                t = min(duree, tour) * i / n
                self.m = depart @ inverse @ a_la_pose(s, t / tour)
                self.cle(t0 + t, self.m)
            self.relire()
        self.t = t0 + duree
        self.vitesse = 0.0
        self.cle(self.t, self.m)

    def conduire(self, j, premier):
        """Suit les pas du personnage j (depuis le rang `premier`) : place du vehicule = place du personnage x piste."""
        import scenes_creees as sc
        for pas in j.steps[premier:]:
            s = coque(pas["animation"], self.acteur["mesh"], self.entries)
            if s is None or not pas.get("attache"):
                continue
            pas["attache"]["conduit"] = True
            self.patienter(None, pas["debut"])
            duree, tour = pas["fin"] - pas["debut"], pas["attache"]["tour"]
            n, h = max(1, math.ceil(duree / PAS)), pas["attache"].get("h", 0.0)
            for i in range(n + 1):
                k = i / n
                if "trajet" in pas:
                    x, y, cap = sc.sur_trajet(pas["trajet"], k)
                    phase = ((pas.get("image", 0) / 30 + duree * k * pas.get("vitesse", 1)) / tour) % 1.0
                else:
                    x, y, cap = sc._lieu(pas, k)
                    phase = min(1.0, duree * k / tour)
                self.m = matrice(x, y, h, cap) @ a_la_pose(s, phase)
                self.cle(pas["debut"] + duree * k, self.m)
            self.t = max(self.t, pas["fin"])
            self.relire()
            self.vitesse = 0.0
        self.voyages.append(self.t)

    # ----- Pour la vue -----
    def rail(self, sol):
        """Place a chaque instant, hauteur du decor comprise : [t, x, y, z, cap] ou, s'il penche, [t, 12 nombres (4 colonnes)]."""
        out, garde = [], None
        for t, m in self.cles:
            z = sol(*self._milieu(m))
            if m[2, 2] > 0.9999:
                x, y, h, cap = plan(m)
                ligne = [round(x, 4), round(y, 4), round(h + z, 4), round(cap, 5)]
            else:
                q = m.copy()
                q[2, 3] += z
                ligne = q[:3, :4].T.ravel().round(4).tolist()
            # A l'arret : seulement le premier et le dernier instant.
            if len(out) > 1 and out[-1][1:] == ligne and out[-2][1:] == ligne:
                out[-1][0] = round(t, 3)
            else:
                out.append([round(t, 3), *ligne])
        return out

    def _milieu(self, m):
        cx, cy = self.fiche["centre"]
        return float(m[0, 0] * cx + m[0, 1] * cy + m[0, 3]), float(m[1, 0] * cx + m[1, 1] * cy + m[1, 3])

    def morceaux(self, duree):
        """(pas des portieres, roues, rotors : le dernier commence qui anime un morceau l'emporte ; masque des rotors flous)."""
        pas, masque = list(self.propres), []
        if self.fiche["rotors"]:
            depart, tourne, arret = ROTORS
            for p in self.propres:
                if p["animation"] == tourne:
                    masque += [{"debut": p["debut"], "cacher": 1, "etat": True}, {"debut": p["fin"], "cacher": 1, "etat": False}]
            commandes = [p for p in self.propres if p["animation"] in (depart, arret)]
            choix = self.acteur.get("rotors")
            if commandes:
                for i, p in enumerate(commandes):
                    if p["animation"] == depart:
                        fin = commandes[i + 1]["debut"] if i + 1 < len(commandes) else duree
                        if fin > p["fin"]:
                            pas.append({"debut": p["fin"], "fin": fin, "animation": tourne, "boucle": True})
                            masque += [{"debut": p["fin"], "cacher": 1, "etat": True}, {"debut": fin, "cacher": 1, "etat": False}]
            elif masque:
                pass
            elif choix == "oui" or choix != "non" and (self.h > 0.3 or any(m[2, 3] > 0.3 for _, m in self.cles)):
                pas.append({"debut": -1.0, "fin": duree, "animation": tourne, "boucle": True})
                masque.append({"debut": -1.0, "cacher": 1, "etat": True})
        return sorted(pas + self.gestes, key=lambda p: p["debut"]), sorted(masque, key=lambda m: m["debut"])


def attacher(joueurs, timeline, sol, duree):
    """Dernier passage : les personnages dans un vehicule le suivent. Leurs pas recoivent la hauteur du vehicule et, s'il bouge, un
    rail [t, x, y, z, cap] que la vue lit a la place du noeud ; chaque vehicule recoit les pas de ceux qui bougent ses portieres."""
    import flm
    for j, steps in zip(joueurs, timeline):
        for n, pas in enumerate(steps):
            lien = pas.pop("attache", None)
            if not lien:
                continue
            v = joueurs[lien["v"]]
            fin = steps[n + 1]["debut"] if n + 1 < len(steps) else max(pas["fin"], pas.get("tenu", 0.0), duree)
            nom, tour = lien.get("nom"), lien["tour"]
            if nom:
                v.gestes.append({"debut": pas["debut"], "fin": pas["fin"], "animation": nom, **({"boucle": True} if "trajet" in pas else {})})
            z = lambda t: v.lieu(t)[2, 3] + sol(*v._milieu(v.lieu(t)))
            s = coque(nom, v.acteur["mesh"], v.entries) if nom else None
            rel = np.array(lien["rel"]) if lien.get("rel") is not None else None

            def pose(t):
                """Place du personnage a l'instant t, d'apres celle du vehicule."""
                m = v.lieu(t).copy()
                m[2, 3] = z(t)
                if s is None:
                    return m @ rel
                k = min(1.0, max(0.0, (t - pas["debut"]) / tour))
                depl = pas["deplacement"]
                part = min(1.0, max(0.0, (t - pas["debut"]) / max(pas["fin"] - pas["debut"], 0.01)))
                p = m @ np.linalg.inv(a_la_pose(s, k))
                if pas.get("emplacement"):
                    # Autre emplacement d'un geste a plusieurs : place par rapport au meneur, qui tient la piste.
                    d0 = [q * part for q in lien["deplacement0"]]
                    ox, oy, oz, oh = pas.get("decalage") or (0.0, 0.0, 0.0, 0.0)
                    p = p @ np.linalg.inv(matrice(d0[0], d0[1], 0.0, d0[3])) @ matrice(ox, oy, oz, oh) @ matrice(depl[0] * part, depl[1] * part, 0.0, depl[3] * part)
                return p

            if not lien.get("conduit"):
                # Sa place exacte d'apres celle du vehicule, qui n'etait pas toujours connue quand le pas a ete ecrit.
                debut = v.lieu(pas["debut"])
                x, y, _, cap = plan(debut @ np.linalg.inv(s[0]) if s is not None else debut @ rel) if s is not None or rel is not None else (*pas["position"], pas["cap"])
                pas["position"], pas["cap"] = [round(x, 4), round(y, 4), 0.0], round(cap, 5)
            if not lien.get("conduit") and (s is not None or rel is not None) and v.bouge(pas["debut"], fin):
                instants = [pas["debut"] + i * PAS for i in range(max(1, math.ceil((fin - pas["debut"]) / PAS)))] + [fin]
                pas["rail"] = [[round(t, 3), *[round(q, 4) for q in plan(pose(t))]] for t in instants]
                pas.pop("sol", None)
            elif pas.get("sol"):
                # Vehicule a l'arret : le geste du jeu, a la hauteur du vehicule une fois dedans (trottoir, engin en l'air).
                dedans, n65 = lien.get("dedans") or (1, 1), len(pas["sol"])
                for i, propre in enumerate(pas["sol"]):
                    k = i / (n65 - 1)
                    t = pas["debut"] + (pas["fin"] - pas["debut"]) * k
                    haut = z(t) - (a_la_pose(s, min(1.0, (t - pas["debut"]) / tour))[2, 3] if s is not None else 0.0) if rel is None else z(t) + rel[2, 3]
                    w = dedans[0] + (dedans[1] - dedans[0]) * k
                    pas["sol"][i] = round(float(propre + (haut - propre) * w), 3)
