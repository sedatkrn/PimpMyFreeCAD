# -*- coding: utf-8 -*-
# Magic Fillet: run with freecadcmd. Volumes are compared with the exact cross section, names with a sketch on a later face.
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
from freecad.PimpMyFreeCAD import magicfillet as mf  # noqa: E402

FAILED = []


def check(name, good, info=""):
    print("%-58s %s  %s" % (name, "ok" if good else "FAILED", info))
    if not good:
        FAILED.append(name)


def near(a, b, tol=1e-3):
    return abs(a - b) <= tol * max(abs(b), 1.0)


def body(shape):
    doc = App.newDocument("fillet")
    b = doc.addObject("PartDesign::Body", "Body")
    f = b.newObject("PartDesign::Feature", "Base")
    f.Shape = shape
    b.Tip = f
    doc.recompute()
    return doc, b, f


def edge(shape, *points):
    """Name of the edge that has all the points as its ends."""
    for i, e in enumerate(shape.Edges, 1):
        if all(any(v.Point.distanceToPoint(V(*p)) < 1e-6 for v in e.Vertexes) for p in points):
            return "Edge%d" % i
    raise ValueError(points)


def fillet(b, f, names, r, points=()):
    o = mf.make(b, f, names, r)
    if points:
        o.RadiusPoints = [V(*p) for p in points]
    b.Document.recompute()
    return o


def good(o):
    return "Invalid" not in o.State and mf.clean(o.Shape)[1]


BOX = Part.makeBox(40, 30, 20)
SQUARE = 1.0 - math.pi / 4                                 # what a fillet of radius 1 takes from a square corner

# one radius, and a radius that changes from 2 to 6
doc, b, f = body(BOX)
o = fillet(b, f, [edge(BOX, (0, 0, 20), (40, 0, 20))], 5.0)
check("one radius", good(o) and near(BOX.Volume - o.Shape.Volume, SQUARE * 25 * 40))
o.RadiusPoints = [V(0, 0.0, 2.0), V(0, 1.0, 6.0)]
doc.recompute()
check("changing radius", good(o) and SQUARE * 4 * 40 < BOX.Volume - o.Shape.Volume < SQUARE * 36 * 40)

# two edges facing each other: half the width is a half circle, more is a ridge
doc, b, f = body(BOX)
two = [edge(BOX, (0, 0, 20), (40, 0, 20)), edge(BOX, (0, 30, 20), (40, 30, 20))]
o = fillet(b, f, two, 15.0)
check("opposite edges, half circle", good(o) and near(BOX.Volume - o.Shape.Volume, 2 * SQUARE * 225 * 40))
o.Radius = 18.0
doc.recompute()
check("opposite edges, ridge", good(o) and o.Shape.BoundBox.ZMax < 20.0 - 1e-3, "%.3f" % o.Shape.BoundBox.ZMax)

# a wall 10 high: up to 10 the ball touches wall and floor, above it the top edge of the wall stays where it is
step = Part.makeBox(60, 40, 5).fuse(Part.makeBox(10, 40, 15)).removeSplitter().Solids[0]
foot = edge(step, (10, 0, 5), (10, 40, 5))
doc, b, f = body(step)
c = mf.chains(f.Shape, [int(foot[4:]) - 1])
check("largest smooth radius", near(mf.largest(f.Shape, c), 10.0))
o = fillet(b, f, [foot], 10.0)
check("exactly the height of the wall", good(o) and near(o.Shape.Volume - step.Volume, SQUARE * 100 * 40, 2e-3))
o.Radius = 25.0
doc.recompute()
x = math.sqrt(2 * 25.0 * 10 - 100)                         # where the ball meets the floor
a = math.atan2(x, 15.0)
area = 10 * x / 2 - (25.0 ** 2 * a / 2 - 25.0 ** 2 * math.sin(a) / 2)
check("larger than the wall, edge kept", good(o) and near(o.Shape.Volume - step.Volume, area * 40, 2e-3))
check("top edge still there", any(e.Length > 39.99 and all(abs(v.X - 10) < 1e-6 and abs(v.Z - 15) < 1e-6 for v in e.Vertexes)
                                  for e in o.Shape.Edges))

