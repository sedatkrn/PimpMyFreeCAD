# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Body Sweep, analytic arc method (2D paths only). Copyright (c) 2026 Sedat Kuran - MIT License
"""Body Sweep, analytic arc method. Only for 2D (planar) paths.

The path is split into tangent-continuous circular arcs. For a rigid motion that is a pure rotation about the centre of
an arc, the swept envelope is a surface of revolution, which OCC builds exactly (revolve). The tool is cut into layers
along the normal of the path plane (every layer is a constant section: a polygon or a disc). For every arc and every
layer:
    swept(S) = S  U  swept(boundary of S)
so the start tool plus every side face of the section revolved about the arc centre, plus the end tool of the last arc,
are fused: the trim curves of the envelope come out of the exact Boolean, not from discarding points. A side face whose
foot point (perpendicular from the arc centre) lies inside it is cut at the foot and at +-d*tan(turn/2) first, otherwise
the start and end of the revolved face cross each other (this is the point where the envelope's g = 0 curve moves into
the face).

Needs: a planar path with tangent continuity, a tool that is a stack of constant-section layers along the path-plane
normal (box, haç / T / L profiles, cylinders, any polygon extrusion); the tool follows the path (Orientation: Follow
path), no twist, no offset, no support face. Arcs of the path tighter than the tool are fine for polygon sections; a
round (disc) section needs arcs wider than its radius.

The result is checked against an independent volume estimate (shapely, union of the tool section at many poses).
"""
import math
import os
import sys
import time

import numpy as np
import FreeCAD as App
import Part
from FreeCAD import Vector as V

from .i18n import translate

VERIFY = True          # independent volume check (needs shapely)
VERIFY_TOL = 0.015     # allowed relative difference to the pose-union estimate (which itself runs 0.1 - 0.7 % low)
MAX_TURN_DEG = 100.0   # one arc turns at most this much
CORNER_DEG = 0.5       # an isolated tangent jump (between neighbouring samples) of at least this is a corner (pivot)
CUSP_DEG = 170.0       # a turn this sharp (the path doubles back) is not supported
PIVOT = 1e-6           # a corner is an arc of this length: the tool turns on the spot (radius ~ 0)

Err = str              # functions return a solid / data, or an error text


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


# ------------------------------------------------------------------ arc fit
def _dist_polyline(A, Q):
    """Shortest distance of the points A (n,2) to the polyline Q (m,2), vectorised."""
    if len(Q) < 2:
        return np.hypot(A[:, 0] - Q[0, 0], A[:, 1] - Q[0, 1])
    a, b = Q[:-1], Q[1:]
    ab = b - a
    l2 = np.maximum((ab ** 2).sum(1), 1e-18)
    ap = A[:, None, :] - a[None, :, :]
    t = np.clip((ap * ab[None, :, :]).sum(2) / l2[None, :], 0.0, 1.0)
    proj = a[None, :, :] + t[:, :, None] * ab[None, :, :]
    return np.sqrt(((A[:, None, :] - proj) ** 2).sum(2)).min(1)


def _fit_chain(P, tol=0.05, tol_ang_deg=0.5):
    """P: dense ordered path points (N,2). Returns (psi0, arcs, S, psi): arcs = [(k, length)] with signed curvature k.
    Every arc starts from the end tangent of the previous one (G1) and passes through a true path point; it is
    stretched as far as the path deviates at most tol (mm) and the tangent at most tol_ang_deg from it."""
    P = np.asarray(P, float)[:, :2]
    n = len(P)
    seg = np.hypot(*np.diff(P, axis=0).T)
    S = np.r_[0, np.cumsum(seg)]
    dP = np.gradient(P, S, axis=0, edge_order=2)
    psi = np.unwrap(np.arctan2(dP[:, 1], dP[:, 0]))
    # the end tangent must be as close as the position: a tangent error d over an arc of length L bends the next arc by
    # about L * d (tol / 25 rad is ~ tol mm over a 25 mm arc), never looser than tol_ang_deg
    tol_ang = min(math.radians(tol_ang_deg), max(tol / 25.0, 1e-4))
    max_turn = math.radians(MAX_TURN_DEG)


    def arc_to(Pc, th, Q):
        ch = Q - Pc
        c = float(np.hypot(*ch))
        ang = _wrap(math.atan2(ch[1], ch[0]) - th)
        if abs(ang) < 5e-7:                                  # turns less than 1e-6 rad: a straight line
            return 0.0, c
        R = c / (2 * math.sin(abs(ang)))
        return math.copysign(1.0 / R, 2 * ang), R * 2 * abs(ang)

    def ok(Pc, th, a, b):
        k, ln = arc_to(Pc, th, P[b])
        if abs(k * ln) > max_turn or abs(_wrap(th + k * ln - psi[b])) > tol_ang:
            return False
        pts = P[a:b + 1]
        if abs(k) < 1e-12:
            d = np.abs((pts[:, 0] - Pc[0]) * math.sin(th) - (pts[:, 1] - Pc[1]) * math.cos(th))
            return bool(d.max() <= tol)
        C = Pc + np.array([-math.sin(th), math.cos(th)]) / k
        dev1 = np.abs(np.hypot(pts[:, 0] - C[0], pts[:, 1] - C[1]) - 1 / abs(k)).max()
        s = np.linspace(0, ln, max(3, int(ln / 1.0) + 1))
        ph = th + k * s
        A = Pc[None, :] + np.stack([np.sin(ph) - math.sin(th), -(np.cos(ph) - math.cos(th))], 1) / k
        return bool(max(dev1, _dist_polyline(A, pts).max()) <= tol)

    arcs = []
    a = 0
    Pc = P[0].copy()
    th = psi[0]
    while a < n - 1:
        lo, hi, step = a + 1, None, 1
        while True:
            b = min(n - 1, a + step)
            if ok(Pc, th, a, b):
                lo = b
                if b == n - 1:
                    break
                step *= 2
            else:
                hi = b
                break
        if hi is not None:
            while hi - lo > 1:
                mid = (lo + hi) // 2
                if ok(Pc, th, a, mid):
                    lo = mid
                else:
                    hi = mid
        k, ln = arc_to(Pc, th, P[lo])
        arcs.append((k, ln))
        th += k * ln
        Pc = P[lo].copy()
        a = lo
    return float(psi[0]), arcs, S, psi


def _corners(P):
    """Indices of the sample points where the path has a corner (an isolated sharp turn between two smooth runs)."""
    d = np.diff(P, axis=0)
    ang = np.arctan2(d[:, 1], d[:, 0])
    jump = np.abs(np.array([_wrap(a) for a in np.diff(ang)]))          # jump[i]: turn at sample i + 1
    out = []
    lim = math.radians(CORNER_DEG)
    for i in np.nonzero(jump > lim)[0]:
        near = np.r_[jump[max(0, i - 3):i], jump[i + 1:i + 4]]
        if near.size == 0 or jump[i] > 2.5 * max(near.max(), 1e-4):
            out.append(int(i + 1))
    return out


def fit_arcs(P, tol=0.05, tol_ang_deg=0.5):
    """Like _fit_chain, but a path with corners (lines / arcs that meet at an angle) is cut at them; each corner becomes
    a pivot (an arc of length PIVOT that turns the tool on the spot). Returns (psi0, arcs, S, psi)."""
    P = np.asarray(P, float)[:, :2]
    cuts = [0] + [c for c in _corners(P) if 2 < c < len(P) - 3] + [len(P) - 1]
    if len(cuts) == 2:
        return _fit_chain(P, tol, tol_ang_deg)
    arcs, psi_all, psi0, th = [], [], None, None
    for a, b in zip(cuts[:-1], cuts[1:]):
        ps0, ar, _, ps = _fit_chain(P[a:b + 1], tol, tol_ang_deg)
        if psi0 is None:
            psi0, th = ps0, ps0
        else:
            dpsi = _wrap(ps0 - th)
            if abs(dpsi) > math.radians(CUSP_DEG):
                raise ValueError(translate("PimpMyFreeCAD", "Body Sweep (Analytic): the path doubles back on itself at a corner"))
            arcs.append((dpsi / PIVOT, PIVOT))
            th += dpsi
        for k, ln in ar:
            arcs.append((k, ln))
            th += k * ln
        psi_all.append(ps[:-1] if b != cuts[-1] else ps)
    seg = np.hypot(*np.diff(P, axis=0).T)
    S = np.r_[0, np.cumsum(seg)]
    psi = np.unwrap(np.concatenate(psi_all))
    return float(psi0), arcs, S, psi


def _centre(P, psi, k, ln):
    """Rotation centre of an arc (for a pivot: the path point itself)."""
    if ln <= 2 * PIVOT:
        return P[0], P[1]
    return P[0] - math.sin(psi) / k, P[1] + math.cos(psi) / k


