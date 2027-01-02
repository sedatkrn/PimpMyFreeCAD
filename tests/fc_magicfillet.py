# -*- coding: utf-8 -*-
# Magic Fillet: run with freecadcmd. Volumes are compared with the exact cross section, names with a sketch on a later face.
import math
import os
import re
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

# a disc with a slot-shaped boss that touches the rim from inside: rim and foot on both sides in one fillet. The flat face runs
# out to nothing at two points; taken together OCCT gives "valid" solids with corners millimetres loose
disc = Part.makeCylinder(60, 40)
slot = Part.makeBox(70, 50, 30, V(-35, -25, 40)).fuse([Part.makeCylinder(25, 30, V(x_, 0, 40)) for x_ in (-35, 35)]).removeSplitter()
disc = disc.fuse(slot).removeSplitter().Solids[0]
flat = [i for i, e in enumerate(disc.Edges, 1) if abs(e.BoundBox.ZMin - 40) < 1e-6 and abs(e.BoundBox.ZMax - 40) < 1e-6]
rim = [i for i in flat if getattr(disc.Edges[i - 1].Curve, "Radius", 0) == 60]
foot = [i for i in flat if i not in rim]
doc, b, f = body(disc)
o = fillet(b, f, ["Edge%d" % i for i in rim + foot], 5.0)
loose = max(v.Tolerance for v in o.Shape.Vertexes)
check("disc and touching boss, both sides", good(o) and loose < 2.0, "%.1f mm3, loose %.2f" % (o.Shape.Volume - disc.Volume, loose))

# only the foot of that boss: the flat face is taken as if it went on, the fillet is trimmed by the wall of the disc
doc, b, f = body(disc)
o = fillet(b, f, ["Edge%d" % i for i in foot], 5.0)
top = max(math.hypot(v.X, v.Y) for v in o.Shape.Vertexes)
check("disc and touching boss, foot only", good(o) and top < 60 + 1e-4 and o.Shape.Volume > disc.Volume + 500, "%.1f mm3"
      % (o.Shape.Volume - disc.Volume))

# a triangular boss with its corners on the rim of a cylinder: the same rule, the corner is not squeezed
tri = Part.Face(Part.makePolygon([V(30 * math.cos(math.radians(t)), 30 * math.sin(math.radians(t)), 40) for t in (0, 120, 240, 0)]))
post = Part.makeCylinder(30, 40).fuse(tri.extrude(V(0, 0, 50))).removeSplitter().Solids[0]
feet = ["Edge%d" % i for i, e in enumerate(post.Edges, 1) if "Line" in e.Curve.TypeId and abs(e.BoundBox.ZMin - 40) < 1e-6
        and abs(e.BoundBox.ZMax - 40) < 1e-6]
doc, b, f = body(post)
o = fillet(b, f, feet, 3.0)
for r_ in (3.0, 7.37, 10.0):
    o.Radius = r_
    doc.recompute()
    out = max(math.hypot(v.X, v.Y) for v in o.Shape.Vertexes)
    check("triangle on the rim, %.2f mm" % r_, len(feet) == 3 and good(o) and out < 30 + 1e-4 and o.Shape.Volume > post.Volume, "%.1f mm3"
          % (o.Shape.Volume - post.Volume))

# the same on a cone, the boss leaning and tapered: the wall that trims rises along the slanted upright edges
low_ = [V(30 * math.cos(math.radians(t)), 30 * math.sin(math.radians(t)), 40) for t in (10, 120, 250)]
top_ = [V(p.x * 0.7 + 12, p.y * 0.7, 90) for p in low_]
lean = Part.makeCone(20, 30, 40).fuse(Part.makeLoft([Part.makePolygon(k + k[:1]) for k in (low_, top_)], True, True))
lean = lean.removeSplitter().Solids[0]
feet = ["Edge%d" % i for i, e in enumerate(lean.Edges, 1) if "Line" in e.Curve.TypeId and abs(e.BoundBox.ZMin - 40) < 1e-6
        and abs(e.BoundBox.ZMax - 40) < 1e-6]
doc, b, f = body(lean)
o = fillet(b, f, feet, 6.0)
check("leaning triangle on a cone", len(feet) == 3 and good(o) and o.Shape.Volume > lean.Volume, "%.1f mm3" % (o.Shape.Volume - lean.Volume))

