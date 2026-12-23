"""Fenetre du logiciel : Electron, sinon Edge en mode application (atelier.py et premier_lancement.py)."""
import os, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
EDGE = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]
# Electron (version figee, rangee a cote de Ghidra dans outils\electron) : fenetre de l'atelier, reglages dans electron\main.js.
ELECTRON = os.path.join(os.path.dirname(HERE), "outils", "electron", "electron.exe")


def window(url):
    """Fenetre de l'atelier : Electron (electron/main.js : pas de ralentissement en arriere-plan, carte graphique la plus
    puissante, F12, fenetres liees) ; sans lui, Edge en mode application, avec son propre profil, comme avant."""
    if os.path.exists(ELECTRON) and os.path.exists(os.path.join(HERE, "electron", "main.js")):
        return subprocess.Popen([ELECTRON, os.path.join(HERE, "electron"), f"--url={url}"])
    profile = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "TheMoviesMachinima", "fenetre")
    for exe in EDGE:
        if os.path.exists(exe):
            return subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1700,980", "--no-first-run", "--disable-features=Translate",
                                     # Le jeu (Direct3D) reinitialise la carte graphique : sans ces options, Edge peut couper WebGL
                                     # pour ce site jusqu'a sa fermeture, et la vue 3D ne se redessine plus au retour du jeu.
                                     "--disable-domain-blocking-for-3d-apis", "--disable-gpu-process-crash-limit"])
    import webbrowser
    webbrowser.open(url)
    return None
