"""Export des elements du jeu en glTF 2.0 binaire (.glb) : phase 2 du modding (2026-12-20).

Point de depart des moddeurs : le fichier s'ouvre dans Blender (Fichier > Importer > glTF 2.0) avec la bonne taille, la
bonne origine, les textures (PNG dans le fichier), et pour ce qui se deforme son squelette, ses poids, ses formes et ses
animations. Ce sont les memes donnees que celles que dessine la vue 3D (memes lecteurs : msh, acteurs, anm).

Sortes :
    objet     p_*.msh sans peau : un noeud glTF par noeud du modele (portes, roues...), sommets au repos ;
    animal    objet a squelette (chien, cheval, bebe...) : squelette, poids, toutes les animations de l'animal (fichiers
              .anm dont le nom contient le sien et dont un role a le meme nombre d'os) ;
    decor     set_*.msh : lots du decor, textures d'eclairage en 2e jeu d'uv (occlusionTexture, texCoord 1) ;
    costume   .cos : corps du costume sur le squelette humain du jeu (30 os), formes "poids" et "poitrine".

Reperes : le jeu a Z vers le haut, glTF Y vers le haut ; (x, y, z) du jeu -> (x, z, -y) (rotation, l'orientation des
faces est gardee). Metres, comme le jeu. UV : meme sens (v = 0 en haut de l'image).
Chaque materiau garde le nom de la texture du jeu, et ses reglages du jeu dans extras.machinimax (melange, decoupe, double
face, masques montre_si / cache_si, texture d'eclairage...) : la phase 3 les relira.
"""
import io, json, math, os, re, struct

import numpy as np

import acteurs, msh

C3 = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])
C4 = np.eye(4)
C4[:3, :3] = C3
C4_INV = np.linalg.inv(C4)
STILL = "immobile"


def _vers_gltf(m):
    return C4 @ m @ C4_INV


def _trs(m):
    """Translation, rotation (x, y, z, w) et echelle d'une matrice 4 x 4 (rotation rendue orthonormee)."""
    t = m[:3, 3].copy()
    a = m[:3, :3]
    s = np.linalg.norm(a, axis=0)
    s[s < 1e-9] = 1.0
    u, _, vt = np.linalg.svd(a / s)
    r = u @ vt
    if np.linalg.det(r) < 0:
        u[:, -1] *= -1
        r = u @ vt
    q = acteurs.quat_of(r)
    return t, q / np.linalg.norm(q), s


def _euler(a):
    """acteurs.euler (Rz Ry Rx du jeu) pour un tableau d'angles (N, 3) -> (N, 3, 3)."""
    cx, sx, cy, sy, cz, sz = np.cos(a[:, 0]), np.sin(a[:, 0]), np.cos(a[:, 1]), np.sin(a[:, 1]), np.cos(a[:, 2]), np.sin(a[:, 2])
    return np.stack([np.stack([cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx], -1),
                     np.stack([sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx], -1),
                     np.stack([-sy, cy * sx, cy * cx], -1)], -2)


def repos_rigide(os_):
    """Repos des os tel que les noeuds du .glb l'ecrivent (Glb.squelette : rotation la plus proche et position de chaque os
    dans son parent, sans echelle ni cisaillement), dans le repere du jeu : [matrice monde]. Blender y ramene le maillage a
    l'import (modding phase 5, mods._octets_anime)."""
    out = []
    for nom, parent, m in os_:
        local = m if parent < 0 else np.linalg.inv(os_[parent][2]) @ m
        t, q, _ = _trs(local)
        L = np.eye(4)
        L[:3, :3] = _matrice_quat(q)
        L[:3, 3] = t
        out.append(L if parent < 0 else out[parent] @ L)
    return out


