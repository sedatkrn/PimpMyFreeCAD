# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Body Sweep, analytic method for 3D paths. Copyright (c) 2026 Sedat Kuran - MIT License
"""Body Sweep, Analytic method on 3D paths: the envelope from formulas, without sections, copies or booleans.

The tool follows the path with a rotation-minimizing frame (columns T, U, W; T = path tangent). In that frame a body point X
moves with v = x + w x X, w = x cross k, where k is the curvature vector of the path. Two kinds of tools have an envelope in
closed form:

PRISM along the path (any profile; also stepped, like a hammer). Let a side point with outward normal n pass the station
plane S at pose t. Its outward height h obeys   dh/dt = -(t - S) <n, k(t)>,   so the outermost pose - the envelope - is the
tool's front edge, its rear edge, or a moment where dh/dt turns from + to - (the path point itself passes, or the path
starts to bend the other way). The highest is taken. The maximum is continuous, so every wall is ONE surface from the first copy's back to the last copy's front.

TURNED solid (cylinders and cones on one axis a). The normal at height h passes through the axis point Q = c + (h + r r') a,
so contact, <N, v> = 0, reads   cos(theta - phi) = r' <a, v(Q)> / |v(Q) perpendicular to a|:   two points per height, the left
and the right wall. An end disc is carried by the front or the rear half of its rim, whichever side <n, v> says.

Needs numpy only. FreeCAD's Part builds the faces and sews them."""
import math

import numpy as np

from .i18n import QT_TRANSLATE_NOOP

CHAMFER = 0.01         # mm: left at the convex corners of a prism. The strip a corner edge sweeps has no width where both
#                        neighbours use the same pose, and OCC cannot sew a face that closes to nothing
ALIGN_TOL = 0.05       # mm: how much a prism's profile may drift along the tool and still count as "along the path"
FLAT = 1e-6            # <n, v> below this along the whole path: an end disc sweeps flat (planar path)
MAX_STATIONS = 500

E_TOOL = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep (Analytic): on this path the tool must be a prism along the path or a turned solid "
                           "(cylinders, cones); use another method")
E_BEHIND = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep (Analytic): on a 3D path a turned tool must lie behind the start of the path; use "
                             "another method")
E_TIGHT = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep (Analytic): the path bends too tightly for this tool or runs over itself; use another "
                            "method")
E_PATH = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep (Analytic): 3D paths must be smooth and open; use another method")
E_ENDS = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep (Analytic): the path turns the other way too close to its end for this tool; use "
                           "another method")
E_ROLL = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep (Analytic): with a twist or World Z the tool must be a turned solid (cylinders, "
                           "cones) across the path or a prism with flat sides along it; use another method")
E_CORNER = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep (Analytic): around the corners of a flat path only extrusions square to its plane and "
                             "turned tools standing square on it, with the path through their axis, can be followed; use another method")
E_CLOSED = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Body Sweep (Analytic): the result is not closed; try another method")


class Unsupported(Exception):
    """The tool or the path is outside the closed forms; the text goes to the panel."""


class Cancelled(Exception):
    pass


