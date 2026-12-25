# -*- coding: utf-8 -*-
# Pimp My FreeCAD - test of Curve on Surface. Copyright (c) 2026 Sedat Kuran - MIT License
"""freecadcmd tests/fc_surfacecurve.py - curves laid on a cylinder, a wall of several faces, a sphere and a box."""
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import freecad  # noqa: E402

freecad.__path__.insert(0, os.path.join(ROOT, "freecad"))
import FreeCAD as App  # noqa: E402
import Part  # noqa: E402
from freecad.PimpMyFreeCAD import surfacecurve as sc  # noqa: E402

V = App.Vector
FAILED = []
doc = App.newDocument("t")


def check(name, ok, info=""):
    print("%-58s %s %s" % (name, "OK" if ok else "FAILED", info))
    if not ok:
        FAILED.append(name)


def sketch(geo, y):
    s = doc.addObject("Sketcher::SketchObject", "S")
    s.Placement = App.Placement(V(0, y, 0), App.Rotation(V(1, 0, 0), 90))
    for g in geo:
        s.addGeometry(g, False)
    doc.recompute()
    return s


def solid(shape):
    o = doc.addObject("Part::Feature", "B")
    o.Shape = shape
    return o


def off(o, b):
    return max(min(f.distToShape(Part.Vertex(p))[0] for f in b.Shape.Faces) for e in o.Shape.Edges for p in e.discretize(15))


def near(o, p):
    return o.Shape.distToShape(Part.Vertex(p))[0] < 1e-4


line = [Part.LineSegment(V(-20, 20, 0), V(25, 70, 0))]
cyl = solid(Part.makeCylinder(30, 100))
for y in (-60, -30, 0):
    s = sketch(line, y)
    o = sc.make(doc, [(s, [""])], [(cyl, [""])])
    doc.recompute()
    check("wrap, sketch at y=%g" % y, o.Mode == "Wrap" and abs(o.Shape.Length - s.Shape.Length) < 1e-5 and off(o, cyl) < 1e-5
          and all(near(o, V(30 * math.sin(x / 30.0), -30 * math.cos(x / 30.0), z)) for x, z in ((-20, 20), (25, 70))))
    o.Reversed = True
    doc.recompute()
    check("wrap, other side", all(near(o, V(30 * math.sin(x / 30.0), 30 * math.cos(x / 30.0), z)) for x, z in ((-20, 20), (25, 70))))
    o.Reversed, o.Mode = False, "Project"
    doc.recompute()
    check("project", near(o, V(25, -math.sqrt(900 - 625), 70)) and near(o, V(-20, -math.sqrt(500), 20)) and off(o, cyl) < 1e-5)

# slot: two flat faces and two half cylinders; the curve runs from face to face
slot = Part.makeBox(60, 40, 80, V(-30, -20, 0)).fuse([Part.makeCylinder(20, 80, V(x, 0, 0)) for x in (-30, 30)]).removeSplitter()
wall = solid(slot)
s = sketch([Part.LineSegment(V(-90, 10, 0), V(100, 70, 0))], -40)
o = sc.make(doc, [(s, [""])], [(wall, [""])])
doc.recompute()
rest = 100 - 30 - math.pi * 20
check("wrap round several faces", o.Mode == "Wrap" and abs(o.Shape.Length - s.Shape.Length) < 1e-5 and off(o, wall) < 1e-5
      and len(o.Shape.Wires) == 1 and near(o, V(30 - rest, 20, 70)), "%d edges" % len(o.Shape.Edges))

