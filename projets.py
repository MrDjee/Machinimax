"""Projets de Machinimax (ecran d'accueil, demande de l'utilisateur le 2026-12-16, comme DaVinci Resolve).

Un projet = un dossier de PROJETS (Documents\\Machinimax\\Projets\\<nom>) :
    projet.json   le film, au meme format que les anciens projets enregistres a la main (titre, distribution, scenes,
                  plans, montage_vus, voix), qu'on peut donc importer tels quels ;
    vignette.jpg  image de la vue 3D prise a l'enregistrement (absente : la vignette "Machinimax" de l'accueil).
Le nom du dossier vient du titre (caracteres interdits par Windows remplaces) ; un nom deja pris recoit _02, _03...
Supprimer un projet l'envoie a la Corbeille de Windows (recuperable).

    python projets.py      liste les projets
"""
import base64, ctypes, json, os, re, time

PROJETS = os.path.join(os.path.expandvars(r"%USERPROFILE%"), "Documents", "Machinimax", "Projets")
FICHIER = "projet.json"
VIGNETTE = "vignette.jpg"
# mods : dossiers des mods actifs au dernier enregistrement (mods.py) ; l'ouverture previent s'il en manque un.
CHAMPS = ("titre", "distribution", "scenes", "plans", "montage_vus", "voix", "mods")


def dossier(nom):
    return os.path.join(PROJETS, nom)


def nom_dossier(titre):
    """Nom de dossier valide pour Windows, d'apres le titre du film."""
    nom = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", (titre or "").strip()).rstrip(". ")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)", nom):
        nom = "_" + nom
    return nom[:80] or "Film"


def existe(nom):
    return os.path.isdir(dossier(nom))


def nom_libre(titre, sauf=None):
    """Titre a donner au film : le titre demande, ou avec _02, _03... si un projet porte deja ce nom (sauf le projet
    `sauf`, celui qu'on renomme). Renvoie (titre, nom du dossier)."""
    base = (titre or "").strip() or "Film"
    pris = {n.lower() for n in os.listdir(PROJETS)} if os.path.isdir(PROJETS) else set()
    pris.discard((sauf or "").lower())
    k, essai = 1, base
    while nom_dossier(essai).lower() in pris:
        k += 1
        essai = f"{base}_{k:02d}"
    return essai, nom_dossier(essai)


def contenu(film):
    return {c: film.get(c) for c in CHAMPS if film.get(c) is not None}


def lister():
    """Projets, le plus recemment enregistre d'abord : [{dossier, titre, modifie, vignette}]."""
    out = []
    if not os.path.isdir(PROJETS):
        return out
    for nom in os.listdir(PROJETS):
        chemin = os.path.join(dossier(nom), FICHIER)
        if not os.path.isfile(chemin):
            continue
        try:
            with open(chemin, encoding="utf-8") as f:
                titre = json.load(f).get("titre") or nom
        except (OSError, ValueError, AttributeError):
            titre = nom
        out.append({"dossier": nom, "titre": titre, "modifie": os.path.getmtime(chemin), "vignette": os.path.isfile(os.path.join(dossier(nom), VIGNETTE))})
    return sorted(out, key=lambda p: -p["modifie"])


def lire(nom):
    with open(os.path.join(dossier(nom), FICHIER), encoding="utf-8") as f:
        return json.load(f)


def enregistrer(nom, film, vignette=None):
    """Ecrit le projet (fichier temporaire puis remplacement : un arret en pleine ecriture ne perd pas l'ancien).
    vignette : image JPEG (octets ou adresse data:), gardee si absente. Film sans scene : pas de vignette (l'accueil montre
    alors l'image Machinimax, comme la tuile Nouveau projet)."""
    os.makedirs(dossier(nom), exist_ok=True)
    chemin = os.path.join(dossier(nom), FICHIER)
    with open(chemin + ".tmp", "w", encoding="utf-8") as f:
        json.dump(contenu(film), f, ensure_ascii=False, indent=1)
    os.replace(chemin + ".tmp", chemin)
    if isinstance(vignette, str) and vignette.startswith("data:image/"):
        vignette = base64.b64decode(vignette.split(",", 1)[1])
    if not film.get("scenes"):
        try:
            os.remove(os.path.join(dossier(nom), VIGNETTE))
        except OSError:
            pass
    elif vignette:
        with open(os.path.join(dossier(nom), VIGNETTE), "wb") as f:
            f.write(vignette)


def vignette(nom):
    chemin = os.path.join(dossier(nom), VIGNETTE)
    return open(chemin, "rb").read() if os.path.isfile(chemin) else None


def renommer(ancien, nouveau):
    """Change le nom du dossier (le titre est change par l'appelant, puis enregistre)."""
    if ancien and existe(ancien) and ancien != nouveau:
        if ancien.lower() == nouveau.lower():
            # Seule la casse change : Windows ne renomme pas directement.
            tmp = ancien + f".renomme{int(time.time())}"
            os.rename(dossier(ancien), dossier(tmp))
            ancien = tmp
        os.rename(dossier(ancien), dossier(nouveau))


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", ctypes.c_void_p), ("wFunc", ctypes.c_uint), ("pFrom", ctypes.c_wchar_p), ("pTo", ctypes.c_wchar_p),
                ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", ctypes.c_int), ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", ctypes.c_wchar_p)]


def corbeille(chemin):
    """Envoie un dossier a la Corbeille de Windows (SHFileOperationW, FO_DELETE + FOF_ALLOWUNDO, sans fenetre) ; aussi
    pour les mods (mods.supprimer)."""
    op = _SHFILEOPSTRUCTW(None, 3, os.path.abspath(chemin) + "\0\0", None, 0x40 | 0x10 | 0x400 | 0x4, 0, None, None)
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if code or op.fAnyOperationsAborted or os.path.exists(chemin):
        raise OSError(f"Corbeille : code {code}")


def supprimer(nom):
    """Envoie le dossier du projet a la Corbeille."""
    if not nom or os.path.dirname(nom) or nom in (".", "..") or not existe(nom):
        raise ValueError(nom)
    corbeille(dossier(nom))


if __name__ == "__main__":
    print(PROJETS)
    for p in lister():
        print(time.strftime("%Y-%m-%d %H:%M", time.localtime(p["modifie"])), p["dossier"], "|", p["titre"], "| vignette" if p["vignette"] else "")