# a strip exactly as wide as the radius, running smoothly into a rounded lip
lip = Part.makeBox(40, 10, 5)
lip = lip.makeFillet(1.0, [e for e in lip.Edges if all(abs(v.Y) < 1e-6 and abs(v.Z - 5) < 1e-6 for v in e.Vertexes)])
lip = lip.fuse(Part.makeBox(40, 3, 8, V(0, 1.6, 5))).removeSplitter().Solids[0]
doc, b, f = body(lip)
o = fillet(b, f, [edge(lip, (0, 1.6, 5), (40, 1.6, 5))], 0.6)
check("strip as wide as the radius", good(o) and near(o.Shape.Volume - lip.Volume, SQUARE * 0.36 * 40, 5e-3),
      "%.4f mm3" % (o.Shape.Volume - lip.Volume))

# the end of a thin wall that comes down on a rounded floor: both edges run out to nothing there, also at exactly half the width
floor_ = Part.makeBox(30, 40, 20)
floor_ = floor_.makeFillet(6.0, [e for e in floor_.Edges if all(abs(v.Y) < 1e-6 and abs(v.Z - 20) < 1e-6 for v in e.Vertexes)])
rib_ = Part.Face(Part.makePolygon([V(14, 0, 14), V(14, 0, 40), V(14, 30, 40), V(14, 30, 14), V(14, 0, 14)])).extrude(V(1.25, 0, 0))
wall_ = floor_.fuse(rib_).removeSplitter().Solids[0]
pair_ = ["Edge%d" % i for i, e in enumerate(wall_.Edges, 1) if "Line" in e.Curve.TypeId and abs(e.BoundBox.YMax) < 1e-6
         and e.BoundBox.ZLength > 20 and 13.9 < e.CenterOfMass.x < 15.3]
doc, b, f = body(wall_)
o = fillet(b, f, pair_, 0.62)
for r_ in (0.62, 0.625):
    o.Radius = r_
    doc.recompute()
    check("end of a thin wall, %.3f mm" % r_, len(pair_) == 2 and good(o) and o.Shape.Volume < wall_.Volume, "%.3f mm3"
          % (o.Shape.Volume - wall_.Volume))

# extended corner: a pocket inside the rounded corner does not matter while the ball still touches both faces somewhere
tray = Part.makeBox(40, 60, 20).cut(Part.makeBox(34, 50, 12, V(3, -1, 8)))
doc, b, f = body(tray)
o = fillet(b, f, [edge(tray, (40, 0, 0), (40, 0, 20))], 17.0)
solid_ = Part.makeBox(40, 60, 20)
solid_ = solid_.makeFillet(17.0, [e for e in solid_.Edges if all(abs(v.X - 40) < 1e-6 and abs(v.Y) < 1e-6 for v in e.Vertexes)])
check("corner larger than the wall of a pocket", good(o) and near(o.Shape.Volume, solid_.common(tray).Volume, 1e-6), "%.2f mm3"
      % (o.Shape.Volume - tray.Volume))

# the edge ends where a rounded floor runs into the front: the floor is extended into the wall and ends the fillet
block = Part.makeBox(30, 40, 50)
room = Part.Face(Part.makePolygon([V(-1, -1, 20), V(-1, 41, 20), V(-1, 41, 51), V(-1, -1, 51), V(-1, -1, 20)])).extrude(V(15, 0, 0))
shelf = block.cut(room)
shelf = shelf.makeFillet(4.0, [e for e in shelf.Edges if all(abs(v.Y) < 1e-6 and abs(v.Z - 20) < 1e-6 for v in e.Vertexes) and e.Length < 15])
shelf = shelf.removeSplitter().Solids[0]
doc, b, f = body(shelf)
o = fillet(b, f, [edge(shelf, (14, 0, 20), (14, 0, 50))], 6.0)
low_z = min(v.Z for e in o.Shape.Edges for v in e.Vertexes if 14.5 < v.X < 21 and v.Y < 1e-6)
check("rounded floor ends the fillet", good(o) and o.Shape.Volume < shelf.Volume and abs(low_z - 16) < 1e-3, "%.2f mm3, down to %.3f"
      % (o.Shape.Volume - shelf.Volume, low_z))

