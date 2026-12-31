"""Phares avant des vehicules (logiciel, 2026-12-28) : ou ils sont sur chaque modele, pour y accrocher un projecteur (vue3d.html).

Le jeu ne pose des phares (point _sp_coplight_headlamp, effet rph_light_car_headlamp) que sur 9 vehicules : voitures de police, du
detective, pompiers, ambulance, SWAT ; et ce n'est qu'une lueur, elle n'eclaire rien. Leur place est lue dans le modele. Pour les
autres, PLACES : centre des phares MESURE sur une vue de face de chaque modele (metres, repere du modele, avant = -y), a 4 cm devant
la vitre. Compare aux points du jeu la ou il y en a : 9 cm d'ecart au plus en hauteur, 4 cm sur le cote. Modele inconnu (mod) :
place DEDUITE de sa largeur et de son avant.
Pas de phares pour les voitures de la ville en maquette (set_mincity, p_..._min01) : ce sont des betes animees (jusqu'a une dizaine
par scene, 8 lumieres au plus), ni pour les voitures posees comme objets du decor.
"""
import math, struct
import numpy as np

POINT_DU_JEU = "_sp_coplight_headlamp"
DEVANT = 0.04                       # m devant la vitre : la voiture ne coupe pas sa propre lumiere
PLONGEE = math.radians(3)           # feux de croisement, choisi a l'oeil
PLACES = {
    "p_car_1900_std": [[-0.402, -2.258, 0.959], [0.416, -2.258, 0.959]],
    "p_car_1924_chrysler6": [[-0.539, -2.986, 0.995], [0.548, -2.986, 0.995]],
    "p_car_1930_airflow": [[-0.443, -3.089, 0.732], [0.443, -3.089, 0.732]],
    "p_car_1940_jeep": [[-0.489, -2.452, 0.995], [0.466, -2.439, 0.995]],
    "p_car_1940_pol": [[-0.707, -2.98, 0.8], [0.716, -2.98, 0.8]],
    "p_car_1940_std": [[-0.707, -2.98, 0.8], [0.716, -2.98, 0.8]],
    "p_car_1940_tax": [[-0.707, -2.98, 0.8], [0.716, -2.98, 0.8]],
    "p_car_1948_t_c": [[-0.78, -3.137, 0.977], [0.789, -3.137, 0.977]],
    "p_car_1950_pol": [[-0.811, -3.088, 0.941], [0.82, -3.087, 0.941]],
    "p_car_1950_std": [[-0.811, -3.088, 0.941], [0.82, -3.087, 0.941]],
    "p_car_1950_tax": [[-0.811, -3.088, 0.941], [0.82, -3.087, 0.941]],
    "p_car_1957_300c": [[-0.802, -3.125, 0.955], [0.798, -3.125, 0.955]],
    "p_car_1960_300f": [[-0.816, -3.047, 0.823], [0.83, -3.047, 0.823]],
    "p_car_1960_pol": [[-0.866, -3.21, 0.845], [0.875, -3.21, 0.845]],
    "p_car_1960_std": [[-0.866, -3.211, 0.845], [0.875, -3.211, 0.845]],
    "p_car_1960_tax": [[-0.866, -3.211, 0.845], [0.875, -3.211, 0.845]],
    "p_car_1960_sprt": [[-0.802, -3.043, 0.918], [0.834, -3.052, 0.918]],
    "p_car_1970_cordoba": [[-0.739, -3.099, 0.905], [0.77, -3.099, 0.905]],
    "p_car_1970_limo_blk": [[-0.684, -3.487, 0.705], [0.498, -3.487, 0.705]],
    "p_car_1970_limo_pnk": [[-0.684, -3.487, 0.705], [0.498, -3.487, 0.705]],
    "p_car_1970_limo_wht": [[-0.684, -3.487, 0.705], [0.498, -3.487, 0.705]],
    "p_car_1970_pol": [[-0.77, -3.252, 0.909], [0.775, -3.252, 0.909]],
    "p_car_1970_std": [[-0.77, -3.255, 0.909], [0.775, -3.256, 0.909]],
    "p_car_1970_tax": [[-0.77, -3.255, 0.909], [0.775, -3.255, 0.909]],
    "p_car_1980_std": [[-0.52, -2.875, 0.795], [0.525, -2.876, 0.795]],
    "p_car_1986_lebaron": [[-0.643, -3.071, 0.873], [0.661, -3.071, 0.873]],
    "p_car_1990_pt_conv": [[-0.77, -2.498, 0.786], [0.707, -2.499, 0.786]],
    "p_car_1990_ptcruiser": [[-0.743, -2.481, 0.777], [0.757, -2.48, 0.777]],
    "p_car_1990_sprt": [[-0.757, -2.824, 0.855], [0.766, -2.824, 0.855]],
    "p_car_2000_300": [[-0.666, -2.818, 0.841], [0.684, -2.816, 0.841]],
    "p_car_2000_cfire_coupe": [[-0.63, -3.03, 0.823], [0.63, -3.026, 0.823]],
    "p_car_2000_cfiresrt6": [[-0.63, -3.03, 0.823], [0.63, -3.026, 0.823]],
    "p_car_2000_crycfire": [[-0.625, -3.01, 0.814], [0.625, -3.009, 0.814]],
    "p_car_2000_cryaspen": [[-0.793, -2.432, 0.891], [0.766, -2.443, 0.891]],
    "p_car_2000_crytc": [[-0.611, -2.333, 0.818], [0.652, -2.317, 0.818]],
    "p_car_2000_det": [[-0.639, -3.123, 0.745], [0.634, -3.123, 0.745]],
    "p_car_2000_pol": [[-0.639, -3.123, 0.745], [0.634, -3.123, 0.745]],
    "p_car_2000_std": [[-0.639, -3.123, 0.745], [0.634, -3.123, 0.745]],
    "p_car_2000_tax": [[-0.639, -3.123, 0.745], [0.634, -3.123, 0.745]],
    "p_car_2000_firepower": [[-0.811, -3.538, 0.914], [0.825, -3.533, 0.914]],
    "p_car_2000_me412": [[-0.766, -2.674, 0.932], [0.789, -2.672, 0.932]],
    "p_car_2000_pacifica": [[-0.634, -2.648, 0.827], [0.661, -2.643, 0.827]],
    "p_car_2000_srt8": [[-0.666, -2.818, 0.85], [0.675, -2.817, 0.85]],
    "p_car_2010_sprt": [[-0.484, -3.277, 0.423], [0.516, -3.274, 0.423]],
    "p_stuntcar": [[-0.707, -3.178, 0.814], [0.83, -3.178, 0.814]],
    "p_van_delivery": [[-0.543, -0.819, 0.814], [0.539, -0.82, 0.814]],
    "p_van_ambulance": [[-0.543, -0.819, 0.814], [0.539, -0.82, 0.814]],
    "p_van_fire": [[-0.543, -0.819, 0.814], [0.539, -0.82, 0.814]],
    "p_van_swat": [[-0.543, -0.93, 0.814], [0.539, -0.921, 0.814]],
}
_VUS = {}