# ------------------------------------------------------------------ path
class Path:
    """Points, tangents, curvature vectors (exact, from the edges) and rotation-minimizing frames over arc length;
    extended straight at both ends."""
    _tab = None

    def __init__(self, edges, hint, samples=3000):
        total = sum(e.Length for e in edges)
        P, T, K = [], [], []
        for e, rev in _chain(edges, hint):
            n = max(60, int(samples * e.Length / total))
            ts = np.linspace(e.FirstParameter, e.LastParameter, n)
            if rev:
                ts = ts[::-1]
            p = np.array([tuple(e.valueAt(t)) for t in ts])
            d1 = np.array([tuple(e.derivative1At(t)) for t in ts])
            d2 = np.array([tuple(e.derivative2At(t)) for t in ts])
            sp = np.linalg.norm(d1, axis=1)
            if sp.min() < 1e-9 * sp.max():
                raise Unsupported(E_PATH)
            t = d1 / sp[:, None]
            k = (d2 - (d2 * t).sum(1)[:, None] * t) / (sp ** 2)[:, None]
            if rev:
                t = -t
            if T and T[-1][-1] @ t[0] < math.cos(math.radians(0.5)):
                raise Unsupported(E_PATH)
            j = 1 if P else 0
            P.append(p[j:])
            T.append(t[j:])
            K.append(k[j:])
        self.P, self.T, self.K = np.vstack(P), np.vstack(T), np.vstack(K)
        if np.linalg.norm(self.P[0] - self.P[-1]) < 1e-4:
            raise Unsupported(E_PATH)
        self.s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(self.P, axis=0), axis=1))]
        self.L = float(self.s[-1])
        t = self.T[0]
        u = np.eye(3)[int(np.abs(t).argmin())]
        u = u - (u @ t) * t
        u /= np.linalg.norm(u)
        U = [u]
        for i in range(len(self.P) - 1):                   # double reflection (Wang, Juttler, Zheng, Liu 2008)
            v1 = self.P[i + 1] - self.P[i]
            c1 = v1 @ v1
            uL, tL = u - 2 / c1 * (v1 @ u) * v1, self.T[i] - 2 / c1 * (v1 @ self.T[i]) * v1
            v2 = self.T[i + 1] - tL
            c2 = v2 @ v2
            u = uL - 2 / c2 * (v2 @ uL) * v2 if c2 > 1e-24 else uL
            u = u - (u @ self.T[i + 1]) * self.T[i + 1]
            u /= np.linalg.norm(u)
            U.append(u)
        self.U = np.array(U)
        W = np.cross(self.T, self.U)
        self.kb = np.column_stack([(self.K * self.U).sum(1), (self.K * W).sum(1)])     # k in the frame (U, W)

    def frames(self, t):
        """P, T, U, W (n, 3) at arc lengths t inside the path."""
        t = np.atleast_1d(np.asarray(t, float))
        if self._tab is None or self._tab[0] is not self.U:
            self._tab = self.U, np.hstack([self.P, self.T, self.U])
        A, s = self._tab[1], self.s
        i = np.clip(np.searchsorted(s, t, side="right") - 1, 0, len(s) - 2)
        f = np.clip((t - s[i]) / (s[i + 1] - s[i]), 0.0, 1.0)[:, None]
        q = A[i] * (1 - f) + A[i + 1] * f
        P, T, U = q[:, :3], q[:, 3:6], q[:, 6:]
        T = T / np.sqrt(np.einsum("ij,ij->i", T, T))[:, None]
        U = U - np.einsum("ij,ij->i", U, T)[:, None] * T
        U = U / np.sqrt(np.einsum("ij,ij->i", U, U))[:, None]
        W = np.empty_like(T)
        W[:, 0] = T[:, 1] * U[:, 2] - T[:, 2] * U[:, 1]
        W[:, 1] = T[:, 2] * U[:, 0] - T[:, 0] * U[:, 2]
        W[:, 2] = T[:, 0] * U[:, 1] - T[:, 1] * U[:, 0]
        return P, T, U, W

    def frame(self, s):
        """Origin and 3 x 3 frame (columns T, U, W) at s; straight beyond the ends."""
        q = min(max(float(s), 0.0), self.L)
        P, T, U, W = self.frames(q)
        return P[0] + (s - q) * T[0], np.column_stack([T[0], U[0], W[0]])

    def k(self, s):
        return np.array([np.interp(s, self.s, self.kb[:, 0]), np.interp(s, self.s, self.kb[:, 1])])

    def check_room(self, C, length):
        """C: the tool's outline points (y, z). The sweep must not fold on the inside of a bend nor meet itself."""
        C = np.asarray(C, float)
        if (self.kb @ C.T).max() > 0.95:
            raise Unsupported(E_TIGHT)
        r = float(np.linalg.norm(C, axis=1).max())
        m = int(min(1200, max(20, 3 * self.L / max(r, 1e-6))))
        S = np.linspace(0, self.L, m)
        P = np.stack([np.interp(S, self.s, self.P[:, i]) for i in range(3)], 1)
        far = np.abs(S[:, None] - S[None]) > length + math.pi * r
        if far.any():
            d = np.sqrt(np.maximum(((P[:, None] - P[None]) ** 2).sum(2), 0))
            if d[far].min() < 1.96 * r:
                raise Unsupported(E_TIGHT)


def _chain(edges, hint):
    """[(edge, reversed)] from the free end nearest to hint."""
    edges = [e for e in edges if e.Length > 1e-7]

    def ends(e):
        return np.array(tuple(e.valueAt(e.FirstParameter))), np.array(tuple(e.valueAt(e.LastParameter)))
    E = [(e,) + ends(e) for e in edges]
    pts = [p for _, a, b in E for p in (a, b)]
    free = [p for i, p in enumerate(pts) if sum(np.linalg.norm(p - q) < 1e-4 for q in pts) == 1]
    if len(free) != 2:
        raise Unsupported(E_PATH)
    cur = min(free, key=lambda p: np.linalg.norm(p - hint))
    out = []
    while E:
        for i, (e, a, b) in enumerate(E):
            if np.linalg.norm(a - cur) < 1e-4:
                out.append((e, False))
                cur = b
                break
            if np.linalg.norm(b - cur) < 1e-4:
                out.append((e, True))
                cur = a
                break
        else:
            raise Unsupported(E_PATH)
        E.pop(i)
    return out


# ------------------------------------------------------------------ prism along the path
class Wall:
    """One smooth piece of a profile: points c (m, 2) and outward normals n (m, 2)."""

    def __init__(self, c):
        self.c = np.asarray(c, float)
        t = np.gradient(self.c, axis=0, edge_order=2 if len(self.c) > 2 else 1)
        n = np.c_[t[:, 1], -t[:, 0]]
        self.n = n / np.linalg.norm(n, axis=1)[:, None]
        self.straight = np.abs(self.n - self.n[0]).max() < 1e-6
        turn = self.n[:-1, 0] * self.n[1:, 1] - self.n[:-1, 1] * self.n[1:, 0]
        self.hollow = not self.straight and turn.min() < -1e-6

    def ext(self, d, end):
        i, j = (0, 1) if end == 0 else (-1, -2)
        e = self.c[i] - self.c[j]
        return self.c[i] + d * e / np.linalg.norm(e)


