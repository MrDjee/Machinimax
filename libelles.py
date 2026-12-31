"""Noms lisibles et apercus des costumes, tetes et accessoires."""
import os, re, struct, zlib

import dossiers, jeu, langues

HERE = os.path.dirname(os.path.abspath(__file__))
PAK = jeu.PAK
CACHE = dossiers.dossier(dossiers.LOCAL, "apercus")

# Noms lisibles dans la langue du logiciel (langues.py, cles libelle.*). Themes des noms de costume (m_wes_1...) : meme
# texte que le groupe correspondant.
THEMES = {"wes": "western", "war": "military", "fut": "futuristic", "hor": "horror", "pol": "police", "pre": "period", "und": "underwear", "entourage": "entourage"}
_t = lambda cle, defaut: langues.t(cle) if langues.textes().get(cle) is not None else defaut


def costume(name, group=""):
    stem = name[:-4]
    parts = stem.split("_")
    gender = {"m": langues.t("libelle.homme"), "f": langues.t("libelle.femme"), "g": langues.t("libelle.fille")}.get(parts[0], parts[0])
    rest = parts[1:]
    if rest and re.fullmatch(r"\d\ds", rest[0]):
        theme = langues.t("libelle.annees", n=rest[0][:-1])
        rest = rest[1:]
    elif rest and rest[0] in THEMES:
        theme = langues.t("libelle.groupe." + THEMES[rest[0]])
        rest = rest[1:]
    else:
        g = group.replace("category_", "")
        theme = _t("libelle.groupe." + g, g.capitalize()) if g else langues.t("libelle.groupe.NONE")
    return f"{gender} – {theme} – {' '.join(rest) or stem}"


def head(name):
    m = re.match(r"head_([mf])_([a-z]+)_([a-z]+?)(\d*)\.hd$", name)
    if not m:
        return name[:-3]
    gender = langues.t("libelle.homme") if m.group(1) == "m" else langues.t("libelle.femme")
    role = _t("libelle.role." + m.group(3), m.group(3))
    return f"{gender} – {_t('libelle.origine.' + m.group(2), m.group(2))} – {role} {m.group(4)}".rstrip()


def hair(name):
    m = re.match(r"hair_(\d\d)s_([mf])(\d+)(_nr)?\.msh$", name)
    if not m:
        return name[:-4]
    gender = langues.t("libelle.homme") if m.group(2) == "m" else langues.t("libelle.femme")
    return f"{gender} – {langues.t('libelle.annees', n=m.group(1))} – {m.group(3)}" + (langues.t("libelle.variante") if m.group(4) else "")


def prop(name, texts):
    stem = name[:-4].upper()
    text = texts.get(stem)
    car = name.startswith("P_Car_")
    # Prefixe p_ seulement (p_ramp_roadworks s'affichait "ramroadworks").
    pretty = name[:-4].removeprefix("p_").replace("P_Car_", langues.t("libelle.voiture") + " ").replace("_", " ")
    return text if text and not car else pretty


def _c565(c):
    return (c >> 11 & 31) * 255 // 31, (c >> 5 & 63) * 255 // 63, (c & 31) * 255 // 31


def _dxt(data, w, h, four):
    out = bytearray(w * h * 3)
    size = 8 if four == b"DXT1" else 16
    p = 0
    for by in range(0, h, 4):
        for bx in range(0, w, 4):
            cb = data[p + size - 8:p + size]
            p += size
            c0, c1, idx = struct.unpack("<HHI", cb)
            a, b = _c565(c0), _c565(c1)
            if c0 > c1 or size == 16:
                pal = [a, b, tuple((2 * x + y) // 3 for x, y in zip(a, b)), tuple((x + 2 * y) // 3 for x, y in zip(a, b))]
            else:
                pal = [a, b, tuple((x + y) // 2 for x, y in zip(a, b)), (240, 240, 240)]
            for i in range(16):
                x, y = bx + i % 4, by + i // 4
                if x < w and y < h:
                    out[(y * w + x) * 3:(y * w + x) * 3 + 3] = bytes(pal[idx >> (2 * i) & 3])
    return out


def _png(path, w, h, rgb):
    raw = b"".join(b"\0" + bytes(rgb[y * w * 3:(y + 1) * w * 3]) for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def preview(name, entry):
    """Renvoie le chemin d'un PNG de l'image du costume, ou None."""
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, name[:-4] + ".png")
    if os.path.exists(path):
        return path
    try:
        pak, off, comp, _ = entry
        # Vignette d'un mod (mods.py) : son image, rangee sous un nom qui change avec le fichier.
        if os.path.isabs(pak):
            import hashlib, io
            import mods
            from PIL import Image
            st = os.stat(pak)
            path = os.path.join(CACHE, "mod_" + hashlib.sha1(f"{pak}|{st.st_size}|{st.st_mtime}".encode()).hexdigest()[:16] + ".png")
            if not os.path.exists(path):
                im = Image.open(io.BytesIO(mods.contenu(pak))).convert("RGBA")
                if im.size[0] > 512 or im.size[1] > 512:
                    im.thumbnail((512, 512))
                im.save(path, "PNG")
            return path
        with open(os.path.join(PAK, pak), "rb") as f:
            f.seek(off)
            d = zlib.decompress(f.read(comp)[16:])
        h, w = struct.unpack("<2I", d[12:20])
        four = d[84:88]
        if d[:4] != b"DDS " or four not in (b"DXT1", b"DXT3", b"DXT5") or w > 512 or h > 512:
            return None
        _png(path, w, h, _dxt(d[128:], w, h, four))
        return path
    except (OSError, zlib.error, struct.error, ValueError):
        return None
