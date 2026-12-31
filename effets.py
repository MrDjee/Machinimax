"""Effets de particules du jeu (commandes fx_<nom> des scenes).

Le jeu lance un effet par une commande de noeud de type 9 (FUN_00a3e560, a 0xa3f104) : "fx_<nom> zangle(a) v3(x,y,z)" ;
nom = texte entre "fx_" et l'espace, fichier <nom>.mfx (FUN_00a859c0, nom coupe a 31 caracteres comme les noms des
archives) ; v3 en millimetres (FUN_00a3df70 : x 0,001), zangle en milliemes de radian (FUN_00a3dd60 : x 0,001), la
matrice de l'effet tourne autour de z de (zangle - pi/2) (0x40b4f0, constante 0x00d18ba4) ; repere du decor (scene +0x148).

Le .mfx est la version compilee du .par (texte de l'editeur de particules, lu aussi par le jeu : FUN_00a899d0 et les noms
"SystemName", "ParticleLifeSecs"...). Le jeu cherche le .par avant le .mfx (FUN_00a8e330) : on lit le .par. ATTENTION : le
.mfx a parfois d'autres valeurs (ParticlesPerSecond de 55 systemes, ex. averse 9/s au lieu de 5) ; essaye le 2026-11-09,
les exports du jeu donnent raison au .par (averse : quantite de pluie 3,74 en .par, 4,86 en .mfx, 3,84 dans le jeu).
"""
import os, re, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import msh

CACHE = {}


def archive_name(name, ext):
    """Nom dans les archives : coupe a 31 caracteres (rph_fire_wall_miniature_slow.mf)."""
    return (name.lower() + ext)[:31]


def value(text):
    text = text.strip().rstrip(";").strip()
    m = re.fullmatch(r"C3DCoordF\(([^)]*)\)", text)
    if m:
        return [float(v) for v in m.group(1).split(",")]
    m = re.fullmatch(r"CRGBColour\(([^)]*)\)", text)
    if m:
        return [int(v) for v in m.group(1).split(",")]
    if text in ("TRUE", "FALSE"):
        return text == "TRUE"
    if text.startswith('"'):
        return text.strip('"')
    try:
        return float(text) if "." in text else int(text)
    except ValueError:
        return text


def parse(text):
    """Emetteurs du .par : [{nom, reglages, systemes: [{nom, reglages, composants: {type: reglages}}]}]."""
    out, emitter, system, component = [], None, None, None
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if s == "BEGIN_EMITTER":
            emitter = {"reglages": {}, "systemes": []}
            out.append(emitter)
        elif s == "END_EMITTER":
            emitter = None
        elif s == "BEGIN_SYSTEM":
            system = {"reglages": {}, "composants": {}}
            if emitter is not None:
                emitter["systemes"].append(system)
        elif s == "END_SYSTEM":
            system = None
        elif s.startswith("BEGIN_COMPONENT"):
            kind = re.match(r'BEGIN_COMPONENT "(\w+)"', s).group(1)
            component = {}
            if system is not None:
                system["composants"][kind] = component
        elif s == "END_COMPONENT":
            component = None
        else:
            key, _, rest = s.partition(" ")
            target = component if component is not None else system["reglages"] if system is not None else emitter["reglages"] if emitter is not None else None
            if target is not None:
                target[key] = value(rest)
    return out


def sprite_file(name, entries):
    """Fichier .dds d'un sprite : "SPRITE_X" -> x.dds (le jeu retire le prefixe "SPRITE_"), sinon le nom lui-meme."""
    base = name[7:] if name.upper().startswith("SPRITE_") else name
    file = base.lower() + ".dds"
    return file if file in entries else None


def load(name, entries):
    """Effet <nom> : emetteurs avec leurs systemes, sprites resolus en fichiers .dds. None si le jeu ne le trouve pas."""
    key = name.lower()
    if key not in CACHE:
        mfx, par = archive_name(key, ".mfx"), archive_name(key, ".par")
        if mfx not in entries or par not in entries:
            CACHE[key] = None
        else:
            emitters = parse(msh.read(par, entries).decode("latin1"))
            for emitter in emitters:
                for system in emitter["systemes"]:
                    render = system["composants"].get("CPSCRenderSprite")
                    if render:
                        render["fichier"] = sprite_file(render.get("SpriteName", ""), entries)
                    for comp in (render, system["composants"].get("CPSCRenderMesh")):
                        # Trainee (FUN_00aaf2e0 : 2e appel de FUN_00aadf10 avec TrailName, rien si "(None)").
                        if comp and comp.get("TrailName") not in (None, "", "(None)"):
                            comp["trainee"] = sprite_file(comp["TrailName"], entries)
                    mesh = system["composants"].get("CPSCRenderMesh")
                    if mesh:
                        # Debris : "MESH_X" -> X.msh (FUN_00aaf2e0 charge "FX\\" + nom par FUN_009de1d0).
                        name = mesh.get("BankIndexName", "")
                        file = (name[5:] if name.upper().startswith("MESH_") else name).lower() + ".msh"
                        mesh["fichier"] = file if file in entries else None
            CACHE[key] = emitters
    return CACHE[key]