# the wall runs smoothly into its own fillet: the ball rolls on, no burr
wall = Part.makeBox(10, 40, 15)
wall = wall.makeFillet(6.0, [e for e in wall.Edges if all(abs(v.X - 10) < 1e-6 and abs(v.Z - 15) < 1e-6 for v in e.Vertexes)])
soft = Part.makeBox(60, 40, 5).fuse(wall).removeSplitter().Solids[0]
doc, b, f = body(soft)
o = fillet(b, f, [edge(soft, (10, 0, 5), (10, 40, 5))], 5.0)
sharp = []
for e in o.Shape.Edges:
    F = o.Shape.ancestorsOfType(e, Part.Face)
    p = e.valueAt(sum(e.ParameterRange) / 2)
    if len(F) == 2 and 9 < p.x < 20 and 5.5 < p.z < 14 and 1 < p.y < 39:
        n = [g.normalAt(*g.Surface.parameter(p)) for g in F]
        sharp += [e] if n[0].getAngle(n[1]) > 0.03 else []
check("wall that ends smoothly", good(o) and not sharp, "%d sharp" % len(sharp))

# patterns copy the fillet
plate = Part.makeBox(100, 30, 5)
rib = Part.makeBox(4, 30, 10, V(8, 0, 5))
for kind in ("Linear", "Polar"):
    doc = App.newDocument("pattern")
    b = doc.addObject("PartDesign::Body", "Body")
    f = b.newObject("PartDesign::Feature", "Base")
    f.Shape = plate if kind == "Linear" else Part.makeCylinder(60, 5)
    b.Tip = f
    box = b.newObject("PartDesign::AdditiveBox", "Rib")
    box.Length, box.Width, box.Height = (4, 30, 10) if kind == "Linear" else (30, 6, 10)
    box.Placement.Base = V(8, 0, 5) if kind == "Linear" else V(20, -3, 5)
    doc.recompute()
    s = box.Shape
    foot = edge(s, (12, 0, 5), (12, 30, 5)) if kind == "Linear" else edge(s, (20, 3, 5), (50, 3, 5))
    o = fillet(b, box, [foot], 3.0)
    before = o.Shape.Volume
    more = before - f.Shape.Volume
    p = b.newObject("PartDesign::%sPattern" % kind, "Pattern")
    p.Originals = [box, o]
    if kind == "Linear":
        p.Direction = (b.Origin.OriginFeatures[0], [""])
        p.Length, p.Occurrences = 60, 4
    else:
        p.Axis = (b.Origin.OriginFeatures[2], [""])
        p.Angle, p.Occurrences = 360, 4
    b.Tip = p
    doc.recompute()
    check("%s Pattern of a rib and its fillet" % kind, good(o) and "Invalid" not in p.State and mf.clean(p.Shape)[1]
          and near(p.Shape.Volume - f.Shape.Volume, 4 * more, 1e-4), "%.2f / %.2f" % (p.Shape.Volume - f.Shape.Volume, 4 * more))

# names: a later fillet stays on its edge when the pad below grows
doc = App.newDocument("names")
b = doc.addObject("PartDesign::Body", "Body")
pad = b.newObject("PartDesign::AdditiveBox", "Pad")
pad.Length, pad.Width, pad.Height = 40, 30, 20
doc.recompute()
o = fillet(b, pad, [edge(pad.Shape, (0, 0, 20), (40, 0, 20))], 3.0)
late = b.newObject("PartDesign::Chamfer", "Late")
late.Base = (o, [edge(o.Shape, (0, 30, 0), (0, 30, 20))])
late.Size = 2
doc.recompute()
pad.Length, pad.Width = 55, 36
doc.recompute()
loss = 55 * 36 * 20 - late.Shape.Volume
check("later step stays on its edge", "Invalid" not in late.State and near(loss, SQUARE * 9 * 55 + 2 * 20, 1e-3), "%.3f" % loss)

print("FAILED: %s" % FAILED if FAILED else "all ok")
for d in list(App.listDocuments()):
    App.closeDocument(d)
if FAILED:
    os._exit(1)
