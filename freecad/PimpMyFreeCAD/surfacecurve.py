# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Curve on Surface: a sketch's lines and curves laid onto a solid. Copyright (c) 2026 Sedat Kuran - MIT License
"""Curve on Surface (Part::FeaturePython, a curve, no solid): follows its sketch and the surface it lies on.

Wrap     around a cylinder, or a wall of cylinders and flat faces: the sketch is bent around it like a label. Across the axis a
         length x becomes the angle x / R, along the axis nothing changes, so every length stays as drawn. In the surface's own
         coordinates (angle, height) that is a mere scaling: the curve is built there exactly and lies in the surface by
         construction. At the border of two faces it goes on with the length already used.
Project  on any faces: the sketch is thrown onto them straight along its normal. Only the side of the solid nearer
         to the sketch counts (Reversed: the other side).
Section  the sketch cuts right through the solid like a knife along its normal: the trace of the cut runs round the front, the
         sides and the back, a closed curve where the sketch reaches across the whole solid."""
import os

import FreeCAD as App
import Part

from . import ICONPATH
from . import railpipe as rp
from .bodysweep_feature import _frame_of, _local, part_of
from .i18n import translate, QT_TRANSLATE_NOOP

V = App.Vector
MODES = ["Wrap", "Project", "Section"]
STEPS = 48             # samples along an edge when it is cut where it leaves the faces or goes out of sight

E_SKETCH = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Curve on Surface: select a sketch (or edges of one) and the faces it goes onto")
E_FACES = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Curve on Surface: select the face, or the solid, that the sketch goes onto")
E_CYL = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Curve on Surface: Wrap needs a cylinder, or a wall of cylinders and flat faces; use Project for other faces")
E_AXIS = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Curve on Surface: to wrap, the sketch plane must be parallel to the cylinder's axis; turn the sketch or "
                           "use Project")
E_NONE = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Curve on Surface: the sketch does not meet the selected faces")
N_CUT = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Parts of the sketch lie beyond the faces and were left out")
N_OVER = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "The sketch is longer than the way around the solid: the curve runs over itself")
N_OPEN = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "The trace is not closed: the sketch ends inside the solid, or not all of its faces are selected")


# ------------------------------------------------------------------ inputs
def _subs(link):
    """[(object, [sub names])] of a LinkSubList."""
    return [(o, [s for s in ([subs] if isinstance(subs, str) else list(subs or [])) if s]) for o, subs in (link or [])]


def read_curves(obj):
    """(edges, sketch normal, point of the sketch plane) in the object's coordinates, or an error text."""
    edges, plane = [], None
    for o, subs in _subs(obj.Curves):
        if not rp._is_sketch(o):
            return E_SKETCH
        try:
            shapes = [Part.getShape(o, s, needSubElement=True) for s in subs] or [Part.getShape(o)]
        except Exception:
            return E_SKETCH
        for sh in shapes:
            edges += _local(sh, o, obj).Edges
        if plane is None:
            pl = _frame_of(obj).inverse().multiply(_frame_of(o)).multiply(o.Placement)
            plane = pl.Rotation.multVec(V(0, 0, 1)), pl.Base
    edges = [e for e in edges if e.Length > 1e-7]
    return (edges, plane[0], plane[1]) if edges else E_SKETCH


def read_faces(obj):
    out = []
    for o, subs in _subs(obj.Support):
        try:
            shapes = [Part.getShape(o, s, needSubElement=True) for s in subs] or [Part.getShape(o)]
        except Exception:
            return E_FACES
        for sh in shapes:
            out += _local(sh, o, obj).Faces
    return out or E_FACES


def one_cylinder(faces):
    """All the faces lie on one cylinder (a cylinder's side may come in several faces)."""
    c = faces[0].Surface if faces else None
    if type(c).__name__ != "Cylinder":
        return False
    for f in faces[1:]:
        s = f.Surface
        if type(s).__name__ != "Cylinder" or abs(s.Radius - c.Radius) > 1e-6 or s.Axis.cross(c.Axis).Length > 1e-6 \
                or (s.Center - c.Center).cross(c.Axis).Length > 1e-5:
            return False
    return True


