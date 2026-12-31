"""Sons d'ambiance des decors, lus dans les banques du jeu (Data/Audio/Atmosphere/set_<decor>.lug).

Format Lionhead "LiOnHeAd" : suite de segments (nom sur 32 octets, taille sur 4, donnees). LHAudioWaveData = les fichiers
WAV mis bout a bout ; LHAudioBankSampleTable = nombre de sons (u16) puis une fiche de 0x28c octets par son.
Champs de la fiche, d'apres FUN_00bd2750 (ecriture de la table) et FUN_00c00660 (fiche -> "driver" de lecture) :
  0x104 numero du son, 0x10c taille du WAV, 0x110 position dans LHAudioWaveData,
  0x240 nombre de lectures (1 par defaut ; 9999 = boucle permanente),
  0x244 drapeaux : 0x20 = volume donne, 0x1000 = volume tire entre deux bornes, 0x1 = hauteur donnee,
        0x80 / 0x100 = distances mini / maxi donnees (sons places dans le decor),
  0x25c / 0x25e volume mini / maxi (0..127, 127 si rien n'est donne ; bornes remises dans l'ordre),
  0x260 hauteur (100 par defaut), 0x268 / 0x26c distances (flottants), 0x27c ecart moyen d'un son ponctuel en images de
        0,1 s (1 pour les boucles) : probabilite par image floor(65535 / ecart) / 65535 (FUN_00c1f360, mesure au debogueur).
Le volume 0..127 est pris lineaire (gain = volume / 127).
"""
import functools, io, os, struct, wave

import numpy as np

import creer, jeu

HERE = os.path.dirname(os.path.abspath(__file__))
ATMOS = os.path.join(jeu.AUDIO, "Atmosphere")
FICHE = 0x28C
TAUX = 44100


def _segments(f):
    """Segments d'une banque ouverte : {nom: (position, taille)}, en sautant les donnees (soundbank_01 fait 291 Mo)."""
    f.seek(0)
    if f.read(8) != b"LiOnHeAd":
        raise ValueError("pas une banque Lionhead")
    out, p = {}, 8
    while True:
        tete = f.read(36)
        if len(tete) < 36:
            return out
        taille = struct.unpack_from("<I", tete, 32)[0]
        out[tete[:32].split(b"\0")[0].decode("latin1")] = (p + 36, taille)
        p += 36 + taille
        f.seek(p)


def banque_decor(decor):
    """Nom de la banque d'un decor : celui de son MODELE, pas celui du decor (MoviesSE.exe 0x975137 : FUN_0097e350 rend le nom
    du 1er modele, FUN_009b24a0 ouvre <nom>.lug ; LU 2026-12-30). 5 decors ont un modele d'un autre nom : set_bankww ->
    set_wwbank, set_livingroom_modern -> set_livingroom, set_livingroom -> set_livingroom_1930s..."""
    fiche_decor = creer.CATALOGUE["decors"].get(decor.lower())
    return fiche_decor["mesh"].lower().removesuffix(".msh") if fiche_decor else decor


def chemin_banque(nom):
    """Banque d'un decor (Atmosphere/set_<decor>.lug), de bruitages (Audio/<nom>.lug) ou de voix d'une langue
    (Audio/FR-FR/<nom>.lug : "FR-FR/Speech_LIPSYNC")."""
    langue, _, nom = nom.replace("\\", "/").rpartition("/")
    nom = os.path.basename(nom)
    if langue.upper() in jeu.LANGUES:
        return os.path.join(os.path.dirname(ATMOS), langue, nom + ".lug")
    if nom.lower().startswith("set_"):
        nom = banque_decor(nom)
    dossier = ATMOS if nom.startswith(("set_", "fac_")) else os.path.dirname(ATMOS)
    return os.path.join(dossier, nom + ".lug")


