"""Body Sweep: turned tools standing square on a flat path (bodysweep_level): corners, bends tighter than the tool, free-form
fillets; and bodysweep_check. Run:  freecadcmd tests/fc_bodysweep_level.py   Prints OK or raises.

The result's surface is compared with the path widened by the tool's radius at that height."""
import math
import os
import sys
import time

import numpy as np
import Part
from FreeCAD import Matrix, Vector as V

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from freecad.PimpMyFreeCAD import bodysweep_check as bc  # noqa: E402
from freecad.PimpMyFreeCAD import bodysweep_feature as bf  # noqa: E402
from freecad.PimpMyFreeCAD.bodysweep_centred import _profile  # noqa: E402


def turned(pts):
    es = [Part.Arc(V(a[0], 0, a[1]), V(b[2], 0, b[3]), V(b[0], 0, b[1])).toShape() if len(b) == 4 else
          Part.makeLine(V(a[0], 0, a[1]), V(b[0], 0, b[1])) for a, b in zip(pts, pts[1:] + pts[:1])]
    s = Part.Face(Part.Wire(es)).revolve(V(), V(0, 0, 1), 360).Solids[0]
    if s.Volume < 0:
        s.reverse()
    return s


def lines(*p):
    return [Part.makeLine(V(*a, 0), V(*b, 0)) for a, b in zip(p, p[1:])]


def curve(*p):
    b = Part.BSplineCurve()
    b.interpolate([V(*q, 0) for q in p])
    return [b.toShape()]


def rounded(p, r):
    P = [V(*q, 0) for q in p]
    out, cur = [], P[0]
    for a, b, d in zip(P, P[1:], P[2:]):
        u, w = (a - b).normalize(), (d - b).normalize()
        h = u.getAngle(w) / 2
        p0, p1 = b + u * (r / math.tan(h)), b + w * (r / math.tan(h))
        out += [Part.makeLine(cur, p0), Part.Arc(p0, b + (u + w).normalize() * (r / math.sin(h) - r), p1).toShape()]
        cur = p1
    return out + [Part.makeLine(cur, P[-1])]


q = math.sqrt(0.5)
screw = turned([(0, 0), (30.77, 0), (30.77, 17.16), (18.22, 26.17), (18.22, 66.8), (0, 66.8)])
neck = screw.makeFillet(5, [e for e in screw.Edges if e.Length > 100 and abs(e.BoundBox.ZMin - 26.17) < 1e-3])
screw = neck.makeFillet(9, [e for e in neck.Edges if e.Length > 100 and abs(e.BoundBox.ZMax) < 1e-3]).Solids[0]
TOOLS = {"screw head": screw, "ball end": turned([(0, -10), (10, 0, 10 * q, -10 * q), (10, 30), (0, 30)]),
         "V end": turned([(0, -10), (12, 2), (12, 30), (0, 30)]), "hourglass": turned([(0, -20), (20, -20), (8, 0), (20, 20), (0, 20)])}
Z = [(0, 0), (120, 0), (120, 100), (260, 100), (200, 220)]
PATHS = {"corners": lines(*Z), "round corners 5": rounded(Z, 5), "round corners 10": rounded(Z, 10),
         "tight curve": curve((0, 0), (70, 45), (90, -40), (170, 30), (260, 0)),
         "line and arcs": [Part.makeLine(V(0, 0, 0), V(182, 0, 0)), Part.Arc(V(182, 0, 0), V(220, -16, 0), V(236, -54, 0)).toShape()]}
TILT = Matrix(.8, 0, .6, 30, .36, .8, -.48, -20, -.48, .6, .64, 15)


def error(shape, tool, edges):
    pos, ax, pieces = _profile(tool)
    prof = np.vstack([w.at(np.linspace(0, 1, 120)) for w in pieces])
    A, B = prof[:-1], prof[1:] - prof[:-1]
    l2 = np.maximum((B * B).sum(1), 1e-30)
    D = np.vstack([[tuple(x) for x in e.discretize(max(3, int(e.Length / 0.02)))] for e in edges])
    rng = np.random.default_rng(1)
    worst = 0.0
    for f in shape.Faces:
        u0, u1, v0, v1 = f.ParameterRange
        X = [f.valueAt(rng.uniform(u0, u1), rng.uniform(v0, v1)) for _ in range(12)]
        for x in X if type(f.Surface).__name__ == "BSplineSurface" else []:
            x = np.array(tuple(x))
            d = x - D
            d = d - (d @ ax)[:, None] * ax
            p = np.array([math.sqrt((d * d).sum(1).min()), (x - pos) @ ax])
            t = np.clip(((p - A) * B).sum(1) / l2, 0, 1)
            worst = max(worst, math.sqrt(((p - A - t[:, None] * B) ** 2).sum(1).min()))
    return worst


P = dict(method="analytic", orient="path", twist_deg=0.0, sec_tol=0.05, fit_tol=0.05)
for pn, path in PATHS.items():
    for tn, tool in TOOLS.items():
        t, e = tool, path
        if tn == "ball end":                               # any plane
            t = tool.copy()
            t.transformShape(TILT)
            e = [x.copy() for x in path]
            for x in e:
                x.transformShape(TILT)
        t0 = time.time()
        r = bf.compute(t, e, None, dict(P))
        if isinstance(r, str):
            raise AssertionError((pn, tn, r))
        w = error(r, t, e)
        print("%-17s %-11s %3d faces  %.4f mm  %.1f s" % (pn, tn, len(r.Faces), w, time.time() - t0), flush=True)
        if not r.isValid() or len(r.Solids) != 1 or w > 0.01:
            raise AssertionError((pn, tn, r.isValid(), w))
# what does not fit is refused, not guessed
r = bf.compute(TOOLS["hourglass"], lines((0, 0), (150, 0), (150, 18), (0, 18)), None, dict(P, method="analytic"))
print("a path that runs over itself:", r if isinstance(r, str) else "made by the layers, %d faces" % len(r.Faces))

# the check: the true sweep passes, one with a piece missing or too much does not
tool = Part.makeBox(20, 20, 20, V(-10, -10, -10))
good = Part.makeBox(220, 20, 20, V(-10, -10, -10))


def pose(s):
    return np.eye(3), np.array([s, 0.0, 0.0])


for name, s, ok in (("true", good, True), ("hollow", good.cut(Part.makeBox(30, 10, 10, V(80, 2, 2))).Solids[0], False),
                    ("lump", good.fuse(Part.makeBox(20, 20, 8, V(90, -10, 5))).Solids[0], False)):
    b = bc.wrong(tool, s, pose, 200.0)
    print("check, %s: %s" % (name, b))
    if (b is None) != ok:
        raise AssertionError((name, b))
print("OK")
