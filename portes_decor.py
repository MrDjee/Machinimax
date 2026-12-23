"""Portes du decor jouees "sans masque", pour acteurs.set_tracks / actor_set_tracks (regle propre au logiciel, demande de
l'utilisateur le 2026-12-15).

Regle du jeu (FUN_009850c0, lue) : une animation donne sa piste a CHAQUE noeud du decor du meme nom dont le bit est dans le
masque de celui qui la joue (mots 30-31 des noeuds de type 4 de la scene, tous les bits par defaut). Un decor a parfois
plusieurs pieces du meme nom (trois door_sa_ dans set_alleyway) : une scene qui ne restreint pas le masque les ouvre toutes,
y compris celles dont la charniere est de l'autre cote et qui partent dans le mur (carry_around : la porte de droite
s'ouvre vers l'interieur, le jeu montre un trou noir).

Choix du logiciel : une animation jouee avec tous les bits ne va qu'aux pieces que les AUTRES scenes du meme decor lui
donnent le plus souvent quand elles la restreignent (only_door_open_lft dans l'allee : 8 scenes sur 9 -> la porte du fond,
bit 5). Sauf les decors de acteurs.MIRRORED_SET_NODES (double porte de la mairie : les deux battants s'ouvrent
ensemble, voulu le 2026-11-17), que acteurs.masque_pieces laisse de cote. Ce module releve ces masques dans toutes les scenes et les ecrit dans portes_decor.json :

    python portes_decor.py            tous les decors qui ont des pieces animees de meme nom
    python portes_decor.py set_alleyway

Fichier : {modele du decor: {animation: {"masque": bits retenus, "releves": {masque: nombre de scenes}}}}.
"""
import collections, json, os, sys

import acteurs, analyse_lib, creer, flm, msh

HERE = os.path.dirname(os.path.abspath(__file__))
FICHIER = os.path.join(HERE, "portes_decor.json")


def decors_concernes(entries, seulement=None):
    """[(decor, modele, setid, {nom: [noeuds]}, bits)] des decors qui ont au moins deux pieces animees (_sa_) de meme nom."""
    out = []
    for decor, info in sorted(creer.CATALOGUE["decors"].items()):
        if seulement and decor not in seulement or not info.get("setid") or not info.get("mesh"):
            continue
        try:
            _, _, binds, names = acteurs.set_nodes(info["mesh"], entries)
        except (KeyError, ValueError, IndexError):
            continue
        groupes = collections.defaultdict(list)
        for i, n in enumerate(names):
            if "_sa_" in n:
                groupes[n].append(i)
        groupes = {n: l for n, l in groupes.items() if len(l) > 1}
        if groupes:
            out.append((decor, info["mesh"].lower(), int(float(info["setid"])), groupes, acteurs.node_bits(info["mesh"], entries, len(names))))
    return out


def relever(entries, decor, mesh, setid, groupes, bits):
    low = {x.lower(): x for x in entries}
    pistes, releves = {}, collections.defaultdict(collections.Counter)
    for cle, info in creer.CATALOGUE["scenes"].items():
        if int(cle[:3]) != setid or (cle + ".flm").lower() not in low:
            continue
        roles = info.get("roles", 1)
        roles = roles if isinstance(roles, int) else len(roles)
        try:
            timeline, _, steps, _ = flm.cast_timeline(low[(cle + ".flm").lower()], entries, list(range(max(roles, 1))))
        except Exception as e:  # une scene illisible ne doit pas arreter le releve
            print("  scene illisible", cle, e)
            continue
        for step in steps + [s for pas in timeline for s in pas]:
            anim = step.get("animation", "")
            if not anim.endswith(".anm") or anim not in entries:
                continue
            if anim not in pistes:
                try:
                    pistes[anim] = [n for n in acteurs.anm_extras(msh.read(anim, entries)) if n in groupes]
                except (KeyError, ValueError, IndexError):
                    pistes[anim] = []
            if not pistes[anim]:
                continue
            pieces = sum(1 << bits[i] for n in pistes[anim] for i in groupes[n])
            masque = step.get("decor", flm.ALL_DECOR) & pieces
            if masque not in (0, pieces):
                releves[anim][masque] += 1
    out = {}
    for anim, compte in sorted(releves.items()):
        masque = max(compte, key=lambda m: (compte[m], -m))
        out[anim] = {"masque": masque, "releves": {hex(m): c for m, c in compte.most_common()}}
        print(f"  {anim} -> {hex(masque)}  {out[anim]['releves']}")
    return out


def main(argv):
    entries = analyse_lib.pak_entries()
    try:
        data = json.load(open(FICHIER, encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    for decor, mesh, setid, groupes, bits in decors_concernes(entries, set(argv) or None):
        print(decor, mesh, {n: l for n, l in groupes.items()})
        found = relever(entries, decor, mesh, setid, groupes, bits)
        if found:
            data[mesh] = found
        else:
            data.pop(mesh, None)
    with open(FICHIER, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
    print("ecrit", FICHIER, len(data), "decor(s)")


if __name__ == "__main__":
    main(sys.argv[1:])
