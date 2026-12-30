# -*- coding: utf-8 -*-
# Body Sweep, Analytic, balls: run with freecadcmd. A point lies in the sweep exactly when it is nearer to the path than the radius.
import os
import random
import sys

import Part
from FreeCAD import Vector as V

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import freecad  # noqa: E402
freecad.__path__.insert(0, os.path.join(ROOT, "freecad"))
for _k in [k for k in sys.modules if k.startswith("freecad.PimpMyFreeCAD")]:
    del sys.modules[_k]
from freecad.PimpMyFreeCAD import bodysweep_feature as bf  # noqa: E402

FAILED = []


def lines(*p):
    return [Part.makeLine(V(*a), V(*b)) for a, b in zip(p[:-1], p[1:])]


def wrong(s, r, edges, n=200):
    w, b, bad, m = Part.Compound(edges), s.BoundBox, 0, 0
    random.seed(1)
    while m < n:
        p = V(random.uniform(b.XMin, b.XMax), random.uniform(b.YMin, b.YMax), random.uniform(b.ZMin, b.ZMax))
        d = w.distToShape(Part.Vertex(p))[0]
        if d > 1.6 * r or abs(d - r) < 2e-3 * r:
            continue
        m += 1
        bad += s.isInside(p, 1e-6, True) != (d < r)
    return bad


def case(name, edges, at=(0, 0, 0), on=True, fails=False, **k):
    p = dict(method="analytic", orient="path", twist_deg=0.0, sec_tol=0.02, fit_tol=0.02, offset=0.0, join="Round")
    p.update(k)
    s = bf.compute(Part.makeSphere(0.5, V(*at)), edges, None, p)
    if isinstance(s, str) or fails:
        ok = fails and isinstance(s, str)
    else:
        ok = s.isValid() and len(s.Solids) == 1 and (not on or wrong(s, 0.5 + p["offset"], edges) == 0)
    print("%-26s %s" % (name, "ok" if ok else "FAILED: %s" % s), flush=True)
    if not ok:
        FAILED.append(name)


def spline(pts, closed=False):
    b = Part.BSplineCurve()
    b.interpolate(Points=[V(*p) for p in pts], PeriodicFlag=closed)
    return [b.toShape()]


for shape in (Part.makeSphere(1), Part.makeCone(1, 0, 2)):         # degenerated edges: "Discretization of edge failed"
    bf._geo_key(shape)
print("keys of a ball and a cone  ok")
free = spline([(0, 0, 0), (4, 1.6, -0.7), (7, 0.5, 0.6), (10, 0, 0)])
ring = [Part.makeCircle(4, V(-4, 0, 0))]
helix = Part.makeHelix(3, 9, 4).Edges
case("line", lines((0, 0, 0), (4, -3, 0)))
case("3D spline", free)
case("twist", free, twist_deg=90.0)
case("World Z", free, orient="z")
case("offset", free, offset=0.1)
case("helix", helix, at=tuple(helix[0].valueAt(helix[0].FirstParameter)))
case("corner", lines((0, 0, 0), (5, 0, 0), (5, 5, 0)))
case("3D corners", lines((0, 0, 0), (5, 0, 0), (5, 5, 0), (5, 5, 5), (9, 8, 5)))
case("circle", ring)
case("closed 3D spline", spline([(0, 0, 0), (5, 2, 1), (8, 7, -1), (2, 9, 2), (-3, 4, 1)], True))
case("closed square", lines((0, 0, 0), (5, 0, 0), (5, 5, 0), (0, 5, 0), (0, 0, 0)), at=(2.5, 0, 0))
case("beside the path", free, at=(0, 0.3, 0.2), on=False)
case("beside the path, twist", free, at=(0, 0.3, 0.2), on=False, twist_deg=180.0)
case("beside a circle", ring, at=(0.3, 0, 0.2), on=False)
case("bend tighter than the ball", [Part.Arc(V(0, 0, 0), V(0.3, 0.3, 0), V(0.6, 0, 0)).toShape()], fails=True)
print("FAILED: %s" % FAILED if FAILED else "ALL OK")
