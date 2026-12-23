"""Evaluation des courbes de synchro labiale du jeu (FUN_00aa1770 : segment d'Hermite borne a [0, 1])."""
import numpy as np


def courbe_valeurs(segments, t):
    t = np.asarray(t, dtype=np.float64)
    v = np.zeros_like(t)
    for t0, t1, v0, v1, m0, m1 in segments:
        k = (t >= t0) & (t <= t1)
        u = (t[k] - t0) / ((t1 - t0) or 1)
        d = v0 - v1
        v[k] = np.clip((((2 * d + m1 + m0) * u + (-m1 - 2 * m0 - 3 * d)) * u + m0) * u + v0, 0, 1)
    return v
