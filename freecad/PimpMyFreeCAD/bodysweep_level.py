# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Body Sweep, analytic method: turned tools standing square on a flat path. Copyright (c) 2026 Sedat Kuran - MIT License
"""A turned tool whose axis stands square to the plane of the path and runs through it, like a milling cutter: at every height
the sweep is the path widened by the tool's radius r there, so its outline is the path's offset at the distance r.

  side of a smooth run    P(s) +- r N(s)
  outer side of a corner  a circular arc around the corner
  inner side of a corner, or of a bend tighter than r
                          the two branches of the offset meet in a crease: the point where P(s1) + r N(s1) = P(s2) + r N(s2)
  first and last copy     half circles

Every wall is one surface over (profile, way along the path), cut exactly at the creases: no layers, no booleans. Where a bend
is as tight as the radius (r = its radius of curvature) a crease begins; the profile is cut at that radius.

Needs numpy only."""
import math

import numpy as np

from .bodysweep_analytic3d import _Interp, Path, Unsupported, E_ENDS, E_TIGHT, E_TOOL, _chain
from .bodysweep_centred import Piece, _profile

NU = 17                # samples of a profile piece
TURN = 33              # samples of a half turn
MAX_ALONG = 1500
CORNER = math.radians(0.03)


def _length(v):
    return np.sqrt((v * v).sum(-1))


class Run:
    """Smooth part of the path in the coordinates (x, y) of its plane."""

    def __init__(self, path, to2d, up, joints):
        self.L, self.s = path.L, path.s
        self.P = to2d(path.P)
        T = to2d(path.P + path.T) - self.P
        self.T = T / _length(T)[:, None]
        n = np.cross(up, path.T)                           # to the left of the way
        self.k = (path.K * n).sum(1)                       # > 0: the path bends to the left
        self.line = bool(np.abs(self.k).max() * self.L < 1e-6)
        # where a line meets an arc the curvature jumps: walls are cut there, each part is then a plain surface
        self.joints = [q for q in joints if abs(np.interp(q + 1e-3 * self.L, self.s, self.k) - np.interp(q - 1e-3 * self.L, self.s, self.k))
                       * self.L > 1e-3]

        self.ends = joints

    def off(self, s, r):
        """Offset points, r > 0 to the left (s, r broadcast)."""
        s, r = np.broadcast_arrays(np.asarray(s, float), np.asarray(r, float))
        i = np.clip(np.searchsorted(self.s, s, side="right") - 1, 0, len(self.s) - 2)
        h = (self.s[i + 1] - self.s[i])[..., None]         # cubic between the samples: a crease is found from tiny differences
        x = (s - self.s[i])[..., None] / h
        A, B, a, b = self.P[i], self.P[i + 1], self.T[i] * h, self.T[i + 1] * h
        D = B - A
        P = A + x * (a + x * (3 * D - 2 * a - b + x * (a + b - 2 * D)))
        T = a + x * (2 * (3 * D - 2 * a - b) + 3 * x * (a + b - 2 * D))
        T = T / _length(T)[..., None]
        return P + r[..., None] * np.stack([-T[..., 1], T[..., 0]], -1)