def sur_repos_rigide(parties, os_):
    """Sommets et normales des parties a peau poses du repos du jeu sur repos_rigide (somme des poids x repos rigide x
    repos du jeu^-1). Animaux : leur repos est cisaille (jusqu'a 15 %) ; les animations du jeu refaites sur ce repos
    restent a moins de 1 mm (chien) et 5 mm (cheval) des poses du jeu (mesure du 2026-12-21)."""
    R = repos_rigide(os_)
    A = np.array([r @ np.linalg.inv(b[2]) for r, b in zip(R, os_)] + [np.eye(4)])
    if np.abs(A[:-1] - np.eye(4)).max() < 1e-4:
        return parties
    for p in parties:
        if not p.get("os") or not p.get("poids"):
            continue
        P = np.array(p["positions"], dtype=np.float64).reshape(-1, 3)
        B = np.clip(np.array(p["os"]).reshape(-1, 4), 0, len(A) - 1)
        W = np.array(p["poids"], dtype=np.float64).reshape(-1, 4)
        M = np.einsum("vk,vkij->vij", W, A[B])
        p["positions"] = (np.einsum("vij,vj->vi", M[:, :3, :3], P) + M[:, :3, 3]).ravel().round(5).tolist()
        if p.get("normales"):
            N = np.einsum("vij,vj->vi", np.linalg.inv(M[:, :3, :3]).transpose(0, 2, 1), np.array(p["normales"], dtype=np.float64).reshape(-1, 3))
            N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
            p["normales"] = N.ravel().round(4).tolist()
    return parties


def _matrice_quat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _quats(r):
    """Quaternions (x, y, z, w) de rotations (N, 3, 3)."""
    q = np.array([acteurs.quat_of(m) for m in r])
    return q / np.linalg.norm(q, axis=1, keepdims=True)