def _devine(mesh, entries, f):
    """Modele sans mesure : phares aux 2/3 de la demi-largeur, a mi-hauteur de l'avant ; None si ce n'est pas une voiture."""
    import acteurs
    (x0, y0), (x1, y1) = f["boite"]
    if not 1.3 < x1 - x0 < 3.2 or not 2.5 < y1 - y0 < 14:
        return None
    _, lots, index, _, _ = acteurs.prop_nodes(mesh, entries)
    corps = np.concatenate([b["positions"] for b, i in zip(lots, index) if i == f["noeud"]])
    z = 0.4 * float(min(corps[:, 2].max(), 2.2)) + 0.12
    out = []
    for s in (-1, 1):
        x = (x0 + x1) / 2 + s * 0.34 * (x1 - x0)
        pres = corps[(abs(corps[:, 0] - x) < 0.2) & (abs(corps[:, 2] - z) < 0.25)]
        out.append([x, float(pres[:, 1].min()) if len(pres) else y0, z])
    return [[x, y - DEVANT, z] for x, y, z in out]


def phares(mesh, entries):
    """{points : [gauche, droit], axe} dans le repere du modele ; None sans phares (helicoptere, navette, diligence, autre objet)."""
    import effets, vehicules_crees
    mesh = mesh.lower()
    if mesh not in _VUS:
        out = None
        try:
            f = vehicules_crees.fiche(mesh, entries)
            if f and f["coque"] in ("carbody", "vanbody"):
                # Les fourgons ont deux phares l'un sur l'autre de chaque cote : un seul projecteur, au milieu.
                lus = [p[9:12] for p in effets.sp_points(mesh, entries, POINT_DU_JEU)]
                cotes = [[p for p in lus if p[0] < 0], [p for p in lus if p[0] >= 0]]
                if all(cotes):
                    points = [[sum(p[i] for p in c) / len(c) - (DEVANT if i == 1 else 0) for i in range(3)] for c in cotes]
                else:
                    points = PLACES.get(mesh[:-4]) or PLACES.get(mesh[:-4].replace("_rig", ""))
                    if points and abs(points[0][1] - f["boite"][0][1]) > 0.6:
                        points = None       # modele d'un mod qui remplace celui du jeu, d'une autre taille
                    points = points or _devine(mesh, entries, f)
                if points:
                    out = {"points": [[round(float(v), 3) for v in p] for p in points], "axe": [0, round(-math.cos(PLONGEE), 4), round(-math.sin(PLONGEE), 4)]}
        except (KeyError, ValueError, IndexError, TypeError, struct.error):
            out = None
        _VUS[mesh] = out
    return _VUS[mesh]
