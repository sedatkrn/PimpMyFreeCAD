# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Body Sweep, analytic method: turned tools that also roll about the path. Copyright (c) 2026 Sedat Kuran - MIT License
"""Twist and World Z are the same motion: the frame of bodysweep_analytic3d plus a roll psi(s) about the tangent, so a body
point moves with  v = x + w x X,  w = x cross k + psi' x.  The walls of a turned tool keep their formula (two contacts per
height). What changes is the end disc: <n, v> is linear over it and with a roll it has both signs, like a propeller blade.
One half of the disc is carried by its rear rim, the other by its front rim. Where they take turns lies a real edge, the
seam: the lateral position at which both rims reach equally high. Where the path bends away from the disc the disc itself
is outermost between them (<n, v> = 0) and the seam is just a line in a smooth wall."""
import math

import numpy as np

from . import bodysweep_analytic3d as a3
from .bodysweep_analytic3d import Unsupported, E_ENDS, E_PATH, E_TOOL, QT_TRANSLATE_NOOP

E_VERTICAL = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep (Analytic): with World Z the path must not run vertically; use another method")
SLIVER = 0.01          # mm: height that may be lost at the tip of an end copy
EDGE = 0.95            # the seam stays inside this part of the disc; further out both rims are at the same height


def sm(y):
    y = np.clip(y, 0.0, 1.0)
    return y * y * (3 - 2 * y)


class RolledPath(a3.Path):
    """The path with its frames rolled about the tangent: orient "path" or World Z, plus an even twist."""

    def __init__(self, edges, hint, orient="path", twist_deg=0.0):
        super().__init__(edges, hint)
        W = np.cross(self.T, self.U)
        psi, rate = np.zeros(len(self.s)), np.zeros(len(self.s))
        if orient != "path":
            z = np.array([0, 0, 1.0]) - self.T * self.T[:, 2:]
            n = np.linalg.norm(z, axis=1)
            if n.min() < 0.05:
                raise Unsupported(E_VERTICAL)
            z /= n[:, None]
            psi = np.unwrap(np.arctan2((z * W).sum(1), (z * self.U).sum(1)))
            psi -= psi[0]
            rate = -self.T[:, 2] / n * (self.K * np.cross(self.T, z)).sum(1)
        tw = math.radians(twist_deg)
        psi, self.rate = psi + tw * self.s / self.L, rate + tw / self.L
        c, s = np.cos(psi)[:, None], np.sin(psi)[:, None]
        self.U = c * self.U + s * W
        W = np.cross(self.T, self.U)
        self.kb = np.column_stack([(self.K * self.U).sum(1), (self.K * W).sum(1)])

    def w(self, s):
        """Angular velocity in the frame (T, U, W)."""
        k = self.k(s)
        return np.array([np.interp(s, self.s, self.rate), -k[1], k[0]])

    def fr(self, S):
        """Origins (n, 3) and frames (n, 3, 3), straight beyond the ends."""
        S = np.asarray(S, float)
        q = np.clip(S, 0, self.L)
        P, T, U, W = self.frames(q.ravel())
        P = P + (S.ravel() - q.ravel())[:, None] * T
        return P.reshape(S.shape + (3,)), np.stack([T, U, W], -1).reshape(S.shape + (3, 3))

    def station(self, q, S):
        """Stations of the points q (n, 3); S: first guess."""
        S = np.array(S, float)
        for _ in range(12):
            P, F = self.fr(S)
            d = ((q - P) * F[..., 0]).sum(-1)
            S = S + d
        return S