# the upright edges of the same triangle: floor and top are the planes where the fillet starts and ends, at any angle
stand = ["Edge%d" % i for i, e in enumerate(post.Edges, 1) if "Line" in e.Curve.TypeId and abs(e.Length - 50) < 1e-6
         and abs(e.BoundBox.ZMin - 40) < 1e-6]
doc, b, f = body(post)
o = fillet(b, f, stand, 2.0)
for r_ in (2.0, 6.0):
    o.Radius = r_
    doc.recompute()
    want = 3 * r_ ** 2 * (math.sqrt(3) - math.pi / 3) * 50
    check("upright edges of the triangle, %.0f mm" % r_, len(stand) == 3 and good(o) and near(post.Volume - o.Shape.Volume, want),
          "%.2f / %.2f mm3" % (post.Volume - o.Shape.Volume, want))

# the edge of a step ends at a plane with more of the body behind it: that part is not touched
tower = Part.makeBox(30, 20, 10).fuse(Part.makeBox(10, 20, 30, V(20, 10, 0))).removeSplitter().Solids[0]
front_ = edge(tower, (20, 10, 10), (20, 10, 30))
doc, b, f = body(tower)
o = fillet(b, f, [front_], 3.0)
check("material behind the end stays", good(o) and near(tower.Volume - o.Shape.Volume, SQUARE * 9 * 20), "%.3f mm3"
      % (tower.Volume - o.Shape.Volume))

# cutting planes: the fillet is made on one side of a plane, between two planes or outside them
doc, b, f = body(BOX)
o = fillet(b, f, [edge(BOX, (0, 0, 20), (40, 0, 20))], 5.0)
cuts = []
for x_ in (10.0, 25.0):
    p = b.newObject("PartDesign::Plane", "Cut")
    p.Placement = App.Placement(V(x_, 0, 0), App.Rotation(V(0, 0, 1), V(1, 0, 0)))
    cuts.append((p, ("",)))
for name, planes, other, long_ in (("one plane", cuts[:1], False, 30), ("one plane, other side", cuts[:1], True, 10),
                                   ("between two planes", cuts, False, 15), ("outside two planes", cuts, True, 25)):
    o.CutPlanes, o.CutOtherSide = planes, other
    doc.recompute()
    check("cutting planes: " + name, good(o) and near(BOX.Volume - o.Shape.Volume, SQUARE * 25 * long_))
o.CutPlanes, o.CutOtherSide = cuts, False
cuts[1][0].Placement = App.Placement(V(30, 0, 0), cuts[1][0].Placement.Rotation)
doc.recompute()
check("cutting planes: moved plane moves the fillet", good(o) and near(BOX.Volume - o.Shape.Volume, SQUARE * 25 * 20))
o.RadiusPoints = [V(0, 0.0, 2.0), V(0, 1.0, 6.0)]
doc.recompute()
ch_, law_, _m = mf.read(o)[0]
want = sum(law_(ch_.L * (k + 0.5) / 4000) ** 2 for k in range(4000)
           if 10 < ch_.at(ch_.L * (k + 0.5) / 4000)[0].x < 30) * SQUARE * ch_.L / 4000
check("cutting planes: changing radius stays the same", good(o) and near(BOX.Volume - o.Shape.Volume, want, 2e-3))
o.RadiusPoints = []
cuts[1][0].Placement = App.Placement(V(200, 0, 0), cuts[1][0].Placement.Rotation)
o.CutPlanes = cuts[1:]
doc.recompute()
check("cutting planes: nothing on this side is an error", "Invalid" in o.State)
doc, b, f = body(step)                                     # inner corner, a flat face of the body as the plane
o = fillet(b, f, [edge(step, (10, 0, 5), (10, 40, 5))], 4.0)
p = b.newObject("PartDesign::Plane", "Cut")
p.Placement = App.Placement(V(0, 10, 0), App.Rotation(V(0, 0, 1), V(0, 1, 0)))
back = next("Face%d" % i for i, x in enumerate(step.Faces, 1) if abs(x.CenterOfMass.y - 40) < 1e-6)
o.CutPlanes = [(p, ("",)), (f, (back,))]
doc.recompute()
check("cutting planes: inner corner, datum and face", good(o) and near(o.Shape.Volume - step.Volume, SQUARE * 16 * 30))

