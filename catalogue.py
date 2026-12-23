"""Construit catalogue.json depuis les archives du jeu : scenes, decors, costumes, tetes, coiffures."""
import json, os, re, struct, sys, glob
import jeu

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trl
from analyse_lib import pak_entries, pak_copies, read_entry

HERE = os.path.dirname(os.path.abspath(__file__))
M = jeu.FILMS


def value(text, key):
    m = re.search(rf"^\s*{key}\s*=\s*(.+?)\s*$", text, re.M)
    return m.group(1) if m else None


def main():
    e = pak_entries()
    scenes, sets = {}, {}
    for n, entry in e.items():
        if not n.endswith(".ini"):
            continue
        if n.startswith("set_"):
            t = read_entry(entry).decode("latin1")
            mesh, back = value(t, "mesh"), value(t, "backdrop")
            if mesh:
                sets[n[:-4]] = {"mesh": mesh, "fond": back, "date": value(t, "dated"), "setid": value(t, "setid")}
        elif re.match(r"\d{3}_", n):
            t = read_entry(entry).decode("latin1")
            flm = value(t, "interaction")
            if not flm:
                continue
            roles = len(re.findall(r"^\s*\[role/role\d+\]", t, re.M))
            cats = re.findall(r"^\s*\d+\s*=\s*([a-z-]+/[a-z_/-]+)\s*$", t, re.M)
            block = re.search(r"\[metaprops\](.*?)\n\[", t, re.S)
            scenes[n[:-4]] = {
                "nom": value(t, "name"), "flm": flm, "roles": roles, "requis": len(re.findall(r"required\s*=\s*1", t)),
                "duree": value(t, "runtime"), "categories": cats,
                "accessoires": re.findall(r"=\s*(\S+)", block.group(1)) if block else [],
            }
    def models(key):
        # Liste des modeles de l'accessoire : la premiere copie de <nom>.ini (ordre du jeu) qui est une liste de noms.
        # Un fichier du meme nom peut etre un reglage (litter.ini du studio : "maxlitterobjects = 256", [meshes]).
        # Renvoie aussi les categories de sa section [fallback].
        for entry in pak_copies(key + ".ini"):
            text = read_entry(entry).decode("latin1")
            names = [x for x in text.split() if x.lower() + ".msh" in e]
            if names and "=" not in text.split("[default]")[0]:
                block = re.search(r"\[fallback\]([^\[]*)", text, re.I)
                return [x + ".msh" for x in names], (block.group(1).split() if block else [])
        return [], []

    meta = {}
    for s in scenes.values():
        for name in s["accessoires"]:
            key = name.lower()
            if key not in meta and key + ".ini" in e:
                own, fallback = models(key)
                # Menu du jeu (MoviesSE.exe FUN_00601a30) : les modeles de la categorie, puis ceux de chaque categorie de sa
                # section [fallback], sans doublon. space_tran.ini : p_space_tran + [fallback] heli -> les 5 helicopteres.
                for other in fallback:
                    if other.lower() + ".ini" in e:
                        own = own + [x for x in models(other.lower())[0] if x not in own]
                meta[key] = own
    groups = {}
    for n in (x for x in e if x.endswith(".cos")):
        stem = n[:-4]
        if stem + ".ini" in e:
            groups[n] = value(read_entry(e[stem + ".ini"]).decode("latin1"), "path") or ""
    cat = {
        "groupes_costumes": groups,
        "accessoires": meta,
        "scenes": scenes,
        "decors": sets,
        "costumes": sorted(n for n in e if n.endswith(".cos")),
        "tetes": sorted(n for n in e if n.endswith(".hd")),
        "coiffures": sorted(n for n in e if n.startswith("hair_") and n.endswith(".msh")),
    }
    with open(os.path.join(HERE, "catalogue.json"), "w", encoding="utf-8") as f:
        json.dump(cat, f, ensure_ascii=False, indent=1)
    print({k: len(v) for k, v in cat.items()})
    print("exemple", next(iter(scenes.items())), next(iter(sets.items())))

    print("--- comparaison des scenes tournees")
    for path in sorted(glob.glob(os.path.join(M, "*.trl"))):
        if os.path.basename(path).startswith("TEST"):
            continue
        for s in trl.Film(open(path, "rb").read()).scenes():
            h = s.head
            flm = trl.text(h[8 + 0x40:8 + 0x60])
            ini = scenes.get(flm[:-4].lower(), {})
            nums = struct.unpack_from("<16I", h, 8 + 0xA0)
            tail = struct.unpack_from("<8I", s.tail, 0x80)
            print(f"{flm:34} duree_ini={ini.get('duree')} roles={ini.get('roles')} acteurs={len(s.actors)} tete={[(i * 4, v) for i, v in enumerate(nums) if v]} fin={tail}")


main()
