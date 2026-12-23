"""Export d'une scene en video depuis la vue 3D, sans passer par le jeu.

La vue dessine chaque image a la taille du reglage choisi (1080p 30 a 4K 60) et l'envoie ici en pixels bruts (RGBA) ;
chaque image part aussitot dans ffmpeg, qui encode au fil de l'eau (H.264, carte NVIDIA si possible) : rien n'est ecrit
image par image sur le disque (en 4K, 15 a 25 Mo par image en PNG, 50 a 90 Go pour une minute a 60 i/s). A la fin, le son
(s'il y en a) est ajoute sans reencoder l'image.
"""
import glob, io, json, os, re, shutil, subprocess, threading, time

import ambiance, dossiers, langues

HERE = os.path.dirname(os.path.abspath(__file__))
EXPORTS = dossiers.dossier(dossiers.DOCUMENTS, "Videos", "exports")


def ffmpeg_path():
    """ffmpeg fourni avec le logiciel (outils\\ffmpeg), sinon celui du PATH, sinon celui installe par winget (le PATH du
    lanceur ne le contient pas toujours)."""
    fourni = os.path.join(os.path.dirname(HERE), "outils", "ffmpeg", "ffmpeg.exe")
    if os.path.isfile(fourni):
        return fourni
    found = shutil.which("ffmpeg")
    if found:
        return found
    pattern = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "*", "bin", "ffmpeg.exe")
    hits = sorted(glob.glob(pattern))
    return hits[-1] if hits else None


NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_NVENC = {}


def nvenc_ok(exe):
    """Encodeur materiel NVIDIA (h264_nvenc) utilisable ? Essai d'une image 4K, une fois par session."""
    if exe not in _NVENC:
        try:
            run = subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=3840x2160:r=60",
                                  "-frames:v", "2", "-c:v", "h264_nvenc", "-f", "null", "-"], capture_output=True, timeout=60, creationflags=NO_WINDOW)
            _NVENC[exe] = run.returncode == 0
        except (OSError, subprocess.SubprocessError):
            _NVENC[exe] = False
    return _NVENC[exe]


def video_codec(exe):
    """Reglages de l'encodeur video : NVIDIA (rapide en 4K, qualite constante 19) sinon libx264 (crf 16, comme avant)."""
    if nvenc_ok(exe):
        return ["-c:v", "h264_nvenc", "-preset", "p6", "-tune", "hq", "-rc", "vbr", "-cq", "19", "-b:v", "0", "-profile:v", "high"]
    return ["-c:v", "libx264", "-preset", "medium", "-crf", "16"]


def safe_name(text):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", text or "scene").strip("_") or "scene"


