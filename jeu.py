"""Ou est le jeu et dans quelle langue il est installe : seul endroit du projet qui le decide.

Dossier du jeu (celui de MoviesSE.exe), dans cet ordre :
  1. la variable d'environnement MACHINIMA_JEU (essais sur une autre installation) ;
  2. le reglage "dossier" de jeu.json, a cote de ce fichier (a ecrire a la main) ;
  3. le dossier choisi dans l'ecran de premier lancement (premier_lancement.py) : jeu.json de %LOCALAPPDATA%\\TheMoviesMachinima,
     garde quand on remplace le logiciel par une nouvelle version ;
  4. le dossier Jeu voisin du projet (..\\Jeu) ;
  5. le dossier inscrit par l'installation du jeu (registre : HKLM\\SOFTWARE\\Lionhead Studios Ltd\\TheMovies, InstallPath).
Le premier dossier complet (examiner : jeu ET extension Stunts & Effects) l'emporte ; sinon le premier qui contient MoviesSE.exe ;
sinon ..\\Jeu. Sans dossier complet, atelier.py ouvre l'ecran de premier lancement.

Textes d'une autre langue que celle du jeu (noms de decors, scenes... dans la langue du logiciel, langues.py) : dossier
Data\\text\\<langue> du jeu, ou d'une autre installation inscrite dans le reglage "textes" de jeu.json
({"EN-UK": "C:\\...\\The Movies Eng"}), qui passe en premier. Une installation francaise a un dossier text\\en-uk, mais
ses textes sont en francais : les vrais noms anglais ne se trouvent que dans une installation anglaise.

Langue : la regle du jeu (MoviesSE.exe FUN_009b4900, appele au demarrage par FUN_00542b20). Le jeu ouvre
data\\language.txt, en lit une ligne de 7 caracteres au plus (fgets 8) et la compare, sans tenir compte de la casse, au
debut de chaque nom de sa table de langues (_strnicmp sur la longueur du nom de la table). Sans fichier ou sans nom
reconnu : la 1re langue de la table, EN-UK (valeur de depart "EN-UK" de la meme fonction). Les textes sont alors lus dans
data\\text\\<langue>\\ (FUN_009b5cd0) ; les voix dans data\\Audio\\<langue>\\. Les noms de la table : chaines de 0xd72140 et
0xd72230 a 0xd722a0, rangees par leurs initialiseurs (0xd0fc7a a 0xd0ffe5).
"""
import json, os, string, time

HERE = os.path.dirname(os.path.abspath(__file__))
REGLAGE = os.path.join(HERE, "jeu.json")
REGLAGE_UTILISATEUR = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "TheMoviesMachinima", "jeu.json")
# Archives que le logiciel lit toujours ; celles de l'extension (Addon_2704_0000 et 0001) sont reconnues a leur debut de nom.
ARCHIVES = ("meshscene0000.pak", "meshscene0001.pak", "misc0000.pak", "tex_all0000.pak", "tex_all0001.pak", "tex_cos_0000.pak", "tex_cos_0001.pak")
LANGUES = ("EN-UK", "DUT-DUT", "SE-SE", "NO-NO", "DK-DK", "FI-FI", "FR-FR", "IT-IT", "ES-ES", "DE-DE", "RU-RU", "PL-PL",
           "CH-TRA", "CH-SI", "JT-JT", "KR-KR")
LANGUE_DEFAUT = "EN-UK"


def _est_jeu(d):
    return bool(d) and os.path.isfile(os.path.join(d, "MoviesSE.exe"))


def _registre():
    try:
        import winreg
        for vue in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Lionhead Studios Ltd\TheMovies", 0, winreg.KEY_READ | vue) as k:
                    return winreg.QueryValueEx(k, "InstallPath")[0]
            except OSError:
                continue
    except ImportError:
        pass
    return None


