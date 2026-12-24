# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Body Sweep, analytic method: prisms along the path that roll about it. Copyright (c) 2026 Sedat Kuran - MIT License
"""A prism along the path (straight sides; also hollow corners and steps) with a twist or in World Z. On a side with normal n
the outward speed is  g = x <n, k> + psi' (n x c),  linear over the side: with a roll one half of the side goes out and the other
half in, as on a propeller blade. So on every station plane the outline is made of
    per side: the piece carried by the tool's front edge and the piece carried by its rear edge, with a real edge (the seam)
    where both reach equally far,
    per outer corner: the curve that the corner draws while the tool passes the plane.
Every piece is one surface along the path. Real edges across the path lie only where the front of the first copy and the rear of
the last one are."""
import math

import numpy as np

from . import bodysweep_analytic3d as a3
from .bodysweep_analytic3d import Prism, Unsupported, E_ENDS, E_TOOL

EDGE = 0.04            # the seam stays this far (of the side's length) from the corners
NP = 9                 # poses between front and rear


def _cross2(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


class RolledPrism(Prism):
    def __init__(self, q):
        super().__init__(q.p, q.w, q.xa, q.xb)
        if any(not w.straight for w in q.w) or "smooth" in self.kind:
            raise Unsupported(E_TOOL)
        self.c = np.array([w.c[0] for w in q.w])           # corner i: start of side i
        self.n = np.array([w.n[0] for w in q.w])
        self.m = len(self.c)
        self.d = np.roll(self.c, -1, axis=0) - self.c

    # ------------------------------------------------------------ one station
    def _at(self, S, t, c, x=None):
        """Point of the body line c at pose t on the station plane S (all broadcast), in that plane's coordinates, and x."""
        P, T, U, W = self.p.frames(np.ravel(t))
        sh = np.shape(t)
        P, T, U, W = (q.reshape(sh + (3,)) for q in (P, T, U, W))
        Y = P + U * c[..., :1] + W * c[..., 1:] - self._p
        if x is None:
            x = -(Y @ self._F[:, 0]) / (T @ self._F[:, 0])
            X = Y + T * x[..., None]
            return X @ self._F[:, 1:], x
        return (Y + T * x) @ self._F[:, 0]

    def _pass(self, S, c):
        """Poses at which the front and the rear end of the body lines c pass the plane, held at the path's ends."""
        out = []
        for x in (self.xb, self.xa):
            t = np.clip(np.full(c.shape[:-1], S - x), 0, self.p.L)
            for _ in range(5):
                t = np.clip(t - self._at(S, t, c, x), 0, self.p.L)
            out.append(t)
        return out

    def _speed(self, t, x, c, n):
        k = np.stack([np.interp(t, self.p.s, self.p.kb[:, i]) for i in (0, 1)], -1)
        return x * (n * k).sum(-1) + np.interp(t, self.p.s, self.p.rate) * _cross2(c, n) * -1.0

    def _best(self, S, c, n, tf, tr):
        """Pose at which the corner c is outermost for the side with normal n: an end, or where g turns from + to -."""
        x = np.linspace(0, 1, NP)
        t = tf + (tr - tf) * x
        c_, n_ = np.broadcast_to(c, (NP, 2)), np.broadcast_to(n, (NP, 2))
        q, xx = self._at(S, t, c_)
        g = self._speed(t, xx, c_, n_)
        ts, qs = [t[0], t[-1]], [q[0], q[-1]]
        for i in np.nonzero((g[:-1] > 0) & (g[1:] <= 0))[0]:
            tt = t[i] + (t[i + 1] - t[i]) * g[i] / (g[i] - g[i + 1])
            ts.append(tt)
            qs.append(self._at(S, np.array([tt]), c_[:1])[0][0])
        h = [float(z @ n) for z in qs]
        i = int(np.argmax(h))
        return ts[i], qs[i]

    def _curve(self, S, i, e0, e1):
        """Outermost height of side i over the lateral axis (e0 -> e1 direction): a function y -> height, in (e, nu)."""
        lam = np.linspace(0, 1, 7)[:, None]
        c = self.c[i] + lam * self.d[i]
        tf, tr = self._pass(S, c)
        F, R = self._at(S, tf, c)[0], self._at(S, tr, c)[0]
        ends = self.c[i] + np.array([0.0, 1.0])[:, None] * self.d[i]
        ta, tb = tf.max(), tr.min()
        poses = np.linspace(ta, tb, NP) if tb > ta else np.zeros(0)
        Q = self._at(S, np.repeat(poses[:, None], 2, 1), np.broadcast_to(ends, (len(poses), 2, 2)))[0] if len(poses) else None
        hollow = (self.kind[i - 1] == "concave", self.kind[i] == "concave")

        def frame(z):
            return z @ e0, z @ e1

        fy, fh = frame(F)
        ry, rh = frame(R)

        def line(y, a, b, ya, yb):
            return a + (y - ya) * (b - a) / (yb - ya)

        def poly(y, py, ph):
            h = np.interp(y, py, ph)
            lo = line(y, ph[0], ph[1], py[0], py[1]) if hollow[0] else -np.inf
            hi = line(y, ph[-2], ph[-1], py[-2], py[-1]) if hollow[1] else -np.inf
            e = 1e-7 * (abs(py[-1] - py[0]) + 1)
            return np.where(y < py[0] - e, lo, np.where(y > py[-1] + e, hi, h))

        def top(y):
            y = np.asarray(y, float)
            best = np.maximum(poly(y, fy, fh), poly(y, ry, rh))
            if Q is not None:
                (y0, h0), (y1, h1) = frame(Q[:, 0]), frame(Q[:, 1])
                H = line(y[None], h0[:, None], h1[:, None], y0[:, None], y1[:, None])
                e = 1e-7 * (abs(y1 - y0).max() + 1)
                if not hollow[0]:
                    H = np.where(y[None] < y0[:, None] - e, -np.inf, H)
                if not hollow[1]:
                    H = np.where(y[None] > y1[:, None] + e, -np.inf, H)
                j = H.argmax(0)
                b = np.take_along_axis(H, j[None], 0)[0]
                k = np.clip(j, 1, NP - 2)                  # parabola through three poses
                ha, hb, hc = (np.take_along_axis(H, (k + o)[None], 0)[0] for o in (-1, 0, 1))
                with np.errstate(invalid="ignore"):
                    D = ha - 2 * hb + hc
                ok = np.isfinite(D) & (D < -1e-14) & (j > 0) & (j < NP - 1)
                with np.errstate(invalid="ignore", divide="ignore"):
                    b = np.where(ok, hb - (ha - hc) ** 2 / (8 * D), b)
                best = np.maximum(best, b)
            return best

        def balance(y):
            return poly(y, fy, fh) - poly(y, ry, rh)
        return top, balance

    def outline_at(self, S, seam=None):
        """Per side: its end points A, B, poses there, the curve; and the curve's helpers."""
        self._p, self._F = self.p.frame(S)
        m, out = self.m, []
        tf, tr = self._pass(S, self.c)
        for i in range(m):
            j = (i + 1) % m
            ta, A = self._best(S, self.c[i], self.n[i], tf[i], tr[i])
            tb, B = self._best(S, self.c[j], self.n[i], tf[j], tr[j])
            e0 = (B - A) / np.linalg.norm(B - A)
            e1 = np.array([e0[1], -e0[0]])
            top, bal = self._curve(S, i, e0, e1)
            out.append(dict(A=A, B=B, ta=ta, tb=tb, e0=e0, e1=e1, top=top, bal=bal, a=float(A @ e0), b=float(B @ e0)))
        for i in range(m):                                 # hollow corner: the two sides run on until they meet
            if self.kind[i] != "concave":
                continue
            P, Q = out[i], out[(i + 1) % m]
            u, v, h = P["b"], Q["a"], 1e-3

            def pt(o, y):
                return y * o["e0"] + float(o["top"](np.array([y]))[0]) * o["e1"]
            for _ in range(6):
                p0, q0 = pt(P, u), pt(Q, v)
                J = np.column_stack([(pt(P, u + h) - p0) / h, -(pt(Q, v + h) - q0) / h])
                du, dv = np.linalg.solve(J, q0 - p0)
                u, v = u + du, v + dv
            if not np.isfinite(u + v) or np.linalg.norm(pt(P, u) - pt(Q, v)) > 1e-5:
                raise Unsupported(E_TOOL)
            P["b"], Q["a"] = u, v
        return out

    def _raw_seam(self, o):
        a, b = o["a"], o["b"]
        y = a + (b - a) * np.linspace(EDGE, 1 - EDGE, 15)
        f = o["bal"](y)
        i = np.nonzero(f[:-1] * f[1:] < 0)[0]
        if len(i) != 1 or not np.isfinite(f).all() or np.abs(f).max() < 1e-6 * abs(b - a):
            return np.nan                                  # (at the very ends all poses are one)
        lo, hi, fl = y[i[0]], y[i[0] + 1], f[i[0]]
        for _ in range(40):
            c = (lo + hi) / 2
            if float(o["bal"](np.array([c]))[0]) * fl > 0:
                lo = c
            else:
                hi = c
        return ((lo + hi) / 2 - a) / (b - a)

    # ------------------------------------------------------------ the whole sweep
    def _stations(self, S0, S1, step):
        L = self.p.L
        cut = [S0] + [q for q in (self.xb, L + self.xa) if S0 + 1e-6 < q < S1 - 1e-6] + [S1]
        turn = max(np.linalg.norm(self.p.kb, axis=1).max(), np.abs(self.p.rate).max(), 1e-9)
        h = min(step, 0.12 / turn)
        return [np.linspace(a, b, max(6, min(a3.MAX_STATIONS, int(math.ceil((b - a) / h)) + 1)))
                for a, b in zip(sorted(cut)[:-1], sorted(cut)[1:])]

    def ring(self, S, nu):
        """(for the containment test of stepped tools)"""
        return [np.column_stack([y, o["top"](y)]) @ np.array([o["e0"], o["e1"]])
                for o in self.outline_at(S) for y in [np.linspace(o["a"], o["b"], nu)]]

    def build(self, S0, S1, step, nu=9, tick=None):
        segs = self._stations(S0, S1, step)
        allS = np.concatenate(segs)
        outs = []
        for s in allS:
            if tick:
                tick(s)
            outs.append(self.outline_at(s))
        m = self.m
        seam = np.full((m, len(allS)), np.nan)
        for i in range(m):
            y = np.array([self._raw_seam(o[i]) for o in outs])
            ok = np.isfinite(y)
            if not ok.any():
                continue                                   # one end carries this side all along
            k = np.nonzero(ok)[0]
            z = np.interp(allS, allS[k], y[k])             # where there is no edge the line may run anywhere: straight on
            jump = np.nonzero((np.abs(np.diff(y[k])) > 0.35) & (np.diff(allS[k]) < 0.3 * (self.xb - self.xa)))[0]
            for j in jump:                                 # the seam leaps: allowed where the edge is so flat that the
                for q in (outs[k[j]][i], outs[k[j + 1]][i]):       # splines run over it unharmed
                    yy = q["a"] + (q["b"] - q["a"]) * np.linspace(0.1, 0.9, 9)
                    bend = np.abs(np.diff(q["bal"](yy))).max() / (yy[1] - yy[0])
                    if bend * (q["b"] - q["a"]) / (nu - 1) / 4 > 2e-3 * np.linalg.norm(self.d, axis=1).max():
                        raise Unsupported(E_ENDS)
            if len(jump):
                w = np.exp(-0.5 * ((allS[:, None] - allS[None]) / (0.5 * (self.xb - self.xa))) ** 2)
                z = (w * z).sum(1) / w.sum(1)
            seam[i] = z
        ch = self.chamfer
        grids, last, first, dV = [], [], [], np.zeros(len(allS))
        E = a3._Interp(nu).dense
        off = 0
        for sg, Ss in enumerate(segs):
            cols = []
            for r, s in enumerate(Ss):
                o = outs[off + r]
                self._p, self._F = self.p.frame(s)
                pieces, ends = [], []
                for i in range(m):
                    q = o[i]
                    w = q["b"] - q["a"]
                    a = q["a"] + (ch if self.kind[i - 1] == "convex" else 0.0)
                    b = q["b"] - (ch if self.kind[i] == "convex" else 0.0)
                    cuts = [a, b] if np.isnan(seam[i, off + r]) else [a, q["a"] + seam[i, off + r] * w, b]
                    for y0, y1 in zip(cuts[:-1], cuts[1:]):
                        y = np.linspace(y0, y1, nu)
                        pieces.append(y[:, None] * q["e0"] + q["top"](y)[:, None] * q["e1"])
                    ends.append((len(pieces) - len(cuts) + 1, len(pieces) - 1))
                order = []
                for i in range(m):
                    order += list(range(ends[i][0], ends[i][1] + 1))
                    j = (i + 1) % m
                    e, f = pieces[ends[i][1]][-1], pieces[ends[j][0]][0]
                    if self.kind[i] != "convex":
                        pieces[ends[i][1]][-1] = pieces[ends[j][0]][0] = (e + f) / 2
                        continue
                    t = np.linspace(o[i]["tb"], o[j]["ta"], nu)
                    z = self._at(s, t, np.broadcast_to(self.c[j], (nu, 2)))[0]
                    x = np.linspace(0, 1, nu)[:, None]
                    pieces.append(z + (1 - x) * (e - z[0]) + x * (f - z[-1]))
                    order.append(len(pieces) - 1)
                cols.append(pieces)
                Q = np.vstack([E @ pieces[z] for z in order])
                R = np.roll(Q, -1, axis=0)
                w = Q[:, 0] * R[:, 1] - Q[:, 1] * R[:, 0]
                A = w.sum() / 2
                c = ((Q + R) * w[:, None]).sum(0) / (6 * A)
                k = self.p.k(s) if 0 <= s <= self.p.L else np.zeros(2)
                dV[off + r] = A * (1 - k @ c)
            fr = [self.p.frame(s) for s in Ss]
            G = [np.transpose([p + c[z] @ F[:, 1:].T for (p, F), c in zip(fr, cols)], (1, 0, 2)) for z in range(len(cols[0]))]
            if sg == 0:
                first = [g[:, 0] for g in G]
            last = [g[:, -1] for g in G]
            grids += G
            off += len(Ss)
        vol = float(((dV[1:] + dV[:-1]) / 2 * np.diff(allS)).sum())
        return grids, first, last, vol