class Prism:
    chamfer = CHAMFER

    def __init__(self, path, walls, xa, xb):
        self.p, self.w, self.xa, self.xb = path, walls, xa, xb
        self.kind = []                                     # corner between wall i and i + 1
        for i, w in enumerate(walls):
            a, b = w.n[-1], walls[(i + 1) % len(walls)].n[0]
            s = a[0] * b[1] - a[1] * b[0]
            self.kind.append("smooth" if abs(s) < 0.02 and a @ b > 0 else ("convex" if s > 0 else "concave"))
        for i, k in enumerate(self.kind):
            if k == "concave" and not (walls[i].straight and walls[(i + 1) % len(walls)].straight):
                raise Unsupported(E_TOOL)
        if any(w.hollow for w in walls):
            raise Unsupported(E_TOOL)

    def outline(self):
        return np.vstack([w.c[:-1] for w in self.w])

    def envelope(self, S, c, n):
        """Outermost position of the side points c (normals n) on the station plane S, in that plane's coordinates."""
        path, L = self.p, self.p.L
        p, F = path.frame(S)
        m = len(c)

        def cross(t, x=None):
            """Body point (x, c) at pose t; x None: the x at which it lies on the plane. In-plane coordinates, station."""
            P, T, U, W = path.frames(t)
            Y = P + U * c[:, :1] + W * c[:, 1:] - p
            if x is None:
                x = -(Y @ F[:, 0]) / (T @ F[:, 0])
            X = Y + T * np.reshape(x, (-1, 1))
            return X @ F[:, 1:], X @ F[:, 0]

        def edge(x):
            t = np.clip(np.full(m, S - x), 0, L)
            for _ in range(4):
                t = np.clip(t - cross(t, np.full(m, x))[1], 0, L)
            return t                                       # held at a path end: the end copy crosses the plane there

        tf, tr = edge(self.xb), edge(self.xa)
        best = cross(tf)[0]
        h = (best * n).sum(1)
        q = cross(tr)[0]
        g = (q * n).sum(1)
        j = g > h
        best[j], h[j] = q[j], g[j]
        i0 = max(int(np.searchsorted(path.s, tf.min())) - 1, 0)
        i1 = int(np.searchsorted(path.s, tr.max())) + 1
        G = path.kb[i0:i1 + 1] @ n.T * (S - path.s[i0:i1 + 1])[:, None]     # dh/dt while the tool passes the plane
        for i, j in zip(*np.nonzero((G[:-1] > 0) & (G[1:] <= 0))):
            s0, s1 = path.s[i0 + i], path.s[i0 + i + 1]
            t = s0 + (s1 - s0) * G[i, j] / (G[i, j] - G[i + 1, j])
            if tf[j] < t < tr[j]:
                q = cross(np.full(m, t))[0][j]
                if q @ n[j] > h[j]:
                    best[j], h[j] = q, q @ n[j]
        return best

    def ring(self, S, nu):
        """The outline of the envelope on station S: nu points per wall, walls cut at concave corners, chamfered."""
        m = len(self.w)
        lo, hi = [0.0] * m, [0.0] * m                      # how far a wall runs past its ends (concave corners)
        for i in range(m):
            if self.kind[i] != "concave":
                continue
            A, B = self.w[i], self.w[(i + 1) % m]
            a = b = 0.0
            for _ in range(4):
                e = 1e-3
                pa = self.envelope(S, np.array([A.ext(a, 1), A.ext(a + e, 1)]), np.array([A.n[-1]] * 2))
                pb = self.envelope(S, np.array([B.ext(b, 0), B.ext(b + e, 0)]), np.array([B.n[0]] * 2))
                da, db = np.linalg.solve(np.column_stack([(pa[1] - pa[0]) / e, -(pb[1] - pb[0]) / e]), pb[0] - pa[0])
                a, b = a + da, b + db
            hi[i], lo[(i + 1) % m] = a, b
        out = []
        for i, w in enumerate(self.w):
            if w.straight:
                a, b = w.ext(lo[i], 0), w.ext(hi[i], 1)
                q = self.envelope(S, a + np.linspace(0, 1, nu)[:, None] * (b - a), np.repeat(w.n[:1], nu, 0))
            else:
                q = self.envelope(S, w.c, w.n)             # a jump where <n, k> = 0 is a straight tangent stretch
            out.append(q)
        for i in range(m):
            if self.kind[i] != "convex":
                j = (i + 1) % m
                out[i][-1] = out[j][0] = (out[i][-1] + out[j][0]) / 2
        for i, q in enumerate(out):
            a = self.chamfer * (self.kind[i - 1] == "convex")
            b = self.chamfer * (self.kind[i] == "convex")
            s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
            t = a + (s[-1] - a - b) * np.linspace(0, 1, nu)
            out[i] = np.column_stack([np.interp(t, s, q[:, 0]), np.interp(t, s, q[:, 1])])
        return out

    def build(self, S0, S1, step, nu=17, tick=None):
        """(face grids [u x S x 3], volume). The walls first, then the strips of the convex corners."""
        S = np.linspace(S0, S1, max(8, min(MAX_STATIONS, int(math.ceil((S1 - S0) / step)) + 1)))
        rows, fr, dV = [], [], []
        for s in S:
            if tick:
                tick(s)
            r = self.ring(s, nu)
            rows.append(r)
            fr.append(self.p.frame(s))
            Q = np.vstack([_Interp(nu).dense @ q for q in r])      # on the curves, not on their chords
            R = np.roll(Q, -1, axis=0)
            w = Q[:, 0] * R[:, 1] - Q[:, 1] * R[:, 0]
            A = w.sum() / 2
            c = ((Q + R) * w[:, None]).sum(0) / (6 * A)
            k = self.p.k(s) if 0 <= s <= self.p.L else np.zeros(2)
            dV.append(A * (1 - k @ c))                     # Pappus: the planes turn about the centre of curvature
        G = [np.transpose([p + r[i] @ F[:, 1:].T for (p, F), r in zip(fr, rows)], (1, 0, 2)) for i in range(len(self.w))]
        m = len(G)
        T = [np.array([G[i][-1] + (G[(i + 1) % m][0] - G[i][-1]) * x for x in (0.0, 1 / 3, 2 / 3, 1.0)])
             for i in range(m) if self.kind[i] == "convex"]
        dV = np.array(dV)
        return G + T, float(((dV[1:] + dV[:-1]) / 2 * np.diff(S)).sum())