def _lire(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _reglages():
    return {**_lire(REGLAGE_UTILISATEUR), **_lire(REGLAGE)}


def examiner(d):
    """Ce qui manque a un dossier : {"dossier", "etat", "manque" [noms de fichiers]}. etat : "complet" ; "extension" (le jeu est la,
    pas Stunts & Effects : le logiciel lit des fichiers de ses archives, dont weather.ini) ; "incomplet" (archives absentes) ;
    "installateur" (fichiers d'installation, jeu pas encore installe) ; "absent"."""
    rep = {"dossier": os.path.normpath(d) if d else "", "etat": "absent", "manque": []}
    if not d or not os.path.isdir(d):
        return rep
    try:
        paks = {p.lower() for p in os.listdir(os.path.join(d, "Data", "pak")) if p.lower().endswith(".pak")}
    except OSError:
        paks = set()
    exe = _est_jeu(d)
    if not exe and not paks:
        try:
            noms = [n.lower() for n in os.listdir(d)]
        except OSError:
            noms = []
        if any(n.endswith((".cab", ".iso", ".mdf", ".mds")) or n.startswith("setup") and n.endswith((".exe", ".bin", ".msi")) for n in noms):
            rep["etat"] = "installateur"
        return rep
    manque = [p for p in ARCHIVES if p not in paks]
    textes = os.path.join(d, "Data", "text")
    if not os.path.isdir(textes) or not any(os.path.isfile(os.path.join(textes, l, "stringdatabase.lhts")) for l in os.listdir(textes)):
        manque.append("stringdatabase.lhts")
    addon = [p for p in paks if p.startswith("addon_")]
    if manque:
        rep.update(etat="incomplet", manque=manque)
    elif not addon:
        rep["etat"] = "extension"
    elif not exe or len(addon) < 2:
        rep.update(etat="incomplet", manque=[] if exe else ["MoviesSE.exe"])
        if len(addon) < 2:
            rep["manque"].append("Addon_2704_0000.pak / Addon_2704_0001.pak")
    else:
        rep["etat"] = "complet"
    return rep


def reconnaitre(chemin):
    """Examen du dossier designe par l'utilisateur, ou du jeu juste a cote : il a pu choisir Data, un fichier du jeu, ou le
    dossier au-dessus."""
    d = (chemin or "").strip().strip('"').strip()
    if not d:
        return examiner("")
    d = os.path.abspath(d)
    if os.path.isfile(d):
        d = os.path.dirname(d)
    essais = [d, os.path.dirname(d), os.path.dirname(os.path.dirname(d))]
    try:
        essais += [e.path for e in os.scandir(d) if e.is_dir()][:300]
    except OSError:
        pass
    vus = [examiner(e) for e in essais]
    ordre = ("complet", "extension", "incomplet")
    trouves = [v for v in vus if v["etat"] in ordre]
    if trouves:
        return min(trouves, key=lambda v: ordre.index(v["etat"]))
    return vus[0]


def _inscrits():
    """Dossiers d'installation inscrits dans Windows : cle du jeu, puis programmes desinstallables nommes "The Movies"."""
    out = [_registre()]
    try:
        import winreg
        for vue in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", 0, winreg.KEY_READ | vue) as k:
                    for i in range(winreg.QueryInfoKey(k)[0]):
                        try:
                            with winreg.OpenKey(k, winreg.EnumKey(k, i)) as p:
                                if "the movies" in str(winreg.QueryValueEx(p, "DisplayName")[0]).lower():
                                    out.append(str(winreg.QueryValueEx(p, "InstallLocation")[0]).strip('"'))
                        except OSError:
                            continue
            except OSError:
                continue
    except ImportError:
        pass
    return [d for d in out if d]


def chercher(delai=8):
    """Installations du jeu : celles inscrites dans Windows, puis les disques fixes (un fil par disque, delai en secondes au
    plus, dossiers aux noms probables d'abord). Rend les examens, complets d'abord."""
    import heapq, threading
    fin, trouves = time.time() + delai, {}

    def noter(d):
        v = examiner(d)
        # Un MoviesSE.exe seul, sans aucune archive, n'est pas une installation.
        if v["etat"] in ("complet", "extension", "incomplet") and not set(ARCHIVES) <= set(v["manque"]):
            trouves.setdefault(os.path.normcase(v["dossier"]), v)

    for d in _inscrits():
        noter(d)
    evites = {"windows", "programdata", "$recycle.bin", "system volume information", "recovery", "appdata", "node_modules", ".git", "windows.old", "winsxs"}
    probables = ("movies", "lionhead", "game", "jeu", "program files", "abandonware", "steam")

    def disque(racine):
        # Rang d'un dossier : sa profondeur, moins 2 s'il porte un nom probable (il passe avant et se fouille plus loin).
        file, n = [(0, 0, racine)], 0
        while file and time.time() < fin:
            rang, _, d = heapq.heappop(file)
            try:
                with os.scandir(d) as it:
                    entrees = list(it)
            except OSError:
                continue
            noms = {e.name.lower() for e in entrees}
            if "moviesse.exe" in noms or "data" in noms and os.path.isfile(os.path.join(d, "Data", "pak", ARCHIVES[0])):
                noter(d)
                continue
            for e in entrees:
                nom = e.name.lower()
                try:
                    if nom in evites or not e.is_dir(follow_symlinks=False):
                        continue
                except OSError:
                    continue
                r = rang + (-1 if any(p in nom for p in probables) else 1)
                if r <= 4:
                    n += 1
                    heapq.heappush(file, (max(r, -4), n, e.path))

    try:
        import ctypes
        disques = [l + ":\\" for l in string.ascii_uppercase if ctypes.windll.kernel32.GetDriveTypeW(l + ":\\") == 3]
    except (ImportError, AttributeError):
        disques = []
    fils = [threading.Thread(target=disque, args=(d,), daemon=True) for d in disques]
    for t in fils:
        t.start()
    for t in fils:
        t.join(max(0, fin + 1 - time.time()))
    return sorted(list(trouves.values()), key=lambda v: (v["etat"] != "complet", v["dossier"].lower()))


def trouver_dossier():
    voisin = os.path.join(os.path.dirname(HERE), "Jeu")
    essais = [os.environ.get("MACHINIMA_JEU"), _lire(REGLAGE).get("dossier"), _lire(REGLAGE_UTILISATEUR).get("dossier"), voisin, _registre()]
    # Dossier impose pour un essai : pris tel quel, sans regarder les autres.
    if essais[0]:
        return os.path.normpath(essais[0])
    for bon in (lambda d: examiner(d)["etat"] == "complet", _est_jeu):
        for d in essais:
            if d and bon(d):
                return os.path.normpath(d)
    return voisin


def lire_langue(data):
    """Langue du jeu, comme FUN_009b4900 : 1re ligne de data\\language.txt (7 caracteres au plus), sinon EN-UK."""
    try:
        with open(os.path.join(data, "language.txt"), "rb") as f:
            ligne = f.readline(7)
    except OSError:
        return LANGUE_DEFAUT
    texte = ligne.split(b"\0")[0].decode("latin1")
    for nom in LANGUES:
        if texte[:len(nom)].upper() == nom:
            return nom
    return LANGUE_DEFAUT


def _poser(dossier):
    global DOSSIER, DATA, PAK, EXE, LANGUE, TEXTES, AUDIO
    DOSSIER = dossier
    DATA = os.path.join(DOSSIER, "Data")
    PAK = os.path.join(DATA, "pak")
    EXE = os.path.join(DOSSIER, "MoviesSE.exe")
    LANGUE = lire_langue(DATA)
    TEXTES = os.path.join(DATA, "text", LANGUE)
    AUDIO = os.path.join(DATA, "Audio")


_poser(trouver_dossier())
# Films et decors du joueur : dossier de Documents commun a toutes les installations du meme compte Windows.
DOCUMENTS = os.path.expandvars(r"%USERPROFILE%\Documents\The Movies")
FILMS = os.path.join(DOCUMENTS, "Movies")


def langues_voix():
    """Langue du jeu puis anglais (banques de voix, .lps) : ["FR-FR", "EN-UK"] ou ["EN-UK"]."""
    return [LANGUE] + ([LANGUE_DEFAUT] if LANGUE != LANGUE_DEFAUT else [])


def dossier_textes(langue):
    """Dossier des textes du jeu (stringdatabase.lhts) dans cette langue (EN-UK, FR-FR...) : celui de l'installation
    inscrite pour elle dans le reglage "textes" de jeu.json, sinon celui du jeu ; None s'il n'y en a pas."""
    autre = _reglages().get("textes") or {}
    autres = {k.upper(): v for k, v in autre.items()} if isinstance(autre, dict) else {}
    for dossier in (autres.get(langue.upper()), DOSSIER):
        if not dossier:
            continue
        racine = os.path.join(dossier, "Data", "text")
        try:
            noms = {d.upper(): d for d in os.listdir(racine)}
        except OSError:
            continue
        d = noms.get(langue.upper())
        if d and os.path.isfile(os.path.join(racine, d, "stringdatabase.lhts")):
            return os.path.join(racine, d)
    return None


def ecrire_reglage(dossier):
    """Enregistre le dossier du jeu choisi et l'utilise aussitot (avant l'import des modules qui lisent les archives)."""
    data = _lire(REGLAGE_UTILISATEUR)
    data["dossier"] = dossier
    os.makedirs(os.path.dirname(REGLAGE_UTILISATEUR), exist_ok=True)
    with open(REGLAGE_UTILISATEUR + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(REGLAGE_UTILISATEUR + ".tmp", REGLAGE_UTILISATEUR)
    _poser(dossier)


if __name__ == "__main__":
    print("dossier :", DOSSIER, "(MoviesSE.exe trouve)" if _est_jeu(DOSSIER) else "(MoviesSE.exe ABSENT)")
    print("etat    :", examiner(DOSSIER))
    print("langue  :", LANGUE)
    print("textes  :", TEXTES, "ok" if os.path.isdir(TEXTES) else "ABSENT")
    for code in ("EN-UK", "FR-FR"):
        print("textes " + code + " :", dossier_textes(code))
    print("pak     :", PAK, len([p for p in os.listdir(PAK) if p.lower().endswith(".pak")]) if os.path.isdir(PAK) else "ABSENT")
