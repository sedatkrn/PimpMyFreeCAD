# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Body Sweep, analytic method: turned tools on closed paths. Copyright (c) 2026 Sedat Kuran - MIT License
"""A closed path has no first and no last copy: no caps. The walls of bodysweep_roll3d go once round and close on themselves,
as periodic splines, so the result is a ring. The path starts at the point nearest to the tool. In World Z the tool comes back as
it started; with Follow path the rotation-minimizing frame does not, and the difference is spread evenly over the path, as the
Ray-traced method does."""
import math

import numpy as np

from . import bodysweep_analytic3d as a3
from .bodysweep_analytic3d import Unsupported, E_ENDS, E_PATH, E_TIGHT, QT_TRANSLATE_NOOP
from .bodysweep_roll3d import E_VERTICAL, EDGE, Disc, RolledPath, RolledSweep, sm, zero

E_WHOLE = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep (Analytic): on a closed path the twist must be a whole number of turns (0 or 360 degrees)")
E_RING = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep (Analytic): on a closed path the tool must be a turned solid (cylinders, cones) across the "
                           "path; use another method")


FLAT_EDGE = 3e-3       # a seam whose two sides differ by less slope than this is no edge worth following


def is_closed(edges):
    """One loop: no end point occurs only once."""
    pts = []
    for e in edges:
        if e.Length > 1e-7:
            pts += [np.array(tuple(e.valueAt(q))) for q in (e.FirstParameter, e.LastParameter)]
    return bool(pts) and all(sum(np.linalg.norm(p - q) < 1e-4 for q in pts) == 2 for p in pts)


class ClosedPath(RolledPath):
    """Tables over three rounds (-L .. 2 L), so that poses before and after any station are at hand."""

    def __init__(self, edges, hint, orient="path", twist_deg=0.0, samples=3000):
        if abs(math.remainder(twist_deg, 360.0)) > 1e-6:
            raise Unsupported(E_WHOLE)
        E = [e for e in edges if e.Length > 1e-7]
        total = sum(e.Length for e in E)
        P, T, K, cur = [], [], [], None
        while E:
            for i, e in enumerate(E):
                a, b = (np.array(tuple(e.valueAt(q))) for q in (e.FirstParameter, e.LastParameter))
                rev = cur is not None and np.linalg.norm(a - cur) > 1e-4
                if cur is None or not rev or np.linalg.norm(b - cur) < 1e-4:
                    break
            else:
                raise Unsupported(E_PATH)
            E.pop(i)
            cur = a if rev else b
            n = max(60, int(samples * e.Length / total))
            ts = np.linspace(e.FirstParameter, e.LastParameter, n + 1)
            ts = ts[::-1] if rev else ts
            d1, d2 = (np.array([tuple(f(t)) for t in ts]) for f in (e.derivative1At, e.derivative2At))
            sp = np.linalg.norm(d1, axis=1)
            if sp.min() < 1e-9 * sp.max():
                raise Unsupported(E_PATH)
            t = d1 / sp[:, None]
            P.append(np.array([tuple(e.valueAt(q)) for q in ts]))
            K.append((d2 - (d2 * t).sum(1)[:, None] * t) / (sp ** 2)[:, None])
            T.append(-t if rev else t)
        for a, b in zip(T, T[1:] + T[:1]):
            if a[-1] @ b[0] < math.cos(math.radians(0.5)):
                raise Unsupported(E_PATH)
        P, T, K = (np.vstack([q[:-1] for q in A]) for A in (P, T, K))
        k = int(np.linalg.norm(P - hint, axis=1).argmin())
        P, T, K = (np.vstack([A[k:], A[:k + 1]]) for A in (P, T, K))
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
        L = float(s[-1])
        U = np.empty_like(P)
        if orient != "path":
            z = np.array([0, 0, 1.0]) - T * T[:, 2:]
            n = np.linalg.norm(z, axis=1)
            if n.min() < 0.05:
                raise Unsupported(E_VERTICAL)
            U = z / n[:, None]
            rate = -T[:, 2] / n * (K * np.cross(T, U)).sum(1)
        else:
            u = np.eye(3)[int(np.abs(T[0]).argmin())]
            u = u - (u @ T[0]) * T[0]
            u /= np.linalg.norm(u)
            U[0] = u
            for i in range(len(P) - 1):                    # double reflection, as in a3.Path
                v1 = P[i + 1] - P[i]
                c1 = v1 @ v1
                uL, tL = u - 2 / c1 * (v1 @ u) * v1, T[i] - 2 / c1 * (v1 @ T[i]) * v1
                v2 = T[i + 1] - tL
                c2 = v2 @ v2
                u = uL - 2 / c2 * (v2 @ uL) * v2 if c2 > 1e-24 else uL
                u = u - (u @ T[i + 1]) * T[i + 1]
                u /= np.linalg.norm(u)
                U[i + 1] = u
            miss = math.atan2(np.cross(U[-1], U[0]) @ T[0], U[-1] @ U[0])
            U, rate = self._roll(U, T, miss * s / L), np.full(len(s), miss / L)
        tw = math.radians(twist_deg)
        if tw:
            U, rate = self._roll(U, T, tw * s / L), rate + tw / L
        three = [np.vstack([A[:-1], A[:-1], A]) for A in (P, T, K, U)]
        self.P, self.T, self.K, self.U = three
        self.s = np.r_[s[:-1] - L, s[:-1], s + L]
        self.rate = np.r_[rate[:-1], rate[:-1], rate]
        W = np.cross(self.T, self.U)
        self.kb = np.column_stack([(self.K * self.U).sum(1), (self.K * W).sum(1)])
        self.L, self.lo, self.hi, self.turns, self.closed = L, -L, 2 * L, 1.0, True

    @staticmethod
    def _roll(U, T, a):
        return np.cos(a)[:, None] * U + np.sin(a)[:, None] * np.cross(T, U)

    def check_room(self, C, length):
        C = np.asarray(C, float)
        if (self.kb @ C.T).max() > 0.95:
            raise Unsupported(E_TIGHT)
        r = float(np.linalg.norm(C, axis=1).max())
        S = np.linspace(0, self.L, int(min(1200, max(40, 3 * self.L / max(r, 1e-6)))), endpoint=False)
        P = self.frames(S)[0]
        d = np.abs(S[:, None] - S[None])
        far = np.minimum(d, self.L - d) > length + math.pi * r
        if far.any():
            if np.sqrt(np.maximum(((P[:, None] - P[None]) ** 2).sum(2), 0))[far].min() < 1.96 * r:
                raise Unsupported(E_TIGHT)