def _inside(P, X):
    """Even-odd test: which points X (n, 2) lie in the polygon P (m, 2)."""
    a, b = P, np.roll(P, -1, axis=0)
    x, y = X[:, :1], X[:, 1:]
    c = (a[:, 1] > y) != (b[:, 1] > y)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = a[:, 0] + (y - a[:, 1]) * (b[:, 0] - a[:, 0]) / (b[:, 1] - a[:, 1])
    return (c & (x < t)).sum(1) % 2 == 1


def _ring_walls(wire, p0, F, curve_pts=65):
    """Profile walls (counter-clockwise) of a closed section wire, in (y, z) of the path start."""
    ch = []
    for e in wire.Edges:
        line = type(e.Curve).__name__ == "Line"
        q = e.discretize(Number=2 if line else 2 * curve_pts - 1)
        c = (np.array([tuple(v) for v in q]) - p0) @ F[:, 1:]
        ch += [c[:curve_pts], c[curve_pts - 1:]] if not line and np.linalg.norm(c[0] - c[-1]) < 1e-6 else [c]
    out = [ch.pop(0)]
    if ch and min(np.linalg.norm(out[0][-1] - q[i]) for q in ch for i in (0, -1)) > 1e-4:
        out[0] = out[0][::-1]
    while ch:
        d = [min(np.linalg.norm(q[0] - out[-1][-1]), np.linalg.norm(q[-1] - out[-1][-1])) for q in ch]
        i = int(np.argmin(d))
        if d[i] > 1e-4:
            raise Unsupported(E_TOOL)
        q = ch.pop(i)
        out.append(q if np.linalg.norm(q[0] - out[-1][-1]) <= np.linalg.norm(q[-1] - out[-1][-1]) else q[::-1])
    P = np.vstack([c[:-1] for c in out])
    R = np.roll(P, -1, axis=0)
    if (P[:, 0] * R[:, 1] - P[:, 1] * R[:, 0]).sum() < 0:
        out = [c[::-1] for c in out[::-1]]
    return [Wall(c) for c in out]


def prism_parts(tool, path):
    """The steps of a tool that points along the path start: [Prism], back to front."""
    from FreeCAD import Vector as V
    p0, F = path.frame(0.0)
    x = V(*map(float, F[:, 0]))
    o = float(p0 @ F[:, 0])
    h = sorted(v.Point * x - o for v in tool.Vertexes)
    lv = [[h[0]]]
    for q in h[1:]:                                        # vertices of one end face, up to a slight tilt
        if q - lv[-1][-1] < 2 * ALIGN_TOL:
            lv[-1].append(q)
        else:
            lv.append([q])
    lv = [float(np.mean(q)) for q in lv]
    if len(lv) < 2:
        raise Unsupported(E_TOOL)
    parts = []
    for a, b in zip(lv[:-1], lv[1:]):
        secs = []
        for f in (0.08, 0.5, 0.92):
            ws = tool.slice(x, o + a + (b - a) * f)
            if len(ws) != 1 or not ws[0].isClosed():
                raise Unsupported(E_TOOL)
            secs.append(ws[0])
        w = [_ring_walls(q, p0, F) for q in secs]
        if len({len(q) for q in w}) != 1:
            raise Unsupported(E_TOOL)
        P = [np.vstack([u.c for u in q]) for q in w]
        for q in (P[0], P[2]):                             # the same profile front and back
            if len(q) != len(P[1]) or max(np.linalg.norm(q[:, None] - P[1][None], axis=2).min(1).max(),
                                          np.linalg.norm(P[1][:, None] - q[None], axis=2).min(1).max()) > ALIGN_TOL:
                raise Unsupported(E_TOOL)
        parts.append(Prism(path, w[1], a, b))
    vol = sum(_area(q.outline()) * (q.xb - q.xa) for q in parts)
    if abs(vol / tool.Volume - 1) > 0.02:
        raise Unsupported(E_TOOL)
    return parts


def _area(P):
    R = np.roll(P, -1, axis=0)
    return abs((P[:, 0] * R[:, 1] - P[:, 1] * R[:, 0]).sum()) / 2


def sweep_prism(path, parts, step, tick=None):
    """(face grids, end faces as lists of edge rows, volume). The widest step carries the sweep; the narrower ones
    behind and in front of it show only where they stick out of its first and last copy."""
    d = max(range(len(parts)), key=lambda i: _area(parts[i].outline()))
    L = path.L
    spans = [(i, parts[i].xa, parts[i + 1].xa) for i in range(d)] + [(d, parts[d].xa, L + parts[d].xb)] \
        + [(i, L + parts[i - 1].xb, L + parts[i].xb) for i in range(d + 1, len(parts))]
    if len(parts) > 1:                                     # elsewhere they must stay inside the wide one's sweep
        for S in np.linspace(parts[d].xa + 1e-3, L + parts[d].xb - 1e-3, 60):
            R = None
            for i, q in enumerate(parts):
                if i == d or not q.xa <= S <= L + q.xb:
                    continue
                R = np.vstack(parts[d].ring(S, 9)) if R is None else R
                if not _inside(R, np.vstack(q.ring(S, 9))).all():
                    raise Unsupported(E_TOOL)
    grids, rings, vol = [], [], 0.0
    for i, a, b in spans:
        r = parts[i].build(a, b, step, tick=tick)
        if len(r) == 4:                                    # RolledPrism: cut across the path, with its own end rows
            g, r0, r1, v = r
        else:
            g, v = r
            r0, r1 = [q[:, 0] for q in g], [q[:, -1] for q in g]
        grids += g
        vol += v
        rings.append((r0, r1))
    flats = [rings[0][0], rings[-1][1]] + [a[1] + b[0] for a, b in zip(rings[:-1], rings[1:])]
    return grids, flats, vol


