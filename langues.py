"""Langue du logiciel (demande de l'utilisateur, 2026-12-10) : anglais par defaut, francais, et d'autres plus tard.

Un fichier par langue dans le dossier langues\\ : <code>.json, un objet {cle: texte}. Cles reservees : "_decimal" (separateur decimal), "_nom" (nom de la
langue dans sa langue, pour le menu) et "_jeu" (dossier des textes du jeu a lire pour les noms de scenes, decors, costumes :
"EN-UK", "FR-FR"...). Les parties variables s'ecrivent entre accolades : "{n} actor(s)".
Ajouter une langue : copier en.json sous le nouveau code (de.json...), traduire les textes ; le menu Langue la propose
aussitot. python langues.py <code> liste les cles qui manquent dans une langue (et celles en trop).
Repli : texte de la langue choisie, sinon anglais, sinon la cle elle-meme.

Pages : le serveur sert /langue.js (script()), charge en premier par chaque page ; il donne trad(cle, valeurs) et traduit au
chargement les elements marques data-t (texte), data-t-title (bulle d'aide), data-t-ph (texte d'exemple d'un champ).
Choix : reglages.json de %LOCALAPPDATA%\\TheMoviesMachinima (meme dossier que les preregalges d'etalonnage).
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DOSSIER = os.path.join(HERE, "langues")
DEFAUT = "en"
REGLAGES = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "TheMoviesMachinima", "reglages.json")
# Fichiers lus une fois ; langue choisie et textes completes gardes en memoire (t est appele des dizaines de milliers de
# fois par le catalogue de l'atelier : relire le reglage a chaque fois le rendait tres lent).
_CACHE = {}
_TEXTES = {}
_CHOISIE = []


def _lire(code):
    if code not in _CACHE:
        try:
            with open(os.path.join(DOSSIER, code + ".json"), encoding="utf-8") as f:
                data = json.load(f)
            _CACHE[code] = data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            _CACHE[code] = {}
    return _CACHE[code]


def disponibles():
    """[(code, nom)] des fichiers de langue, anglais d'abord."""
    try:
        codes = sorted(f[:-5] for f in os.listdir(DOSSIER) if f.endswith(".json"))
    except OSError:
        codes = []
    codes.sort(key=lambda c: (c != DEFAUT, c))
    return [(c, _lire(c).get("_nom", c)) for c in codes]


