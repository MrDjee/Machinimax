"""Analyse des scenes .trl et du contenu des archives du jeu (lecture seule)."""
import collections, glob, os, re, struct, sys, zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jeu

J = jeu.PAK
M = jeu.FILMS


class Table(dict):
    """Table des fichiers du jeu. L'atelier repond a plusieurs demandes a la fois : parcourir la table pendant qu'une autre y
    inscrit les stars ou les mods la faisait echouer ("dictionary changed size during iteration" : le Scene Creator restait
    alors sur son chargement, 2026-12-28). Tout parcours se fait donc sur une copie, prise d'un coup."""
    def __iter__(self):
        return iter(list(dict.keys(self)))

    def keys(self):
        return list(dict.keys(self))

    def values(self):
        return list(dict.values(self))

    def items(self):
        return list(dict.items(self))


def pak_entries(mods_actifs=True):
    # Extension d'une lettre permise : un nom de plus de 31 caracteres est coupe dans l'archive (rph_fire_wall_horizontal_slow.m,
    # le .mfx du mur de feu de fire_leave_room_run, que le jeu trouve en coupant le nom demande de la meme facon).
    # Noms avec espace, &, ' ou parentheses permis (2026-11-06) : "p_camera_ flash_ tz1.dds" (appareil photo de camera_snap,
    # texturee en jeu), "p_car_cryt&c_1948.dds", "p_washing_machine_1930's.dds"... etaient ignores (36 materiaux d'objets).
    # Point permis dans le nom (2026-11-13) : "stone_brick_library_01.dds.dds" (Addon_2704_0000), texture de presque toute la
    # facade de set_citystreet_commercial (murs des portes, colonnes, marches) ; le jeu la demande telle quelle
    # (FUN_0099ab70 : Data\Textures\<nom du .msh>). Sans le point la regex ne gardait que "dds.dds" (en-tete faux, ignore) :
    # facade grise unie dans la vue. Ajoute aussi hat_pilot_fut_al_v00.msh.msh et apricot.tree_128.low ; aucun autre nom ne change.
    rx = re.compile(rb"[A-Za-z0-9_\-][A-Za-z0-9_\- .&'()+,!#$%@~=]*\.[A-Za-z0-9]{1,4}\0")
    out = Table()
    # Ordre du jeu (FUN_00a96360 : "*.*pak" dans data\Pak, ordre du disque NTFS, sans tenir compte de la casse : Addon_2704_0000,
    # Addon_2704_0001, meshscene0000, meshscene0001, MISC0000, PATCH1, premium..., TEX_...) : la PREMIERE archive qui contient un
    # fichier l'emporte. Verifie au debogueur : la scene fire du bar joue 003_fire.flm d'Addon_2704_0000 (fx_blaze,
    # fx_rph_fire_raging...), pas celui de meshscene0001 (ancienne commande "fire v3(...) scale:"). On parcourt donc les archives
    # de la moins prioritaire a la plus prioritaire, chacune remplacant les precedentes.
    for pak in sorted(os.listdir(J), key=str.upper, reverse=True):
        # Seules les archives du jeu : une copie de sauvegarde (meshscene0001.pak.avant-...) rangee la fait sinon passer
        # apres l'archive, et ses fichiers remplacent ceux du jeu (le jeu, lui, ne lit que ses .pak).
        if not pak.lower().endswith(".pak"):
            continue
        path = os.path.join(J, pak)
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(4 * 1024 * 1024)
        for m in rx.finditer(head):
            # L'en-tete de 24 octets precede le nom ; ses derniers octets peuvent etre des caracteres permis : on essaie les
            # premiers debuts possibles du nom, le premier dont l'en-tete est valable l'emporte.
            for p in range(m.start(), min(m.start() + 8, m.end() - 3)):
                if p < 24:
                    continue
                a, b, off, comp, raw, fl = struct.unpack("<6I", head[p - 24:p])
                if off < size and 0 < comp <= raw * 2 + 64 and raw < 200_000_000:
                    break
            else:
                continue
            if True:
                name = head[p:m.end() - 1].decode("latin1").lower()
                # Une texture existe souvent deux fois : la vraie et une vignette d'interface (64 x 64) rangee plus loin.
                # Le rendu veut la vraie : on garde la plus grande. Pour le reste, la derniere copie l'emporte, comme avant.
                # Seule une copie nettement plus petite est une vignette (eyes.dds a deux versions de taille voisine : la derniere compte).
                if name.endswith(".dds") and name in out and out[name][3] > raw * 2:
                    continue
                # Icone d'interface 64 x 64 sans mipmaps (4224 octets en DXT3, 2176 en DXT1), rangee apres la vraie texture
                # de taille voisine : p_baseball_bat.dds (vraie 128 x 64 DXT1 a 8 mipmaps, 5608 octets ; icone 4224), AK-47,
                # rose, stylo... 24 objets. On garde la vraie texture.
                if name.endswith(".dds") and name in out and raw in (4224, 2176) and out[name][3] not in (4224, 2176):
                    continue
                out[name] = (pak, off, comp, raw)
    # Stars du StarMaker (tetes "ud_<dossier>", fichiers hors archives) : stars.py.
    import stars
    stars.inscrire(out)
    # Mods de Machinimax (mods.py) : fichiers hors archives qui passent avant elles. Sans eux (mods_actifs=False) pour ce
    # que l'on envoie au jeu (creer.py), qui ne connait que ses archives.
    if mods_actifs:
        import mods
        mods.inscrire(out)
    return out


def pak_copies(name):
    """Toutes les copies d'un fichier dans les archives, dans l'ordre de priorite du jeu (la premiere archive d'abord, voir
    pak_entries). Un meme nom peut designer des fichiers de dossiers differents (litter.ini : la liste des modeles de
    l'accessoire "litter" et le reglage des detritus du studio, dans la meme archive) : l'index de pak_entries n'en garde qu'un."""
    key = name.lower().encode() + b"\0"
    out = []
    for pak in sorted(os.listdir(J), key=str.upper):
        if not pak.lower().endswith(".pak"):
            continue
        path = os.path.join(J, pak)
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(4 * 1024 * 1024)
        start = 0
        while True:
            p = head.lower().find(key, start)
            if p < 0:
                break
            start = p + 1
            if p < 24 or (head[p - 1:p].isalnum() or head[p - 1:p] in (b"_", b"-")):
                continue
            a, b, off, comp, raw, fl = struct.unpack("<6I", head[p - 24:p])
            if off < size and 0 < comp <= raw * 2 + 64 and raw < 200_000_000:
                out.append((pak, off, comp, raw))
    return out


def read_entry(e):
    pak, off, comp, raw = e
    # Fichier hors archive (mod, star) : lu tel quel (une image de mod devient un DDS).
    if os.path.isabs(pak):
        import mods
        return mods.contenu(pak)
    with open(os.path.join(J, pak), "rb") as f:
        f.seek(off)
        b = f.read(comp)
    try:
        return zlib.decompress(b[16:])
    except zlib.error:
        return b