def _pose_next(P, psi, k, ln):
    th = k * ln
    if ln <= 2 * PIVOT:                                    # corner: turn on the spot
        return (P[0], P[1]), psi + th
    if abs(k) < 1e-12:
        return (P[0] + ln * math.cos(psi), P[1] + ln * math.sin(psi)), psi
    C = (P[0] - math.sin(psi) / k, P[1] + math.cos(psi) / k)
    dx, dy = P[0] - C[0], P[1] - C[1]
    return (C[0] + dx * math.cos(th) - dy * math.sin(th), C[1] + dx * math.sin(th) + dy * math.cos(th)), psi + th


def _arc_wire(psi0, arcs):
    P = (0.0, 0.0)
    psi = psi0
    edges = []
    for k, ln in arcs:
        Q, psi2 = _pose_next(P, psi, k, ln)
        if ln <= 2 * PIVOT:
            psi = psi2
            continue
        if abs(k) < 1e-12:
            edges.append(Part.LineSegment(V(P[0], P[1], 0), V(Q[0], Q[1], 0)).toShape())
        else:
            ph = psi + k * ln / 2
            m = (P[0] + (math.sin(ph) - math.sin(psi)) / k, P[1] - (math.cos(ph) - math.cos(psi)) / k)
            edges.append(Part.Arc(V(P[0], P[1], 0), V(m[0], m[1], 0), V(Q[0], Q[1], 0)).toShape())
        P, psi = Q, psi2
    return Part.Wire(edges)


# ------------------------------------------------------------------ fuse
def _fuse(a, b, tol):
    """OCC fuse of two pieces; sometimes a valid pair fails (null result) at one tolerance: retry with others."""
    last = None
    for f in (1.0, 10.0, 100.0, 0.1):
        try:
            r = a.fuse(b, tol * f)
            if not r.isNull() and (r.Volume > 0 or abs(r.Area) > 0):
                return r.removeSplitter()
        except Exception as e:                              # "Null shape"
            last = e
    raise RuntimeError("fuse failed: %s" % last)


def _tree(lst, tol, cancel=None):
    lst = list(lst)
    while len(lst) > 1:
        if cancel is not None and cancel.is_set():
            raise RuntimeError("cancelled")
        n = [_fuse(lst[i], lst[i + 1], tol) for i in range(0, len(lst) - 1, 2)]
        if len(lst) % 2:
            n.append(lst[-1])
        lst = n
    return lst[0]


# ------------------------------------------------------------------ layers (path starts at the origin)
def _cyl(x, y, R, z0, z1):
    return Part.makeCylinder(R, z1 - z0, V(x, y, z0), V(0, 0, 1))


def layer_disc(psi0, arcs, c, R, z0, z1, tol):
    """Disc section (centre c, radius R)."""
    if math.hypot(c[0], c[1]) < 1e-6:
        tight = any(ln > 2 * PIVOT and abs(k) > 1e-12 and 1.0 / abs(k) <= R * 1.0001 for k, ln in arcs)
        try:
            if tight:
                raise ValueError("tight")             # an offset of the chain would fold: use the pieces below
            off = _arc_wire(psi0, arcs).makeOffset2D(R, 0, False, False, False)
            f = Part.Face(off)
            f.translate(V(0, 0, z0))
            s = f.extrude(V(0, 0, z1 - z0))
            if s.isValid() and s.Volume > 0:
                return s
        except Exception:
            pass                                      # the offset failed: build it from the arcs below
    P = (0.0, 0.0)
    psi = psi0
    pieces = []
    for k, ln in arcs:
        cs, sn = math.cos(psi - psi0), math.sin(psi - psi0)
        cx, cy = P[0] + cs * c[0] - sn * c[1], P[1] + sn * c[0] + cs * c[1]
        pieces.append(_cyl(cx, cy, R, z0, z1))
        if abs(k) < 1e-12:
            ux, uy = math.cos(psi), math.sin(psi)
            q = [V(cx - uy * R, cy + ux * R, z0), V(cx + uy * R, cy - ux * R, z0),
                 V(cx + uy * R + ux * ln, cy - ux * R + uy * ln, z0), V(cx - uy * R + ux * ln, cy + ux * R + uy * ln, z0)]
            pieces.append(Part.Face(Part.makePolygon(q + [q[0]])).extrude(V(0, 0, z1 - z0)))
        else:
            Cx, Cy = _centre(P, psi, k, ln)
            rho = math.hypot(cx - Cx, cy - Cy)
            if rho <= R * 1.0001:
                # arc tighter than the tool: union of the discs = start disc + end disc + circular sector (apex = arc
                # centre, radius R + rho) over the turn; the parts folded inside are simply inside the solid
                th = k * ln
                a0 = math.degrees(math.atan2(cy - Cy, cx - Cx))
                start = a0 if th > 0 else a0 + math.degrees(th)
                sec = Part.makeCylinder(R + rho, z1 - z0, V(0, 0, z0), V(0, 0, 1), min(359.999, abs(math.degrees(th))))
                sec.rotate(V(0, 0, 0), V(0, 0, 1), start)
                sec.translate(V(Cx, Cy, 0))
                pieces.append(sec)
                P, psi = _pose_next(P, psi, k, ln)
                continue
            ex, ey = (Cx - cx) / rho, (Cy - cy) / rho
            a_, b_ = V(cx - ex * R, cy - ey * R, z0), V(cx + ex * R, cy + ey * R, z0)
            fc = Part.Face(Part.makePolygon([a_, b_, V(b_.x, b_.y, z1), V(a_.x, a_.y, z1), a_]))
            deg = math.degrees(k * ln)
            pieces.append(fc.revolve(V(Cx, Cy, 0), V(0, 0, 1) if deg > 0 else V(0, 0, -1), abs(deg)))
        P, psi = _pose_next(P, psi, k, ln)
    cs, sn = math.cos(psi - psi0), math.sin(psi - psi0)
    pieces.append(_cyl(P[0] + cs * c[0] - sn * c[1], P[1] + sn * c[0] + cs * c[1], R, z0, z1))
    return _tree(pieces, tol)


def layer_poly(psi0, arcs, pts, z0, z1, tol):
    """Polygon section; pts are the corners (counter-clockwise) in the start frame (origin = path start)."""
    n = len(pts)

    def prism(P, ps):
        c, s = math.cos(ps - psi0), math.sin(ps - psi0)
        q = [V(P[0] + c * x - s * y, P[1] + s * x + c * y, z0) for x, y in pts]
        return Part.Face(Part.makePolygon(q + [q[0]])).extrude(V(0, 0, z1 - z0)), q

    pieces = []
    P = (0.0, 0.0)
    psi = psi0
    for k, ln in arcs:
        sol, q = prism(P, psi)
        pieces.append(sol)
        th = k * ln
        straight = abs(k) < 1e-12
        if not straight:
            Cx, Cy = _centre(P, psi, k, ln)
            deg = math.degrees(th)
        for i in range(n):
            a, b = q[i], q[(i + 1) % n]
            ux, uy = b.x - a.x, b.y - a.y
            l = math.hypot(ux, uy)
            if l < 1e-9:
                continue
            ux /= l
            uy /= l
            if straight:
                cuts = [0.0, l]
            else:
                sf = (Cx - a.x) * ux + (Cy - a.y) * uy                 # foot of the perpendicular from the centre
                d = abs((Cx - a.x) * uy - (Cy - a.y) * ux)
                ss = d * math.tan(min(abs(th) / 2, 1.4))               # where start and end of the face would cross
                cuts = sorted(set([0.0, l] + [c for c in (sf, sf - ss, sf + ss) if 1e-6 < c < l - 1e-6]))
            for c0, c1 in zip(cuts[:-1], cuts[1:]):
                if c1 - c0 < 1e-7:
                    continue
                q0 = V(a.x + ux * c0, a.y + uy * c0, z0)
                q1 = V(a.x + ux * c1, a.y + uy * c1, z0)
                fc = Part.Face(Part.makePolygon([q0, q1, V(q1.x, q1.y, z1), V(q0.x, q0.y, z1), q0]))
                if straight:
                    r = fc.extrude(V(ln * math.cos(psi), ln * math.sin(psi), 0))
                else:
                    r = fc.revolve(V(Cx, Cy, 0), V(0, 0, 1) if deg > 0 else V(0, 0, -1), abs(deg))
                if abs(r.Volume) < 1e-6:                               # edge parallel to the motion: no volume
                    continue
                if r.Volume < 0:
                    r = r.copy()
                    r.reverse()
                if not r.isValid() or r.Volume <= 0:
                    raise RuntimeError("revolve piece invalid")
                pieces.append(r)
        P, psi = _pose_next(P, psi, k, ln)
    pieces.append(prism(P, psi)[0])
    return _tree(pieces, tol)