ball = solid(Part.makeSphere(40, V(0, 0, 50)))
s = sketch([Part.Circle(V(0, 50, 0), V(0, 0, 1), 20)], -60)
o = sc.make(doc, [(s, [""])], [(ball, [""])])
doc.recompute()
check("circle on a sphere", o.Mode == "Project" and o.Shape.isClosed() and off(o, ball) < 1e-5 and abs(o.Shape.Length - 40 * math.pi) < 1e-3)
box = solid(Part.makeBox(80, 40, 100, V(-40, -20, 0)))
s = sketch([Part.LineSegment(V(-100, 40, 0), V(100, 40, 0))], 0)
o = sc.make(doc, [(s, [""])], [(box, [""])])
doc.recompute()
check("line wider than a box: cut, with a note", abs(o.Shape.Length - 80) < 1e-3 and sc.N_CUT in o.Notes)
cyl.Shape = Part.makeCylinder(20, 100)
doc.recompute()
first = doc.getObject("CurveOnSurface")
first.Mode = "Wrap"
doc.recompute()
check("follows a changed solid", off(first, cyl) < 1e-5 and abs(first.Shape.Length - math.hypot(45, 50)) < 1e-5)
sk = first.Curves[0][0]                                     # the drawing itself changes: another end, then one line more
sk.movePoint(0, 2, V(-5, 60, 0)) if hasattr(sk, "movePoint") else sk.moveGeometry(0, 2, V(-5, 60, 0))
doc.recompute()
check("follows a changed line", near(first, V(20 * math.sin(-0.25), -20 * math.cos(-0.25), 60)) and off(first, cyl) < 1e-5
      and abs(first.Shape.Length - math.hypot(15, 40)) < 1e-4, "length %.4f" % first.Shape.Length)
sk.addGeometry(Part.Circle(V(0, 80, 0), V(0, 0, 1), 8), False)
doc.recompute()
check("follows an added circle", len(first.Shape.Wires) == 2 and abs(first.Shape.Length - math.hypot(15, 40) - 16 * math.pi) < 1e-3)


# the trace of a cut right through: closed when the sketch reaches across the solid
def trace(name, geo, y, body, length, wires=1, closed=True):
    k = sketch(geo, y)
    c = sc.make(doc, [(k, [""])], [(body, [""])])
    c.Mode = "Section"
    doc.recompute()
    good = "Invalid" not in c.State and len(c.Shape.Wires) == wires
    check("section: " + name, good and all(w.isClosed() == closed for w in c.Shape.Wires) and (sc.N_OPEN in c.Notes) != closed
          and off(c, body) < 1e-5 and abs(c.Shape.Length - length) < 0.02, "length %.4f" % c.Shape.Length)
    return k, c


flat = [Part.LineSegment(V(-100, 40, 0), V(100, 40, 0))]
k, c = trace("line wider than a box", flat, -60, box, 240)
trace("line exactly as wide as the box", [Part.LineSegment(V(-40, 40, 0), V(40, 40, 0))], 0, box, 240)
trace("line ending inside the box", [Part.LineSegment(V(-20, 40, 0), V(20, 40, 0))], 0, box, 80, 2, False)
trace("line half way into the box", [Part.LineSegment(V(-90, 40, 0), V(0, 40, 0))], 0, box, 120, 1, False)
trace("line across a cylinder", flat, -60, cyl, 40 * math.pi)
trace("line exactly as wide as the cylinder", [Part.LineSegment(V(-20, 40, 0), V(20, 40, 0))], 0, cyl, 40 * math.pi)
trace("line across a wall of several faces", flat, -60, wall, 120 + 40 * math.pi)
trace("circle: front and back", [Part.Circle(V(0, 50, 0), V(0, 0, 1), 20)], -60, box, 80 * math.pi, 2)
trace("line from top to bottom", [Part.LineSegment(V(0, -10, 0), V(0, 110, 0))], -60, box, 280)
arc = Part.ArcOfCircle(Part.Circle(V(0, 0, 0), V(0, 0, 1), 60), 0.1, math.pi - 0.1)
trace("arc across a box", [arc], 0, box, 80 + 4 * 60 * math.asin(40 / 60.0))
pts = [V(3 + 30 * math.cos(t), 30 * math.sin(t), math.sqrt(3600 - (3 + 30 * math.cos(t)) ** 2)) for t in
       (2 * math.pi * i / 5000 for i in range(5001))]
_, bow = trace("arc across a cylinder, smooth", [arc], 0, solid(Part.makeCylinder(30, 100, V(3, 0, 0))),
             sum((q - p).Length for p, q in zip(pts[:-1], pts[1:])))
check("section: no chains of short lines", all(getattr(e.Curve, "Degree", 3) > 1 for e in bow.Shape.Edges))
k.movePoint(0, 2, V(100, 60, 0)) if hasattr(k, "movePoint") else k.moveGeometry(0, 2, V(100, 60, 0))
doc.recompute()
check("section follows a changed line", c.Shape.isClosed() and abs(c.Shape.Length - 80 - 2 * 80 * math.hypot(1, 0.1)) < 1e-3)
print("FAILED: %s" % FAILED if FAILED else "ALL OK")
sys.stdout.flush()
os._exit(1 if FAILED else 0)
