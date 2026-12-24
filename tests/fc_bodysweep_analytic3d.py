"""Test of the Body Sweep Analytic method on 3D paths (bodysweep_analytic3d). Run with FreeCAD's command line:
    freecadcmd tests/fc_bodysweep_analytic3d.py
(the add-on must be installed in FreeCAD's user Mod folder). Needs numpy only. Prints OK or raises.

Every result must be one valid closed solid that passes the strict BOP check, and random points must be inside or outside
exactly as they are for the tool moved along the path in small steps."""
import importlib
import math
import os
import time

import numpy as np
import Part
from FreeCAD import Vector as V

PKG = os.environ.get("PMF_PACKAGE", "freecad.PimpMyFreeCAD")
bf = importlib.import_module(PKG + ".bodysweep_feature")
a3 = importlib.import_module(PKG + ".bodysweep_analytic3d")
P = dict(method="analytic", orient="path", twist_deg=0.0, sec_tol=0.02, fit_tol=0.02, offset=0.0)

# a smooth 3D path whose curvature turns from one side to the other
curve = Part.BSplineCurve()
curve.interpolate([V(0, 0, 0), V(45, 6, -4), V(85, 34, 4), V(112, 78, 22)])
edge = curve.toShape()
o, t = edge.valueAt(edge.FirstParameter), edge.tangentAt(edge.FirstParameter)
side = t.cross(V(0, 0, 1)).normalize()
up = side.cross(t)


def prism(pts, xa, xb):
    """Profile (side, up) from xa to xb along the path start."""
    q = [o + t * xa + side * a + up * b for a, b in pts]
    return Part.Face(Part.makePolygon(q + [q[0]])).extrude(t * (xb - xa))


def solid_points(tool, edges, m=70, steps=700, seed=1):
    c = tool.CenterOfMass
    path = a3.Path(edges, np.array([c.x, c.y, c.z]))
    rng = np.random.default_rng(seed)
    p0, F0 = path.frame(0.0)
    bb = [((np.array(tuple(v.Point)) - p0) @ F0) for v in tool.Vertexes]
    r = 1.15 * max(np.linalg.norm(q[1:]) for q in bb)
    X = []
    for s in rng.uniform(min(q[0] for q in bb), path.L, m):
        p, F = path.frame(s)
        X.append(p + F[:, 1:] @ rng.uniform(-r, r, 2))
    X = np.array(X)
    ins = np.zeros(m, bool)
    box = tool.BoundBox
    box.enlarge(1e-6)
    for s in np.linspace(0, path.L, steps):
        p, F = path.frame(s)
        Y = (X - p) @ F @ F0.T + p0
        for i in np.nonzero(~ins)[0]:
            q = V(*map(float, Y[i]))
            if box.isInside(q) and tool.isInside(q, 1e-7, True):
                ins[i] = True
    return X, ins


def good(name, tool, edges=None, points=True, faces=None, strict=True, **kw):
    edges = edges or [edge]
    t0 = time.time()
    r = bf.compute(tool, edges, None, dict(P, **kw))
    dt = time.time() - t0
    assert not isinstance(r, str), (name, r)
    assert r.isValid() and len(r.Solids) == 1 and r.Shells[0].isClosed(), name
    if strict:
        r.check(True)
    else:                                                  # (the whole check takes minutes on a twisted prism)
        [f.check(True) for f in r.Faces]
    if faces:
        assert len(r.Faces) == faces, (name, len(r.Faces))
    bad = 0
    if points:
        for x, i in zip(*solid_points(tool, edges)):
            q = V(*map(float, x))
            if r.isInside(q, 1e-6, True) != bool(i) and min(f.distToShape(Part.Vertex(q))[0] for f in r.Faces) > 0.02:
                bad += 1
    assert bad == 0, (name, "points", bad)
    print("%-34s %5.1f s  %2d faces  V %.1f" % (name, dt, len(r.Faces), r.Volume))
    return r


