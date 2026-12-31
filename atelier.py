"""The Movies Machinima en une seule fenetre : film, scenes, acteurs et vue 3D cote a cote.

La fenetre est Edge en mode application (deja present sur Windows) ; le serveur local de vue3d sert la page et
repond a ses demandes. Le programme s'arrete quand on ferme la fenetre.
  python atelier.py            ouvre la fenetre
  python atelier.py --test     verifie les demandes sans fenetre
"""
import base64, hashlib, io, json, os, re, struct, subprocess, sys, threading, time, urllib.parse, uuid, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
# Prereglages d'etalonnage de l'image (onglet Ambiance de la vue), communs a tous les films : {nom: reglages}.
ETALONNAGES = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "TheMoviesMachinima", "etalonnages.json")
# Prereglages d'eclairage (onglet Ambiance de la vue, 2026-12-21), communs a tous les films : {nom: {decor, eclairage, etalonnage?}}.
ECLAIRAGES = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "TheMoviesMachinima", "eclairages.json")
# Option "Sang" de la vue (onglet Ambiance, 2026-12-22) : {niveau, couleur}.
# Lancement du jeu sur le film (bouton « Creer et ouvrir dans le jeu ») : reglages propres a une installation, non distribue ;
# sans ce fichier, le bouton est cache.
VISITE = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "TheMoviesMachinima", "visite.json")
SANG = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "TheMoviesMachinima", "sang.json")
sys.path.insert(0, HERE)
# Jeu introuvable ou incomplet : l'ecran de premier lancement le demande, avant les modules qui lisent ses archives. L'atelier
# reprend ensuite sa fenetre et son port.
OUVERTE, PORT = None, 0
if __name__ == "__main__":
    import premier_lancement
    OUVERTE, PORT = premier_lancement.preparer("--test" in sys.argv)
from fenetre import window
import acteurs, ambiance, analyse_lib, createur, creer, fabrique_star, flm, langues, memoire_disque, msh, libelles, gltf_export, machinima as m, machinima_textes, meteo, mods, projets, scenes_creees, stars, vignettes, voix, vue3d

# Bases possibles d'un nouveau decor de mod (mods.decors_ajoutes) : les decors du catalogue du jeu.
mods.BASES_DECORS.update(k.lower() for k in creer.CATALOGUE["decors"])


