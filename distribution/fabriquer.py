"""Fabrique le dossier complet de Machinimax, qui marche sans rien installer d'autre que le jeu.

  python distribution/fabriquer.py [--sortie DOSSIER] [--zip]
  python distribution/fabriquer.py --depot DOSSIER    copie du code pour GitHub (sans outils ni historique ; garde le .git du dossier)

Sortie (par defaut ..\\distribution_machinimax\\Machinimax) :
  Machinimax.exe      lanceur (lanceur.cs)
  logiciel\\           le code, lisible et modifiable : les fichiers suivis par git, moins EXCLUS
  outils\\python       Python de cette machine, reduit : bibliotheque standard + numpy, Pillow, pefile
  outils\\electron     fenetre du logiciel
  outils\\ffmpeg       videos et sons
  outils\\rhubarb      synchro labiale
Le logiciel cherche ses outils dans ..\\outils (fenetre.py, export_video.py, levres.py) : meme disposition que le projet.
"""
import argparse, fnmatch, glob, os, shutil, subprocess, sys, time, zipfile

ICI = os.path.dirname(os.path.abspath(__file__))
PROJET = os.path.dirname(ICI)
OUTILS = os.path.join(os.path.dirname(PROJET), "outils")
# Jamais distribues : outils personnels, images tirees du jeu (refaites chez l'utilisateur, vignettes.py), lanceurs propres a une
# installation, essais et scripts d'etude dont le logiciel ne se sert pas.
EXCLUS = ("hors_distribution/*", "apercus/*", "vignettes_*", ".gitattributes", "essai*", "verif_*", "test_*", "*.cmd",
          "acteurs2.py", "alpha_maquillage.py", "analyse.py", "analyse_placement.py", "apercu_maquillage.py", "camera_champs.py", "couches*.py",
          "epoque.py", "maquillage.py", "noms.py", "options_maquillage.py", "planche_miniatures.py", "variantes.py")
