"""Body Sweep: turned tools the path runs through, also with rounded edges (bodysweep_centred), and the Exact and Ray-traced
methods with a rounded edge. Run:  freecadcmd tests/fc_bodysweep_centred.py   Prints OK or raises.

Every point of the result's surface must lie on the surface of the tool at the pose that reaches furthest: its distance to the
moving tool is measured against the tool's own profile."""
import math
import os
import sys
import time

import numpy as np
import Part
from FreeCAD import Matrix, Vector as V

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from freecad.PimpMyFreeCAD import bodysweep_analytic3d as a3  # noqa: E402
from freecad.PimpMyFreeCAD import bodysweep_feature as bf  # noqa: E402

can = Part.makeCylinder(20, 90, V(0, 0, -45))
rim = [e for e in can.Edges if e.Curve.TypeId == "Part::GeomCircle"]
TOOLS = {"rounded": can.makeFillet(5, rim).Solids[0], "chamfered": can.makeChamfer(5, rim).Solids[0], "sharp": can}


def curve(*pts):
    b = Part.BSplineCurve()
    b.interpolate([V(*p) for p in pts])
    return b.toShape()


PATHS = {"planar": (curve((0, 0, 45), (0, 150, 62), (0, 300, 116), (0, 450, 133)), V(0, 0, 1)),
         "arc": (Part.Arc(V(0, 0, 0), V(100 * math.sin(.6), 100 - 100 * math.cos(.6), 0),
                          V(100 * math.sin(1.2), 100 - 100 * math.cos(1.2), 0)).toShape(), V(0, 1, 0)),
         "3D": (curve((0, 0, 0), (150, 30, 50), (330, 190, -20), (520, 220, 150)), V(0, 0, 1))}


def outside(X, kind):
    """Signed distance of tool points (r, h) to the profile (negative inside)."""
    q = np.stack([np.abs(X[..., 0]), np.abs(X[..., 1])], -1)
    c = 0.0 if kind != "rounded" else 5.0
    d = q - [20 - c, 45 - c]
    s = np.linalg.norm(np.maximum(d, 0), axis=-1) + np.minimum(d.max(-1), 0) - c
    if kind == "chamfered":
        s = np.maximum(s, (q.sum(-1) - 60) / math.sqrt(2))
    return s


def error(shape, path, a, kind):
    rng = np.random.default_rng(1)
    X = []
    for f in shape.Faces:
        u0, u1, v0, v1 = f.ParameterRange
        X += [tuple(f.valueAt(rng.uniform(u0, u1), rng.uniform(v0, v1))) for _ in range(40)]
    X = np.array(X)
    F0 = path.frame(0.0)[1]
    a = F0.T @ a
    best = np.full(len(X), np.inf)
    for t in np.array_split(np.linspace(0, path.L, int(path.L / 0.05)), 100):
        P, T, U, W = path.frames(t)
        D = X[None] - P[:, None]
        h = np.einsum("tni,ti->tn", D, a[1] * U + a[2] * W)
        r = np.sqrt(np.maximum((D ** 2).sum(-1) - h * h, 0))
        best = np.minimum(best, outside(np.stack([r, h], -1), kind).min(0))
    return float(np.abs(best).max())


for pn, (e, up) in PATHS.items():
    o, t = e.valueAt(e.FirstParameter), e.tangentAt(e.FirstParameter)
    up = (up - t * (up * t)).normalize()
    y = up.cross(t)
    for tn, tool in TOOLS.items():
        q = tool.copy()
        q.transformShape(Matrix(t.x, y.x, up.x, o.x, t.y, y.y, up.y, o.y, t.z, y.z, up.z, o.z))
        for m, tol, n in (("analytic", 0.05, 6 if tn == "sharp" else 14),) + (
                (("exact", 0.2, 14), ("raytraced", 0.25, 14)) if (pn, tn) == ("planar", "rounded") else ()):
            t0 = time.time()
            r = bf.compute(q, [e], None, dict(method=m, orient="path", twist_deg=0.0, sec_tol=0.05, fit_tol=0.05))
            if isinstance(r, str):
                raise AssertionError((pn, tn, m, r))
            err = error(r, a3.Path([e], np.array(tuple(o))), np.array(tuple(up)), tn)
            print("%-7s %-10s %-10s %2d faces  %.4f mm  %.1f s" % (pn, tn, m, len(r.Faces), err, time.time() - t0), flush=True)
            if not r.isValid() or len(r.Solids) != 1 or len(r.Faces) != n or err > tol:
                raise AssertionError((pn, tn, m, r.isValid(), len(r.Faces), err))
print("OK")
