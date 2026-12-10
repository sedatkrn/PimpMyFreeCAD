# -*- coding: utf-8 -*-
"""Validate prototypes/analytic/pda_bodysweep_revolve.py on the `donen_kumsaati` scene.

Run inside FreeCAD (macro / execute_code) with the document open:
    Sketch   : closed profile of the hourglass (w along Z, r along X)
    BSpline  : 3-D path, starting at the tool axis (path start = origin = bottom centre)

The reference volume is an independent Monte Carlo estimate that never builds a B-rep:
poses of the rigid tool are placed every `stride` samples of the path and a point is
"inside" if it is inside any pose. Overlapping sampling cubes are weighted by 1/count.

Known bias of the reference: with a tilted tool the union of discrete poses leaves a
saw-tooth on the top/bottom faces; the volume is under-counted by about
    0.5 * ds * |a.T| * (area of top face + area of bottom face)
(ds = pose spacing). Use stride=1 (ds ~ 0.55 mm) and add that correction.
"""
import sys
import numpy as np
from scipy.spatial import cKDTree
import FreeCAD as App

sys.path.insert(0, __file__.rsplit("tests", 1)[0] + "prototypes/analytic") if "__file__" in globals() else None
import pda_bodysweep_revolve as rv

PROFILE = [(0, 0), (0, 110), (60, 74), (120, 110), (120, 0)]     # (w, r), axis-rim-...-rim-axis
R_OF_W = lambda w: 74 + 0.6 * np.abs(w - 60)                      # hourglass radius function


def mc_volume(P, F, stride=1, n_samples=500000, seeds=range(6), H=165.0):
    idx = np.arange(0, len(P), stride)
    tp = cKDTree(P[idx])
    vals = []
    for seed in seeds:
        rng = np.random.default_rng(seed)
        j = rng.integers(0, len(idx), n_samples)
        X = P[idx[j]] + rng.uniform(-H, H, (n_samples, 3))
        ts = cKDTree(X)
        cnt = np.zeros(n_samples, int)
        ins = np.zeros(n_samples, bool)
        for k, hit in enumerate(tp.query_ball_tree(ts, H, p=np.inf)):
            if not hit:
                continue
            hit = np.array(hit)
            cnt[hit] += 1
            d = X[hit] - P[idx[k]]
            a = F[idx[k], 2]
            w = d @ a
            rho = np.linalg.norm(d - w[:, None] * a, axis=1)
            ins[hit] |= (w > 0) & (w < 120) & (rho < R_OF_W(w))
        vals.append((ins / np.maximum(cnt, 1)) * len(idx) * (2 * H) ** 3)
    v = np.concatenate(vals)
    return v.mean(), v.std() / np.sqrt(len(v))


if __name__ == "__main__" or True:
    doc = App.ActiveDocument
    edge = doc.BSpline.Shape.Edges[0]
    sol = rv.sweep_revolved(edge, PROFILE, overlap=10.0, n_s=451)
    print("valid", sol.isValid(), "solids", len(sol.Solids), "faces", len(sol.Faces), "volume", sol.Volume)
    P, T, s = rv.sample_path(edge)
    F, W, kappa = rv.rmf_frames(P, T, s)
    print("min curvature radius %.1f mm" % (1.0 / kappa.max()))
    v, err = mc_volume(P, F)
    print("Monte Carlo (stride 1): %.0f +/- %.0f" % (v, err))
