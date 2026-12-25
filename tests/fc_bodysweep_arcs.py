"""Test of the Body Sweep analytic arc method (2D paths only). Run with FreeCAD's command line, from the repo root:
    freecadcmd tests/fc_bodysweep_arcs.py
(the add-on must be installed in FreeCAD's user Mod folder).
Needs numpy and shapely. Prints OK or raises."""
import math
import time

import Part
from FreeCAD import Vector as V
from freecad.PimpMyFreeCAD import bodysweep_arcs as arcs
from freecad.PimpMyFreeCAD import bodysweep_feature as bf

P = dict(method="analytic", orient="path", twist_deg=0.0, sec_tol=0.02, fit_tol=0.02, offset=0.0)


def run(tool, edges, **kw):
    t = time.time()
    p = dict(P, **kw)
    r = bf.compute(tool, edges, None, p)
    return r, time.time() - t


def move(shape, rot=None, base=None):
    s = shape.copy()
    if rot:
        s.rotate(V(0, 0, 0), rot[0], rot[1])
    return s


# 1. round tool (disc) along a line + arc: V = h * (2 r L + pi r^2)
r_, h = 10.0, 30.0
tool = Part.makeCylinder(r_, h, V(0, 0, 0), V(0, 0, 1))
line = Part.LineSegment(V(0, 0, 0), V(50, 0, 0)).toShape()
arc = Part.Arc(V(50, 0, 0), V(50 + 60 * math.sin(math.pi / 4), 60 * (1 - math.cos(math.pi / 4)), 0),
               V(50 + 60, 60, 0)).toShape()
L = 50 + 60 * math.pi / 2
sol, dt = run(tool, [line, arc])
assert not isinstance(sol, str), sol
exp = h * (2 * r_ * L + math.pi * r_ ** 2)
assert abs(sol.Volume / exp - 1) < 5e-4, (sol.Volume, exp)
print("disc along line+arc: V %.1f expected %.1f  (%.2fs)" % (sol.Volume, exp, dt))

# 2. the same in a tilted plane (the plane frame is found from the path): rotate tool and path together
for ax, ang in ((V(1, 0, 0), 90), (V(1, 1, 0), 37)):
    t2 = tool.copy()
    t2.rotate(V(0, 0, 0), ax, ang)
    e2 = [e.copy() for e in (line, arc)]
    for e in e2:
        e.rotate(V(0, 0, 0), ax, ang)
    sol2, dt = run(t2, e2)
    assert not isinstance(sol2, str), sol2
    assert abs(sol2.Volume / exp - 1) < 5e-4, (sol2.Volume, exp)
    print("tilted plane %s %d deg: V %.1f  (%.2fs)" % (tuple(ax), ang, sol2.Volume, dt))

# 3. box tool along an arc: closed solid, bigger than the tool, matches the internal shapely check
box = Part.makeBox(20, 6, 15, V(-10, -3, 0))
arc2 = Part.Arc(V(0, 0, 0), V(60 * math.sin(math.pi / 4), 60 * (1 - math.cos(math.pi / 4)), 0), V(60, 60, 0)).toShape()
sol3, dt = run(box, [arc2])
assert not isinstance(sol3, str), sol3
assert sol3.isValid() and len(sol3.Solids) == 1 and sol3.Volume > box.Volume
print("box along arc: V %.1f (%.2fs) %s" % (sol3.Volume, dt, bf.LAST_NOTES))

# 4. cross (haç) profile along a hooked spline whose tightest bend is narrower than the tool
prof = [(-28.4206, -14.8163), (-28.4206, 12.0016), (-13.2525, 12.0016), (-13.2525, 31.939), (13.878, 31.939),
        (13.878, 12.0016), (33.8155, 12.0016), (33.8155, -13.7998), (12.1579, -13.7998), (12.1579, -35.2228),
        (-14.6599, -35.2228), (-14.6599, -14.8163)]
face = Part.Face(Part.makePolygon([V(x, 0, z) for x, z in prof] + [V(prof[0][0], 0, prof[0][1])]))
cross = face.extrude(V(0, -20, 0))
pts = [(0.0, 0.0), (-6.68, 32.887), (-13.207, 65.805), (-19.437, 98.781), (-25.055, 131.644), (-29.489, 164.905),
       (-30.743, 198.406), (-19.605, 229.171), (11.539, 226.675), (37.289, 205.276), (59.467, 180.397),
       (79.976, 153.839), (99.321, 126.419), (117.837, 98.432)]
spl = Part.BSplineCurve()
spl.interpolate([V(x, y, 0) for x, y in pts])
sol4, dt = run(cross, [spl.toShape()], fit_tol=0.1)
assert not isinstance(sol4, str), sol4
assert sol4.isValid() and len(sol4.Solids) == 1
print("cross profile along a hook: V %.1f (%.1fs) %s" % (sol4.Volume, dt, bf.LAST_NOTES))