def layer_segs(psi0, arcs, segs, z0, z1, tol):
    """Section made of straight lines and circular arcs. segs (start frame, origin = path start):
    ("L", x0, y0, x1, y1) or ("A", cx, cy, r, lo, hi) with lo < hi the counter-clockwise angle interval."""
    h = z1 - z0

    def tf(P, ps, x, y):
        c, s_ = math.cos(ps - psi0), math.sin(ps - psi0)
        return P[0] + c * x - s_ * y, P[1] + s_ * x + c * y

    def arc_edge(cx, cy, r, lo, hi, zz):
        circ = Part.Circle(V(cx, cy, zz), V(0, 0, 1), r)
        return Part.ArcOfCircle(circ, lo, hi).toShape()

    def prism(P, ps):
        es = []
        for g in segs:
            if g[0] == "L":
                a = tf(P, ps, g[1], g[2])
                b = tf(P, ps, g[3], g[4])
                es.append(Part.LineSegment(V(a[0], a[1], z0), V(b[0], b[1], z0)).toShape())
            else:
                c = tf(P, ps, g[1], g[2])
                d = ps - psi0
                es.append(arc_edge(c[0], c[1], g[3], g[4] + d, g[5] + d, z0))
        w = Part.Wire(Part.sortEdges(es)[0])
        return Part.Face(w).extrude(V(0, 0, h)), None

    def check(r):
        if abs(r.Volume) < 1e-6:
            return None
        if r.Volume < 0:
            r = r.copy()
            r.reverse()
        if not r.isValid() or r.Volume <= 0:
            raise RuntimeError("revolve piece invalid")
        return r

    pieces = []
    P = (0.0, 0.0)
    psi = psi0
    for k, ln in arcs:
        sol, _ = prism(P, psi)
        pieces.append(sol)
        th = k * ln
        straight = abs(k) < 1e-12
        if not straight:
            Cx, Cy = _centre(P, psi, k, ln)
            deg = math.degrees(th)
            axis = V(0, 0, 1) if deg > 0 else V(0, 0, -1)
        for g in segs:
            if g[0] == "L":
                a = tf(P, psi, g[1], g[2])
                b = tf(P, psi, g[3], g[4])
                ux, uy = b[0] - a[0], b[1] - a[1]
                l = math.hypot(ux, uy)
                if l < 1e-9:
                    continue
                ux /= l
                uy /= l
                if straight:
                    cuts = [0.0, l]
                else:
                    sf = (Cx - a[0]) * ux + (Cy - a[1]) * uy
                    d = abs((Cx - a[0]) * uy - (Cy - a[1]) * ux)
                    ss = d * math.tan(min(abs(th) / 2, 1.4))
                    cuts = sorted(set([0.0, l] + [c for c in (sf, sf - ss, sf + ss) if 1e-6 < c < l - 1e-6]))
                for c0, c1 in zip(cuts[:-1], cuts[1:]):
                    if c1 - c0 < 1e-7:
                        continue
                    q0 = V(a[0] + ux * c0, a[1] + uy * c0, z0)
                    q1 = V(a[0] + ux * c1, a[1] + uy * c1, z0)
                    fc = Part.Face(Part.makePolygon([q0, q1, V(q1.x, q1.y, z1), V(q0.x, q0.y, z1), q0]))
                    r = fc.extrude(V(ln * math.cos(psi), ln * math.sin(psi), 0)) if straight else \
                        fc.revolve(V(Cx, Cy, 0), axis, abs(deg))
                    r = check(r)
                    if r is not None:
                        pieces.append(r)
            else:
                c = tf(P, psi, g[1], g[2])
                d = psi - psi0
                lo, hi, rr = g[4] + d, g[5] + d, g[3]
                cuts = [lo, hi]
                if not straight:
                    dx, dy = c[0] - Cx, c[1] - Cy
                    if math.hypot(dx, dy) > 1e-9:                       # nearest / farthest point from the centre
                        a1 = math.atan2(-dy, -dx)
                        for aa in (a1, a1 + math.pi):
                            aa = lo + ((aa - lo) % (2 * math.pi))
                            if lo + 1e-6 < aa < hi - 1e-6:
                                cuts.append(aa)
                    # where the arc meets its own end-pose copy (rotated about the centre): the swept patch would cross
                    cs_, sn_ = math.cos(th), math.sin(th)
                    c2 = (Cx + cs_ * dx - sn_ * dy, Cy + sn_ * dx + cs_ * dy)
                    ddx, ddy = c2[0] - c[0], c2[1] - c[1]
                    dd = math.hypot(ddx, ddy)
                    if 1e-9 < dd < 2 * rr:
                        hh = math.sqrt(rr * rr - dd * dd / 4)
                        mx, my = 0.5 * (c[0] + c2[0]), 0.5 * (c[1] + c2[1])
                        nx_, ny_ = -ddy / dd, ddx / dd
                        for sg in (1, -1):
                            aa = math.atan2(my + sg * hh * ny_ - c[1], mx + sg * hh * nx_ - c[0])
                            aa = lo + ((aa - lo) % (2 * math.pi))
                            if lo + 1e-6 < aa < hi - 1e-6:
                                cuts.append(aa)
                cuts = sorted(set(cuts))

                def piece(a0, a1_, depth=0):
                    e = arc_edge(c[0], c[1], rr, a0, a1_, z0)
                    fc = e.extrude(V(0, 0, h))
                    try:
                        r = fc.extrude(V(ln * math.cos(psi), ln * math.sin(psi), 0)) if straight else \
                            fc.revolve(V(Cx, Cy, 0), axis, abs(deg))
                        return [x for x in [check(r)] if x is not None]
                    except RuntimeError:
                        if depth >= 3:
                            raise
                        m = 0.5 * (a0 + a1_)
                        return piece(a0, m, depth + 1) + piece(m, a1_, depth + 1)
                for a0, a1_ in zip(cuts[:-1], cuts[1:]):
                    if a1_ - a0 > 1e-7:
                        pieces += piece(a0, a1_)
        P, psi = _pose_next(P, psi, k, ln)
    pieces.append(prism(P, psi)[0])
    return _tree(pieces, tol)


