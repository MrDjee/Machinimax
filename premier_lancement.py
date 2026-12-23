"""Ecran de premier lancement (2026-12-22) : le logiciel lit les fichiers de The Movies et de son extension Stunts & Effects ;
s'il ne les trouve pas, cet ecran demande ou ils sont, les verifie (jeu.examiner) et dit ce qui manque.

atelier.py appelle preparer() avant d'importer les modules qui lisent les archives du jeu. Un petit serveur sert la page
premier_lancement.html dans la fenetre du logiciel, a l'adresse /atelier ; le dossier choisi (jeu.ecrire_reglage), il s'arrete et
l'atelier reprend la meme fenetre et le meme port : la page se recharge quand le vrai serveur repond.
Rien que la bibliotheque standard : ni numpy ni PIL ici.
"""
import json, os, sys, threading, time, traceback, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import fenetre, jeu, journal, langues

HERE = os.path.dirname(os.path.abspath(__file__))
_navigateur = None


def message_erreur(genre, valeur, trace):
    """Erreur au demarrage : sous pythonw elle serait invisible (rien ne s'ouvre). Notee dans le journal et montree."""
    texte = "".join(traceback.format_exception(genre, valeur, trace))
    journal.ecrire("demarrage impossible\n" + texte)
    if sys.stderr:
        sys.stderr.write(texte)
    if _navigateur is not None:
        try:
            _navigateur.terminate()
        except OSError:
            pass
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, langues.t("premier.erreur", erreur=f"{genre.__name__} : {valeur}", journal=journal.FICHIER), "Machinimax", 0x10 | 0x10000)


def choisir_dossier(titre, depart=""):
    """Fenetre de Windows pour designer un dossier (IFileOpenDialog, par ctypes) ; None si annulee. A appeler dans un fil a elle."""
    import ctypes
    from ctypes import wintypes
    ole, u32 = ctypes.OleDLL("ole32"), ctypes.windll.user32
    P = ctypes.c_void_p

    def guid(t):
        b = (ctypes.c_byte * 16)()
        ole.CLSIDFromString(ctypes.c_wchar_p(t), b)
        return b

    def methode(objet, rang, *types):
        table = ctypes.cast(ctypes.cast(objet, ctypes.POINTER(P))[0], ctypes.POINTER(P))
        return lambda *a: ctypes.WINFUNCTYPE(ctypes.c_long, P, *types)(table[rang])(objet, *a)

    ole.CoInitializeEx(None, 2)
    try:
        boite = P()
        ole.CoCreateInstance(guid("{DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7}"), None, 1, guid("{D57C7288-D4AD-4768-BE02-9D969532D960}"), ctypes.byref(boite))
        try:
            options = wintypes.DWORD()
            methode(boite, 10, P)(ctypes.byref(options))
            methode(boite, 9, wintypes.DWORD)(options.value | 0x20 | 0x40)      # Dossiers seulement, du systeme de fichiers.
            methode(boite, 17, wintypes.LPCWSTR)(titre)
            if depart and os.path.isdir(depart):
                element = P()
                if ctypes.windll.shell32.SHCreateItemFromParsingName(ctypes.c_wchar_p(depart), None, guid("{43826D1E-E718-42EE-BC55-A1E261C37BFE}"), ctypes.byref(element)) == 0:
                    methode(boite, 12, P)(element)
                    methode(element, 2)()
            u32.GetForegroundWindow.restype = wintypes.HWND
            if methode(boite, 3, wintypes.HWND)(u32.GetForegroundWindow()) != 0:
                return None
            element = P()
            if methode(boite, 20, P)(ctypes.byref(element)) != 0:
                return None
            nom = ctypes.c_wchar_p()
            adresse = P()
            try:
                if methode(element, 5, wintypes.DWORD, P)(0x80058000, ctypes.byref(adresse)) != 0:
                    return None
                nom = ctypes.cast(adresse, ctypes.c_wchar_p).value
                ctypes.windll.ole32.CoTaskMemFree(adresse)
                return nom
            finally:
                methode(element, 2)()
        finally:
            methode(boite, 2)()
    finally:
        ctypes.windll.ole32.CoUninitialize()