class Gap:
    """What an inner side loses: from s1 on the run i to s2 on the run j (i = j: a tight bend, else the corner between them)."""

    def __init__(self, runs, d, i, j, guess=None, r0=0.0, at=None):
        self.runs, self.d, self.i, self.j, self.r0, self.at = runs, d, i, j, r0, at
        self.memo = {}
        self.guess = guess                                 # (r, s1, s2) of a bend, at the largest radius

    def solve(self, r, s1, s2):
        """Newton on the distance between the two branches; on one run divided by s2 - s1, as s1 = s2 solves it as well."""
        A, B, d, own = self.runs[self.i], self.runs[self.j], self.d * r, self.i == self.j
        size = A.L + B.L

        def miss(a, b):
            q = A.off(a, d) - B.off(b, d)
            return q / (b - a) if own else q
        h = 1e-5 * size
        for _ in range(60):
            q = miss(s1, s2)
            sa, sb = (h if s1 + h < A.L else -h), (h if s2 + h < B.L else -h)
            J = np.column_stack([(miss(s1 + sa, s2) - q) / sa, (miss(s1, s2 + sb) - q) / sb])
            if abs(np.linalg.det(J)) < 1e-16:
                raise Unsupported(E_TIGHT)
            lim = 0.1 * max(r, 1e-3) + 0.02 * size
            if own:
                lim = min(lim, 0.3 * (s2 - s1))
            a, b = np.clip(-np.linalg.solve(J, q), -lim, lim)
            s1, s2 = s1 + a, s2 + b
            if not (-1e-6 <= s1 <= A.L + 1e-6 and -1e-6 <= s2 <= B.L + 1e-6):
                raise Unsupported(E_TIGHT)                 # a piece of the path is swallowed whole
            if max(abs(a), abs(b)) < 1e-9 * size:
                break
        if _length(A.off(s1, d) - B.off(s2, d)) > 1e-4 + 1e-6 * size:
            raise Unsupported(E_TIGHT)
        return float(s1), float(s2)

    def prepare(self, radii):
        """The crease over all the radii, each one started from its neighbour."""
        r = sorted({round(float(x), 10) for x in radii if x > self.r0 + 1e-9})
        if self.i != self.j:
            A, B = self.runs[self.i], self.runs[self.j]
            tb = A.T[-1], B.T[0]
            half = math.tan(abs(math.atan2(tb[0][0] * tb[1][1] - tb[0][1] * tb[1][0], tb[0] @ tb[1])) / 2)
            s1, s2, last = A.L, 0.0, 0.0
            for x in r:
                g = (A.L - (A.L - s1) * x / last, s2 * x / last) if last else (A.L - x * half, x * half)
                s1, s2 = self.solve(x, max(g[0], 0.0), min(g[1], B.L))
                self.memo[x], last = (s1, s2), x
            return
        last, s1, s2 = self.guess
        m1, m2 = self.at
        for x in r[::-1]:
            f = math.sqrt(max(x - self.r0, 0.0) / max(last - self.r0, 1e-12))
            f = f if m1 == m2 else f * f
            s1, s2 = m1 - (m1 - s1) * f, m2 + (s2 - m2) * f
            # right after its beginning the crease follows from its law; the path's tables are too coarse to solve it there
            if m1 < m2 or s2 - s1 > 4 * self.runs[self.i].L / len(self.runs[self.i].s):
                s1, s2 = self.solve(x, s1, s2)
            if s1 > m1 + 1e-3 * (m1 + 1.0) or s2 < m2 - 1e-3 * (m1 + 1.0):
                raise Unsupported(E_TIGHT)
            self.memo[x], last = (s1, s2), x

    def __call__(self, r):
        if r <= self.r0 + 1e-9:
            return self.at if self.i == self.j else (self.runs[self.i].L, 0.0)
        return self.memo[round(float(r), 10)]