def layer_segs2d(psi0, arcs, segs, z0, z1, tol):
    """Section made of straight lines and circular arcs. segs (start frame, origin = path start):
    ("L", x0, y0, x1, y1) or ("A", cx, cy, r, lo, hi) with lo < hi the counter-clockwise angle interval."""
    h = z1 - z0

    def tf(P, ps, x, y):
        c, s_ = math.cos(ps - psi0), math.sin(ps - psi0)
        return P[0] + c * x - s_ * y, P[1] + s_ * x + c * y

    def arc_edge(cx, cy, r, lo, hi, zz):
        circ = Part.Circle(V(cx, cy, zz), V(0, 0, 1), r)
        return Part.ArcOfCircle(circ, lo, hi).toShape()

    def prism(P, ps):
        es = []
        for g in segs:
            if g[0] == "L":
                a = tf(P, ps, g[1], g[2])
                b = tf(P, ps, g[3], g[4])
                es.append(Part.LineSegment(V(a[0], a[1], z0), V(b[0], b[1], z0)).toShape())
            else:
                c = tf(P, ps, g[1], g[2])
                d = ps - psi0
                es.append(arc_edge(c[0], c[1], g[3], g[4] + d, g[5] + d, z0))
        w = Part.Wire(Part.sortEdges(es)[0])
        return Part.Face(w), None

    def check(r):
        if r.isNull() or r.Area < 1e-6:
            return None
        if not r.isValid():
            raise RuntimeError("revolve piece invalid")
        try:                                                # a flat region: give it a true Plane (a SurfaceOfRevolution
            q = Part.Face(Part.Wire(Part.sortEdges(r.Faces[0].OuterWire.Edges)[0]))   # of an arc: Boolean fails)
            if q.normalAt(0, 0).z < 0:
                q.reverse()
            r = q
        except Exception:
            pass
        return r

    pieces = []
    P = (0.0, 0.0)
    psi = psi0
    for k, ln in arcs:
        sol, _ = prism(P, psi)
        pieces.append(sol)
        th = k * ln
        straight = abs(k) < 1e-12
        if not straight:
            Cx, Cy = _centre(P, psi, k, ln)
            deg = math.degrees(th)
            axis = V(0, 0, 1) if deg > 0 else V(0, 0, -1)
        for g in segs:
            if g[0] == "L":
                a = tf(P, psi, g[1], g[2])
                b = tf(P, psi, g[3], g[4])
                ux, uy = b[0] - a[0], b[1] - a[1]
                l = math.hypot(ux, uy)
                if l < 1e-9:
                    continue
                ux /= l
                uy /= l
                if straight:
                    cuts = [0.0, l]
                else:
                    sf = (Cx - a[0]) * ux + (Cy - a[1]) * uy
                    d = abs((Cx - a[0]) * uy - (Cy - a[1]) * ux)
                    ss = d * math.tan(min(abs(th) / 2, 1.4))
                    cuts = sorted(set([0.0, l] + [c for c in (sf, sf - ss, sf + ss) if 1e-6 < c < l - 1e-6]))
                for c0, c1 in zip(cuts[:-1], cuts[1:]):
                    if c1 - c0 < 1e-7:
                        continue
                    q0 = V(a[0] + ux * c0, a[1] + uy * c0, z0)
                    q1 = V(a[0] + ux * c1, a[1] + uy * c1, z0)
                    fc = Part.LineSegment(q0, q1).toShape()
                    r = fc.extrude(V(ln * math.cos(psi), ln * math.sin(psi), 0)) if straight else \
                        fc.revolve(V(Cx, Cy, 0), axis, abs(deg))
                    r = check(r)
                    if r is not None:
                        pieces.append(r)
            else:
                c = tf(P, psi, g[1], g[2])
                d = psi - psi0
                lo, hi, rr = g[4] + d, g[5] + d, g[3]
                cuts = [lo, hi]
                if not straight:
                    dx, dy = c[0] - Cx, c[1] - Cy
                    if math.hypot(dx, dy) > 1e-9:                       # nearest / farthest point from the centre
                        a1 = math.atan2(-dy, -dx)
                        for aa in (a1, a1 + math.pi):
                            aa = lo + ((aa - lo) % (2 * math.pi))
                            if lo + 1e-6 < aa < hi - 1e-6:
                                cuts.append(aa)
                    # where the arc meets its own end-pose copy (rotated about the centre): the swept patch would cross
                    cs_, sn_ = math.cos(th), math.sin(th)
                    c2 = (Cx + cs_ * dx - sn_ * dy, Cy + sn_ * dx + cs_ * dy)
                    ddx, ddy = c2[0] - c[0], c2[1] - c[1]
                    dd = math.hypot(ddx, ddy)
                    if 1e-9 < dd < 2 * rr:
                        hh = math.sqrt(rr * rr - dd * dd / 4)
                        mx, my = 0.5 * (c[0] + c2[0]), 0.5 * (c[1] + c2[1])
                        nx_, ny_ = -ddy / dd, ddx / dd
                        for sg in (1, -1):
                            aa = math.atan2(my + sg * hh * ny_ - c[1], mx + sg * hh * nx_ - c[0])
                            aa = lo + ((aa - lo) % (2 * math.pi))
                            if lo + 1e-6 < aa < hi - 1e-6:
                                cuts.append(aa)
                if straight:                                        # tangent parallel to the motion: the strip folds
                    phi = psi
                    for aa in (phi + math.pi / 2, phi - math.pi / 2):
                        aa = lo + ((aa - lo) % (2 * math.pi))
                        if lo + 1e-6 < aa < hi - 1e-6:
                            cuts.append(aa)
                cuts = sorted(set(cuts))

                def strip(a0, a1_):
                    """Region swept by an arc translated along the motion (a monotone arc: no fold): a flat face."""
                    vx, vy = ln * math.cos(psi), ln * math.sin(psi)
                    e0 = arc_edge(c[0], c[1], rr, a0, a1_, z0)
                    e1 = arc_edge(c[0] + vx, c[1] + vy, rr, a0, a1_, z0)
                    p0, p1 = e0.valueAt(e0.FirstParameter), e0.valueAt(e0.LastParameter)
                    ls = [Part.LineSegment(p1, p1 + V(vx, vy, 0)).toShape(), Part.LineSegment(p0, p0 + V(vx, vy, 0)).toShape()]
                    return Part.Face(Part.Wire(Part.sortEdges([e0, e1] + ls)[0]))

                def piece(a0, a1_, depth=0):
                    e = arc_edge(c[0], c[1], rr, a0, a1_, z0)
                    fc = e
                    try:
                        r = strip(a0, a1_) if straight else fc.revolve(V(Cx, Cy, 0), axis, abs(deg))
                        return [x for x in [check(r)] if x is not None]
                    except RuntimeError:
                        if depth >= 3:
                            raise
                        m = 0.5 * (a0 + a1_)
                        return piece(a0, m, depth + 1) + piece(m, a1_, depth + 1)
                for a0, a1_ in zip(cuts[:-1], cuts[1:]):
                    if a1_ - a0 > 1e-7:
                        pieces += piece(a0, a1_)
        P, psi = _pose_next(P, psi, k, ln)
    pieces.append(prism(P, psi)[0])
    try:                                                    # all the flat pieces in one general Boolean
        reg = pieces[0].multiFuse(pieces[1:], tol).removeSplitter() if len(pieces) > 1 else pieces[0]
    except Exception:
        reg = _tree(pieces, tol)
    faces = []
    for f in reg.Faces:
        if abs(f.normalAt(0, 0).z) > 0.99:
            if f.normalAt(0, 0).z < 0:
                f = f.copy()
                f.reverse()
            faces.append(f)
    if not faces:
        raise RuntimeError("section sweep failed")
    sol = [f.extrude(V(0, 0, h)) for f in faces]
    return sol[0] if len(sol) == 1 else _tree(sol, tol)


def _cone_pieces(psi0, arcs, R0, R1, z0, z1, tol):
    """The cone section built piece by piece: a cone at both ends, a ruled prism per straight run and a revolve of the
    trapezoid profile per arc (a pivot adds nothing: the cone is centred on the path)."""
    h = z1 - z0
    P = (0.0, 0.0)
    psi = psi0
    pieces = [Part.makeCone(R0, R1, h, V(0, 0, z0), V(0, 0, 1))]
    for k, ln in arcs:
        if ln > 2 * PIVOT:
            if abs(k) < 1e-12:
                ux, uy = math.cos(psi), math.sin(psi)

                def quad(R, z):
                    q = [V(P[0] - uy * R, P[1] + ux * R, z), V(P[0] + uy * R, P[1] - ux * R, z),
                         V(P[0] + uy * R + ux * ln, P[1] - ux * R + uy * ln, z),
                         V(P[0] - uy * R + ux * ln, P[1] + ux * R + uy * ln, z)]
                    return Part.Face(Part.makePolygon(q + [q[0]]))
                pieces.append(Part.makeLoft([quad(R0, z0).OuterWire, quad(R1, z1).OuterWire], True, True))
            else:
                Cx, Cy = _centre(P, psi, k, ln)
                rho = math.hypot(P[0] - Cx, P[1] - Cy)
                if rho <= max(R0, R1) * 1.0001:
                    raise ValueError(translate("PimpMyFreeCAD", "Body Sweep (Analytic): an arc of the path is tighter than the round tool section"))
                ex, ey = (Cx - P[0]) / rho, (Cy - P[1]) / rho
                pts = [V(P[0] - ex * R0, P[1] - ey * R0, z0), V(P[0] + ex * R0, P[1] + ey * R0, z0),
                       V(P[0] + ex * R1, P[1] + ey * R1, z1), V(P[0] - ex * R1, P[1] - ey * R1, z1)]
                fc = Part.Face(Part.makePolygon(pts + [pts[0]]))
                deg = math.degrees(k * ln)
                pieces.append(fc.revolve(V(Cx, Cy, 0), V(0, 0, 1) if deg > 0 else V(0, 0, -1), abs(deg)))
        P, psi = _pose_next(P, psi, k, ln)
    pieces.append(Part.makeCone(R0, R1, h, V(P[0], P[1], z0), V(0, 0, 1)))
    return _tree(pieces, tol)


def layer_cone(psi0, arcs, R0, R1, z0, z1, tol):
    """Conical section (centred on the path): ruled loft between the offsets of the path at z0 (R0) and z1 (R1);
    every arc sweeps the cone to a cone around the arc centre, i.e. a ruled surface between concentric arcs."""
    for k, ln in arcs:
        if ln > 2 * PIVOT and abs(k) > 1e-12 and 1.0 / abs(k) <= max(R0, R1) * 1.0001:
            raise ValueError(translate("PimpMyFreeCAD", "Body Sweep (Analytic): an arc of the path is tighter than the round tool section"))
    w = _arc_wire(psi0, arcs)
    ws = []
    try:
        for R, z in ((R0, z0), (R1, z1)):
            o = w.makeOffset2D(R, 0, False, False, False)
            o.translate(V(0, 0, z))
            ws.append(o)
        if len(ws[0].Edges) != len(ws[1].Edges):
            raise RuntimeError("cone offsets differ")
    except Exception:
        return _cone_pieces(psi0, arcs, R0, R1, z0, z1, tol)    # e.g. a straight path has no plane to offset in
    s = Part.makeLoft(ws, True, True)
    s = Part.Solid(s.Shells[0]) if s.ShapeType != "Solid" and s.Shells else s
    s.fix(1e-6, 1e-6, 1e-6)
    if s.Volume < 0:
        s.reverse()
    if not s.isValid() or abs(s.Volume) < 1e-9:
        raise RuntimeError("cone loft invalid")
    return s



