"""Synchro labiale : analyse d'une voix en 3 courbes de bouche (E, O, A), comme le jeu (Data/Audio/LipsSync/*.lps).

Lu dans MoviesSE.exe (FUN_00a2a480 debut, FUN_00a2a8a0 par bloc, FUN_00a2a090, FUN_00a2a180, FUN_00aa3030) :
- blocs de 10 ms (frequence x 0,01, constante 0xE6E1E4), chacun analyse sur 3 fenetres decalees d'un tiers ;
- une fenetre est silencieuse si racine(somme des carres) < 5000 ; le bloc prend la majorite (silence -> 0) ;
- 3 bandes du spectre (table 0xE6E1A8) : 200-1000 Hz x 1, 1000-2000 x 2, 2000-3500 x 4 (racine de la moyenne des carres) ;
  sorties [bande 3, bande 1 x (1/4, 1/3 ou 1/2 selon les bandes 2 et 3 au-dessus de 50), bande 2] -> courbes E, O, A ;
- normalisation 15 / racine(moyenne des carres des blocs non silencieux), bornee a 1.
Regle sur les 196 paires voix / .lps du jeu (le code du jeu ne fixe pas tout : taille de fenetre, echelle du spectre,
lissage des courbes ajustees FUN_00aa41e0) : fenetre 2048 echantillons a 44,1 kHz (46 ms), frequences des bandes x 2
(l'indice de case du jeu, FUN_00aa3120 = (taille / 4) x f / (frequence / 2), les place au double), lissage 50 ms,
echelle par courbe. Correlation avec les courbes du jeu : voir mesurer().
"""
import io, os, subprocess, wave

import langues
import numpy as np

BANDES = [(400, 2000, 1), (2000, 4000, 2), (4000, 7000, 4)]   # 200-1000, 1000-2000, 2000-3500 Hz x 2
FENETRE_S = 2048 / 44100
LISSAGE = 5                                                    # blocs de 10 ms
ECHELLE = (0.36, 0.575, 0.395)                       # E, O, A (reglees sur les .lps du jeu)
TAUX = 44100


def lire(data):
    """Audio quelconque (WAV, MP3, OGG...) -> echantillons mono flottants (echelle 16 bits) a 44,1 kHz, par ffmpeg."""
    import export_video
    exe = export_video.ffmpeg_path()
    if exe:
        run = subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", str(TAUX), "-f", "s16le", "pipe:1"],
                             input=data, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if run.returncode == 0 and run.stdout:
            return np.frombuffer(run.stdout, dtype="<i2").astype(np.float64), TAUX
    w = wave.open(io.BytesIO(data))
    x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64)
    if w.getnchannels() > 1:
        x = x.reshape(-1, w.getnchannels()).mean(1)
    return x, w.getframerate()