# ------------------------------------------------------------------ the parts of an edge that count
def _kept(edge, good):
    """Pieces of the edge where good(point) holds, cut by halving; the edge itself when that is all of it."""
    c, a, b = edge.Curve, edge.FirstParameter, edge.LastParameter
    ts = [a + (b - a) * i / STEPS for i in range(STEPS + 1)]
    ok = [good(edge.valueAt(t)) for t in ts]
    # the very ends may lie on a border and count as out: judged just inside
    ok[0] = ok[0] or good(edge.valueAt(a + (b - a) * 1e-5))
    ok[-1] = ok[-1] or good(edge.valueAt(b - (b - a) * 1e-5))
    if all(ok):
        return [edge], False
    cuts, start = [], ts[0] if ok[0] else None
    for i in range(STEPS):
        if ok[i] == ok[i + 1]:
            continue
        lo, hi = ts[i], ts[i + 1]
        for _ in range(45):
            m = (lo + hi) / 2
            if good(edge.valueAt(m)) == ok[i]:
                lo = m
            else:
                hi = m
        if ok[i]:
            cuts.append((start, lo))
        else:
            start = hi
    if ok[-1]:
        cuts.append((start, ts[-1]))
    return [Part.Edge(c, p, q) for p, q in cuts if q - p > 1e-7 * (b - a)], True


# ------------------------------------------------------------------ wrap
class _Strip:
    """A part of the unrolled wall, x0 .. x1 along the sketch's x: lies on a cylinder, or on a plane."""

    def __init__(self, face, a, C):
        s = face.Surface
        self.s, self.a = s, a
        self.round = type(s).__name__ == "Cylinder"
        if self.round:
            u0, u1 = face.ParameterRange[:2]
            self.t0, self.t1, self.scale = u0, u1, s.Radius
            self.foot = s.Center - C
            self.foot = self.foot - a * (self.foot * a)
            self.C, self.up = s.Center, 1.0 if s.Axis * a > 0 else -1.0
        else:
            self.dir = a.cross(s.Axis).normalize()
            p = face.CenterOfMass
            self.C = p - a * ((p - C) * a)                 # on the plane, at height 0
            self.foot = self.C - C
            ts = [(q - p) * self.dir for e in face.Edges for q in e.discretize(20)]
            self.t0, self.t1, self.scale = min(ts), max(ts), 1.0
        self.d, self.x0, self.x1 = 1, 0.0, 0.0

    def flat_point(self, t):
        """Point of the wall's outline (the wall seen along the axis), from the point C of the wall."""
        if not self.round:
            return self.foot + self.dir * t
        p = self.s.value(t, 0.0) - self.C
        return self.foot + p - self.a * (p * self.a)

    def placed(self, d, x0):
        """This strip laid from x0 to the right, walked with (d = 1) or against its own parameter."""
        import copy
        c = copy.copy(self)
        c.d, c.x0, c.x1 = d, x0, x0 + (self.t1 - self.t0) * self.scale
        return c

    def end(self, right):
        return self.flat_point(self.t1 if (self.d > 0) == right else self.t0)

    def lay(self, b, X, H, h0):
        """The edge on this strip: b a spline of the sketch, X its poles across, H along the axis."""
        T = [(self.t0 if self.d > 0 else self.t1) + self.d * (x - self.x0) / self.scale for x in X]
        k = b.getMultiplicities(), b.getKnots(), False, b.Degree, b.getWeights()
        if self.round:
            v0 = (h0 - self.C) * self.a
            q = Part.Geom2d.BSplineCurve2d()
            q.buildFromPolesMultsKnots([App.Base.Vector2d(t, self.up * (v0 + h)) for t, h in zip(T, H)], *k)
            return q.toShape(self.s, q.FirstParameter, q.LastParameter)
        q = Part.BSplineCurve()
        q.buildFromPolesMultsKnots([self.C + self.dir * t + self.a * h for t, h in zip(T, H)], *k)
        return q.toShape()