# ---------------------------------------------------------------------------------------------------------------
# Slice method: for tools the layer method cannot read (horizontal cylinders, slanted or curved faces). On every arc
# the tool is cut by planes perpendicular to the path tangent; each cut is a transverse face, which revolves (arc) or
# extrudes (line) into a clean solid. The union of these, the tool at the start and the tool at the end is the sweep.
# The result is exact in the limit of many cuts; with SLICES cuts it is within about 0.1 % in volume.
# ---------------------------------------------------------------------------------------------------------------
SLICES = 17
QUANT_LAYERS = 16          # tools with curved / slanted faces: layers per varying span (stair-step approximation)
SLICE_MAX_ARCS = 8


def _tool_at(tl, psi, psi0, P):
    t = tl.copy()
    t.rotate(V(0, 0, 0), V(0, 0, 1), math.degrees(psi - psi0))
    t.translate(V(P[0], P[1], 0))
    return t


def sweep_slices(tl, psi0, arcs, tol, prog=None, cancel=None, n=SLICES):
    """Sweep of the solid tl (local frame, path starts at the origin) along the arcs; Solid or error text."""
    real = [a for a in arcs if a[1] > 2 * PIVOT]
    if len(real) > SLICE_MAX_ARCS:
        return translate("PimpMyFreeCAD", "Body Sweep (Analytic): this tool needs the slice method, which handles at most %d arcs / lines; "
                 "use another method") % SLICE_MAX_ARCS
    P, psi = (0.0, 0.0), psi0
    pieces = [_tool_at(tl, psi, psi0, P)]
    try:
        for i, (k, ln) in enumerate(arcs):
            if cancel is not None and cancel.is_set():
                return "cancelled"
            Q, psi2 = _pose_next(P, psi, k, ln)
            if ln > 2 * PIVOT:
                if prog:
                    prog(translate("PimpMyFreeCAD", "Analytic sweep: slicing the tool (%d of %d)...") % (i + 1, len(arcs)))
                tp = _tool_at(tl, psi, psi0, P)
                tx, ty = math.cos(psi), math.sin(psi)
                bb = tp.BoundBox
                ds = [x * tx + y * ty for x in (bb.XMin, bb.XMax) for y in (bb.YMin, bb.YMax)]
                lo, hi = min(ds), max(ds)
                deg = math.degrees(k * ln)
                for j in range(n):
                    d = lo + (hi - lo) * (0.001 + 0.998 * j / (n - 1))
                    wires = tp.slice(V(tx, ty, 0), d)
                    if not wires:
                        continue
                    f = Part.makeFace(wires, "Part::FaceMakerBullseye")
                    if f.Area < 1e-9:
                        continue
                    if abs(k) < 1e-12:
                        pieces.append(f.extrude(V(tx * ln, ty * ln, 0)))
                    else:
                        Cx, Cy = _centre(P, psi, k, ln)
                        pieces.append(f.revolve(V(Cx, Cy, 0), V(0, 0, 1) if deg > 0 else V(0, 0, -1), abs(deg)))
            P, psi = Q, psi2
            pieces.append(_tool_at(tl, psi, psi0, P))
        good = []
        for p_ in pieces:
            if p_.isNull() or not p_.isValid():
                continue
            if p_.Volume < 0:                              # a section face with its normal against the motion
                p_ = p_.copy()
                p_.reverse()
            good.append(p_)
        pieces = good
        u = pieces[0]                    # one after the other: a pairwise tree gives inverted solids with these pieces
        for p_ in pieces[1:]:
            if cancel is not None and cancel.is_set():
                return "cancelled"
            v0 = u.Volume
            u = u.fuse(p_, tol)
            if u.isNull() or not u.isValid() or u.Volume < v0 * (1 - 1e-4):      # a union can never lose volume
                return translate("PimpMyFreeCAD", "Body Sweep (Analytic): the slice union failed (the result lost volume); use another method")
        return u.removeSplitter()
    except RuntimeError as e:
        return "cancelled" if str(e) == "cancelled" else translate("PimpMyFreeCAD", "Body Sweep (Analytic): the sweep failed (%s)") % e
    except Exception as e:
        return translate("PimpMyFreeCAD", "Body Sweep (Analytic): the sweep failed (%s)") % e


def _slices_wrong(tl, sol, psi0, arcs):
    """The solid against the tool at poses along the arcs."""
    from .bodysweep_check import wrong
    knots, P, psi, s = [], (0.0, 0.0), psi0, 0.0
    for k, ln in arcs:
        knots.append((s, P, psi, k, ln))
        P, psi = _pose_next(P, psi, k, ln)
        s += ln

    def pose(x):
        a, Q, ph, k, ln = next((q for q in reversed(knots) if x >= q[0]), knots[0])
        part = min(max(x - a, 0.0), ln)
        if ln <= 2 * PIVOT:
            Q, ph = _pose_next(Q, ph, k, ln)
        elif part > 0:
            Q, ph = _pose_next(Q, ph, k, part)
        c, d = math.cos(ph - psi0), math.sin(ph - psi0)
        return np.array([[c, -d, 0], [d, c, 0], [0, 0, 1.0]]), np.array([Q[0], Q[1], 0.0])
    return wrong(tl, sol, pose, s) is not None


def _job(args):
    """One layer -> BREP text (also the entry point of the worker processes)."""
    psi0, arcs, layer, tol = args
    if layer["kind"] == "disc":
        s = layer_disc(psi0, arcs, layer["c"], layer["R"], layer["z0"], layer["z1"], tol)
    elif layer["kind"] == "cone":
        s = layer_cone(psi0, arcs, layer["R"], layer["R1"], layer["z0"], layer["z1"], tol)
    elif "segs" in layer:
        try:
            s = layer_segs2d(psi0, arcs, layer["segs"], layer["z0"], layer["z1"], tol)
        except (RuntimeError, ValueError):
            s = layer_segs(psi0, arcs, layer["segs"], layer["z0"], layer["z1"], tol)
    else:
        s = layer_poly(psi0, arcs, layer["pts"], layer["z0"], layer["z1"], tol)
    return s.exportBrepToString()


def _freecadcmd():
    base = os.path.dirname(sys.executable)
    for n in ("freecadcmd", "FreeCADCmd", "FreeCADCmd.exe", "freecadcmd.exe", "freecadcmd-python"):
        q = os.path.join(base, n)
        if os.path.exists(q):
            return q
    import shutil
    return shutil.which("freecadcmd") or shutil.which("FreeCADCmd")


def _parallel(jobs, workers, cancel=None, progress=None):
    """Every layer in its own freecadcmd process. Returns the BREP texts, or None if the processes could not be used."""
    import json
    import shutil
    # subprocess: runs FreeCAD's own freecadcmd on a script written just above, argument list, no shell
    import subprocess  # nosec B404
    import tempfile
    exe = _freecadcmd()
    if exe is None:
        return None
    tmp = tempfile.mkdtemp(prefix="pimpmyfreecad_arcs_")
    try:
        results = [None] * len(jobs)
        pending = list(range(len(jobs)))
        running = {}
        t0 = time.time()
        while pending or running:
            if cancel is not None and cancel.is_set():
                for pr in running.values():
                    pr.kill()
                raise RuntimeError("cancelled")
            while pending and len(running) < workers:
                i = pending.pop(0)
                psi0, arcs, layer, tol = jobs[i]
                with open(os.path.join(tmp, "job%d.json" % i), "w", encoding="utf-8") as f:
                    json.dump(dict(psi0=psi0, arcs=[list(a) for a in arcs], layer=layer, tol=tol), f)
                sc = os.path.join(tmp, "job%d.py" % i)
                with open(sc, "w", encoding="utf-8") as f:
                    f.write("import json\n"
                            "from freecad.PimpMyFreeCAD import bodysweep_arcs as A\n"
                            "with open(%r, encoding='utf-8') as fh:\n"
                            "    J = json.load(fh)\n"
                            "b = A._job((J['psi0'], [tuple(a) for a in J['arcs']], J['layer'], J['tol']))\n"
                            "with open(%r, 'w', encoding='utf-8') as fh:\n"
                            "    fh.write(b)\n"
                            % (os.path.join(tmp, "job%d.json" % i), os.path.join(tmp, "out%d.brep" % i)))
                running[i] = subprocess.Popen([exe, sc],  # nosec B603
                                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for i in list(running):
                if running[i].poll() is not None:
                    out = os.path.join(tmp, "out%d.brep" % i)
                    if not os.path.exists(out):
                        return None
                    with open(out, encoding="utf-8") as f:
                        results[i] = f.read()
                    del running[i]
            if progress:
                progress(translate("PimpMyFreeCAD", "Analytic sweep... %d s") % (time.time() - t0))
            time.sleep(0.05)
        return results
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------ path and tool analysis
def path_frame(pts, hint_dir=None):
    """Plane of a planar path: (origin, ex, ey, ez) or an error text. ex = start tangent. Collinear paths: any plane
    through the line (ez is chosen by hint_dir, else world Z)."""
    pts = np.asarray(pts, float)
    L = float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum())
    c = pts.mean(axis=0)
    _, sv, vt = np.linalg.svd(pts - c, full_matrices=False)
    k = min(5, len(pts) - 1)
    t = pts[k] - pts[0]
    t /= np.linalg.norm(t)
    if sv[1] < 1e-7 * max(L, 1.0):                         # straight line
        ez = np.array(hint_dir if hint_dir is not None else (0, 0, 1.0), float)
        ez = ez - t * (ez @ t)
        if np.linalg.norm(ez) < 1e-6:
            ez = np.array([1.0, 0, 0]) if abs(t[0]) < 0.9 else np.array([0, 1.0, 0])
            ez = ez - t * (ez @ t)
        ez /= np.linalg.norm(ez)
    else:
        ez = vt[2]
        dist = np.abs((pts - c) @ ez).max()
        if dist > max(1e-3, 2e-4 * L):
            return translate("PimpMyFreeCAD", "Body Sweep (Analytic): this method works only with 2D (planar) paths; this path is 3D. "
                     "Use the Ray-traced or the Exact method")
        t = t - ez * (t @ ez)
        t /= np.linalg.norm(t)
    ey = np.cross(ez, t)
    return pts[0], t, ey, ez