# ------------------------------------------------------------------ turned solid
class Turned:
    """Profile [(h, r)] along the unit axis a from c, in the frame of the path start."""

    def __init__(self, profile, a, c):
        self.pr, self.a, self.c = np.asarray(profile, float), np.asarray(a, float), np.asarray(c, float)
        x = np.array([1.0, 0, 0])
        e = x - (x @ self.a) * self.a
        self.e1 = e / np.linalg.norm(e)
        self.e2 = np.cross(self.a, self.e1)

    def point(self, h, r, th):
        return self.c + np.multiply.outer(h, self.a) + np.multiply.outer(r * np.cos(th), self.e1) \
            + np.multiply.outer(r * np.sin(th), self.e2)

    def outline(self):
        t = np.linspace(0, 2 * math.pi, 48, endpoint=False)
        return np.vstack([self.point(np.full(48, h), np.full(48, r), t) for h, r in self.pr])


def turned_tool(tool, path):
    """Turned, or None when the solid is not made of cylinders and cones on one axis with two flat ends."""
    ax, pos, rings = None, None, []
    for f in tool.Faces:
        n = type(f.Surface).__name__
        if n not in ("Plane", "Cylinder", "Cone"):
            return None
        if n != "Plane" and ax is None:
            ax = np.array(tuple(f.Surface.Axis))
            pos = np.array(tuple(f.Surface.Center))
    if ax is None:
        return None
    ax = ax / np.linalg.norm(ax)
    for f in tool.Faces:
        a = np.array(tuple(f.Surface.Axis))
        if np.linalg.norm(np.cross(a / np.linalg.norm(a), ax)) > 1e-6:
            return None
        if type(f.Surface).__name__ != "Plane" and \
                np.linalg.norm(np.cross(np.array(tuple(f.Surface.Center)) - pos, ax)) > 1e-5:
            return None
    for v in tool.Vertexes:
        q = np.array(tuple(v.Point)) - pos
        rings.append((float(q @ ax), float(np.linalg.norm(np.cross(q, ax)))))
    pr = []
    for h, r in sorted(rings):
        if pr and abs(h - pr[-1][0]) < 1e-6:
            if abs(r - pr[-1][1]) > 1e-6:
                return None                                # a flat shoulder: not covered
            continue
        pr.append((h, r))
    if len(pr) < 2 or min(r for _, r in pr) < 1e-3:
        return None
    vol = sum(math.pi / 3 * (h1 - h0) * (r0 * r0 + r0 * r1 + r1 * r1) for (h0, r0), (h1, r1) in zip(pr[:-1], pr[1:]))
    if abs(vol / tool.Volume - 1) > 1e-4:
        return None                                        # not full circles, or a bore
    p0, F = path.frame(0.0)
    if abs(ax @ F[:, 0]) > 0.5:
        return None                                        # points along the path: a prism, if anything
    h0 = pr[0][0]
    return Turned([(h - h0, r) for h, r in pr], F.T @ ax, F.T @ (pos + h0 * ax - p0))


