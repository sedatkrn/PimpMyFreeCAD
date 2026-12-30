# -*- coding: utf-8 -*-
# Magic Loft along guides that turn back (U, ring): run with freecadcmd. Volumes are known from Pappus.
import math
import os
import sys

import FreeCAD as App
import Part
from FreeCAD import Vector as V

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import freecad  # noqa: E402
freecad.__path__.insert(0, os.path.join(ROOT, "freecad"))
for _k in [k for k in sys.modules if k.startswith("freecad.PimpMyFreeCAD")]:
    del sys.modules[_k]
from freecad.PimpMyFreeCAD import magicloft as ml  # noqa: E402

doc = App.newDocument("bend")
FAILED = []


def feature(shape):
    o = doc.addObject("Part::Feature", "p")
    o.Shape = shape
    return o, []


def case(name, profiles, guides, volume, bend=True):
    o = ml.make_part(doc, [feature(p) for p in profiles], [feature(g) for g in guides])
    sk = ml.prepare(o)
    s = None if isinstance(sk, str) else sk.solid()
    ok = s is not None and s.isValid() and (sk.bend is not None) == bend and abs(s.Volume / volume - 1) < 2e-3
    if ok:
        s.check(True)                                      # raises when the solid runs through itself
    print("%-28s %s" % (name, "ok" if ok else "FAILED %s" % (sk if s is None else s.Volume)), flush=True)
    if not ok:
        FAILED.append(name)


def at(deg, r, z=0.0):
    a = math.radians(deg)
    return V(r * math.cos(a), r * math.sin(a), z)


def arc(a, b, r, z=0.0):
    return Part.Arc(at(a, r, z), at((a + b) / 2.0, r, z), at(b, r, z)).toShape()


def disc(deg):
    return Part.Wire(Part.makeCircle(20, at(deg, 120), at(deg + 90, 1)))


def box(deg, r0, r1, z0, z1):
    p = [at(deg, r0, z0), at(deg, r1, z0), at(deg, r1, z1), at(deg, r0, z1)]
    return Part.Wire(Part.makePolygon(p + p[:1]))


def hollow(deg):
    return Part.Face([box(deg, 100, 140, 0, 60), box(deg, 110, 130, 10, 50)])


ring = math.pi * 400 * 120                                 # per radian
half = [arc(0, 180, 100), arc(0, 180, 100, 60)]
case("U, both guides inside", [box(0, 100, 140, 0, 60), box(180, 100, 140, 0, 60)], half, math.pi * 120 * 40 * 60)
case("U, hollow", [hollow(0), hollow(180)], half, math.pi * 120 * (40 * 60 - 20 * 40))
case("half ring, one guide", [disc(0), disc(180)], [arc(0, 180, 100)], ring * math.pi)
case("270 degrees", [disc(0), disc(270)], [arc(0, 270, 100)], ring * math.pi * 1.5)
case("three profiles, 300 degrees", [disc(0), disc(300), disc(150)], [arc(0, 300, 140)], ring * math.radians(300))
line = Part.makeLine(V(20, 0, 0), V(20, 200, 0))
flat = [Part.Wire(Part.makeCircle(20, V(0, y, 0), V(0, 1, 0))) for y in (0, 200)]
case("straight, as before", flat, [line], math.pi * 400 * 200, bend=False)
print("FAILED: %s" % FAILED if FAILED else "ALL OK")