def anim_events(anim, entries):
    """Evenements d'une animation (<nom>.fx a cote du .anm) : version, nombre, puis enregistrements. Type 1 (80 octets) :
    son a l'image (u16 a +8), nom a +12 ; type 6 (longueur a +4) : expression "fe N nom", image a +16 ; type 3 (12 octets) :
    fumee de cigarette, valeur a +4 (0 allumer, 1 eteindre), image a +8 (FUN_00a04190 : 0 cree ou rallume la fumee de
    l'objet a noeud cigarette_ca_, 1 l'arrete). Renvoie [(type, image, valeur)] ; lecture arretee a un type inconnu."""
    name = re.sub(r"\.anm$", "", (anim or "").lower()) + ".fx"
    if name not in entries:
        return []
    try:
        d = msh.read(name, entries)
    except Exception:
        return []
    out, q = [], 8
    if len(d) < 8:
        return out
    for _ in range(struct.unpack_from("<I", d, 4)[0]):
        if q + 12 > len(d):
            break
        kind = struct.unpack_from("<I", d, q)[0]
        if kind == 1:
            # Son (FUN_00984240) : si le 2e mot vaut -1, image (u16) a +8, nom a +12, 0x50 ou 0x4C octets selon le bit 0 de
            # l'octet +10 ; sinon forme courte de 40 octets : image = 2e mot, nom (32 octets) a +8. (La forme courte etait lue
            # comme la longue : 117 noms coupes de 4 lettres, "STEP" pour "FOOTSTEP"...)
            if struct.unpack_from("<i", d, q + 4)[0] == -1:
                size, frame, at, end = (0x50 if d[q + 10] & 1 else 0x4C), struct.unpack_from("<H", d, q + 8)[0], q + 12, q + 0x4C
            else:
                size, frame, at, end = 40, struct.unpack_from("<H", d, q + 4)[0], q + 8, q + 40
            if q + size > len(d):
                break
            out.append(("son", frame, d[at:end].split(b"\0")[0].decode("latin1")))
            q += size
        elif kind == 6:
            # Commande (FUN_00a05bb0) : forme longue {6, taille, -2, 0, image, 0, 0, texte}, courte {6, taille, image, 0, texte}.
            size, third = struct.unpack_from("<Ii", d, q + 4)
            if size < 12:
                break
            frame, at = (struct.unpack_from("<i", d, q + 16)[0], q + 28) if third < -1 else (third, q + 16)
            out.append(("commande", frame, d[at:q + size].split(b"\0")[0].decode("latin1")))
            q += size
        elif kind == 3:
            value, frame = struct.unpack_from("<2I", d, q + 4)
            out.append(("fumee", frame, value))
            q += 12
        else:
            break
    return out


# Numero d'arme (objet +0x9c, puis +0xc, FUN_009d9c10) : origine non trouvee dans les donnees ; valeurs relevees au debogueur
# (bar_shoot, 2026-11-06 : FUN_00a93d30). Les autres armes n'ont pas encore de numero.
WEAPON_NUMBERS = {"p_pistol_tec_9.msh": 7, "p_pistol_1.msh": 12}


def weapon_number(mesh, entries):
    """Numero de l'arme (2026-11-09, lu) : Data/Meshes/ExtraInfo/<maillage>.inf (FUN_00a72d60), en-tete {version, nombre
    de blocs} puis blocs {type, taille EN-TETE COMPRIS, donnees} ; le bloc de type 9 (16 octets) est garde tel quel en
    maillage +0x9c (FUN_009da540) et FUN_009d9c10 rend son mot +0xc. Verifie : tec_9 = 7, pistol_1 = 12 (debogueur).
    Armes SF : fusils 1, 2, 3, 6 et pistolets 1, 2, 4, 5 -> lasers de mflash.txt. None sans .inf ni bloc 9."""
    name = (mesh or "").lower()
    name = (name[:-4] if name.endswith(".msh") else name) + ".inf"
    if name not in entries:
        return WEAPON_NUMBERS.get((mesh or "").lower())
    d = msh.read(name, entries)
    if len(d) < 8:
        return None
    count, q = struct.unpack_from("<I", d, 4)[0], 8
    for _ in range(count):
        if q + 8 > len(d):
            break
        kind, size = struct.unpack_from("<2I", d, q)
        if kind == 9 and q + 16 <= len(d):
            return struct.unpack_from("<I", d, q + 12)[0]
        if size < 8:
            break
        q += size
    return WEAPON_NUMBERS.get((mesh or "").lower())


