"""Import des modeles 3D des mods (.glb, .gltf, .obj) : phase 3 du modding (2026-12-20).

Un modele d'un mod devient les memes morceaux (lots) que ceux que la vue tire d'un .msh du jeu :
    - meme nom qu'un modele du jeu (p_chair.glb pour p_chair.msh, set_bar.glb pour set_bar.msh) : il REMPLACE sa
      geometrie ; le reste du .msh du jeu sert toujours (noms des noeuds animes, pieces du decor, sol des acteurs...) ;
    - nouveau nom : nouvel objet du catalogue.

Reperes : glTF et OBJ ont Y vers le haut (Blender : Y haut, -Z devant), le jeu Z ; (x, y, z) glTF -> (x, -z, y) jeu,
l'inverse exact de gltf_export. Metres. UV : glTF comme le jeu (v = 0 en haut) ; OBJ inverse (v = 0 en bas).

Les reglages du jeu ne survivent pas tous a Blender (il ne reexporte pas les extras sans l'option Proprietes
personnalisees) : la vue les retrouve par les NOMS, que Blender garde :
    - materiau ou image nomme comme une texture du jeu (gen_chair1.dds, gen_chair1) dont l'image n'a pas change (memes
      pixels que celle du jeu) -> la texture du jeu elle-meme (un mod de texture du meme nom s'applique donc aussi), et les
      reglages du materiau du jeu (melange, decoupe, double face...) ;
    - image changee ou nouvelle -> copie rangee dans cache_mods\\images (nom "mod_<empreinte>.dds") ;
    - noeud nomme comme un noeud de l'objet (front_door_l_ca_) ou "noeud_<n>" (decor) -> ce noeud (portes animees) ;
    - texture d'occlusion (2e jeu d'uv) -> texture d'eclairage du decor (lm_<decor>_0 : la version de la scene s'applique).
Reglages d'un materiau neuf : alphaMode MASK -> decoupe, BLEND -> melange, doubleSided -> double face,
KHR_materials_unlit -> sans eclairage, baseColorFactor -> couleur (sans texture).
"""
import base64, hashlib, io, json, os, re, struct, threading

import numpy as np

import dossiers

# Jeu -> glTF (gltf_export.C3) ; glTF -> jeu = transposee.
C3 = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])
VERS_JEU = C3.T
_VERS_JEU4 = np.eye(4)
_VERS_JEU4[:3, :3] = VERS_JEU
MODELES = (".glb", ".gltf", ".obj")
MAX_SOMMETS = 65535  # la vue dessine en indices 16 bits (vue3d.html model : Uint16Array)
# Hors de cache_calculs, que memoire_disque vide a chaque nouvelle version du programme ou des mods.
DOSSIER_IMAGES = os.path.join(dossiers.dossier(dossiers.LOCAL, "cache_mods"), "images")
COMP = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}
_CACHE, _verrou = {}, threading.Lock()


def est_modele(nom):
    return os.path.splitext(nom)[1].lower() in MODELES


def _sans_suffixe(nom):
    """Nom sans extension ni suffixe de Blender (gen_chair1.dds.001 -> gen_chair1)."""
    nom = re.sub(r"\.\d{3}$", "", (nom or "").strip())
    return re.sub(r"\.(dds|png|jpe?g|tga|bmp)$", "", nom, flags=re.I).lower()


# ----- glTF -----
def _gltf(chemin):
    """(json, [buffers], dossier) d'un .glb ou d'un .gltf."""
    with open(chemin, "rb") as f:
        data = f.read()
    base = os.path.dirname(chemin)
    if data[:4] == b"glTF":
        _, _, longueur = struct.unpack_from("<III", data, 0)
        pos, g, binaire = 12, None, b""
        while pos + 8 <= min(longueur, len(data)):
            n, sorte = struct.unpack_from("<II", data, pos)
            morceau = data[pos + 8: pos + 8 + n]
            if sorte == 0x4E4F534A:
                g = json.loads(morceau.decode("utf-8"))
            elif sorte == 0x004E4942 and not binaire:
                binaire = morceau
            pos += 8 + n
        if g is None:
            raise ValueError("glb sans JSON")
    else:
        g, binaire = json.loads(data.decode("utf-8-sig")), b""
    bufs = []
    for b in g.get("buffers", []):
        uri = b.get("uri")
        if uri is None:
            bufs.append(binaire)
        elif uri.startswith("data:"):
            bufs.append(base64.b64decode(uri.split(",", 1)[1]))
        else:
            with open(os.path.join(base, _uri(uri)), "rb") as f:
                bufs.append(f.read())
    return g, bufs, base


def _uri(uri):
    from urllib.parse import unquote
    return unquote(uri).replace("/", os.sep)


def _vue_octets(g, bufs, i):
    v = g["bufferViews"][i]
    b = bufs[v.get("buffer", 0)]
    o = v.get("byteOffset", 0)
    return b[o: o + v["byteLength"]], v.get("byteStride")


def _accessor(g, bufs, i):
    a = g["accessors"][i]
    dt, nc, n = np.dtype(COMP[a["componentType"]]), NCOMP[a["type"]], a["count"]
    if "bufferView" in a:
        octets, pas = _vue_octets(g, bufs, a["bufferView"])
        o, taille = a.get("byteOffset", 0), dt.itemsize * nc
        if pas and pas != taille:
            brut = np.frombuffer(octets, np.uint8, count=(n - 1) * pas + taille, offset=o)
            idx = (np.arange(n)[:, None] * pas + np.arange(taille)[None, :]).ravel()
            out = brut[idx].view(dt).reshape(n, nc)
        else:
            out = np.frombuffer(octets, dt, count=n * nc, offset=o).reshape(n, nc)
    else:
        out = np.zeros((n, nc), dt)
    out = out.astype(np.float64) if a["componentType"] == 5126 or a.get("normalized") else out.astype(np.int64)
    if a.get("normalized") and a["componentType"] != 5126:
        out = np.maximum(out / float(np.iinfo(dt).max), -1.0)
    sp = a.get("sparse")
    if sp:
        idx = _accessor_brut(g, bufs, sp["indices"], sp["count"], 1).ravel()
        val = _accessor_brut(g, bufs, sp["values"], sp["count"], nc, a["componentType"])
        out = out.copy()
        out[idx] = val
    return out


def _accessor_brut(g, bufs, spec, n, nc, comp=None):
    dt = np.dtype(COMP[comp or spec["componentType"]])
    octets, _ = _vue_octets(g, bufs, spec["bufferView"])
    return np.frombuffer(octets, dt, count=n * nc, offset=spec.get("byteOffset", 0)).reshape(n, nc)


def _matrice(n):
    if "matrix" in n:
        return np.array(n["matrix"], dtype=np.float64).reshape(4, 4).T
    m = np.eye(4)
    x, y, z, w = n.get("rotation", [0, 0, 0, 1])
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    m[:3, :3] = r * np.array(n.get("scale", [1, 1, 1]))[None, :]
    m[:3, 3] = n.get("translation", [0, 0, 0])
    return m