class Glb:
    def __init__(self, entries):
        self.e = entries
        self.bin = bytearray()
        self.g = {"asset": {"version": "2.0", "generator": "Machinimax"}, "scene": 0, "scenes": [{"nodes": []}], "nodes": [],
                  "meshes": [], "accessors": [], "bufferViews": [], "materials": [], "textures": [], "images": [],
                  "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}]}
        self.images, self.materiaux, self.textures_absentes = {}, {}, []

    def _vue(self, data, target=None):
        while len(self.bin) % 4:
            self.bin.append(0)
        v = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data)}
        if target:
            v["target"] = target
        self.bin += data
        self.g["bufferViews"].append(v)
        return len(self.g["bufferViews"]) - 1

    def accessor(self, arr, comp, kind, target=None, normalized=False, bornes=False):
        dtype = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}[comp]
        arr = np.ascontiguousarray(arr, dtype=dtype)
        a = {"bufferView": self._vue(arr.tobytes(), target), "componentType": comp, "count": int(arr.shape[0]), "type": kind}
        if normalized:
            a["normalized"] = True
        if bornes:
            a["min"] = [float(x) for x in np.atleast_1d(arr.min(0))]
            a["max"] = [float(x) for x in np.atleast_1d(arr.max(0))]
        self.g["accessors"].append(a)
        return len(self.g["accessors"]) - 1

    def texture(self, nom):
        """Texture du jeu (ou d'un mod) en PNG dans le fichier ; None si elle n'existe pas."""
        if not nom:
            return None
        nom = nom.lower()
        if nom in self.images:
            return self.images[nom]
        idx = None
        if nom in self.e:
            try:
                from PIL import Image
                im = Image.open(io.BytesIO(msh.read(nom, self.e))).convert("RGBA")
                out = io.BytesIO()
                im.save(out, "PNG")
                self.g["images"].append({"name": os.path.splitext(nom)[0], "mimeType": "image/png", "bufferView": self._vue(out.getvalue())})
                self.g["textures"].append({"sampler": 0, "source": len(self.g["images"]) - 1, "name": nom})
                idx = len(self.g["textures"]) - 1
            except Exception:
                idx = None
        if idx is None:
            self.textures_absentes.append(nom)
        self.images[nom] = idx
        return idx

    def materiau(self, p):
        reglages = {k: p[k] for k in ("materiau", "melange", "decoupe", "double", "alpha", "couleur", "sans_eclairage", "toile", "fond_defile", "terrain", "lightmap", "profondeur") if p.get(k) not in (None, False, "")}
        cle = json.dumps(reglages, sort_keys=True)
        if cle in self.materiaux:
            return self.materiaux[cle]
        m = {"name": p.get("materiau") or "sans_texture", "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 0.9}, "extras": {"machinimax": reglages}}
        t = self.texture(p.get("materiau"))
        if t is not None:
            m["pbrMetallicRoughness"]["baseColorTexture"] = {"index": t}
        elif p.get("couleur"):
            c = p["couleur"]
            m["pbrMetallicRoughness"]["baseColorFactor"] = [float(x) for x in (list(c) + [1.0])[:4]] if isinstance(c, (list, tuple)) else [1.0, 1.0, 1.0, 1.0]
        if p.get("decoupe"):
            m["alphaMode"], m["alphaCutoff"] = "MASK", 0.5
        elif p.get("melange") or p.get("alpha"):
            m["alphaMode"] = "BLEND"
        if p.get("double"):
            m["doubleSided"] = True
        if p.get("lightmap") and p.get("uv2"):
            lm = self.texture(p["lightmap"])
            if lm is not None:
                m["occlusionTexture"] = {"index": lm, "texCoord": 1}
        self.g["materials"].append(m)
        self.materiaux[cle] = len(self.g["materials"]) - 1
        return self.materiaux[cle]

    def primitive(self, p, joints=None, formes=None):
        """Lot -> primitive glTF. joints : nombre d'os du squelette (indices plus grands -> os immobile, dernier joint)."""
        pos = np.array(p["positions"], dtype=np.float64).reshape(-1, 3)
        n = len(pos)
        if not n or not p.get("indices"):
            return None
        attrs = {"POSITION": self.accessor(pos @ C3.T, 5126, "VEC3", 34962, bornes=True)}
        if p.get("normales") and len(p["normales"]) == n * 3:
            nr = np.array(p["normales"], dtype=np.float64).reshape(-1, 3) @ C3.T
            ln = np.linalg.norm(nr, axis=1, keepdims=True)
            nr = np.where(ln > 1e-6, nr / np.maximum(ln, 1e-9), [0.0, 1.0, 0.0])
            attrs["NORMAL"] = self.accessor(nr, 5126, "VEC3", 34962)
        if p.get("uvs") and len(p["uvs"]) == n * 2:
            attrs["TEXCOORD_0"] = self.accessor(np.array(p["uvs"]).reshape(-1, 2), 5126, "VEC2", 34962)
        if p.get("uv2") and len(p["uv2"]) == n * 2:
            attrs["TEXCOORD_1"] = self.accessor(np.array(p["uv2"]).reshape(-1, 2), 5126, "VEC2", 34962)
        if joints is not None and p.get("os") and len(p["os"]) == n * 4:
            j = np.array(p["os"], dtype=np.int64).reshape(-1, 4)
            w = np.array(p["poids"], dtype=np.float64).reshape(-1, 4)
            j = np.where(j < joints, j, joints)
            w = np.where(w > 0, w, 0.0)
            j = np.where(w > 0, j, 0)
            s = w.sum(1, keepdims=True)
            w = np.where(s > 1e-9, w / np.maximum(s, 1e-9), [1.0, 0, 0, 0])
            attrs["JOINTS_0"] = self.accessor(j, 5121 if joints < 255 else 5123, "VEC4", 34962)
            attrs["WEIGHTS_0"] = self.accessor(w, 5126, "VEC4", 34962)
        idx = np.array(p["indices"], dtype=np.int64)
        idx = idx[: len(idx) // 3 * 3]
        prim = {"attributes": attrs, "indices": self.accessor(idx, 5123 if n < 65536 else 5125, "SCALAR", 34963), "mode": 4, "material": self.materiau(p)}
        if formes:
            prim["targets"] = []
            for f in formes:
                d = (np.array(f["positions"], dtype=np.float64).reshape(-1, 3) - pos) @ C3.T
                prim["targets"].append({"POSITION": self.accessor(d, 5126, "VEC3", 34962, bornes=True)})
        extras = {k: p[k] for k in ("montre_si", "cache_si", "noeud", "rang_sol") if p.get(k)}
        if extras:
            prim["extras"] = {"machinimax": extras}
        return prim

    def noeud(self, **n):
        self.g["nodes"].append(n)
        return len(self.g["nodes"]) - 1

    def maillage(self, nom, parties, joints=None, formes=None, noms_formes=None):
        prims = []
        for i, p in enumerate(parties):
            pr = self.primitive(p, joints, [f[i] for f in formes] if formes else None)
            if pr:
                prims.append(pr)
        if not prims:
            return None
        m = {"name": nom, "primitives": prims}
        if noms_formes:
            m["extras"] = {"targetNames": noms_formes}
            m["weights"] = [0.0] * len(noms_formes)
        self.g["meshes"].append(m)
        return len(self.g["meshes"]) - 1

    def squelette(self, os_):
        """Noeuds des os (repos du jeu) et skin ; un joint "immobile" en plus (lots sans peau des corps, os 32). Repos sans
        cisaillement (repos_rigide, identique pour le squelette humain) : noeuds et matrices de liaison disent la meme chose,
        et Blender relit le fichier sans rien deplacer ; les sommets des animaux y sont poses (sur_repos_rigide)."""
        globales = [_vers_gltf(m) for m in repos_rigide(os_)]
        noeuds, racines = [], []
        for i, (nom, parent, _) in enumerate(os_):
            local = globales[i] if parent < 0 else np.linalg.inv(globales[parent]) @ globales[i]
            # Sans echelle : les os du jeu ne changent jamais de taille dans les animations (rotation et position seules), et
            # le repos des animaux est cisaille (jusqu'a 15 %, p_horse_v01), ce qu'un noeud glTF ne peut pas ecrire ; les
            # matrices inverses de liaison le gardent exactement. Avant : l'echelle de repos restait sous les animations
            # (pattes du chien a 5 mm de celles du jeu).
            t, q, _ = _trs(local)
            n = {"name": nom, "translation": t.round(6).tolist(), "rotation": q.round(7).tolist()}
            noeuds.append(self.noeud(**n))
        for i, (_, parent, _) in enumerate(os_):
            if parent < 0 or parent >= len(os_):
                racines.append(noeuds[i])
            else:
                self.g["nodes"][noeuds[parent]].setdefault("children", []).append(noeuds[i])
        fixe = self.noeud(name=STILL)
        racines.append(fixe)
        inv = [np.linalg.inv(m) for m in globales] + [np.eye(4)]
        acc = self.accessor(np.array([m.T.ravel() for m in inv]), 5126, "MAT4")
        self.g.setdefault("skins", []).append({"joints": noeuds + [fixe], "inverseBindMatrices": acc, "name": "squelette"})
        return len(self.g["skins"]) - 1, noeuds, racines

    def animation(self, nom, os_, data, fps, noeuds, extras=None):
        """Animation .anm (anm.parse) sur les os : rotation et translation locales de chaque os a chaque image, comme
        acteurs.animation_frames (Rz Ry Rx, position de la piste, sinon celle du fichier, sinon celle du repos)."""
        images = data["images"]
        repos = [b[2] if b[1] < 0 else np.linalg.inv(os_[b[1]][2]) @ b[2] for b in os_]
        temps = self.accessor(np.arange(images) / fps, 5126, "SCALAR", bornes=True)
        canaux, echant = [], []
        for i in range(len(os_)):
            # Toutes les images d'un coup : R' = C R C^-1 (rotation pure), t' = C t.
            R = _euler(np.asarray(data["angles"][i], dtype=np.float64).reshape(images, 3))
            Q = _quats(C3 @ R @ C3.T)
            for f in range(1, images):
                if np.dot(Q[f], Q[f - 1]) < 0:
                    Q[f] = -Q[f]
            mv, fx = data["positions"][i], data["offsets"][i]
            T = np.asarray(mv, dtype=np.float64).reshape(images, 3) if mv is not None else np.tile(np.asarray(fx if fx is not None else repos[i][:3, 3], dtype=np.float64), (images, 1))
            T = T @ C3.T
            for chemin, valeurs, kind in (("rotation", Q, "VEC4"), ("translation", T, "VEC3")):
                echant.append({"input": temps, "output": self.accessor(valeurs, 5126, kind), "interpolation": "LINEAR"})
                canaux.append({"sampler": len(echant) - 1, "target": {"node": noeuds[i], "path": chemin}})
        a = {"name": nom, "channels": canaux, "samplers": echant}
        if extras:
            a["extras"] = {"machinimax": extras}
        self.g.setdefault("animations", []).append(a)

    def octets(self):
        for k in [k for k, v in self.g.items() if isinstance(v, list) and not v and k not in ("scenes",)]:
            del self.g[k]
        self.g["buffers"] = [{"byteLength": len(self.bin)}]
        while len(self.bin) % 4:
            self.bin.append(0)
        self.g["buffers"][0]["byteLength"] = len(self.bin)
        j = json.dumps(self.g, ensure_ascii=False, separators=(",", ":")).encode()
        j += b" " * (-len(j) % 4)
        return struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(j) + 8 + len(self.bin)) + struct.pack("<II", len(j), 0x4E4F534A) + j \
            + struct.pack("<II", len(self.bin), 0x004E4942) + bytes(self.bin)


def sorte(nom, entries):
    nom = nom.lower()
    if nom.endswith(".cos"):
        return "costume"
    if not nom.endswith(".msh"):
        return None
    if nom.startswith("set_"):
        return "decor"
    # Modeles portes par les acteurs (phase 4) : coupes, pieces, corps, avec le squelette humain du jeu s'ils en ont un.
    if nom.startswith(("hair_", "acc_", "hat_", "latex_", "headdress_", "cos_")):
        return "porte"
    if acteurs.animal_skeleton(nom, entries):
        return "animal"
    return "objet"


def animations_animal(mesh, os_, entries):
    """Animations de l'animal : .anm dont le nom contient le sien (p_dog_v03 -> dog) et dont un role a autant d'os."""
    import anm
    genre = re.sub(r"^p_|(_v\d+)?\.msh$", "", mesh.lower())
    genre = re.sub(r"_v\d+$", "", genre)
    out = []
    for nom in sorted(k for k in entries if k.endswith(".anm") and genre in k):
        try:
            d = msh.read(nom, entries)
            for role in range(max(d[4], 1)):
                data = anm.parse(d, role)
                if len(data["angles"]) == len(os_):
                    out.append((os.path.splitext(nom)[0] + (f" (role {role + 1})" if d[4] > 1 else ""), nom, data))
                    break
        except Exception:
            continue
    return out


def exporter(nom, entries, geometrie=None):
    """(octets du .glb, bilan) d'un element du jeu. geometrie : fonction nom -> parties JSON de la vue (decors)."""
    nom = nom.lower()
    s = sorte(nom, entries)
    if s is None or nom not in entries:
        raise KeyError(nom)
    g = Glb(entries)
    stem = os.path.splitext(nom)[0]
    bilan = {"sorte": s, "os": 0, "animations": 0, "formes": 0}
    if s == "objet":
        _, _, _, _, noms = acteurs.prop_nodes(nom, entries)
        parties = acteurs.prop_parts(nom, entries)
        groupes = {}
        for p in parties:
            groupes.setdefault(p["os"][0] if p.get("os") else 0, []).append(p)
        for k, ps in sorted(groupes.items()):
            nn = noms[k] if k < len(noms) and noms[k] else f"noeud_{k}"
            m = g.maillage(nn, ps)
            if m is not None:
                g.g["scenes"][0]["nodes"].append(g.noeud(name=nn if len(groupes) > 1 else stem, mesh=m, extras={"machinimax": {"noeud": k}}))
    elif s == "decor":
        # Avec ses noeuds, decor ouvert ou non : ses portes restent des morceaux a part, que le jeu et le logiciel animent.
        parties = json.loads(geometrie(nom + "|noeuds")) if geometrie else []
        groupes = {}
        for p in parties:
            groupes.setdefault(p.get("noeud"), []).append(p)
        for k, ps in groupes.items():
            nn = stem if k is None else f"noeud_{k}"
            m = g.maillage(nn, ps)
            if m is not None:
                g.g["scenes"][0]["nodes"].append(g.noeud(name=nn, mesh=m))
    elif s == "animal":
        os_ = acteurs.animal_skeleton(nom, entries)
        parties = sur_repos_rigide(acteurs.prop_parts(nom, entries, skinned=True), os_)
        skin, noeuds, racines = g.squelette(os_)
        m = g.maillage(stem, parties, joints=len(os_))
        g.g["scenes"][0]["nodes"] += racines + [g.noeud(name=stem, mesh=m, skin=skin)]
        for titre, fichier, data in animations_animal(nom, os_, entries):
            fps = 30.0 * acteurs.cadence(fichier, data["images"], entries)
            g.animation(titre, os_, data, fps, noeuds, {"fichier": fichier, "images_par_seconde": round(fps, 4), "deplacement": data.get("deplacement")})
            bilan["animations"] += 1
        bilan["os"] = len(os_)
    elif s == "porte":
        # Coupe, piece ou corps : sommets tels que dans le .msh (coupe sur la tete generique, piece sur le corps), os et
        # poids du fichier ; lot sans peau accroche comme dans le jeu (acteurs.hair_parts : tete pour chapeaux, lunettes et
        # masques, poitrine pour les cravates, sinon immobile). Formes Poids et Poitrine si le .inf en a (pieces deformees).
        d = msh.read(nom, entries)
        os_ = acteurs.shared_skeleton(d, entries) if d.find(b"root\0") >= 0 else []
        parties = acteurs.body_parts(nom, entries)
        kind = acteurs.piece_kind(nom, entries)
        tete = kind in (1, 4, 5) or nom.startswith(("hat_", "acc_glasses", "latex_"))
        for p, b in zip(parties, msh.batches(d)):
            if not (b.get("kind", 0) & 1 and os_):
                acteurs.rigid_skin(p, 29 if tete else acteurs.CHEST_BONE if kind == 3 else acteurs.STILL_BONE)
        formes = [acteurs.body_parts(nom, entries, "~1:0"), acteurs.body_parts(nom, entries, "~0:1")]
        ok = acteurs.morph_blocks(nom, entries) is not None and all(len(f) == len(parties) and all(len(a["positions"]) == len(b["positions"]) for a, b in zip(f, parties)) for f in formes)
        if os_:
            skin, noeuds, racines = g.squelette(os_)
            m = g.maillage(stem, parties, joints=len(os_), formes=formes if ok else None, noms_formes=["poids", "poitrine"] if ok else None)
            g.g["scenes"][0]["nodes"] += racines + [g.noeud(name=stem, mesh=m, skin=skin)]
        else:
            m = g.maillage(stem, parties, formes=formes if ok else None, noms_formes=["poids", "poitrine"] if ok else None)
            g.g["scenes"][0]["nodes"].append(g.noeud(name=stem, mesh=m))
        bilan["os"], bilan["formes"] = len(os_), 2 if ok else 0
    else:
        corps = acteurs.costume_mesh(nom, entries)
        os_ = acteurs.shared_skeleton(msh.read(corps, entries), entries)
        parties = acteurs.body_parts(corps, entries)
        formes = [acteurs.body_parts(corps, entries, "~1:0"), acteurs.body_parts(corps, entries, "~0:1")]
        ok = all(len(f) == len(parties) and all(len(a["positions"]) == len(b["positions"]) for a, b in zip(f, parties)) for f in formes)
        skin, noeuds, racines = g.squelette(os_)
        m = g.maillage(stem, parties, joints=len(os_), formes=formes if ok else None, noms_formes=["poids", "poitrine"] if ok else None)
        g.g["scenes"][0]["nodes"] += racines + [g.noeud(name=stem, mesh=m, skin=skin, extras={"machinimax": {"corps": corps}})]
        bilan["os"], bilan["formes"] = len(os_), 2 if ok else 0
    tri = sum(len(p["indices"]) // 3 for p in (parties or []))
    bilan.update({"triangles": tri, "textures": sum(1 for v in g.images.values() if v is not None), "textures_absentes": g.textures_absentes})
    g.g["asset"]["extras"] = {"machinimax": {"source": nom, "sorte": s}}
    return g.octets(), bilan


if __name__ == "__main__":
    import sys, analyse_lib
    e = analyse_lib.pak_entries()
    for n in sys.argv[1:]:
        data, b = exporter(n, e)
        open(os.path.splitext(n)[0] + ".glb", "wb").write(data)
        print(n, len(data), b)