def muzzle_effect(mesh, pistol, entries):
    """Effet de tir d'une arme (FUN_00a93d30 / FUN_00a939a0) : Data/FX/mflash.txt, lignes "<effet> <n>p|<n>g ...", cle =
    numero de l'arme + "p" (evenement META_PROP_PISTOL) ou "g" (META_PROP_GUN). None si le numero n'est pas connu."""
    number = weapon_number(mesh, entries)
    if number is None or "mflash.txt" not in entries:
        return None
    key = f"{number}{'p' if pistol else 'g'}"
    for line in msh.read("mflash.txt", entries).decode("latin1").splitlines():
        words = line.split()
        if len(words) > 1 and key in words[1:]:
            return words[0].lower()
    return None


def muzzle_point(mesh, entries):
    """Point "_sp_gun_fx" du maillage (FUN_00982150) : 12 flottants apres le nom sur 32 octets (axes x, y, z puis position).
    FUN_00a93d30 le tourne de -90 degres autour de z, ce qui annule sa propre rotation : l'effet garde les axes de l'objet
    (canon selon +y) et part de la position du point."""
    d = msh.read(mesh, entries)
    i = d.find(b"_sp_gun_fx\0")
    if i < 0:
        return None
    return [round(v, 5) for v in struct.unpack_from("<12f", d, i + 32)][9:12]


# Sang des gestes ou un personnage recoit une balle (option "Sang" de la vue, 2026-12-29). LU dans les .fx des animations du
# jeu : le son BODY_BULLET_HIT_01 marque l'image ou la balle touche le corps ; les commandes blood_cloud (meme image, a une ou
# deux pres) et blood_splash (plus tard : le blesse perd son sang ou touche le sol) y sont aussi, mais le jeu ne les dessine plus.
# DEDUIT : gestes de victimes d'un tir sans ce son (nom du geste, cri META_SEX_HIT, douleur du visage "agony", instant des
# tirs des autres roles dans les scenes) : {animation : images de l'impact}.
IMPACTS_DEDUITS = {"mgun_shot_dead": [1], "push_bb_shot": [1], "push_bb_shot_n45": [1], "gun_shot_react_mgun": [1, 13],
                   "gun_shot_react_shotgun": [1], "death_fall_on_knee": [4], "m_victim_shot_2": [1], "zombie_shot_by_rocket2": [8],
                   "draw_gun_shot": [1], "wes_fall3": [1], "wes_fall4": [1], "run_actn_fst_shot_bhnd": [1]}
# Os touche (numeros du squelette des acteurs) : aucun fichier ne le donne. CHOISI : la poitrine, sauf si le nom du geste le dit.
OS_TOUCHE = 3
OS_IMPACT = {"wes_shot_stomach": 2, "wes_showdown_foot_shot": 23}


def impacts(anim, entries):
    """Impacts de balle d'une animation : [(image, "blood_cloud" ou "blood_splash", os)], dans l'ordre."""
    nom = re.sub(r"\.anm$", "", (anim or "").lower())
    evs = anim_events(anim, entries)
    balles = sorted({max(1, f) for k, f, v in evs if k == "son" and v == "BODY_BULLET_HIT_01"} | set(IMPACTS_DEDUITS.get(nom, [])))
    nuages = [f for k, f, v in evs if k == "commande" and v == "blood_cloud" and not any(abs(f - b) <= 3 for b in balles)]
    gouttes = [f for k, f, v in evs if k == "commande" and v == "blood_splash"]
    bone = OS_IMPACT.get(nom, OS_TOUCHE)
    return sorted([(f, "blood_cloud", bone) for f in balles + nuages] + [(f, "blood_splash", bone) for f in gouttes])



def par_balle(anim, entries):
    """Vrai si la blessure de ce geste vient d'une balle (son BODY_BULLET_HIT_01, ou geste deduit) : la vue pose alors la trace
    d'impact sur le corps. Ni le couteau de la douche (nuages de sang sans ce son), ni la roquette."""
    nom = re.sub(r"\.anm$", "", (anim or "").lower())
    if nom in IMPACTS_DEDUITS:
        return nom != "zombie_shot_by_rocket2"
    return any(k == "son" and v == "BODY_BULLET_HIT_01" for k, _, v in anim_events(anim, entries))


_GROUPS = None