# 4b. merge the wall strips: a revolution tool (flange + cylinder) along a curved path -> few faces, same volume,
# no Placement offset (a Part feature drops a shape's Placement: the result must carry none)
rev = Part.makeCylinder(30, 120).fuse(Part.makeCylinder(50, 20, V(0, 0, -20)))
rev = rev.removeSplitter().Solids[0]
spl = Part.BSplineCurve()
spl.interpolate([V(0, 0, 120), V(60, -20, 120), V(130, -70, 120), V(200, -150, 120), V(250, -250, 120)])
pe = [spl.toShape()]
few, _ = run(rev, pe)                                      # a turned tool on a free curve: walls without strips at once
assert not isinstance(few, str) and few.isValid() and len(few.Faces) <= 14, few
t0 = time.time()
s_plain, s_merge = (arcs.sweep(rev, bf._path_points(pe), dict(orient="path", fit_tol=0.02, merge=m)) for m in (False, True))
dt = time.time() - t0
assert abs(few.Volume / s_plain.Volume - 1) < 1e-3, (few.Volume, s_plain.Volume)
assert not isinstance(s_plain, str) and not isinstance(s_merge, str), (s_plain, s_merge)
assert s_merge.Placement.isIdentity() and s_plain.Placement.isIdentity()
bp, bm = s_plain.BoundBox, s_merge.BoundBox
assert abs(bm.ZMin - bp.ZMin) < 1e-6 and abs(bm.ZMax - bp.ZMax) < 1e-6
# (BoundBox of a B-spline face follows its poles; compare on the mesh)
xs = lambda sh: max(v.x for v in sh.tessellate(0.05)[0])
assert abs(xs(s_merge) - xs(s_plain)) < 0.05, (xs(s_merge), xs(s_plain))
assert len(s_merge.Faces) < len(s_plain.Faces) / 3 and s_merge.isValid()
print("merge walls: %d -> %d faces (%.1fs) %s" % (len(s_plain.Faces), len(s_merge.Faces), dt, arcs.sweep.notes))

# 5. a 3D path goes to the 3D method (fc_bodysweep_analytic3d.py), which refuses this box standing across the path
helix = Part.makeHelix(20, 40, 15)
sol5, _ = run(box, helix.Edges)
assert isinstance(sol5, str) and "prism along the path" in sol5, sol5
print("box across a 3D path refused:", sol5)

# 6. unsupported settings are refused with a clear message
for kw in (dict(offset=-1.0),):
    s6, _ = run(box, [arc2], **kw)
    assert isinstance(s6, str), kw
print("unsupported options refused")
# on a level path World Z and Follow path are one and the same motion
s6a, s6b = run(box, [arc2])[0], run(box, [arc2], orient="z")[0]
assert not isinstance(s6b, str) and abs(s6a.Volume - s6b.Volume) < 1e-3, s6b
print("World Z on a level path")

# 7. positive offset = offset of the plain sweep (sweep of the offset tool); tool with a cone; arc tighter than the tool
s7a, _ = run(box, [arc2])
s7b, _ = run(box, [arc2], offset=1.0)
assert not isinstance(s7b, str) and s7b.isValid(), s7b
assert s7b.Volume > s7a.Volume * 1.1
cone_tool = Part.makeCylinder(30, 17).fuse(Part.makeCone(30, 18, 9, V(0, 0, 17))).fuse(Part.makeCylinder(18, 40, V(0, 0, 26)))
cone_tool = cone_tool.removeSplitter().Solids[0]
s8, dt = run(cone_tool, [Part.LineSegment(V(0, 0, 0), V(100, 0, 0)).toShape()])
assert not isinstance(s8, str) and s8.isValid(), s8
print("cone tool: V %.1f (%.1fs) %s" % (s8.Volume, dt, bf.LAST_NOTES))
tight = Part.makeCylinder(10, 20)
tp = [Part.LineSegment(V(0, 0, 0), V(60, 0, 0)).toShape(),
      Part.Arc(V(60, 0, 0), V(60 + 5 * 0.7071, 5 - 5 * 0.7071, 0), V(65, 5, 0)).toShape(),
      Part.LineSegment(V(65, 5, 0), V(65, 50, 0)).toShape()]
s9, dt = run(tight, tp)
assert not isinstance(s9, str) and s9.isValid(), s9
print("arc tighter than the tool: V %.1f (%.1fs) %s" % (s9.Volume, dt, bf.LAST_NOTES))

# 10. corners between lines and arcs (pivots)
bx = Part.makeBox(20, 6, 15, V(-10, -3, 0))
cp = [Part.LineSegment(V(0, 0, 0), V(80, 0, 0)).toShape(),
      Part.Arc(V(80, 0, 0), V(110, 10, 0), V(130, 40, 0)).toShape(),
      Part.LineSegment(V(130, 40, 0), V(130, 100, 0)).toShape()]
s10, dt = run(bx, cp)
assert not isinstance(s10, str) and s10.isValid(), s10
assert abs(s10.Volume - 22069.0) < 0.01 * 22069.0, s10.Volume
# 11. a T section (disc + rectangle, i.e. lines and arcs) along a straight path (regression: arc strips folded)
tsec = Part.makeCylinder(24.9379, 10).fuse(Part.makeBox(120, 15, 10, V(-60, -7.5, 0))).removeSplitter().Solids[0]
s11, dt = run(tsec, [Part.LineSegment(V(0, 0, 0), V(150, 0, 0)).toShape()])
assert not isinstance(s11, str) and s11.isValid(), s11
assert 103000 < s11.Volume < 106500, s11.Volume       # independent Monte Carlo estimate 104904
print("T section along a line: V %.1f (%.1fs)" % (s11.Volume, dt))
print("path with corners: V %.1f (%.1fs) %s" % (s10.Volume, dt, bf.LAST_NOTES))
print("OK")