class TurnedSweep:
    def __init__(self, path, tool, step, nh=4, na=17, tick=None):
        self.p, self.t, self.nh, self.na, self.tick = path, tool, nh, na, tick
        R = max(tool.pr[0][1], tool.pr[-1][1])
        n = max(12, int(math.ceil(path.L / min(4 * step, R / 2))) + 1)
        self.S = np.linspace(0, path.L, min(n, MAX_STATIONS))
        self.grids, self.flats, self._c = [], [], {}

    def _v(self, s, X):
        k = self.p.k(s)
        return np.array([1.0, 0, 0]) + np.cross(np.array([0.0, -k[1], k[0]]), X)

    def contact(self, s):
        """Per profile segment heights, radii, phi, beta: contact at phi +- beta. Rings between two segments get one value
        (the envelope feels a shifted contact point in second order only)."""
        key = round(float(s), 9)
        if key in self._c:
            return self._c[key]
        T, out = self.t, []
        for (h0, r0), (h1, r1) in zip(T.pr[:-1], T.pr[1:]):
            d = (r1 - r0) / (h1 - h0)
            h = np.linspace(h0, h1, self.nh)
            r = r0 + d * (h - h0)
            v = np.array([self._v(s, T.c + (x + y * d) * T.a) for x, y in zip(h, r)])
            a, b = v @ T.e1, v @ T.e2
            q = d * (v @ T.a) / np.hypot(a, b)
            if np.abs(q).max() >= 0.98:
                raise Unsupported(E_TOOL)
            out.append([h, r, np.arctan2(b, a), np.arccos(q)])
        for A, B in zip(out[:-1], out[1:]):
            for i in (2, 3):
                A[i][-1] = B[i][0] = (A[i][-1] + B[i][0]) / 2
        self._c[key] = out
        return out

    def disc_g(self, s, top, rim=False):
        """<n, v> at the centre of an end disc, or its range over the rim."""
        T = self.t
        h, r = T.pr[-1 if top else 0]
        sg = 1 if top else -1
        if not rim:
            return sg * float(T.a @ self._v(s, T.c + h * T.a))
        g = [sg * float(T.a @ self._v(s, X)) for X in T.point(np.full(16, h), np.full(16, r), np.linspace(0, 6.0, 16))]
        return min(g), max(g)

    def put(self, s, X):
        p, F = self.p.frame(s)
        return p + X @ F.T

    def side(self, s, k, left):
        h, r, ph, be = self.contact(s)[k]
        return self.put(s, self.t.point(h, r, ph + (be if left else -be)))

    def rim(self, s, top, front):
        h, r, ph, be = (q[-1 if top else 0] for q in self.contact(s)[-1 if top else 0])
        th = ph - be + (2 * be if front else 2 * be - 2 * math.pi) * np.linspace(0, 1, self.na)
        return self.put(s, self.t.point(np.full(self.na, h), np.full(self.na, r), th))

    def _half(self, t, x, top, front):
        """Point x (0..1, right to left) of a half rim at t, and its lead over the chord between the two contacts."""
        h, r, ph, be = (q[-1 if top else 0] for q in self.contact(t)[-1 if top else 0])
        th = (2 * be if front else 2 * be - 2 * math.pi) * x - be
        return self.t.point(np.array([h]), np.array([r]), np.array([ph + th]))[0], r * (math.cos(th) - math.cos(be))

    def _carried(self, S, x, top, front, b):
        """The half rim's point straight across the path at S: taken earlier or later by its lead."""
        t = S
        for _ in range(4):
            t = min(max(S - b * self._half(t, x, top, front)[1], 0.0), self.p.L)
        return self.put(t, self._half(t, x, top, front)[0]), t

    def disc_wall(self, top, ev):
        """All that one end disc sweeps, as ONE surface. Its carrier changes (rear half of the rim <-> front half) where
        the path bends the other way; there the whole disc touches the envelope, tangent to both sides, so no edge
        belongs there. Rows run straight across the path and every point takes the carrier valid at its station."""
        L, R = self.p.L, self.t.pr[-1 if top else 0][1]
        ramp = min(2.0 * R, L / 3)

        def sm(y):
            y = min(max(y, 0.0), 1.0)
            return y * y * (3 - 2 * y)
        ends = [0.0] + ev + [L]
        front = [self.disc_g((a + b) / 2, top) < 0 for a, b in zip(ends[:-1], ends[1:])]
        rows = []
        for S in self.S:
            if self.tick:
                self.tick(S)
            b = min(sm(S / ramp), sm((L - S) / ramp))      # at the two ends the row is the half rim itself
            k = next((i for i, q in enumerate(ev) if abs(S - q) <= R * 1.001), None)
            row = []
            for x in np.linspace(0, 1, self.na):
                if k is None:
                    row.append(self._carried(S, x, top, front[sum(S > q for q in ev)], b)[0])
                    continue
                q = ev[k]
                A, ta = self._carried(S, x, top, front[k], 1.0)
                B, tb = self._carried(S, x, top, front[k + 1], 1.0)
                if front[k]:                               # front -> rear: both pass almost the same place, blend
                    lead = max(self._half(q, x, top, True)[1], 1e-9)
                    w = sm((S - q + lead) / (2 * lead))
                    row.append((1 - w) * A + w * B)
                elif ta <= q:
                    row.append(A)
                elif tb >= q:
                    row.append(B)
                else:                                      # rear -> front: between them the disc itself, at rest
                    ph = self.contact(q)[-1 if top else 0][2][-1 if top else 0]
                    X, lead = self._half(q, x, top, True)
                    row.append(self.put(q, X + (S - q - lead) * (math.cos(ph) * self.t.e1 + math.sin(ph) * self.t.e2)))
            rows.append(row)
        self.grids.append(np.transpose(np.array(rows), (1, 0, 2)))

    def cap(self, s, front):
        for h, r, ph, be in self.contact(s):
            th = (ph - be)[:, None] + np.outer(2 * be if front else 2 * be - 2 * math.pi, np.linspace(0, 1, self.na))
            self.grids.append(np.array([self.put(s, self.t.point(np.full(self.na, x), np.full(self.na, y), t))
                                        for x, y, t in zip(h, r, th)]))

    def events(self):
        """Stations where the end discs change their carrier; None: they sweep flat."""
        S = np.linspace(0, self.p.L, 401)
        G = np.array([self.disc_g(s, True) for s in S])
        rim = np.array([self.disc_g(s, top, rim=True) for s in S[::10] for top in (True, False)])
        if np.abs(rim).max() < FLAT:                       # the rim, not the centre: that one is 0 over the path point
            return None
        if np.minimum(-rim[:, 0], rim[:, 1]).max() > 0.05 * np.abs(rim).max():
            raise Unsupported(E_BEHIND)                    # both halves at once: the path point is over the disc
        ev = []
        for i in np.nonzero(G[:-1] * G[1:] < 0)[0]:
            a, b, ga = S[i], S[i + 1], G[i]
            for _ in range(40):
                c = (a + b) / 2
                g = self.disc_g(c, True)
                a, b, ga = (c, b, g) if g * ga > 0 else (a, c, ga)
            ev.append((a + b) / 2)
        R = max(self.t.pr[0][1], self.t.pr[-1][1])
        m = min(2.0 * R, self.p.L / 3) + R
        if any(q < m or q > self.p.L - m for q in ev) or any(b - a < 2.1 * R for a, b in zip(ev[:-1], ev[1:])):
            raise Unsupported(E_ENDS)
        return ev

    def build(self):
        L, ev = self.p.L, self.events()
        for k in range(len(self.t.pr) - 1):
            for left in (True, False):
                self.grids.append(np.transpose([self.side(s, k, left) for s in self.S], (1, 0, 2)))
        if ev is not None:
            for top in (True, False):
                self.disc_wall(top, ev)
        self.cap(0.0, False)
        self.cap(L, True)
        for top in (True, False):
            if ev is None:
                e = -1 if top else 0
                tr = [np.array([self.side(s, e, q)[e] for s in self.S]) for q in (True, False)]
                self.flats.append([self.rim(0.0, top, False), self.rim(L, top, True)] + tr)
                continue
            for s, want in ((0.0, -1), (L, 1)):
                if self.disc_g(s, top) * want > 0:
                    self.flats.append([self.rim(s, top, False), self.rim(s, top, True)])
        return self.grids, self.flats


