# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Body Sweep, analytic method: turned tools the path runs through. Copyright (c) 2026 Sedat Kuran - MIT License
"""A turned tool, also one with rounded edges, that stands across the path with the path through its axis.

Notation of bodysweep_analytic3d: tool axis a across the path tangent T, b = a x T, body point X moving with v = T + w x X.
The normal of a turned surface at (r, h), n = (nr, na) in the axial plane, meets the axis at q = h - r na / nr. There
v = T (1 - q <k, a>), parallel to T, so <n, v> = 0 leaves two possibilities:

  cos(theta) = 0             the tool's axial section across the path. It never changes: the sides are that section
                             carried along the path;
  nr (1 - h ka) + r na ka = 0, ka = <k, a>
                             a whole circle around the axis. It exists only near the end the path bends away from (the
                             flat, and a little of its rounded edge); its front and rear carry that end's wall.

So the profile is cut where the second kind can reach. Below the cut the section is the envelope; above it the wall is the
highest of all poses over every point, found on the tool's surface. That wall reaches from the rear rim of the first copy
to the front rim of the last one, as one surface.

Needs numpy only."""
import math

import numpy as np

from .bodysweep_analytic3d import Unsupported, E_TOOL, E_TIGHT, E_PATH

ARC = 17               # samples of a profile piece and of a wall across the path
TURN = 33              # samples of a half turn


# ------------------------------------------------------------------ profile
class Piece:
    """Piece of the profile, line or arc, from the bottom to the top: (r, h) and outward normal at x in 0..1."""

    def __init__(self, p, q, centre=None):
        self.p, self.q = np.asarray(p, float), np.asarray(q, float)
        self.c = None if centre is None else np.asarray(centre, float)
        if self.c is not None:
            u, w = self.p - self.c, self.q - self.c
            self.R = float(np.linalg.norm(u))
            self.a0 = math.atan2(u[1], u[0])
            self.da = math.atan2(u[0] * w[1] - u[1] * w[0], u @ w)

    def at(self, x):
        x = np.asarray(x, float)
        if self.c is None:
            return self.p + np.multiply.outer(x, self.q - self.p)
        a = self.a0 + x * self.da
        return self.c + self.R * np.stack([np.cos(a), np.sin(a)], -1)

    def normal(self, x):
        x = np.asarray(x, float)
        if self.c is None:                                 # solid on the left of the way bottom -> top
            t = (self.q - self.p) / np.linalg.norm(self.q - self.p)
            return np.broadcast_to([t[1], -t[0]], x.shape + (2,))
        a = self.a0 + x * self.da
        return math.copysign(1.0, self.da) * np.stack([np.cos(a), np.sin(a)], -1)

    def cut(self, x0, x1):
        return Piece(self.at(x0), self.at(x1), self.c)


def _meridian(f, pos, ax, fit):
    """(start, end, centre or None, middle) of the profile of a face that is turned in fact though not by its type: FreeCAD
    stores the round edge between a cylinder and a cone as a free-form surface. None when it is not turned, or its
    profile is neither a line nor an arc within fit."""
    u0, u1, v0, v1 = f.ParameterRange
    q = np.array([[tuple(f.valueAt(u, v)) for v in np.linspace(v0, v1, 17)] for u in np.linspace(u0, u1, 17)]) - pos
    h = q @ ax
    X = np.stack([np.linalg.norm(q - h[..., None] * ax, axis=-1), h], -1)
    if np.abs(X - X[:1]).max() > np.abs(X - X[:, :1]).max():
        X = np.transpose(X, (1, 0, 2))
    if np.abs(X - X[:1]).max() > fit:
        return None
    M = X.mean(0)
    a, m, b = M[0], M[8], M[16]
    n = np.array([b[1] - a[1], a[0] - b[0]])
    w = np.linalg.norm(n)
    if w < fit:
        return None
    n = n / w
    if np.abs((M - a) @ n).max() < fit:
        return a, b, None, m
    e = float((m - a) @ n)                                 # the arc through both ends and the middle
    t = (b - a) / w
    y = float((m - a) @ t)
    k = (e * e + y * y - y * w) / (2 * e)
    c = a + t * w / 2 + n * k
    if np.abs(np.linalg.norm(M - c, axis=1) - np.linalg.norm(a - c)).max() > fit:
        return None
    return a, b, c, m