def _matrix(p0, ex, ey, ez):
    """World -> local (x' = ex.(x-p0), y' = ey.(x-p0), z' = ez.(x-p0))."""
    rows = []
    for e in (ex, ey, ez):
        rows += [float(e[0]), float(e[1]), float(e[2]), float(-(e @ p0))]
    return App.Matrix(*(rows + [0, 0, 0, 1]))


def _slice_radius(tool_local, z):
    w = tool_local.slice(V(0, 0, 1), z)
    if len(w) == 1 and len(w[0].Edges) == 1 and isinstance(w[0].Edges[0].Curve, Part.Circle):
        return w[0].Edges[0].Curve.Radius
    return None


def tool_layers(tool_local):
    """Layers of the tool (in the local frame) along local Z, or an error text. [{kind, z0, z1, ...}]"""
    levels = [tool_local.BoundBox.ZMin, tool_local.BoundBox.ZMax]
    quant = False
    tool_layers.approx = 0
    for f in tool_local.Faces:
        s = f.Surface
        if isinstance(s, Part.Plane):
            nz = abs(s.Axis.z)
            if nz > 1 - 1e-6:
                levels.append(f.BoundBox.ZMin)
            elif nz > 1e-6:
                quant = True
                levels += [f.BoundBox.ZMin, f.BoundBox.ZMax]
        elif isinstance(s, Part.Cylinder) and abs(abs(s.Axis.z) - 1) < 1e-6:
            continue
        elif isinstance(s, Part.Cone) and abs(abs(s.Axis.z) - 1) < 1e-6:
            levels += [f.BoundBox.ZMin, f.BoundBox.ZMax]
        else:
            quant = True                                     # curved or slanted face: a stack of thin layers
            levels += [f.BoundBox.ZMin, f.BoundBox.ZMax]
    levels = sorted(levels)
    zs = [levels[0]]
    for z in levels[1:]:
        if z - zs[-1] > 1e-6:
            zs.append(z)
    if quant:
        def _area(z):
            return sum(Part.Face(w).Area for w in tool_local.slice(V(0, 0, 1), z))
        zq = [zs[0]]
        for z0, z1 in zip(zs[:-1], zs[1:]):
            h = z1 - z0
            a = [_area(z0 + f_ * h) for f_ in (0.1, 0.5, 0.9)]
            if max(a) - min(a) > 1e-6 * max(max(a), 1.0):
                zq += [z0 + h * i / QUANT_LAYERS for i in range(1, QUANT_LAYERS)]
            zq.append(z1)
        zs = zq
        tool_layers.approx = QUANT_LAYERS
    layers = []
    for z0, z1 in zip(zs[:-1], zs[1:]):
        wires = tool_local.slice(V(0, 0, 1), 0.5 * (z0 + z1))
        if not wires:
            continue
        faces = [Part.Face(w) for w in wires]
        for i, fi in enumerate(faces):                       # a hole / cavity is not supported
            for j, fj in enumerate(faces):
                if i != j and fj.isInside(fi.CenterOfMass, 1e-6, True) and fj.Area > fi.Area:
                    return translate("PimpMyFreeCAD", "Body Sweep (Analytic): the tool has a hole or cavity in its section; not supported")
        for w in wires:
            es = w.Edges
            curv = [e.Curve for e in es]
            if len(es) == 1 and isinstance(curv[0], Part.Circle):
                cc = curv[0].Center
                h = z1 - z0
                ra = _slice_radius(tool_local, z0 + 0.25 * h)
                rb = _slice_radius(tool_local, z0 + 0.75 * h)
                if ra is not None and rb is not None and abs(ra - rb) > 1e-6 * max(ra, 1.0):
                    if math.hypot(cc.x, cc.y) > 1e-6:
                        return translate("PimpMyFreeCAD", "Body Sweep (Analytic): a conical tool must be centred on the path start")
                    sl = (rb - ra) / (0.5 * h)
                    layers.append(dict(kind="cone", c=[cc.x, cc.y], R=ra - sl * 0.25 * h, R1=rb + sl * 0.25 * h,
                                       z0=z0, z1=z1))
                    continue
                layers.append(dict(kind="disc", c=[cc.x, cc.y], R=curv[0].Radius, z0=z0, z1=z1))
                continue
            if not all(isinstance(c, (Part.Line, Part.LineSegment, Part.Circle, Part.ArcOfCircle)) for c in curv):
                return translate("PimpMyFreeCAD", "Body Sweep (Analytic): the tool section has curved edges (only straight edges and whole "
                         "circles are supported)")
            if any(isinstance(c, (Part.Circle, Part.ArcOfCircle)) for c in curv):
                # lines and circular arcs: kept exact (see layer_segs); pts is a fine polygon for the volume check
                ordered = Part.sortEdges(es)[0]
                segs, pts, cur = [], [], None
                for e in ordered:
                    p0, p1 = e.valueAt(e.FirstParameter), e.valueAt(e.LastParameter)
                    if cur is not None and (p0 - cur).Length > (p1 - cur).Length:
                        p0, p1 = p1, p0
                    elif cur is None and len(ordered) > 1:
                        nxt = ordered[1]
                        n0, n1 = nxt.valueAt(nxt.FirstParameter), nxt.valueAt(nxt.LastParameter)
                        if min((p0 - n0).Length, (p0 - n1).Length) < min((p1 - n0).Length, (p1 - n1).Length):
                            p0, p1 = p1, p0
                    cur = p1
                    if isinstance(e.Curve, (Part.Line, Part.LineSegment)):
                        segs.append(("L", p0.x, p0.y, p1.x, p1.y))
                        pts.append((p0.x, p0.y))
                    else:
                        c = e.Curve.Center
                        pm = e.valueAt(0.5 * (e.FirstParameter + e.LastParameter))
                        a0 = math.atan2(p0.y - c.y, p0.x - c.x)
                        am = math.atan2(pm.y - c.y, pm.x - c.x)
                        a1 = math.atan2(p1.y - c.y, p1.x - c.x)
                        ccw = ((am - a0) % (2 * math.pi)) < ((a1 - a0) % (2 * math.pi)) or abs(a1 - a0) < 1e-12
                        lo, hi = (a0, a0 + ((a1 - a0) % (2 * math.pi))) if ccw else (a1, a1 + ((a0 - a1) % (2 * math.pi)))
                        if hi - lo < 1e-9:
                            hi = lo + 2 * math.pi
                        segs.append(("A", c.x, c.y, e.Curve.Radius, lo, hi))
                        n = max(8, int((hi - lo) * math.sqrt(e.Curve.Radius / 0.01) / 2) + 1)
                        ts = [lo + (hi - lo) * i / n for i in range(n)]
                        arc_pts = [(c.x + e.Curve.Radius * math.cos(t), c.y + e.Curve.Radius * math.sin(t)) for t in ts]
                        pts += arc_pts if ccw else arc_pts[::-1]
                layers.append(dict(kind="poly", pts=[list(p) for p in pts], segs=segs, z0=z0, z1=z1))
                continue
            pts = [(v.X, v.Y) for v in w.OrderedVertexes]
            if pts[0] == pts[-1] or math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-9:
                pts = pts[:-1]
            area = 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                             for i in range(len(pts)))
            if area < 0:
                pts = pts[::-1]
            layers.append(dict(kind="poly", pts=[list(p) for p in pts], z0=z0, z1=z1))
    return layers