def _fiches(table, vagues):
    n = struct.unpack_from("<H", table, 0)[0]
    sons = []
    for k in range(n):
        f = 4 + k * FICHE
        u32 = lambda d: struct.unpack_from("<I", table, f + d)[0]
        u16 = lambda d: struct.unpack_from("<H", table, f + d)[0]
        flt = lambda d: struct.unpack_from("<f", table, f + d)[0]
        chemin_wav = table[f:f + 256].split(b"\0")[0].decode("latin1")
        taille, position, drapeaux = u32(0x10C), u32(0x110), u32(0x244)
        # Volume (FUN_00c00660) : 0x20 et 0x1000 -> [0x25c, 0x25e] ; 0x20 seul -> 0x25c ; 0x1000 seul -> 0x25e ; sinon 127.
        if drapeaux & 0x20 and drapeaux & 0x1000:
            vmin, vmax = u16(0x25C), u16(0x25E)
        elif drapeaux & 0x20:
            vmin = vmax = u16(0x25C)
        elif drapeaux & 0x1000:
            vmin = vmax = u16(0x25E)
        else:
            vmin = vmax = 127
        vmin, vmax = min(vmin, vmax), max(vmin, vmax)
        lectures = u32(0x240) or 1
        canaux, frequence, octets_s = u16(0x126), u32(0x128), u32(0x12C)
        sons.append({
            "i": k, "numero": u32(0x104), "nom": chemin_wav.split("\\")[-1], "position": vagues + position, "taille": taille,
            "duree": round((taille - 44) / max(1, octets_s), 4), "boucle": lectures >= 9999, "lectures": lectures,
            "volume_min": vmin / 127, "volume_max": vmax / 127,
            "hauteur": (u16(0x260) if drapeaux & 1 else 100) / 100,
            "poids": max(1, u32(0x27C)), "canaux": canaux, "frequence": frequence,
            "place": bool(drapeaux & 0x180), "distance": [flt(0x268) if drapeaux & 0x80 else 0, flt(0x26C) if drapeaux & 0x100 else 0],
        })
    return sons


def _declencheurs(data):
    """Segment LHAudioBankCriteiaInfo : declencheurs texte -> numeros de son (champ 0x104 des fiches)."""
    if len(data) < 4:
        return {}
    n, p, out = struct.unpack_from("<I", data, 0)[0], 4, {}
    for _ in range(n):
        L = struct.unpack_from("<I", data, p)[0]; p += 4
        nom = data[p:p + L].decode("latin1"); p += L
        k = struct.unpack_from("<I", data, p)[0]; p += 4
        out[nom] = list(struct.unpack_from("<%dI" % k, data, p)); p += 4 * k
    return out


@functools.lru_cache(maxsize=64)
def _banque(nom):
    """(chemin, sons, declencheurs) d'une banque ; seules la table et les declencheurs sont lus (les sons a la demande)."""
    chemin = chemin_banque(nom)
    if not os.path.isfile(chemin):
        return None, [], {}
    with open(chemin, "rb") as f:
        seg = _segments(f)
        if "LHAudioBankSampleTable" not in seg or "LHAudioWaveData" not in seg:
            return chemin, [], {}
        o, t = seg["LHAudioBankSampleTable"]
        f.seek(o); table = f.read(t)
        decl = {}
        if "LHAudioBankCriteiaInfo" in seg:
            o2, t2 = seg["LHAudioBankCriteiaInfo"]
            f.seek(o2); decl = _declencheurs(f.read(t2))
    return chemin, _fiches(table, seg["LHAudioWaveData"][0]), decl


# Banques de bruitages chargees par le jeu (FUN_009b2b50 : tous les .lug de Data\Audio sauf set_ et fac_). Un nom present
# dans plusieurs banques : la premiere de cette liste l'emporte (ordre non lu dans le code).
BRUITAGES = ("soundbank_01", "MM_soundbank_02", "add_on_soundbank_john", "world")
# Voix synchronisees (marmonnements, chansons, ceremonie des prix) : banques de la langue du jeu (jeu.LANGUE, lue comme le
# jeu dans language.txt), puis anglais.
VOIX = tuple(l + "/" + b for l in jeu.langues_voix() for b in ("Speech_LIPSYNC", "Speech_LIPSYNC_addon"))


@functools.lru_cache(maxsize=4096)
def declencheur(nom):
    """Sons possibles d'un declencheur texte (FOOTSTEP, PUNCH_FACE_01, GUN_7...) : (banque, [indices]) ou None."""
    for b in BRUITAGES + VOIX:
        chemin, sons, decl = _banque(b)
        if nom in decl:
            par_numero = {s["numero"]: s["i"] for s in sons}
            choix = [par_numero[n] for n in decl[nom] if n in par_numero]
            if choix:
                return b, choix
    return None