def _images_gltf(g, bufs, base):
    """Octets et nom de chaque image du glTF (None si illisible)."""
    out = []
    for im in g.get("images", []):
        try:
            if "bufferView" in im:
                octets = _vue_octets(g, bufs, im["bufferView"])[0]
            elif im.get("uri", "").startswith("data:"):
                octets = base64.b64decode(im["uri"].split(",", 1)[1])
            else:
                with open(os.path.join(base, _uri(im["uri"])), "rb") as f:
                    octets = f.read()
            nom = im.get("name") or os.path.basename(_uri(im.get("uri", ""))) or ""
            out.append((bytes(octets), nom))
        except (OSError, KeyError, ValueError):
            out.append(None)
    return out


def _texture_gltf(g, t):
    """Indice de l'image d'une texture glTF (ou de son extension webp/ktx : non lue)."""
    if t is None:
        return None
    tex = g.get("textures", [])[t["index"]] if t.get("index") is not None and t["index"] < len(g.get("textures", [])) else {}
    return tex.get("source")


def _ancetres(parents, i):
    """Noeuds parents de i, du plus proche au plus lointain."""
    out, vus = [], set()
    while parents.get(i) is not None and i not in vus:
        vus.add(i)
        i = parents[i]
        out.append(i)
    return out


def _lire_gltf(chemin):
    g, bufs, base = _gltf(chemin)
    images = _images_gltf(g, bufs, base)
    materiaux = []
    for m in g.get("materials", []):
        pbr = m.get("pbrMetallicRoughness", {})
        bc, occ = pbr.get("baseColorTexture"), m.get("occlusionTexture")
        materiaux.append({"nom": m.get("name") or "", "image": _texture_gltf(g, bc), "uv": (bc or {}).get("texCoord", 0),
                          "couleur": pbr.get("baseColorFactor"), "mode": m.get("alphaMode", "OPAQUE"), "double": bool(m.get("doubleSided")),
                          "eclairage": _texture_gltf(g, occ), "uv_eclairage": (occ or {}).get("texCoord", 1),
                          "sans_eclairage": "KHR_materials_unlit" in m.get("extensions", {}), "extras": (m.get("extras") or {}).get("machinimax") or {}})
    objets, peau = [], bool(g.get("skins"))
    scenes = g.get("scenes") or [{"nodes": [i for i in range(len(g.get("nodes", [])))]}]
    racines = scenes[g.get("scene", 0)].get("nodes", [])
    # Matrice monde et parent de chaque noeud (os des squelettes compris, modding phase 4).
    mondes, parents = {}, {}
    nodes = g.get("nodes", [])

    def poser(i, parent, m):
        mondes[i], parents[i] = m @ _matrice(nodes[i]), parent
        for c in nodes[i].get("children", []):
            if c not in mondes and c < len(nodes):
                poser(c, i, mondes[i])

    for r in [r for s in (g.get("scenes") or []) for r in s.get("nodes", [])] + list(range(len(nodes))):
        if r not in mondes and r < len(nodes) and not any(r in n.get("children", []) for n in nodes):
            poser(r, None, np.eye(4))
    nom_noeud = lambda i: (nodes[i].get("name") or f"noeud{i}") if i is not None and i < len(nodes) else ""

    def squelette(n):
        """Peau du noeud : noms des os, matrices inverses de liaison et matrices monde de repos, parent de chaque os."""
        if n.get("skin") is None or n["skin"] >= len(g.get("skins", [])):
            return None
        s = g["skins"][n["skin"]]
        joints = [j for j in s.get("joints", [])]
        if s.get("inverseBindMatrices") is not None:
            ibm = _accessor(g, bufs, s["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
        else:
            ibm = np.array([np.linalg.inv(mondes.get(j, np.eye(4))) for j in joints])
        return {"noms": [nom_noeud(j) for j in joints], "ibm": ibm, "noeuds": joints, "mondes": [mondes.get(j, np.eye(4)) for j in joints],
                "ancetres": [[(nom_noeud(a), mondes.get(a, np.eye(4))) for a in _ancetres(parents, j)] for j in joints]}

    def parcourir(i, parent, chemin_noms):
        n = g["nodes"][i]
        monde = parent @ _matrice(n)
        nom = n.get("name") or f"noeud{i}"
        if "mesh" in n:
            mesh = g["meshes"][n["mesh"]]
            prims = []
            for p in mesh.get("primitives", []):
                mode = p.get("mode", 4)
                at = p.get("attributes", {})
                if mode not in (4, 5, 6) or "POSITION" not in at:
                    continue
                pos = _accessor(g, bufs, at["POSITION"])[:, :3]
                if "indices" in p:
                    idx = _accessor(g, bufs, p["indices"]).ravel()
                else:
                    idx = np.arange(len(pos))
                if mode == 5:
                    idx = np.array([t for k in range(len(idx) - 2) for t in ((idx[k], idx[k + 1], idx[k + 2]) if k % 2 == 0 else (idx[k + 1], idx[k], idx[k + 2]))], dtype=np.int64)
                elif mode == 6:
                    idx = np.array([t for k in range(1, len(idx) - 1) for t in (idx[0], idx[k], idx[k + 1])], dtype=np.int64)
                prims.append({"positions": pos, "normales": _accessor(g, bufs, at["NORMAL"])[:, :3] if "NORMAL" in at else None,
                              "uvs": {k: _accessor(g, bufs, at[f"TEXCOORD_{k}"])[:, :2] for k in range(4) if f"TEXCOORD_{k}" in at},
                              "indices": idx.reshape(-1, 3) if len(idx) >= 3 else np.zeros((0, 3), np.int64),
                              "materiau": p.get("material"), "extras": (p.get("extras") or {}).get("machinimax") or {},
                              "peau": "JOINTS_0" in at,
                              "joints": _accessor(g, bufs, at["JOINTS_0"])[:, :4] if "JOINTS_0" in at else None,
                              "poids": _accessor(g, bufs, at["WEIGHTS_0"])[:, :4].astype(np.float64) if "WEIGHTS_0" in at else None,
                              "formes": [_accessor(g, bufs, t["POSITION"])[:, :3] if "POSITION" in t else None for t in p.get("targets", [])]})
            if prims:
                objets.append({"nom": nom, "monde": monde, "primitives": prims, "extras": {**((mesh.get("extras") or {}).get("machinimax") or {}), **((n.get("extras") or {}).get("machinimax") or {})},
                               "squelette": squelette(n), "noms_formes": [str(x) for x in ((mesh.get("extras") or {}).get("targetNames") or [])],
                               "ancetres": [(nom_noeud(a), mondes.get(a, np.eye(4))) for a in _ancetres(parents, i)]})
        for c in n.get("children", []):
            parcourir(c, monde, chemin_noms + [nom])

    for r in racines:
        parcourir(r, np.eye(4), [])
    return {"objets": objets, "materiaux": materiaux, "images": images, "peau": peau, "uv_haut": True}


# ----- OBJ -----
def _lire_mtl(chemin):
    out, cur = {}, None
    try:
        lignes = open(chemin, encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        return out
    for l in lignes:
        mots = l.strip().split(None, 1)
        if not mots or mots[0].startswith("#"):
            continue
        k, v = mots[0].lower(), (mots[1] if len(mots) > 1 else "").strip()
        if k == "newmtl":
            cur = out.setdefault(v, {"nom": v, "fichier": None, "kd": None, "d": 1.0, "masque": None})
        elif cur is None:
            continue
        elif k == "map_kd":
            cur["fichier"] = os.path.join(os.path.dirname(chemin), v.split()[-1] if " -" in " " + v else v)
        elif k == "kd":
            try:
                cur["kd"] = [float(x) for x in v.split()[:3]]
            except ValueError:
                pass
        elif k in ("d", "tr"):
            try:
                cur["d"] = float(v.split()[0]) if k == "d" else 1 - float(v.split()[0])
            except (ValueError, IndexError):
                pass
        elif k == "map_d":
            cur["masque"] = v
    return out


def _lire_obj(chemin):
    v, vt, vn = [], [], []
    groupes, mtl, cur_mat, cur_nom = {}, {}, "", os.path.splitext(os.path.basename(chemin))[0]
    for l in open(chemin, encoding="utf-8", errors="replace"):
        mots = l.split()
        if not mots:
            continue
        k = mots[0]
        if k == "v":
            v.append([float(x) for x in mots[1:4]])
        elif k == "vt":
            vt.append([float(x) for x in (mots[1:3] + ["0"])[:2]])
        elif k == "vn":
            vn.append([float(x) for x in mots[1:4]])
        elif k == "f":
            coins = []
            for c in mots[1:]:
                t = (c.split("/") + ["", ""])[:3]
                coins.append(tuple((int(x) - 1 if int(x) > 0 else {0: len(v), 1: len(vt), 2: len(vn)}[j] + int(x)) if x else -1 for j, x in enumerate(t)))
            for i in range(1, len(coins) - 1):
                groupes.setdefault((cur_nom, cur_mat), []).append((coins[0], coins[i], coins[i + 1]))
        elif k in ("o", "g") and len(mots) > 1:
            cur_nom = " ".join(mots[1:])
        elif k == "usemtl":
            cur_mat = " ".join(mots[1:])
        elif k == "mtllib":
            mtl.update(_lire_mtl(os.path.join(os.path.dirname(chemin), " ".join(mots[1:]))))
    v, vt, vn = np.array(v or [[0, 0, 0]], dtype=np.float64), np.array(vt or [[0, 0]], dtype=np.float64), np.array(vn or [[0, 0, 1]], dtype=np.float64)
    images, idx_image, materiaux, idx_mat = [], {}, [], {}
    for nom, m in mtl.items():
        img = None
        if m["fichier"]:
            if m["fichier"] not in idx_image:
                try:
                    images.append((open(m["fichier"], "rb").read(), os.path.basename(m["fichier"])))
                except OSError:
                    images.append(None)
                idx_image[m["fichier"]] = len(images) - 1
            img = idx_image[m["fichier"]]
        idx_mat[nom] = len(materiaux)
        materiaux.append({"nom": nom, "image": img, "uv": 0, "couleur": (m["kd"] or [1, 1, 1]) + [m["d"]], "mode": "BLEND" if m["d"] < 0.999 else ("MASK" if m["masque"] else "OPAQUE"),
                          "double": False, "eclairage": None, "uv_eclairage": 1, "sans_eclairage": False, "extras": {}})
    objets = {}
    for (nom, mat), tris in groupes.items():
        coins = {}
        ordre = []
        faces = []
        for t in tris:
            f = []
            for c in t:
                if c not in coins:
                    coins[c] = len(ordre)
                    ordre.append(c)
                f.append(coins[c])
            faces.append(f)
        o = np.array(ordre, dtype=np.int64)
        prim = {"positions": v[o[:, 0]], "normales": vn[np.maximum(o[:, 2], 0)] if (o[:, 2] >= 0).all() and len(vn) else None,
                "uvs": {0: vt[np.maximum(o[:, 1], 0)] * [1, -1] + [0, 1]} if (o[:, 1] >= 0).any() else {},
                "indices": np.array(faces, dtype=np.int64), "materiau": idx_mat.get(mat), "extras": {}, "peau": False}
        objets.setdefault(nom, {"nom": nom, "monde": np.eye(4), "primitives": [], "extras": {}})["primitives"].append(prim)
    return {"objets": list(objets.values()), "materiaux": materiaux, "images": images, "peau": False, "uv_haut": True}


def lire(chemin):
    """Modele d'un mod lu (garde en memoire tant que le fichier ne change pas)."""
    st = os.stat(chemin)
    cle = (chemin, st.st_size, st.st_mtime_ns)
    with _verrou:
        if cle in _CACHE:
            return _CACHE[cle]
    data = _lire_obj(chemin) if chemin.lower().endswith(".obj") else _lire_gltf(chemin)
    with _verrou:
        for k in [k for k in _CACHE if k[0] == chemin]:
            del _CACHE[k]
        _CACHE[cle] = data
    return data


# ----- Images -----
def nom_image(octets):
    return "mod_" + hashlib.sha1(octets).hexdigest()[:16] + ".dds"


def ranger_images(chemin):
    """Images du modele copiees dans cache_mods\\images : {nom virtuel "mod_<empreinte>.dds": chemin}."""
    out = {}
    for im in lire(chemin)["images"]:
        if not im:
            continue
        octets = im[0]
        ext = ".jpg" if octets[:3] == b"\xff\xd8\xff" else ".png" if octets[:4] == b"\x89PNG" else ".tga" if im[1].lower().endswith(".tga") else ".bmp" if octets[:2] == b"BM" else None
        if not ext:
            continue
        nom = nom_image(octets)
        sortie = os.path.join(DOSSIER_IMAGES, nom[:-4] + ext)
        if not os.path.isfile(sortie):
            os.makedirs(DOSSIER_IMAGES, exist_ok=True)
            tmp = sortie + ".tmp"
            with open(tmp, "wb") as f:
                f.write(octets)
            os.replace(tmp, sortie)
        out[nom] = sortie
    return out


_MEMES = {}


def _meme_image(octets, nom_jeu, jeu):
    """L'image du modele a-t-elle exactement les pixels de la texture du jeu nom_jeu ? (export de la phase 2 non retouche)"""
    cle = (hashlib.sha1(octets).hexdigest(), nom_jeu)
    if cle not in _MEMES:
        try:
            import msh
            from PIL import Image
            a = np.asarray(Image.open(io.BytesIO(octets)).convert("RGBA"))
            b = np.asarray(Image.open(io.BytesIO(msh.read(nom_jeu, jeu))).convert("RGBA"))
            _MEMES[cle] = a.shape == b.shape and bool(np.array_equal(a, b))
        except Exception:
            _MEMES[cle] = False
    return _MEMES[cle]


IMAGES_MOD = (".png", ".dds", ".tga", ".jpg", ".jpeg", ".bmp")


def _texture(data, i, noms, jeu, dossier=None):
    """Nom de texture pour la vue : celle du jeu si l'image est la sienne ; sinon une image du dossier du mod qui porte le
    nom du materiau ou de l'image (ma_coupe.png -> "ma_coupe.dds", que mods.inscrire a deja inscrite : ses variantes
    ma_coupe_bk.png, son reflet ma_coupe_sp.png suivent alors les regles de noms du jeu) ; sinon la copie du mod."""
    if i is None or i >= len(data["images"]) or not data["images"][i]:
        return None
    octets, nom_img = data["images"][i]
    for n in noms + [nom_img]:
        cand = _sans_suffixe(n) + ".dds"
        if cand != ".dds" and cand in jeu and _meme_image(octets, cand, jeu):
            return cand
    if dossier:
        for n in noms + [nom_img]:
            stem = _sans_suffixe(n)
            if stem and any(os.path.isfile(os.path.join(dossier, stem + e)) for e in IMAGES_MOD):
                return stem + ".dds"
    return nom_image(octets)


# ----- Morceaux pour la vue -----
GEOMETRIE = {"positions", "normales", "uvs", "uv2", "indices", "os", "poids", "sommet0", "sommets", "noeud", "montre_si", "cache_si", "materiau"}


def _normales(pos, tri):
    n = np.zeros_like(pos)
    f = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    for k in range(3):
        np.add.at(n, tri[:, k], f)
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    return np.where(ln > 1e-12, n / np.maximum(ln, 1e-12), [0.0, 0.0, 1.0])


def avis(chemin):
    """Ce que la vue fera du modele : (code, ...) ; liste vide = rien a signaler."""
    try:
        d = lire(chemin)
    except Exception as e:
        return [("modele_illisible", str(e) or type(e).__name__)]
    out = []
    if d["peau"]:
        out.append(("modele_peau",))
    if not d["objets"]:
        out.append(("modele_vide",))
    tri = sum(len(p["indices"]) for o in d["objets"] for p in o["primitives"])
    if tri > 300000:
        out.append(("modele_lourd", tri))
    perdues = sum(1 for im in d["images"] if im is None)
    if perdues:
        out.append(("images_absentes", perdues))
    return out


NOMS_SOL = {"sol", "floor", "ground"}


def _place(place):
    """Matrice 4 x 4 (repere du jeu) d'un decalage [x, y, z] et d'une rotation en degres autour de la verticale."""
    m = np.eye(4)
    if place:
        a = np.radians(float(place[3]) if len(place) > 3 else 0.0)
        m[:3, :3] = [[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]]
        m[:3, 3] = [float(x) for x in (list(place[:3]) + [0, 0, 0])[:3]]
    return m


def est_sol(nom):
    return _sans_suffixe(nom) in NOMS_SOL


def _triangles(chemin, place, garder):
    """Triangles (n, 3, 3) dans le repere du jeu, place comprise, des objets du modele retenus par garder(nom)."""
    d, p4 = lire(chemin), _place(place)
    out = []
    for o in d["objets"]:
        if not garder(o["nom"]):
            continue
        m = p4 @ _VERS_JEU4 @ o["monde"]
        for p in o["primitives"]:
            pos = p["positions"] @ m[:3, :3].T + m[:3, 3]
            tri = p["indices"][(p["indices"] < len(pos)).all(1)]
            out.append(pos[tri])
    return np.concatenate(out) if out else np.zeros((0, 3, 3))


def sol(chemin, place=None):
    """Sol de marche d'un decor de mod (objet nomme "sol", "floor" ou "ground", jamais dessine), sous la forme de
    msh.walk_floor : triangles du plus haut au plus bas, murs retires. None : pas d'objet sol (sol plat a 0)."""
    tris = _triangles(chemin, place, est_sol)
    if not len(tris):
        return None
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    size = np.linalg.norm(n, axis=1)
    n = n / np.where(size > 0, size, 1)[:, None]
    good = (size > 1e-12) & (np.abs(n[:, 2]) >= 0.1)
    order = sorted(np.nonzero(good)[0], key=lambda i: -float(tris[i, :, 2].sum()))
    if not order:
        return None
    tris, n = tris[order], n[order]
    return tris, n, -(n * tris[:, 0]).sum(1)


def plats(chemin, place=None):
    """Triangles a plat des objets dessines (comme acteurs.visible_floor) : le sol que l'on voit."""
    t = _triangles(chemin, place, lambda nom: not est_sol(nom))
    if not len(t):
        return np.zeros((0, 3, 3))
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    size = np.linalg.norm(n, axis=1)
    return t[(size > 1e-9) & (np.abs(n[:, 2]) > 0.9 * np.where(size > 0, size, 1))]


def parties(chemin, jeu, reference=None, mode="plat", noeuds=None, place=None, sans_sol=False):
    """Morceaux de la vue (comme vue3d.Vue.geometry) du modele d'un mod.
    jeu : table du jeu sans les mods (mods._base) ; reference : morceaux du modele du jeu remplace (reglages retrouves par
    le nom du materiau, masques et noeud par le nom du noeud) ; mode : "plat" (objet pose, modele seul), "objet" (os = noeud
    de l'objet, comme acteurs.prop_parts) ou "decor" (noeud du decor) ; noeuds : noms des noeuds du modele du jeu ;
    place : [x, y, z, angle] d'un decor de mod pose sur les scenes d'un decor du jeu ; sans_sol : objet "sol" pas dessine."""
    d = lire(chemin)
    if d["peau"]:
        return None
    ref = reference or []
    # Reglages du jeu par (noeud, materiau, eclairage), puis (materiau, eclairage), puis materiau : une meme texture peut
    # etre decoupee dans un lot et pas dans un autre (glas_ph02 du bar).
    reglages = {}
    for p in ref:
        r = {k: v for k, v in p.items() if k not in GEOMETRIE}
        for cle in ((p.get("noeud"), p.get("materiau"), p.get("lightmap")), (p.get("materiau"), p.get("lightmap")), p.get("materiau")):
            reglages.setdefault(cle, r)
    noms_noeuds = [(n or "").lower() for n in (noeuds or [])]
    # Noeud par defaut d'un objet : celui qui porte le plus de triangles dans le jeu (la carrosserie, pas une roue).
    compte = {}
    for p in ref:
        k = (p.get("os") or [0])[0]
        compte[k] = compte.get(k, 0) + len(p.get("indices", []))
    defaut = max(compte, key=compte.get) if compte else 0
    masques = {}
    for p in ref:
        masques.setdefault((p.get("noeud"), p.get("materiau")), set()).add((p.get("montre_si", 0), p.get("cache_si", 0)))
    centres = _centres(ref) if mode == "decor" and place is None else None
    out = []
    p4 = _place(place)
    for o in d["objets"]:
        if sans_sol and est_sol(o["nom"]):
            continue
        nom = _sans_suffixe(o["nom"])
        noeud_o = o["extras"].get("noeud")
        if noeud_o is None:
            if nom in noms_noeuds:
                noeud_o = noms_noeuds.index(nom)
            elif re.fullmatch(r"noeud_\d+", nom):
                noeud_o = int(nom[6:])
        # Monde glTF -> jeu, puis place du decor (dans le repere du jeu).
        m = p4 @ _VERS_JEU4 @ o["monde"]
        inv_t = np.linalg.inv(m[:3, :3]).T if abs(np.linalg.det(m[:3, :3])) > 1e-12 else np.eye(3)
        miroir = np.linalg.det(m[:3, :3]) < 0
        for p in o["primitives"]:
            pos = p["positions"] @ m[:3, :3].T + m[:3, 3]
            tri = p["indices"][:, ::-1] if miroir else p["indices"]
            tri = tri[(tri < len(pos)).all(1)]
            if not len(tri):
                continue
            if p["normales"] is not None and len(p["normales"]) == len(pos):
                nr = p["normales"] @ inv_t.T
                ln = np.linalg.norm(nr, axis=1, keepdims=True)
                nr = np.where(ln > 1e-9, nr / np.maximum(ln, 1e-9), [0.0, 0.0, 1.0])
            else:
                nr = _normales(pos, tri)
            # Decor sans noms de noeuds (exporte sans etre ouvert, avant le 2026-12-22) : ses portes sont retrouvees par leur place.
            for noeud, tri in _par_noeud(pos, tri, centres) if centres and noeud_o is None else [(noeud_o, tri)]:
                mat = d["materiaux"][p["materiau"]] if p["materiau"] is not None and p["materiau"] < len(d["materiaux"]) else None
                nom_mat = _sans_suffixe(mat["nom"]) + ".dds" if mat and mat["nom"] else None
                tex = _texture(d, mat["image"], [mat["nom"]], jeu, os.path.dirname(chemin)) if mat else None
                uv = p["uvs"].get(mat["uv"] if mat else 0, p["uvs"].get(0))
                if uv is None:
                    uv = np.zeros((len(pos), 2))
                part = {}
                # Texture d'eclairage (occlusion) et son jeu d'uv.
                lm, uv2 = None, None
                if mat and mat["eclairage"] is not None:
                    lm = _texture(d, mat["eclairage"], [], jeu)
                    uv2 = p["uvs"].get(mat["uv_eclairage"])
                # Reglages : ceux du materiau du jeu de meme nom (texture inchangee ou non), sinon ceux du glTF.
                base = None
                for t in (tex, nom_mat):
                    base = base or reglages.get((noeud, t, lm)) or reglages.get((t, lm)) or reglages.get(t)
                base = base or (mat or {}).get("extras") or None
                if base:
                    part.update({k: v for k, v in base.items() if k not in GEOMETRIE and k != "lightmap"})
                elif mat:
                    if mat["mode"] == "MASK":
                        part["decoupe"] = True
                        part["alpha"] = True
                    elif mat["mode"] == "BLEND":
                        part["melange"] = True
                        part["alpha"] = True
                    if mat["double"]:
                        part["double"] = True
                    if mat["sans_eclairage"]:
                        part["sans_eclairage"] = True
                if tex is None and mat and mat.get("couleur"):
                    c = [float(x) for x in (list(mat["couleur"]) + [1, 1, 1, 1])[:4]]
                    part["couleur"] = [round(x, 4) for x in c]
                part["materiau"] = tex or (nom_mat if nom_mat in jeu else None) or "dummy.dds"
                if lm and uv2 is not None:
                    part["lightmap"] = lm
                    part["uv2"] = uv2.ravel().round(4).tolist()
                if mode == "decor":
                    part["noeud"] = noeud
                    mk = masques.get((noeud, part["materiau"]))
                    if mk and len(mk) == 1:
                        part["montre_si"], part["cache_si"] = next(iter(mk))
                    for k in ("montre_si", "cache_si"):
                        if k in p["extras"]:
                            part[k] = p["extras"][k]
                # Morceaux de 65535 sommets au plus (indices 16 bits de la vue).
                for sous in _decouper(tri, len(pos)):
                    garde = np.unique(sous)
                    remap = np.full(len(pos), -1, np.int64)
                    remap[garde] = np.arange(len(garde))
                    q = dict(part)
                    n = len(garde)
                    q["positions"] = pos[garde].ravel().round(5).tolist()
                    q["normales"] = nr[garde].ravel().round(4).tolist()
                    q["uvs"] = uv[garde].ravel().round(5).tolist()
                    if "uv2" in part:
                        q["uv2"] = np.array(part["uv2"]).reshape(-1, 2)[garde].ravel().tolist()
                    q["indices"] = remap[sous].ravel().tolist()
                    if mode == "objet":
                        k = noeud if noeud is not None else defaut
                        q["os"], q["poids"] = [k, 0, 0, 0] * n, [1, 0, 0, 0] * n
                        q.setdefault("montre_si", 0)
                        q.setdefault("cache_si", 0)
                    out.append(q)
    return out


def _cases(pos, tri):
    """Deux cles par triangle, d'apres son centre (cases de 1 cm, deux grilles decalees : un centre au bord d'une case de
    l'une est au milieu d'une case de l'autre)."""
    c = pos[tri].mean(1) / 0.01
    return [list(map(tuple, (np.floor(c + d).astype(np.int64)).tolist())) for d in (0.0, 0.5)]


def _centres(ref):
    """{case : noeud} des triangles du decor du jeu, pour _par_noeud ; None si ses noeuds ne sont pas connus."""
    out = ({}, {})
    for p in ref:
        if p.get("noeud") is None:
            continue
        pos, tri = np.array(p["positions"], dtype=float).reshape(-1, 3), np.array(p["indices"], dtype=np.int64).reshape(-1, 3)
        for table, cles in zip(out, _cases(pos, tri)):
            for k in cles:
                table.setdefault(k, p["noeud"])
    return out if out[0] else None


def _par_noeud(pos, tri, centres):
    """[(noeud, triangles)] : chaque triangle reste au meme endroit que dans le decor du jeu reprend son noeud ; les autres
    (ajoutes ou deplaces par l'auteur du mod) n'en ont pas et restent fixes."""
    a, b = _cases(pos, tri)
    n = np.array([centres[0].get(x, centres[1].get(y, -1)) for x, y in zip(a, b)])
    return [(int(k) if k >= 0 else None, tri[n == k]) for k in np.unique(n)]


def _decouper(tri, n):
    if n <= MAX_SOMMETS:
        return [tri]
    out, cur, vus = [], [], set()
    for t in tri:
        neuf = {int(x) for x in t} - vus
        if len(vus) + len(neuf) > MAX_SOMMETS:
            out.append(np.array(cur))
            cur, vus = [], set()
            neuf = {int(x) for x in t}
        cur.append(t)
        vus |= neuf
    if cur:
        out.append(np.array(cur))
    return out


def boite(chemin):
    """(min, max) du modele dans le repere du jeu."""
    d = lire(chemin)
    pts = [(p["positions"] @ o["monde"][:3, :3].T + o["monde"][:3, 3]) @ VERS_JEU.T for o in d["objets"] for p in o["primitives"]]
    if not pts:
        return [0, 0, 0], [0, 0, 0]
    pts = np.concatenate(pts)
    return pts.min(0).tolist(), pts.max(0).tolist()


# ----- Modeles portes par les acteurs (modding phase 4) -----
# Formes du .glb (cles de forme de Blender) lues comme celles du .inf du jeu (acteurs.morph_blocks) : ecart "gros" (curseur
# Poids) et ecart "muscle" (poitrine de la fiche).
NOMS_POIDS = {"poids", "gros", "fat", "weight"}
NOMS_POITRINE = {"poitrine", "muscle", "enh", "chest", "breast"}
# Materiau qui recoit la peau composee de l'acteur (peau, maquillage du corps, couches du costume) : la texture "cos_*" du
# gabarit, comme le jeu (acteurs.costume_flags).
NOMS_PEAU = {"peau", "skin"}
# Zones de couleur (materiau "teinte_1", "tint_2", "couleur_3"...) : couleur choisie dans la salle de relookage (cle
# "teintes" de l'acteur), qui multiplie la texture comme la teinte des pantins ; au depart, la couleur du materiau.
ZONE_TEINTE = re.compile(r"(?:teinte|tint|couleur|colou?r)[ _.-]?(\d)")
# Joint ajoute par gltf_export aux corps : lots sans peau, immobiles dans le repere de l'acteur (acteurs.STILL_BONE).
IMMOBILE, OS_IMMOBILE = "immobile", 32


def _noms_gabarit(gabarit):
    count = struct.unpack_from("<I", gabarit, 4)[0]
    flags = gabarit[0x16]
    head = 0x18 + 4 * (bool(flags & 0x02) + bool(flags & 0x40) + bool(flags & 0x80))
    return [gabarit[head + i * 32:head + (i + 1) * 32].split(b"\0")[0].decode("latin1").lower() for i in range(count)]


def lots(chemin, jeu, gabarit, os_jeu, lots_gabarit, os_defaut=None, soi=False, immobile=None):
    """Lots facon msh.batches du modele d'un mod porte par les acteurs (corps, coiffure, piece), pour msh.ModMsh.
    gabarit : octets du .msh du jeu qui donne le squelette et l'en-tete ; os_jeu : ses os (acteurs.skeleton : nom, parent,
    matrice de repos dans le repere du jeu) ; lots_gabarit : ses lots (reglages des materiaux par nom de texture).
    Renvoie (lots, formes (3, sommets, 6) ou None, bilan {os_inconnus, formes, triangles}).

    Os par NOM (root, chest, head...). Sommets : leur place dans la pose de LIAISON du .glb (les positions du fichier, que
    les matrices inverses de liaison relient aux os ; regle du glTF), dans le repere du jeu ; le modele doit donc etre fait
    sur le squelette exporte par Machinimax (meme repos que le jeu). Pas le repos des noeuds : il ne peut pas ecrire le
    cisaillement des os des animaux du jeu (jusqu'a 15 %, p_horse_v01), que les matrices de liaison gardent (avant : chien
    1,5 cm et cheval 3,5 cm a cote de ceux du jeu). Blender change l'orientation des os a l'import et a l'export, pas la
    place des articulations : c'est elle qui est comparee au repos du jeu (bilan["ecart_repos"], metres). Os
    inconnu : celui du jeu de son plus proche parent connu (bilan["os_inconnus"]). Objet sans peau rattache (enfant) a un
    os de meme nom dans Blender : rigide sur cet os ; sinon sur os_defaut (accessoire declare) ; sinon sans os (l'appelant
    choisit, comme pour le jeu). soi : l'objet lui-meme peut etre un os (morceau anime d'un objet sans peau, phase 5) ;
    immobile : os du joint "immobile" (OS_IMMOBILE pour le squelette humain)."""
    d = lire(chemin)
    dossier = os.path.dirname(chemin)
    index = {nom.lower(): i for i, (nom, _, _) in enumerate(os_jeu)}
    repos = [m for (_, _, m) in os_jeu]
    noms_g = _noms_gabarit(gabarit)
    slot = next((n for n in noms_g if n.startswith("cos_")), None)
    reglages = {}
    for b in lots_gabarit:
        reglages.setdefault(b["material"].lower(), (b["rendu"], b["alpha"]))
    genre = (lots_gabarit[0]["kind"] if lots_gabarit else 0x71) & ~0x101
    inconnus, out, formes, avec_formes, ecart = set(), [], [], False, 0.0

    def os_de(nom, ancetres):
        """(numero de l'os du jeu, matrice monde de liaison du .glb de l'os retenu) ; None si rien de connu."""
        if nom.lower() in index:
            return index[nom.lower()], None
        for a, m in ancetres:
            if a.lower() in index:
                return index[a.lower()], m
        return None

    for o in d["objets"]:
        if est_sol(o["nom"]):
            continue
        sk = o.get("squelette")
        # Matrice de chaque joint : sommet lie -> place au repos dans le repere du jeu ; os du jeu de chaque joint.
        S, num = None, None
        if sk:
            S, num = [], []
            for j, nom in enumerate(sk["noms"]):
                S.append(_VERS_JEU4)
                if nom.lower() == IMMOBILE:
                    num.append(OS_IMMOBILE if immobile is None else immobile)
                    continue
                r = os_de(nom, sk["ancetres"][j])
                if r is None:
                    inconnus.add(nom)
                    num.append(0)
                    continue
                k, m_anc = r
                if m_anc is not None:
                    inconnus.add(nom)
                else:
                    ecart = max(ecart, float(np.linalg.norm((_VERS_JEU4 @ np.linalg.inv(sk["ibm"][j]))[:3, 3] - repos[k][:3, 3])))
                num.append(k)
            S, num = np.array(S), np.array(num)
        # Objet sans peau enfant d'un os : rigide sur cet os.
        rigide = None
        for a, m in ([(o["nom"], o["monde"])] if soi else []) + o.get("ancetres", []):
            if a.lower() in index:
                rigide = (index[a.lower()], _VERS_JEU4 @ o["monde"])
                break
        noms_f = [x.lower() for x in o.get("noms_formes", [])]
        for p in o["primitives"]:
            pos0 = p["positions"]
            n = len(pos0)
            tri = p["indices"]
            tri = tri[(tri < n).all(1)]
            if not len(tri):
                continue
            nr0 = p["normales"] if p["normales"] is not None and len(p["normales"]) == n else None
            deltas = {}
            for t, f in zip(noms_f, p.get("formes") or []):
                if f is not None and len(f) == n:
                    if t in NOMS_POIDS:
                        deltas["gros"] = f
                    elif t in NOMS_POITRINE:
                        deltas["muscle"] = f
            if sk is not None and p["joints"] is not None and p["poids"] is not None:
                J = np.clip(p["joints"].astype(np.int64), 0, len(S) - 1)
                W = np.nan_to_num(np.maximum(p["poids"], 0.0))
                s = W.sum(1, keepdims=True)
                W = np.where(s > 1e-9, W / np.maximum(s, 1e-9), [1.0, 0, 0, 0])
                M = np.einsum("vk,vkij->vij", W, S[J])
                os_ = np.where(W > 0, num[J], 0)
                peau = (os_.astype(np.uint8), W.astype(np.float32))
            else:
                M = np.repeat(((rigide[1] if rigide else _VERS_JEU4 @ o["monde"]))[None], n, axis=0)
                k = rigide[0] if rigide else os_defaut
                peau = (np.tile([k, 0, 0, 0], (n, 1)).astype(np.uint8), np.tile([1.0, 0, 0, 0], (n, 1)).astype(np.float32)) if k is not None else None
            pos = np.einsum("vij,vj->vi", M[:, :3, :3], pos0) + M[:, :3, 3]
            miroir = np.linalg.det(M[0, :3, :3]) < 0
            if miroir:
                tri = tri[:, ::-1]
            if nr0 is not None:
                nr = np.einsum("vij,vj->vi", np.linalg.inv(M[:, :3, :3]).transpose(0, 2, 1), nr0)
                ln = np.linalg.norm(nr, axis=1, keepdims=True)
                nr = np.where(ln > 1e-9, nr / np.maximum(ln, 1e-9), [0.0, 0.0, 1.0])
            else:
                nr = _normales(pos, tri)
            dl = {k: np.einsum("vij,vj->vi", M[:, :3, :3], v) for k, v in deltas.items()}
            avec_formes = avec_formes or bool(dl)
            mat = d["materiaux"][p["materiau"]] if p["materiau"] is not None and p["materiau"] < len(d["materiaux"]) else None
            nom_mat = _sans_suffixe(mat["nom"]) if mat and mat["nom"] else ""
            tex = _texture(d, mat["image"], [mat["nom"]], jeu, dossier) if mat else None
            if nom_mat in NOMS_PEAU and slot:
                tex = slot
            elif tex is None and nom_mat + ".dds" in noms_g:
                tex = nom_mat + ".dds"
            uv = p["uvs"].get(mat["uv"] if mat else 0, p["uvs"].get(0))
            if uv is None:
                uv = np.zeros((n, 2))
            # Reglages du materiau du jeu de meme texture, sinon ceux du glTF.
            if tex and tex.lower() in reglages:
                rendu, alpha = reglages[tex.lower()]
                rendu = dict(rendu)
            else:
                mode_ = (mat or {}).get("mode", "OPAQUE")
                rendu = {"melange": mode_ == "BLEND", "decoupe": mode_ == "MASK", "double": bool((mat or {}).get("double")), "couleur": None,
                         "profondeur": True, "sans_eclairage": bool((mat or {}).get("sans_eclairage")), "recoit_ombre": False}
                if tex is None and mat and mat.get("couleur"):
                    rendu["couleur"] = [round(float(x), 3) for x in (list(mat["couleur"]) + [1, 1, 1])[:3]]
                alpha = mode_ != "OPAQUE"
            zone = ZONE_TEINTE.fullmatch(nom_mat or "")
            if zone and int(zone.group(1)):
                rendu["zone_teinte"] = int(zone.group(1))
                rendu["couleur"] = [round(float(x), 3) for x in (list((mat or {}).get("couleur") or [1, 1, 1]) + [1, 1, 1])[:3]]
            for sous in _decouper(tri, n):
                garde = np.unique(sous)
                remap = np.full(n, -1, np.int64)
                remap[garde] = np.arange(len(garde))
                k = len(garde)
                brut = np.zeros((k, 8), np.int16)
                brut[:, 3:6] = np.round((np.clip(nr[garde], -1, 1) + 1) / 2 * 65535).astype(np.uint16).view(np.int16)
                out.append({"material": tex or "dummy.dds", "alpha": bool(alpha), "kind": genre | (1 if peau is not None else 0),
                            "materiau_index": len(out), "indices": remap[sous].ravel().astype(np.uint16), "raw": brut, "at": 0, "bloc": 0, "end": 0,
                            "uvmap": (0.0, 0.0, 1.0, 1.0), "positions": pos[garde].astype("<f4"), "uvs": uv[garde].astype("<f4"),
                            "lightmap": None, "cache": False, "rendu": rendu, "mod": True,
                            "peau": (peau[0][garde], peau[1][garde]) if peau is not None else None})
                z = np.zeros((k, 3))
                formes.append((np.hstack([pos[garde], nr[garde]]), np.hstack([dl.get("gros", z)[garde] if "gros" in dl else z, z]),
                               np.hstack([dl.get("muscle", z)[garde] if "muscle" in dl else z, z])))
    blocs = None
    if avec_formes and formes:
        blocs = np.stack([np.concatenate([f[i] for f in formes]) for i in range(3)]).astype(np.float64)
    return out, blocs, {"os_inconnus": sorted(inconnus), "formes": avec_formes, "triangles": sum(len(b["indices"]) // 3 for b in out), "ecart_repos": round(ecart, 4)}


# ----- Squelettes et animations (phase 5 du modding, 2026-12-21) -----
# Un modele de mod qui bouge (animal, objet dont les morceaux bougent) devient pour la vue un objet a peau du jeu : jusqu'a
# 64 os (vue3d.html : 64 matrices par modele anime), une matrice par os et par image (pose x repos^-1, comme
# acteurs.animation_frames). Os : les joints de la 1re peau ; sans peau, les noeuds des maillages et les noeuds animes
# (chaque morceau est alors rigide sur son noeud). Images : 30 par seconde, sur la duree de l'animation glTF.
MAX_OS = 64
IMAGES_PAR_SECONDE = 30.0
_SCENES = {}


def _scene_animee(chemin):
    """Noeuds (parent, repos TRS ou matrice), peau et animations (canaux) d'un .glb / .gltf, garde en memoire."""
    st = os.stat(chemin)
    cle = (chemin, st.st_size, st.st_mtime_ns)
    with _verrou:
        if cle in _SCENES:
            return _SCENES[cle]
    if chemin.lower().endswith(".obj"):
        sc = {"noeuds": [], "parents": {}, "peau": None, "animations": [], "maillages": []}
    else:
        g, bufs, _ = _gltf(chemin)
        nodes = g.get("nodes", [])
        parents = {c: i for i, n in enumerate(nodes) for c in n.get("children", []) if c < len(nodes)}
        noeuds = []
        for i, n in enumerate(nodes):
            noeuds.append({"nom": n.get("name") or f"noeud{i}", "matrice": np.array(n["matrix"], dtype=np.float64).reshape(4, 4).T if "matrix" in n else None,
                           "t": np.array(n.get("translation", [0, 0, 0]), dtype=np.float64), "r": np.array(n.get("rotation", [0, 0, 0, 1]), dtype=np.float64),
                           "s": np.array(n.get("scale", [1, 1, 1]), dtype=np.float64)})
        # Peau retenue : celle du premier maillage qui en a une.
        peau = next((n["skin"] for n in nodes if n.get("skin") is not None and "mesh" in n and n["skin"] < len(g.get("skins", []))), None)
        animations = []
        for k, a in enumerate(g.get("animations", [])):
            canaux, duree = {}, 0.0
            for c in a.get("channels", []):
                cible = c.get("target", {})
                if cible.get("node") is None or cible.get("path") not in ("translation", "rotation", "scale") or c.get("sampler") is None:
                    continue
                s = a["samplers"][c["sampler"]]
                t = _accessor(g, bufs, s["input"]).ravel()
                v = _accessor(g, bufs, s["output"])
                interp = s.get("interpolation", "LINEAR")
                if interp == "CUBICSPLINE":
                    v = v.reshape(len(t), 3, -1)[:, 1]
                if not len(t) or len(v) < len(t):
                    continue
                canaux.setdefault(cible["node"], {})[cible["path"]] = (t, v[:len(t)], interp)
                duree = max(duree, float(t[-1]))
            if canaux:
                animations.append({"nom": a.get("name") or f"animation{k}", "canaux": canaux, "duree": duree,
                                   "extras": (a.get("extras") or {}).get("machinimax") or {}})
        sc = {"noeuds": noeuds, "parents": parents, "peau": g["skins"][peau] if peau is not None else None, "animations": animations,
              "maillages": [i for i, n in enumerate(nodes) if "mesh" in n]}
    with _verrou:
        for k in [k for k in _SCENES if k[0] == chemin]:
            del _SCENES[k]
        _SCENES[cle] = sc
    return sc


def _echantillon(canal, t, defaut, rotation=False):
    """Valeurs d'un canal glTF aux instants t (LINEAR, STEP ; CUBICSPLINE : valeurs des cles, entre elles lineaire)."""
    if canal is None:
        return np.tile(defaut, (len(t), 1))
    temps, v, interp = canal
    i0 = np.clip(np.searchsorted(temps, t, side="right") - 1, 0, len(temps) - 1)
    if interp == "STEP" or len(temps) == 1:
        return v[i0].copy()
    i1 = np.minimum(i0 + 1, len(temps) - 1)
    ecart = temps[i1] - temps[i0]
    u = np.clip(np.where(ecart > 1e-9, (t - temps[i0]) / np.maximum(ecart, 1e-9), 0.0), 0, 1)[:, None]
    a, b = v[i0], v[i1]
    if rotation:
        b = np.where((a * b).sum(1, keepdims=True) < 0, -b, b)
        q = a * (1 - u) + b * u
        return q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)
    return a * (1 - u) + b * u


def _trs_matrices(t, q, s):
    x, y, z, w = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    m = np.zeros((len(t), 4, 4))
    m[:, 0, 0], m[:, 0, 1], m[:, 0, 2] = 1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)
    m[:, 1, 0], m[:, 1, 1], m[:, 1, 2] = 2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)
    m[:, 2, 0], m[:, 2, 1], m[:, 2, 2] = 2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)
    m[:, :3, :3] *= s[:, None, :]
    m[:, :3, 3] = t
    m[:, 3, 3] = 1
    return m


def _mondes(sc, animation, instants):
    """Matrice monde (repere glTF) de chaque noeud a chaque instant : {noeud: (F, 4, 4)} ; animation None : repos."""
    canaux = animation["canaux"] if animation else {}
    F, out = len(instants), {}

    def monde(i):
        if i in out:
            return out[i]
        n, c = sc["noeuds"][i], canaux.get(i, {})
        if n["matrice"] is not None and not c:
            local = np.broadcast_to(n["matrice"], (F, 4, 4))
        else:
            local = _trs_matrices(_echantillon(c.get("translation"), instants, n["t"]), _echantillon(c.get("rotation"), instants, n["r"], True),
                                  _echantillon(c.get("scale"), instants, n["s"]))
        p = sc["parents"].get(i)
        out[i] = local if p is None else monde(p) @ local
        return out[i]

    for i in range(len(sc["noeuds"])):
        monde(i)
    return out


def animations(chemin):
    """Noms des animations du modele, dans l'ordre du fichier."""
    try:
        return [a["nom"] for a in _scene_animee(chemin)["animations"]]
    except Exception:
        return []


def squelette_propre(chemin):
    """Squelette du modele pour la vue : [(nom, parent dans la liste ou -1, repos monde dans le repere du jeu, noeud glTF)].
    Joints de la 1re peau ; sans peau mais avec des animations : noeuds des maillages et noeuds animes, avec leurs parents
    animes (objet dont les morceaux bougent) ; [] sinon (objet fixe)."""
    sc = _scene_animee(chemin)
    if sc["peau"] is not None:
        liste = [j for j in sc["peau"].get("joints", []) if j < len(sc["noeuds"])]
    elif sc["animations"]:
        animes = {i for a in sc["animations"] for i in a["canaux"]}
        garde = set(sc["maillages"]) | animes
        # Parents animes d'un morceau : ils le deplacent aussi.
        for i in list(garde):
            p = sc["parents"].get(i)
            while p is not None:
                if p in animes:
                    garde.add(p)
                p = sc["parents"].get(p)
        liste = sorted(garde)
    else:
        return []
    repos, lien = _mondes(sc, None, np.zeros(1)), liaisons(chemin)
    place = {j: k for k, j in enumerate(liste)}
    out = []
    for j in liste:
        p = sc["parents"].get(j)
        while p is not None and p not in place:
            p = sc["parents"].get(p)
        out.append((sc["noeuds"][j]["nom"], place[p] if p is not None else -1, lien[j] if j in lien else _VERS_JEU4 @ repos[j][0], j))
    return out


def liaisons(chemin):
    """{noeud : matrice de liaison (inverse de la matrice inverse de liaison) dans le repere du jeu} des joints de la peau
    retenue : repere de chaque os quand les sommets sont a la place ecrite dans le fichier."""
    sc = _scene_animee(chemin)
    if sc["peau"] is None:
        return {}
    if "liaisons" not in sc:
        g, bufs, _ = _gltf(chemin)
        s = sc["peau"]
        joints = s.get("joints", [])
        if s.get("inverseBindMatrices") is not None:
            ibm = _accessor(g, bufs, s["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
            sc["liaisons"] = {j: _VERS_JEU4 @ np.linalg.inv(ibm[k]) for k, j in enumerate(joints) if k < len(ibm)}
        else:
            repos = _mondes(sc, None, np.zeros(1))
            sc["liaisons"] = {j: _VERS_JEU4 @ repos[j][0] for j in joints if j in repos}
    return sc["liaisons"]


def cadence_cles(chemin):
    """Cles par seconde des animations (ecart median entre deux cles) ; None sans animation. Blender les reechantillonne a
    la cadence de sa scene (24 par defaut) : le galop du cheval s'ecartait alors de 18 cm du jeu entre les images communes
    (essai du 2026-12-21) ; a 30, rien ne se perd."""
    ecarts = [np.diff(t) for a in _scene_animee(chemin)["animations"] for c in a["canaux"].values() for t, _, _ in c.values() if len(t) > 2]
    ecarts = np.concatenate(ecarts) if ecarts else np.zeros(0)
    ecarts = ecarts[ecarts > 1e-6]
    return round(1.0 / float(np.median(ecarts)), 2) if len(ecarts) else None


def poses(chemin, animation, noeuds, fps=IMAGES_PAR_SECONDE):
    """(F, len(noeuds), 4, 4) : matrice monde de chaque noeud glTF, dans le repere du jeu, a chaque image de l'animation
    (nom ; None : une image, le repos). Images a fps par seconde, de 0 a la duree de l'animation comprise."""
    sc = _scene_animee(chemin)
    a = next((x for x in sc["animations"] if x["nom"] == animation), None) if animation is not None else None
    images = max(1, int(round(a["duree"] * fps)) + 1) if a else 1
    m = _mondes(sc, a, np.arange(images) / fps)
    return np.stack([_VERS_JEU4 @ m[j] if j is not None and j in m else np.tile(np.eye(4), (images, 1, 1)) for j in noeuds], axis=1)