class LevelSweep:
    """bodysweep_analytic3d uses it like an EdgeSweep: build(step) -> grids, flats, volume added to the tool."""

    def __init__(self, edges, tool):
        got = _profile(tool)
        if got is None:
            raise Unsupported(E_TOOL)
        pos, ax, pieces = got
        c = tool.CenterOfMass
        chain = _chain(edges, np.array([c.x, c.y, c.z]))
        parts, last = [[]], None
        for e, rev in chain:                               # smooth runs between the corners
            a, b = (e.LastParameter, e.FirstParameter) if rev else (e.FirstParameter, e.LastParameter)
            t0, t1 = (np.array(tuple(e.tangentAt(q))) * (-1 if rev else 1) for q in (a, b))
            if last is not None and math.atan2(np.linalg.norm(np.cross(last, t0)), last @ t0) > CORNER:
                parts.append([])
            parts[-1].append((e, tuple(e.valueAt(a))))
            last = t1
        paths = [Path([e for e, _ in q], np.array(q[0][1])) for q in parts]
        self.size = size = tool.BoundBox.DiagonalLength
        P0 = paths[0].P[0]
        d = P0 - pos
        h0 = float(d @ ax)
        if np.linalg.norm(d - h0 * ax) > 2e-5 * size:
            raise Unsupported(E_TOOL)                      # the path does not start on the axis
        for p in paths:
            if np.abs(p.T @ ax).max() > 1e-5 or np.abs((p.P - P0) @ ax).max() > 2e-5 * size:
                raise Unsupported(E_TOOL)
        self.o, self.z = P0, ax
        self.x = paths[0].T[0] - (paths[0].T[0] @ ax) * ax
        self.x /= np.linalg.norm(self.x)
        self.y = np.cross(ax, self.x)
        self.tool = tool

        def to2d(X):
            return np.column_stack([(X - P0) @ self.x, (X - P0) @ self.y])
        self.runs = []
        for p, q in zip(paths, parts):
            j = np.cumsum([e.Length for e, _ in q])[:-1]
            self.runs.append(Run(p, to2d, ax, [float(x) for x in j if 2e-3 * p.L < x < (1 - 2e-3) * p.L]))
        self.L = sum(q.L for q in self.runs)
        self.poly = np.vstack([self.runs[0].P] + [q.P[1:] for q in self.runs[1:]])
        up = np.array([0.0, h0])
        self.pieces = [Piece(w.p - up, w.q - up, None if w.c is None else w.c - up) for w in pieces]
        self.R = max(float(w.at(np.linspace(0, 1, 65))[:, 0].max()) for w in self.pieces)
        if min(self.runs[0].L, self.runs[-1].L) < 1e-3 * size:
            raise Unsupported(E_ENDS)
        self._sides()

    def far(self, X):
        """Distance of the points X (n, 2) to the path."""
        A, B = self.poly[:-1], self.poly[1:]
        out = np.empty(len(X))
        D = B - A
        l2 = np.maximum((D * D).sum(1), 1e-30)
        for c in range(0, len(X), 400):
            x = X[c:c + 400]
            q = ((x[:, None] - self.poly[None]) ** 2).sum(2)
            i = q.argmin(1)
            best = q[np.arange(len(x)), i]
            for k in (i - 1, i):
                k = np.clip(k, 0, len(A) - 1)
                f = np.clip(((x - A[k]) * D[k]).sum(1) / l2[k], 0, 1)
                best = np.minimum(best, ((x - A[k] - f[:, None] * D[k]) ** 2).sum(1))
            out[c:c + 400] = np.sqrt(best)
        return out

    # -------------------------------------------------------------- the two sides of the path
    def _sides(self):
        """Per side: corners, creases, and the radii at which creases begin; then the profile is cut there."""
        turn = []
        for a, b in zip(self.runs[:-1], self.runs[1:]):
            t, u = a.T[-1], b.T[0]
            q = math.atan2(t[0] * u[1] - t[1] * u[0], t @ u)
            if abs(q) > math.radians(175):
                raise Unsupported(E_TIGHT)                 # the path doubles back
            turn.append(q)
        self.turn = turn
        self.gaps = {}
        cuts = []
        for d in (1, -1):
            g = []
            for i, run in enumerate(self.runs):
                if run.line or (d * run.k).max() * self.R < 1.0 - 1e-6:
                    continue
                s = np.linspace(0, run.L, 3001)
                X = run.off(s, d * self.R)
                lost = self.far(X) < self.R - 1e-4 * self.R - 1e-3
                lost |= d * np.interp(s, run.s, run.k) * self.R >= 1.0 - 1e-6
                j = np.nonzero(np.diff(np.r_[False, lost, False].astype(int)))[0].reshape(-1, 2)
                for a, b in j:
                    m = (run.s >= s[a] - 1e-9) & (run.s <= s[b - 1] + 1e-9)
                    if not m.any() or (d * run.k[m]).max() * self.R < 1.0 - 1e-6:
                        continue                           # lost to a corner or to another part of the path: checked later
                    if a == 0 or b == len(s):
                        raise Unsupported(E_ENDS)          # the tight bend reaches the end of its run
                    k = np.where(m, d * run.k, 0.0)
                    flat = np.nonzero(k > k.max() * (1 - 1e-5))[0]
                    m1, m2 = float(run.s[flat[0]]), float(run.s[flat[-1]])
                    if m2 - m1 < 1e-2 * (s[b - 1] - s[a]):
                        m1 = m2 = float(run.s[k.argmax()])
                    for x in run.ends:                     # the tables end an arc a sample early
                        m1 = x if abs(x - m1) < 2e-3 * run.L and m2 > m1 else m1
                        m2 = x if abs(x - m2) < 2e-3 * run.L and m2 > m1 else m2
                    r0 = min(1.0 / float(k.max()), self.R)
                    g.append(Gap(self.runs, d, i, i, (self.R, float(s[a - 1]), float(s[b])), r0, (m1, m2)))
                    cuts.append(r0)
            for i, q in enumerate(turn):
                if q * d > 0:
                    g.append(Gap(self.runs, d, i, i + 1))
            self.gaps[d] = g
        self.cuts = sorted(cuts)
        # the profile, cut at those radii; samples crowd where a crease begins (it opens like a square root)
        self.prof = []
        g = np.linspace(0, 1, NU)
        last = len(self.pieces) - 1
        for n, w in enumerate(self.pieces):
            if n in (0, last) and w.c is None and abs(w.p[1] - w.q[1]) < 1e-9 * self.size and min(w.p[0], w.q[0]) < 1e-9 * self.size:
                continue                                   # the flat end: a plane face
            x = np.linspace(0, 1, 2001)
            r = w.at(x)[:, 0]
            at = {0.0, 1.0}
            for c in self.cuts:
                for i in np.nonzero((r[:-1] - c) * (r[1:] - c) < 0)[0]:
                    lo, hi = x[i], x[i + 1]
                    for _ in range(60):
                        m = (lo + hi) / 2
                        lo, hi = (m, hi) if (w.at(m)[0] - c) * (r[i] - c) > 0 else (lo, m)
                    at.add((lo + hi) / 2)
            if len(at) == 2 and w.c is not None and (np.diff(r) > 0).any() and (np.diff(r) < 0).any():
                pass                                       # a bulge: fine, r is a function of the place on the arc
            at = sorted(at)
            for a, b in zip(at[:-1], at[1:]):
                if b - a < 1e-7:
                    continue
                ends = [min(abs(w.at(q)[0] - c) for c in self.cuts) < 1e-6 * self.size if self.cuts else False for q in (a, b)]
                rm = w.at((a + b) / 2)[0]
                ends = [e and any(abs(w.at(q)[0] - c) < 1e-6 * self.size and rm > c for c in self.cuts) for e, q in zip(ends, (a, b))]
                u = g * g * (3 - 2 * g) if all(ends) else g * g if ends[0] else 1 - (1 - g) ** 2 if ends[1] else g
                Q = w.at(a + (b - a) * u)
                for c in self.cuts:                        # exactly the cut's radius: both neighbours take the same side of it
                    Q[np.abs(Q[:, 0] - c) < 1e-6 * self.size, 0] = c
                self.prof.append(Q)
        if not self.prof:
            raise Unsupported(E_TOOL)
        radii = np.concatenate([q[:, 0] for q in self.prof])
        self.pole = bool(min(self.prof[0][0, 0], self.prof[-1][-1, 0]) < 1e-9 * self.size)
        for d in (1, -1):
            for q in self.gaps[d]:
                q.prepare(radii)
        self._order(radii)
        self.lost = {}
        for i, run in enumerate(self.runs):
            for d in (1, -1):
                iv = []
                for e in (d, -d) if self.pole else (d,):
                    for q in self.gaps[e]:
                        a, b = zip(*(q(x) for x in radii))
                        if q.i == i == q.j:
                            iv.append((min(a), max(b)))
                        elif q.i == i:
                            iv.append((min(a), run.L))
                        elif q.j == i:
                            iv.append((0.0, max(b)))
                self.lost[i, d] = iv

    def _order(self, radii):
        """The creases of a run must not run into each other."""
        for d in (1, -1):
            for r in np.unique(radii):
                for i, run in enumerate(self.runs):
                    iv = []
                    for q in self.gaps[d]:
                        if q.i == i == q.j:
                            if r > q.r0:
                                iv.append(q(r))
                        elif q.i == i:
                            iv.append((q(r)[0], run.L + 1.0))
                        elif q.j == i:
                            iv.append((-1.0, q(r)[1]))
                    iv.sort()
                    if any(b[0] <= a[1] + 1e-6 * self.size for a, b in zip(iv[:-1], iv[1:])):
                        raise Unsupported(E_TIGHT)

    def _parts(self, d, r):
        """What bounds the side d around the radius r: ("run", i, from, to, place) and ("arc", i)."""
        out = []
        for i, run in enumerate(self.runs):
            pre = next((q for q in self.gaps[d] if q.j == i != q.i), None)
            post = next((q for q in self.gaps[d] if q.i == i != q.j), None)
            marks, own = [], {q.at: q.r0 for q in self.gaps[d] if q.i == i == q.j}
            for q in self.gaps[d]:
                if q.i == i == q.j:
                    marks.append((q.at[0], q.at[1], q if r > q.r0 - 1e-6 * self.size else None))
            if self.pole:                                  # at a pole both sides lie on the path: the same pieces there
                marks += [(q.at[0], q.at[1], None) for q in self.gaps[-d] if q.i == i == q.j]
            for x in run.joints:                           # but not where a crease may cut it off
                if not any(lo - 1e-3 * self.size < x < hi + 1e-3 * self.size for lo, hi in self.lost[i, d]):
                    marks.append((x, x, None))
            marks.sort(key=lambda m: m[0])
            a, sa = (lambda x, q=pre: q(x)[1]) if pre else (lambda x: 0.0), 0.0
            for m1, m2, q in marks:
                out.append(("run", i, a, (lambda x, q=q, m=m1: q(x)[0] if q else m), sa, m1))
                if q is None and m2 > m1:
                    out.append(("run", i, (lambda x, m=m1: m), (lambda x, m=m2: m), m1, m2, own.get((m1, m2))))
                a, sa = (lambda x, q=q, m=m2: q(x)[1] if q else m), m2
            out.append(("run", i, a, (lambda x, q=post: q(x)[0]) if post else (lambda x, m=run.L: m), sa, run.L))
            if i < len(self.turn) and self.turn[i] * d < 0:
                out.append(("arc", i))
        return out

    def _count(self, run, a, b, step):
        """Samples along a run between the places a and b."""
        if run.line:
            return 4
        k = np.abs(run.k)
        e = 2e-3 * run.L * bool(run.joints)                # (the tables hold one curvature at a joint)
        m = (run.s >= a + e) & (run.s <= b - e)
        if not m.any() or k[m].max() < 1e-9:
            return 4
        h = min(step, math.sqrt(0.1 / k[m].max()))
        n = int(math.ceil((b - a) / h)) + 1
        if n > 2 * MAX_ALONG:
            raise Unsupported(E_ENDS)
        return min(max(n, 12), MAX_ALONG)

    # -------------------------------------------------------------- surfaces
    def world(self, X, h):
        return self.o + X[..., :1] * self.x + X[..., 1:] * self.y + np.asarray(h)[..., None] * self.z

    def build(self, step, tick=None):
        grids, rims, check = [], {0: [], -1: []}, []
        phi = np.linspace(0, math.pi, TURN)
        ends = []
        for run, i, sg in ((self.runs[0], 0, -1), (self.runs[-1], -1, 1)):
            t = run.T[i]
            ends.append((run.P[i], np.cos(phi)[:, None] * np.array([-t[1], t[0]]) + sg * np.sin(phi)[:, None] * t))
        area = []
        for n, Q in enumerate(self.prof):
            if tick:
                tick(self.L * n / len(self.prof))
            r, h = Q[:, 0], Q[:, 1]
            rows = []                                      # around the outline, for the volume
            for d in (1, -1):
                side, parts = [], self._parts(d, float(r[NU // 2]))
                for part in parts:
                    if part[0] == "arc":
                        i = part[1]
                        t, q = self.runs[i].T[-1], self.turn[i]
                        a = math.atan2(d * t[0], -d * t[1]) + q * np.linspace(0, 1, max(9, int(abs(q) / math.radians(4)) + 1))
                        X = self.runs[i].P[-1] + r[:, None, None] * np.stack([np.cos(a), np.sin(a)], -1)[None]
                    else:
                        _, i, fa, fb, sa, sb = part[:6]
                        run = self.runs[i]
                        v = np.linspace(0, 1, self._count(run, sa, sb, step))
                        a, b = (np.array([f(x) for x in r]) for f in (fa, fb))
                        X = run.off(a[:, None] + (b - a)[:, None] * v, d * r[:, None])
                    side.append(X)
                for A, B in zip(side[:-1], side[1:]):      # the same points on both sides of a crease
                    m = (A[:, -1] + B[:, 0]) / 2
                    A[:, -1] = B[:, 0] = m
                for k, part in enumerate(parts):           # an arc as tight as r has shrunk to its centre
                    if len(part) == 7 and part[6] is not None:
                        j = np.abs(r - part[6]) < 1e-6 * self.size
                        side[k][j] = side[k - 1][j, -1:] = side[k + 1][j, :1] = (side[k][j, :1] + side[k][j, -1:]) / 2
                rows.append(side)
            P, c = ends[0]
            Q0, c1 = ends[1]
            cap = [P + r[:, None, None] * c[None], Q0 + r[:, None, None] * c1[None]]
            for X in rows[0] + rows[1] + cap:
                w = _length(X[:, -1] - X[:, 0])
                if w.max() < 1e-9 * self.size and _length(X - X[:, :1]).max() < 1e-9 * self.size:
                    continue
                G = self.world(X, np.repeat(h[:, None], X.shape[1], 1))
                grids.append(G)
                for k, i in ((0, 0), (len(self.prof) - 1, -1)):
                    if n == k and _length(G[i] - G[i][:1]).max() > 1e-6 * self.size:
                        rims[i].append(G[i])
                j = slice(None, None, max(1, X.shape[1] // 40))
                check.append((X[::4, j].reshape(-1, 2), np.repeat(r[::4], X[:, j].shape[1])))
            loop = [X for X in rows[0]] + [cap[1]] + [X[:, ::-1] for X in rows[1][::-1]] + [cap[0][:, ::-1]]
            Z = np.concatenate(loop, 1)
            W = np.roll(Z, -1, axis=1)
            A = np.abs((Z[..., 0] * W[..., 1] - Z[..., 1] * W[..., 0]).sum(1)) / 2
            area.append((h, A))
        X, r = np.vstack([q[0] for q in check]), np.concatenate([q[1] for q in check])
        if (self.far(X) < r - 2e-4 * self.R - 2e-3).any():
            raise Unsupported(E_TIGHT)                     # another part of the path runs over it
        E = _Interp(NU).dense
        vol = sum(float((((E @ A)[1:] + (E @ A)[:-1]) / 2 * np.diff(E @ h)).sum()) for h, A in area)
        flats = [rims[k] for k in (0, -1) if (self.prof[0][0, 0] if k == 0 else self.prof[-1][-1, 0]) > 1e-9 * self.size]
        return grids, flats, abs(vol) - self.tool.Volume


def level_sweep(edges, tool):
    """LevelSweep, or None when the tool or the path does not fit."""
    try:
        return LevelSweep(edges, tool)
    except Unsupported:
        return None