class RingDisc(Disc):
    def rims(self, sweep):
        self.sweep = sweep
        L, S = self.p.L, sweep.S
        E = self.rim_at(S)[2]
        self.E = {}
        for left, (_q, Se, ye) in E.items():
            self.E[left] = np.r_[Se - L, Se, Se + L], np.r_[ye, ye, ye]

    def width(self, S):
        a, b = (np.interp(S, *self.E[q]) for q in (False, True))
        return a, b

    def make_seam(self, sweep):
        self.rims(sweep)
        L, R, n = self.p.L, self.R, 800
        S = np.arange(n) * L / n + self.xc
        lo, hi = self.width(S)
        m, h = (lo + hi) / 2, (hi - lo) / 2
        a, b = m - EDGE * h, m + EDGE * h
        fa, fb = self.balance(S, a), self.balance(S, b)
        ok = (fa * fb < 0) & (np.maximum(np.abs(fa), np.abs(fb)) > FLAT_EDGE)
        self.seamless = not ok.any()
        if self.seamless:
            return
        x = np.where(ok, (zero(lambda q: self.balance(S, q), a, b, fa, fb) - m) / h, 0.0)
        k = np.nonzero(ok)[0]
        i = np.r_[k, k[0] + n]                             # once round
        for p, q in zip(i[:-1], i[1:]):
            if q - p < 2:
                continue
            xa, xb = x[p % n], x[q % n]                    # no edge here: the line walks to where the next one begins
            steep = max(abs(fa[p % n]), abs(fb[p % n]), abs(fa[q % n]), abs(fb[q % n]))
            if abs(xa - xb) > 0.3 and (q - p) * L / n < R and steep > 5 * FLAT_EDGE:
                raise Unsupported(E_ENDS)
            j = np.arange(p + 1, q)
            x[j % n] = xa + (xb - xa) * sm((j - p) / (q - p))
        y = m + h * x
        self.sS, self.sy = np.r_[S - L, S, S + L], np.r_[y, y, y]


