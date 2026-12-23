"""Commandes du Scene Creator pour l'atelier (atelier.py) : bibliotheque de scenes creees (scenes_creees.py), scene ouverte et
page createur.html. La scene creee est ouverte dans la vue 3D a la place de celle du film ; fermer() remet celle du film."""
import json, os, re, shutil, time, uuid
import accessoires_creees, creer, evenements_crees, langues, machinima as m, modeles, mods, scenes_creees, stars, vehicules_crees, vignettes

HERE = os.path.dirname(os.path.abspath(__file__))
# Reglages lies au decor, oublies quand on en change (comme l'atelier : les positions n'ont de sens que dans leur decor).
DU_DECOR = ("objets", "camera", "lumiere", "meteo", "fond", "etalonnage", "eclairage", "montage", "origine")
# Annuler / retablir : etats gardes, et secondes pendant lesquelles les changements d'un meme reglage n'en font qu'un (curseur tire).
PASSE_MAX, REPRISE = 100, 1.5


class Createur:
    def __init__(self, app):
        self.app, self.scene, self.dossier, self.saved, self.avant = app, None, None, None, None
        self.passe, self.futur, self.dernier = [], [], ("", 0.0)
        self.routes = {"/createur": self.page, "/createur/etat": self.etat, "/createur/catalogue": self.catalogue, "/createur/vignette": self.vignette,
                       "/createur/nouvelle": self.nouvelle, "/createur/ouvrir": self.ouvrir, "/createur/roles": self.roles, "/createur/sol": self.sol, "/createur/decor": self.decor,
                       "/createur/enregistrer": self.enregistrer, "/createur/renommer": self.renommer, "/createur/supprimer": self.supprimer,
                       "/createur/fermer": self.fermer, "/createur/evenements": self.evenements, "/createur/vignette_effet": self.vignette_effet,
                       "/createur/depuis_jeu": self.depuis_jeu, "/createur/annuler": self.annuler, "/createur/retablir": self.retablir, "/createur/dupliquer": self.dupliquer,
                       "/createur/modeles": self.liste_modeles, "/createur/modele": self.en_modele, "/createur/supprimer_modele": self.supprimer_modele, "/createur/vignette_modele": self.vignette_modele}

    # ----- Page et catalogue -----
    def page(self, query, body):
        with open(os.path.join(HERE, "createur.html"), "rb") as f:
            return f.read(), "text/html; charset=utf-8"

    def catalogue(self, query, body):
        """Animations du jeu (fiches de catalogue_animations.json, dans l'ordre des rangs de leurs suites), categories, mots francais."""
        cat = scenes_creees.catalogue()
        # Gestes des especes de mods : leur nom (champ t) vient du mod.json, dans la langue du logiciel.
        return self.app.json({"raccord": cat["raccord"], "pose": scenes_creees.POSE, "animations": [{"nom": n, **f, **({"t": self.app.nom_mod(f["t"], n[:-4])} if f.get("t") else {})} for n, f in cat["fiches"].items()],
                              "especes": {c: {"nom": self.app.nom_mod(e["nom"], c), "ecart": e["ecart"], "cadre": e["cadre"]} for c, e in scenes_creees.catalogue()["especes"].items()},
                              "categories": [{"cle": c, "nom": langues.t("creat.cat." + c)} for c, _ in scenes_creees.CATEGORIES] + [{"cle": "autres", "nom": langues.t("creat.cat.autres")}],
                              "betes": self.modeles_betes(), "betes_max": scenes_creees.BETES_MAX, "vitesse": vehicules_crees.VITESSE, "vitesses": vehicules_crees.VITESSES,
                              "allures": scenes_creees.allures(), "portes": evenements_crees.releve().get("animations", {}), "evenements_max": evenements_crees.EVENEMENTS_MAX, "marche": scenes_creees.MARCHE, "attente": scenes_creees.ATTENTE,
                              "synonymes": scenes_creees.SYNONYMES, "roles_max": scenes_creees.ROLES_MAX, "tenus_max": accessoires_creees.TENUS_MAX,
                              "defauts": [{"tete": t, "costume": c, "genre": stars.genre(t)} for t, c in m.DEFAULT_ACTORS]})

    def modeles_betes(self):
        """Animaux et vehicules du jeu : [{mesh, espece, attente, marche (animaux) ; coque, vole, rotors, gestes (vehicules : animations
        propres dont ce modele a au moins un morceau, en plus de sa caisse)}] ; le nom et la vignette sont ceux des objets (/app/objets)."""
        import acteurs
        cat, entries, out = scenes_creees.catalogue(), self.app.vue.entries, []
        propres = [(n, f) for n, f in cat["fiches"].items() if f.get("e") == "vehicule" and f["c"] != "cache"]
        # Animaux des mods : ils jouent les animations de l'animal du jeu dont ils viennent.
        noms_mods = {a["valeur"]: (a["comme"], self.app.nom_mod(a["nom"], a["code"])) for a in mods.ANIMAUX_AJOUTES}
        a_part = {e["mesh"] for e in scenes_creees.catalogue()["especes"].values()}      # ceux-la ont leur propre espece et leurs propres gestes
        for espece, meshes in cat["modeles"].items():
            for mesh in list(meshes) + [v for v, (comme, _) in noms_mods.items() if comme in meshes and v not in a_part]:
                if mesh not in entries:
                    continue
                if espece != "vehicule":
                    out.append({"mesh": mesh, "espece": espece, **({"nom": noms_mods[mesh][1]} if mesh in noms_mods else {}), **{k: scenes_creees.ANIMAUX[espece][k] for k in ("attente", "marche")}})
                    continue
                f = vehicules_crees.fiche(mesh, entries)
                if f is None:
                    continue
                noms = {re.sub(r"_ca_?$", "", n.lower()) for n in acteurs.prop_nodes(mesh, entries)[4]} - {f["coque"]}
                out.append({"mesh": mesh, "espece": espece, "coque": f["coque"], "vole": f["vole"], "rotors": f["rotors"], "gestes": [n for n, x in propres if x["h"][0] == f["coque"] and noms & set(x["o"])]})
        return out

    def vignette(self, query, body):
        try:
            data = scenes_creees.vignette((query.get("nom") or [""])[0])
        except ValueError:
            data = None
        return (data, "image/jpeg") if data else (None, None)

    def evenements(self, query, body):
        """Effets et sons du jeu a proposer, avec un nom lisible."""
        return self.app.json({"effets": [{**e, "titre": evenements_crees.titre(e["nom"])} for e in evenements_crees.liste_effets(self.app.vue.entries)],
                              "sons": [{**s, "titre": evenements_crees.titre(s["nom"])} for s in evenements_crees.liste_sons()]})

    def vignette_effet(self, query, body):
        data = vignettes.lire("effets", (query.get("nom") or [""])[0])
        return (data, "image/jpeg") if data else (None, None)

    # ----- Scene ouverte -----
    def contenu(self):
        return json.dumps(scenes_creees.contenu(self.scene), ensure_ascii=False, sort_keys=True) if self.scene else None

    # ----- Annuler / retablir -----
    # Etats entiers de la scene (roles, blocs, accessoires, effets, et tout ce que la vue y ecrit : objets, camera, lumiere...), pris
    # avant chaque changement ; le nom, la duree et l'identifiant n'en font pas partie.
    def instantane(self):
        return json.dumps({k: v for k, v in scenes_creees.contenu(self.scene).items() if k not in ("scene", "duree", "uid")}, ensure_ascii=False, sort_keys=True)

    def retenir(self, cle="", avant=None):
        if self.scene is None:
            return
        avant, date = avant or self.instantane(), time.time()
        suite = cle and self.dernier[0] == cle and date - self.dernier[1] < REPRISE
        self.dernier = cle, date
        if not suite and (not self.passe or self.passe[-1] != avant):
            self.passe = (self.passe + [avant])[-PASSE_MAX:]
        self.futur = []

    def _reprendre(self, source, autre):
        if self.scene is None:
            return self.erreur("creat.aucune")
        vue = self.app.vue
        with vue.lock:
            ici = self.instantane()
            while source and source[-1] == ici:
                source.pop()
            if not source:
                return self.app.json({"rien": True})
            autre.append(ici)
            voulu, self.dernier = json.loads(source.pop()), ("", 0.0)
            actuel = json.loads(ici)
            # La page met a jour roles, accessoires et effets sur place ; tout le reste demande de recharger la vue.
            recharger = any(actuel.get(k) != voulu.get(k) for k in set(actuel) | set(voulu) if k not in ("acteurs", "betes", "tenus", "evenements"))
            voulu.update({k: self.scene[k] for k in ("scene", "duree", "uid") if k in self.scene})
            if recharger:
                self.montrer(voulu, self.dossier, suite=True)
            else:
                self.scene.clear()
                self.scene.update(voulu)
                vue.version += 1
        return self.etat(recharger=recharger)

    def annuler(self, query, body):
        return self._reprendre(self.passe, self.futur)

    def retablir(self, query, body):
        return self._reprendre(self.futur, self.passe)

    def etat(self, query=None, body=None, **extra):
        s = self.scene
        courante = s and {"nom": s["scene"], "decor": s["decor"], "decor_mod": s.get("decor_mod"), "acteurs": scenes_creees.tous(s), "tenus": s.get("tenus") or [], "evenements": s.get("evenements") or [],
                          "pieces": evenements_crees.liste_pieces(evenements_crees.modele(s["decor"]), self.app.vue.entries),
                          "plateau": {k: v for k, v in (scenes_creees.plateau(s["decor"], self.app.vue.entries) or {}).items() if k != "yeux"} or None}
        return self.app.json({"scenes": scenes_creees.lister(), "dossier": self.dossier, "courante": courante, "modifie": bool(s) and self.contenu() != self.saved,
                              "resume": s and scenes_creees.resume(s, self.app.vue.entries), "dossier_scenes": scenes_creees.DOSSIER, **extra})

    def erreur(self, cle, **valeurs):
        return self.app.json({"erreur": langues.t(cle, **valeurs)})

    def montrer(self, scene, dossier, suite=False):
        """Ouvre la scene dans la vue 3D ; la 1re fois, retient ce que la vue montrait (film vide : rien a rouvrir). suite : meme scene,
        ses etats d'avant restent."""
        vue = self.app.vue
        if not suite:
            self.passe, self.futur, self.dernier = [], [], ("", 0.0)
        vue.avant_store = self.retenir
        if self.scene is None:
            self.avant = vue.scene, vue.mesh, vue.flm
        self.scene, self.dossier = scene, dossier
        with vue.lock:
            vue.open(scene, creer.CATALOGUE["decors"][scene["decor"]]["mesh"], None, browser=False)
            vue.version += 1

    def nouvelle(self, query, body):
        """Scene vide, ou faite d'apres un modele (modele {cle, fourni})."""
        decor, modele = (body or {}).get("decor"), (body or {}).get("modele")
        if decor not in creer.CATALOGUE["decors"]:
            return self.erreur("creat.decor_inconnu")
        scene, titre = {"creee": True, "decor": decor, "modele": 1, "acteurs": []}, body.get("nom") or langues.t("creat.nom_defaut")
        if modele:
            try:
                scene = modeles.scene(str(modele.get("cle")), bool(modele.get("fourni")), decor, self.app.vue.entries)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                return self.erreur("creat.modele_illisible")
            titre = body.get("nom") or str(modele.get("nom") or titre)
        return self.ajouter(scene, titre, body.get("decor_mod"))

    def ajouter(self, scene, titre, decor_mod, **extra):
        """Enregistre une scene neuve dans la bibliotheque et l'ouvre."""
        nom, dossier = scenes_creees.nom_libre(titre)
        scene["scene"] = nom
        mod = self.app.decor_mod_valide(scene["decor"], decor_mod)
        scene.pop("decor_mod", None)
        if mod:
            scene["decor_mod"] = mod
        try:
            if scenes_creees.tous(scene):
                scene["duree"] = scenes_creees.derouler(scene, self.app.vue.entries)[1]
            scenes_creees.enregistrer(dossier, scene)
        except OSError as e:
            return self.app.json({"erreur": str(e)})
        self.montrer(scene, dossier)
        self.saved = self.contenu()
        return self.etat(**extra)

    def depuis_jeu(self, query, body):
        """Scene tiree d'une scene du jeu (partir_du_jeu.py). Sans le champ figurants, une scene qui en a est d'abord annoncee a la page :
        {question: {roles, figurants}}."""
        import flm, partir_du_jeu
        decor, court = (body or {}).get("decor"), str((body or {}).get("scene") or "")
        if decor not in creer.CATALOGUE["decors"]:
            return self.erreur("creat.decor_inconnu")
        info = m.SCENES_BY_SET.get(m.set_id(decor), {}).get(court)
        if info is None:
            return self.erreur("creat.jeu_illisible")
        vue = self.app.vue
        try:
            if "figurants" not in body:
                gens = flm.role_list("%03d_%s.flm" % (m.set_id(decor), court), vue.entries)
                extras = sum(1 for r in gens if r["sous_scene"])
                if extras:
                    return self.app.json({"question": {"roles": len(gens) - extras, "figurants": extras, "max": scenes_creees.ROLES_MAX}})
            with vue.lock:
                scene, rapport = partir_du_jeu.convertir(vue, decor, court, bool(body.get("figurants")), self.app.decor_mod_valide(decor, body.get("decor_mod")))
        except Exception:
            import traceback
            traceback.print_exc()
            return self.erreur("creat.jeu_illisible")
        rapport["laisses"] = [x.replace("p_", "", 1).replace(".msh", "").replace("_", " ") for x in rapport["laisses"]]
        return self.ajouter(scene, m.scene_name(court, info), body.get("decor_mod"), rapport=rapport)

    def ouvrir(self, query, body):
        dossier = os.path.basename(str((body or {}).get("dossier") or ""))
        try:
            scene = scenes_creees.lire(dossier)
            scene.setdefault("uid", uuid.uuid4().hex)
            if scene["decor"] not in creer.CATALOGUE["decors"]:
                raise ValueError(scene["decor"])
        except (OSError, ValueError, KeyError, TypeError):
            return self.erreur("creat.illisible", nom=dossier)
        self.montrer(scene, dossier)
        self.saved = self.contenu()
        return self.etat()

    def roles(self, query, body):
        """Roles et blocs envoyes par la page apres chaque changement ; la page redemande ensuite /etat a la vue."""
        if self.scene is None:
            return self.erreur("creat.aucune")
        vue = self.app.vue
        with vue.lock:
            avant = self.instantane()
            scenes_creees.poser_roles(self.scene, (body or {}).get("acteurs"))
            scenes_creees.poser_tenus(self.scene, (body or {}).get("tenus"))
            scenes_creees.poser_evenements(self.scene, (body or {}).get("evenements"))
            # suite : la page complete d'elle-meme le changement precedent (accessoire d'un geste ajoute) ; un seul Annuler pour les deux.
            if not (body or {}).get("suite") and self.instantane() != avant:
                self.retenir(avant=avant)
            vue.version += 1
        return self.app.json({"resume": scenes_creees.resume(self.scene, vue.entries), "tenus": self.scene.get("tenus") or [],
                              "evenements": self.scene.get("evenements") or [], "modifie": self.contenu() != self.saved})

    def sol(self, query, body):
        """Hauteurs du sol du decor ouvert, pour poser les points d'un trajet."""
        import acteurs
        vue = self.app.vue
        try:
            return self.app.json(scenes_creees.grille_sol(acteurs.walk_floor(vue.sol_mesh(), vue.entries)))
        except (KeyError, ValueError, IndexError):
            return self.app.json(None)

    def decor(self, query, body):
        decor = (body or {}).get("decor")
        if self.scene is None or decor not in creer.CATALOGUE["decors"]:
            return self.erreur("creat.decor_inconnu")
        mod = self.app.decor_mod_valide(decor, body.get("decor_mod"))
        if (decor, mod) != (self.scene["decor"], self.scene.get("decor_mod")):
            scene = {k: v for k, v in self.scene.items() if k not in DU_DECOR + ("decor_mod",)}
            scene["decor"] = decor
            entries = self.app.vue.entries
            plateaux = scenes_creees.centrer(scenes_creees.plateau(self.scene["decor"], entries), scenes_creees.tous(self.scene)), scenes_creees.plateau(decor, entries)
            scenes_creees.poser_roles(scene, scenes_creees.transposer(scenes_creees.tous(self.scene), *plateaux))
            scenes_creees.poser_tenus(scene, scenes_creees.transposer_tenus(json.loads(json.dumps(self.scene.get("tenus") or [])), *plateaux))
            scenes_creees.poser_evenements(scene, scenes_creees.transposer_evenements(self.scene.get("evenements"), *plateaux))
            if mod:
                scene["decor_mod"] = mod
            self.retenir()
            self.montrer(scene, self.dossier, suite=True)
        return self.etat()

    # ----- Bibliotheque -----
    def enregistrer(self, query, body):
        if self.scene is None:
            return self.erreur("creat.aucune")
        # Duree affichee dans la bibliotheque sans rejouer la scene.
        self.scene["duree"] = scenes_creees.derouler(self.scene, self.app.vue.entries)[1]
        try:
            scenes_creees.enregistrer(self.dossier, self.scene, (body or {}).get("vignette"))
        except OSError as e:
            return self.app.json({"erreur": str(e)})
        self.saved = self.contenu()
        return self.etat()

    def dupliquer(self, query, body):
        """Copie d'une scene de la bibliotheque : une scene a part, que les films de l'originale ne suivent pas."""
        source = os.path.basename(str((body or {}).get("dossier") or ""))
        try:
            scene = scenes_creees.lire(source)
            scene.pop("uid", None)
            scene["scene"], dossier = scenes_creees.nom_libre(langues.t("creat.copie", nom=scene["scene"]))
            scenes_creees.enregistrer(dossier, scene)
            image = os.path.join(scenes_creees.dossier(source), scenes_creees.VIGNETTE)
            if os.path.isfile(image):
                shutil.copyfile(image, os.path.join(scenes_creees.dossier(dossier), scenes_creees.VIGNETTE))
        except (OSError, ValueError, KeyError, TypeError):
            return self.erreur("creat.illisible", nom=source)
        return self.etat()

    # ----- Modeles -----
    def liste_modeles(self, query, body):
        return self.app.json({"modeles": modeles.lister(), "dossier": modeles.dossier()})

    def vignette_modele(self, query, body):
        data = modeles.vignette((query.get("cle") or [""])[0], (query.get("fourni") or [""])[0] == "1")
        return (data, "image/jpeg") if data else (None, None)

    def en_modele(self, query, body):
        dossier = os.path.basename(str((body or {}).get("dossier") or ""))
        try:
            return self.app.json({"nom": modeles.garder(dossier, self.app.vue.entries)})
        except (OSError, ValueError, KeyError, TypeError):
            return self.erreur("creat.illisible", nom=dossier)

    def supprimer_modele(self, query, body):
        cle = os.path.basename(str((body or {}).get("cle") or ""))
        try:
            modeles.supprimer(cle)
        except (OSError, ValueError) as e:
            return self.erreur("creat.suppression_impossible", nom=cle, erreur=str(e))
        return self.liste_modeles(query, body)

    def renommer(self, query, body):
        """Nouveau nom : le dossier suit ; seul le nom est ecrit dans le fichier, les autres changements attendent Enregistrer."""
        if self.scene is None:
            return self.erreur("creat.aucune")
        nom, dossier = scenes_creees.nom_libre((body or {}).get("nom"), sauf=self.dossier)
        try:
            ancien = scenes_creees.lire(self.dossier)
            scenes_creees.renommer(self.dossier, dossier)
            self.dossier = dossier
            scenes_creees.enregistrer(dossier, {**ancien, "scene": nom})
        except (OSError, ValueError) as e:
            return self.app.json({"erreur": str(e)})
        self.scene["scene"] = nom
        self.saved = json.dumps(scenes_creees.contenu({**ancien, "scene": nom}), ensure_ascii=False, sort_keys=True)
        return self.etat()

    def supprimer(self, query, body):
        dossier = os.path.basename(str((body or {}).get("dossier") or ""))
        try:
            scenes_creees.supprimer(dossier)
        except (OSError, ValueError) as e:
            return self.erreur("creat.suppression_impossible", nom=dossier, erreur=str(e))
        if dossier == self.dossier:
            self.rendre()
        return self.etat()

    def rendre(self):
        """La vue 3D retrouve la scene du film."""
        if self.scene is None:
            return
        self.scene = self.dossier = self.saved = None
        self.passe, self.futur, self.app.vue.avant_store = [], [], None
        app, avant, self.avant = self.app, self.avant, None
        with app.vue.lock:
            if app.film["scenes"]:
                app.open_current()
            else:
                app.vue.open(*avant, browser=False)
            app.vue.version += 1

    def fermer(self, query=None, body=None):
        self.rendre()
        return self.app.json({"ok": True})