def analyse(x, sr):
    """Valeurs brutes des 3 courbes par bloc de 10 ms (E, O, A), avant lissage et echelle."""
    pas, n = max(1, int(sr * 0.01)), int(round(FENETRE_S * sr))
    win = np.hanning(n)
    blocs = [float((x[i:i + pas] ** 2).sum()) for i in range(0, len(x) - pas, pas)]
    garde = [v for v in blocs if v > 5000]
    rms = np.sqrt(sum(garde) / max(1, len(garde) * pas)) if garde else 1.0
    norme = 15 / rms
    cases = lambda f: int(f * (n // 2) / (sr / 2))
    out = []
    for i in range(0, len(x), pas):
        sous = []
        for j in range(3):
            s = x[i + j * (n // 3): i + j * (n // 3) + n]
            if len(s) < n:
                s = np.pad(s, (0, n - len(s)))
            if np.sqrt((s ** 2).sum()) < 5000:
                sous.append(None)
                continue
            X = np.abs(np.fft.rfft(s * win))[: n // 2] / n
            e1, e2, e3 = [np.sqrt((X[cases(lo):max(cases(hi), cases(lo) + 1)] ** 2).mean()) * k for lo, hi, k in BANDES]
            f = 0.25 if e2 > 50 and e3 > 50 else (1 / 3 if e2 > 50 or e3 > 50 else 0.5)
            sous.append([e3, e1 * f, e2])
        voix = [v for v in sous if v is not None]
        out.append([0.0, 0.0, 0.0] if len(voix) * 2 < len(sous) else list(np.mean(voix, axis=0) * norme))
    return np.array(out), pas / sr


def courbes(x, sr):
    """Les 3 courbes du jeu (E, O, A), en segments [t0, t1, v0, v1, pente0, pente1] sur la fraction du son (comme un
    .lps ; segments droits : pentes = v1 - v0), valeurs bornees a [0, 1]."""
    a, dt = analyse(x, sr)
    duree = len(x) / sr
    out = []
    for k in range(3):
        v = np.convolve(a[:, k], np.ones(LISSAGE) / LISSAGE, mode="same") * ECHELLE[k]
        v = np.clip(v, 0, 1)
        t = np.arange(len(v)) * dt / duree
        segs = []
        for j in range(len(v) - 1):
            d = float(v[j + 1] - v[j])
            segs.append([round(float(t[j]), 6), round(float(t[j + 1]), 6), round(float(v[j]), 4), round(float(v[j + 1]), 4), round(d, 4), round(d, 4)])
        out.append(segs)
    return out, duree


def analyser(data, moteur="jeu", texte=None):
    """Fichier audio (octets) -> {"duree": s, "courbes": [E, O, A], "moteur": ...}. moteur : "jeu" (analyse du jeu),
    "rhubarb" (Rhubarb Lip Sync, reconnaissance phonetique, toutes langues) ou "rhubarb_en" (reconnaissance anglaise,
    aidee du texte du dialogue s'il est donne)."""
    x, sr = lire(data)
    transcription = None
    if moteur == "whisperx":
        c, duree, transcription = whisperx(x, sr)
    elif moteur.startswith("rhubarb"):
        c, duree = rhubarb(x, sr, "pocketSphinx" if moteur == "rhubarb_en" else "phonetic", texte)
    else:
        c, duree = courbes(x, sr)
    return {"duree": duree, "courbes": c, "moteur": moteur, **({"texte": transcription} if transcription is not None else {})}


# ----- Rhubarb Lip Sync (outil exterieur, ..\outils\rhubarb) -----
# Rhubarb reconnait les sons de la parole et donne une forme de bouche par intervalle : X repos, A fermee (M, B, P),
# B entrouverte (dents serrees, I, la plupart des consonnes), C ouverte (E, AI), D grande ouverte (A), E arrondie (O),
# F tres arrondie (OU, W), G F/V, H L. La tete du jeu n'a que 3 bouches de synchro (E 27, O 26, A 28) : chaque forme
# devient un melange [E, O, A], au niveau des courbes du jeu (sommets 0,3 a 0,5 dans les .lps). O est divise par 1,5 :
# la lecture le multiplie par 1,5 comme le jeu.
RHUBARB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "outils", "rhubarb",
                       "Rhubarb-Lip-Sync-1.14.0-Windows", "rhubarb.exe")
FORMES = {"X": (0, 0, 0), "A": (0, 0, 0), "B": (0.25, 0, 0.05), "C": (0.25, 0, 0.3), "D": (0.1, 0, 0.6),
          "E": (0, 0.35, 0.15), "F": (0, 0.6, 0), "G": (0.15, 0, 0.05), "H": (0.1, 0, 0.2)}
TRANSITION = 0.06   # s : passage d'une forme a la suivante


def _rhubarb_lancable():
    """(rhubarb.exe, dossier de travail ou None). Rhubarb ne sait pas s'ouvrir d'un chemin avec des accents ("Could not determine path of
    bin directory") ni y lire le son : il est alors copie une fois dans C:\\ProgramData\\Machinimax, et travaille la."""
    import shutil, tempfile
    source = os.path.dirname(RHUBARB)
    if source.isascii() and tempfile.gettempdir().isascii():
        return RHUBARB, None
    racine = os.path.join(os.environ.get("ProgramData") or r"C:\ProgramData", "Machinimax")
    os.makedirs(racine, exist_ok=True)
    if source.isascii():
        return RHUBARB, racine
    cible = os.path.join(racine, os.path.basename(source))
    if not os.path.isfile(os.path.join(cible, "rhubarb.exe")):
        # Copie complete ou rien : sous un nom provisoire, puis renommee.
        essai = tempfile.mkdtemp(dir=racine)
        shutil.copytree(source, essai, dirs_exist_ok=True)
        try:
            os.rename(essai, cible)
        except OSError:
            shutil.rmtree(essai, ignore_errors=True)
    return os.path.join(cible, "rhubarb.exe"), racine


def rhubarb(x, sr, reconnaissance="phonetic", texte=None):
    import json, tempfile
    if not os.path.isfile(RHUBARB):
        raise RuntimeError(langues.t("voix.rhubarb_absent", chemin=RHUBARB))
    duree = len(x) / sr
    exe, travail = _rhubarb_lancable()
    with tempfile.TemporaryDirectory(dir=travail) as d:
        wav_path = os.path.join(d, "voix.wav")
        with wave.open(wav_path, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
            w.writeframes(np.clip(x, -32768, 32767).astype("<i2").tobytes())
        cmd = [exe, "-q", "-f", "json", "-r", reconnaissance, "--extendedShapes", "GHX"]
        if texte:
            tpath = os.path.join(d, "texte.txt")
            open(tpath, "w", encoding="utf-8").write(texte)
            cmd += ["-d", tpath]
        sortie = os.path.join(d, "formes.json")
        run = subprocess.run(cmd + ["-o", sortie, wav_path], capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if run.returncode != 0 or not os.path.isfile(sortie):
            raise RuntimeError((run.stderr or "echec de Rhubarb")[-400:])
        cues = json.load(open(sortie, encoding="utf-8"))["mouthCues"]
    return formes_courbes(cues, duree), duree


def formes_courbes(cues, duree):
    """Formes de bouche [{start, end, value}] -> 3 courbes du jeu (segments sur la fraction du son)."""
    # Chaque forme tenue sur son intervalle, transition lineaire de TRANSITION s vers la suivante.
    points = [[] for _ in range(3)]
    for c in cues:
        v = FORMES.get(c["value"], (0, 0, 0))
        a, b = float(c["start"]), float(c["end"])
        # Fermeture des levres (M, B, P) : au moins 60 ms, centree (l'alignement lettre a lettre de WhisperX les donne
        # sur 20 a 40 ms, que la transition avalait : la bouche ne se fermait jamais).
        if c["value"] == "A" and b - a < 0.06:
            m = (a + b) / 2
            a, b = m - 0.03, m + 0.03
        for k in range(3):
            points[k].append((a, v[k] if k != 1 else v[k] / 1.5))
            points[k].append((max(a, b - min(TRANSITION, 0.4 * (b - a))), v[k] if k != 1 else v[k] / 1.5))
    out = []
    for k in range(3):
        pts = sorted(points[k]) or [(0, 0)]
        segs = []
        for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
            if t1 <= t0:
                continue
            d = v1 - v0
            segs.append([round(t0 / duree, 6), round(t1 / duree, 6), round(v0, 4), round(v1, 4), round(d, 4), round(d, 4)])
        out.append(segs)
    return out


# ----- WhisperX (outil exterieur, facultatif, ..\outils\whisperx : Python a part, modeles Hugging Face) -----
# Whisper transcrit (francais), le modele d'alignement wav2vec2 francais place chaque LETTRE dans le temps. Les lettres
# sont regroupees en sons du francais (graphies) puis en formes de bouche (memes formes que Rhubarb, meme table FORMES) :
# a -> D (grande ouverte) ; e/e accents, ai, ei -> C ; i, y -> B ; o, au, eau -> E (arrondie) ; ou, u -> F (tres
# arrondie) ; oi -> F puis D ; on -> E, an/en -> D, in/ain/un -> C ; m, b, p -> A (fermee) ; f, v -> G ; l -> H ;
# autres consonnes -> B ; e muet final (e, es, ent) : aucune forme ; silence de plus de 0,15 s entre deux mots -> X.
WHISPERX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "outils", "whisperx")
GRAPHIES = [("eau", "E"), ("ain", "C"), ("ein", "C"), ("oin", "FC"), ("ou", "F"), ("oi", "FD"), ("au", "E"), ("ai", "C"),
            ("ei", "C"), ("on", "E"), ("om", "E"), ("an", "D"), ("am", "D"), ("en", "D"), ("em", "D"), ("in", "C"),
            ("im", "C"), ("un", "C"), ("ch", "B"), ("gn", "B"), ("ph", "G"), ("qu", "B")]
LETTRE = {**{c: "D" for c in "aàâ"}, **{c: "C" for c in "eéèêë"}, **{c: "B" for c in "iîïy"}, **{c: "E" for c in "oô"},
          **{c: "F" for c in "uûüù"}, **{c: "A" for c in "mbp"}, **{c: "G" for c in "fv"}, "l": "H"}
VOYELLES = set("aàâeéèêëiîïyoôuûüù")


def mot_formes(lettres):
    """Lettres d'un mot [(c, debut, fin)] -> formes [(debut, fin, forme)] (regles de lecture du francais, simplifiees)."""
    mot = "".join(c for c, _, _ in lettres).lower()
    # e muet final : e, es, ent apres une consonne (sauf mot d'une syllabe : le, de, me...)
    fin = len(mot)
    for muet in ("ent", "es", "e"):
        if mot.endswith(muet) and len(mot) > len(muet) + 1 and mot[-len(muet) - 1] not in VOYELLES and sum(ch in VOYELLES for ch in mot[:-len(muet)]):
            fin = len(mot) - len(muet)
            break
    out, i = [], 0
    while i < fin:
        g = next(((gr, f) for gr, f in GRAPHIES if mot.startswith(gr, i) and i + len(gr) <= fin
                  # nasale seulement si la lettre suivante n'est pas une voyelle (an-ne, bon-ne)
                  and not (gr[-1] in "mn" and i + len(gr) < len(mot) and (mot[i + len(gr)] in VOYELLES or mot[i + len(gr)] in "mn"))), None)
        n, formes = (len(g[0]), g[1]) if g else (1, LETTRE.get(mot[i], "B" if mot[i].isalpha() else ""))
        debut, fin_g = lettres[i][1], lettres[min(i + n, len(lettres)) - 1][2]
        if formes and debut is not None and fin_g is not None:
            pas = (fin_g - debut) / len(formes)
            for k, f in enumerate(formes):
                out.append((debut + k * pas, debut + (k + 1) * pas, f))
        i += n
    return out


def whisperx(x, sr, langue="fr"):
    import json, tempfile
    python = os.path.join(WHISPERX, "env", "Scripts", "python.exe")
    if not os.path.isfile(python):
        raise RuntimeError(langues.t("voix.whisperx_absent", chemin=WHISPERX))
    duree = len(x) / sr
    # WhisperX attend du 16 kHz mono.
    n16 = int(len(x) * 16000 / sr)
    x16 = np.interp(np.linspace(0, len(x) - 1, n16), np.arange(len(x)), x)
    with tempfile.TemporaryDirectory() as d:
        wav_path, sortie = os.path.join(d, "voix.wav"), os.path.join(d, "texte.json")
        with wave.open(wav_path, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes(np.clip(x16, -32768, 32767).astype("<i2").tobytes())
        # Tout reste dans outils\whisperx : modeles (HF_HOME), paquets, et donnees de nltk (decoupage des phrases), que
        # nltk refuse de lire dans un dossier AppData redirige par Windows (application Claude empaquetee).
        env = {**os.environ, "HF_HOME": os.path.join(WHISPERX, "cache", "hf"), "PIP_CACHE_DIR": os.path.join(WHISPERX, "cache", "pip"),
               "NLTK_DATA": os.path.join(WHISPERX, "cache", "nltk_data")}
        run = subprocess.run([python, os.path.join(os.path.dirname(os.path.abspath(__file__)), "whisperx_analyse.py"), wav_path, sortie, langue],
                             capture_output=True, text=True, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if run.returncode != 0 or not os.path.isfile(sortie):
            raise RuntimeError((run.stderr or "echec de WhisperX")[-800:])
        res = json.load(open(sortie, encoding="utf-8"))
    cues, fin_prec = [], 0.0
    for seg in res["segments"]:
        lettres = [(c["c"], c["debut"], c["fin"]) for c in seg["lettres"]]
        mot = []
        for c in lettres + [(" ", None, None)]:
            if c[0].strip() and c[0] not in ",.;:!?'\"-":
                mot.append(c)
                continue
            if mot:
                for a, b, f in mot_formes(mot):
                    if a - fin_prec > 0.15:
                        cues.append({"start": fin_prec, "end": a, "value": "X"})
                    cues.append({"start": a, "end": b, "value": f})
                    fin_prec = b
            mot = []
    cues.append({"start": fin_prec, "end": duree, "value": "X"})
    return formes_courbes(cues, duree), duree, res.get("texte", "")


def mesurer():
    """Correlation et rapport des moyennes avec les .lps du jeu (voix de meme duree que leur .lps)."""
    import ambiance
    from levres_jeu import courbe_valeurs
    cs, rs = [[], [], []], [[], [], []]
    for nom in ambiance.liste_levres():
        if nom.startswith("MUMBLE"):
            continue
        found = ambiance.declencheur(nom)
        if not found:
            continue
        x, sr = lire(ambiance.wav(found[0], found[1][0]))
        lps = ambiance.levres(nom)
        r = lps["duree_lps"] / (len(x) / sr)
        if not (0.9 < r < 1.1 or 1.9 < r < 2.1):
            continue
        c, duree = courbes(x, sr)
        t = np.linspace(0, 1, max(2, int(duree * 100)))
        for k in range(3):
            nous, jeu = courbe_valeurs(c[k], t), courbe_valeurs(lps["courbes"][k], t + 0.007)
            if nous.std() > 0 and jeu.std() > 0:
                cs[k].append(np.corrcoef(nous, jeu)[0, 1]); rs[k].append(nous.mean() / max(1e-9, jeu.mean()))
    return {"paires": len(cs[0]), "correlation": [round(float(np.mean(c)), 3) for c in cs], "rapport_moyennes": [round(float(np.median(r)), 2) for r in rs]}