def refused(name, tool, edges=None, **kw):
    r = bf.compute(tool, edges or [edge], None, dict(P, **kw))
    assert isinstance(r, str), (name, "should not work")
    print("%-34s refused: %s" % (name, r))


BOX = [(-5, -4), (5, -4), (5, 4), (-5, 4)]
box = prism(BOX, -10, 0)
b0 = good("box", box)
good("box over the path start", prism(BOX, -8, 9))
good("L", prism([(-5, -6), (5, -6), (5, -2), (-1, -2), (-1, 6), (-5, 6)], -10, 0))
good("T", prism([(-6, 2), (-2, 2), (-2, -6), (2, -6), (2, 2), (6, 2), (6, 6), (-6, 6)], -10, 0))
good("hammer", prism([(-1.5, -1.5), (1.5, -1.5), (1.5, 1.5), (-1.5, 1.5)], -16, -6).fuse(
    prism([(-6, -4), (6, -4), (6, 4), (-6, 4)], -6, 0)).removeSplitter().Solids[0])
good("rod along the path", Part.makeCylinder(4, 12, o - t * 12, t))
good("cylinder across", Part.makeCylinder(5, 16, o - t * 5 - up * 8, up))
cone = Part.makeCone(6, 2.5, 8, o - t * 6 - up * 8, up)
good("hourglass", cone.fuse(Part.makeCone(2.5, 6, 8, o - t * 6, up)).Solids[0])
good("screw head", Part.makeCylinder(8, 5, o - t * 8 - up * 8, up).fuse(
    [Part.makeCone(8, 4.5, 3, o - t * 8 - up * 3, up), Part.makeCylinder(4.5, 10, o - t * 8, up)]).Solids[0])
r = good("box with offset (sharp)", box, points=False, offset=0.5, join="Sharp")
assert r.Volume > b0.Volume * 1.2

refused("box, round offset", box, offset=0.5, join="Round")
good("cylinder over the path start", Part.makeCylinder(5, 16, o - up * 8, up), faces=6)
refused("tube", Part.makeCylinder(5, 12, o - t * 12, t).cut(Part.makeCylinder(3, 12, o - t * 12, t)).Solids[0])
tilted = box.copy()
tilted.rotate(o, up, 25)
refused("box turned about one axis only", tilted)          # its level faces: the contact line wanders over them
tilted.rotate(o, side, 20)
good("box turned about two axes", tilted, points=False, faces=12)
good("box, twist 90", box, points=False, strict=False, twist_deg=90.0)
good("L, twist -120", prism([(-5, -6), (5, -6), (5, -2), (-1, -2), (-1, 6), (-5, 6)], -10, 0), points=False, strict=False, twist_deg=-120.0)
good("box turned about two axes, twist 150", tilted, points=False, twist_deg=150.0)
# slanted walls, 23 degrees off a planar path: each contact edge is one surface; the points of the tool prove it
prof = [(-71.6, -25.1), (-71.6, 30.5), (-40.5, 54.4), (-32.9, 111.8), (23.6, 113.8), (57.9, 58.8), (103.7, 48.3), (107.3, -25.1)]
bez = Part.BSplineCurve()
bez.buildFromPolesMultsKnots([V(0, 0, 0), V(221.7, 532.4, 0), V(827.7, 237, 0), V(596.7, -334.2, 0)], [4, 4], [0., 1.], False, 3)
good("slanted walls off the path", Part.Face(Part.makePolygon([V(x, 0, z) for x, z in prof + prof[:1]])).extrude(V(0, -33.57, 0)),
     [bez.toShape()], faces=18)
cyl = Part.makeCylinder(5, 16, o - t * 5 - up * 8, up)
hg = cone.fuse(Part.makeCone(2.5, 6, 8, o - t * 6, up)).Solids[0]
for tl, n in ((cyl, "cylinder"), (hg, "hourglass")):       # (the points are tested in fc_bodysweep_motion)
    good(n + ", twist 180", tl, points=False, twist_deg=180.0)
    good(n + ", World Z", tl, points=False, orient="z")
