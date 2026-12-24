# Body Sweep, Exact and Ray-traced: the ends are part of the solid (no fused half tool, no seam across a round end).
# run: freecadcmd tests/fc_bodysweep_ends.py
import math
import os
import sys
import time

import FreeCAD as App
import Part

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from freecad.PimpMyFreeCAD import bodysweep_feature as bf  # noqa: E402

V = App.Vector
c = Part.BSplineCurve()
c.interpolate([V(0, 0, 0), V(45, 6, -4), V(85, 34, 4), V(112, 78, 22)])
path = [c.toShape()]
o, t = path[0].valueAt(0), path[0].tangentAt(0)
s = V(0, 0, 1).cross(t).normalize()
u = t.cross(s)
M = App.Matrix(t.x, s.x, u.x, o.x, t.y, s.y, u.y, o.y, t.z, s.z, u.z, o.z, 0, 0, 0, 1)


def put(sh):
    q = sh.copy()
    q.transformShape(M)
    return q


box = Part.makeBox(10, 12, 8, V(-5, -6, -4))
helix = [e.translated(V(0, 0, 10)) for e in Part.makeHelix(6, 3, 30).Edges]
CASES = [  # name, tool, path, orientation, twist, faces
    ("cam follower", Part.makeCylinder(3, 4, V(28, 0, 10), V(1, 0, 0)), helix, "z", 0, 6),
    ("standing cylinder", put(Part.makeCylinder(5, 16, V(0, 0, -8))), path, "path", 0, 6),
    ("standing cylinder", put(Part.makeCylinder(5, 16, V(0, 0, -8))), path, "path", 90, 6),
    ("box", put(box), path, "path", 0, 6),
    ("box", put(box), path, "path", 90, 6),
    ("ball", put(Part.makeSphere(5)), path, "path", 0, 3),
    ("rounded box", put(box.makeFillet(1.5, box.Edges).Solids[0]), path, "path", 0, 26),
]
bad = 0
for name, tool, edges, orient, tw, n in CASES:
    for method in ("exact", "raytraced"):
        t0 = time.time()
        r = bf.compute(tool, edges, None, dict(method=method, orient=orient, twist_deg=tw))
        ok = not isinstance(r, str) and r.isValid() and len(r.Solids) == 1 and len(r.Faces) == n
        if ok:      # the tool lies inside at the start (a shade smaller: OCC trips over faces lying on each other)
            q = tool.copy()
            q.scale(0.97, tool.CenterOfMass)
            ok = abs(q.common(r).Volume - q.Volume) < 1e-3 * q.Volume
        bad += not ok
        print("%-18s %-9s twist %3d  %s  %s faces  %.1f s" % (name, method, tw, "ok  " if ok else "FAIL",
              r if isinstance(r, str) else len(r.Faces), time.time() - t0), flush=True)
print("OK" if not bad else "%d FAILED" % bad)