class Disc:
    """One end disc: heights over the footprint (station S, lateral y measured from the tool's axis)."""

    def __init__(self, sweep, top):
        T = sweep.t
        self.p, self.top, h = sweep.p, top, T.pr[-1 if top else 0][0]
        self.R = float(T.pr[-1 if top else 0][1])
        self.C, self.n = T.c + h * T.a, T.a * (1 if top else -1)
        self.e1, self.e2 = T.e1, T.e2
        m = self.n - self.n[0] * np.array([1.0, 0, 0])
        self.m = m / np.linalg.norm(m)                     # "up" in the station plane; e2 lies in it already
        self.y0, self.xc = float(self.C @ self.e2), float(self.C[0])

    def g(self, s):
        """<n, v> = g[0] + g[1] u + g[2] v over the disc."""
        w = self.p.w(s)
        q = np.cross(w, self.C) + np.array([1.0, 0, 0])
        return np.array([self.n @ q, self.n @ np.cross(w, self.e1), self.n @ np.cross(w, self.e2)])

    def at(self, t, S, y):
        """Pose t's disc plane over the footprint (S, y): u, v in the disc and the height. Arrays of one shape."""
        P, F = self.p.fr(t)
        Q, G = self.p.fr(S)
        o = P + F @ self.C - Q
        a, b = F @ self.e1, F @ self.e2
        x, l, m = G[..., 0], G @ self.e2, G @ self.m

        def d(p, q):
            return (p * q).sum(-1)
        a1, b1, c1 = d(x, a), d(x, b), -d(x, o)
        a2, b2, c2 = d(l, a), d(l, b), y + self.y0 - d(l, o)
        D = a1 * b2 - a2 * b1
        u, v = (c1 * b2 - c2 * b1) / D, (a1 * c2 - a2 * c1) / D
        return u, v, d(m, o) + u * d(m, a) + v * d(m, b)

    def edges(self, S, y):
        """Poses whose front and whose rear rim pass over (S, y), held at the ends of the path."""
        out = []
        e = 1e-3 * self.R
        for sg in (1, -1):
            t = np.clip(S - self.xc - sg * np.sqrt(np.maximum(self.R ** 2 - y ** 2, 0)), 0, self.p.L)
            for _ in range(5):                             # (u, v) runs almost straight over the disc: where it meets the rim
                u, v, _z = self.at(t, S, y)
                h = np.where(t + e > self.p.L, -e, e)
                u2, v2, _z = self.at(t + h, S, y)
                du, dv = (u2 - u) / h, (v2 - v) / h
                A, B, C = du * du + dv * dv, u * du + v * dv, u * u + v * v - self.R ** 2
                t = np.clip(t + (-B - sg * np.sqrt(np.maximum(B * B - A * C, 0))) / A, 0, self.p.L)
            out.append(t)
        return out

    def top_of(self, S, y, n=17):
        """Outermost height over (S, y): front rim, rear rim, or the disc itself at the pose where the height turns."""
        S, y = np.broadcast_arrays(np.asarray(S, float), np.asarray(y, float))
        tf, tr = self.edges(S, y)
        x = np.linspace(0, 1, n).reshape((-1,) + (1,) * S.ndim)
        t = tf + (tr - tf) * x
        z = self.at(t, np.broadcast_to(S, t.shape), np.broadcast_to(y, t.shape))[2]
        i = z.argmax(0)
        best = np.take_along_axis(z, i[None], 0)[0]
        j = np.clip(i, 1, n - 2)
        tm = np.take_along_axis(t, j[None], 0)[0]
        d = (tr - tf) / (n - 1)
        for _ in range(3):                                 # parabola through three poses
            za, zb, zc = (self.at(np.clip(tm + q * d, tf, tr), S, y)[2] for q in (-1, 0, 1))
            D = za - 2 * zb + zc
            ok = D < -1e-14
            tm = np.clip(tm + np.where(ok, 0.5 * (za - zc) / np.where(ok, D, 1), 0) * d, tf, tr)
            d = d / 4
        return np.maximum(best, self.at(tm, S, y)[2])

    def point(self, S, y, z):
        Q, G = self.p.fr(S)
        return Q + (np.asarray(y) + self.y0)[..., None] * (G @ self.e2) + np.asarray(z)[..., None] * (G @ self.m)

    def foot(self, q, guess):
        S = self.p.station(q, guess)
        Q, G = self.p.fr(S)
        return S, ((q - Q) * (G @ self.e2)).sum(-1) - self.y0

    # -------------------------------------------------------------- the seam
    def rims(self, sweep):
        """Contact points of the rim (left, right) with their footprints, at the sweep's rows."""
        self.sweep = sweep
        self.ph, self.be, self.E = self.rim_at(sweep.S)
        self.tip = {}
        for k, s in ((0, 0.0), (1, self.p.L)):             # footprint of the end copies: from the contacts to the tip
            P, F = self.p.fr(np.array(s))
            e = self.ph[-k], self.be[-k]
            for left in (True, False):
                t0 = e[0] + (e[1] if left else -e[1])
                t1 = e[0] + (0.0 if k else (math.pi if left else -math.pi))
                th = np.linspace(t0, t1 + (0.3 if (t1 > t0) else -0.3), 160)
                X = self.C + self.R * (np.cos(th)[:, None] * self.e1 + np.sin(th)[:, None] * self.e2)
                S, y = self.foot(P + X @ F.T, s + X[:, 0])
                j = int(S.argmax() if k else S.argmin()) + 1
                o = np.argsort(S[:j])
                self.tip[(k, left)] = S[:j][o], y[:j][o]

    def rim_at(self, T):
        sweep, e = self.sweep, -1 if self.top else 0
        con = [sweep.contact(s)[e] for s in T]
        ph, be = np.array([q[2][e] for q in con]), np.array([q[3][e] for q in con])
        P, F = self.p.fr(T)
        E = {}
        for left in (True, False):
            th = ph + (be if left else -be)
            X = self.C + self.R * (np.cos(th)[:, None] * self.e1 + np.sin(th)[:, None] * self.e2)
            q = P + (F @ X[..., None])[..., 0]
            E[left] = (q,) + self.foot(q, T + X[:, 0])
        return ph, be, E

    def width(self, S):
        """Lateral limits of the footprint at the stations S."""
        lim = []
        for left in (True, False):
            _q, Se, ye = self.E[left]
            y = np.interp(S, Se, ye)
            for k, i in ((0, 0), (1, -1)):                 # past the contacts of an end copy: its rim
                A, B = self.tip[(k, left)]
                y = np.where((S < Se[0]) if k == 0 else (S > Se[-1]), np.interp(S, A, B), y)
            lim.append(y)
        return lim[1], lim[0]

    def balance(self, S, y):
        """Front rim's height over the rear rim's, per unit of time between them."""
        tf, tr = self.edges(S, y)
        return (self.at(tf, S, y)[2] - self.at(tr, S, y)[2]) / np.maximum(tr - tf, 1e-9)

    def make_seam(self, sweep):
        """Lateral position of the seam over the station."""
        R, L = self.R, self.p.L
        self.rims(sweep)
        S0, S1 = self.tip[(0, True)][0][0], self.tip[(1, True)][0][-1]
        S = np.linspace(S0 + 0.001 * R, S1 - 0.001 * R, 801)
        yr, yl = self.width(S)
        mid, hw = (yl + yr) / 2, (yl - yr) / 2
        lo, hi = mid - EDGE * hw, mid + EDGE * hw
        fa, fb = self.balance(S, lo), self.balance(S, hi)
        inside = fa * fb < 0
        a, b = lo.copy(), hi.copy()
        for _ in range(45):
            c = (a + b) / 2
            up = self.balance(S, c) * fa > 0
            a, b = np.where(up, c, a), np.where(up, b, c)
        y = np.where(inside, (a + b) / 2, np.where(np.abs(fa) < np.abs(fb), lo, hi))
        self.inside = inside
        self.strength = np.abs(fb - fa)
        i, n = 0, len(S)                                   # outside the disc the seam may change sides: a straight walk
        while i < n:
            if inside[i]:
                i += 1
                continue
            j = i
            while j < n and not inside[j]:
                j += 1
            x = (y - mid) / hw
            xa, xb = np.sign(x[i - 1] if i else x[i]) * EDGE, np.sign(x[j] if j < n else x[j - 1]) * EDGE
            if i == 0:
                xa = xb
            elif j == n:
                xb = xa
            if xa * xb < 0 and S[j - 1] - S[i] < R:
                raise Unsupported(E_ENDS)
            y[i:j] = mid[i:j] + hw[i:j] * (xa + (xb - xa) * sm((S[i:j] - S[i]) / max(S[j - 1] - S[i], 1e-9)))
            i = j
        self.sS, self.sy = S, y
        self.cross, self.line = [None, None], [None, None]
        self.sign = [0.0, 0.0]
        for k, s in enumerate((0.0, L)):
            g0, gu, gv = self.g(s)
            self.sign[k] = g0
            h = np.array([0.0, 0.2, 0.4]) * R * (1 if k == 0 else -1)
            z = self.at(s + h, np.full(3, s + self.xc), np.zeros(3))[2]
            smooth = z[0] - 2 * z[1] + z[2] < 0            # the height over a fixed place rises, then falls
            e = [self._arc_end(g0, gu, gv, k, s, sg, smooth) for sg in (-1, 1)]
            if None not in e:
                self.cross[k] = e
                if smooth:
                    u, v = (np.array([-1.0, 1.0]) * np.sqrt(R * R - np.array(e) ** 2), np.array(e))
                    x = np.linspace(0, 1, 60)[:, None]
                    P, F = self.p.fr(np.array(s))
                    X = self.C + (u[0] + x * (u[1] - u[0])) * self.e1 + (v[0] + x * (v[1] - v[0])) * self.e2
                    self.line[k] = self.foot(P + X @ F.T, s + X[:, 0])
                continue
            m = math.hypot(gu, gv) * R                     # <n, v> has the other sign on a sliver at most
            lost = max(m - abs(g0), 0.0) ** 2 / (2 * max(abs(gu), 1e-12)) if abs(g0) < m else 0.0
            if e != [None, None] or (smooth and lost > SLIVER):
                if min(lost, max(m - abs(g0), 0.0) * R) > SLIVER:
                    raise Unsupported(E_ENDS)

    def _arc_end(self, g0, gu, gv, k, s, sg, smooth):
        """Lateral at which the seam leaves the rear (sg -1) or the front rim of an end copy, or None. On the rim away from
        the sweep the seam starts at <n, v> = 0; on the other one also, if the disc is smooth there, else in balance."""
        P, F = self.p.fr(np.array(s))

        def f(v):
            u = sg * np.sqrt(np.maximum(self.R ** 2 - v * v, 0))
            if smooth or (sg < 0) == (k == 0):
                return g0 + gu * u + gv * v
            q = P + (self.C + u[:, None] * self.e1 + v[:, None] * self.e2) @ F.T
            S, y = self.foot(q, s + self.xc + u)
            a, b = self.width(S)
            r = self.balance(S, y)
            r[(y <= a + 0.02 * self.R) | (y >= b - 0.02 * self.R)] = np.nan
            return r
        v = np.linspace(-0.98, 0.98, 98) * self.R
        r = f(v)
        i = np.nonzero(r[:-1] * r[1:] < 0)[0]
        if len(i) != 1:
            return None
        a, b, fa = v[i[0]], v[i[0] + 1], r[i[0]]
        for _ in range(45):
            c = (a + b) / 2
            if f(np.array([c]))[0] * fa > 0:
                a = c
            else:
                b = c
        return (a + b) / 2

    def seam0(self, S):
        return np.interp(S, self.sS, self.sy)

    def seam(self, S):
        """With the straight line <n, v> = 0 of a smooth end copy, blended into the seam."""
        S = np.asarray(S, float)
        y = self.seam0(S)
        for k, s in enumerate((0.0, self.p.L)):
            if self.line[k] is None:
                continue
            A, B = self.line[k]
            sg, i = (1, -1) if k == 0 else (-1, 0)         # i: the line's end towards the sweep
            x = np.clip((S - A[i]) * sg / min(5 * self.R, self.p.L / 3), 0, 1)
            b = 1 - x ** 3 * (10 - 15 * x + 6 * x * x)
            lo, hi = self.width(S)
            l1, h1 = self.width(np.array([A[i]]))
            q = np.clip((2 * B[i] - l1[0] - h1[0]) / (h1[0] - l1[0]), -EDGE, EDGE)       # keep its place in the width
            yp = (lo + hi) / 2 + q * (hi - lo) / 2
            yp = yp + (B[i] - (l1[0] + h1[0]) / 2 - q * (h1[0] - l1[0]) / 2) * b ** 4
            y = np.where((S - A[i]) * sg <= 0, np.interp(S, A, B), y + (yp - y) * b)
        return y