def _wall(strips, side, m, at, lo, hi):
    """(strips laid out over lo .. hi, length round the wall or None). The point of the outline straight across from the sketch
    at x = at keeps its place, everything else runs along the wall from there."""
    best = None
    for s in strips:                                       # the outermost point of the outline at x = at
        n = 720
        ts = [s.t0 + (s.t1 - s.t0) * i / n for i in range(n + 1)]
        xs = [s.flat_point(t) * side - at for t in ts]
        for i in range(n):
            if xs[i] * xs[i + 1] > 0 or xs[i] == xs[i + 1]:
                continue
            a, b, fa = ts[i], ts[i + 1], xs[i]
            for _ in range(50):
                c = (a + b) / 2
                if (s.flat_point(c) * side - at) * fa > 0:
                    a = c
                else:
                    b = c
            y = s.flat_point(a) * m
            if best is None or y > best[0]:
                best = y, s, a, 1 if xs[i + 1] > xs[i] else -1
    if best is None:
        return None
    _, s, t, d = best
    first = s.placed(d, at - (t - s.t0 if d > 0 else s.t1 - t) * s.scale)

    def step(cur, right):
        p = cur.end(right)
        for o in strips:
            for d in (1, -1):
                c = o.placed(d, cur.x1 if right else 0.0)
                if not right:
                    c = o.placed(d, cur.x0 - c.x1)
                if (c.end(not right) - p).Length < 1e-4 and not (o.s is cur.s and c.d != cur.d):
                    return c
        return None
    row, around = [first], None
    while row[-1].x1 < hi and len(row) < 2000:
        c = step(row[-1], True)
        if c is None:
            break
        row.append(c)
    while row[0].x0 > lo and len(row) < 4000:
        c = step(row[0], False)
        if c is None:
            break
        row.insert(0, c)
    c, n = first, 0
    while c is not None and n <= len(strips):
        c, n = step(c, True), n + 1
        if c is not None and c.s is first.s:
            around = c.x0 - first.x0
            break
    return row, around


def _cut_at(e, across, borders):
    """The edge cut where it crosses the borders (values of across)."""
    a, b, n = e.FirstParameter, e.LastParameter, 200
    ts = [a + (b - a) * i / n for i in range(n + 1)]
    xs = [across(e.valueAt(t)) for t in ts]
    cuts = [a, b]
    for x in borders:
        for i in range(n):
            if (xs[i] - x) * (xs[i + 1] - x) < 0:
                p, q, f = ts[i], ts[i + 1], xs[i] - x
                for _ in range(50):
                    c = (p + q) / 2
                    if (across(e.valueAt(c)) - x) * f > 0:
                        p = c
                    else:
                        q = c
                cuts.append(p)
            elif xs[i] == x:
                cuts.append(ts[i])
    cuts.sort()
    return [Part.Edge(e.Curve, p, q) for p, q in zip(cuts[:-1], cuts[1:]) if q - p > 1e-7 * (b - a)]