def _reglages():
    try:
        with open(REGLAGES, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def choisie():
    """Code de la langue choisie (anglais par defaut, ou si son fichier a disparu)."""
    if not _CHOISIE:
        code = _reglages().get("langue", DEFAUT)
        _CHOISIE.append(code if code in dict(disponibles()) else DEFAUT)
    return _CHOISIE[0]


def choisir(code):
    """Enregistre la langue choisie ; False si elle n'existe pas."""
    if code not in dict(disponibles()):
        return False
    data = _reglages()
    data["langue"] = code
    os.makedirs(os.path.dirname(REGLAGES), exist_ok=True)
    with open(REGLAGES + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(REGLAGES + ".tmp", REGLAGES)
    _CHOISIE[:] = [code]
    return True


def textes(code=None):
    """Tous les textes d'une langue, completes par l'anglais."""
    code = code or choisie()
    if code not in _TEXTES:
        out = dict(_lire(DEFAUT))
        out.update(_lire(code))
        _TEXTES[code] = out
    return _TEXTES[code]


def code_jeu(code=None):
    """Dossier des textes du jeu pour cette langue (EN-UK, FR-FR...)."""
    return textes(code).get("_jeu", "EN-UK")


def t(cle, **valeurs):
    """Texte d'une cle dans la langue choisie ; {nom} remplace par valeurs[nom]."""
    texte = textes().get(cle, cle)
    for k, v in valeurs.items():
        texte = texte.replace("{" + k + "}", str(v))
    return texte


def script():
    """Script /langue.js des pages : textes de la langue choisie, trad(), traduction des elements marques."""
    data = {"code": choisie(), "langues": [{"code": c, "nom": n} for c, n in disponibles()], "textes": textes()}
    return ("window.LANGUE = " + json.dumps(data, ensure_ascii=False) + ";\n" + r"""
window.trad = (cle, valeurs) => {
  let s = LANGUE.textes[cle];
  if (s === undefined) return cle;
  if (valeurs) s = s.replace(/\{(\w+)\}/g, (m, k) => valeurs[k] === undefined ? m : valeurs[k]);
  // {touche:W} : lettre ecrite sur la touche de cette place (nom QWERTY de e.code) sur le clavier branche.
  return s.replace(/\{touche:([A-Z])\}/g, (m, k) => nomTouche(k));
};
// Clavier (2026-12-22). Se deplacer dans la vue : par la PLACE des touches (e.code), donc ZQSD en AZERTY et WASD en QWERTY.
// Les raccourcis nommes par une lettre (M : aimant, Ctrl+Z...) : par la LETTRE, lettreTouche(e). Une ecriture sans lettres
// latines (cyrillique...) revient a la place de la touche.
window.lettreTouche = e => {
  const k = (e.key || "").toLowerCase();
  if (/^[a-z]$/.test(k)) return k;
  return /^\p{L}$/u.test(k) && /^Key[A-Z]$/.test(e.code) ? e.code[3].toLowerCase() : "";
};
// Lettres affichees : celles du clavier branche (navigator.keyboard) ; en attendant ou a defaut, d'apres la langue.
let clavierLu = null;
const AZERTY = { W: "Z", A: "Q", Q: "A", Z: "W" };
window.nomTouche = k => clavierLu ? clavierLu[k] || k : LANGUE.code === "fr" ? AZERTY[k] || k : k;
async function lireClavier() {
  try {
    const carte = await navigator.keyboard.getLayoutMap(), lu = {};
    for (const k of "WASDEQ") { const l = (carte.get("Key" + k) || "").toUpperCase(); if (l) lu[k] = l; }
    if (Object.keys(lu).length) noterClavier(lu);
  } catch (e) {}
}
function noterClavier(lu) {
  if (JSON.stringify(lu) === JSON.stringify(clavierLu)) return;
  clavierLu = lu;
  document.querySelectorAll("[data-t]").forEach(e => { if ((LANGUE.textes[e.dataset.t] || "").includes("{touche:")) e.textContent = trad(e.dataset.t); });
}
// Le navigateur ne donne pas toujours la disposition : la premiere touche tapee la montre aussi.
addEventListener("keydown", e => {
  const k = /^Key([WASDEQ])$/.exec(e.code), l = (e.key || "").toUpperCase();
  if (!k || !/^[A-Z]$/.test(l) || nomTouche(k[1]) === l) return;
  noterClavier(l === AZERTY[k[1]] ? { ...AZERTY } : l === k[1] ? { W: "W", A: "A", Q: "Q" } : { ...clavierLu, [k[1]]: l });
}, true);
document.addEventListener("DOMContentLoaded", lireClavier);
addEventListener("focus", lireClavier);  // Disposition changee dans Windows pendant que le logiciel tourne.
// Nombre a virgule dans la langue choisie (cle "_decimal" : "." en anglais, "," en francais) ; d chiffres apres la virgule,
// ou tels quels si d est omis.
window.nombre = (x, d) => (d === undefined ? String(x) : Number(x).toFixed(d)).replace(".", LANGUE.textes._decimal || ".");
// Elements marques : data-t (texte), data-t-title (bulle d'aide), data-t-ph (texte d'exemple d'un champ). Chaque page
// l'appelle en tete de son script (le HTML est alors lu) : son script peut ensuite changer ces textes (bouton Lecture /
// Pause...). Un element deja traduit ne l'est plus (data-t-fait) : le passage de DOMContentLoaded, filet pour une page
// qui ne l'appelle pas, n'ecrase rien ; un element ajoute plus tard se traduit par traduirePage(sonConteneur).
window.traduirePage = (racine = document) => {
  racine.querySelectorAll("[data-t], [data-t-title], [data-t-ph]").forEach(e => {
    if (e.dataset.tFait) return;
    e.dataset.tFait = "1";
    if (e.dataset.t) e.textContent = trad(e.dataset.t);
    if (e.dataset.tTitle) e.title = trad(e.dataset.tTitle);
    if (e.dataset.tPh) e.placeholder = trad(e.dataset.tPh);
  });
};
document.documentElement.lang = LANGUE.code;
document.addEventListener("DOMContentLoaded", () => traduirePage());
// Langue changee dans une autre fenetre (atelier, banc, StarMaker) : cette page se recharge dans la nouvelle langue.
addEventListener("storage", e => { if (e.key === "langueMachinima" && e.newValue && e.newValue.split(":")[0] !== LANGUE.code) location.reload(); });
""").encode("utf-8")


def verifier(code):
    """Cles de en.json absentes de la langue (a traduire) et cles en trop."""
    ref, autre = _lire(DEFAUT), _lire(code)
    return sorted(k for k in ref if k not in autre), sorted(k for k in autre if k not in ref)


if __name__ == "__main__":
    for code in sys.argv[1:] or [c for c, _ in disponibles() if c != DEFAUT]:
        manque, trop = verifier(code)
        print(f"{code} : {len(manque)} texte(s) a traduire, {len(trop)} cle(s) inconnue(s)")
        for k in manque:
            print("  manque :", k, "=", _lire(DEFAUT)[k])
        for k in trop:
            print("  en trop :", k)