# ------------------------------------------------------------------ independent volume estimate
def reference_volume(layers, P, psi, psi0, spacing):
    """Volume of the union of the layer sections at poses along the true path (shapely); None without shapely."""
    try:
        from shapely.geometry import LineString, Polygon
        from shapely.affinity import rotate, translate
        from shapely.ops import unary_union
    except Exception:
        return None
    S = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]
    n = max(2, int(S[-1] / spacing) + 1)
    idx = np.unique(np.round(np.linspace(0, len(P) - 1, n)).astype(int))
    vol = 0.0
    for L in layers:
        h = L["z1"] - L["z0"]
        if L["kind"] == "cone":
            ctr = P[idx]
            if len(ctr) < 2:
                continue
            line = LineString(ctr)
            zs = np.linspace(0, 1, 9)
            ar = [line.buffer(L["R"] + (L["R1"] - L["R"]) * u, 128).area for u in zs]
            vol += h * float(sum(0.5 * (ar[i] + ar[i + 1]) * (zs[i + 1] - zs[i]) for i in range(len(zs) - 1)))
            continue
        if L["kind"] == "disc":
            c = L["c"]
            cs, sn = np.cos(psi[idx] - psi0), np.sin(psi[idx] - psi0)
            ctr = np.stack([P[idx, 0] + cs * c[0] - sn * c[1], P[idx, 1] + sn * c[0] + cs * c[1]], 1)
            a = LineString(ctr).buffer(L["R"], 128).area if len(ctr) > 1 else 0.0
        else:
            poly = Polygon(L["pts"])
            a = unary_union([translate(rotate(poly, math.degrees(psi[i] - psi0), origin=(0, 0)), P[i, 0], P[i, 1])
                             for i in idx]).area
        vol += h * a
    return vol


# ------------------------------------------------------------------ main entry
def sweep(tool, pts3, p, cancel=None, progress=None):
    """tool: solid (world); pts3: path points (N,3) starting at the path start; p: parameters of the Body Sweep
    (orient, twist_deg, offset, fit_tol, has_support). Returns the swept solid (world) or an error text."""
    def prog(s):
        if progress:
            progress(s)

    def cancelled():
        return cancel is not None and cancel.is_set()

    if p.get("has_support"):
        return translate("PimpMyFreeCAD", "Body Sweep (Analytic): a support face is not supported; remove it or use another method")
    if p.get("orient") != "path":
        return translate("PimpMyFreeCAD", "Body Sweep (Analytic): set the orientation to 'Follow path' (the tool turns with the path)")
    if abs(float(p.get("twist_deg", 0.0))) > 1e-9:
        return translate("PimpMyFreeCAD", "Body Sweep (Analytic): twist is not supported; set it to 0 or use another method")
    if abs(float(p.get("offset", 0.0))) > 1e-9:
        return translate("PimpMyFreeCAD", "Body Sweep (Analytic): offset is not supported; set it to 0 or use another method")
    pts3 = np.asarray(pts3, float)
    if len(pts3) < 3:
        return translate("PimpMyFreeCAD", "Body Sweep: the path could not be read")
    sweep.sliced = False
    fr = path_frame(pts3)
    if isinstance(fr, str):
        return fr
    p0, ex, ey, ez = fr
    M = _matrix(p0, ex, ey, ez)
    loc = (pts3 - p0) @ np.stack([ex, ey, ez]).T
    tl = tool.copy()
    tl.transformShape(M, True)
    layers = tool_layers(tl)
    if isinstance(layers, str):
        # not a stack of sections: the slice method (transverse cuts) takes over
        tol_ = max(float(p.get("fit_tol", 0.02)), 1e-3)
        prog(translate("PimpMyFreeCAD", "Analytic sweep: fitting arcs..."))
        try:
            psi0_, arcs_, _S, _psi = fit_arcs(loc[:, :2], tol_)
        except ValueError as e:
            return str(e)
        sweep.sliced = True
        shape = sweep_slices(tl, psi0_, arcs_, max(1e-5, 2e-8 * tl.BoundBox.DiagonalLength), progress, cancel)
        if isinstance(shape, str):
            return shape
        if shape.isNull() or len(shape.Solids) != 1 or not shape.isValid():
            return layers
        sol = shape.Solids[0]
        if sol.Volume < tool.Volume * (1 - 1e-6):
            return layers
        prog(translate("PimpMyFreeCAD", "Analytic sweep: checking the volume..."))
        if _slices_wrong(tl, sol, psi0_, arcs_):           # valid for OCC, yet millimetres off
            return translate("PimpMyFreeCAD", "Body Sweep (Analytic): the result is not the right shape; use another method")
        sol = sol.copy()
        sol.transformShape(M.inverse(), True)
        sweep.notes = translate("PimpMyFreeCAD", "Analytic: slice method (%d cuts per arc), checked against the tool") % SLICES
        return sol.Solids[0] if len(sol.Solids) == 1 else sol
    if not layers:
        return translate("PimpMyFreeCAD", "Body Sweep: the tool has no solid")
    tol = max(float(p.get("fit_tol", 0.02)), 1e-3)
    prog(translate("PimpMyFreeCAD", "Analytic sweep: fitting arcs..."))
    psi0, arcs, S, psi = fit_arcs(loc[:, :2], tol)
    diag = tl.BoundBox.DiagonalLength
    ftol = max(1e-5, 2e-8 * diag)
    notes = translate("PimpMyFreeCAD", "Analytic: %d arcs, %d layers") % (len(arcs), len(layers))
    if tool_layers.approx:
        notes += translate("PimpMyFreeCAD", ", tool with curved faces approximated by thin layers (%d per curved span)") % tool_layers.approx
    if cancelled():
        return "cancelled"
    jobs = [(psi0, arcs, L, ftol) for L in layers]
    work = len(arcs) * sum(len(L.get("pts", ())) for L in layers)
    res = None
    if len(jobs) > 1 and work > 250:
        res = _parallel(jobs, min(len(jobs), max(2, (os.cpu_count() or 2) - 1)), cancel, progress)
    try:
        if res is None:
            res = []
            for i, j in enumerate(jobs):
                if cancelled():
                    return "cancelled"
                prog(translate("PimpMyFreeCAD", "Analytic sweep: layer %d of %d...") % (i + 1, len(jobs)))
                res.append(_job(j))
        solids = []
        for b in res:
            s = Part.Shape()
            s.importBrepFromString(b)
            solids.append(s)
        prog(translate("PimpMyFreeCAD", "Analytic sweep: joining the layers..."))
        shape = _tree(solids, ftol, cancel) if len(solids) > 1 else solids[0]
    except ValueError as e:
        return str(e)
    except RuntimeError as e:
        return "cancelled" if str(e) == "cancelled" else translate("PimpMyFreeCAD", "Body Sweep (Analytic): the sweep failed (%s)") % e
    if len(shape.Solids) != 1 or not shape.isValid():
        return translate("PimpMyFreeCAD", "Body Sweep (Analytic): the result is not one valid solid; try another method")
    sol = shape.Solids[0]
    if sol.Volume < tool.Volume * (1 - 1e-6):
        return translate("PimpMyFreeCAD", "Body Sweep (Analytic): the result is smaller than the tool; try another method")
    free = [e for e in sol.Edges if len(sol.ancestorsOfType(e, Part.Face)) < 2]
    if free:
        return translate("PimpMyFreeCAD", "Body Sweep (Analytic): the result is not closed; try another method")
    if VERIFY:
        prog(translate("PimpMyFreeCAD", "Analytic sweep: checking the volume..."))
        ref = reference_volume(layers, loc[:, :2], psi, psi0, max(0.5, float(S[-1]) / 600))
        if ref:
            rel = sol.Volume / ref - 1
            if abs(rel) > VERIFY_TOL:
                return translate("PimpMyFreeCAD", "Body Sweep (Analytic): the volume check failed (%.1f %% off); try another method") % (100 * rel)
            notes += translate("PimpMyFreeCAD", ", volume check %+.2f %%") % (100 * rel)
    if p.get("merge"):
        prog(translate("PimpMyFreeCAD", "Analytic sweep: merging the wall strips..."))
        try:
            mg = merge_walls(sol, tol)
        except Exception:
            mg = None
        note = translate("PimpMyFreeCAD", ", wall merge skipped")
        if mg is not None:
            m = mg[0]
            bad_edges = [e for e in m.Edges if len(m.ancestorsOfType(e, Part.Face)) < 2]
            # OCC's Volume is unreliable on long B-spline edges, so the merged solid is measured on its mesh
            if m.isValid() and not bad_edges and abs(_mesh_volume(m, max(tol, 0.02)) / sol.Volume - 1) < 2e-3:
                sol = m
                note = translate("PimpMyFreeCAD", ", walls merged (%d -> %d faces)") % (mg[1], mg[2])
        notes += note
    sol = sol.copy()
    sol.transformShape(M.inverse(), True)   # copy=True: baked into the geometry, Placement stays identity
    sol = sol.Solids[0] if len(sol.Solids) == 1 else sol
    sweep.notes = notes
    return sol


sweep.notes = ""
sweep.sliced = False       # the last run needed the slice method: the 2D method could not read the tool