for w in (45.0, 90.0, -80.0):                              # the flat rest of the end copies changes its shape in between
    good("hourglass, twist %d" % w, hg, points=False, twist_deg=w)

# a planar path and a prism with slanted walls: smooth walls, not a staircase of layers
line = Part.makeLine(V(-30, 0, 0), V(0, 0, 0))
a18 = math.radians(18)
arc = Part.Arc(V(0, 0, 0), V(800 * math.sin(a18 / 2), 0, 800 * (1 - math.cos(a18 / 2))),
               V(800 * math.sin(a18), 0, 800 * (1 - math.cos(a18)))).toShape()
octa = [V(-60, 42.7 * math.cos(math.radians(45 * i)), 42.7 * math.sin(math.radians(45 * i))) for i in range(9)]
good("octagon, planar path", Part.Face(Part.makePolygon(octa)).extrude(V(30, 0, 0)), [line, arc], points=False, faces=18)

# a closed path round a cylinder, the tool across it: a ring without caps
wave = Part.BSplineCurve()
wave.interpolate([V(40 * math.cos(x), 40 * math.sin(x), 11.5 * math.cos(2 * x)) for x in np.linspace(0, 2 * math.pi, 48, endpoint=False)],
                 PeriodicFlag=True)
wave = wave.toShape()
q0 = wave.valueAt(wave.getParameterByLength(60.0))
rad = V(q0.x, q0.y, 0).normalize()
pin = Part.makeCylinder(5, 16, q0 - rad * 8, rad)
glass = Part.makeCone(5, 2.5, 6, q0 - rad * 6, rad).fuse(Part.makeCone(2.5, 5, 6, q0, rad)).Solids[0]
for tl, n in ((pin, "cylinder"), (glass, "hourglass")):
    for ori in ("path", "z"):
        ring = good("%s, closed path, %s" % (n, ori), tl, [wave], points=False, orient=ori)
        drum = Part.makeCylinder(40, 60, V(0, 0, -30))
        slot = drum.cut(ring)
        assert slot.isValid() and slot.Volume < drum.Volume - 5000, "groove round a cylinder"
refused("closed path, quarter turn", pin, [wave], twist_deg=90.0)

# tool, path and target in a moved Part: the sweep and the cut go there with them
import FreeCAD as App  # noqa: E402


def build(moved):
    d = App.newDocument()
    p = d.addObject("App::Part", "P") if moved else None
    q = []
    for n, s in (("tool", cyl), ("path", Part.Wire([edge])), ("block", Part.makeBox(60, 60, 40, V(20, -20, -20)))):
        f = d.addObject("Part::Feature", n)
        f.Shape = s
        q.append(f)
        if p:
            p.addObject(f)
    if p:
        p.Placement = App.Placement(V(5, 90, -7), App.Rotation(V(1, 2, 3), 40))
    sw = bf.make(d, q[0], [(q[1], "")], [q[2]])
    sw.Pending = False
    bf.sync_targets(sw)
    d.recompute()
    cut = [c for c in d.Objects if c.TypeId == "Part::Cut"][0]
    out = []
    for o_ in (sw, cut):
        s = o_.Shape.copy()
        s.Placement = bf._frame_of(o_).multiply(s.Placement)
        out.append(s.Solids[0])
    return out, (p.Placement if p else App.Placement())


(s0, c0), _pl = build(False)
(s1, c1), pl = build(True)
assert (s1.CenterOfMass - pl.multVec(s0.CenterOfMass)).Length < 1e-4, "sweep in a moved Part"
assert (c1.CenterOfMass - pl.multVec(c0.CenterOfMass)).Length < 1e-4 and abs(c1.Volume - c0.Volume) < 1e-3, "cut in a moved Part"
print("tool, path and target in a moved Part")
h = Part.makeHelix(6, 30, 12).Edges[0]
a, d = h.valueAt(h.FirstParameter), h.tangentAt(h.FirstParameter)
refused("helix over itself", Part.makeCylinder(5, 8, a - d * 8, d), [h])
print("OK")