def prop_effect_groups():
    """Effets d'objet allumes par commande (MoviesSE.exe, FUN_00a3e560 a 0xa3f046 : table 0xd78c0c, 6 groupes coplights,
    doorframe_fire, searchlight, rocketlauncher, space_engine, space_laser) : {groupe : [(effet, point _sp_)]}. Une commande
    qui commence par le nom du groupe l'allume (FUN_00a95970), sauf "_off" qui l'eteint (FUN_00a95200). Lue dans l'exe."""
    global _GROUPS
    if _GROUPS is None:
        _GROUPS = {}
        try:
            import pefile
            import libelles
            import jeu
            exe = jeu.EXE
            pe = pefile.PE(exe, fast_load=True)
            d = open(exe, "rb").read()
            base = pe.OPTIONAL_HEADER.ImageBase
            at = lambda va: pe.get_offset_from_rva(va - base)
            u32 = lambda va: struct.unpack_from("<I", d, at(va))[0]
            text = lambda va: d[at(va):d.index(b"\0", at(va))].decode("latin1")
            for va in range(0xD78C0C, 0xD78C24, 4):
                g = u32(va)
                pairs, q = [], g + 4
                while u32(q):
                    pairs.append((text(u32(q)).lower(), text(u32(q + 4)).lower()))
                    q += 8
                _GROUPS[text(u32(g)).lower()] = pairs
        except Exception:
            _GROUPS = {}
    return _GROUPS


def sp_points(mesh, entries, name):
    """Points nommes du maillage (FUN_00982150 : chaque occurrence du nom, 12 flottants apres le nom sur 32 octets :
    axes x, y, z puis position, repere de l'objet)."""
    d = msh.read(mesh, entries)
    key = name.encode("latin1") + b"\0"
    out, i = [], d.find(key)
    while i >= 0:
        if i + 80 <= len(d):
            out.append([round(v, 5) for v in struct.unpack_from("<12f", d, i + 32)])
        i = d.find(key, i + 1)
    return out


def sp_node(name, nodes):
    """Noeud qui porte un point _sp_ (FUN_00a95970) : nom du point sans "_sp_", compare aux noms des noeuds sur sa longueur
    moins 4 ; un nom fini par un chiffre apres "a_" perd ce chiffre ; un nom qui ne finit pas par "a_" : noeud 0."""
    n = len(name)
    if n > 5:
        if name[-1].isdigit() and name[n - 3:n - 1] == "a_":
            n -= 1
        elif not name.endswith("a_"):
            return 0
    for k, node in enumerate(nodes):
        if n - 4 > 0 and node[:n - 4] == name[4:n]:
            return k
    return 0


COMMAND = re.compile(r"fx_(\S+)")


def command(text):
    """(nom, angle, position) d'une commande fx_ ; None sinon."""
    m = COMMAND.match(text)
    if not m:
        return None
    angle = re.search(r"zangle\((-?\d+)\)", text)
    # Espaces permis apres les virgules : "fx_rph_squib15_bullet_sparky pos v3(-1722, -5617, -4), normal v3(1, 0, 999)"
    # (bullet_run). Sans cela, la position n'etait pas lue et l'effet etait ecarte.
    vec = r"v3\(\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*\)"
    pos = re.search(r"pos\s+" + vec, text) or re.search(vec, text)
    return (m.group(1), int(angle.group(1)) * 0.001 if angle else 0.0,
            [int(v) * 0.001 for v in pos.groups()] if pos else None)


def normal_frame(text):
    """Repere d'un effet lance avec "normal v3(nx,ny,nz)" (FUN_00a3e560 apres FUN_00a3e4b0 x 2) : axes locaux x, y, z en
    coordonnees du decor (lignes de la matrice du jeu). Normale presque verticale (z > 0,996, constante 0xd78bf4) : repere
    fixe du jeu x = (1,0,0), y = (0,0,-1), z = (0,1,0) ; les particules des impacts partent selon -y local = la normale.
    Autre normale : y = -normale, x = (0,1,0) x normale, z = x x y (suppose, meme sens que le repere fixe). None sans normale."""
    m = re.search(r"normal\s+v3\(\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*\)", text)
    if not m:
        return None
    n = [int(v) for v in m.groups()]
    length = sum(v * v for v in n) ** 0.5 or 1.0
    n = [v / length for v in n]
    if n[2] > 0.996:
        return [[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]]
    y = [-v for v in n]
    x = [n[2], 0.0, -n[0]]
    lx = sum(v * v for v in x) ** 0.5 or 1.0
    x = [v / lx for v in x]
    z = [x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0]]
    return [[round(v, 5) for v in x], [round(v, 5) for v in y], [round(v, 5) for v in z]]


if __name__ == "__main__":
    from analyse_lib import pak_entries
    e = pak_entries()
    fx = load(sys.argv[1] if len(sys.argv) > 1 else "blaze", e)
    for em in fx or []:
        print(em["reglages"].get("EmitterName"), [(s["reglages"].get("SystemName"), list(s["composants"]), (s["composants"].get("CPSCRenderSprite") or {}).get("fichier")) for s in em["systemes"]])