# only the selected segment: the smooth neighbours stay sharp, the cross section is known exactly
bar = Part.makeBox(60, 40, 30)
bar = bar.makeFillet(8.0, [e for e in bar.Edges if abs(e.BoundBox.ZMin - 30) < 1e-6 and e.BoundBox.XLength > 50]).removeSplitter().Solids[0]


def touching(shape, *p):
    return next("Edge%d" % i for i, e in enumerate(shape.Edges, 1) if e.distToShape(Part.Vertex(V(*p)))[0] < 1e-6)


def bend(r, turn, big):
    """What a fillet r takes from the edge of a round wall of radius big."""
    return SQUARE * r * r * (big - r * (10 - 3 * math.pi) / (12 - 3 * math.pi)) * turn


h_ = 8 * math.sin(math.pi / 4)
top_, arc_, side_ = touching(bar, 0, 20, 30), touching(bar, 0, 8 - h_, 22 + h_), touching(bar, 0, 0, 10)
doc, b, f = body(bar)
o = fillet(b, f, [top_], 2.0)
check("segment: off, whole chain", good(o) and near(bar.Volume - o.Shape.Volume, SQUARE * 4 * 68 + 2 * bend(2, math.pi / 2, 8)))
o.OnlySelected = True
doc.recompute()
check("segment: straight edge alone", good(o) and near(bar.Volume - o.Shape.Volume, SQUARE * 4 * 24))
mf.change_edges(o, add=[arc_])
doc.recompute()
check("segment: with its arc", good(o) and near(bar.Volume - o.Shape.Volume, SQUARE * 4 * 24 + bend(2, math.pi / 2, 8)))
mf.change_edges(o, add=[side_], remove=[arc_])
doc.recompute()
check("segment: two edges with a gap", good(o) and near(bar.Volume - o.Shape.Volume, SQUARE * 4 * 46))


def rolled(shape, r):
    """What a fillet r along the whole line x = 0, z = 30 takes from the shape, straight from a prism and a cylinder."""
    prism = Part.makeBox(r, 400, r, V(0, -200, 30 - r))
    return shape.common(prism.cut(Part.makeCylinder(r, 400, V(r, -200, 30 - r), V(0, 1, 0)))).Volume


mf.change_edges(o, remove=[side_])
o.Extended = True
for r_ in (2.0, 12.48):
    o.Radius = r_
    doc.recompute()
    check("extended segment cuts the sides too, %g mm" % r_, good(o) and near(bar.Volume - o.Shape.Volume, rolled(bar, r_)))
walled = bar.fuse(Part.makeBox(60, 10, 50, V(0, -10, 0))).removeSplitter().Solids[0]
doc, b, f = body(walled)
o = fillet(b, f, [touching(walled, 0, 20, 30)], 4.0)
o.OnlySelected = o.Extended = True
doc.recompute()
check("extended segment stops at a wall", good(o) and near(walled.Volume - o.Shape.Volume, rolled(bar, 4.0)))
# a pocket whose flat wall is split by two lines: the fillet runs on over them
pit = Part.makeBox(60, 40, 20).cut(Part.makeBox(40, 20, 5, V(10, 10, 15)))
pit = pit.generalFuse([Part.makeLine(V(10, y_, 15), V(10, y_, 20)) for y_ in (13.0, 27.0)])[0].Solids[0]
walls = [x for x in pit.Faces if abs(x.CenterOfMass.x - 10) < 1e-6 and x.BoundBox.XLength < 1e-6]
corner_ = [touching(pit, 10, y_, 17.5) for y_ in (10, 30)]
doc, b, f = body(pit)
o = fillet(b, f, corner_, 2.0)
for r_ in (2.0, 6.0, 9.5):
    o.Radius = r_
    doc.recompute()
    check("pocket wall split by lines, %g mm" % r_, len(walls) == 3 and good(o)
          and near(o.Shape.Volume - pit.Volume, 2 * SQUARE * r_ * r_ * 5), "%.3f mm3" % (o.Shape.Volume - pit.Volume))

