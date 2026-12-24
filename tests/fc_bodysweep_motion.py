"""Test of the slider in the Body Sweep panel (bodysweep_motion.ToolMotion): the tool must be shown where the chosen method
really takes it. Run with FreeCAD's command line:
    freecadcmd tests/fc_bodysweep_motion.py
Every method sweeps the tool with every orientation, with and without a twist, on an open 3D path, on a level one and on a
closed one whose joint is far from the tool. Points of the tool, moved as the slider does, must lie in the swept solid; with
the wrong start point or the wrong turning direction they do not. A method that refuses the case is listed only."""
import importlib
import math
import os
import time

import numpy as np
import Part
from FreeCAD import Vector as V

PKG = os.environ.get("PMF_PACKAGE", "freecad.PimpMyFreeCAD")
bf = importlib.import_module(PKG + ".bodysweep_feature")
ToolMotion = importlib.import_module(PKG + ".bodysweep_motion").ToolMotion


def spline(pts, closed=False):
    c = Part.BSplineCurve()
    c.interpolate(pts, PeriodicFlag=closed)
    return c.toShape()


R = 40.0
wave = [V(R * math.cos(a), R * math.sin(a), 6 * math.sin(2 * a)) for a in np.linspace(0, 2 * math.pi, 24, endpoint=False)]
round_path = spline(wave, True)
open3d = spline([V(0, 0, 0), V(45, 6, -4), V(85, 34, 4), V(112, 78, 22)])
level = spline([V(0, 0, 0), V(40, 10, 0), V(80, -5, 0), V(120, 20, 0)])


def across(edge, s, r=4.0, h=12.0):
    """Cylinder across the path at the length s, off its middle so that a wrong turn shows."""
    t = edge.getParameterByLength(s)
    p, d = edge.valueAt(t), edge.tangentAt(t)
    u = (V(0, 0, 1) - d * d.z).normalize()
    return Part.makeCylinder(r, h, p - d * r * 1.02 - u * 3, u)


def fan(tool, n=24):
    v = tool.tessellate(0.2)[0]
    c = tool.CenterOfMass
    q = np.array([tuple(c + (p - c) * 0.97) for p in v])
    return q[np.linspace(0, len(q) - 1, min(n, len(q))).astype(int)]


# one direction for all methods: the same pose half way, whatever the method
for twist in (0.0, 90.0, -150.0):
    for orient in ("path", "z"):
        poses = [ToolMotion(across(open3d, 0.0), [open3d], orient, None, twist, m).at(0.5) for m in ("raytraced", "exact", "analytic")]
        for A, d in poses[1:]:
            assert np.abs(A - poses[0][0]).max() < 0.03, ("turning direction", orient, twist)
print("same direction in all methods", flush=True)

bad = []
for name, edge, s in (("open 3D", open3d, 0.0), ("level", level, 0.0), ("closed, joint far away", round_path, 0.38 * round_path.Length)):
    tool = across(edge, s)
    for method in os.environ.get("METHODS", "raytraced,exact,analytic").split(","):
        for orient in ("path", "z"):
            for twist in (0.0, 120.0):
                p = dict(method=method, orient=orient, twist_deg=twist, sec_tol=0.2, fit_tol=0.1)
                tag = "%-24s %-10s %-5s twist %3.0f" % (name, method, orient, twist)
                t0 = time.time()
                r = bf.compute(tool, [edge], None, dict(p))
                if isinstance(r, str) or "failed" in " ".join(bf.LAST_NOTES):
                    print(tag, " refused:", (r if isinstance(r, str) else bf.LAST_NOTES[0])[:90], flush=True)
                    continue
                m = ToolMotion(tool, [edge], orient, None, twist, method)
                assert m.jump == (edge is round_path and twist == 120.0), tag
                if m.jump:                                 # the motion itself does not close: nothing to compare with
                    print(tag, " the panel warns: the twist does not close", flush=True)
                    continue
                X, worst = fan(tool), 0.0
                for f in np.linspace(0, 1, 9):
                    A, d = m.at(f)
                    for x in X @ A.T + d:
                        q = V(*map(float, x))
                        if not r.isInside(q, 1e-6, True):
                            worst = max(worst, min(g.distToShape(Part.Vertex(q))[0] for g in r.Faces))
                ok = worst < 0.3
                print(tag, " %s  tool sticks out %.3f mm  (%.0f s)" % ("ok " if ok else "BAD", worst, time.time() - t0), flush=True)
                if not ok:
                    bad.append(tag)
assert not bad, bad
print("OK")