class RolledSweep(a3.TurnedSweep):
    def __init__(self, path, tool, step, nh=4, na=25, tick=None):
        super().__init__(path, tool, step, nh, na, tick)
        d = np.abs(path.rate).max()
        n = max(len(self.S), int(path.L * d / math.radians(5)) + 1)
        R = min(tool.pr[0][1], tool.pr[-1][1])
        x = np.linspace(0, path.L, 4000)
        h = np.minimum(path.L / n, R / 6 + 0.12 * np.minimum(x, path.L - x))       # row spacing, finer at the ends
        self._x, self._q = x, np.r_[0, np.cumsum((1 / h[1:] + 1 / h[:-1]) / 2 * np.diff(x))]
        self.S = self.nodes(0.0, path.L)

    def nodes(self, a, b):
        """Rows from a to b, spaced smoothly."""
        qa, qb = np.interp([a, b], self._x, self._q)
        t = np.interp(np.linspace(qa, qb, min(max(int(math.ceil(qb - qa)) + 1, 5), a3.MAX_STATIONS)), self._q, self._x)
        t[0], t[-1] = a, b
        return t

    def _v(self, s, X):
        return np.array([1.0, 0, 0]) + np.cross(self.p.w(s), X)

    def events(self):
        self.d = [Disc(self, top) for top in (False, True)]
        for d in self.d:
            d.make_seam(self)

    def disc_wall(self, d):
        """The two surfaces of one end disc, left and right of the seam, and the flat rest of the end copies."""
        L, R, na = self.p.L, d.R, self.na
        ramp = min(3.0 * R, L / 3)
        rim = {0: (d.ph[0], d.be[0]), -1: (d.ph[-1], d.be[-1])}
        E = {}
        gs = [d.g(0.0), d.g(L)]
        flats, shared = [], None
        for left in (True, False):
            side = 1 if left else -1
            mode = []
            for k in (0, 1):                               # does this side start (end) at the rear or the front rim
                mode.append(1 if (gs[k][2] * side if d.cross[k] else gs[k][0]) < 0 else -1)
            S = self.S

            def rows(S):
                """The rows from the contact at S (left or right) to the other one; where they meet the seam."""
                _p, _b, e = d.rim_at(S)
                (q, Se, ye), (_q, So, yo) = e[left], e[not left]
                w = (1 - sm(S / ramp)) * mode[0] + (1 - sm((L - S) / ramp)) * mode[1]    # they lean to the rims at the ends

                def row(y):
                    f = (y - yo[:, None]) / (ye - yo)[:, None]
                    h = np.sqrt(np.maximum((ye[:, None] - y) * (y - yo[:, None]), 0))
                    return So[:, None] + (Se - So)[:, None] * f + w[:, None] * h
                lo, hi = np.minimum(ye, yo), np.maximum(ye, yo)
                lo, hi = lo + 0.01 * (hi - lo), hi - 0.01 * (hi - lo)
                yc = np.clip(d.seam(S + d.xc), lo, hi)
                for _ in range(60):
                    yc = 0.5 * yc + 0.5 * np.clip(d.seam(row(yc[:, None])[:, 0]), lo, hi)
                return q, ye, yo, row, yc, row(yc[:, None])[:, 0]
            sc = rows(S)[5]
            cuts, at = {}, []
            for k in (0, 1):                               # one row passes exactly where the seam leaves an end copy
                if not d.cross[k] or mode[k] != (-1 if k == 0 else 1):
                    continue
                v = d.cross[k][1 if k == 0 else 0]
                s0 = 0.0 if k == 0 else L
                X = d.C + (1 if k == 0 else -1) * math.sqrt(R * R - v * v) * d.e1 + v * d.e2
                q1 = self.put(s0, X)
                S1, y1 = (float(z[0]) for z in d.foot(q1[None], np.array([s0 + X[0]])))
                o = np.maximum.accumulate(sc)
                j = min(max(int(np.searchsorted(o, S1)), 1), len(S) - 1)
                a, b = S[max(j - 2, 0)], S[min(j + 1, len(S) - 1)]
                for _ in range(30):
                    t1 = (a + b) / 2
                    if rows(np.array([t1]))[5][0] < S1:
                        a = t1
                    else:
                        b = t1
                if not 1e-3 * R < t1 < L - 1e-3 * R:
                    raise Unsupported(E_ENDS)
                at.append((k, t1, y1, q1))
            ks, S = [0], [np.zeros(1)]
            both = 1 if d.cross[0] and mode[0] < 0 else 0  # the piece of the seam that the two sides share
            for i, (a, b) in enumerate(zip([0.0] + [c[1] for c in at], [c[1] for c in at] + [L])):
                if i == both and shared is not None:       # the same nodes on it, so that both edges are one curve
                    x, y = np.full(len(shared), a), np.full(len(shared), b)
                    for _ in range(44):
                        m = (x + y) / 2
                        up = rows(m)[5] < shared
                        x, y = np.where(up, m, x), np.where(up, y, m)
                    S.append(np.r_[(x + y) / 2, b])
                else:
                    S.append(self.nodes(a, b)[1:])
                ks.append(ks[-1] + len(S[-1]))
            S = np.concatenate(S)
            n = len(S)
            for i, (k, _t, y1, q1) in enumerate(at):
                cuts[k] = (ks[i + 1], y1, q1)
            q, ye, yo, row, yc, sc = rows(S)
            if shared is None:
                shared = sc[ks[both] + 1:ks[both + 1]]
            else:
                sc[ks[both] + 1:ks[both + 1]] = shared
            for m, y1, _q in cuts.values():
                yc[m] = y1
            for k, i in ((0, 0), (1, -1)):
                if d.cross[k]:
                    yc[i] = d.cross[k][0 if mode[k] < 0 else 1]
            mid, hw = (ye + yo) / 2, np.abs(ye - yo) / 2
            a1 = np.arccos(np.clip((yc - mid) / hw * side, -1, 1))
            al = a1[:, None] * np.linspace(0, 1, na)
            y = mid[:, None] + side * hw[:, None] * np.cos(al)
            SS = row(y)
            G = d.point(SS, y, d.top_of(SS, y))
            G[:, 0] = q
            for k, (m, _y, q1) in cuts.items():            # along the end copy the seam lies in its disc
                j = slice(0, m) if k == 0 else slice(m + 1, n)
                G[j, -1] = d.point(sc[j], yc[j], d.at(np.full(len(sc[j]), 0.0 if k == 0 else L), sc[j], yc[j])[2])
                G[m, -1] = q1
            for k, i in ((0, 0), (1, -1)):                 # the end rows are the rim itself
                p, b = rim[i]
                P0, F0 = self.p.fr(np.array(0.0 if i == 0 else L))
                v1 = yc[i]
                if d.cross[k]:
                    v = d.cross[k][0 if mode[k] < 0 else 1]
                    t1 = math.acos(np.clip(mode[k] * math.sqrt(R * R - v * v) / R, -1, 1)) * (1 if v > 0 else -1)
                else:
                    t1 = None
                t0 = p + (b if left else -b)
                if t1 is None:                             # uncrossed: the rim point at the seam's lateral
                    v = float(np.clip(v1, -R, R))
                    t1 = math.atan2(v, mode[k] * math.sqrt(max(R * R - v * v, 0)))
                t1 = t0 + (t1 - t0 + math.pi) % (2 * math.pi) - math.pi
                th = t0 + (t1 - t0) * np.linspace(0, 1, na)
                X = d.C + R * (np.cos(th)[:, None] * d.e1 + np.sin(th)[:, None] * d.e2)
                G[i] = P0 + X @ F0.T
                E[("t", left, k)] = t1
            H = np.transpose(G, (1, 0, 2))
            self.grids += [H[:, i:j + 1] for i, j in zip(ks[:-1], ks[1:])]
            for k, c in cuts.items():
                E[("chord", k)] = H[-1, :c[0] + 1] if k == 0 else H[-1, c[0]:]
            E[("mode", left)] = mode
        # flat rest of the end copies
        for k, i, s in ((0, 0, 0.0), (1, -1, L)):
            ml, mr = E[("mode", True)][k], E[("mode", False)][k]
            want = 1 if k == 0 else -1                     # the flat lies where the wall does not start (end) at this rim
            p, b = rim[i]

            def arc(t0, t1):
                return self.put(s, d.C + R * (np.cos(np.linspace(t0, t1, na))[:, None] * d.e1
                                              + np.sin(np.linspace(t0, t1, na))[:, None] * d.e2))
            if ml == mr:
                if ml == want:
                    flats.append([arc(p - b, p + b), arc(p + b, p - b + 2 * math.pi)])
                continue
            left = ml == want
            t0 = p + (b if left else -b)
            fr = [math.atan2(d.cross[k][j], q * math.sqrt(R * R - d.cross[k][j] ** 2)) for j, q in ((0, -1), (1, 1))]
            rel = [t0 + (x - t0 + math.pi) % (2 * math.pi) - math.pi for x in fr]
            flats.append([arc(t0, rel[0]), arc(t0, rel[1]), E[("chord", k)]])
        self.flats += flats

    def build(self):
        self.events()
        for k in range(len(self.t.pr) - 1):
            for left in (True, False):
                self.grids.append(np.transpose([self.side(s, k, left) for s in self.S], (1, 0, 2)))
        for d in self.d:
            self.disc_wall(d)
        self.cap(0.0, False)
        self.cap(self.p.L, True)
        return self.grids, self.flats