class RingSweep(RolledSweep):
    def __init__(self, path, tool, step, nh=4, na=25, tick=None):
        a3.TurnedSweep.__init__(self, path, tool, step, nh, na, tick)
        turn = np.linalg.norm(path.kb, axis=1).max() + np.abs(path.rate).max()
        n = int(math.ceil(path.L / min(step, 0.1 / max(turn, 1e-9))))
        self.S = np.linspace(0, path.L, min(max(n, 24), a3.MAX_STATIONS), endpoint=False)

    def events(self):
        self.d = [RingDisc(self, top) for top in (False, True)]
        for d in self.d:
            d.left_out = 0.0
            if self.tick:
                self.tick(0.0)
            d.make_seam(self)

    def disc_wall(self, d):
        S, x01 = self.S, np.linspace(0, 1, self.na)
        _p, _b, e = d.rim_at(S)
        (ql, Sl, yl), (qr, Sr, yr) = e[True], e[False]

        def row(y):
            return Sr[:, None] + (Sl - Sr)[:, None] * (y - yr[:, None]) / (yl - yr)[:, None]
        mid, hw = (yl + yr) / 2, (yl - yr) / 2
        if d.seamless:
            y = mid[:, None] + hw[:, None] * np.cos(math.pi * x01)
            G = d.point(row(y), y, d.top_of(row(y), y))
            G[:, 0], G[:, -1] = ql, qr
            self.grids.append(np.transpose(G, (1, 0, 2)))
            return
        lo, hi = yr + 0.02 * (yl - yr), yl - 0.02 * (yl - yr)
        y0 = np.clip(d.seam0(S + d.xc), lo, hi)
        for _ in range(60):
            y0 = np.clip(y0 + 0.5 * (d.seam0(row(y0[:, None])[:, 0]) - y0), lo, hi)
        s0 = row(y0[:, None])[:, 0]
        inner = d.point(s0, y0, d.top_of(s0, y0))
        for sg, q in ((1, ql), (-1, qr)):
            a1 = np.arccos(np.clip((y0 - mid) / hw * sg, -1, 1))
            y = mid[:, None] + sg * hw[:, None] * np.cos(a1[:, None] * x01)
            G = d.point(row(y), y, d.top_of(row(y), y))
            G[:, 0], G[:, -1] = q, inner
            self.grids.append(np.transpose(G, (1, 0, 2)))

    def build(self):
        if self.d is None:
            self.events()
        for k in range(len(self.t.pr) - 1):
            for left in (True, False):
                self.grids.append(np.transpose([self.side(s, k, left) for s in self.S], (1, 0, 2)))
        for i, d in enumerate(self.d):
            if self.tick:
                self.tick(self.p.L * (i + 1) / 3)
            self.disc_wall(d)
        return self.grids


def sweep_ring(path, t, step, tick=None):
    """The ring, or None. OCC's strict check sometimes minds how finely the faces are sampled; then the next number is taken."""
    first = None
    for na in (25, 33, 17):
        w = RingSweep(path, t, step, na=na, tick=tick)
        try:
            s = ring_solid(w.build())
            if s is None:
                continue
            first = first or s
            for f in s.Faces:
                f.check(True)
            return s
        except (Unsupported, a3.Cancelled):
            raise
        except Exception:                                  # (check raises ValueError, a refused face OCCError)
            continue
    return first


def ring_solid(grids, tol=1e-3):
    """Spline faces through the grids (u x station), closed along the stations, sewn to one solid (or None)."""
    import Part
    from FreeCAD import Vector as V
    n = grids[0].shape[1]
    C = (4 * np.eye(n) + np.roll(np.eye(n), 1, 0) + np.roll(np.eye(n), -1, 0)) / 6     # cubic B-spline at its knots
    inv = np.linalg.inv(C)
    faces = []
    for G in grids:
        U = a3._Interp(G.shape[0])
        P = np.einsum("ij,ujk->uik", inv, U.poles(G))
        s = Part.BSplineSurface()
        s.buildFromPolesMultsKnots([[V(*map(float, c)) for c in r] for r in P], U.mults, [1] * (n + 1), U.knots,
                                   [i / n for i in range(n + 1)], False, True, 3, 3)
        faces.append(s.toShape())
    c = Part.makeCompound(faces)
    c.sewShape(tol)
    if len(c.Shells) != 1 or not c.Shells[0].isClosed():
        return None
    s = Part.Solid(c.Shells[0])
    if s.Volume < 0:
        s.reverse()
    return s if s.isValid() else None