class Atelier:
    def __init__(self):
        self.vue = vue3d.Vue(m.TEXT)
        self.entries = analyse_lib.pak_entries()
        m.retirer_costumes_sans_corps(self.entries)
        # Distribution du film, comme la creation de film avancee du jeu : roles du film (principal, seconds roles...),
        # chacun avec son acteur ou None (pantin). Chaque scene relie ses roles a ces roles (liens).
        self.film = {"titre": "Mon film", "distribution": [dict(zip(("tete", "costume"), a)) for a in m.DEFAULT_ACTORS], "scenes": []}
        self.current = 0
        self.seen = time.time()
        self.closing = None
        self.counts = {}
        # Projet ouvert (dossier de projets.PROJETS) et son contenu au dernier enregistrement (pour "modifie").
        self.projet = None
        self.saved = None
        self.add_scene()
        routes = {"/atelier": self.page, "/app/catalogue": self.catalogue, "/app/pieces": self.costume_pieces, "/app/silhouette": self.silhouette,
                  "/starmaker": self.starmaker_page, "/star/catalogue": self.star_catalogue, "/star/nouveau": self.star_new,
                  "/star/charger": self.star_load, "/star/blocs": self.star_blocks, "/star/rig": self.star_rig,
                  "/star/brouillon": self.star_draft, "/star/sauver": self.star_save, "/star/png": self.star_png, "/star/coiffure": self.star_hair_thumbnail, "/app/film": self.get_film, "/app/vignette": self.thumbnail,
                  "/app/apercu": self.costume_preview, "/app/vie": self.alive, "/app/fin": self.closed, "/app/modifier": self.change,
                  "/app/projet": self.load_project, "/app/roles": self.roles,
                  "/app/creees": self.created_list, "/app/creee/source": self.created_source,
                  "/montage": self.montage_page, "/montage/plans": self.montage_plans, "/montage/etat": self.montage_state,
                  "/son/banque": self.sound_bank, "/son/wav": self.sound_wav,
                  "/voix/fichier": self.voice_file, "/voix/analyse": self.voice_analysis, "/app/etalonnages": self.etalonnages, "/app/sang": self.sang, "/app/eclairages": self.eclairages, "/app/langue": self.language,
                  "/interface": self.interface_file, "/aide.js": self.help_script, "/vignettes.js": self.thumbnails_script, "/visite.js": self.tour_script, "/app/visite": self.tour_state, "/aide/textes": self.help_texts, "/app/projets": self.projects_list, "/app/projets/vignette": self.project_thumbnail,
                  "/app/projets/nouveau": self.project_new, "/app/projets/ouvrir": self.project_open, "/app/projets/enregistrer": self.project_save,
                  "/app/projets/renommer": self.project_rename, "/app/projets/supprimer": self.project_delete, "/app/projets/importer": self.project_import,
                  "/app/stars": self.stars_list, "/app/star/vignette": self.star_thumbnail, "/app/star/supprimer": self.star_delete,
                  "/app/relookage": self.relook_catalogue, "/app/mannequin": self.mannequin, "/app/costume/vignette": self.costume_thumbnail,
                  "/app/objets": self.objects_list, "/app/objet/vignette": self.object_thumbnail,
                  "/app/tenues": self.outfits_list, "/app/tenue/sauver": self.outfit_save, "/app/tenue/image": self.outfit_image,
                  "/app/vignette_piece": self.piece_thumbnail, "/app/vignette_piece/sauver": self.piece_thumbnail_save,
                  "/app/mods": self.mods_list, "/app/mods/regler": self.mods_set, "/app/mods/recharger": self.mods_reload,
                  "/app/mods/ouvrir": self.mods_open_folder, "/app/mods/creer": self.mods_create, "/app/mods/installer": self.mods_install,
                  "/app/mods/apercu": self.mods_preview, "/app/mods/chercher": self.mods_search, "/app/mods/copier": self.mods_copy,
                  "/app/mods/exporter": self.mods_export, "/app/mods/vignette": self.mods_thumbnail,
                  "/app/mods/catalogue": self.mods_catalog, "/app/mods/fabriquer": self.mods_make,
                  "/app/mods/image": self.mods_image,
                  "/app/mods/supprimer": self.mods_delete}
        # Scene Creator (createur.py) : scenes creees par l'utilisateur, page /createur.
        self.createur = createur.Createur(self)
        self.vue.routes.update(routes)
        self.vue.routes.update(self.createur.routes)

    @staticmethod
    def json(data):
        return json.dumps(data, ensure_ascii=False).encode(), "application/json"

    # Images de l'interface (logos, icones de Machinimax) : dossier interface, par leur nom seul.
    # ----- Aide integree (dossier aide : aide.js, un fichier <langue>.md par langue) -----
    def help_script(self, query, body):
        with open(os.path.join(HERE, "aide", "aide.js"), "rb") as f:
            return f.read(), "text/javascript; charset=utf-8"

    def thumbnails_script(self, query, body):
        with open(os.path.join(HERE, "vignettes.js"), "rb") as f:
            return f.read(), "text/javascript; charset=utf-8"

    def vignette_jeu(self, sorte, stem):
        """{vignette, photo} d'un element du jeu : adresse de sa vignette, sinon cle sous laquelle la page la photographie
        (vignettes.js). Modele remplace par un mod actif : la photo change avec les mods, elle va avec les leurs."""
        url = vignettes.adresse(sorte, stem)
        if url:
            return {"vignette": url}
        fichier = stem + vignettes.FICHIERS[sorte]
        if not mods.remplace_par(fichier, self.vue.entries):
            return {"vignette": None, "photo": vignettes.cle(sorte, stem)}
        photo = hashlib.sha1(f"jeu2|{fichier}|{mods.empreinte()}".encode()).hexdigest()[:20]
        return {"vignette": "/app/mods/vignette?cle=" + photo if memoire_disque.lire("vignettes_mods", photo) else None, "photo": photo}

    def tour_script(self, query, body):
        with open(os.path.join(HERE, "aide", "visite.js"), "rb") as f:
            return f.read(), "text/javascript; charset=utf-8"

    def tour_state(self, query, body):
        """Visite guidee (fichier VISITE) : {etat: finie | refusee} l'enregistre ; renvoie l'etat garde (None : jamais proposee)."""
        etat = (body or {}).get("etat")
        if etat in ("finie", "refusee"):
            os.makedirs(os.path.dirname(VISITE), exist_ok=True)
            with open(VISITE, "w", encoding="utf-8") as f:
                json.dump({"etat": etat}, f)
        try:
            with open(VISITE, encoding="utf-8") as f:
                garde = json.load(f)
        except (OSError, ValueError):
            garde = None
        return self.json({"etat": garde.get("etat") if isinstance(garde, dict) else None})

    def help_texts(self, query, body):
        """Pages de l'aide dans la langue du logiciel, sinon en anglais."""
        for code in (langues.choisie(), langues.DEFAUT):
            path = os.path.join(HERE, "aide", os.path.basename(code) + ".md")
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as f:
                    texte = f.read()
                return texte.encode(), "text/plain; charset=utf-8"
        return None, None

    def interface_file(self, query, body):
        name = os.path.basename((query.get("nom") or [""])[0])
        path = os.path.join(HERE, "interface", name)
        kinds = {".png": "image/png", ".jpg": "image/jpeg", ".ico": "image/x-icon", ".svg": "image/svg+xml"}
        if not name or os.path.splitext(name)[1].lower() not in kinds or not os.path.isfile(path):
            return None, None
        with open(path, "rb") as f:
            return f.read(), kinds[os.path.splitext(name)[1].lower()]

    # ----- Projets (projets.py) : ecran d'accueil, Nouveau, Ouvrir, Enregistrer, Renommer -----
    def project_content(self):
        return json.dumps(projets.contenu(self.film), ensure_ascii=False, sort_keys=True)

    def project_state(self, **extra):
        return self.json({"projets": projets.lister(), "courant": self.projet, "titre": self.film["titre"],
                          "modifie": self.projet is not None and self.project_content() != self.saved, "dossier_projets": projets.PROJETS, **extra})

    def projects_list(self, query, body):
        return self.project_state()

    def project_thumbnail(self, query, body):
        data = projets.vignette(os.path.basename((query.get("dossier") or [""])[0]))
        return (data, "image/jpeg") if data else (None, None)

    def project_write(self, image=None):
        self.film["mods"] = mods.actifs()
        projets.enregistrer(self.projet, self.film, image)
        self.saved = self.project_content()

    def project_new(self, query, body):
        """Nouveau projet : film vide (Machinimax phase 2 : ni scene ni acteur ; on choisit un decor puis une scene, les
        roles du film attendent leur acteur), enregistre aussitot sous un nom libre."""
        titre, folder = projets.nom_libre((body or {}).get("titre"))
        self.vue.version += 1
        self.film = {"titre": titre, "distribution": [None, None, None], "scenes": []}
        self.current = 0
        self.projet = folder
        self.project_write()
        return self.project_state(film=json.loads(self.get_film(None, None)[0]))

    def project_open(self, query, body):
        folder = os.path.basename((body or {}).get("dossier") or "")
        try:
            data = projets.lire(folder)
        except (OSError, ValueError):
            return self.json({"erreur": langues.t("projet.illisible", nom=folder)})
        self.load_project(None, data)
        self.projet = folder
        # Mods du projet a son enregistrement : absents ou desactives depuis -> l'atelier previent (le film s'ouvre quand meme).
        voulus, presents, actifs = data.get("mods") or [], mods.dossiers(), mods.actifs()
        self.film["mods"] = voulus
        self.saved = self.project_content()
        return self.project_state(film=json.loads(self.get_film(None, None)[0]), mods_absents=[d for d in voulus if d not in presents],
                                  mods_inactifs=[d for d in voulus if d in presents and d not in actifs])

    def project_save(self, query, body):
        if self.projet is None:
            return self.json({"erreur": langues.t("projet.aucun")})
        try:
            self.project_write((body or {}).get("vignette"))
        except OSError as e:
            return self.json({"erreur": str(e)})
        return self.project_state()

    def project_rename(self, query, body):
        titre, folder = projets.nom_libre((body or {}).get("titre"), sauf=self.projet)
        try:
            projets.renommer(self.projet, folder)
        except OSError as e:
            return self.json({"erreur": str(e)})
        self.projet = folder
        self.film["titre"] = titre
        self.project_write()
        return self.project_state(film=json.loads(self.get_film(None, None)[0]))

    def project_delete(self, query, body):
        folder = os.path.basename((body or {}).get("dossier") or "")
        try:
            projets.supprimer(folder)
        except (OSError, ValueError) as e:
            return self.json({"erreur": langues.t("projet.suppression_impossible", nom=folder, erreur=str(e))})
        if folder == self.projet:
            self.projet = self.saved = None
        return self.project_state()

    def project_import(self, query, body):
        """Ancien projet (.json enregistre par le menu Projet d'avant Machinimax) : devient un projet, sous un nom libre."""
        if not isinstance(body, dict) or not isinstance(body.get("scenes"), list) or not body["scenes"]:
            return self.json({"erreur": langues.t("atelier.pas_un_projet")})
        titre, folder = projets.nom_libre(body.get("titre") or "Film")
        try:
            self.load_project(None, {**body, "titre": titre})
        except (KeyError, TypeError, ValueError, IndexError):
            return self.json({"erreur": langues.t("atelier.pas_un_projet")})
        self.projet = folder
        self.project_write()
        return self.project_state(film=json.loads(self.get_film(None, None)[0]))

    def page(self, query, body):
        # Page de l'atelier (re)chargee : le Scene Creator est ferme, la vue 3D montre de nouveau la scene du film.
        self.createur.rendre()
        with open(os.path.join(HERE, "atelier.html"), "rb") as f:
            return f.read(), "text/html; charset=utf-8"

    # Banc de montage (montage.html, fenetre a part) : lit le film d'une traite apres avoir tout prepare.
    def montage_page(self, query, body):
        with open(os.path.join(HERE, "montage.html"), "rb") as f:
            return f.read(), "text/html; charset=utf-8"

    def film_plans(self):
        """Plans du montage (banc) : [{scene_id, entree, sortie, transition, duree}], distincts des scenes (une scene coupee
        donne deux plans ; un plan retire laisse sa scene). Les scenes recoivent un identifiant stable. Sans plans (projet
        d'avant le banc) : un plan par scene, avec son ancien reglage "montage". Les plans d'une scene supprimee
        disparaissent ; une scene jamais vue par le montage (nouvelle) est ajoutee a la fin."""
        scenes = self.film["scenes"]
        for s in scenes:
            s.setdefault("id", uuid.uuid4().hex[:12])
        if not isinstance(self.film.get("plans"), list):
            self.film["plans"] = []
            for s in scenes:
                m = s.get("montage") or {}
                self.film["plans"].append({"scene_id": s["id"], "entree": m.get("entree"), "sortie": m.get("sortie"),
                                           "transition": m.get("transition") or "coupe", "duree": m.get("duree") or 0.5})
            self.film["montage_vus"] = [s["id"] for s in scenes]
        ids = {s["id"] for s in scenes}
        seen = self.film.setdefault("montage_vus", [])
        self.film["plans"] = [p for p in self.film["plans"] if p.get("scene_id") in ids]
        for s in scenes:
            if s["id"] not in seen:
                seen.append(s["id"])
                self.film["plans"].append({"scene_id": s["id"], "entree": None, "sortie": None, "transition": "coupe", "duree": 0.5})
        return self.film["plans"]

    def montage_plans(self, query, body):
        """GET : plans du film dans l'ordre, avec leur scene (indice, cle, decor). POST {plans} : nouveau montage du banc."""
        if body is not None and isinstance(body.get("plans"), list):
            ids = {s["id"] for s in self.film["scenes"] if "id" in s}
            clean = []
            for p in body["plans"]:
                if p.get("scene_id") not in ids:
                    continue
                num = lambda v: None if v is None or v == "" else max(0.0, float(v))
                clean.append({"scene_id": p["scene_id"], "entree": num(p.get("entree")), "sortie": num(p.get("sortie")),
                              "transition": p.get("transition") if p.get("transition") in ("coupe", "noir", "enchaine") else "coupe",
                              "duree": min(5.0, max(0.1, float(p.get("duree") or 0.5))),
                              # Ambiance du decor dans ce plan : niveau (1 = celui du jeu) et muet.
                              "son": {"niveau": min(10.0, max(0.0, float((p.get("son") or {}).get("niveau", 1.0)))),
                                      "muet": bool((p.get("son") or {}).get("muet", False)),
                                      # Bruitages des animations (pas, coups, armes, voix) : niveau et muet a part.
                                      "bruitages": min(10.0, max(0.0, float((p.get("son") or {}).get("bruitages", 1.0)))),
                                      "bruitages_muet": bool((p.get("son") or {}).get("bruitages_muet", False))}})
            self.film["plans"] = clean
            if isinstance(body.get("voix"), list):
                self.film["voix"] = self.clean_voices(body["voix"])
            self.vue.version += 1
        index = {s.get("id"): i for i, s in enumerate(self.film["scenes"])}
        plans = []
        for p in self.film_plans():
            s = self.film["scenes"][index[p["scene_id"]]]
            plans.append({**p, "scene": index[p["scene_id"]], "cle": s["scene"], "decor": s["decor"], "duree_transition": p["duree"]})
        scenes = [{"scene_id": s["id"], "indice": i, "cle": s["scene"], "decor": s["decor"]} for i, s in enumerate(self.film["scenes"])]
        roles = [{"nom": self.film_role_name(k), "acteur": a is not None} for k, a in enumerate(self.film["distribution"])]
        return self.json({"titre": self.film["titre"], "plans": plans, "scenes": scenes, "version": self.vue.version,
                          "voix": self.film.get("voix", []), "roles_film": roles, "moteurs": voix.moteurs()})

    @staticmethod
    def clean_voices(liste):
        """Pistes de voix du banc (2) : [{id, fichier, nom, debut, duree, piste, acteur (role du film), moteur, volume, muet}]."""
        out = []
        for c in liste:
            try:
                voix.chemin(c.get("fichier"))
                out.append({"id": str(c.get("id") or uuid.uuid4().hex[:12])[:24], "fichier": c["fichier"], "nom": str(c.get("nom") or "")[:160],
                            "debut": max(0.0, float(c.get("debut") or 0)), "duree": max(0.01, float(c.get("duree") or 0.01)),
                            "piste": min(1, max(0, int(c.get("piste") or 0))),
                            "acteur": max(0, int(c.get("acteur") or 0)), "moteur": c.get("moteur") if c.get("moteur") in voix.MOTEURS else "jeu",
                            "volume": min(4.0, max(0.0, float(c.get("volume", 1.0)))), "muet": bool(c.get("muet", False))})
            except (ValueError, TypeError, KeyError):
                continue
        return out

    # Voix du film (voix.py) : le fichier, pour l'ecoute dans le banc, et son analyse de synchro labiale (gardee en cache).
    def voice_file(self, query, body):
        try:
            return voix.donnees(query.get("f", [""])[0]), "application/octet-stream"
        except (OSError, ValueError):
            return None, None

    def voice_analysis(self, query, body):
        try:
            return self.json({"ok": True, **voix.analyse(query.get("f", [""])[0], query.get("moteur", ["jeu"])[0])})
        except Exception as error:
            return self.json({"ok": False, "erreur": str(error)})

    # Sons d'ambiance des decors (ambiance.py, banques Data/Audio/Atmosphere du jeu).
    def sound_bank(self, query, body):
        decor = query.get("decor", [""])[0]
        try:
            return self.json({"decor": decor, "sons": ambiance.banque(decor)})
        except Exception as error:
            return self.json({"decor": decor, "sons": [], "erreur": str(error)})

    def sound_wav(self, query, body):
        try:
            return ambiance.wav(query.get("decor", [""])[0], int(query.get("i", ["0"])[0])), "audio/wav"
        except Exception:
            return None, None

    def montage_state(self, query, body):
        """Etat complet d'une scene du film (deroulement, camera, acteurs...), calcule une fois puis garde (Vue.state_for)."""
        try:
            s = self.film["scenes"][int(query.get("i", ["0"])[0])]
        except (IndexError, ValueError):
            return None, None
        return self.vue.state_for(s, creer.CATALOGUE["decors"][s["decor"]]["mesh"], self.info(s)["flm"]), "application/json"

    def closed(self, query, body):
        # La fenetre se ferme (ou se recharge : une nouvelle page redonne signe de vie avant l'arret).
        self.closing = time.time()
        return b"{}", "application/json"

    def alive(self, query, body):
        self.seen = time.time()
        return b"{}", "application/json"

    # Ce que la page affiche dans ses listes
    def catalogue(self, query, body):
        scenes = {}
        for set_id, items in m.SCENES_BY_SET.items():
            # Ecran de choix des scenes (Machinimax) : nom et description du jeu, vignette <setid>_<scene>.dds (256x128), duree
            # = runtime du .ini en dixiemes de seconde (deduit : 243 pour la prise de 24,3 s de 2_critical_conversation).
            scenes[set_id] = [{"cle": short, "nom": m.scene_label(short, info), "titre": m.scene_name(short, info), "description": m.scene_blurb(info),
                               "vignette": f"{set_id:03d}_{short}.dds", "duree": round(float(info.get("duree") or 0) / 10, 1),
                               "categories": info["categories"], "roles": info["roles"],
                               "requis": info["requis"], "accessoires": [{"nom": meta.replace("_", " ").capitalize(), "choix": self.prop_choices(meta, set_id)} for meta in info.get("accessoires", [])]}
                              for short, info in sorted(items.items(), key=lambda kv: m.scene_label(*kv).lower())]
        # Vignette du decor (ecran de choix des decors) : <maillage>.dds, 128x128 (set_wwbank.dds pour set_bankww ; deduit, les
        # 59 decors en ont une).
        decors = [{"cle": key, "nom": label, "setid": m.set_id(key), "vignette": creer.CATALOGUE["decors"][key]["mesh"][:-4] + ".dds"} for label, key in m.DECORS.items()]
        decors += self.mod_decors()
        listing = lambda names: [{"nom": k, "valeur": v} for k, v in sorted(names.items(), key=lambda kv: (kv[1] is not None, kv[0].lower()))]
        tab = lambda text, key, family, options, **more: {"nom": text, "cle": key, **more, "styles": [{"vignette": f"{family if family.startswith(('m_', 'f_')) else 'cos_' + family}_{thumb}_0.dds", "valeur": texture} for thumb, texture in options]}
        makeup = [tab(*f) for f in m.MAKEUP]
        # Sourcils apres la pilosite, comme la salle du jeu ; un onglet par sexe (relook garde celui de l'acteur).
        makeup[4:4] = [tab(*m.EYEBROWS[g], genre=g) for g in ("m", "f")]
        # Stars du StarMaker (stars.py) : relues a chaque ouverture, en tete de liste apres « aucune » ; une star creee
        # pendant que l'atelier tourne apparait donc sans le relancer.
        found = stars.liste()
        for entries in (self.entries, getattr(getattr(self, "vue", None), "entries", None)):
            if entries is not None:
                stars.inscrire(entries)
        heads = listing(m.HEAD_NAMES)
        for t in heads:
            if t["valeur"]:
                t["genre"] = stars.genre(t["valeur"])
        cut = 1 if heads and heads[0]["valeur"] is None else 0
        heads[cut:cut] = [{"nom": langues.t("atelier.star_nom", nom=s["nom"]), "valeur": s["tete"], "genre": s["genre"], "star": True} for s in found]
        # Costumes et coupes des mods (phase 4 du modding) apres ceux du jeu.
        costumes = listing(m.COSTUME_NAMES) + [{"nom": f"{self.nom_mod(c['nom'], c['code'])}  ({c['code']})", "valeur": c["valeur"], "mod": c["dossier"]} for c in mods.COSTUMES_AJOUTES]
        coiffures = listing(m.HAIR_NAMES) + [{"nom": self.nom_mod(c["nom"], c["code"]), "valeur": c["valeur"], "mod": c["dossier"]} for c in mods.COIFFURES_AJOUTEES]
        return self.json({"decors": decors, "scenes": scenes, "tetes": heads, "costumes": costumes,
                          "coiffures": coiffures, "cheveux": listing(m.HAIR_COLORS), "yeux": listing(m.EYE_COLORS), "maquillage": makeup})

    @staticmethod
    def nom_mod(nom, code):
        """Nom d'un ajout d'un mod (mod.json : texte, ou {"fr": ..., "en": ...}) dans la langue du logiciel ; sinon son code."""
        if isinstance(nom, dict):
            nom = nom.get(langues.choisie()) or nom.get("en") or next(iter(nom.values()), None)
        return str(nom).strip() if isinstance(nom, (str, int, float)) and str(nom).strip() else code.replace("_", " ")

    def photo_mod(self, cle, sorte):
        """(cle de la vignette, adresse si elle est deja prise) d'un costume, d'une coupe ou d'un accessoire de mod : la
        photo du mannequin change avec le fichier du modele et les mods actifs."""
        v = self.vue.entries.get(cle) or ("", 0, 0, 0)
        try:
            st = os.stat(v[0])
            empreinte = f"{v[0]}|{st.st_size}|{st.st_mtime_ns}|{mods.empreinte()}|{sorte}"
        except OSError:
            empreinte = f"{cle}|{sorte}"
        photo = hashlib.sha1(empreinte.encode()).hexdigest()[:20]
        return photo, "/app/mods/vignette?cle=" + photo if memoire_disque.lire("vignettes_mods", photo) else None

    def mod_decors(self):
        """Nouveaux decors des mods (phase 3 du modding) pour l'ecran des decors : cle = decor du jeu dont ils jouent les
        scenes, decor_mod = leur modele ; vignette photographiee par la vue (comme les objets des mods)."""
        out = []
        for d in mods.decors_ajoutes(self.vue.entries):
            if d["base"] not in creer.CATALOGUE["decors"] or not creer.CATALOGUE["decors"][d["base"]].get("setid"):
                continue
            nom = d["nom"]
            if isinstance(nom, dict):
                nom = nom.get(langues.choisie()) or nom.get("en") or next(iter(nom.values()), None)
            chemin = mods.modele_de(d["mesh"], self.vue.entries)
            st = os.stat(chemin)
            photo = hashlib.sha1(f"decor|{chemin}|{st.st_size}|{st.st_mtime_ns}|{mods.empreinte()}".encode()).hexdigest()[:20]
            out.append({"cle": d["base"], "decor_mod": d["mesh"], "nom": f"{nom or d['code'].replace('_', ' ')}  ({d['code']})", "setid": m.set_id(d["base"]),
                        "vignette": None, "photo": photo, "mod": d["dossier"],
                        "vignette_url": "/app/mods/vignette?cle=" + photo if memoire_disque.lire("vignettes_mods", photo) else None})
        return out

    def decor_mod_valide(self, decor, cle):
        """Modele de nouveau decor de mod accepte pour le decor du jeu decor (None : decor du jeu seul)."""
        cle = (cle or "").lower()
        return cle if cle and any(d["mesh"] == cle and d["base"] == decor for d in mods.decors_ajoutes(self.vue.entries)) else None

    def prop_choices(self, meta, set_id=None):
        # Ordre propre a un decor (creer.ORDRE_ACCESSOIRES) : les scenes sont listees par setid ; il s'applique quand un
        # seul decor a ce setid (set_diner : 8), sinon ordre du jeu.
        decors = [d for d in creer.CATALOGUE["decors"] if set_id is not None and creer.CATALOGUE["decors"][d].get("setid") and m.set_id(d) == set_id]
        options = creer.prop_options(meta, decors[0] if len(decors) == 1 else None) or ["blank.msh"]
        # Comme le jeu : « Vide » en premier choix ; il ecrit blank.msh dans le film (vu dans un .trl du jeu).
        out, seen = ([{"nom": langues.t("atelier.accessoire_vide"), "valeur": "blank.msh"}] if "blank.msh" not in options else []), set()
        # Un modele peut etre cite deux fois dans la categorie (bouquet : p_rose_dozen.msh) : un seul choix.
        for o in dict.fromkeys(options):
            text = libelles.prop(o, m.TEXT)
            text = text if text not in seen else f"{text} ({o[:-4]})"
            seen.add(text)
            out.append({"nom": text, "valeur": o})
        for valeur, cle in creer.VARIANTES_ACCESSOIRES.get(meta.lower(), []):
            deja = next((c for c in out if c["valeur"].lower() == valeur), None)
            if deja:
                deja["nom"] = langues.t(cle)
            else:
                out.append({"nom": langues.t(cle), "valeur": valeur})
        # Nouveaux animaux des mods (phase 5) : a la place de l'animal du jeu dont ils jouent les scenes.
        for a in mods.ANIMAUX_AJOUTES:
            if a["comme"] in options:
                out.append({"nom": self.nom_mod(a["nom"], a["code"]) + "  (mod)", "valeur": a["valeur"], "mod": a["dossier"]})
        return out

    def thumbnail(self, query, body):
        name = query.get("nom", [""])[0].lower()
        path = libelles.preview(name, self.entries[name]) if name in self.entries else None
        return (open(path, "rb").read(), "image/png") if path else (None, None)

    # StarMaker de l'atelier (starmaker.html) : regle du jeu et fichiers dans fabrique_star.py. La page calcule elle-meme
    # la forme de la tete (blocs des tetes de depart, poses des curseurs) ; le serveur fait le reste (textures du visage,
    # coiffure ajustee a la tete) d'apres un brouillon de la star (stars.BROUILLON), puis l'enregistrement.
    def starmaker_page(self, query, body):
        with open(os.path.join(HERE, "starmaker.html"), "rb") as f:
            return f.read(), "text/html; charset=utf-8"

    def stars_inscrire(self):
        for entries in (self.entries, getattr(getattr(self, "vue", None), "entries", None)):
            if entries is not None:
                stars.inscrire(entries)

    def star_catalogue(self, query, body):
        """Tetes du jeu par sexe (vignette <tete>_h.dds), couleurs des yeux, curseurs du modelage avance, stars."""
        heads = {"m": [], "f": []}
        for label, name in sorted(m.HEAD_NAMES.items(), key=lambda kv: kv[0].lower()):
            g = "f" if name.startswith("head_f_") else "m" if name.startswith("head_m_") else None
            if g:
                heads[g].append({"nom": label, "valeur": name, "vignette": name[:-3] + "_h.dds" if name[:-3] + "_h.dds" in self.entries else None})
        self.stars_inscrire()
        # Traits du visage (StarMaker : « Changer les traits du visage ») : coupes du sexe (sans les _nr, comme son
        # navigateur hair_*.msh), couleurs des cheveux, et pour chaque famille les vignettes du jeu cos_<famille>_N_0 :
        # N = valeur ecrite dans info.sm (0 = rien, n = texture v(n-1)).
        hair = {"m": [], "f": []}
        for label, name in sorted(m.HAIR_NAMES.items(), key=lambda kv: kv[0].lower()):
            g = re.search(r"_([mf])\d", name or "")
            if g:
                # Vignette de la coupe : vignettes.py.
                hair[g.group(1)].append({"nom": label, "valeur": name, **self.vignette_jeu("coiffures", name[:-4])})
        colours = [{"nom": k, "valeur": v} for k, v in m.HAIR_COLORS.items() if v is not None]
        def thumbs(family):
            out, n = [], 0
            while f"{family}_{n}_0.dds" in self.entries:
                out.append({"valeur": n, "vignette": f"{family}_{n}_0.dds"})
                n += 1
            return out
        traits = [{"cle": "sourcils", "nom": langues.t("star.trait.sourcils"), "vignettes": {"m": thumbs("m_cos_eyebrow"), "f": thumbs("f_cos_eyebrow")}},
                  {"cle": "maquillage", "nom": langues.t("star.trait.maquillage"), "vignettes": thumbs("cos_makeupshape")},
                  {"cle": "couleur_fard", "nom": langues.t("star.trait.couleur_fard"), "vignettes": thumbs("cos_makeupcolor")},
                  {"cle": "pilosite", "nom": langues.t("star.trait.pilosite"), "vignettes": thumbs("cos_facialhair")},
                  {"cle": "levres", "nom": langues.t("star.trait.levres"), "vignettes": thumbs("cos_lipstick")}]
        return self.json({"tetes": heads, "yeux": 12, "coupes": hair, "couleurs_cheveux": colours, "traits": traits, "curseurs": [{"groupe": g, "nom": n, "libelle": langues.t("star.curseur." + n) if ("star.curseur." + n) in langues.textes() else n} for g, n, i, k in fabrique_star.curseurs()],
                          "groupes": [{"cle": k, "nom": langues.t("star.groupe." + k)} for k in fabrique_star.GROUPES],
                          "stars": [{"nom": s["nom"], "valeur": s["tete"], "genre": s["genre"]} for s in stars.liste()]})

    # Star Manager (Machinimax phase 3) : stars du StarMaker avec leur portrait, age et poids de leur fiche, et le nombre de
    # films (projets enregistres et film ouvert) qui les utilisent ; suppression = dossier range dans stars.CORBEILLE.
    def star_uses(self, head):
        mark = '"' + head + '"'
        count = 0
        for p in projets.lister():
            if p["dossier"] == self.projet:
                continue
            try:
                with open(os.path.join(projets.dossier(p["dossier"]), projets.FICHIER), encoding="utf-8") as f:
                    count += mark in f.read()
            except OSError:
                pass
        return count + (mark in json.dumps(self.film, ensure_ascii=False))

    def stars_list(self, query, body):
        self.stars_inscrire()
        return self.json([{"tete": s["tete"], "nom": s["nom"], "genre": s["genre"], "age": round(s["age"]), "poids": round(s["poids"]),
                           "films": self.star_uses(s["tete"])} for s in stars.liste()])

    def star_thumbnail(self, query, body):
        name = query.get("nom", [""])[0]
        try:
            return stars.vignette(name), "image/png"
        except (OSError, ValueError):
            return None, None

    def star_delete(self, query, body):
        try:
            stars.supprimer((body or {}).get("tete", ""))
        except (OSError, ValueError) as error:
            return self.json({"ok": False, "erreur": str(error)})
        self.stars_inscrire()
        return self.json({"ok": True})

    def star_hair_thumbnail(self, query, body):
        name = os.path.basename(query.get("nom", [""])[0])
        data = vignettes.lire("coiffures", name[:-4]) if name.endswith(".jpg") else None
        return (data, "image/jpeg") if data else (None, None)

    def star_new(self, query, body):
        return self.json(fabrique_star.defaut("f" if query.get("genre", ["m"])[0] == "f" else "m"))

    def star_load(self, query, body):
        name = query.get("nom", [""])[0]
        try:
            return self.json({"ok": True, "reglages": fabrique_star.lire(name), "tete": name})
        except (OSError, ValueError, struct.error) as error:
            return self.json({"ok": False, "erreur": str(error)})

    def star_blocks(self, query, body):
        """Les 3 blocs (996 sommets x position, normale) d'une tete de depart du jeu, pour le calcul dans la page."""
        name = query.get("tete", [""])[0].lower()
        if not name.endswith(".hd") or name not in self.entries:
            return self.json(None)
        return self.json(fabrique_star.blocs_hd(msh.read(name, self.entries)).astype("float32").round(5).ravel().tolist())

    def star_rig(self, query, body):
        """Squelette du StarMaker pour la page : inverse du repos des 108 os, os et poids des 996 sommets, poses locales
        (quaternion, position) de chaque image de mannequin_sm.anm, image de chaque curseur."""
        r = fabrique_star.rig(self.entries)
        # Matrices en colonnes (ordre de WebGL).
        return self.json({"inv": r["inv"].transpose(0, 2, 1).round(6).ravel().tolist(), "os": r["os"].ravel().tolist(), "poids": r["poids"].round(5).ravel().tolist(),
                          "quats": r["quats"].round(6).ravel().tolist(), "pos": r["pos"].round(6).ravel().tolist(), "images": r["quats"].shape[0],
                          "curseurs": [i for g, n, i, k in fabrique_star.curseurs()]})

    def star_draft(self, query, body):
        """Brouillon de la star en cours : ecrit dans stars.BROUILLON sous un nouveau numero (la vue recharge tout), les
        anciens sont effaces. Renvoie le nom de la tete et ceux des modeles a dessiner."""
        import shutil
        reglages = dict(body.get("reglages") or {})
        self.draft_number = getattr(self, "draft_number", 0) + 1
        os.makedirs(stars.BROUILLON, exist_ok=True)
        for old in os.listdir(stars.BROUILLON):
            if old.startswith("brouillon_") and old != "brouillon_%d" % (self.draft_number - 1):
                shutil.rmtree(os.path.join(stars.BROUILLON, old), ignore_errors=True)
        reglages.update(dossier="brouillon_%d" % self.draft_number)
        try:
            name = fabrique_star.ecrire(reglages, self.entries, racine=stars.BROUILLON, vignette_auto=False)
        except (OSError, ValueError, KeyError, struct.error) as error:
            return self.json({"ok": False, "erreur": str(error)})
        self.stars_inscrire()
        return self.json({"ok": True, "tete": name, **fabrique_star.modeles_vue(reglages, name, self.entries)})

    def star_save(self, query, body):
        """Enregistre la star (fabrique_star.ecrire) avec sa vignette (image PNG de la vue, data URL)."""
        import base64
        from PIL import Image
        reglages = dict(body.get("reglages") or {})
        image = None
        if str(body.get("vignette") or "").startswith("data:image/png;base64,"):
            image = Image.open(io.BytesIO(base64.b64decode(body["vignette"].split(",", 1)[1])))
        try:
            name = fabrique_star.ecrire(reglages, self.entries, image)
        except (OSError, ValueError, KeyError, struct.error) as error:
            return self.json({"ok": False, "erreur": str(error)})
        self.stars_inscrire()
        return self.json({"ok": True, "tete": name, "reglages": fabrique_star.lire(name)})

    def star_png(self, query, body):
        """Texture en PNG pour la page (celles du jeu sont des .dds ; celles calculees par la vue, deja en PNG)."""
        name = query.get("nom", [""])[0]
        if name.endswith(".png"):
            data = self.vue.texture(name)
            return (data, "image/png") if data else (None, None)
        if name.lower() not in self.entries:
            return None, None
        out = io.BytesIO()
        acteurs.dds_image(name.lower(), self.entries).save(out, "PNG")
        return out.getvalue(), "image/png"

    def silhouette(self, query, body):
        """Age et poids de depart d'un acteur (acteur = sa place dans la scene ouverte, film = role du film), ceux de sa
        fiche dans le film (vue3d.age : star du StarMaker, sinon fiche modele de son rang) : les curseurs Age et Poids de la
        salle de relookage partent de la."""
        s = self.film["scenes"][self.current] if self.film["scenes"] else {"acteurs": []}
        try:
            if query.get("acteur", [""])[0] != "":
                k = int(query["acteur"][0])
                actor = s["acteurs"][k]
                index, head = actor.get("film", k), actor.get("tete")
            else:
                index = int(query["film"][0])
                head = (self.film["distribution"][index] or {}).get("tete")
            years, value = self.vue.age(index, head)[:2]
        except (KeyError, IndexError, ValueError, TypeError):
            return self.json({})
        return self.json({"age": round(years, 1), "poids": round(value, 1)})

    def costume_pieces(self, query, body):
        """Pieces d'un costume pour la salle de relookage (acteurs.costume_pieces) : libelle du jeu (COS_JACKET -> Veste),
        options (« Aucun » pour un modele absent, sinon Variante 1, 2...) et option par defaut."""
        name = query.get("costume", [""])[0].lower()
        if name not in self.entries or not name.endswith(".cos"):
            return self.json([])
        # Coupe de l'acteur (choisie, de sa star, sinon celle par defaut) : certaines interdisent le chapeau.
        spec = stars.tenue({"tete": query.get("tete", [""])[0], "coiffure": query.get("coiffure", [""])[0] or None})
        hair = (spec.get("coiffure") or acteurs.DEFAULT_HAIR[stars.genre(spec.get("tete") or "")]).lower()
        no_hat = not acteurs.hat_allowed(hair, self.entries)
        out = []
        for p in acteurs.costume_pieces(name, self.entries):
            options = [{"nom": "Aucun" if o is None else f"Variante {k + (0 if p['liste'] == 't' else 0)}" if p["liste"] == "m" else f"Variante {k + 1}", "valeur": k}
                       for k, o in enumerate(p["options"])]
            out.append({"cle": p["cle"], "nom": machinima_textes.lookup(m.TEXT, p["place"].upper()) or p["place"].replace("cos_", "").capitalize(), "options": options, "defaut": p["defaut"],
                        "bloque": no_hat and p["liste"] == "m" and p["sorte"] == 1, "sorte": p["sorte"] if p["liste"] == "m" else None})
            if p.get("latex"):
                # Masque latex, choisi comme dans le jeu sur ses vignettes cos_latex_head_<masque>_<couleur> (FUN_009ccd90) :
                # chaque masque, chacune de ses couleurs (latex_colours) ; peau = il teint aussi la peau du corps.
                masks = []
                for k in range(1, len(p["options"])):
                    count = acteurs.latex_colours(p["options"][k], self.entries)[1]
                    masks.append({"numero": k, "peau": bool(acteurs.latex_skin(k, 0, self.entries)),
                                  "couleurs": [{"couleur": c, "vignette": f"cos_latex_head_{k}_{c}.dds"} for c in range(count)]})
                out[-1].update(latex=True, masques=masks, vignette_aucun="cos_latex_head_0_0.dds")
        return self.json(out)
        return self.json(out)

    def costume_preview(self, query, body):
        name = query.get("nom", [""])[0].lower()
        entry = self.entries.get(name[:-4] + ".dds") if name.endswith(".cos") else None
        path = libelles.preview(name, entry) if entry else None
        return (open(path, "rb").read(), "image/png") if path else (None, None)

    # Salle de relookage en plein ecran (Machinimax phase 5, 2026-12-16)
    def relook_catalogue(self, query, body):
        """Listes de la salle de relookage : costumes (sexe d'apres le prefixe m_ / f_ / g_ comme la salle d'avant, categorie
        du jeu, vignette en pied de vignettes_costumes), coupes (vignette de vignettes_coiffures), couleurs des cheveux
        (teinte moyenne d'une coupe dans chaque couleur, pour la pastille), couleurs d'iris (vignettes cos_eye_color du jeu)."""
        names = {v: k for k, v in m.COSTUME_NAMES.items() if v}
        label = lambda key: (machinima_textes.lookup(m.TEXT, key.upper()) if key and key != "NONE" else None) or langues.t("relook.autres")
        costumes = []
        for value, name in sorted(names.items(), key=lambda kv: kv[1].lower()):
            key = m.GROUPS.get(value) or "NONE"
            costumes.append({"valeur": value, "nom": name, "genre": value[0] if value[:2] in ("m_", "f_", "g_") else "g",
                             "categorie": key if key != "NONE" else "autres",
                             **self.vignette_jeu("costumes", value[:-4])})
        cats = {c["categorie"] for c in costumes}
        categories = sorted(({"cle": k, "nom": label(k if k != "autres" else None)} for k in cats), key=lambda c: (c["cle"] == "autres", c["nom"].lower()))
        hair = []
        for name, value in sorted(m.HAIR_NAMES.items(), key=lambda kv: (kv[1] is not None, kv[0].lower())):
            g = re.search(r"_([mf])\d", value or "")
            hair.append({"nom": name, "valeur": value, "genre": g.group(1) if g else None,
                         **(self.vignette_jeu("coiffures", value[:-4]) if value else {"vignette": None})})
        # Ajouts des mods (phase 4 du modding) : costumes (categorie Mods), coupes, accessoires ; vignettes photographiees par
        # le mannequin de la salle (vue3d.html photoTenue) sur une tete par defaut de leur sexe.
        for c in mods.COSTUMES_AJOUTES:
            photo, url = self.photo_mod(c["mesh"], "tenue")
            costumes.append({"valeur": c["valeur"], "nom": f"{self.nom_mod(c['nom'], c['code'])}  ({c['code']})", "genre": c["base"][0] if c["base"][:2] in ("m_", "f_", "g_") else "g",
                             "categorie": "mods", "vignette": url, "photo": photo, "mod": c["dossier"]})
        if mods.COSTUMES_AJOUTES:
            categories.append({"cle": "mods", "nom": langues.t("objets.cat.mods")})
        for c in mods.COIFFURES_AJOUTEES:
            photo, url = self.photo_mod(c["mesh"], "coupe")
            hair.append({"nom": self.nom_mod(c["nom"], c["code"]), "valeur": c["valeur"], "genre": c["genre"], "vignette": url, "photo": photo, "mod": c["dossier"]})
        accessoires = []
        for c in mods.ACCESSOIRES_AJOUTES:
            photo, url = self.photo_mod(c["mesh"], "accessoire")
            accessoires.append({"valeur": c["valeur"], "nom": self.nom_mod(c["nom"], c["code"]), "sorte": c["sorte"], "vignette": url, "photo": photo, "mod": c["dossier"]})
        tetes = {}
        for t, _ in m.DEFAULT_ACTORS:
            tetes.setdefault(stars.genre(t), t)
        return self.json({"costumes": costumes, "categories": categories, "coiffures": hair, "accessoires": accessoires, "tetes_photos": tetes,
                          "cheveux": [{"nom": k, "valeur": v, "couleur": self.hair_swatch(v)} for k, v in m.HAIR_COLORS.items()],
                          "yeux": [{"nom": k, "valeur": v, "vignette": f"cos_eye_color_{v}_0.dds" if v is not None and f"cos_eye_color_{v}_0.dds" in self.entries else None}
                                   for k, v in m.EYE_COLORS.items()]})

    def hair_swatch(self, value):
        """Pastille d'une couleur de cheveux : teinte moyenne (pixels opaques) de la coupe hair_70s_m1 dans cette couleur
        (acteurs.HAIR_COLORS : suffixe de la texture). Choix propre au logiciel, pour l'affichage seulement."""
        cache = self.__dict__.setdefault("pastilles_cheveux", {})
        if value not in cache:
            import numpy as np
            name = "hair_70s_m1" + acteurs.HAIR_COLORS.get(value, "") + ".dds"
            try:
                px = np.asarray(acteurs.dds_image(name, self.entries).convert("RGBA").resize((64, 64)), dtype=np.float64).reshape(-1, 4)
                px = px[px[:, 3] > 128][:, :3]
                cache[value] = "#%02x%02x%02x" % tuple(int(c) for c in px.mean(0)) if len(px) else None
            except (KeyError, ValueError, OSError, struct.error):
                cache[value] = None
        return cache[value]

    # Ecran des objets (onglet Props, 2026-12-18) : catalogue des p_*.msh de la vue (vue3d.prop_list), vignette rendue par la
    # vue en 2026-11 (vignettes\objets, reduites en machinima\vignettes_objets\*.jpg 160 x 160) et categorie. Categories
    # DEDUITES des noms des modeles (le jeu n'en donne pas) : regles provisoires, la premiere qui correspond gagne.
    OBJECT_CATEGORIES = [
        ("icones", r"^icon_"),  # icones 3D du terrain du studio
        ("batiments", r"^debug\d"),  # p_debug00..44 : maquettes de batiments
        ("armes", r"gun|pistol|rifle|knife|machete|^axe|bayonet|gr[ae]nade|bomb|dynamite|molotov|panzerfaust|rocketlauncher|missile|morter|sabre|magnum|^shell|cartridge|chainsaw|baseball_bat|stick_bat|night_stik|batong"),
        ("vehicules", r"^car_|^min_|^van|^heli_|spaceship|^space_(pas|tran)|flyingsaucer|mothership|ship_saucer|stagecoach|buggy|mobile_moto|stuntcar|taxi|bike|truck|^bus|^tank|jeep|boat|tractor"),
        ("animaux", r"^aa_|^horse_|^cow_v|^dog_v|^ant$|^cat_|bird|chicken|^pig"),
        ("tournage", r"^cam_|camera|tripod|dolly|clapperboard|directorchair|directormonitor|monitor_1930|^mic|_mic|boom|_stu|smokemachine|film_cannister|script|stanley|crashmatt|stunt|propsbox|megaphone|silouete|^screen|dummy_bp|curtain_costume|clothes_rail|makeup|crane"),
        ("medical", r"hospital|medic|doctor|defibrillator|operatingtable|gurney|microscope|testtube|flask|bunsen|scientist|plazmaball|burnstand|syringe"),
        ("scifi", r"scifi|alien|_tz\d|tz\d_|communicator|scanner|doom_button"),
        ("plantes", r"tree|bush|shrub|hedge|flower|plant|rose|palm|cactus|bracken|bouquet|toadstool|pumpkin|mangrove|tumbleweed|yukka|window_box|veg_scrub"),
        ("rue", r"street|hydrant|dustbin|_bin|^bin|trashcan|rubbish|litter|postbox|mail_box|parkingmetre|phone_booth|sign|fence|fountain|statue|pl[yi]nth|gravestone|puddle|sandbag|crate|pallet|barricade|ramp|drainpipe|^flag|gallow|scarecrow|elec_box|cardboard|turd|campfire|^fire$|weather|parkbench|bench_stone|gas_street|petrol|gallondrum|hose_fire|skid|trafficcone|under_construction|watertower|switchbox|transformer|control_box|alarm_fire|doors_municipal|torch_of_wall|swingbin"),
        ("nourriture", r"bottle|coffee|cup|mug|glass|food|burger|hotdog|pizza|^pie$|cake|cheese|bannana|banana|fruit|sandwich|doughnut|crisps|choc|milk|meat|plate|cutlery|fork|spoon|decanter|champ|cocktail|6_pack|^can$|salt|pepper|menu|messtin|mealtray|platter|tray|coconut|wine|whiskey|soda|drink|bubblegum"),
        ("mobilier", r"chair|sofa|couch|desk|table|bed|bench|stool|cabinet|dresser|shel(f|ves)|wardrobe|lamp|clock|fridge|^bath|piano|juke|parasol|lounger|mirror|curtain|fan|safe_|booth|coffin|sarcophogus|rack|aircon|stepladder|trunk|black_board|cash_register|pinball|television|widescreen|washingmachine|water_cooler|wooden_ladder|seperate_tuner|betamax"),
        ("quotidien", r"phone|mobil|book|bible|newspaper|^pen|notepad|letter|envelope|^card|photo|briefcase|suitcase|handbag|keys|lighter|cirarette|ashtray|money|coin|goldbar|bills|licence|badge|folder|catalogue|calculator|remote|radio|computer|typewrit|flashlight|binoculars|umbrella|brush|lipstick|mascara|compact|perfume|guitar|harmonica|violin|ball|barbell|dumbell|hammer|spade|broom|bucket|hacksaw|shears|rope|plank|mallet|dustpan|tape|hand_|cloth|blanket|candle|ornement|vase|portrait|clock|deck|dice|toy|ticket|wallet|bag|tool\d|trowel|watering_can|vacuum|wash|whistle|whip|walkingstick|lockpick|^match|blender|alarm_digital|box_parcel|paper_napkin|painttin|^pot$|scope|swatshield|white_flag|protest_banner|wrecking_bar|fire_extinguisher|surfboard|weights|chinup|ice_hocky|fag_machine|soft_pack"),
    ]

    # ----- Mods (mods.py, phase 1 du modding, 2026-12-20) : ecran Mods -----
    def mods_reload(self, query=None, body=None):
        """Table des fichiers de l'atelier et de la vue refaite d'apres les mods actifs, calculs oublies."""
        self.vue.recharger_mods()
        mods.inscrire(self.entries)
        self._objets = None
        self.__dict__.pop("pastilles_cheveux", None)
        self.__dict__.pop("catalogue_mods", None)
        return self.mods_list(None, None)

    def mods_list(self, query, body):
        liste = mods.lister(self.vue.entries)
        # Contenu de chaque mod en vignettes : modeles photographies par la vue cachee (mods actifs seulement : la vue ne
        # lit pas les autres), images reduites par le serveur (mods_image).
        for m_ in liste:
            m_["elements"] = []
            for e in mods.elements(m_, self.vue.entries):
                e["nom"] = self.nom_mod(e["nom"], e["code"]) if e["nom"] else None
                if e["type"] == "texture":
                    e["vignette"] = "/app/mods/image?dossier=" + urllib.parse.quote(m_["dossier"]) + "&fichier=" + urllib.parse.quote(e["fichier"])
                elif m_["actif"] and e["dessin"]:
                    chemin = os.path.join(mods.RACINE, m_["dossier"], e["fichier"])
                    try:
                        st = os.stat(chemin)
                        e["photo"] = hashlib.sha1(f"element|{chemin}|{st.st_size}|{st.st_mtime_ns}|{mods.empreinte()}".encode()).hexdigest()[:20]
                        e["vignette"] = "/app/mods/vignette?cle=" + e["photo"] if memoire_disque.lire("vignettes_mods", e["photo"]) else None
                    except OSError:
                        pass
                m_["elements"].append(e)
        return self.json({"mods": liste, "dossier": mods.RACINE})

    def mods_image(self, query, body):
        """Image d'un mod reduite a 160 px (vignette d'un element Texture) ; jamais hors du dossier du mod."""
        base = os.path.realpath(os.path.join(mods.RACINE, os.path.basename((query.get("dossier") or [""])[0])))
        chemin = os.path.realpath(os.path.join(base, (query.get("fichier") or [""])[0]))
        if not chemin.startswith(base + os.sep) or not os.path.isfile(chemin):
            return None, None
        try:
            from PIL import Image
            im = Image.open(chemin).convert("RGBA")
            im.thumbnail((160, 160))
            fond = Image.new("RGBA", im.size, (92, 97, 108, 255))
            fond.alpha_composite(im)
            out = io.BytesIO()
            fond.convert("RGB").save(out, "JPEG", quality=88)
            return out.getvalue(), "image/jpeg"
        except Exception:
            return None, None

    def mods_set(self, query, body):
        body = body or {}
        mods.regler(body.get("ordre"), body.get("inactifs"))
        return self.mods_reload()

    def mods_open_folder(self, query, body):
        d = os.path.basename((body or {}).get("dossier") or "")
        path = os.path.join(mods.RACINE, d) if d else mods.RACINE
        os.makedirs(mods.RACINE, exist_ok=True)
        if not os.path.isdir(path):
            return self.json({"erreur": langues.t("mods.introuvable", nom=d)})
        os.startfile(path)
        return self.json({"ok": True})

    def mods_create(self, query, body):
        try:
            d = mods.creer((body or {}).get("nom") or "Mod")
        except OSError as e:
            return self.json({"erreur": str(e)})
        return self.json({**json.loads(self.mods_reload()[0]), "cree": d})

    def mods_delete(self, query, body):
        d = (body or {}).get("dossier") or ""
        try:
            mods.supprimer(d)
        except ValueError as e:
            cle, valeurs = e.args[0]
            return self.json({"erreur": langues.t(cle, **valeurs)})
        except OSError as e:
            return self.json({"erreur": langues.t("mods.supprimer_erreur", nom=d, erreur=str(e))})
        return self.json({**json.loads(self.mods_reload()[0]), "supprime": d})

    def mods_install(self, query, body):
        body = body or {}
        try:
            d = mods.installer(body.get("nom"), body.get("donnees") or "")
        except (ValueError, OSError, zipfile.BadZipFile) as e:
            return self.json({"erreur": langues.t("mods.zip_illisible", nom=body.get("nom") or "", erreur=str(e))})
        return self.json({**json.loads(self.mods_reload()[0]), "cree": d})

    def mods_preview(self, query, body):
        p = mods.apercu(os.path.basename((query.get("dossier") or [""])[0]))
        if not p:
            return None, None
        with open(p, "rb") as f:
            return f.read(), "image/png" if p.endswith(".png") else "image/jpeg"

    def mods_search(self, query, body):
        """Fichiers du jeu a copier dans un mod : nom, et pour un modele ses textures."""
        out, jeu = [], mods._base(self.vue.entries)
        for n in mods.chercher((query.get("texte") or [""])[0], self.vue.entries):
            try:
                sorte = gltf_export.sorte(n, jeu)
            except Exception:
                sorte = None
            out.append({"nom": n, "textures": mods.textures_du_modele(n, jeu) if n.endswith(".msh") else [], "glb": sorte})
        return self.json(out)

    def mods_export(self, query, body):
        """Modifier (phase 2 du modding) : element du jeu en .glb dans un mod, pour Blender."""
        body = body or {}
        nom = (body.get("nom") or "").lower()
        try:
            chemin, bilan = mods.exporter_glb(nom, os.path.basename(body.get("dossier") or ""), self.vue.entries, self.vue.geometry)
        except FileExistsError as e:
            return self.json({"erreur": langues.t("mods.deja_la", nom=str(e))})
        except KeyError:
            return self.json({"erreur": langues.t("mods.export_impossible", nom=nom, erreur=langues.t("mods.pas_exportable"))})
        except Exception as e:
            return self.json({"erreur": langues.t("mods.export_impossible", nom=nom, erreur=str(e) or type(e).__name__)})
        return self.json({**json.loads(self.mods_reload()[0]), "exporte": chemin, "bilan": bilan})

    def mods_copy(self, query, body):
        body = body or {}
        try:
            chemin = mods.copier_du_jeu((body.get("nom") or "").lower(), os.path.basename(body.get("dossier") or ""), self.vue.entries, body.get("png", True))
        except FileExistsError as e:
            return self.json({"erreur": langues.t("mods.deja_la", nom=str(e))})
        except (KeyError, OSError, ValueError) as e:
            return self.json({"erreur": langues.t("mods.copie_impossible", nom=body.get("nom") or "", erreur=str(e))})
        return self.json({**json.loads(self.mods_reload()[0]), "copie": chemin})

    # Creation d'un mod (ecran Mods, 2026-12-21) : modeles du jeu d'un type, a choisir dans une grille de vignettes avant de
    # les exporter dans un mod (en remplacement, ou comme base d'un nouvel element). Categories des accessoires DEDUITES
    # de leurs noms (le jeu n'en donne pas) : regles provisoires, la premiere qui correspond gagne.
    MOD_TYPES = ("objet", "animal", "decor", "costume", "coiffure", "accessoire")
    ACCESSORY_CATEGORIES = [
        ("chapeaux", r"^hat_|^headdress_|hardhat|helmet|_cap_|beret"),
        ("masques", r"^latex_|mask|surgical"),
        ("lunettes", r"glass|glases|goggle|monocle"),
        ("cravates", r"tie_|_tie|bowtie"),
        ("bijoux", r"necklace|pearl|jewel|bracelet|watch|earring|_ring"),
        ("echarpes", r"scarf|collar|apron"),
        ("ceintures", r"belt|holster|pads|pack|duffel|_epp|bag"),
    ]

    def mods_catalog(self, query, body):
        """Modeles du jeu d'un type (MOD_TYPES) : [{fichier (a exporter), nom, code, categorie, vignette | photo (vignette a
        photographier par la vue cachee, vue3d.html photoObjet), remplace (dossier du mod qui le remplace)}] et categories."""
        sorte = (query.get("type") or [""])[0]
        cache = self.__dict__.setdefault("catalogue_mods", {})
        if sorte not in self.MOD_TYPES:
            return self.json({"elements": [], "categories": []})
        if sorte not in cache:
            jeu, out = mods._base(self.vue.entries), []
            cat_nom = lambda k: langues.t("objets.cat." + k)
            if sorte in ("objet", "animal"):
                for p in self.vue.prop_list():
                    stem = p["mesh"][:-4].lower()
                    if p["mesh"] not in jeu:
                        continue
                    short = stem[2:] if stem.startswith("p_") else stem
                    cat = next((k for k, rx in self.OBJECT_CATEGORIES if re.search(rx, short)), "autres")
                    if (cat == "animaux") != (sorte == "animal"):
                        continue
                    out.append({"fichier": p["mesh"], "nom": p["nom"].split("  (")[0], "code": stem, "categorie": cat,
                                "sorte": "objets", "vignette": None})
                cles = sorted({o["categorie"] for o in out}, key=lambda k: (k == "autres", cat_nom(k).lower()))
                categories = [{"cle": k, "nom": cat_nom(k)} for k in cles] if sorte == "objet" else []
            elif sorte == "decor":
                for label, key in sorted(m.DECORS.items(), key=lambda kv: kv[0].lower()):
                    mesh = creer.CATALOGUE["decors"][key]["mesh"].lower()
                    out.append({"fichier": mesh, "nom": re.sub(r"\s+\([^)]*\)\s*$", "", label), "code": key, "base": key, "categorie": None,
                                "vignette": "/app/vignette?nom=" + mesh[:-4] + ".dds" if mesh[:-4] + ".dds" in jeu else None})
                categories = []
            elif sorte == "costume":
                label = lambda key: (machinima_textes.lookup(m.TEXT, key.upper()) if key and key != "NONE" else None) or langues.t("relook.autres")
                for name, value in sorted(m.COSTUME_NAMES.items(), key=lambda kv: kv[0].lower()):
                    if not value or value not in jeu:
                        continue
                    key = m.GROUPS.get(value) or "NONE"
                    out.append({"fichier": value, "nom": name.split("  (")[0], "code": value[:-4], "categorie": key if key != "NONE" else "autres",
                                "sorte": "costumes", "genre": value[0] if value[:2] in ("m_", "f_") else None, "vignette": None})
                cles = sorted({o["categorie"] for o in out}, key=lambda k: (k == "autres", label(k if k != "autres" else None).lower()))
                categories = [{"cle": k, "nom": label(k if k != "autres" else None)} for k in cles]
            elif sorte == "coiffure":
                for name, value in sorted(m.HAIR_NAMES.items(), key=lambda kv: kv[0].lower()):
                    if not value or value not in jeu:
                        continue
                    g = re.search(r"_([mf])\d", value)
                    out.append({"fichier": value, "nom": name, "code": value[:-4], "categorie": g.group(1) if g else "autres",
                                "sorte": "coiffures", "genre": g.group(1) if g else None, "vignette": None})
                categories = [{"cle": k, "nom": langues.t("mods.genre_" + k)} for k in ("m", "f", "autres") if any(o["categorie"] == k for o in out)]
            else:
                # Accessoires : une tuile par modele, sans ses variantes de corps (_enh, _fat) ni ses niveaux de detail (_l1...).
                noms = sorted(k for k in jeu if k.endswith(".msh") and k.startswith(("acc_", "hat_", "headdress_", "latex_"))
                              and not re.search(r"_(enh|fat|l\d)\.msh$", k))
                for n in noms:
                    stem = n[:-4]
                    cat = next((k for k, rx in self.ACCESSORY_CATEGORIES if re.search(rx, stem)), "autres")
                    g = re.match(r"(?:acc|hat|latex)_([mf])_", stem)
                    titre = re.sub(r"^(acc|hat|headdress|latex)_([mf]_)?", "", stem).replace("_", " ").strip()
                    out.append({"fichier": n, "nom": titre.capitalize() or stem, "code": stem, "categorie": cat, "genre": g.group(1) if g else None, "vignette": None})
                cles = [k for k, _ in self.ACCESSORY_CATEGORIES if any(o["categorie"] == k for o in out)] + (["autres"] if any(o["categorie"] == "autres" for o in out) else [])
                categories = [{"cle": k, "nom": langues.t("mods.cat_acc." + k)} for k in cles]
            cache[sorte] = (out, categories)
        out, categories = cache[sorte]
        # Ce qui change avec les mods : modele remplace, vignettes photographiees depuis.
        elements = []
        for o in out:
            e = dict(o)
            e["remplace"] = mods.remplace_par(o["fichier"], self.vue.entries)
            if e.get("sorte"):
                e.update(self.vignette_jeu(e["sorte"], o["fichier"][:-4].lower()))
            elif not e["vignette"]:
                # La vue photographie le modele lu, donc celui du mod qui le remplace : la cle change avec les mods.
                e["photo"] = hashlib.sha1(f"jeu2|{o['fichier']}|{mods.empreinte() if e['remplace'] else ''}".encode()).hexdigest()[:20]
                if memoire_disque.lire("vignettes_mods", e["photo"]):
                    e["vignette"] = "/app/mods/vignette?cle=" + e["photo"]
            elements.append(e)
        return self.json({"elements": elements, "categories": categories})

    def mods_make(self, query, body):
        """Fiche de creation de l'ecran Mods : ecrit l'element (mods.fabriquer), puis relit les mods."""
        b = body or {}
        try:
            r = mods.fabriquer(b.get("type"), b.get("mode"), b.get("fichier"), self.vue.entries, self.vue.geometry, dossier=b.get("dossier") or None,
                               nouveau_mod=b.get("nouveau_mod"), code=b.get("code"), nom=b.get("nom") if isinstance(b.get("nom"), dict) else None,
                               contenu=b.get("contenu") or "modele", png=b.get("png", True), base_decor=b.get("base"), categorie=b.get("categorie"))
        except ValueError as e:
            cle, valeurs = e.args[0] if e.args and isinstance(e.args[0], tuple) else ("mods.fab_erreur", {"erreur": str(e)})
            return self.json({"erreur": langues.t(cle, **valeurs)})
        except KeyError:
            return self.json({"erreur": langues.t("mods.export_impossible", nom=b.get("fichier") or "", erreur=langues.t("mods.pas_exportable"))})
        except Exception as e:
            return self.json({"erreur": langues.t("mods.fab_erreur", erreur=str(e) or type(e).__name__)})
        return self.json({**json.loads(self.mods_reload()[0]), "fabrique": r})

    def objects_list(self, query, body):
        if getattr(self, "_objets", None) is None:
            out = []
            for p in self.vue.prop_list():
                stem = p["mesh"][:-4].lower()
                short = stem[2:] if stem.startswith("p_") else stem
                category = next((k for k, rx in self.OBJECT_CATEGORIES if re.search(rx, short)), "autres")
                out.append({"mesh": p["mesh"], "nom": p["nom"].split("  (")[0], "code": stem, "categorie": category,
                            **self.vignette_jeu("objets", stem)})
            # Objets des mods (phase 3) : nouveaux objets (categorie "mods" sauf autre choix du mod.json), et vignette
            # refaite par la vue pour un objet du jeu dont un mod remplace le modele.
            for a in mods.objets_ajoutes(self.vue.entries):
                nom = a["nom"]
                if isinstance(nom, dict):
                    nom = nom.get(langues.choisie()) or nom.get("en") or next(iter(nom.values()), None)
                cat = a["categorie"] if a["categorie"] in {k for k, _ in self.OBJECT_CATEGORIES} else "mods"
                out.append({"mesh": a["mesh"], "nom": str(nom or a["code"].replace("_", " ")), "code": a["code"], "categorie": cat, "vignette": None, "mod": a["dossier"]})
            for o in out:
                chemin = mods.modele_utilise(o["mesh"], self.vue.entries)
                if chemin:
                    st = os.stat(chemin)
                    o["photo"] = hashlib.sha1(f"{chemin}|{st.st_size}|{st.st_mtime_ns}|{mods.empreinte()}".encode()).hexdigest()[:20]
                    o["vignette"] = "/app/mods/vignette?cle=" + o["photo"] if memoire_disque.lire("vignettes_mods", o["photo"]) else None
            self._objets = out
        # Menu : categories par ordre alphabetique de leur nom, "Autres" a la fin.
        cats = sorted(({"cle": k, "nom": langues.t("objets.cat." + k)} for k, _ in self.OBJECT_CATEGORIES), key=lambda c: c["nom"].lower())
        if any(o["categorie"] == "mods" for o in self._objets):
            cats.append({"cle": "mods", "nom": langues.t("objets.cat.mods")})
        return self.json({"objets": self._objets, "categories": cats + [{"cle": "autres", "nom": langues.t("objets.cat.autres")}]})

    def mods_thumbnail(self, query, body):
        """Vignette d'un objet de mod (photographiee par la vue, vue3d.html photoObjet) : lue (GET cle) ou rangee (POST)."""
        if body:
            cle, image = str(body.get("cle") or ""), str(body.get("image") or "")
            if not image.startswith("data:image/jpeg;base64,"):
                return self.json({"url": None})
            data, du_jeu = base64.b64decode(image.split(",", 1)[1]), vignettes.lire_cle(cle)
            if du_jeu:
                # Element du jeu sans mod : garde pour toujours. Remplace par un mod entre-temps : avec les photos des mods.
                cle = self.vignette_jeu(*du_jeu).get("photo", "")
                if vignettes.lire_cle(cle):
                    vignettes.ecrire(*du_jeu, data)
                    url = vignettes.adresse(*du_jeu)
            if not vignettes.lire_cle(cle):
                cle = re.sub(r"[^0-9a-f]", "", cle)[:20]
                if not cle:
                    return self.json({"url": None})
                memoire_disque.ecrire("vignettes_mods", cle, data)
                url = "/app/mods/vignette?cle=" + cle
            for o in getattr(self, "_objets", None) or []:
                if o.get("photo") == cle:
                    o["vignette"] = url
            return self.json({"url": url})
        return memoire_disque.lire("vignettes_mods", query.get("cle", [""])[0]) or b"", "image/jpeg"

    def object_thumbnail(self, query, body):
        name = os.path.basename(query.get("nom", [""])[0])
        data = vignettes.lire("objets", name[:-4]) if name.endswith(".jpg") else None
        return (data, "image/jpeg") if data else (None, None)

    def costume_thumbnail(self, query, body):
        name = os.path.basename(query.get("nom", [""])[0])
        data = vignettes.lire("costumes", name[:-4]) if name.endswith(".jpg") else None
        return (data, "image/jpeg") if data else (None, None)

    def mannequin(self, query, body):
        """Acteur seul habille de sa tenue d'essai (mannequin de la salle de relookage, vue3d.html?mannequin=1) : modeles
        d'acteurs.actor_view, debout a l'origine, avec l'age et le poids de sa fiche (comme /app/silhouette : acteur = sa place
        dans la scene ouverte, film = role du film). La tenue n'est ecrite nulle part."""
        head = body.get("tete") or ""
        if head in ("f", "m"):
            head = next((t for t, _ in m.DEFAULT_ACTORS if stars.genre(t) == head), m.DEFAULT_ACTORS[0][0])
        spec = {**self.look(dict(body.get("tenue") or {})), "tete": head, "role": 0}
        if not spec.get("costume"):
            spec["costume"] = next(c for t, c in m.DEFAULT_ACTORS if stars.genre(t) == stars.genre(head))
        s = self.film["scenes"][self.current] if self.film["scenes"] else {"acteurs": []}
        try:
            if body.get("acteur") is not None:
                actor = s["acteurs"][int(body["acteur"])]
                index = actor.get("film", int(body["acteur"]))
            else:
                index = int(body.get("film") or 0)
            age = self.vue.age(index, head)
        except (KeyError, IndexError, ValueError, TypeError):
            age = (30, 60)
        try:
            return self.json({"vue": acteurs.actor_view(spec, (0, 0, 0, 0), self.vue.entries, age)})
        except (KeyError, ValueError, IndexError, struct.error) as error:
            return self.json({"erreur": str(error)})

    # Vignettes des pieces du costume (2026-12-18) : photos prises par le mannequin (vue3d.html photosPieces), rangees par
    # memoire_disque (espace "vignettes_pieces") sous leur cle (tete, fiche, tenue, piece, option : tout ce qui change
    # l'image) : refaites quand le programme ou les archives changent, taille bornee avec les autres calculs. Les stars du
    # StarMaker (tetes ud_) n'y vont jamais (regle de memoire_disque) : l'atelier les garde en memoire le temps de la seance.
    # Vignette absente : reponse vide (pas de 404 dans la console a chaque piece pas encore photographiee).
    def piece_thumbnail(self, query, body):
        import memoire_disque
        return memoire_disque.lire("vignettes_pieces", query.get("cle", [""])[0]) or b"", "image/jpeg"

    def piece_thumbnail_save(self, query, body):
        import base64, memoire_disque
        image = str(body.get("image") or "")
        if not body.get("cle") or not image.startswith("data:image/jpeg;base64,"):
            return self.json({"ok": False})
        memoire_disque.ecrire("vignettes_pieces", str(body["cle"]), base64.b64decode(image.split(",", 1)[1]))
        return self.json({"ok": True})

    # Costumes sauvegardes (bouton Sauvegarder le costume) : un fichier .json par tenue (nom, sexe, tenue sans l'age ni le
    # poids, qui sont ceux de l'acteur) et sa photo .jpg prise sur le mannequin, a cote du dossier des projets.
    @staticmethod
    def outfits_folder():
        return os.path.join(os.path.dirname(projets.PROJETS), "Costumes")

    def outfits_list(self, query, body):
        folder, out = self.outfits_folder(), []
        if os.path.isdir(folder):
            for f in os.listdir(folder):
                if f.endswith(".json"):
                    try:
                        with open(os.path.join(folder, f), encoding="utf-8") as fh:
                            data = json.load(fh)
                    except (OSError, ValueError):
                        continue
                    key = f[:-5]
                    out.append({"cle": key, "nom": data.get("nom") or key, "genre": data.get("genre"), "tenue": data.get("tenue") or {},
                                "image": "/app/tenue/image?nom=" + key if os.path.isfile(os.path.join(folder, key + ".jpg")) else None, "date": data.get("date", "")})
        out.sort(key=lambda t: t["date"], reverse=True)
        return self.json(out)

    def outfit_save(self, query, body):
        import base64
        name = str(body.get("nom") or "").strip()[:60]
        if not name:
            return self.json({"ok": False})
        folder = self.outfits_folder()
        os.makedirs(folder, exist_ok=True)
        key = os.path.basename(str(body.get("remplacer") or "")) or time.strftime("%Y_%m_%d_%H_%M_%S")
        while not body.get("remplacer") and os.path.exists(os.path.join(folder, key + ".json")):
            key += "_"
        tenue = {k: v for k, v in self.look(dict(body.get("tenue") or {})).items() if k not in ("vieillir", "grossir")}
        with open(os.path.join(folder, key + ".json"), "w", encoding="utf-8") as fh:
            json.dump({"nom": name, "genre": body.get("genre"), "tenue": tenue, "date": time.strftime("%Y-%m-%d %H:%M:%S")}, fh, ensure_ascii=False, indent=1)
        image = str(body.get("image") or "")
        if image.startswith("data:image/jpeg;base64,"):
            with open(os.path.join(folder, key + ".jpg"), "wb") as fh:
                fh.write(base64.b64decode(image.split(",", 1)[1]))
        return self.json({"ok": True, "cle": key})

    def outfit_image(self, query, body):
        name = os.path.basename(query.get("nom", [""])[0])
        path = os.path.join(self.outfits_folder(), name + ".jpg")
        return (open(path, "rb").read(), "image/jpeg") if name and os.path.isfile(path) else (None, None)

    # Le film
    def get_film(self, query, body):
        def star_name(a):
            # Nom de la star (aussi pour une star supprimee dans le Star Manager, que le film utilise encore).
            try:
                return stars.info(a["tete"])["nom"] if a and stars.est_star(a.get("tete")) else None
            except (OSError, ValueError, struct.error):
                return None
        roles = [{"nom": self.film_role_name(k), "acteur": a, "nom_star": star_name(a), "rang": langues.t("rang." + vue3d.film_rank(k)), "couleur": vue3d.PUPPET_COLOURS[vue3d.film_rank(k)]}
                 for k, a in enumerate(self.film["distribution"])]
        # Scenes du Scene Creator changees dans sa bibliotheque depuis leur copie dans le film.
        old = [i for i, s in enumerate(self.film["scenes"]) if s.get("creee") and scenes_creees.perimee(s)]
        return self.json({**self.film, "courante": self.current, "roles_film": roles, "perimees": old})

    # Scenes du Scene Creator dans le film (scenes_creees.entrer) : copies, avec la distribution du film.
    def created_list(self, query, body):
        return self.json({"scenes": scenes_creees.lister()})

    def created_source(self, query, body):
        """Dossier de la bibliotheque de la scene ouverte, pour la modifier dans le Scene Creator."""
        s = self.film["scenes"][self.current] if self.film["scenes"] else {}
        if not s.get("creee"):
            return self.json({"erreur": langues.t("creat.aucune")})
        try:
            return self.json({"dossier": scenes_creees.rendre_a_la_bibliotheque(s)})
        except OSError as e:
            return self.json({"erreur": str(e)})

    def enter_created(self, s, folder):
        """La scene creee du dossier `folder` prend la place du contenu de la scene de film s ; faux si elle est illisible."""
        copie = {**s}
        try:
            folder = os.path.basename(str(folder or ""))
            if scenes_creees.lire(folder)["decor"] not in creer.CATALOGUE["decors"]:
                return False
            scenes_creees.entrer(copie, folder)
        except (OSError, ValueError, KeyError, TypeError):
            return False
        copie["decor_mod"] = self.decor_mod_valide(copie["decor"], copie.get("decor_mod"))
        if not copie["decor_mod"]:
            del copie["decor_mod"]
        if not copie.get("etalonnage") and self.grading_of_decor(copie["decor"], other_than=s):
            copie["etalonnage"] = self.grading_of_decor(copie["decor"], other_than=s)
        # Plans du film qui suivent un acteur (numero parmi les acteurs de la scene) : le meme role apres la mise a jour.
        joues = lambda x: [x["creation"]["roles"][a["role"]]["id"] for a in x["acteurs"]]
        avant = joues(s) if s.get("creee") and s["creation"]["uid"] == copie["creation"]["uid"] else None
        reprise = avant is not None and (copie.get("camera") or None) == (s.get("camera") or None) != copie["creation"]["ambiance"].get("camera")
        s.clear()
        s.update(copie)
        self.cast(s, relink="liens" not in s)
        if reprise and avant != joues(s):
            s["camera"], apres = json.loads(json.dumps(s["camera"])), joues(s)
            for plan in s["camera"].get("plans") or []:
                for key in ("suivi", "accompagne", "pdc"):
                    n = (plan.get(key) or {}).get("acteur")
                    if n is None:
                        continue
                    if n < len(avant) and avant[n] in apres:
                        plan[key]["acteur"] = apres.index(avant[n])
                    elif key == "pdc":
                        del plan[key]["acteur"]
                    else:
                        del plan[key]
        return True

    @staticmethod
    def leave_created(s):
        """La scene de film redevient une scene du jeu."""
        for key in ("creee", "creation", "retires"):
            s.pop(key, None)


    def add_scene(self, after=None, decor=None, scene=None, decor_mod=None):
        scenes = self.film["scenes"]
        decor = decor or (scenes[self.current]["decor"] if scenes else "set_bar")
        available = m.SCENES_BY_SET[m.set_id(decor)]
        if scene not in available:
            scene = "2_critical_conversation" if "2_critical_conversation" in available else sorted(available)[0]
        s = {"scene": scene, "decor": decor, "modele": 1, "id": uuid.uuid4().hex[:12]}
        if decor_mod:
            s["decor_mod"] = decor_mod
        # Etalonnage de l'image : celui d'une scene du film dans ce decor (la lumiere change d'un decor a l'autre).
        if scenes and self.grading_of_decor(decor):
            s["etalonnage"] = self.grading_of_decor(decor)
        self.cast(s, keep=False)
        scenes.insert(len(scenes) if after is None else after + 1, s)
        self.current = next(i for i, x in enumerate(scenes) if x is s)
        self.open_current()

    @staticmethod
    def clean_grading(r):
        """Reglages d'etalonnage valides (vue3d.html etalReglages) : auto (oui/non), luminosite (diaphragmes), contraste, saturation."""
        if not isinstance(r, dict):
            return {}
        out = {}
        for key, low, high in (("luminosite", -2.0, 2.0), ("contraste", 0.3, 2.0), ("saturation", 0.0, 2.0)):
            try:
                if key in r:
                    out[key] = round(min(high, max(low, float(r[key]))), 3)
            except (TypeError, ValueError):
                pass
        if "auto" in r:
            out["auto"] = bool(r["auto"])
        return out

    def grading_of_decor(self, decor, other_than=None):
        """Etalonnage d'une autre scene du film dans ce decor (la derniere qui en a un), sinon None."""
        for s in reversed(self.film["scenes"]):
            if s is not other_than and s.get("decor") == decor and s.get("etalonnage"):
                return dict(s["etalonnage"])
        return None

    def language(self, query, body):
        """Langue du logiciel (langues.py) : {code} l'enregistre ; renvoie la langue choisie et la liste."""
        if body and body.get("code") and body["code"] != langues.choisie() and langues.choisir(str(body["code"])):
            m.relire_libelles()
            with self.vue.lock:
                self.vue.texts = m.TEXT
                self.vue.props = None
        return self.json({"code": langues.choisie(), "langues": [{"code": c, "nom": n} for c, n in langues.disponibles()]})

    def sang(self, query, body):
        """Option "Sang" de la vue (fichier SANG) : {niveau, couleur} a changer, ou {} ; renvoie le reglage garde."""
        try:
            with open(SANG, encoding="utf-8") as f:
                garde = json.load(f)
        except (OSError, ValueError):
            garde = {}
        garde = garde if isinstance(garde, dict) else {}
        neuf = {k: v for k, v, bons in (("niveau", (body or {}).get("niveau"), ("0", "0.5", "1", "2")), ("couleur", (body or {}).get("couleur"), ("fx_blood.dds", "fx_blood_green.dds", "fx_blood_black.dds"))) if v in bons}
        if neuf:
            garde.update(neuf)
            os.makedirs(os.path.dirname(SANG), exist_ok=True)
            with open(SANG + ".tmp", "w", encoding="utf-8") as f:
                json.dump(garde, f)
            os.replace(SANG + ".tmp", SANG)
        return self.json(garde)

    def etalonnages(self, query, body):
        """Prereglages d'etalonnage (fichier ETALONNAGES) : {action: liste | enregistrer (nom, reglages) | supprimer (nom) |
        decor (reglages : appliques a toutes les scenes du film dans le decor de la scene ouverte)}. Renvoie la liste."""
        body = body or {}
        try:
            with open(ETALONNAGES, encoding="utf-8") as f:
                presets = json.load(f)
        except (OSError, ValueError):
            presets = {}
        if not isinstance(presets, dict):
            presets = {}
        action, name = body.get("action"), str(body.get("nom") or "").strip()[:60]
        result = {}
        if action in ("enregistrer", "supprimer") and name:
            if action == "enregistrer":
                presets[name] = self.clean_grading(body.get("reglages"))
            else:
                presets.pop(name, None)
            os.makedirs(os.path.dirname(ETALONNAGES), exist_ok=True)
            with open(ETALONNAGES + ".tmp", "w", encoding="utf-8") as f:
                json.dump(presets, f, ensure_ascii=False, indent=1)
            os.replace(ETALONNAGES + ".tmp", ETALONNAGES)
        elif action == "decor" and self.film["scenes"]:
            decor = self.film["scenes"][self.current]["decor"]
            grading = self.clean_grading(body.get("reglages")) or None
            count = 0
            for s in self.film["scenes"]:
                if s.get("decor") == decor:
                    s["etalonnage"] = dict(grading) if grading else None
                    count += 1
            self.vue.version += 1
            result["scenes"] = count
        result["prereglages"] = [{"nom": k, "reglages": v} for k, v in sorted(presets.items(), key=lambda kv: kv[0].lower())]
        return self.json(result)

    def eclairages(self, query, body):
        """Prereglages d'eclairage (fichier ECLAIRAGES) : {action: liste | enregistrer (nom, prereglage {decor, eclairage,
        etalonnage?}) | supprimer (nom) | decor (eclairage : donne a toutes les scenes du film dans le decor de la scene
        ouverte)}. L'eclairage (reglages d'ensemble et projecteurs, vue3d.html fillEclairage) est garde tel que la vue
        l'envoie, l'etalonnage passe par clean_grading. Renvoie la liste."""
        body = body or {}
        try:
            with open(ECLAIRAGES, encoding="utf-8") as f:
                presets = json.load(f)
        except (OSError, ValueError):
            presets = {}
        if not isinstance(presets, dict):
            presets = {}
        action, name = body.get("action"), str(body.get("nom") or "").strip()[:60]
        result = {}
        if action in ("enregistrer", "supprimer") and name:
            if action == "enregistrer":
                p = body.get("prereglage")
                if not isinstance(p, dict) or not isinstance(p.get("eclairage"), dict) or len(json.dumps(p)) > 200000:
                    return self.json({"erreur": "prereglage"})
                entry = {"decor": str(p.get("decor") or "")[:80], "eclairage": p["eclairage"]}
                if isinstance(p.get("etalonnage"), dict):
                    entry["etalonnage"] = self.clean_grading(p["etalonnage"])
                presets[name] = entry
            else:
                presets.pop(name, None)
            os.makedirs(os.path.dirname(ECLAIRAGES), exist_ok=True)
            with open(ECLAIRAGES + ".tmp", "w", encoding="utf-8") as f:
                json.dump(presets, f, ensure_ascii=False, indent=1)
            os.replace(ECLAIRAGES + ".tmp", ECLAIRAGES)
        elif action == "decor" and self.film["scenes"]:
            decor = self.film["scenes"][self.current]["decor"]
            lighting = body.get("eclairage") if isinstance(body.get("eclairage"), dict) and body.get("eclairage") else None
            count = 0
            for s in self.film["scenes"]:
                if s.get("decor") == decor:
                    # Lampes torches (vue3d.html torchesScene) : propres a chaque scene, elles gardent leurs reglages.
                    torches = (s.get("eclairage") or {}).get("torches")
                    new = {k: v for k, v in json.loads(json.dumps(lighting or {})).items() if k != "torches"}
                    if torches:
                        new["torches"] = torches
                    s["eclairage"] = new or None
                    count += 1
            self.vue.version += 1
            result["scenes"] = count
        result["prereglages"] = [{"nom": k, **v} for k, v in sorted(presets.items(), key=lambda kv: kv[0].lower()) if isinstance(v, dict)]
        return self.json(result)

    def weather_allowed(self, s):
        mesh = creer.CATALOGUE["decors"][s["decor"]]["mesh"]
        kind = next((o["type"] for o in meteo.menu(self.entries, {}) if o["nom"].lower() == s["meteo"].lower()), 0)
        return meteo.allowed(kind, mesh, self.entries)

    def info(self, s):
        if s.get("creee"):
            return {"flm": None, "requis": 0, "categories": [], "accessoires": []}
        return m.SCENES_BY_SET[m.set_id(s["decor"])][s["scene"]]

    def role_count(self, s):
        if s.get("creee"):
            return len(s["creation"]["roles"])
        if s["scene"] not in self.counts.setdefault(s["decor"], {}):
            self.counts[s["decor"]][s["scene"]] = len(flm.role_list(self.info(s)["flm"], self.entries))
        return self.counts[s["decor"]][s["scene"]]

    def roles(self, query, body):
        """Pantins de la scene courante : role de la scene ou figurant, et l'acteur qui le joue."""
        if not self.film["scenes"]:
            return self.json([])
        s = self.film["scenes"][self.current]
        made = s["creation"]["roles"] if s.get("creee") else None
        roles = [{"figurant": False}] * len(made) if made is not None else flm.role_list(self.info(s)["flm"], self.entries)
        taken = {a.get("role", i): i for i, a in enumerate(s["acteurs"])}
        requis = max(self.info(s)["requis"], 1) if made is None else 0
        links = s.setdefault("liens", {})
        out = []
        for r in range(len(roles)):
            rank = vue3d.role_rank(roles, r, requis, links)
            nom = made[r].get("nom") if made is not None else None
            out.append({"numero": r, "nom": nom or vue3d.role_name(roles, r), "acteur": taken.get(r), "obligatoire": r < requis, "film": links.get(str(r)),
                        "rang": langues.t("rang." + rank), "couleur": vue3d.PUPPET_COLOURS[rank]})
        return self.json(out)

    # Distribution du film
    # Comme le jeu : la tete est l'acteur, la meme dans tout le film. La tenue (costume, coiffure, maquillage...) du role
    # du film est celle que recoit chaque nouvelle scene ; une retouche dans une scene ne vaut que pour elle.
    SHARED = ("tete",)

    @staticmethod
    def film_role_name(k):
        return langues.t(("commun.role_principal", "commun.second_role", "commun.second_role")[k]) if k < 3 else langues.t("commun.role_n", n=k + 1)

    def default_links(self, s):
        """Comme le jeu : le 1er role de la scene revient au role principal du film, le 2e au second role, etc."""
        if s.get("creee"):
            s["liens"] = {str(k): k for k in range(min(self.role_count(s), len(self.film["distribution"])))}
            return
        roles = flm.role_list(self.info(s)["flm"], self.entries)
        playable = [r for r in range(len(roles)) if not roles[r]["figurant"]]
        s["liens"] = {str(r): k for k, r in enumerate(playable[:len(self.film["distribution"])])}

    def apply_film(self, s):
        """Acteurs de la scene : ceux du film aux roles relies (tete du film, tenue propre a la scene), puis les autres."""
        dist, links = self.film["distribution"], s.setdefault("liens", {})
        count = self.role_count(s)
        links = {r: k for r, k in links.items() if int(r) < count and 0 <= k < len(dist)}
        s["liens"] = links
        linked_roles = {int(r) for r in links}
        actors = {a["film"]: a for a in s.get("acteurs", []) if "film" in a}
        out = [a for a in s.get("acteurs", []) if "film" not in a and a.get("role", 0) not in linked_roles and a.get("role", 0) < count]
        for r, k in links.items():
            if dist[k] is None:
                continue
            # Nouveau dans la scene : la tenue du role du film ; deja la : sa tenue de la scene, avec la tete du film.
            a = dict(actors[k]) if k in actors else dict(dist[k])
            for key in self.SHARED:
                if key in dist[k]:
                    a[key] = dist[k][key]
            a.update(role=int(r), film=k)
            out.append(a)
        if s.get("creee"):
            # Roles restants (un role du film encore sans acteur compris) : leur personnage du Scene Creator, sauf ceux que
            # l'utilisateur a retires de la scene (pantins).
            taken = {a["role"] for a in out}
            s["retires"] = [r for r in s.get("retires", []) if r not in taken and r < count]
            out += [scenes_creees.personnage(role, r) for r, role in enumerate(s["creation"]["roles"]) if r not in taken and r not in s["retires"]]
        s["acteurs"] = sorted(out, key=lambda a: a["role"])

    @staticmethod
    def look(tenue):
        """Tenue d'un acteur : tout sauf la tete, le role et le role du film ; les choix vides sont retires."""
        return {key: v for key, v in tenue.items() if key not in ("tete", "role", "film") and v is not None}

    def apply_all(self):
        for s in self.film["scenes"]:
            self.apply_film(s)

    def cast(self, s, keep=True, relink=False):
        """Distribution : les roles de la scene relies aux roles du film (par defaut dans l'ordre), les roles disparus enleves.
        Un role sans acteur reste un pantin, de la couleur du role du film qu'il attend."""
        actors = s.get("acteurs", []) if keep else []
        for i, a in enumerate(actors):
            a.setdefault("role", i)
        s["acteurs"] = [a for a in actors if "film" in a or not relink]
        if relink or not keep or "liens" not in s:
            self.default_links(s)
        self.apply_film(s)
        s.setdefault("accessoires", {})

    def open_current(self):
        if not self.film["scenes"]:
            return
        s = self.film["scenes"][self.current]
        self.vue.open(s, creer.CATALOGUE["decors"][s["decor"]]["mesh"], self.info(s)["flm"], browser=False)

    def change(self, query, body):
        """Une modification de la page : {action, ...} ; renvoie le film a jour."""
        self.seen = time.time()
        self.vue.version += 1
        scenes, action = self.film["scenes"], body.get("action")
        # Film vide (nouveau projet) : seules les actions sur le film lui-meme ont un sens.
        if not scenes and action not in ("titre", "nouvelle_scene", "film_ajouter", "film_supprimer", "film_acteur"):
            return self.get_film(None, None)
        s = scenes[self.current] if scenes else None
        if action == "titre":
            self.film["titre"] = body["titre"]
        elif action == "nouvelle_scene":
            # Ecrans de choix (Machinimax) : un decor puis une de ses scenes, ajoutee apres la scene ouverte (a la fin si
            # "fin"), et ouverte.
            decor, scene = body.get("decor"), body.get("scene")
            if body.get("creee"):
                neuve = {"modele": 1, "id": uuid.uuid4().hex[:12]}
                if self.enter_created(neuve, body["creee"]):
                    self.current = len(scenes) if body.get("fin") or not scenes else self.current + 1
                    scenes.insert(self.current, neuve)
            elif decor in creer.CATALOGUE["decors"] and scene in m.SCENES_BY_SET[m.set_id(decor)]:
                self.add_scene(None if body.get("fin") or not scenes else self.current, decor=decor, scene=scene, decor_mod=self.decor_mod_valide(decor, body.get("decor_mod")))
        elif action == "choisir":
            self.current = max(0, min(len(scenes) - 1, body["indice"]))
        elif action == "ajouter":
            self.add_scene(self.current)
        elif action == "supprimer":
            # Machinimax : la derniere scene peut partir aussi (le film redevient vide).
            del scenes[self.current]
            self.current = max(0, min(self.current, len(scenes) - 1))
        elif action == "deplacer":
            j = self.current + body["pas"]
            if 0 <= j < len(scenes):
                scenes[self.current], scenes[j] = scenes[j], scenes[self.current]
                self.current = j
        elif action == "ranger":
            # Bande du film : la scene "de" prend la place "vers" ; la scene ouverte reste la meme (son indice suit).
            de, vers = int(body["de"]), int(body["vers"])
            if 0 <= de < len(scenes) and 0 <= vers < len(scenes) and de != vers:
                scenes.insert(vers, scenes.pop(de))
                self.current = next(i for i, x in enumerate(scenes) if x is s)
        elif action == "creee":
            # Ecran de choix : une scene creee remplace la scene ouverte ("dossier"), ou sa copie est refaite d'apres la
            # bibliotheque ("indices" : scenes du film a mettre a jour).
            if body.get("dossier"):
                self.enter_created(s, body["dossier"])
            for i in body.get("indices") or []:
                if 0 <= i < len(scenes) and scenes[i].get("creee"):
                    self.enter_created(scenes[i], scenes_creees.trouver(scenes[i]["creation"]["uid"]))
        elif action == "decor" and body["decor"] in creer.CATALOGUE["decors"]:
            self.leave_created(s)
            # Nouveau decor de mod (phase 3) : il garde le decor du jeu dont il joue les scenes ("decor") et ajoute son modele.
            neuf = self.decor_mod_valide(body["decor"], body.get("decor_mod"))
            if s.get("decor_mod") != neuf:
                s.pop("objets", None)
                s.pop("camera", None)
            if neuf:
                s["decor_mod"] = neuf
            else:
                s.pop("decor_mod", None)
            if s["decor"] != body["decor"]:
                # Les positions n'ont de sens que dans leur decor.
                s.pop("objets", None)
                s.pop("camera", None)
                # Etalonnage : celui d'une autre scene du film dans le nouveau decor, sinon les valeurs par defaut.
                grading = self.grading_of_decor(body["decor"], other_than=s)
                if grading:
                    s["etalonnage"] = grading
                else:
                    s.pop("etalonnage", None)
            s["decor"] = body["decor"]
            available = m.SCENES_BY_SET[m.set_id(s["decor"])]
            if body.get("scene") in available:
                # Ecran de choix des scenes : decor et scene choisis ensemble.
                if s["scene"] != body["scene"]:
                    s.pop("reglages", None)
                s["scene"] = body["scene"]
            elif s["scene"] not in available:
                s["scene"] = "2_critical_conversation" if "2_critical_conversation" in available else sorted(available)[0]
            s["accessoires"] = {}
            # Meteo que le jeu interdit dans le nouveau decor (FUN_009de800) : retour a Clair.
            if s.get("meteo") and not self.weather_allowed(s):
                s.pop("meteo")
            self.cast(s, relink=True)
        elif action == "scene" and body["scene"] in m.SCENES_BY_SET[m.set_id(s["decor"])]:
            self.leave_created(s)
            s["scene"] = body["scene"]
            s.pop("reglages", None)
            s["accessoires"] = {}
            self.cast(s, relink=True)
        elif action == "placer":
            # Un acteur depose sur un pantin prend ce role ; si un autre l'avait, ils echangent (role du film compris).
            actor = s["acteurs"][body["acteur"]]
            old, new, links = actor["role"], body["role"], s.setdefault("liens", {})
            other = next((a for a in s["acteurs"] if a["role"] == new), None)
            if other is not None and other is not actor:
                other["role"] = old
            moved, staying = links.pop(str(old), None), links.pop(str(new), None)
            if moved is not None:
                links[str(new)] = moved
            if staying is not None:
                links[str(old)] = staying
            actor["role"] = new
            if other is None and s.get("creee"):
                # Role quitte pour un role vide : il reste vide, comme un pantin du jeu.
                s.setdefault("retires", []).append(old)
            self.apply_film(s)
        elif action == "nouveau":
            r, links = body["role"], s.setdefault("liens", {})
            k = links.get(str(r))
            if s.get("creee"):
                s["retires"] = [x for x in s.get("retires", []) if x != r]
                self.apply_film(s)
            elif k is not None:
                # Role relie a un role du film encore sans acteur : l'acteur est cree pour tout le film.
                if self.film["distribution"][k] is None:
                    head, costume = m.DEFAULT_ACTORS[k % len(m.DEFAULT_ACTORS)]
                    self.film["distribution"][k] = {"tete": head, "costume": costume}
                self.apply_all()
            elif not any(a["role"] == r for a in s["acteurs"]) and r < self.role_count(s):
                head, costume = m.DEFAULT_ACTORS[len(s["acteurs"]) % len(m.DEFAULT_ACTORS)]
                s["acteurs"].append({"tete": head, "costume": costume, "role": r})
                s["acteurs"].sort(key=lambda a: a["role"])
        elif action == "retirer" and s["acteurs"]:
            # Un acteur du film quitte seulement ce role de la scene : le role redevient un pantin gris.
            actor = s["acteurs"][body["acteur"]]
            if "film" in actor:
                s.setdefault("liens", {}).pop(str(actor["role"]), None)
            s["acteurs"].remove(actor)
            if s.get("creee"):
                s.setdefault("retires", []).append(actor["role"])
            self.apply_film(s)
        elif action == "lier":
            # Role de la scene confie a un role du film (ou a personne) ; un role du film ne joue qu'un role par scene.
            links, r, k = s.setdefault("liens", {}), str(body["role"]), body.get("film")
            for key in [key for key, v in links.items() if v == k or key == r]:
                links.pop(key)
            # L'acteur du film garde son costume de scene en changeant de role ; celui qui occupait le role le quitte.
            s["acteurs"] = [a for a in s["acteurs"] if not (a["role"] == body["role"] and (k is None or a.get("film") != k))]
            if k is not None:
                links[r] = k
            self.apply_film(s)
        elif action == "acteur":
            actor = s["acteurs"][body["role"]]
            # Acteur du film : sa tete vaut pour tout le film ; sa tenue reste propre a la scene.
            target = self.film["distribution"][actor["film"]] if "film" in actor and body["cle"] in self.SHARED else actor
            target[body["cle"]] = body["valeur"]
            if body["valeur"] is None:
                target.pop(body["cle"])
            self.apply_all()
        elif action == "film_ajouter":
            self.film["distribution"].append(None)
        elif action == "film_supprimer" and 0 <= body["film"] < len(self.film["distribution"]):
            k = body["film"]
            del self.film["distribution"][k]
            for sc in scenes:
                sc["liens"] = {r: v - (v > k) for r, v in sc.get("liens", {}).items() if v != k}
                sc["acteurs"] = [a for a in sc["acteurs"] if a.get("film") != k]
                for a in sc["acteurs"]:
                    if a.get("film", -1) > k:
                        a["film"] -= 1
            self.apply_all()
        elif action == "film_acteur":
            k = body["film"]
            if stars.est_star(body.get("star")):
                # Star choisie dans le Star Manager : elle joue ce role du film. Meme sexe que l'acteur d'avant : sa tenue
                # reste ; sinon costume par defaut de son sexe (les costumes m_ et f_ ne vont qu'a leur sexe).
                head, old = body["star"], self.film["distribution"][k]
                g = stars.genre(head)
                if old and stars.genre(old.get("tete")) == g:
                    self.film["distribution"][k] = {**old, "tete": head}
                else:
                    pairs = m.DEFAULT_ACTORS[k % len(m.DEFAULT_ACTORS):] + m.DEFAULT_ACTORS
                    costume = next(c for h, c in pairs if stars.genre(h) == g)
                    self.film["distribution"][k] = {"tete": head, "costume": costume}
                    # Tenues propres aux scenes : celles de l'autre sexe ne vont plus ; chaque scene reprend celle du role.
                    for sc in scenes:
                        sc["acteurs"] = [a for a in sc["acteurs"] if a.get("film") != k]
            elif body.get("cle") is None:
                # Creer (valeur vraie) ou retirer l'acteur de ce role du film.
                head, costume = m.DEFAULT_ACTORS[k % len(m.DEFAULT_ACTORS)]
                self.film["distribution"][k] = {"tete": head, "costume": costume} if body.get("valeur") else None
            elif self.film["distribution"][k] is not None:
                # Tenue du role du film : pour les scenes a venir (la tete, elle, change partout).
                if body["valeur"] is None:
                    self.film["distribution"][k].pop(body["cle"], None)
                else:
                    self.film["distribution"][k][body["cle"]] = body["valeur"]
            self.apply_all()
        elif action == "tenue_film":
            # Reprendre dans cette scene la tenue du role du film.
            actor = s["acteurs"][body["acteur"]]
            if "film" in actor and self.film["distribution"][actor["film"]] is not None:
                s["acteurs"][body["acteur"]] = {**self.film["distribution"][actor["film"]], "role": actor["role"], "film": actor["film"]}
        elif action == "acteur_tenue":
            # Salle de relookage : la tenue entiere d'un acteur de cette scene (essai en direct, validation ou annulation).
            actor = s["acteurs"][body["acteur"]]
            s["acteurs"][body["acteur"]] = {**self.look(body["tenue"]), **{key: actor[key] for key in ("tete", "role", "film") if key in actor}}
        elif action == "film_tenue" and self.film["distribution"][body["film"]] is not None:
            # Tenue validee pour tout le film : celle du role du film et de chacune de ses scenes.
            k = body["film"]
            look = self.look(body["tenue"])
            self.film["distribution"][k] = {**look, "tete": self.film["distribution"][k]["tete"]}
            for sc in scenes:
                for i, a in enumerate(sc["acteurs"]):
                    if a.get("film") == k:
                        sc["acteurs"][i] = {**look, "tete": a["tete"], "role": a["role"], "film": k}
        elif action == "accessoire":
            s.setdefault("accessoires", {})[str(body["indice"])] = body["valeur"]
        # Rouvrir la scene donne un nouveau jeton a la vue ; une vue qui n'est pas rechargee ensuite garde l'ancien et le
        # programme ignore alors tous ses reglages (Reaction, Lieu...). Le titre et Monter/Descendre ne changent pas la scene
        # montree et ne rechargent pas la vue (change(..., false)) : pas de reouverture (bug apres "Creer et ouvrir dans le jeu").
        if action not in ("titre", "deplacer", "ranger"):
            self.open_current()
        return self.get_film(None, None)

    def load_project(self, query, body):
        self.vue.version += 1
        # Un projet d'avant la distribution : ses acteurs restent ceux de chaque scene, sans role du film.
        self.film = {"titre": body.get("titre", "Mon film"), "distribution": body.get("distribution", [None, None, None]), "scenes": body["scenes"]}
        # Montage du banc (plans), s'il a ete enregistre avec le projet ; sinon il sera cree depuis les scenes.
        if isinstance(body.get("plans"), list):
            self.film["plans"] = body["plans"]
            self.film["montage_vus"] = list(body.get("montage_vus") or [])
        # Piste de voix du banc (les sons sont dans machinima\voix).
        self.film["voix"] = self.clean_voices(body.get("voix") or [])
        for s in self.film["scenes"]:
            if "distribution" not in body:
                s.setdefault("liens", {})
            self.cast(s)
        self.current = 0
        self.open_current()
        return self.get_film(None, None)