def wrap(edges, normal, base, faces, flip=False):
    """([edges on the wall], [notes]) or an error text. The wall: cylinders and planes along one direction, next to each other."""
    cyl = [f for f in faces if type(f.Surface).__name__ == "Cylinder"]
    a = None
    for f in cyl:                                          # the direction the sketch can be wrapped around
        if abs(f.Surface.Axis * normal) < 1e-4:
            a = V(f.Surface.Axis).normalize()
            break
    if a is None:
        return E_AXIS if cyl else E_CYL
    faces = [f for f in faces if (type(f.Surface).__name__ == "Cylinder" and f.Surface.Axis.cross(a).Length < 1e-6)
             or (type(f.Surface).__name__ == "Plane" and abs(f.Surface.Axis * a) < 1e-6)]
    n = (normal - a * (a * normal)).normalize()
    side = a.cross(n)                                      # to the right in the sketch when the axis points up
    C = base - a * (base * a)
    h0 = C                                                 # height 0
    one = one_cylinder(faces)
    strips = [_Strip(f, a, C) for f in faces]
    # the sketch lies on this side of the wall; in the middle: the side it looks to
    out = [s.flat_point(s.t0 + (s.t1 - s.t0) * i / 90.0) * n for s in strips for i in range(91)]
    m = n if (strips[0].foot * n if one else max(out) + min(out)) < 1e-6 * max(1.0, max(out) - min(out)) else n * -1
    if flip:
        m = m * -1

    def across(p):
        return (p - C) * side
    xs = [across(q) for e in edges for q in e.discretize(60)]
    lo, hi = min(xs), max(xs)
    if one:                                                # like a label: it touches first where the cylinder is nearest
        s = strips[0]
        s.t0, s.t1 = 0.0, 6.283185307179586
        got = _wall([s], side, m, s.foot * side, 0.0, 0.0)
        row, around = got[0][:1], s.scale * 6.283185307179586
    else:                                                  # the sketch's origin stays straight across from its place
        got = _wall(strips, side, m, 0.0, lo, hi)
        if got is None:                                    # origin beside the wall: the outermost point instead
            p = max((s.flat_point(s.t0 + (s.t1 - s.t0) * i / 90.0) for s in strips for i in range(91)), key=lambda p: p * m)
            got = _wall(strips, side, m, p * side, lo, hi)
        if got is None:
            return E_NONE
        row, around = got
    size = max(1.0, max(out) - min(out))

    def on(p):
        q = Part.Vertex(p)
        return any(f.distToShape(q)[0] < 1e-6 * size for f in faces)
    res, cut = [], False
    for e in edges:
        for piece in [e] if one else _cut_at(e, across, [r.x0 for r in row] + [row[-1].x1]):
            x = across(piece.valueAt((piece.FirstParameter + piece.LastParameter) / 2))
            r = row[0] if one else next((r for r in row if r.x0 - 1e-9 <= x <= r.x1 + 1e-9), None)
            if r is None:
                cut = True
                continue
            b = piece.Curve.toBSpline(piece.FirstParameter, piece.LastParameter)
            P = b.getPoles()
            got, c = _kept(r.lay(b, [across(p) for p in P], [p * a for p in P], h0), on)
            res += got
            cut = cut or c
    if not res:
        return E_NONE
    notes = [N_OVER] if around and hi - lo > around * (1 + 1e-9) else []
    return res, notes + ([N_CUT] if cut else [])


# ------------------------------------------------------------------ project
def project(edges, normal, base, faces, flip=False):
    """([edges on the faces], [notes]) or an error text."""
    n = V(normal).normalize()
    sup = Part.Compound(faces)
    size = max(sup.BoundBox.DiagonalLength, 1e-3)
    tol = 1e-5 * max(size, 1.0)
    far = _reach(sup, base, n)
    raw = []
    for e in edges:                                        # (a face along the normal gives lines along it: no part of the curve)
        raw += [w for w in sup.makeParallelProjection(e, n).Edges if _flat_length(w, n) > 50 * tol]
    if not raw:
        return E_NONE

    def heights(p):
        """Heights over the sketch plane at which the line through p along the normal meets the faces."""
        q = p - n * ((p - base) * n)
        r = Part.makeLine(q - n * far, q + n * far).section(sup)
        return [(v.Point - base) * n for v in r.Vertexes] + [(p - base) * n]   # (at a border the line may just miss)
    # seen from the side whose outer surface is nearer to the sketch; from the middle: the side the sketch looks to
    top = low = 0.0
    for w in raw:
        h = heights(w.valueAt((w.FirstParameter + w.LastParameter) / 2))
        top, low = top + abs(max(h)), low + abs(min(h))
    pick = max if (top <= low + tol * len(raw)) != bool(flip) else min

    def seen(p):
        return abs((p - base) * n - pick(heights(p))) < 20 * tol
    out = []
    for w in raw:
        out += _kept(w, seen)[0]
    out = [w for w in out if _flat_length(w, n) > 50 * tol]
    if not out:
        return E_NONE
    # how much of the sketch met the faces, seen along the normal
    flat = sum(_flat_length(w, n) for w in out)
    return out, ([N_CUT] if flat < sum(e.Length for e in edges) * (1 - 1e-3) else [])


def _flat_length(w, n):
    p = [q - n * (q * n) for q in w.discretize(200)]
    return sum((a - b).Length for a, b in zip(p[:-1], p[1:]))


