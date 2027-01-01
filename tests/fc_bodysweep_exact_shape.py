# Body Sweep, Exact: small and curved tools on a 3D path, against a count of points that lie in the moving tool (issue #11).
# run: freecadcmd tests/fc_bodysweep_exact_shape.py
import math
import os
import sys
import time

import numpy as np

import FreeCAD as App
import Part

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from freecad.PimpMyFreeCAD import bodysweep_check as bc  # noqa: E402
from freecad.PimpMyFreeCAD import bodysweep_feature as bf  # noqa: E402
from freecad.PimpMyFreeCAD.bodysweep_motion import ToolMotion  # noqa: E402

V = App.Vector
c = Part.BSplineCurve()
c.buildFromPolesMultsKnots([V(0, 0, 0), V(1.6259, 1.2, -1.3392), V(4.224, 1.9236, -0.3566), V(7.6355, 1.303, 1.015), V(9.2242, 0.519, 0.7309),
                            V(10, 0, 0)], [4, 1, 1, 4], [0.0, 5.3522, 7.918, 10.7919], False, 3)
curve = [c.toShape()]
line = [Part.makeLine(V(0, 0, 0), V(3, 0, 1))]


def turned(*edges):
    s = Part.Face(Part.Wire(list(edges))).revolve(V(0, 0, 0), V(0, 0, 1), 360)
    s = s.Solids[0] if s.Solids else Part.Solid(s)
    return s if s.Volume > 0 else Part.Solid(s.reversed())


def arc(a, b, d):
    return Part.Arc(V(*a), V(*b), V(*d)).toShape()


box = Part.makeBox(1, 1.2, 0.8, V(-0.5, -0.6, -0.4))
apple = turned(arc((0, 0, 0), (0.5177, 0, 0.1842), (0, 0, 0.3684)), Part.makeLine(V(0, 0, 0.3684), V(0, 0, 0)))
spindle = turned(arc((0, 0, -1.5), (1, 0, 0), (0, 0, 1.5)), Part.makeLine(V(0, 0, 1.5), V(0, 0, -1.5)))
bullet = turned(arc((1, 0, 0), (0.8, 0, 1.2), (0, 0, 2)), Part.makeLine(V(0, 0, 2), V(0, 0, -1)), Part.makeLine(V(0, 0, -1), V(1, 0, -1)),
                Part.makeLine(V(1, 0, -1), V(1, 0, 0)))
far = [Part.makeLine(V(0, 0, 0), V(20, 0, 0))]
CASES = [("ball, curve", Part.makeSphere(0.5), curve), ("ball, line", Part.makeSphere(0.5), line), ("turned, curve", apple, curve),
         ("turned, line", apple, line), ("rounded box, curve", box.makeFillet(0.15, box.Edges).Solids[0], curve),
         ("cylinder, curve", Part.makeCylinder(0.3, 0.8, V(0, 0, -0.4)), curve), ("spindle", spindle, far), ("bullet", bullet, far)]
bad = 0
for name, tool, path in CASES:
    m = ToolMotion(tool, path)
    inside = bc.Inside(bc._mesh(tool, (0.01,)))
    poses = [m._frame(x) for x in np.linspace(0, m.L, 300)]
    r = tool.BoundBox.DiagonalLength
    P = np.array([p for p, _M in poses])
    lo, hi = P.min(0) - r, P.max(0) + r
    X = lo + np.random.default_rng(1).random((40000, 3)) * (hi - lo)
    hit = np.zeros(len(X), bool)
    for p, M in poses:
        j = np.nonzero(~hit & (((X - p) ** 2).sum(1) < r * r * 1.01))[0]
        hit[j[inside((X[j] - p) @ M @ m.M0.T + m.p0)]] = True
    t0 = time.time()
    s = bf.compute(tool, path, None, dict(method="exact", orient="path", twist_deg=0.0, sec_tol=0.02, fit_tol=0.02))
    if isinstance(s, str):
        print("%-20s FAILED %s" % (name, s))
        bad += 1
        continue
    got = bc.Inside(bc._mesh(s, (0.005,)))(X)
    miss, more = float((hit & ~got).sum()) / hit.sum(), float((got & ~hit).sum()) / hit.sum()
    ok = s.isValid() and len(s.Solids) == 1 and miss < 0.03 and more < 0.03
    if name.startswith("ball"):
        ok = ok and abs(s.Volume / (math.pi * 0.25 * m.L + math.pi / 6) - 1) < 2e-3
    bad += not ok
    print("%-20s %s missing %.3f, excess %.3f, %d solids, %d faces, %.1f s" % (name, "ok    " if ok else "FAILED", miss, more, len(s.Solids), len(s.Faces), time.time() - t0))
print("OK" if not bad else "FAILED: %d" % bad)
sys.stdout.flush()
os._exit(1 if bad else 0)