# ---------------------------------------------------------------------------------------------------------------
# Merging the arc strips: a swept wall is one face per arc (dozens of narrow cylinder strips). Optional step: every
# smooth run of vertical wall faces (same height, G1 across the shared vertical edge) becomes ONE B-spline face. The
# curve is fitted to the arcs within `tol`; the horizontal faces get the same curve in their boundary.
# ---------------------------------------------------------------------------------------------------------------
def _mesh_volume(shape, deflection):
    V, Tr = shape.tessellate(deflection)
    V = np.array([[v.x, v.y, v.z] for v in V])
    Tr = np.array(Tr)
    a, b, c = V[Tr[:, 0]], V[Tr[:, 1]], V[Tr[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


def _vertical_face(f, ztol=1e-6):
    s = f.Surface
    if isinstance(s, Part.Cylinder):
        return abs(abs(s.Axis.z) - 1) < 1e-9
    if isinstance(s, Part.Plane):
        return abs(s.Axis.z) < 1e-9
    return False


def _is_vertical_edge(e):
    if len(e.Vertexes) != 2:
        return False
    a, b = e.Vertexes[0].Point, e.Vertexes[1].Point
    return abs(a.x - b.x) < 1e-6 and abs(a.y - b.y) < 1e-6 and abs(a.z - b.z) > 1e-6


def _split_closed(run):
    """Closed run of edges -> two open runs of about the same length (a closed loop cannot be one open B-spline)."""
    tot = sum(e.Length for e in run)
    acc, k = 0.0, 0
    for k, e in enumerate(run):
        acc += e.Length
        if acc >= tot / 2:
            break
    k = max(1, min(k + 1, len(run) - 1))
    return [run[:k], run[k:]]


def _why(k):
    merge_walls.why = k
    return None


def _exact_curve(run):
    """One B-spline equal to the ordered chain of edges (exact: the arcs are only joined), or None."""
    cs = []
    for e in run:
        try:
            cs.append(e.Curve.toBSpline(e.FirstParameter, e.LastParameter))
        except Exception:
            return None
    if len(cs) == 1:
        return cs[0]
    a0, a1, b0, b1 = cs[0].StartPoint, cs[0].EndPoint, cs[1].StartPoint, cs[1].EndPoint
    if min((a0 - b0).Length, (a0 - b1).Length) < min((a1 - b0).Length, (a1 - b1).Length):
        cs[0].reverse()
    cur = cs[0]
    for c in cs[1:]:
        if (c.StartPoint - cur.EndPoint).Length > (c.EndPoint - cur.EndPoint).Length:
            c.reverse()
        try:
            cur.join(c)
        except Exception:
            return None
    return cur


def merge_walls(sol, tol):
    """sol: closed solid in the local frame (the sweep plane is XY, walls vertical). Returns (solid, n_before,
    n_after), or None when nothing could be merged. The caller checks validity / volume and keeps the unmerged solid
    otherwise."""
    faces = sol.Faces
    n_before = len(faces)
    hk = {f.hashCode(): i for i, f in enumerate(faces)}
    vert = [i for i, f in enumerate(faces) if _vertical_face(f)]
    if len(vert) < 3:
        return _why(1)
    vset = set(vert)
    parent = {i: i for i in vert}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for e in sol.Edges:
        if not _is_vertical_edge(e):
            continue
        anc = [hk.get(f.hashCode()) for f in sol.ancestorsOfType(e, Part.Face)]
        if len(anc) != 2 or anc[0] not in vset or anc[1] not in vset:
            continue
        fa, fb = faces[anc[0]], faces[anc[1]]
        if abs(fa.BoundBox.ZMin - fb.BoundBox.ZMin) > 1e-6 or abs(fa.BoundBox.ZMax - fb.BoundBox.ZMax) > 1e-6:
            continue
        pm = e.valueAt(0.5 * (e.FirstParameter + e.LastParameter))
        try:
            na = fa.normalAt(*fa.Surface.parameter(pm))
            nb = fb.normalAt(*fb.Surface.parameter(pm))
        except Exception:
            continue
        if na.getAngle(nb) > 2e-3:                            # a real corner: stays a boundary
            continue
        parent[find(anc[0])] = find(anc[1])
    groups = {}
    for i in vert:
        groups.setdefault(find(i), []).append(i)

    def horiz(e, z):
        bb = e.BoundBox
        return abs(bb.ZMin - z) < 1e-4 and abs(bb.ZMax - z) < 1e-4

    repl = {}                                                 # old horizontal edge hash -> run id
    runs = []                                                 # per run: dict(old_faces, bot, top, z0, z1)
    for g in groups.values():
        if len(g) < 3:
            continue
        z0, z1 = faces[g[0]].BoundBox.ZMin, faces[g[0]].BoundBox.ZMax
        pair = {}                                             # bottom edge hash -> (bottom edge, top edge, face idx)
        ok = True
        for i in g:
            b = [e for e in faces[i].Edges if horiz(e, z0)]
            t = [e for e in faces[i].Edges if horiz(e, z1)]
            if len(b) != 1 or len(t) != 1:
                ok = False
                break
            pair[b[0].hashCode()] = (b[0], t[0], i)
        if not ok:
            continue
        for chain in Part.sortEdges([p[0] for p in pair.values()]):
            parts = [chain] if not Part.Wire(chain).isClosed() else _split_closed(chain)
            for part in parts:
                if len(part) < 2:
                    continue
                look = []
                for e in part:
                    mid = e.valueAt(0.5 * (e.FirstParameter + e.LastParameter))
                    hit = [p for p in pair.values()
                           if (p[0].valueAt(0.5 * (p[0].FirstParameter + p[0].LastParameter)) - mid).Length < 1e-6]
                    if not hit:
                        return _why(2)
                    look.append(hit[0])
                runs.append(dict(bot=[p[0] for p in look], top=[p[1] for p in look], fidx=[p[2] for p in look],
                                 z0=z0, z1=z1))
    if not runs:
        return _why(3)

    for rid, r in enumerate(runs):
        w = Part.Wire(r["bot"])
        pts = w.discretize(Deflection=max(tol * 0.2, 1e-3))
        p_first, p_last = pts[0], pts[-1]
        c = _exact_curve(r["bot"])
        if c is None or c.Degree > 25:
            c = Part.BSplineCurve()
            c.approximate(Points=pts, DegMin=3, DegMax=3, Tolerance=max(tol * 0.1, 1e-3), Continuity="C2",
                          ParamType="Centripetal")
        r["edge_bot"] = Part.Edge(c)
        for e in r["bot"] + r["top"]:
            repl[e.hashCode()] = rid
        # direction/end check: the new curve must reach the run's end points
        ends = [r["edge_bot"].Vertexes[0].Point, r["edge_bot"].Vertexes[-1].Point]
        if min((ends[0] - p_first).Length + (ends[1] - p_last).Length,
               (ends[0] - p_last).Length + (ends[1] - p_first).Length) > 1e-4:
            return _why(4)
        r["edge_top"] = r["edge_bot"].translated(App.Vector(0, 0, r["z1"] - r["z0"]))
        r["wall"] = r["edge_bot"].extrude(App.Vector(0, 0, r["z1"] - r["z0"]))
        r["used"] = {}                                        # which z (0 bottom / 1 top) was substituted

    drop = set(i for r in runs for i in r["fidx"])
    out = [f for i, f in enumerate(faces) if i not in drop]
    for fi, f in enumerate(out):
        touched = any(repl.get(e.hashCode()) is not None for e in f.Edges)
        if not touched:
            continue
        wires = []
        ow = f.OuterWire
        wl = [ow] + [w for w in f.Wires if not w.isSame(ow)]
        for w in wl:
            new, done = [], set()
            for e in w.OrderedEdges:
                rid = repl.get(e.hashCode())
                if rid is None:
                    new.append(e)
                    continue
                r = runs[rid]
                top = any(e.isSame(t) for t in r["top"])
                key = (rid, top)
                if key in done:
                    continue
                done.add(key)
                new.append(r["edge_top"] if top else r["edge_bot"])
                r["used"][top] = r["used"].get(top, 0) + 1
            wires.append(Part.Wire(Part.sortEdges(new)[0]))
        nf = Part.Face(wires)
        if nf.normalAt(0, 0).dot(f.normalAt(0, 0)) < 0:
            nf.reverse()
        out[fi] = nf
    out += [r["wall"] for r in runs]
    # every replaced run must have been used on exactly one face at the bottom and one at the top
    for r in runs:
        if r["used"].get(False, 0) != 1 or r["used"].get(True, 0) != 1:
            return _why(5)
    shell = Part.Shell(out)
    shell.sewShape()
    solid = Part.Solid(shell)
    solid.fix(1e-6, 1e-6, 1e-6)
    if solid.Volume < 0:
        solid.reverse()
    return solid, n_before, len(solid.Faces)