def _profile(tool):
    """(point on the axis, axis, [Piece] from the bottom of the axis to its top); None: not a full turned solid."""
    ax = pos = None
    for f in tool.Faces:
        n = type(f.Surface).__name__
        if n in ("Cylinder", "Cone", "Toroid"):
            ax, pos = np.array(tuple(f.Surface.Axis)), np.array(tuple(f.Surface.Center))
            break
        if n == "SurfaceOfRevolution":
            ax, pos = np.array(tuple(f.Surface.Direction)), np.array(tuple(f.Surface.Location))
            break
        if n not in ("Plane", "Sphere", "BSplineSurface"):
            return None
    if ax is None:
        return None
    ax = ax / np.linalg.norm(ax)
    size = tool.BoundBox.DiagonalLength
    tol = 1e-6 * size
    raw = []

    def add(a, b, c):
        if not any(min(np.linalg.norm(a - p) + np.linalg.norm(b - q), np.linalg.norm(a - q) + np.linalg.norm(b - p)) < 4 * tol
                   for p, q, _ in raw):                    # (a face may come in two halves)
            raw.append((a, b, c))
    for f in tool.Faces:
        s, n = f.Surface, type(f.Surface).__name__
        if n in ("BSplineSurface", "SurfaceOfRevolution"):
            g = _meridian(f, pos, ax, max(1e-3, 1e-5 * size))
            if g is None:
                return None
            add(*g[:3])
            continue
        if n not in ("Plane", "Cylinder", "Cone", "Toroid", "Sphere"):
            return None
        if n != "Sphere" and np.linalg.norm(np.cross(np.array(tuple(s.Axis)) / s.Axis.Length, ax)) > 1e-6:
            return None
        if n == "Plane":
            continue
        d = np.array(tuple(s.Center)) - pos
        if np.linalg.norm(np.cross(d, ax)) > tol:
            return None
        u, _, v0, v1 = f.ParameterRange
        if n == "Sphere" and np.linalg.norm(np.cross(np.array(tuple(s.Axis)) / s.Axis.Length, ax)) > 1e-6:
            return None

        def rh(v):
            q = np.array(tuple(s.value(u, v))) - pos
            return np.array([np.linalg.norm(np.cross(q, ax)), q @ ax])
        a, m, b = rh(v0), rh((v0 + v1) / 2), rh(v1)
        c = None
        if n in ("Toroid", "Sphere"):
            if v1 - v0 > math.pi - 1e-6 and n == "Toroid":
                return None
            c = np.array([s.MajorRadius if n == "Toroid" else 0.0, d @ ax])
            if abs(np.linalg.norm(m - c) - (s.MinorRadius if n == "Toroid" else s.Radius)) > tol:
                return None                                # the inner side of a torus that meets itself
        add(a, b, c)
    # chain from the bottom end; flat faces fill the gaps along r
    ends = [e for p, q, _ in raw for e in (p, q)]
    lo = min(e[1] for e in ends)
    cur = np.array([0.0, lo])
    out, left = [], list(raw)
    while left:
        d = [min(np.linalg.norm(p - cur), np.linalg.norm(q - cur)) for p, q, _ in left]
        i = int(np.argmin(d))
        if d[i] > 4 * tol:                                 # a flat ring or disc: the nearest end at this height
            g = [min([abs(e[0] - cur[0]) for e in (p, q) if abs(e[1] - cur[1]) < 4 * tol] or [np.inf]) for p, q, _ in left]
            i = int(np.argmin(g))
            if not np.isfinite(g[i]):
                return None
            p, q, _ = left[i]
            e = min((e for e in (p, q) if abs(e[1] - cur[1]) < 4 * tol), key=lambda e: abs(e[0] - cur[0]))
            out.append(Piece(cur, [e[0], cur[1]]))
            cur = out[-1].q
            continue
        p, q, c = left.pop(i)
        if np.linalg.norm(q - cur) < np.linalg.norm(p - cur):
            p, q = q, p
        out.append(Piece(p, q, c))
        cur = q
    if cur[0] > 4 * tol:
        out.append(Piece(cur, [0.0, cur[1]]))
    vol = 0.0                                              # a bore, a slot or a part of a turn shows in the volume
    for w in out:
        P = w.at(np.linspace(0, 1, 2 if w.c is None else 257))
        r0, r1, dh = P[:-1, 0], P[1:, 0], np.diff(P[:, 1])
        vol += float((math.pi / 3 * dh * (r0 * r0 + r0 * r1 + r1 * r1)).sum())
    if abs(vol / tool.Volume - 1) > 1e-4:
        return None
    return pos, ax, out