class _Ecran:
    def __init__(self):
        self.pret = threading.Event()
        self.vu = time.time()
        self.fermeture = None
        self.boite = threading.Lock()
        ecran = self

        class Demande(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def repondre(self, corps, genre="application/json; charset=utf-8", etat=200):
                if not isinstance(corps, bytes):
                    corps = json.dumps(corps, ensure_ascii=False).encode()
                self.send_response(etat)
                self.send_header("Content-Type", genre)
                self.send_header("Content-Length", str(len(corps)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(corps)

            def do_GET(self):
                ecran.vu = time.time()
                url = urllib.parse.urlparse(self.path)
                if url.path in ("/", "/atelier"):
                    with open(os.path.join(HERE, "premier_lancement.html"), "rb") as f:
                        self.repondre(f.read(), "text/html; charset=utf-8")
                elif url.path == "/langue.js":
                    self.repondre(langues.script(), "text/javascript; charset=utf-8")
                elif url.path == "/interface":
                    nom = os.path.basename(urllib.parse.parse_qs(url.query).get("nom", [""])[0])
                    chemin = os.path.join(HERE, "interface", nom)
                    if nom.endswith(".png") and os.path.isfile(chemin):
                        with open(chemin, "rb") as f:
                            self.repondre(f.read(), "image/png")
                    else:
                        self.repondre(b"", etat=404)
                elif url.path == "/premier/etat":
                    self.repondre({"depart": jeu.examiner(jeu.DOSSIER)})
                else:
                    self.repondre(b"", etat=404)

            def do_POST(self):
                ecran.vu = time.time()
                # La page du logiciel seulement (pas un site ouvert dans un navigateur).
                origine = self.headers.get("Origin")
                if origine and origine != f"http://{self.headers.get('Host')}":
                    return self.repondre(b"", etat=403)
                try:
                    corps = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                except ValueError:
                    corps = {}
                chemin = urllib.parse.urlparse(self.path).path
                if chemin == "/premier/examiner":
                    self.repondre(jeu.reconnaitre(str(corps.get("dossier") or "")))
                elif chemin == "/premier/chercher":
                    self.repondre(jeu.chercher())
                elif chemin == "/premier/parcourir":
                    if not ecran.boite.acquire(blocking=False):
                        return self.repondre({"annule": True})
                    try:
                        d = choisir_dossier(langues.t("premier.boite"), str(corps.get("depart") or ""))
                    finally:
                        ecran.boite.release()
                    self.repondre(jeu.reconnaitre(d) if d else {"annule": True})
                elif chemin == "/premier/choisir":
                    v = jeu.examiner(str(corps.get("dossier") or ""))
                    if v["etat"] == "complet":
                        try:
                            jeu.ecrire_reglage(v["dossier"])
                        except OSError as e:
                            return self.repondre({"erreur": str(e)})
                        self.repondre(v)
                        ecran.pret.set()
                    else:
                        self.repondre(v)
                elif chemin == "/app/langue":
                    self.repondre({"ok": langues.choisir(str(corps.get("code") or ""))})
                elif chemin == "/premier/fin":
                    ecran.fermeture = time.time()
                    self.repondre({})
                else:
                    self.repondre(b"", etat=404)

        self.serveur = ThreadingHTTPServer(("127.0.0.1", 0), Demande)
        self.port = self.serveur.server_address[1]
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()


def attendre(ecran, navigateur):
    """Jusqu'au choix d'un dossier complet ; fenetre fermee : le programme s'arrete."""
    electron = navigateur is not None and os.path.basename(navigateur.args[0]).lower() == "electron.exe"
    while not ecran.pret.wait(0.5):
        if electron and navigateur.poll() is not None:
            os._exit(0)
        if not electron and ecran.fermeture and time.time() - ecran.fermeture > 10 and ecran.vu < ecran.fermeture + 0.5:
            os._exit(0)
    time.sleep(0.3)
    ecran.serveur.shutdown()
    ecran.serveur.server_close()


def preparer(essai=False):
    """Avant l'atelier : (fenetre deja ouverte ou None, son port ou 0)."""
    global _navigateur
    if essai:
        return None, 0
    sys.excepthook = message_erreur
    if jeu.examiner(jeu.DOSSIER)["etat"] == "complet":
        return None, 0
    ecran = _Ecran()
    _navigateur = fenetre.window(f"http://127.0.0.1:{ecran.port}/atelier")
    attendre(ecran, _navigateur)
    return _navigateur, ecran.port