def fiche(banque_, i):
    s = _banque(banque_)[1][int(i)]
    return {k: v for k, v in s.items() if k not in ("position", "taille")}


def banque(decor):
    """Sons d'ambiance d'un decor (liste vide : le jeu n'en a pas pour ce decor)."""
    if not os.path.basename(decor).startswith(("set_", "fac_")):
        return []
    return [{k: v for k, v in s.items() if k not in ("position", "taille")} for s in _banque(decor)[1]]


# Sons des mods (mods.py, gestes "sons") : "mod:<fichier>:<empreinte>" -> chemin ; ils se lisent comme une banque d'un seul son.
_SONS_MODS = {}


def inscrire_fichier(chemin):
    """(nom de banque, duree) d'un WAV d'un mod ; l'empreinte change avec le fichier (caches de la page et du mixage)."""
    import hashlib
    st = os.stat(chemin)
    nom = "mod:%s:%s" % (os.path.basename(chemin).lower(), hashlib.md5(("%s|%d|%d" % (chemin, st.st_size, st.st_mtime_ns)).encode()).hexdigest()[:8])
    with wave.open(chemin) as w:
        duree = w.getnframes() / w.getframerate()
    _SONS_MODS[nom] = chemin
    return nom, round(duree, 4)


def wav_brut(nom, i):
    """Fichier WAV d'un son d'une banque (decor, bruitages, voix), tel qu'il est range dans le jeu."""
    if nom.startswith("mod:"):
        with open(_SONS_MODS[nom], "rb") as f:
            return f.read()
    chemin, sons, _ = _banque(nom)
    s = sons[int(i)]
    with open(chemin, "rb") as f:
        f.seek(s["position"])
        return f.read(s["taille"])


@functools.lru_cache(maxsize=64)
def wav(nom, i):
    """WAV en PCM : les voix de la ceremonie (Speech_LIPSYNC) sont des WAV MPEG (format 80), decodees par ffmpeg pour le
    navigateur et le mixage."""
    data = wav_brut(nom, i)
    if len(data) > 22 and struct.unpack_from("<H", data, 20)[0] == 1:
        return data
    import export_video, subprocess
    exe = export_video.ffmpeg_path()
    if not exe:
        return data
    run = subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-f", "wav", "-acodec", "pcm_s16le", "pipe:1"],
                         input=data, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return run.stdout if run.returncode == 0 and run.stdout[:4] == b"RIFF" else data


LEVRES = os.path.join(os.path.dirname(ATMOS), "LipsSync")


def levres(nom):
    """Synchro labiale du jeu (Data/Audio/LipsSync/<nom>.lps, FUN_00a29bd0 / FUN_00a29a00) : en-tete de 9 mots (taille,
    0, duree en ms - non utilisee a la lecture -, deux facteurs, compteur, 3 pointeurs), puis 3 courbes {u32, nombre de
    segments, curseur, pointeur} + segments de 6 flottants [t0, t1, v0, v1, pente0, pente1] (Hermite, FUN_00aa1770, t
    = fraction du son joue). Courbe 0 -> expression 27 (E), 1 -> 26 (O, x 1,5), 2 -> 28 (A) (table 0xE69240, FUN_00a321d0)."""
    chemin = os.path.join(LEVRES, os.path.basename(nom) + ".lps")
    if not os.path.isfile(chemin):
        return None
    d = open(chemin, "rb").read()
    p, courbes = 0x24, []
    for _ in range(3):
        _, n, _, _ = struct.unpack_from("<4I", d, p)
        p += 16
        courbes.append([[round(v, 6) for v in struct.unpack_from("<6f", d, p + 24 * j)] for j in range(n)])
        p += 24 * n
    return {"nom": os.path.basename(nom), "duree_lps": struct.unpack_from("<f", d, 8)[0] / 1000, "courbes": courbes,
            "son": declencheur(os.path.basename(nom))}


def liste_levres():
    return sorted(f[:-4] for f in os.listdir(LEVRES) if f.lower().endswith(".lps")) if os.path.isdir(LEVRES) else []