# a thick head on a thin web: the web's face runs out to nothing between two walls at one end and stops at a hole at the other
def on(c_, r_, a_):
    return V(c_[0] + r_ * math.cos(math.radians(a_)), c_[1] + r_ * math.sin(math.radians(a_)), 0)


def bow(c_, r_, a_, b_):
    return Part.Arc(on(c_, r_, a_), on(c_, r_, (a_ + b_) / 2), on(c_, r_, b_)).toShape()


def line_(a_, b_):
    return Part.makeLine(a_, b_)


mid_ = (44 * math.cos(math.radians(262)), 44 * math.sin(math.radians(262)))
neck = (75 * math.cos(math.radians(200)), 75 * math.sin(math.radians(200)))
low = -90.0
p_, q_, edge_ = on(mid_, 14, -20), on((0, 0), 30, -10), on(neck, 45, low)
head = Part.Face(Part.Wire([bow((0, 0), 30, 200, 262), bow(mid_, 14, 82, -20), line_(p_, V(p_.x - 4, -75, 0)),
                            line_(V(p_.x - 4, -75, 0), V(p_.x + 16, -75, 0)), line_(V(p_.x + 16, -75, 0), q_),
                            bow((0, 0), 30, -10, 200)])).extrude(V(0, 0, 14))
web = Part.Face(Part.Wire([bow(neck, 45, 20, low), line_(edge_, V(p_.x + 16, -75, 0)), line_(V(p_.x + 16, -75, 0), q_),
                           bow((0, 0), 30, -10, 200)])).extrude(V(0, 0, 5)).translated(V(0, 0, 4.5))
for name, hole in (("open end", None), ("hole at the end", Part.makeCylinder(13, 30, V(mid_[0] + 4, mid_[1] - 3, 0)))):
    part = head.fuse([web if hole is None else web.cut(hole.cut(head)), Part.makeBox(110, 18, 40, V(-70, -91, -10))]).removeSplitter().Solids[0]
    green = next("Edge%d" % i for i, e in enumerate(part.Edges, 1) if abs(e.BoundBox.ZMax - 9.5) < 1e-6 and e.BoundBox.ZLength < 1e-6
                 and "Circle" in e.Curve.TypeId and abs(e.Curve.Radius - 30) < 1e-6)
    doc, b, f = body(part)
    o = fillet(b, f, [green], 1.0)
    for r_ in (1.0, 3.0):
        o.Radius = r_
        doc.recompute()
        got = o.Shape.Volume - part.Volume
        whole_ = SQUARE * r_ * r_ * mf.read(o)[0][0].L
        check("thick head on a web, %s, %g mm" % (name, r_), good(o) and 0.6 * whole_ < got < 1.1 * whole_, "%.2f of %.2f mm3" % (got, whole_))
slot_ = Part.Face(Part.Wire([Part.Arc(V(0, -10, 0), V(-10, 0, 0), V(0, 10, 0)).toShape(), Part.makeLine(V(0, 10, 0), V(30, 10, 0)),
                             Part.Arc(V(30, 10, 0), V(40, 0, 0), V(30, -10, 0)).toShape(),
                             Part.makeLine(V(30, -10, 0), V(0, -10, 0))])).extrude(V(0, 0, 12))
doc, b, f = body(slot_)
o = fillet(b, f, [touching(slot_, -10, 0, 12)], 3.0)
o.OnlySelected = True
doc.recompute()
check("segment: half circle", good(o) and near(slot_.Volume - o.Shape.Volume, bend(3, math.pi, 10)))
mf.change_edges(o, add=[touching(slot_, 15, 10, 12), touching(slot_, 40, 0, 12)])
doc.recompute()
check("segment: three of four, a full turn", good(o) and near(slot_.Volume - o.Shape.Volume, 2 * bend(3, math.pi, 10) + SQUARE * 9 * 30))

# names with cutting planes: the rounded face and its flat ends keep theirs while planes, radius and body change
doc = App.newDocument("names")
b = doc.addObject("PartDesign::Body", "Body")
box = b.newObject("PartDesign::AdditiveBox", "Box")
box.Length, box.Width, box.Height = 40, 30, 20
cuts = []
for x_ in (10.0, 25.0):
    p = b.newObject("PartDesign::Plane", "Cut")
    p.Placement = App.Placement(V(x_, 0, 0), App.Rotation(V(0, 0, 1), V(1, 0, 0)))
    cuts.append((p, ("",)))
