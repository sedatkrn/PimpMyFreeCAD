# -*- coding: utf-8 -*-
# Rail Pipe along a drawn path, also with sharp corners: run with freecadcmd. Volumes are section times length of its centre.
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
from freecad.PimpMyFreeCAD import railpipe as rp  # noqa: E402

doc = App.newDocument("path")
FAILED = []


def feature(shape):
    o = doc.addObject("Part::Feature", "p")
    o.Shape = shape
    return o


def case(name, start, end, path, volume=None, planes=None, fails=False, **props):
    face = "Face1" if start.Faces else None
    o = rp.make_part(doc, (feature(start), face), None if end is None else (feature(end), None), (feature(path), []))
    for k, v in props.items():
        setattr(o, k, v)
    s = rp.build_tool(o)
    if isinstance(s, str) or fails:
        ok = fails and isinstance(s, str)
    else:
        ok = s.isValid() and len(s.Solids) == 1 and (volume is None or abs(s.Volume / volume - 1) < 5e-4) and \
            (planes is None or sum(f.Surface.TypeId == "Part::GeomPlane" for f in s.Faces) == planes)
        s.check(True)                                      # raises when the solid runs through itself
    print("%-30s %s" % (name, "ok" if ok else "FAILED %s" % (s if isinstance(s, str) else s.Volume)), flush=True)
    if not ok:
        FAILED.append(name)


def lines(*p):
    return Part.makePolygon([V(*x) for x in p])


def at(deg, r):
    return V(r * math.cos(math.radians(deg)), r * math.sin(math.radians(deg)), 0)


def disc(deg):
    return Part.Wire(Part.makeCircle(20, at(deg, 120), at(deg + 90, 1)))


pi = math.pi
round_ = Part.Wire(Part.makeCircle(20))
square = lines((-20, -20, 0), (20, -20, 0), (20, 20, 0), (-20, 20, 0), (-20, -20, 0))
beside = lines((0, -20, 0), (40, -20, 0), (40, 20, 0), (0, 20, 0), (0, -20, 0))
L = lines((0, 0, 0), (0, 0, 200), (200, 0, 200))
elbow = [Part.Arc(at(0, r), at(45, r), at(90, r)).toShape() for r in (100, 120)]
bent = Part.Wire([Part.makeLine(V(0, 0, 0), V(0, 0, 100)),
                  Part.Arc(V(0, 0, 100), V(50 - 50 * math.cos(pi / 4), 0, 100 + 50 * math.sin(pi / 4)), V(50, 0, 150)).toShape(),
                  Part.makeLine(V(50, 0, 150), V(200, 0, 150))])
case("elbow, path in the centre", disc(0), disc(90), elbow[1], pi * 400 * 60 * pi)
case("elbow, path on the edge", disc(0), disc(90), elbow[0], pi * 400 * 60 * pi)
case("elbow, one profile", disc(0), None, elbow[1], pi * 400 * 60 * pi)
case("elbow, half the size at the end", disc(0), None, elbow[1], EndScale=0.5)
case("line, arc, line", round_, None, bent, pi * 400 * (250 + 25 * pi))
case("line, arc, line, square", square, None, bent, 1600 * (250 + 25 * pi), planes=12)
case("corner, round", round_, None, L, pi * 400 * 400)
case("corner, square", square, None, L, 1600 * 400, planes=10)
case("corner, path on the edge", beside, None, L, 1600 * 360, planes=10)
case("corner, 135 degrees", square, None, lines((0, 0, 0), (0, 0, 300), (200, 0, 100)), 1600 * (300 + 200 * 2 ** .5))
case("corners in space", round_, None, lines((0, 0, 0), (0, 0, 200), (200, 0, 200), (200, 150, 200), (350, 150, 300)),
     pi * 400 * (550 + math.hypot(150, 100)))
case("corner, square to round", square, Part.Wire(Part.makeCircle(15, V(200, 0, 200), V(1, 0, 0))), L)
case("corner, with a hole", Part.Face([square, Part.Wire(Part.makeCircle(10))]), None, L, (1600 - pi * 100) * 400)
case("corner, hollow", square, None, L, (1600 - 34 ** 2) * 400, Shell=True, WallThickness=3)
case("closed path", round_, None, Part.makeCircle(100), fails=True)
case("too short for the profile", round_, None, lines((0, 0, 0), (0, 0, 200), (25, 0, 200), (25, 0, 0)), fails=True)
case("turns back", round_, None, lines((0, 0, 0), (0, 0, 200), (20, 0, 0)), fails=True)
print("FAILED: %s" % FAILED if FAILED else "ALL OK")