# ------------------------------------------------------------------ spline faces
class _Interp:
    """Cubic interpolation on uniform parameters. All grids of a kind use the same one, so the common edge of two faces is
    the same curve in both, also in its parameter: OCC sews nothing less."""
    cache = {}

    def __new__(cls, n):
        if n not in cls.cache:
            o = object.__new__(cls)
            p = 3
            t = np.linspace(0, 1, n)
            kn = np.r_[[0.0] * (p + 1), [np.mean(t[j + 1:j + p + 1]) for j in range(n - p - 1)], [1.0] * (p + 1)]
            o.inv = np.linalg.inv(cls._basis(kn, n, t))
            o.dense = cls._basis(kn, n, np.linspace(0, 1, 4 * n)) @ o.inv
            k, m = np.unique(kn, return_counts=True)
            o.knots, o.mults = k.tolist(), m.tolist()
            if len(cls.cache) > 40:
                cls.cache.clear()
            cls.cache[n] = o
        return cls.cache[n]

    @staticmethod
    def _basis(kn, n, xs):
        p = 3
        M = np.zeros((len(xs), n))
        for i, x in enumerate(xs):
            j = min(max(int(np.searchsorted(kn, x, side="right")) - 1, p), n - 1)
            N = np.zeros(p + 1)                            # de Boor: the p + 1 basis functions alive at x
            N[0] = 1.0
            for d in range(1, p + 1):
                sv = 0.0
                for r in range(d):
                    a, b = kn[j + r + 1], kn[j + 1 - d + r]
                    q = N[r] / (a - b)
                    N[r] = sv + (a - x) * q
                    sv = (x - b) * q
                N[d] = sv
            M[i, j - p:j + 1] = N
        return M

    def poles(self, D):
        return np.tensordot(self.inv, D, 1)


def make_solid(grids, flats, tol=1e-3):
    """Spline faces through the grids, plane faces from the edge rows, sewn to one solid (or None)."""
    import Part
    from FreeCAD import Vector as V
    faces = []
    for G in grids:
        U, W = _Interp(G.shape[0]), _Interp(G.shape[1])
        P = np.transpose(W.poles(np.transpose(U.poles(G), (1, 0, 2))), (1, 0, 2))
        s = Part.BSplineSurface()
        s.buildFromPolesMultsKnots([[V(*map(float, c)) for c in r] for r in P], U.mults, W.mults, U.knots, W.knots,
                                   False, False, 3, 3)
        faces.append(s.toShape())
    for rows in flats:
        es = []
        for c in rows:
            U = _Interp(len(c))
            b = Part.BSplineCurve()
            b.buildFromPolesMultsKnots([V(*map(float, x)) for x in U.poles(c)], U.mults, U.knots, False, 3)
            es.append(b.toShape())
        faces += Part.makeFace([Part.Wire(g) for g in Part.sortEdges(es, 1e-5)], "Part::FaceMakerBullseye").Faces
    c = Part.makeCompound(faces)
    c.sewShape(tol)
    if len(c.Shells) != 1 or not c.Shells[0].isClosed():
        return None
    s = Part.Solid(c.Shells[0])
    if s.Volume < 0:
        s.reverse()
    return s if s.isValid() else None


# ------------------------------------------------------------------ entry points
def _edge_sweep(tool, path, why):
    """The tool as one whose contact edges stay the same (bodysweep_edges3d), or Unsupported with the text why."""
    from .bodysweep_edges3d import EdgeSweep
    try:
        return EdgeSweep(path, tool)
    except Unsupported as e:
        raise Unsupported(str(e) if str(e) == E_TIGHT else why) from None