b.Tip = box
doc.recompute()
o = fillet(b, box, [edge(box.Shape, (0, 0, 20), (40, 0, 20))], 5.0)


def who():
    """What the names stand for: {name: kind of face and its plane or side}."""
    out = {}
    for i, x in enumerate(o.Shape.Faces, 1):
        c = x.CenterOfMass
        kind = "round %s" % (c.x > 17) if "Plane" not in x.Surface.TypeId else next(
            ("end %d" % k for k, (q, _s) in enumerate(cuts) if x.Area < 30 and abs(c.x - q.Placement.Base.x) < 1e-6), "side")
        out[re.sub(r";:H[0-9a-f]+(:[0-9a-f]+)?", "", o.Shape.getElementMappedName("Face%d" % i))] = kind
    return out


named = any(o.Shape.getElementMappedName("Face%d" % i) for i in range(1, len(o.Shape.Faces) + 1))
if not named:
    print("FreeCAD 1.0 / 1.1: mapShapes gives no names there, name test skipped")
for other in (False, True) if named else ():
    seen = []
    for r_, a_, c_, wide in ((5.0, 10.0, 25.0, 30), (2.0, 10.0, 25.0, 30), (5.0, 14.0, 32.0, 30), (5.0, 10.0, 25.0, 55)):
        o.Radius, o.CutPlanes, o.CutOtherSide, box.Width = r_, cuts, other, wide
        for (q, _s), v_ in zip(cuts, (a_, c_)):
            q.Placement = App.Placement(V(v_, 0, 0), q.Placement.Rotation)
        doc.recompute()
        seen.append(who() if good(o) else None)
    check("cutting planes: names stay, %s" % ("outside" if other else "between"),
          all(x is not None and x == seen[0] and len(x) == len(o.Shape.Faces) and "" not in x for x in seen), "" if seen[0] == seen[-1] else str(seen))

# the calculation runs in a process of its own: when that dies, FreeCAD stays and the job is done again
from freecad.PimpMyFreeCAD.magicfillet_worker import client  # noqa: E402
if client.off:
    print("no freecadcmd next to this Python: the calculation runs inside FreeCAD, process test skipped")
else:
    c = mf.chains(BOX, [int(edge(BOX, (0, 0, 20), (40, 0, 20))[4:]) - 1])
    want = [(ch, mf.Law(ch, [], 4.0)) for ch in c]
    client.start(BOX, want)
    while client.job["way"] is None:                       # wait until it is working, then end it as a crash would
        client.poll()
        if client.job is None:
            break
    if client.proc is not None:
        client.proc.kill()
    res = client.wait() if client.job is not None else None
    check("process dies: FreeCAD stays", client.job is None and not client.off, "" if res is None else str(res[1]))
    got = mf._solved(BOX, [(ch, mf.Law(ch, [], 4.5)) for ch in c])[0]
    check("next radius after that", got is not None and near(BOX.Volume - got[0].Volume, SQUARE * 4.5 ** 2 * 40))

# a fillet as tall as the wall: edges closer than 0.005 mm are one edge
for r_ in (4.997, 5.0, 5.003):
    box_ = Part.makeBox(60, 40, 20).cut(Part.makeBox(40, 20, 5, V(10, 10, 15)))
    d_, b_, f_ = body(box_)
    o_ = fillet(b_, f_, [edge(box_, (10, 10, 15), (50, 10, 15))], r_)
    check("pocket 5 mm deep, radius %g: exact, no sliver" % r_,
          good(o_) and near(o_.Shape.Volume - box_.Volume, 25 * (1 - math.pi / 4) * 40, 1e-5) and min(e.Length for e in o_.Shape.Edges) > 1)
    App.closeDocument(d_.Name)

print("FAILED: %s" % FAILED if FAILED else "all ok")
for d in list(App.listDocuments()):
    App.closeDocument(d)
sys.stdout.flush()
if FAILED:
    os._exit(1)
