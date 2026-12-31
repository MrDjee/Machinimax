"""Catalogue du jeu (catalogue.json) : choix des accessoires et liste des coupes."""
import json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOGUE = json.load(open(os.path.join(HERE, "catalogue.json"), encoding="utf-8"))
# Ordre des modeles d'un accessoire dans UN decor (propre au logiciel, demande de l'utilisateur le 2026-11-15) :
# decor -> {categorie : modeles mis en tete, dans cet ordre}. Le premier est le choix par defaut (liste de l'atelier,
# vue) ; les autres modeles du jeu suivent. set_diner : le telephone mural moderne (bleu, p_wallphone_tz4a), comme
# celui du decor (wallphone_tz4) qu'il remplace dans les scenes du figurant phone_chat (hide_2), puis le demode et l'ancien.
ORDRE_ACCESSOIRES = {"set_diner": {"phone_wall": ["p_phone_wall_3.msh", "p_phone_wall_2.msh", "p_phone_wall_1.msh"]}}


# Choix ajoutes par le logiciel a un accessoire (demande de l'utilisateur le 2026-12-28) : categorie -> [(valeur, cle du
# libelle)]. Valeur "<modele>|<variante>" : le modele, sans son morceau a choix (acteurs.MORCEAUX_A_CHOIX) ; modele du jeu
# seul : son libelle, plus clair que le nom du fichier.
VARIANTES_ACCESSOIRES = {"ramp_roadworks": [("p_ramp_roadworks.msh", "atelier.avec_tremplin"), ("p_ramp_roadworks.msh|sans_tremplin", "atelier.sans_tremplin")]}


def prop_options(meta, decor=None):
    """Modeles possibles d'un accessoire (categorie meta), dans l'ordre du jeu, sauf exception ORDRE_ACCESSOIRES du decor."""
    options = list(CATALOGUE["accessoires"].get(meta.lower(), []))
    first = [o for o in ORDRE_ACCESSOIRES.get((decor or "").lower(), {}).get(meta.lower(), []) if o in options]
    return first + [o for o in options if o not in first]


def hair_list():
    """Le jeu numerote les coiffures : hommes puis femmes, chacun par ordre alphabetique."""
    hair = [h for h in CATALOGUE["coiffures"] if re.fullmatch(r"hair_\d\ds_[mf]\d+(_nr)?\.msh", h)]
    return sorted(hair, key=lambda h: (re.search(r"_([mf])\d", h).group(1) == "f", h))