def recognise(tool, edges, orient="path", twist_deg=0.0):
    """(path, Turned or [Prism]); raises Unsupported. With a twist or World Z the path may be a RolledPath."""
    c = tool.CenterOfMass
    from . import bodysweep_closed3d as c3
    from .bodysweep_ball import BallSweep, radius
    if radius(tool) is not None:
        b = BallSweep(edges, tool, orient, twist_deg)
        return b.path or b, b
    if c3.is_closed(edges):
        path = c3.ClosedPath(edges, np.array([c.x, c.y, c.z]), orient, twist_deg)
        t = turned_tool(tool, path)
        if t is None:
            raise Unsupported(c3.E_RING)
        X = t.outline()
        path.check_room(X[:, 1:], float(np.ptp(X[:, 0])))
        c3.RingSweep(path, t, max(tool.BoundBox.DiagonalLength / 8.0, path.L / 300.0)).events()
        return path, t
    if orient != "path" or abs(twist_deg) > 1e-9:
        from . import bodysweep_roll3d as r3
        path = r3.RolledPath(edges, np.array([c.x, c.y, c.z]), orient, twist_deg)
        if path.turns > 1e-5:                              # (a planar path that is level or upright has no roll in World Z)
            t = turned_tool(tool, path)
            if t is None:
                from .bodysweep_rollprism import RolledPrism
                try:
                    parts = [RolledPrism(q) for q in prism_parts(tool, path)]
                except Unsupported:
                    return path, _edge_sweep(tool, path, E_ROLL)
                path.check_room(np.vstack([q.outline() for q in parts]), parts[-1].xb - parts[0].xa)
                return path, parts
            X = t.outline()
            path.check_room(X[:, 1:], float(np.ptp(X[:, 0])))
            size = max(tool.BoundBox.DiagonalLength, 1e-3)
            path.ready = r3.RolledSweep(path, t, max(size / 8.0, path.L / 300.0))      # sweep() goes on with it
            path.ready.events()
            return path, t
    from .bodysweep_centred import centred_sweep
    from .bodysweep_level import level_sweep
    try:
        path = Path(edges, np.array([c.x, c.y, c.z]))
    except Unsupported:                                    # corners: a tool standing square on a flat path follows them
        w = level_sweep(edges, tool)
        if w is None:
            P = np.vstack([[tuple(q) for q in e.discretize(20)] for e in edges])
            if np.linalg.svd(P - P.mean(0), compute_uv=False)[2] < 1e-5 * np.ptp(P, axis=0).max():
                raise Unsupported(E_CORNER) from None
            raise
        return w, w
    t = turned_tool(tool, path)
    if t is not None:
        X = t.outline()
        try:
            path.check_room(X[:, 1:], float(np.ptp(X[:, 0])))
            TurnedSweep(path, t, 2.5).events()
        except Unsupported:                                # a tight bend, or the path runs through the tool
            c = level_sweep(edges, tool) or centred_sweep(path, tool)
            if c is None:
                raise
            return path, c
        return path, t
    c = level_sweep(edges, tool) or centred_sweep(path, tool)      # also with rounded edges
    if c is not None:
        return path, c
    try:
        parts = prism_parts(tool, path)
    except Unsupported as e:
        return path, _edge_sweep(tool, path, str(e))
    path.check_room(np.vstack([q.outline() for q in parts]), parts[-1].xb - parts[0].xa)
    return path, parts


def fits(tool, edges, orient="path", twist_deg=0.0):
    try:
        recognise(tool, edges, orient, twist_deg)
        return True
    except Exception:
        return False


def _rolled(path, t, step, tick):
    """Twist / World Z: OCC's strict check sometimes minds how finely the faces are sampled; then the next number is taken."""
    from .bodysweep_roll3d import RolledSweep
    first = None
    for na in (25, 33, 17):
        try:
            w = path.ready if first is None and na == 25 else RolledSweep(path, t, step, na=na, tick=tick)
            w.tick = tick
            s = make_solid(*w.build())
            _rolled.left_out = max(d.left_out for d in w.d)
            if s is None:
                continue
            first = first or s
            for f in s.Faces:                              # (face by face: the check of the whole solid takes seconds)
                f.check(True)
            return s
        except (Unsupported, Cancelled):
            raise
        except Exception:                                  # (check raises ValueError, a refused face OCCError)
            continue
    return first


_rolled.left_out = 0.0


def sweep(tool, edges, cancel=None, progress=None, orient="path", twist_deg=0.0):
    """Swept solid, or an (untranslated) error text; "cancelled"."""
    from .i18n import translate
    sweep.notes = None

    def tick(s):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        if progress:
            progress(translate("PimpMyFreeCAD", "Analytic sweep: envelope at %d of %d mm...") % (max(s, 0), path.L))
    try:
        path, t = recognise(tool, edges, orient, twist_deg)
        size = max(tool.BoundBox.DiagonalLength, 1e-3)
        step = max(size / 8.0, path.L / 300.0)
        vol = None
        if hasattr(t, "solid"):                            # a ball
            s, vol = t.solid(tick)
            grids = None
        elif isinstance(t, Turned):
            if getattr(path, "closed", False):
                from .bodysweep_closed3d import sweep_ring
                s = sweep_ring(path, t, step, tick)
                grids = None
            elif getattr(path, "turns", 0.0) > 1e-5:
                s = _rolled(path, t, step, tick)
                grids = None
            else:
                grids, flats = TurnedSweep(path, t, step, tick=tick).build()
        elif not isinstance(t, list):
            grids, flats, vol = t.build(step, tick=tick)
            vol = None if vol is None else vol + tool.Volume
        else:
            wide = max(CHAMFER, 6e-4 * size)               # enough for OCC's strict check on a large tool too
            rolled = getattr(path, "turns", 0.0) > 1e-5
            for ch in (wide, 2 * wide, 4 * wide):
                for q in t:
                    q.chamfer = ch
                grids, flats, vol = sweep_prism(path, t, step, tick=tick)
                if not rolled:
                    break
                try:
                    s = make_solid(grids, flats)
                    for f in s.Faces:
                        f.check(True)
                    grids = None
                    break
                except Exception:                          # a corner strip that OCC minds: a little wider
                    continue
        if progress:
            progress(translate("PimpMyFreeCAD", "Analytic sweep: building the solid..."))
        try:
            s = make_solid(grids, flats) if grids is not None else s
        except Exception:                                  # OCC refused a face
            s = None
    except Cancelled:
        return "cancelled"
    except Unsupported as e:
        return str(e)
    if s is None or s.Volume <= tool.Volume or (vol is not None and abs(s.Volume / vol - 1) > 0.005):
        return E_CLOSED
    sweep.notes = translate("PimpMyFreeCAD", "Analytic (3D): %d faces") % len(s.Faces)
    if getattr(path, "closed", False):
        sweep.notes += translate("PimpMyFreeCAD", ", closed path: a ring without caps")
    elif isinstance(t, Turned) and getattr(path, "turns", 0.0) > 1e-5 and _rolled.left_out > 0.005:
        sweep.notes += translate("PimpMyFreeCAD", ", a bump of %.3f mm at an end left out") % _rolled.left_out
    return s


sweep.notes = None