IMAGES = ("interface/*", "docs/images/*")       # seules images permises : dessinees pour le logiciel, captures des pages README
DEPOT = ("README*.md", ".github/*", "docs/images/*")       # pages de GitHub : dans le depot, pas dans l'archive
MOTS = os.path.join(PROJET, "hors_distribution", "mots_interdits.txt")      # noms et chemins propres a l'auteur, un par ligne
# Bibliotheque standard : parties inutiles au logiciel.
LIB_EXCLUS = ("site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "venv", "pydoc_data", "__pycache__")
DLL_EXCLUS = ("_test*", "_tkinter*", "tcl*", "tk8*", "_msi*", "*.ico", "*.cat")
PAQUETS = ("numpy", "numpy.libs", "PIL", "pefile.py", "ordlookup", "numpy-*.dist-info", "pillow-*.dist-info", "pefile-*.dist-info")
MARQUE = "fabrique_par_machinimax.txt"


def fichiers_logiciel(depot=False):
    def git(*a):
        return [f for f in subprocess.run(["git", "-C", PROJET, "ls-files", "-z", *a], capture_output=True, check=True).stdout.decode("utf-8").split("\0") if f]
    nouveaux = git("-o", "--exclude-standard", "--", "*.py", "*.html", "*.js", "*.md", "*.yml", "LICENSE", "docs/images/*", "distribution/*")
    if nouveaux:
        print("  pas encore dans git, pris quand meme :", ", ".join(nouveaux))
    return sorted(f for f in set(git() + nouveaux) if not any(fnmatch.fnmatch(f, m) for m in EXCLUS + (() if depot else DEPOT)) and os.path.isfile(os.path.join(PROJET, f)))


def controler(logiciel):
    """Refuse un fichier du jeu, une image non prevue ou un mot interdit : rien de tel ne doit etre publie."""
    mots = [l.strip().lower() for l in open(MOTS, encoding="utf-8") if l.strip()] if os.path.isfile(MOTS) else []
    fautes = []
    for r, ds, fs in os.walk(logiciel):
        ds[:] = [d for d in ds if d != ".git"]
        for f in fs:
            p = os.path.join(r, f)
            nom, ext = os.path.relpath(p, logiciel).replace(os.sep, "/"), os.path.splitext(f)[1].lower()
            if ext in (".pak", ".msh", ".dds", ".anm", ".cos", ".hd", ".flm", ".lug", ".wav", ".mp3", ".mp4", ".png", ".jpg", ".jpeg", ".ico", ".bak") \
                    and not any(fnmatch.fnmatch(nom, m) for m in IMAGES):
                fautes.append(nom + " : fichier non prevu")
            with open(p, "rb") as h:
                data = h.read()
            textes = data.decode("utf-8", "ignore").lower(), data.decode("utf-16-le", "ignore").lower()
            fautes += [f"{nom} : {m}" for m in mots if any(m in t for t in textes)]
    if fautes:
        raise SystemExit("A NE PAS PUBLIER :\n  " + "\n  ".join(fautes))


def depot(cible):
    """Dossier a envoyer sur GitHub : son contenu est remplace, sauf .git ; .gitattributes garde les fins de ligne."""
    os.makedirs(cible, exist_ok=True)
    if os.listdir(cible) and not os.path.isdir(os.path.join(cible, ".git")):
        raise SystemExit(f"{cible} n'est pas vide et n'a pas de .git : choisis un autre dossier")
    for f in os.listdir(cible):
        if f != ".git":
            c = os.path.join(cible, f)
            shutil.rmtree(c) if os.path.isdir(c) else os.remove(c)
    fichiers = fichiers_logiciel(depot=True)
    for f in fichiers:
        c = os.path.join(cible, f)
        os.makedirs(os.path.dirname(c), exist_ok=True)
        shutil.copy2(os.path.join(PROJET, f), c)
    with open(os.path.join(cible, ".gitattributes"), "w") as h:
        h.write("* -text\n")
    controler(cible)
    print("%s : %d fichiers" % (cible, len(fichiers) + 1))


def copier(source, cible, ignorer=()):
    shutil.copytree(source, cible, ignore=shutil.ignore_patterns(*ignorer), dirs_exist_ok=True)


def python(cible):
    base = sys.base_prefix
    os.makedirs(cible)
    for f in ("python.exe", "pythonw.exe", "python3.dll", "python%d%d.dll" % sys.version_info[:2], "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
        shutil.copy2(os.path.join(base, f), cible)
    copier(os.path.join(base, "DLLs"), os.path.join(cible, "DLLs"), DLL_EXCLUS)
    copier(os.path.join(base, "Lib"), os.path.join(cible, "Lib"), LIB_EXCLUS)
    paquets = os.path.join(cible, "Lib", "site-packages")
    os.makedirs(paquets)
    for motif in PAQUETS:
        trouves = [p for p in glob.glob(os.path.join(base, "Lib", "site-packages", motif)) if not p.endswith(".whl")]
        if not trouves:
            raise SystemExit("paquet introuvable : " + motif)
        for p in trouves:
            c = os.path.join(paquets, os.path.basename(p))
            copier(p, c, ("tests", "__pycache__", "*.lib", "*.pyi")) if os.path.isdir(p) else shutil.copy2(p, c)
    # Chemins figes : ce Python ne lit ni le registre, ni PYTHONPATH, ni un autre Python de l'ordinateur.
    with open(os.path.join(cible, "python%d%d._pth" % sys.version_info[:2]), "w") as f:
        f.write("Lib\nDLLs\nLib\\site-packages\n")


def precompiler(python):
    """Bibliotheques Python deja compilees : le premier lancement gagne plusieurs secondes. Le code du logiciel ne l'est pas, on
    peut donc le modifier."""
    subprocess.run([os.path.join(python, "python.exe"), "-m", "compileall", "-q", "-j", "4", "--invalidation-mode", "unchecked-hash",
                    os.path.join(python, "Lib")], check=False, stdout=subprocess.DEVNULL)


def ffmpeg(cible):
    sys.path.insert(0, PROJET)
    import export_video
    exe = os.path.realpath(export_video.ffmpeg_path())
    os.makedirs(cible)
    shutil.copy2(exe, os.path.join(cible, "ffmpeg.exe"))
    for f in ("LICENSE", "README.txt"):
        shutil.copy2(os.path.join(os.path.dirname(os.path.dirname(exe)), f), cible)


def lanceur(cible):
    csc = sorted(glob.glob(os.path.expandvars(r"%WINDIR%\Microsoft.NET\Framework64\v4*\csc.exe")))[-1]
    subprocess.run([csc, "/nologo", "/target:winexe", "/optimize+", "/codepage:65001", "/win32icon:" + os.path.join(PROJET, "interface", "icone.ico"),
                    "/out:" + cible, os.path.join(ICI, "lanceur.cs")], check=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sortie", default=os.path.join(os.path.dirname(PROJET), "distribution_machinimax", "Machinimax"))
    p.add_argument("--zip", action="store_true")
    p.add_argument("--depot")
    a = p.parse_args()
    if a.depot:
        return depot(os.path.abspath(a.depot))
    sortie, debut = os.path.abspath(a.sortie), time.time()
    if os.path.exists(sortie):
        # N'efface que ce que cet outil a fabrique.
        if not os.path.isfile(os.path.join(sortie, "outils", MARQUE)):
            raise SystemExit(f"{sortie} existe et n'a pas ete fabrique ici : choisis un autre dossier (--sortie)")
        shutil.rmtree(sortie)
    logiciel, outils = os.path.join(sortie, "logiciel"), os.path.join(sortie, "outils")
    os.makedirs(outils)
    with open(os.path.join(outils, MARQUE), "w") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S\n"))
    print("logiciel")
    for f in fichiers_logiciel():
        c = os.path.join(logiciel, f)
        os.makedirs(os.path.dirname(c), exist_ok=True)
        shutil.copy2(os.path.join(PROJET, f), c)
    controler(logiciel)
    for f in ("LICENSE", "THIRD_PARTY.md"):
        shutil.copy2(os.path.join(PROJET, f), sortie)
    shutil.copy2(os.path.join(ICI, "README.txt"), sortie)
    print("outils")
    python(os.path.join(outils, "python"))
    precompiler(os.path.join(outils, "python"))
    copier(os.path.join(OUTILS, "electron"), os.path.join(outils, "electron"))
    ffmpeg(os.path.join(outils, "ffmpeg"))
    rhubarb = "Rhubarb-Lip-Sync-1.14.0-Windows"
    copier(os.path.join(OUTILS, "rhubarb", rhubarb), os.path.join(outils, "rhubarb", rhubarb), ("tests", "extras"))
    lanceur(os.path.join(sortie, "Machinimax.exe"))
    taille = lambda d: sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(d) for f in fs) / 1e6
    for d in [logiciel] + [os.path.join(outils, x) for x in sorted(os.listdir(outils)) if os.path.isdir(os.path.join(outils, x))]:
        print("  %-10s %6.0f Mo" % (os.path.basename(d), taille(d)))
    if a.zip:
        chemin = sortie + ".zip"
        with zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for r, _, fs in os.walk(sortie):
                for f in fs:
                    if f != MARQUE:
                        c = os.path.join(r, f)
                        z.write(c, os.path.relpath(c, os.path.dirname(sortie)))
        print("archive : %.0f Mo" % (os.path.getsize(chemin) / 1e6))
    print("%s (%.0f s)" % (sortie, time.time() - debut))


if __name__ == "__main__":
    main()