@functools.lru_cache(maxsize=256)
def _echantillons(decor, i):
    """Son en flottants stereo (n, 2) a sa frequence d'origine."""
    with wave.open(io.BytesIO(wav(decor, i))) as w:
        canaux, largeur, freq = w.getnchannels(), w.getsampwidth(), w.getframerate()
        brut = w.readframes(w.getnframes())
    if largeur == 2:
        x = np.frombuffer(brut, dtype="<i2").astype(np.float32) / 32768
    elif largeur == 1:
        x = (np.frombuffer(brut, dtype=np.uint8).astype(np.float32) - 128) / 128
    else:
        raise ValueError("format non gere")
    x = x.reshape(-1, canaux)
    if canaux == 1:
        x = np.repeat(x, 2, axis=1)
    return x[:, :2], freq


def mixer(evenements, duree, sortie):
    """Piste son du film (WAV 44,1 kHz stereo 16 bits). Chaque evenement : decor, i (son) ou voix (fichier de voix.py), t0 et t1 (instants du film ou
    il joue), decalage (position dans le son a t0, en s), vitesse (hauteur), boucle, enveloppe [[t, gain], ...] (gain
    lineaire, interpole ; constant hors des points)."""
    n = max(1, int(round(duree * TAUX)))
    piste = np.zeros((n, 2), dtype=np.float32)
    for e in evenements:
        try:
            if e.get("voix"):
                # Voix du film (piste du banc, voix.py).
                import voix
                x, freq = voix.echantillons(e["voix"])
            else:
                x, freq = _echantillons(e["decor"], e["i"])
        except Exception:
            continue
        a, b = max(0, int(round(e["t0"] * TAUX))), min(n, int(round(e["t1"] * TAUX)))
        if b <= a or not len(x):
            continue
        t = np.arange(a, b, dtype=np.float64) / TAUX
        pos = (e.get("decalage", 0) + (t - e["t0"]) * e.get("vitesse", 1)) * freq
        if e.get("boucle"):
            pos = np.mod(pos, len(x))
        else:
            garde = pos < len(x) - 1
            t, pos, b = t[garde], pos[garde], a + int(garde.sum())
            if b <= a:
                continue
        k = np.floor(pos).astype(np.int64); f = (pos - k).astype(np.float32)[:, None]
        k1 = np.minimum(k + 1, len(x) - 1) if not e.get("boucle") else (k + 1) % len(x)
        y = x[k] * (1 - f) + x[k1] * f
        env = e.get("enveloppe") or [[0, 1]]
        g = np.interp(t, [p[0] for p in env], [p[1] for p in env]).astype(np.float32)[:, None]
        pan = float(e.get("pan") or 0)
        if pan:
            # Panoramique (spec Web Audio, StereoPannerNode, source stereo) : comme a l'ecoute dans le banc.
            x = (pan + 1 if pan <= 0 else pan) * np.pi / 2
            gl, gr = np.cos(x), np.sin(x)
            l, r = y[:, 0].copy(), y[:, 1].copy()
            if pan <= 0:
                y = np.stack([l + r * gl, r * gr], axis=1)
            else:
                y = np.stack([l * gl, r + l * gr], axis=1)
        piste[a:b] += y * g
    # Limiteur doux (plusieurs coups de feu proches depassent 0 dB) : lineaire jusqu'a 0,6, puis courbe vers 0,85 (-1,4 dB :
    # marge pour l'encodage AAC, qui depasse un signal sature). Le banc a l'ecoute met un compresseur a la meme place.
    a = np.abs(piste); haut = a > 0.6
    piste[haut] = np.sign(piste[haut]) * (0.6 + 0.25 * np.tanh((a[haut] - 0.6) / 0.25))
    with wave.open(sortie, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(TAUX)
        w.writeframes((piste * 32767).astype("<i2").tobytes())
    return sortie


if __name__ == "__main__":
    import sys
    for d in sys.argv[1:] or ["set_cellarinterior", "set_graveyard", "set_car"]:
        print(d, [(s["nom"], s["duree"], s["boucle"], round(s["volume_min"] * 127), round(s["volume_max"] * 127), s["poids"]) for s in banque(d)][:6])