class Export:
    def __init__(self):
        self.folder = None
        self.name = None
        self.fps = 30
        self.count = 0
        self.proc = None
        self.lock = threading.Lock()

    def start(self, body):
        """Debut d'un export : nom de la scene, cadence, taille (largeur, hauteur). Lance ffmpeg, qui recoit les images
        au fil de l'eau. Morceau d'un film : "film" (titre) et "partie" (numero de la scene) -> la video va dans
        exports/_film_<titre>/partie_NN.mp4."""
        self.abort()
        self.name = safe_name(body.get("nom"))
        self.fps = int(body.get("fps") or 30)
        self.width, self.height = int(body.get("largeur") or 1920), int(body.get("hauteur") or 1080)
        self.part = None
        if body.get("film") is not None and body.get("partie") is not None:
            self.part = (safe_name(body["film"]), int(body["partie"]))
        # Passage vers la scene suivante (montage) : "coupe", "noir" (fondu au noir) ou "enchaine" (fondu enchaine).
        self.transition = body.get("transition") if body.get("transition") in ("coupe", "noir", "enchaine") else "coupe"
        self.transition_length = min(5.0, max(0.1, float(body.get("duree_transition") or 0.5)))
        self.folder = os.path.join(EXPORTS, "_images_" + self.name)
        if os.path.isdir(self.folder):
            shutil.rmtree(self.folder, ignore_errors=True)
        os.makedirs(self.folder, exist_ok=True)
        self.count = 0
        self.audio = None
        exe = ffmpeg_path()
        if not exe:
            return {"ok": True, "ffmpeg": False}
        self.video = os.path.join(self.folder, "image.mp4")
        self.log = open(os.path.join(self.folder, "ffmpeg.txt"), "wb")
        self.codec = video_codec(exe)
        cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{self.width}x{self.height}",
               "-framerate", str(self.fps), "-i", "-", *self.codec, "-pix_fmt", "yuv420p", self.video]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=self.log, creationflags=NO_WINDOW)
        return {"ok": True, "ffmpeg": True, "encodeur": "NVIDIA" if "h264_nvenc" in self.codec else "libx264"}

    def abort(self, attente=10):
        """Arrete un ffmpeg reste d'un export interrompu. attente (s) : finish() laisse le temps d'encoder les dernieres images
        (sans carte NVIDIA, un PC lent en 4K depasse largement 10 s ; coupe avant, la video serait perdue)."""
        if self.proc:
            try:
                self.proc.stdin.close()
            except OSError:
                pass
            try:
                self.proc.wait(timeout=attente)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.proc = None
        if getattr(self, "log", None):
            self.log.close()
            self.log = None

    def ffmpeg_error(self):
        try:
            with open(os.path.join(self.folder, "ffmpeg.txt"), "rb") as f:
                return f.read().decode("utf-8", "replace")[-800:] or "echec de ffmpeg"
        except OSError:
            return "echec de ffmpeg"

    def sound(self, body):
        """Piste son du film (ambiances) : evenements calcules par le lecteur du banc, mixes ici (ambiance.mixer)."""
        if not self.folder:
            raise RuntimeError("export non commence")
        self.audio = ambiance.mixer(body.get("evenements") or [], float(body.get("duree") or 0), os.path.join(self.folder, "son.wav"))
        return {"ok": True}

    def image(self, index, data):
        """Une image, numerotee par la vue (0, 1, 2...) : pixels bruts RGBA (largeur x hauteur x 4 octets) ou PNG. Envoyee
        aussitot a ffmpeg, dans l'ordre ; une image deja recue (nouvel envoi apres un delai depasse) est ignoree."""
        if not self.folder or not self.proc:
            raise RuntimeError("export non commence")
        with self.lock:
            index = int(index)
            if index < self.count:
                return {"ok": True}
            if index > self.count:
                return {"ok": False, "erreur": langues.t("export.image_manquante", n=self.count + 1)}
            if data[:8] == b"\x89PNG\r\n\x1a\n":
                from PIL import Image
                data = Image.open(io.BytesIO(data)).convert("RGBA").resize((self.width, self.height)).tobytes()
            if len(data) != self.width * self.height * 4:
                return {"ok": False, "erreur": langues.t("export.taille_inattendue", n=index + 1, octets=len(data))}
            try:
                self.proc.stdin.write(data)
            except OSError:
                return {"ok": False, "erreur": langues.t("export.ffmpeg_arrete", erreur=self.ffmpeg_error())}
            self.count += 1
        return {"ok": True}

    def finish(self):
        """Termine la video (ffmpeg a encode les images au fil de l'eau), ajoute le son. Renvoie le chemin de la video ou
        l'erreur de ffmpeg."""
        exe = ffmpeg_path()
        if not exe:
            return {"ok": False, "erreur": langues.t("export.ffmpeg_introuvable")}
        if not self.proc:
            return {"ok": False, "erreur": langues.t("export.non_commence")}
        self.abort(attente=900)
        if not os.path.isfile(self.video) or not self.count:
            return {"ok": False, "erreur": self.ffmpeg_error()}
        os.makedirs(EXPORTS, exist_ok=True)
        if self.part:
            parts = os.path.join(EXPORTS, "_film_" + self.part[0])
            os.makedirs(parts, exist_ok=True)
            out = os.path.join(parts, "partie_%02d.mp4" % self.part[1])
        else:
            out = os.path.join(EXPORTS, "%s_%s.mp4" % (self.name, time.strftime("%Y%m%d-%H%M%S")))
        # Image deja encodee : copiee telle quelle, avec le son s'il y en a.
        cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", "-i", self.video]
        if getattr(self, "audio", None):
            cmd += ["-i", self.audio, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k"]
        cmd += ["-c:v", "copy", "-movflags", "+faststart", out]
        run = subprocess.run(cmd, capture_output=True, text=True, creationflags=NO_WINDOW)
        if run.returncode != 0 or not os.path.isfile(out):
            return {"ok": False, "erreur": (run.stderr or "echec de ffmpeg")[-800:]}
        shutil.rmtree(self.folder, ignore_errors=True)
        self.folder = None
        if self.part:
            with open(out[:-4] + ".json", "w", encoding="utf-8") as f:
                json.dump({"duree": self.count / self.fps, "transition": self.transition, "duree_transition": self.transition_length}, f)
        return {"ok": True, "fichier": out, "images": self.count, "duree": round(self.count / self.fps, 2),
                "taille": f"{self.width}x{self.height}", "fps": self.fps, "encodeur": "NVIDIA" if "h264_nvenc" in self.codec else "libx264"}

    def begin_film(self, body):
        """Debut de l'export d'un film : vide le dossier de ses morceaux (exports/_film_<titre>/)."""
        folder = os.path.join(EXPORTS, "_film_" + safe_name(body.get("film")))
        if os.path.isdir(folder):
            shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder, exist_ok=True)
        return {"ok": True}

    def assemble(self, body):
        """Met bout a bout les morceaux d'un film (meme format : copie sans reencodage, demuxeur concat de ffmpeg)."""
        exe = ffmpeg_path()
        if not exe:
            return {"ok": False, "erreur": langues.t("export.ffmpeg_introuvable")}
        title = safe_name(body.get("film"))
        folder = os.path.join(EXPORTS, "_film_" + title)
        parts = sorted(glob.glob(os.path.join(folder, "partie_*.mp4")))
        if not parts:
            return {"ok": False, "erreur": langues.t("export.aucune_scene")}
        metas = []
        for p in parts:
            try:
                metas.append(json.load(open(p[:-4] + ".json", encoding="utf-8")))
            except (OSError, ValueError):
                metas.append({"duree": None, "transition": "coupe", "duree_transition": 0.5})
        out = os.path.join(EXPORTS, "%s_%s.mp4" % (title, time.strftime("%Y%m%d-%H%M%S")))
        if any(m["transition"] != "coupe" for m in metas[:-1]):
            return self.assemble_with_fades(exe, parts, metas, out, folder)
        listing = os.path.join(folder, "liste.txt")
        with open(listing, "w", encoding="utf-8") as f:
            for p in parts:
                f.write("file '%s'\n" % p.replace("\\", "/").replace("'", "'\\''"))
        cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", "-movflags", "+faststart", out]
        run = subprocess.run(cmd, capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if run.returncode != 0 or not os.path.isfile(out):
            return {"ok": False, "erreur": (run.stderr or "echec de ffmpeg")[-800:]}
        shutil.rmtree(folder, ignore_errors=True)
        return {"ok": True, "fichier": out, "scenes": len(parts)}

    def assemble_with_fades(self, exe, parts, metas, out, folder):
        """Assemblage avec fondus (reencodage) : xfade de ffmpeg entre deux scenes ("fadeblack" = fondu au noir, "fade" =
        fondu enchaine), concat pour une coupe franche. Le fondu recouvre la fin de la scene et le debut de la suivante
        sur sa duree (bornee a la moitie de la plus courte des deux)."""
        inputs, graph, current, length = [], [], "[0:v]", metas[0]["duree"]
        for p in parts:
            inputs += ["-i", p]
        for k in range(1, len(parts)):
            prev, nxt = metas[k - 1], metas[k]
            label = "[v%d]" % k
            if prev["transition"] == "coupe":
                graph.append("%s[%d:v]concat=n=2:v=1:a=0%s" % (current, k, label))
                length += nxt["duree"]
            else:
                d = max(0.1, min(prev["duree_transition"], prev["duree"] / 2, nxt["duree"] / 2))
                kind = "fadeblack" if prev["transition"] == "noir" else "fade"
                graph.append("%s[%d:v]xfade=transition=%s:duration=%.3f:offset=%.3f%s" % (current, k, kind, d, length - d, label))
                length += nxt["duree"] - d
            current = label
        cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", ";".join(graph), "-map", current,
               "-r", str(self.fps), *video_codec(exe), "-pix_fmt", "yuv420p", "-movflags", "+faststart", out]
        run = subprocess.run(cmd, capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if run.returncode != 0 or not os.path.isfile(out):
            return {"ok": False, "erreur": (run.stderr or "echec de ffmpeg")[-800:]}
        shutil.rmtree(folder, ignore_errors=True)
        return {"ok": True, "fichier": out, "scenes": len(parts), "duree": round(length, 2)}
