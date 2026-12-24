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
SLIVER = 0.007         # of the disc's radius: a bump this low at the rim of an end copy is left out (and reported)
EDGE = 0.95            # the seam stays inside this part of the disc; further out both rims are at the same height


def sm(y):
    y = np.clip(y, 0.0, 1.0)
    return y * y * (3 - 2 * y)


def zero(f, a, b, fa, fb, n=11):
    """Roots of f between a and b (arrays; only where the signs differ): false position with the Illinois step."""
    a, b, fa, fb = (np.array(q, float) for q in np.broadcast_arrays(a, b, fa, fb))
    c = (a + b) / 2
    for i in range(n):
        with np.errstate(divide="ignore", invalid="ignore"):
            c = (a * fb - b * fa) / (fb - fa)
        c = np.where(np.isfinite(c), c, (a + b) / 2)
        if i % 4 == 3:                                     # never slower than halving for long
            c = (a + b) / 2
        fc = f(c)
        up = fc * fa > 0
        fa, fb = np.where(up, fc, fa / 2), np.where(up, fb / 2, fc)
        a, b = np.where(up, c, a), np.where(up, b, c)
    return c


class RolledPath(a3.Path):
    """The path with its frames rolled about the tangent: orient "path" or World Z, plus an even twist."""
    lo, closed = 0.0, False                                # poses run from lo to hi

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
        self.hi = self.L
        self.turns = float(np.abs(psi).max())              # largest roll, rad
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
        q = np.clip(S, self.lo, self.hi)
        P, T, U, W = self.frames(q.ravel())
        P = P + (S.ravel() - q.ravel())[:, None] * T
        F = np.empty(T.shape + (3,))
        F[..., 0], F[..., 1], F[..., 2] = T, U, W
        return P.reshape(S.shape + (3,)), F.reshape(S.shape + (3, 3))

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

    def at(self, t, S, y, over=None):
        """Pose t's disc plane over the footprint (S, y): u, v in the disc and the height. Arrays of one shape.
        over: the frames at S, if they are known already."""
        P, F = self.p.fr(t)
        Q, G = over or self.p.fr(S)
        o = P + F @ self.C - Q
        a, b = F @ self.e1, F @ self.e2
        x, l, m = G[..., 0], G @ self.e2, G @ self.m

        def d(p, q):
            return np.einsum("...i,...i->...", p, q)
        a1, b1, c1 = d(x, a), d(x, b), -d(x, o)
        a2, b2, c2 = d(l, a), d(l, b), y + self.y0 - d(l, o)
        D = a1 * b2 - a2 * b1
        u, v = (c1 * b2 - c2 * b1) / D, (a1 * c2 - a2 * c1) / D
        return u, v, d(m, o) + u * d(m, a) + v * d(m, b)

    def edges(self, S, y):
        """Poses whose front and whose rear rim pass over (S, y), held at the ends of the path."""
        out, G = [], self.p.fr(S)
        e = 1e-3 * self.R
        for sg in (1, -1):
            t = np.clip(S - self.xc - sg * np.sqrt(np.maximum(self.R ** 2 - y ** 2, 0)), self.p.lo, self.p.hi)
            for _ in range(4):                             # (u, v) runs almost straight over the disc: where it meets the rim
                u, v, _z = self.at(t, S, y, G)
                h = np.where(t + e > self.p.hi, -e, e)
                u2, v2, _z = self.at(t + h, S, y, G)
                du, dv = (u2 - u) / h, (v2 - v) / h
                A, B, C = du * du + dv * dv, u * du + v * dv, u * u + v * v - self.R ** 2
                t = np.clip(t + (-B - sg * np.sqrt(np.maximum(B * B - A * C, 0))) / A, self.p.lo, self.p.hi)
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
        G = self.p.fr(S)
        return (self.at(tf, S, y, G)[2] - self.at(tr, S, y, G)[2]) / np.maximum(tr - tf, 1e-9)

    def root(self, S):
        """Where both rims are equally high, solved at the stations S up to the very edge of the footprint."""
        lo, hi = self.width(S)
        m, h = (lo + hi) / 2, (hi - lo) / 2 * 0.998
        a, b = m - h, m + h
        fa, fb = self.balance(S, a), self.balance(S, b)
        ok = fa * fb < 0                                   # (right at the contact the two rims are one: nothing to compare)
        if ok.sum() < len(S) / 2:
            raise Unsupported(E_ENDS)
        c = zero(lambda q: self.balance(S, q), a, b, fa, fb)
        x = np.where(ok, (c - m) / h, 0.0)
        return m + h * np.interp(S, S[ok], x[ok])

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
        c = zero(lambda q: self.balance(S, q), lo, hi, fa, fb)
        y = np.where(inside, c, np.where(np.abs(fa) < np.abs(fb), lo, hi))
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
            xa, xb = x[i - 1] if i else 0.0, x[j] if j < n else 0.0
            if i == 0 and j == n:
                xa = xb = float(np.sign(np.median(x))) * EDGE
            elif i == 0:
                xa = xb
            elif j == n:
                xb = xa
            if abs(xa - xb) > 0.3 and S[j - 1] - S[i] < R:
                raise Unsupported(E_ENDS)
            y[i:j] = mid[i:j] + hw[i:j] * (xa + (xb - xa) * sm((S[i:j] - S[i]) / max(S[j - 1] - S[i], 1e-9)))
            i = j
        self.sS, self.sy = S, y
        self.cross, self.line, self.left_out = [None, None], [None, None], 0.0
        self.sign = [0.0, 0.0]
        for k, s in enumerate((0.0, L)):
            g0, gu, gv = self.g(s)
            self.sign[k] = g0
            h = np.array([0.0, 0.2, 0.4]) * R * (1 if k == 0 else -1)
            z = self.at(s + h, np.full(3, s + self.xc), np.zeros(3))[2]
            smooth = z[0] - 2 * z[1] + z[2] < 0            # the height over a fixed place rises, then falls
            m = math.hypot(gu, gv) * R
            if abs(g0) >= m * (1 - 1e-9):                  # one sign all over the end copy
                continue
            al, be = math.atan2(gv, gu), math.acos(-g0 / m)
            line = [al + be, al - be]                      # where <n, v> = 0 meets the rim
            rim = [math.cos(q) > 0 for q in line]
            own = k == 1                                   # the rim away from the sweep: front at the end, rear at the start
            e = [None, None]
            if rim[0] != rim[1]:
                e = [R * math.sin(line[rim.index(q)]) for q in (False, True)]
                if not smooth:
                    e[0 if own else 1] = self._arc_end(k, s, -1 if own else 1)
            elif smooth and rim[0] == own:
                continue                                   # the flat rest runs smoothly into the wall: no edge
            if None not in e:
                self.cross[k] = e
                if smooth:
                    u, v = (np.array([-1.0, 1.0]) * np.sqrt(R * R - np.array(e) ** 2), np.array(e))
                    x = np.linspace(0, 1, 60)[:, None]
                    P, F = self.p.fr(np.array(s))
                    X = self.C + (u[0] + x * (u[1] - u[0])) * self.e1 + (v[0] + x * (v[1] - v[0])) * self.e2
                    self.line[k] = self.foot(P + X @ F.T, s + X[:, 0])
                continue
            # the other sign only on a sliver at the rim: how high it stands
            low = (m - abs(g0)) ** 2 / (2 * max(abs(gu), 1e-12))
            if low > SLIVER * R:
                raise Unsupported(E_ENDS)
            self.left_out = max(self.left_out, low)

    def _arc_end(self, k, s, sg):
        """Lateral on the rear (sg -1) or the front rim of an end copy at which both rims are equally high, or None."""
        P, F = self.p.fr(np.array(s))

        def f(v):
            u = sg * np.sqrt(np.maximum(self.R ** 2 - v * v, 0))
            q = P + (self.C + u[:, None] * self.e1 + v[:, None] * self.e2) @ F.T
            S, y = self.foot(q, s + self.xc + u)
            a, b = self.width(S)
            r = self.balance(S, y)
            r[(y <= a + 1e-3 * self.R) | (y >= b - 1e-3 * self.R)] = np.nan
            return r
        th = np.linspace(-1.555, 1.555, 160)               # denser towards the contacts
        v = np.sin(th) * self.R
        r = f(v)
        i = np.nonzero(r[:-1] * r[1:] < 0)[0]
        if len(i) != 1:
            return None
        i = i[0]
        return float(zero(f, v[i:i + 1], v[i + 1:i + 2], r[i:i + 1], r[i + 1:i + 2], 14)[0])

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
    d = None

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
            if self.tick:
                self.tick(0.0)
            d.make_seam(self)

    def disc_wall(self, d):
        """The two surfaces of one end disc, left and right of the seam. Where the seam crosses an end copy, one half of
        that copy stays flat and the other is lifted by the neighbouring poses: a fan from the rim's contact to the seam.
        No corner of a face lies inside an edge of another one. Returns the rim angles where the end caps must be split."""
        L, R, na = self.p.L, d.R, self.na
        S, ramp = self.S, min(3.0 * R, L / 3)
        mode, raised = [], []
        for k, s in ((0, 0.0), (1, L)):
            g = d.g(s)
            if d.cross[k]:
                mode.append(1 if k == 0 else -1)
                raised.append(bool(g[2] > 0) if k == 0 else bool(g[2] < 0))        # is it the left half
            else:
                mode.append(1 if g[0] < 0 else -1)
                raised.append(None)
        _p, _b, e = d.rim_at(S)
        (ql, Sl, yl), (qr, Sr, yr) = e[True], e[False]
        w = (1 - sm(S / ramp)) * mode[0] + (1 - sm((L - S) / ramp)) * mode[1]        # the rows lean to the rims at the ends

        ml, mr = np.gradient(yl, Sl), np.gradient(yr, Sr)  # a row leaves its contact along the footprint's border

        def row(y):
            """Footprint of the rows, y: lateral place on the straight line between the two contacts."""
            y = np.clip(y, yr[:, None], yl[:, None])
            f = (y - yr[:, None]) / (yl - yr)[:, None]
            h = w[:, None] * np.sqrt((yl[:, None] - y) * (y - yr[:, None]))
            return Sr[:, None] + (Sl - Sr)[:, None] * f + h, y + h * (ml[:, None] * f + mr[:, None] * (1 - f))
        lo, hi = yr + 0.02 * (yl - yr), yl - 0.02 * (yl - yr)
        y0 = np.clip(d.seam(S + d.xc), lo, hi)
        for _ in range(80):
            sc, yc = (q[:, 0] for q in row(y0[:, None]))
            y0 = np.clip(y0 + 0.5 * (d.seam(sc) - yc), lo, hi)
        sc, yc = (q[:, 0] for q in row(y0[:, None]))

        def body(th):
            return d.C + R * (np.cos(th)[..., None] * d.e1 + np.sin(th)[..., None] * d.e2)

        def turn(t0, t1):
            return t0 + (t1 - t0 + math.pi) % (2 * math.pi) - math.pi

        def over(X, s):
            """Footprint of points of an end copy."""
            q = self.put(s, X)
            return d.foot(q, s + X[:, 0])

        # the seam's end on the first and on the last row, as an angle on the rim of the end copy
        ang = []
        for k, i, s in ((0, 0, 0.0), (1, -1, L)):
            if d.cross[k]:
                v = d.cross[k][1 if k == 0 else 0]
                u = mode[k] * math.sqrt(R * R - v * v)
            else:
                u, v, _z = (float(q[0]) for q in d.at(np.array([s]), sc[i:][:1], yc[i:][:1]))
                n = math.hypot(u, v)
                u, v = u * R / n, v * R / n
            ang.append(math.atan2(v, u))
            q = over(body(np.array([ang[-1]])), s)
            sc[i], yc[i] = q[0][0], q[1][0]
        mid, hw = (yl + yr) / 2, (yl - yr) / 2
        x01 = np.linspace(0, 1, na)
        rim = {0: (d.ph[0], d.be[0]), 1: (d.ph[-1], d.be[-1])}
        lifted, G2 = {}, {}
        inner = d.point(sc, yc, d.top_of(sc, yc))
        for k, i, s in ((0, 0, 0.0), (1, -1, L)):
            inner[i] = self.put(s, body(np.array(ang[k])))
        for left, q in ((True, ql), (False, qr)):
            sg = 1 if left else -1
            a1 = np.arccos(np.clip((y0 - mid) / hw * sg, -1, 1))
            SS, y = row(mid[:, None] + sg * hw[:, None] * np.cos(a1[:, None] * x01))
            G = d.point(SS, y, d.top_of(SS, y))
            for k, i, s in ((0, 0, 0.0), (1, -1, L)):      # the end rows lie over the rim, or are the rim itself
                t0 = rim[k][0] + sg * rim[k][1]
                X = body(np.linspace(t0, turn(t0, ang[k]), na))
                if raised[k] is not None and raised[k] == left:
                    A, B = over(X, s)
                    G[i] = d.point(A, B, d.top_of(A, B))
                    lifted[k] = (A, B, G[i])
                else:
                    G[i] = self.put(s, X)
            G[:, 0], G[:, -1] = q, inner
            G2[left] = G
            self.grids.append(np.transpose(G, (1, 0, 2)))
        # the end copies
        split = []
        for k, s in ((0, 0.0), (1, L)):
            p, b = rim[k]
            own = -1 if k == 0 else 1                      # the rim that also bounds the cap
            if d.cross[k]:
                v = d.cross[k][0 if k == 0 else 1]
                to = math.atan2(v, own * math.sqrt(R * R - v * v))
                split.append(to)
                chord, height = self._chord(d, k, s, na)
                for left in (True, False):
                    t0 = p + (b if left else -b)
                    X = body(np.linspace(t0, turn(t0, to), na))
                    if raised[k] != left:                  # flat
                        self.flats.append([self.put(s, X), self.put(s, body(np.linspace(t0, turn(t0, ang[k]), na))), height])
                        continue
                    A, B = over(X, s)
                    A2, B2, Q2 = lifted[k]
                    j, l = x01[None, :], x01[:, None]      # j from the cap's rim to the lifted row, l from the contact out
                    ca, cb = chord
                    SF = (1 - j) * A[:, None] + j * A2[:, None] + l * l * (ca - (1 - j) * A[-1] - j * A2[-1])
                    yF = (1 - j) * B[:, None] + j * B2[:, None] + l * l * (cb - (1 - j) * B[-1] - j * B2[-1])
                    H = d.point(SF, yF, d.top_of(SF, yF))
                    H[-1] = height
                    H[:, 0], H[:, -1] = self.put(s, X), Q2
                    H[0] = Q2[0]
                    self.grids.append(H)
            elif mode[k] == own:                           # the wall starts at the cap's rim
                split.append(ang[k])
            else:                                          # flat, whole
                to = p + (math.pi if k == 0 else 0.0)
                split.append(to)
                r = []
                for left in (True, False):
                    t0 = p + (b if left else -b)
                    for t1 in (to, ang[k]):
                        r.append(self.put(s, body(np.linspace(t0, turn(t0, t1), na))))
                self.flats.append(r)
        return split

    def _chord(self, d, k, s, na):
        """The seam over an end copy, from the cap's rim to the other one: footprint and points in its disc."""
        if d.line[k] is not None:
            A, B = d.line[k]
            i = np.linspace(0, len(A) - 1, na)
            A, B = np.interp(i, np.arange(len(A)), A), np.interp(i, np.arange(len(B)), B)
        else:
            v = np.array(d.cross[k])
            X = d.C + (np.array([-1.0, 1.0]) * np.sqrt(d.R ** 2 - v * v))[:, None] * d.e1 + v[:, None] * d.e2
            E = d.foot(self.put(s, X), s + X[:, 0])
            x = np.linspace(0, 1, na)
            A = E[0][0] + (E[0][1] - E[0][0]) * x
            B = np.r_[E[1][0], d.root(A[1:-1]), E[1][1]]
        if k == 1:
            A, B = A[::-1], B[::-1]
        return (A, B), d.point(A, B, d.at(np.full(na, s), A, B)[2])

    def caps(self, k, split):
        """The end cap over the whole profile in two halves that meet where the seams of the two discs arrive."""
        s, C = (0.0, self.p.L)[k], self.contact((0.0, self.p.L)[k])
        h0, h1 = C[0][0][0], C[-1][0][-1]
        base = math.pi if k == 0 else 0.0

        def rel(t, ph):
            return (t - ph - base + math.pi) % (2 * math.pi) - math.pi
        r0, r1 = rel(split[0], C[0][2][0]), rel(split[1], C[-1][2][-1])
        for h, r, ph, be in C:
            m = ph + base + r0 + (r1 - r0) * (h - h0) / (h1 - h0)
            for t0 in (ph + be, ph - be + (2 * math.pi if k == 0 else 0.0)):
                th = t0[:, None] + (m - t0)[:, None] * np.linspace(0, 1, self.na)
                self.grids.append(np.array([self.put(s, self.t.point(np.full(self.na, x), np.full(self.na, y), t))
                                            for x, y, t in zip(h, r, th)]))

    def build(self):
        if self.d is None:
            self.events()
        for k in range(len(self.t.pr) - 1):
            for left in (True, False):
                self.grids.append(np.transpose([self.side(s, k, left) for s in self.S], (1, 0, 2)))
        sp = []
        for i, d in enumerate(self.d):
            if self.tick:
                self.tick(self.p.L * (i + 1) / 3)
            sp.append(self.disc_wall(d))
        self.caps(0, [sp[0][0], sp[1][0]])
        self.caps(1, [sp[0][1], sp[1][1]])
        return self.grids, self.flats