# ------------------------------------------------------------------ faces
def make_solid(grids, flats, tol=2e-3, near=0.02):
    """As a3.make_solid, but a corner of one face may lie inside an edge of another one: the edge is cut there."""
    import Part
    from FreeCAD import Vector as V
    corners = [G[i, j] for G in grids for i in (0, -1) for j in (0, -1)] + [c[i] for r in flats for c in r for i in (0, -1)]
    pts = []
    for c in corners:
        if all(np.linalg.norm(c - q) > near for q in pts):
            pts.append(c)

    known = []

    def params(curve):
        """Where the corners cut a boundary curve, with its ends."""
        a, b = curve.FirstParameter, curve.LastParameter
        ends = [np.array(tuple(curve.value(x))) for x in (a, b)]
        ps = []
        for c in pts:
            if min(np.linalg.norm(c - q) for q in ends) <= near:
                continue
            x = curve.parameter(V(*map(float, c)))
            if np.linalg.norm(np.array(tuple(curve.value(x))) - c) < near:
                ps.append(x)
        return [a] + sorted(ps) + [b]

    def pieces(curve):
        """Edges of a boundary curve; one that a neighbour has already is used again."""
        out, ps = [], params(curve)
        for p, q in zip(ps[:-1], ps[1:]):
            e = [np.array(tuple(curve.value(p + (q - p) * x))) for x in (0.0, 0.5, 1.0)]
            for (k0, _m, k1), o in known:
                if (np.linalg.norm(e[0] - k0) + np.linalg.norm(e[2] - k1) < 2 * near
                        or np.linalg.norm(e[0] - k1) + np.linalg.norm(e[2] - k0) < 2 * near) \
                        and o.distToShape(Part.Vertex(V(*map(float, e[1]))))[0] < near:
                    out.append(o)
                    break
            else:
                o = curve.toShape(p, q)
                o.fixTolerance(2e-4)
                known.append((e, o))
                out.append(o)
        return out

    surf = []
    for G in grids:
        U, W = a3._Interp(G.shape[0]), a3._Interp(G.shape[1])
        P = np.transpose(W.poles(np.transpose(U.poles(G), (1, 0, 2))), (1, 0, 2))
        q = Part.BSplineSurface()
        q.buildFromPolesMultsKnots([[V(*map(float, c)) for c in r] for r in P], U.mults, W.mults, U.knots, W.knots,
                                   False, False, 3, 3)
        surf.append(q)
    iso = [(q.uIso(0.0), q.vIso(1.0), q.uIso(1.0), q.vIso(0.0)) for q in surf]
    whole = [all(len(params(c)) == 2 for c in r) for r in iso]
    for r, w in zip(iso, whole):                           # uncut edges first: the pieces of the others follow them
        if w:
            for c in r:
                pieces(c)
    faces = []
    for q, r, w in zip(surf, iso, whole):
        if w:
            faces.append(q.toShape())
            continue
        r = [pieces(c) for c in r]
        f = Part.Face(q, Part.Wire(r[0] + r[1] + r[2][::-1] + r[3][::-1]))
        f.fix(1e-7, 1e-7, 1e-3)
        faces.append(f)
    for rows in flats:
        es = []
        for c in rows:
            U = a3._Interp(len(c))
            b = Part.BSplineCurve()
            b.buildFromPolesMultsKnots([V(*map(float, x)) for x in U.poles(c)], U.mults, U.knots, False, 3)
            es += pieces(b)
        faces += Part.makeFace([Part.Wire(g) for g in Part.sortEdges(es, 1e-3)], "Part::FaceMakerBullseye").Faces
    c = Part.makeCompound(faces)
    c.sewShape(tol)
    make_solid.last = c
    if len(c.Shells) != 1 or not c.Shells[0].isClosed():
        return None
    s = Part.Solid(c.Shells[0])
    if s.Volume < 0:
        s.reverse()
    honest(s)
    return s if s.isValid() else None


def honest(s, limit=0.05):
    """Give every edge the tolerance it really needs: the distance between its curve and its traces on both faces."""
    of = {}
    for f in s.Faces:
        for e in f.Edges:
            of.setdefault(e.hashCode(), (e, []))[1].append(f)
    for e, fs in of.values():
        d = 0.0
        for f in fs:
            c = f.curveOnSurface(e)
            if c is None:
                continue
            c, a, b = c
            for x in np.linspace(0, 1, 80):
                q = c.value(a + (b - a) * x)
                d = max(d, (f.Surface.value(q.x, q.y) - e.Curve.value(e.FirstParameter + (e.LastParameter - e.FirstParameter) * x)).Length)
        if e.Tolerance < 1.5 * d < limit:
            e.fixTolerance(1.5 * d + 1e-6)
    for e, _f in of.values():
        for v in e.Vertexes:
            if v.Tolerance < e.Tolerance:
                v.fixTolerance(1.01 * e.Tolerance)


make_solid.last = None