# ------------------------------------------------------------------ section
def _reach(sup, base, n):
    """Longer than the way from the sketch plane to any point of the faces along the normal."""
    b = sup.BoundBox
    return b.DiagonalLength + max(abs((V(x, y, z) - base) * n) for x in (b.XMin, b.XMax) for y in (b.YMin, b.YMax)
                                  for z in (b.ZMin, b.ZMax))


def _longer(edges, d):
    """The edges, and short straight pieces of length d that carry on at the open ends of the sketch."""
    out = list(edges)
    for g in Part.sortEdges(edges, 1e-5):
        w = Part.Wire(g)
        if w.isClosed():
            continue
        for p in (v.Point for v in w.Vertexes):
            at = [e for e in g if min((e.valueAt(t) - p).Length for t in e.ParameterRange) < 1e-5]
            if len(at) == 1:
                e = at[0]
                a, b = e.ParameterRange
                if (e.valueAt(a) - p).Length > 1e-5:
                    a, b = b, a
                t = (p - e.valueAt(a + (b - a) * 1e-4)).normalize()   # outwards, whichever way the edge runs
                out.append(Part.makeLine(p, p + t * d))
    return out


def section(edges, normal, base, faces, flip=False):
    """([edges of the trace], [notes]) or an error text."""
    n = V(normal).normalize()
    sup = Part.Compound(faces)
    far = _reach(sup, base, n)

    def cut(es):
        out = []
        for e in es:
            c = e.copy()
            c.translate(n * -far)
            out += [w for w in c.extrude(n * (2 * far)).section(sup).Edges if w.Length > 1e-5]
        return out

    def trace(es):
        """The cut as OCC gives it is a chain of short lines where two round faces meet: smooth projected curves instead, and
        from the cut only what runs along the normal, down the sides. The cut as it is where these do not fit together."""
        rough = cut(es)
        if all(type(w.Curve).__name__ != "BSplineCurve" for w in rough):
            return rough
        fine = [w for e in es for w in sup.makeParallelProjection(e, n).Edges if w.Length > 1e-5 and _flat_length(w, n) > 1e-5]
        fine += [w for w in rough if _flat_length(w, n) <= 1e-5]
        same = abs(sum(w.Length for w in fine) - sum(w.Length for w in rough)) < 1e-3 * sum(w.Length for w in rough)
        return fine if same and (closed(fine) or not closed(rough)) else rough

    def closed(es):
        return bool(es) and all(Part.Wire(g).isClosed() for g in Part.sortEdges(es, 1e-4))
    res = trace(edges)
    if not closed(res):                                    # a line just as wide as the solid: a hair longer it goes round
        more = trace(_longer(edges, 1e-3))
        if closed(more):
            res = more
    if not res:
        return E_NONE
    return res, ([] if closed(res) else [N_OPEN])


def result(edges):
    """One wire, or a compound of the wires."""
    ws = [Part.Wire(g) for g in Part.sortEdges(edges, 1e-4)]
    return ws[0] if len(ws) == 1 else Part.Compound(ws)


def compute(obj):
    """(shape, [notes]) or an error text."""
    got = read_curves(obj)
    if isinstance(got, str):
        return got
    faces = read_faces(obj)
    if isinstance(faces, str):
        return faces
    r = {MODES[0]: wrap, MODES[1]: project, MODES[2]: section}[obj.Mode](*got, faces, bool(obj.Reversed))
    return r if isinstance(r, str) else (result(r[0]), r[1])