# ------------------------------------------------------------------ sweep
class CentredSweep:
    """bodysweep_analytic3d uses it like an EdgeSweep: build(step) -> grids, flats, None."""

    def __init__(self, path, tool):
        got = _profile(tool)
        if got is None:
            raise Unsupported(E_TOOL)
        pos, ax, pieces = got
        self.p, L = path, path.L
        P0, F = path.frame(0.0)
        size = tool.BoundBox.DiagonalLength
        d = P0 - pos
        h0 = float(d @ ax)
        if abs(ax @ F[:, 0]) > 1e-5 or np.linalg.norm(d - h0 * ax) > 2e-5 * size:
            raise Unsupported(E_TOOL)
        up = np.array([0.0, h0])                           # heights from the path
        pieces = [Piece(w.p - up, w.q - up, None if w.c is None else w.c - up) for w in pieces]
        a = F[:, 1:].T @ ax
        self.a = a / np.linalg.norm(a)                     # in (U, W)
        self.b = np.array([-self.a[1], self.a[0]])
        k = path.kb @ self.a
        self.ka, self.kb = k, path.kb @ self.b
        self.k = float(k.min()), float(k.max())
        q = np.vstack([w.at(np.linspace(0, 1, 33)) for w in pieces])
        self.R = float(q[:, 0].max())
        self.size = size
        path.check_room(np.array([x * self.b + h * self.a for x in (-self.R, self.R)
                                  for h in (q[:, 1].min(), q[:, 1].max())]), 2 * self.R)
        if L < 0.05 * size:
            raise Unsupported(E_PATH)
        self._cut(pieces)

    def _free(self, p, n):
        """Only the axial section touches at the profile point p with normal n, on the whole path."""
        return min(n[0] * (1 - p[1] * k) + p[0] * n[1] * k for k in self.k) > 1e-9

    def _cut(self, pieces):
        """self.mid: the pieces whose axial section is the envelope; self.ends: per end (sign, radius, pieces of its wall)."""
        N, last = 400, len(pieces) - 1
        X = np.linspace(0, 1, N + 1)
        pt, bad, at, sg = [], [], [], []                   # samples from the bottom of the axis to its top
        prev = None
        for i, w in enumerate(pieces):
            P, M = w.at(X), w.normal(X)
            if prev is not None and prev[0] * M[0][1] - prev[1] * M[0][0] > 1e-6:
                for f in np.linspace(0, 1, 60)[1:-1]:      # a sharp edge has all the normals in between
                    n = prev * (1 - f) + M[0] * f
                    pt.append(P[0])
                    at.append(float(i))
                    sg.append(n[1])
                    bad.append(not self._free(P[0], n / np.linalg.norm(n)))
            disc = i in (0, last) and w.c is None and abs(M[0][0]) < 1e-9 and w.at(1.0 if i else 0.0)[0] < 1e-9
            for x, q, n in zip(X, P, M):
                pt.append(q)
                at.append(i + float(x))
                sg.append(n[1])
                bad.append(disc or (min(self.k) < -1e-12 or max(self.k) > 1e-12 or n[0] > 1e-9) and not self._free(q, n))
            prev = M[-1]
        pt, bad, at, sg = np.array(pt), np.array(bad), np.array(at), np.array(sg)
        r = pt[:, 0]
        least = 0.25 * self.R                              # a round or pointed end: its pole must lie inside the wall
        cuts = []
        for s in (-1, 1):
            j = np.nonzero(bad & (sg * s > 0))[0]
            o = np.arange(len(r)) if s < 0 else np.arange(len(r))[::-1]
            e = int(np.nonzero(o == (j.max() if s < 0 else j.min()))[0][0]) if len(j) else 0
            if r[o[e]] < 1e-2 * self.R:
                g = np.nonzero(r[o] >= least)[0]
                e = int(g[0])
            z = o[:e + 1]
            if (np.diff(r[z]) < -1e-9 * self.size).any() or (sg[z] * s < -1e-9).any():
                raise Unsupported(E_TIGHT)                 # circles touch at the waist: the bend is too tight there
            cuts.append(at[o[e]])
        lo, hi = cuts
        if hi - lo < 1e-6:
            raise Unsupported(E_TIGHT)

        def part(x0, x1):
            out = []
            for i, w in enumerate(pieces):
                a, b = max(x0 - i, 0.0), min(x1 - i, 1.0)
                if b - a > 1e-6:
                    q = w.cut(a, b) if (a, b) != (0.0, 1.0) else w
                    if np.linalg.norm(q.q - q.p) > 1e-7 * self.size:
                        out.append(q)
            return out
        self.mid = part(lo, hi)
        self.ends = [(-1, float(self.mid[0].p[0]), part(0.0, lo)), (1, float(self.mid[-1].q[0]), part(hi, last + 1.0))]

    @staticmethod
    def _height(sign, pieces, r):
        """Height (along sign * axis) of an end's surface over the radius r."""
        h = np.full(r.shape, -np.inf)
        for w in pieces:
            r0, r1 = sorted((w.p[0], w.q[0]))
            j = (r >= r0 - 1e-9) & (r <= r1 + 1e-9)
            x = np.clip(r[j], r0, r1)
            if w.c is None:
                y = w.p[1] + (x - w.p[0]) * (w.q[1] - w.p[1]) / (w.q[0] - w.p[0]) if r1 - r0 > 1e-12 else np.full(x.shape, w.p[1])
                h[j] = np.maximum(h[j], sign * y)
            else:
                h[j] = np.maximum(h[j], sign * w.c[1] + np.sqrt(np.maximum(w.R ** 2 - (x - w.c[0]) ** 2, 0.0)))
        return h

    def _frames(self, s, sign):
        """Point, tangent, side and up vectors at stations s; straight beyond the path's ends."""
        s = np.asarray(s, float)
        q = np.clip(s, 0.0, self.p.L).ravel()
        P, T, U, W = self.p.frames(q)
        P = P + (s.ravel() - q)[:, None] * T
        a = sign * (U * self.a[0] + W * self.a[1])
        b = U * self.b[0] + W * self.b[1]
        return [v.reshape(s.shape + (3,)) for v in (P, T, b, a)]

    def _wall(self, sign, rho, pieces, S0, phi, tick):
        """What one end sweeps: rows straight across the path, at both ends the half rim."""
        L = self.p.L
        ramp = min(3.0 * rho, L / 2.02)

        def sm(y):
            y = np.clip(y, 0.0, 1.0)
            return y * y * (3 - 2 * y)
        w0, w1 = 1 - sm(S0 / ramp), 1 - sm((L - S0) / ramp)
        round_ = (w0 + w1)[:, None]
        x = rho * (round_ * np.cos(phi) + (1 - round_) * (1 - 2 * phi / math.pi))
        S = S0[:, None] + (w1 - w0)[:, None] * rho * np.sin(phi)
        best = np.full(x.shape, -np.inf)
        dot = lambda u, v: np.einsum("...i,...i->...", u, v)
        n = len(S0)
        for c in range(0, n, 60):                          # a few rows at a time: memory, and Stop
            if tick:
                tick(float(S0[c]))
            xs, ss = x[c:c + 60], S[c:c + 60]
            P, T, B, A = self._frames(ss, sign)

            def over(u):
                """Height over (S, x) of the tool point at u (-1 rear rim .. 1 front rim) of its own chord."""
                t, x1 = ss[..., None] - u * np.sqrt(np.maximum(rho ** 2 - xs ** 2, 0.0))[..., None], np.repeat(xs[..., None], u.shape[-1], -1)
                for i in range(12):
                    y1 = u * np.sqrt(np.maximum(rho ** 2 - x1 ** 2, 0.0))
                    h = self._height(sign, pieces, np.minimum(np.hypot(x1, y1), rho))
                    p, tt, bb, aa = self._frames(t, sign)
                    q = p + y1[..., None] * tt + x1[..., None] * bb + h[..., None] * aa - P[..., None, :]
                    e, g = dot(q, T[..., None, :]), dot(q, B[..., None, :]) - xs[..., None]
                    on = (t >= -1e-9) & (t <= L + 1e-9)
                    if i == 11 or not on.any() or max(np.abs(e[on]).max(), np.abs(g[on]).max()) < 1e-7 * self.size:
                        break
                    # Newton: a pose moves its points by 1 - <k, X>
                    ka = sign * np.interp(t, self.p.s, self.ka, 0.0, 0.0)
                    kb = np.interp(t, self.p.s, self.kb, 0.0, 0.0)
                    t = t - e / np.maximum((1 - ka * h - kb * x1) * dot(tt, T[..., None, :]), 0.04)
                    x1 = np.clip(x1 - g, -rho, rho)
                ok = (t >= -1e-9) & (t <= L + 1e-9) & (np.abs(e) < 1e-5 * self.size) & (np.abs(g) < 1e-5 * self.size)
                return np.where(ok, dot(q, A[..., None, :]), -np.inf)
            f = np.linspace(math.pi, 0.0, 33)
            f = np.broadcast_to(f, xs.shape + f.shape)
            H = over(np.cos(f))
            top = H.max(-1)
            d = math.pi / 32
            for _ in range(3):
                m = np.take_along_axis(f, H.argmax(-1)[..., None], -1)
                f = np.clip(m + d * np.linspace(-1, 1, 9), 0.0, math.pi)
                H = over(np.cos(f))
                top = np.maximum(top, H.max(-1))
                d /= 4
            for t0 in (0.0, L):                            # the first and the last copy, at rest
                p, tt, bb, aa = self._frames(np.array(t0), sign)
                y1, x1 = ss - t0, xs.copy()
                for i in range(12):
                    rr = np.hypot(x1, y1)
                    h = self._height(sign, pieces, np.minimum(rr, rho))
                    q = p + y1[..., None] * tt + x1[..., None] * bb + h[..., None] * aa - P
                    e, g = dot(q, T), dot(q, B) - xs
                    y1, x1 = y1 - e / np.maximum(dot(tt, T), 0.1), x1 - g
                ok = (rr <= rho * (1 + 1e-6)) & (np.abs(e) < 1e-5 * self.size) & (np.abs(g) < 1e-5 * self.size)
                top = np.maximum(top, np.where(ok, dot(q, A), -np.inf))
            best[c:c + 60] = top
        if not np.isfinite(best[1:-1, 1:-1]).all():
            raise Unsupported(E_TIGHT)
        P, T, B, A = self._frames(S, sign)
        G = P + x[..., None] * B + np.where(np.isfinite(best), best, 0.0)[..., None] * A
        return G

    def build(self, step, tick=None):
        L = self.p.L
        n = int(min(500, max(24, math.ceil(L / min(step, self.R / 8.0))))) + 1
        S = np.linspace(0.0, L, n)
        phi = np.linspace(0.0, math.pi, TURN)
        P, T, B, A = self._frames(S, 1)
        g = np.linspace(0, 1, ARC)
        grids = []
        walls = []
        for sign, rho, pieces in self.ends:
            w = self._wall(sign, rho, pieces, S, phi, tick)
            h = (self.mid[0].p if sign < 0 else self.mid[-1].q)[1]
            w[:, 0] = P + rho * B + h * A                  # the edges it shares with the sides and the end copies
            w[:, -1] = P - rho * B + h * A
            for i, d in ((0, -1), (-1, 1)):
                w[i] = P[i] + h * A[i] + rho * (np.outer(np.cos(phi), B[i]) + d * np.outer(np.sin(phi), T[i]))
            walls.append(np.transpose(w, (1, 0, 2)))
        for q in self.mid:
            c = q.at(g)
            for x in (1, -1):
                grids.append(P[None] + x * c[:, :1, None] * B[None] + c[:, 1:, None] * A[None])
            for i, d in ((0, -1), (-1, 1)):
                ring = np.outer(np.cos(phi), B[i]) + d * np.outer(np.sin(phi), T[i])
                grids.append(P[i] + c[:, :1, None] * ring[None] + c[:, 1:, None] * A[i])
        return grids + walls, [], None


def centred_sweep(path, tool):
    """CentredSweep, or None when the tool or its place on the path does not fit."""
    try:
        return CentredSweep(path, tool)
    except Unsupported:
        return None