if __name__ == "__main__":
    vue3d.PORT = PORT
    app = Atelier()
    url = app.vue.url() + "atelier"
    if "--test" in sys.argv:
        import urllib.request
        get = lambda p: urllib.request.urlopen(app.vue.url() + p).read()
        post = lambda p, d: json.loads(urllib.request.urlopen(urllib.request.Request(app.vue.url() + p, json.dumps(d).encode(), {"Content-Type": "application/json"})).read())
        cat = json.loads(get("app/catalogue"))
        print("page", len(get("atelier")), "decors", len(cat["decors"]), "tetes", len(cat["tetes"]), "maquillage", len(cat["maquillage"]))
        print("film", post("app/modifier", {"action": "decor", "decor": "set_citystreet"})["scenes"][0]["scene"])
        film = post("app/modifier", {"action": "scene", "scene": "screen_kiss"})
        print("scene", film["scenes"][0]["scene"], "acteurs", len(film["scenes"][0]["acteurs"]), "vue", json.loads(get("etat"))["scene"])
        print("roles", [(r["nom"], r["acteur"]) for r in json.loads(get("app/roles"))][:4])
        film = post("app/modifier", {"action": "placer", "acteur": 1, "role": 4})
        etat = json.loads(get("etat"))
        print("apres placement", [a["role"] for a in film["scenes"][0]["acteurs"]], "acteurs", [a["numero"] for a in etat["acteurs"]], "pantins", len(etat["pantins"]), [len(a.get("pas", [])) for a in etat["pantins"]][:4])
        print("vignette", len(get("app/vignette?nom=cos_facialhair_1_0.dds")), "apercu", len(get("app/apercu?nom=f_90s_17.cos")))
        post("app/modifier", {"action": "ajouter"})
        print("scenes", len(post("app/modifier", {"action": "deplacer", "pas": -1})["scenes"]))
    else:
        browser = OUVERTE if PORT else window(url)

        def window_open():
            # Electron : son processus dit s'il tourne encore.
            if browser is not None and os.path.basename(browser.args[0]).lower() == "electron.exe":
                return browser.poll() is None
            # Fenetre Edge de l'atelier encore ouverte ? Elle a son propre profil (window) : on cherche un msedge.exe
            # lance avec ce profil. None si on ne peut pas le savoir.
            try:
                out = subprocess.run(["powershell", "-NoProfile", "-Command",
                                      "@(Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | Where-Object { $_.CommandLine -like '*TheMoviesMachinima*' }).Count"],
                                     capture_output=True, text=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                return int(out.stdout.strip() or 0) > 0
            except (OSError, ValueError, subprocess.SubprocessError):
                return None

        def watch():
            # La page annonce sa fermeture ; arret 10 s apres, sauf si une page redonne signe de vie (rechargement).
            # Sans annonce (fenetre tuee) : arret seulement si la fenetre Edge n'existe plus. Avant, 15 min de silence
            # suffisaient : Edge gele une fenetre laissee en arriere-plan (pendant qu'on joue), le programme s'arretait
            # et la page restait affichee sans plus rien changer (reglages, lumiere...). Toute requete compte comme
            # signe de vie, celles de la vue 3D comprises.
            checked = 0
            while True:
                time.sleep(5)
                now = time.time()
                seen = max(app.seen, app.vue.last_request)
                if app.closing and now - app.closing > 10 and seen < app.closing:
                    os._exit(0)
                # Electron ferme (toutes ses fenetres) : arret tout de suite.
                if browser is not None and os.path.basename(browser.args[0]).lower() == "electron.exe" and browser.poll() is not None:
                    os._exit(0)
                if now - seen > 120 and now - checked > 60:
                    checked = now
                    alive = window_open()
                    if alive is False or (alive is None and now - seen > 4 * 3600):
                        os._exit(0)

        threading.Thread(target=watch, daemon=True).start()
        while True:
            time.sleep(3600)