# ------------------------------------------------------------------ the object
class SurfaceCurve:
    def __init__(self, obj):
        obj.addProperty("App::PropertyLinkSubListGlobal", "Curves", "Curve on Surface", "The sketch, or edges of it")
        obj.addProperty("App::PropertyLinkSubListGlobal", "Support", "Curve on Surface", "The faces, or the solid, the curve lies on")
        obj.addProperty("App::PropertyEnumeration", "Mode", "Curve on Surface",
                        "Wrap: bend the sketch around the wall, all lengths stay as drawn. Project: throw it onto the faces "
                        "straight along the sketch's normal. Section: the closed trace of the sketch cutting through the solid")
        obj.Mode = MODES
        obj.addProperty("App::PropertyBool", "Reversed", "Curve on Surface", "Use the other side of the solid")
        obj.addProperty("App::PropertyString", "Notes", "Curve on Surface", "Remarks on the last result")
        obj.setPropertyStatus("Notes", ["Hidden", "Output"])
        obj.Proxy = self

    def execute(self, obj):
        r = compute(obj)
        if isinstance(r, str):
            raise RuntimeError(translate("PimpMyFreeCAD", r))
        obj.Shape = r[0]
        obj.Notes = "\n".join(r[1])

    def onDocumentRestored(self, obj):
        if obj.getEnumerationsOfProperty("Mode") != MODES:   # saved before Section existed
            cur = obj.Mode
            obj.Mode = MODES
            obj.Mode = cur

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ViewProviderSurfaceCurve:
    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object

    def claimChildren(self):
        obj = getattr(self, "Object", None)
        return rp.claim_inputs(obj, [o for o, _ in (obj.Curves or [])]) if obj is not None else []

    def doubleClicked(self, vobj):
        import FreeCADGui as Gui
        Gui.ActiveDocument.setEdit(vobj.Object, 0)
        return True

    def setEdit(self, vobj, mode=0):
        if mode != 0:
            return None
        from . import surfacecurve_gui
        surfacecurve_gui.start(vobj.Object)
        return True

    def unsetEdit(self, vobj, mode=0):
        if mode != 0:
            return None
        from . import surfacecurve_gui
        surfacecurve_gui.stop()
        return True

    def getIcon(self):
        return os.path.join(ICONPATH, "pda_surfacecurve.svg")

    def dumps(self):
        return None

    def loads(self, state):
        return None


def classify(selection):
    """(curves, support) as LinkSubList values from the selection: sketches and their edges; faces, or whole solids."""
    curves, support = [], []
    for so in selection:
        o = so.Object
        names = [s.split(".")[-1] for s in so.SubElementNames]
        if rp._is_sketch(o):
            edges = [s for s in names if s.startswith("Edge")]
            curves.append((o, edges or [""]))
            continue
        if not hasattr(o, "Shape") or o.Shape.isNull() or not o.Shape.Faces:
            continue
        faces = [f for f, s in zip(so.SubElementNames, names) if s.startswith("Face")]
        support.append((o, faces or [""]))
    return curves, support


def make(doc, curves, support):
    """The new object, or an error text."""
    if not curves:
        return E_SKETCH
    if not support:
        return E_FACES
    obj = doc.addObject("Part::FeaturePython", "CurveOnSurface")
    SurfaceCurve(obj)
    obj.Curves, obj.Support = curves, support
    objs = [o for o, _ in curves + support]
    p = part_of(objs[0])                                   # everything in one Part: the curve belongs there too
    if p is not None and all(part_of(o) is p for o in objs):
        p.addObject(obj)
    faces, got = read_faces(obj), read_curves(obj)
    if not isinstance(faces, str) and not isinstance(got, str):   # Wrap where it works, unless only Project takes all of it
        w = wrap(*got, faces)
        whole = not isinstance(w, str) and N_CUT not in w[1]
        p = None if whole else project(*got, faces)
        obj.Mode = MODES[0] if whole or (not isinstance(w, str) and (isinstance(p, str) or p[1])) else MODES[1]
    if App.GuiUp:
        ViewProviderSurfaceCurve(obj.ViewObject)
        obj.ViewObject.LineColor = (1.0, 0.35, 0.0)
        obj.ViewObject.LineWidth = 4.0
        obj.ViewObject.PointSize = 5.0
    return obj


def needs_relink(o):
    """Looks like a Curve on Surface but is not linked to this add-on ("Relink objects", after confirmation)."""
    props = getattr(o, "PropertiesList", [])
    return "Curves" in props and "Support" in props and "Notes" in props and not isinstance(getattr(o, "Proxy", None), SurfaceCurve)


def relink(o):
    o.Proxy = SurfaceCurve.__new__(SurfaceCurve)
    if App.GuiUp:
        o.ViewObject.Proxy = ViewProviderSurfaceCurve.__new__(ViewProviderSurfaceCurve)
    o.touch()
