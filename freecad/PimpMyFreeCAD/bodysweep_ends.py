# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Body Sweep: the two ends of a sweep, shared by the Exact and the Ray-traced methods.
# Copyright (c) 2026 Sedat Kuran - MIT License
"""Ends without any boolean.

Both methods used to build the tube between the path's ends and then fuse a half tool onto each end. The seam of
that fuse stayed visible (a straight line across a round end, slivers beside it), and the fuse itself was the slowest
and least reliable step. Here the sides start on the tool itself:

  cap    the faces of the tool that look away from the sweep, taken as they are;
  loop   their outer edge: the first (last) row of the side surfaces;
  rows   between the loop and the first full section every column runs along the tool's own contact points: a surface
         point P was made by the pose s and the tool point l that touch it, so the rows in between are placed by
         sliding (s, l) from the loop to the section, then put exactly on the envelope by casting a ray against the
         tool's poses (convex tools).

No package imports: the ray-traced worker loads this file by its path."""
import math

import numpy as np

import FreeCAD as App
import Part


def _v(p):
    return App.Vector(float(p[0]), float(p[1]), float(p[2]))


def _a(p):
    return np.array([p.x, p.y, p.z])


class EndError(RuntimeError):
    pass


# ------------------------------------------------------------------ motion and tool
class Poses:
    """Tool frame at any path length: X = p(s) + F(s) l, columns of F = (tangent, side, up)."""

    def __init__(self, s, P, F):
        from scipy.interpolate import CubicSpline
        s = np.asarray(s, float)
        keep = np.r_[True, np.diff(s) > 1e-9]
        self.lo, self.hi = float(s[0]), float(s[-1])
        self._p, self._f = CubicSpline(s[keep], np.asarray(P)[keep]), CubicSpline(s[keep], np.asarray(F)[keep])

    def __call__(self, s):
        s = np.clip(s, self.lo, self.hi)
        F = self._f(s)
        x = F[..., 0] / np.linalg.norm(F[..., 0], axis=-1, keepdims=True)
        z = F[..., 2] - x * np.sum(F[..., 2] * x, axis=-1, keepdims=True)
        z /= np.linalg.norm(z, axis=-1, keepdims=True)
        return self._p(s), np.stack([x, np.cross(z, x), z], axis=-1)

    def place(self, s, X):
        p, F = self(np.asarray(s, float))
        return p + np.einsum("...ij,...j->...i", F, X)

    def matrix(self, s):
        p, F = self(float(s))
        return App.Matrix(F[0, 0], F[0, 1], F[0, 2], p[0], F[1, 0], F[1, 1], F[1, 2], p[1],
                          F[2, 0], F[2, 1], F[2, 2], p[2], 0, 0, 0, 1)


class Hull:
    """A convex tool as half spaces n.x <= d, in the frame of the path's start: one per flat face, and tangent planes
    spread over the round ones (FreeCAD's triangles were ten times as many as the accuracy needs)."""

    def __init__(self, shape):
        b = shape.BoundBox
        self.size = float(math.sqrt(b.XLength ** 2 + b.YLength ** 2 + b.ZLength ** 2))
        tol = self.size / 6000.0
        V = np.array([_a(p) for p in shape.tessellate(self.size / 300.0)[0]])
        self.x = (float(V[:, 0].min()), float(V[:, 0].max()))
        n, d = [], []
        for f in shape.Faces:
            u0, u1, v0, v1 = f.ParameterRange
            kind = f.Surface.TypeId
            if kind == "Part::GeomPlane":
                n.append(_a(f.normalAt(u0, v0)))
                d.append(n[-1] @ _a(f.Vertexes[0].Point))
                continue
            sg = -1.0 if f.Orientation == "Reversed" else 1.0
            one = kind in ("Part::GeomCylinder", "Part::GeomCone")

            def tangent(u, v):
                q = _a(f.Surface.normal(u, v))
                q = sg * q / np.linalg.norm(q)
                return q, float(q @ _a(f.Surface.value(u, v)))

            def count(line):
                """Planes along a parameter line: the angle between neighbours follows from the radius there."""
                N, P = [], []
                for u, v in line:
                    try:
                        N.append(tangent(u, v)[0])
                        P.append(_a(f.Surface.value(u, v)))
                    except Exception:               # a pole
                        continue
                ang = sum(math.acos(min(1.0, max(-1.0, float(x @ y)))) for x, y in zip(N, N[1:]))
                ln = sum(float(np.linalg.norm(x - y)) for x, y in zip(P, P[1:]))
                return max(2, int(math.ceil(ang / math.sqrt(8 * tol / max(ln / max(ang, 1e-6), 1e-6)))) + 1) if ang > 1e-4 else 1
            fr = np.linspace(0, 1, 25)
            nu = max(count([(u0 + x * (u1 - u0), v0 + y * (v1 - v0)) for x in fr]) for y in ((0.5,) if one else (0.2, 0.5, 0.8)))
            nv = 1 if one else max(count([(u0 + y * (u1 - u0), v0 + x * (v1 - v0)) for x in fr]) for y in (0.2, 0.5, 0.8))
            if nu * nv > 1200:
                k = math.sqrt(1200.0 / (nu * nv))
                nu, nv = max(2, int(nu * k)), max(2, int(nv * k))
            for u in (np.linspace(u0, u1, nu) if nu > 1 else [0.5 * (u0 + u1)]):
                for v in (np.linspace(v0, v1, nv) if nv > 1 else [0.5 * (v0 + v1)]):
                    try:
                        x, y = tangent(float(u), float(v))
                    except Exception:
                        continue
                    n.append(x)
                    d.append(y - 0.5 * tol)
        n, d = np.array(n), np.array(d)
        i = np.unique(np.round(np.c_[n, d / self.size], 7), axis=0, return_index=True)[1]
        i = i[(V @ n[i].T).max(0) < d[i] + 4 * tol]     # a tangent plane outside the trimmed face may cut the tool
        self.n, self.d = n[i], d[i]

    def _chunks(self, n, m):
        k = max(1, int(6e6 // max(1, m * len(self.d))))
        return (slice(i, i + k) for i in range(0, n, k))

    def cast(self, poses, Q, D, near, step, fwd):
        """Where the rays Q + t D leave the union of the poses. near: pose guess per ray. Returns (t, pose); nan
        where no pose is hit."""
        n = len(Q)
        T, S = np.full(n, np.nan), np.array(near, float)
        width = 0.75 * self.size
        off = np.linspace(-width, width, 2 * int(math.ceil(width / step)) + 1)
        for _ in range(5):
            for c in self._chunks(n, len(off)):
                s = np.clip(S[c, None] + off, poses.lo, poses.hi)
                p, F = poses(s)
                q = np.einsum("abji,abj->abi", F, Q[c, None] - p)
                d = np.einsum("abji,aj->abi", F, D[c])
                num, den = self.d - q @ self.n.T, d @ self.n.T
                with np.errstate(divide="ignore", invalid="ignore"):
                    r = num / den
                out = np.where(den > 1e-12, r, np.inf).min(-1)
                inn = np.where(den < -1e-12, r, -np.inf).max(-1)
                ok = (inn <= out) & (np.where(np.abs(den) <= 1e-12, num, 1.0).min(-1) >= -1e-9) & (out > 0) & (inn < fwd)
                out = np.where(ok, out, -np.inf)
                j = out.argmax(1)
                i = np.arange(len(j))
                best = out[i, j]
                T[c] = np.where(np.isfinite(best), best, np.nan)
                S[c] = np.where(np.isfinite(best), s[i, j], S[c])
            off = np.linspace(-1, 1, 9) * (off[1] - off[0])
        return T, S

    def contact(self, poses, X, L0, step):
        """Pose that made each surface point X, and the tool point that touches it. Where a stretch of poses touches
        (straight path) the tool point nearest to L0 is taken."""
        n = len(X)
        S = np.zeros(n)
        width = 1.2 * self.size
        k = 2 * int(math.ceil(width / step)) + 1
        # rough pose: the one whose cross plane goes through X
        g = np.linspace(poses.lo, poses.hi, max(3, int((poses.hi - poses.lo) / step) + 1))
        p, F = poses(g)
        for i in range(n):
            q = np.einsum("aji,aj->ai", F, X[i] - p)
            S[i] = g[np.argmin(np.abs(q[:, 0]) + np.linalg.norm(q, axis=1))]
        off = np.linspace(-width, width, k)
        for _ in range(5):
            for c in self._chunks(n, len(off)):
                s = np.clip(S[c, None] + off, poses.lo, poses.hi)
                p, F = poses(s)
                q = np.einsum("abji,abj->abi", F, X[c, None] - p)
                dep = (self.d - q @ self.n.T).min(-1) - 1e-3 * np.linalg.norm(q - L0[c, None], axis=-1)
                S[c] = s[np.arange(len(dep)), dep.argmax(1)]
            off = np.linspace(-1, 1, 9) * (off[1] - off[0])
        p, F = poses(S)
        return S, np.einsum("aji,aj->ai", F, X - p)


# ------------------------------------------------------------------ caps
class Cap:
    """Cap faces of one end and their loop, in the frame of the path's start (end) pose."""

    def __init__(self, faces, size):
        self.size = size
        sh = Part.Compound(faces)
        if len(faces) > 1:
            sh = sh.copy()
            sh.sewShape(1e-4 * size)
            try:                                    # two halves of one round face meet on its seam: one face
                r = sh.removeSplitter()
                if r.Faces and abs(r.Area - sh.Area) < 1e-6 * sh.Area:
                    sh = r
            except Exception:
                pass
        self.faces = sh.Faces
        cnt = {}
        for f in self.faces:
            for e in f.Edges:
                if e.Degenerated or e.isSeam(f):
                    continue
                for h in cnt.values():
                    if h[0].isSame(e):
                        h[1] += 1
                        break
                else:
                    cnt[len(cnt)] = [e, 1]
        free = [e for e, k in cnt.values() if k == 1]
        chains = Part.sortEdges(free) if free else []
        if len(chains) != 1 or not Part.Wire(chains[0]).isClosed():
            raise EndError("the cap has no single outline")
        w = Part.Wire(chains[0])
        self.length = w.Length
        P, corner = [], []
        for e in w.OrderedEdges:
            n = 2 if e.Curve.TypeId in ("Part::GeomLine", "Part::GeomLineSegment") else max(33, int(e.Length / (2e-3 * size)))
            n = max(n, int(e.Length / (0.02 * size)) + 2)
            q = np.array([_a(p) for p in e.discretize(Number=n)])
            if e.Orientation == "Reversed":
                q = q[::-1]
            if P and np.linalg.norm(q[0] - P[-1][-1]) > np.linalg.norm(q[-1] - P[-1][-1]):
                q = q[::-1]
            if len(P) == 1 and np.linalg.norm(P[0][-1] - q[0]) > 1e-3 * size:
                P[0] = P[0][::-1]
                if np.linalg.norm(q[0] - P[0][-1]) > np.linalg.norm(q[-1] - P[0][-1]):
                    q = q[::-1]
            P.append(q)
        for q in P:
            corner.append(sum(len(x) - 1 for x in P[:len(corner)]))
        X = np.concatenate([q[:-1] for q in P])
        a = X[:, 1] * np.roll(X[:, 2], -1) - np.roll(X[:, 1], -1) * X[:, 2]
        if a.sum() < 0:                             # anticlockwise in (side, up)
            X = np.roll(X[::-1], 1, axis=0)
            corner = sorted((len(X) - c) % len(X) for c in corner)
        self.X = X
        self.t = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(np.r_[X, X[:1]], axis=0), axis=1))]
        self.corners = self.t[corner]

    def at(self, t):
        t = np.asarray(t, float) % self.t[-1]
        Y = np.r_[self.X, self.X[:1]]
        return np.stack([np.interp(t, self.t, Y[:, k]) for k in range(3)], axis=-1)

    def nearest(self, yz):
        """Loop position nearest to a point of the side view."""
        A = self.X[:, 1:]
        B = np.roll(A, -1, axis=0) - A
        f = np.clip(((yz - A) * B).sum(1) / np.maximum((B * B).sum(1), 1e-18), 0, 1)
        i = int(np.argmin(np.linalg.norm(A + f[:, None] * B - yz, axis=1)))
        return self.t[i] + f[i] * (self.t[i + 1] - self.t[i])


def outline_features(c0, c1, size):
    """Corners of the tool's outline seen along the path, from the two caps' loops: rows (x_rear, x_front, y, z),
    anticlockwise; at least three (a round outline gets evenly spread lines)."""
    yz = []
    for c in (c0, c1):
        for q in c.at(c.corners)[:, 1:]:
            if all(np.linalg.norm(q - r) > 0.02 * size for r in yz):
                yz.append(q)
    t = [c0.nearest(q) for q in yz]
    while len(t) < 3:
        a = np.sort(t) if t else np.array([0.0])
        g = np.r_[a[1:], a[0] + c0.t[-1]] - a
        n = float((a[np.argmax(g)] + g.max() * (0.5 if len(t) == 2 else 1 / 3.0)) % c0.t[-1])
        t = list(t) + [n]
        yz.append(c0.at(n)[1:])
    out = []
    for i in np.argsort(t):
        out.append([c0.at(t[i])[0], c1.at(c1.nearest(yz[i]))[0], yz[i][0], yz[i][1]])
    return np.array(out)


# ------------------------------------------------------------------ rows between the cap and the first section
def _ring_normals(yz):
    """Outward directions of a closed anticlockwise polygon: the mean of the two sides that meet in a point."""
    e = np.roll(yz, -1, axis=0) - yz
    ln = np.maximum(np.linalg.norm(e, axis=1, keepdims=True), 1e-12)
    n = np.c_[e[:, 1], -e[:, 0]] / ln
    m = n + np.roll(n, 1, axis=0)
    k = np.linalg.norm(m, axis=1, keepdims=True)
    return np.where(k > 0.2, m / np.maximum(k, 1e-12), n)


def outward(poses, s, X):
    """Ray directions (world) for a row X cut at station s."""
    p, F = poses(s)
    q = (X - p) @ F
    d = _ring_normals(q[:, 1:])
    return d @ F[:, 1:].T


def snap(poses, hull, X, D, near, reach, step):
    """X moved along D onto the envelope; points whose ray finds nothing within reach stay. Also how many stayed."""
    t, s = hull.cast(poses, X - reach * D, D, near, step, 2.0 * reach)
    ok = np.isfinite(t) & (np.abs(t - reach) <= reach)
    return np.where(ok[:, None], X + (np.where(ok, t, reach) - reach)[:, None] * D, X), int((~ok).sum())


def _match(cap, ring_t, bounds, spacing):
    """Loop position of every column. Every corner of the loop gets a column of its own, a strip boundary if one is
    near; between the corners the columns keep the spacing they have on the ring. -> (positions, boundary columns)"""
    total = cap.t[-1]

    def gap(a, b):
        return (a - b + 0.5 * total) % total - 0.5 * total
    used = {}
    for c in cap.corners:
        d = np.abs(gap(ring_t, c))
        near = [j for j in bounds if j not in used and d[j] < 2.5 * spacing]
        j = min(near, key=lambda j: d[j]) if near else next(j for j in np.argsort(d) if j not in used)
        used[int(j)] = float(c)
    cols = sorted(used)
    pos = np.array([used[j] for j in cols])
    step = (np.roll(pos, -1) - pos) % total
    if len(cols) > 1 and abs(step.sum() - total) > 1e-6 * total:
        raise EndError("the corners of the cap and of the first section are in a different order")
    return cols, pos


def end_rows(poses, hull, cap, side, L, s_ring, ring, bounds, chord, feats=None):
    """Rows from the cap's loop to the first section. side 0: start, 1: end; chord: column spacing (world) used to
    spread the columns. -> (rows, loop row first; columns that must be strip boundaries)"""
    N = len(ring)
    s0 = 0.0 if side == 0 else L
    size = cap.size
    p, F = poses(s_ring)
    q = (ring - p) @ F
    # the loop point next to every ring point, seen along the path
    near_t = np.array([cap.nearest(x) for x in q[:, 1:]])
    near = cap.at(near_t)
    step = size / 12.0
    if hull is not None:
        S, l1 = hull.contact(poses, ring, near, step)
    else:
        S = np.clip(s_ring - near[:, 0], 0.0, L)
        pp, FF = poses(S)
        l1 = np.einsum("aji,aj->ai", FF, ring - pp)
    ring_t = np.array([cap.nearest(x) for x in l1[:, 1:]])
    if feats is None:
        cols, pos = _match(cap, ring_t, bounds, cap.length / N)
    else:                                   # the boundary columns are the outline's corners: their place is known
        cols, pos = list(bounds), np.array([cap.nearest(q) for q in feats[:, 2:]])
        d = np.abs((pos[:, None] - cap.corners + 0.5 * cap.t[-1]) % cap.t[-1] - 0.5 * cap.t[-1])
        k = d.argmin(1)
        pos = np.where(d.min(1) < 0.03 * size, cap.corners[k], pos)
    t = np.zeros(N)
    for a in range(len(cols)):
        i, j = cols[a], cols[(a + 1) % len(cols)]
        n = (j - i) % N or N
        idx = (i + np.arange(n)) % N
        w = np.r_[0.0, np.cumsum(chord[idx])]
        span = (pos[(a + 1) % len(cols)] - pos[a]) % cap.t[-1] or cap.t[-1]
        t[idx] = pos[a] + span * w[:-1] / w[-1]
    l0 = cap.at(t)
    X0 = poses.place(np.full(N, s0), l0)
    far = np.linalg.norm(ring - X0, axis=1).max()
    J = int(np.clip(math.ceil(far / (0.08 * size)), 2, 16))
    n2 = _ring_normals(q[:, 1:])
    d = np.c_[np.zeros(N), n2]
    rows, lost = [X0], 0
    for k in range(1, J):
        f = k / J
        s = s0 + f * (S - s0)
        X = poses.place(s, l0 + f * (l1 - l0))
        if hull is not None:
            _, FF = poses(s)
            D = np.einsum("aij,aj->ai", FF, d)
            X, m = snap(poses, hull, X, D, s, 0.08 * size, step)
            lost += m
        rows.append(X)
    return np.array(rows), cols, t, lost


# ------------------------------------------------------------------ solid
def _strip(cols, idx):
    """Face between two boundary columns: the poles of its column curves, interpolated across."""
    from scipy.interpolate import make_interp_spline
    P = np.array([[_a(p) for p in cols[j].getPoles()] for j in idx])
    w = np.linalg.norm(np.diff(P, axis=0), axis=2).mean(1)
    u = np.r_[0.0, np.cumsum(np.maximum(w, 1e-9))]
    u /= u[-1]
    k = min(3, len(idx) - 1)
    sp = make_interp_spline(u, P.reshape(len(idx), -1), k=k)
    C = sp.c.reshape(P.shape)
    C[0], C[-1] = P[0], P[-1]
    kn = [0.0] + [float(x) for x in sp.t[k + 1:-(k + 1)]] + [1.0]
    c = cols[idx[0]]
    f = Part.BSplineSurface()
    f.buildFromPolesMultsKnots([[_v(p) for p in r] for r in C], [k + 1] + [1] * (len(kn) - 2) + [k + 1],
                               c.getMultiplicities(), kn, c.getKnots(), False, False, k, c.Degree)
    return f.toShape(), [f.vIso(v).toShape() for v in (0.0, 1.0)]


def _turned(srf, wire):
    """(surface, outline) to try for a cap face. On a torus or a ball the outline bounds two faces: which one OCC takes
    follows from the outline's direction, and with the surface's seam on the outline it may find none or a crooked one."""
    yield srf, wire
    if srf.TypeId in ("Part::GeomToroid", "Part::GeomSphere", "Part::GeomCylinder", "Part::GeomCone"):
        back = wire.copy()
        back.reverse()
        yield srf, back
        for a in (90.0, 270.0, 180.0):
            q = srf.copy()
            q.rotate(App.Placement(srf.Center, App.Rotation(srf.Axis, a)))
            yield q, wire
            yield q, back


def _on_outline(face, sides, loop, tol):
    """The cap face again, its outline edges replaced by the very curves the sides end on (OCC does not sew a circle
    to a spline lying on it). loop: outline edges of the whole cap."""
    out = []
    for w in face.Wires:
        es = []
        for e in w.Edges:
            if not any(e.isSame(q) for q in loop):
                es.append(e)
                continue
            got = [q for q in sides if all(e.distToShape(Part.Vertex(x))[0] < tol for x in q.discretize(5))]
            if not got or abs(sum(q.Length for q in got) - e.Length) > 0.02 * e.Length:
                raise EndError("a cap edge has no matching side")
            es += got
        q = Part.sortEdges(es, 4 * tol)
        if len(q) != 1:
            raise EndError("open cap outline")
        out.append(Part.Wire(q[0]))
    good = None
    for srf in _turned(face.Surface, out[0]) if len(out) == 1 else [None]:
        try:
            f = Part.Face(srf[0], srf[1]) if srf is not None else Part.Face(out)
            if not f.isValid():
                f.fix(tol, 1e-7, 4 * tol)
            if not f.isValid() or abs(f.Area - face.Area) > 0.01 * face.Area:
                continue
        except Exception:
            continue
        good = good or f
        try:
            f.check(True)
            return f
        except Exception:                           # valid, but the strict check minds it: try the next one
            continue
    if good is not None:
        return good
    raise EndError("cap face not rebuilt")


def _caps(faces, sides, pts, size, log):
    """Cap faces that share their outline with the sides."""
    free = []
    for f in faces:
        for e in f.Edges:
            if not e.Degenerated and not e.isSeam(f) and sum(any(e.isSame(q) for q in g.Edges) for g in faces) == 1:
                free.append(e)
    try:
        return [_on_outline(f, sides, free, 2e-3 * size) if any(any(e.isSame(q) for q in free) for e in f.Edges) else f
                for f in faces]
    except Exception as ex:
        if log:
            log("ends: cap outline kept (%s)" % ex)
    # a ball: its half has a seam and a pole, only the vertices of the sides are added
    tol = 1e-4 * size
    sh = Part.Compound(faces)
    new = [_v(p) for p in pts if min((_v(p) - v.Point).Length for v in sh.Vertexes) > tol]
    return (sh.generalFuse([Part.Vertex(p) for p in new], tol)[0].Faces if new else None) or faces


def solid(brep, rows, s, bounds, caps, size, tols, fit_tol, breaks=(), log=None):
    """Closed solid from the full lattice (rows x columns), its strip boundaries and the two placed cap face lists."""
    N = rows.shape[1]
    env = dict(rings=rows, secs=[dict(s=x) for x in s], breaks=list(breaks))
    cols = brep.column_curves(env, 1, tol=fit_tol, log=log)
    b = sorted(set(bounds))
    side, edges = [], []
    for k, i in enumerate(b):
        n = (b[(k + 1) % len(b)] - i) % N or N
        f, e = _strip(cols, [(i + q) % N for q in range(n + 1)])
        side.append(f)
        edges.append(e)
    ends = []
    for i, r in ((0, rows[0]), (1, rows[-1])):
        ends += _caps(caps[i], [e[i] for e in edges], r[b], size, log)
    for tol in tols:
        c = Part.Compound(side + ends).copy()
        c.sewShape(tol)
        if len(c.Shells) == 1 and c.Shells[0].isClosed() and len(c.Shells[0].Faces) == len(side) + len(ends):
            r = Part.Solid(c.Shells[0])
            if r.Volume < 0:
                r.reverse()
            if r.isValid():
                return r
            if log:
                log("ends: solid not valid at %g" % tol)
        elif log:
            log("ends: shell not closed at %g (%d shells)" % (tol, len(c.Shells)))
    raise EndError("the sides and the caps do not close")


def finish(brep, poses, L, tool, faces, rings, s, bounds, hull, size, fit_tol, breaks=(), log=None, feats=None):
    """Swept solid from the full sections (rings, stations s) of the middle and the cap faces (start, end) in the
    tool's own frame at the path's start."""
    N = rings.shape[1]
    if hull is not None:                    # sections join the poses by straight moves: put every point on the envelope
        X = rings.reshape(-1, 3)
        D = np.concatenate([outward(poses, x, r) for x, r in zip(s, rings)])
        rings = snap(poses, hull, X, D, np.repeat(s, N), 0.02 * size, size / 12.0)[0].reshape(rings.shape)
    chord = np.linalg.norm(np.roll(rings, -1, axis=1) - rings, axis=2)
    a, ca, ta, m0 = end_rows(poses, hull, Cap(faces[0], size), 0, L, s[0], rings[0], bounds, chord[0], feats)
    b, cb, tb, m1 = end_rows(poses, hull, Cap(faces[1], size), 1, L, s[-1], rings[-1], sorted(set(bounds) | set(ca)), chord[-1], feats)
    if log:
        log("ends: %d + %d rows, %d rays without a hit" % (len(a), len(b), m0 + m1))
    rows = np.concatenate([a, rings, b[::-1]])
    e = 1e-3 * size
    sr = np.r_[s[0] - e * np.arange(len(a), 0, -1), s, s[-1] + e * np.arange(1, len(b) + 1)]
    placed = []
    for fs, x in ((faces[0], 0.0), (faces[1], L)):
        M = poses.matrix(x)
        q = Part.Compound(Cap(fs, size).faces).copy()       # together: the faces keep their shared edges
        q.transformShape(M)
        placed.append(q.Faces)
    return solid(brep, rows, sr, sorted(set(bounds) | set(ca) | set(cb)), placed, size,
                 [1e-4 * size, 5e-4 * size, 2e-3 * size], fit_tol, breaks, log)


def _uneven(side, spine, r):
    """Largest error of a pipe's radius, as a share of it: points all over the side against the curve it follows."""
    worst = 0.0
    for f in side.Faces:
        a, b, c, d = f.ParameterRange
        long_u = f.Surface.value(a, c).distanceToPoint(f.Surface.value(b, c)) > f.Surface.value(a, c).distanceToPoint(f.Surface.value(a, d))
        for i in range(1, 32):
            for j in range(4):
                x, y = i / 32.0, (j + 0.5 * (i % 2)) / 4.0
                x, y = (x, y) if long_u else (y, x)
                q = f.Surface.value(a + (b - a) * x, c + (d - c) * y)
                worst = max(worst, abs(spine.distToShape(Part.Vertex(q))[0] - r))
    return worst / r


def ball(poses, L, tool, edges=()):
    """Swept solid of a ball, or None when the tool is not one. At every pose the ball touches its envelope along the
    circle square to the motion of its centre, so the side is that circle swept along the centre's path and the ends
    are half balls: no sections needed. tool: in its own frame at the path's start; edges: the path, swept as it
    is when the centre moves on it."""
    if len(tool.Faces) != 1 or tool.Faces[0].Surface.TypeId != "Part::GeomSphere":
        return None
    sf = tool.Faces[0].Surface
    r = sf.Radius
    if abs(tool.Volume - 4 / 3 * math.pi * r ** 3) > 1e-4 * tool.Volume:
        return None
    n = max(24, int(math.ceil(L / (0.25 * r))))
    s = np.linspace(0.0, L, n + 1)
    C = poses.place(s, np.repeat(_a(sf.Center)[None], n + 1, axis=0))
    t = np.gradient(C, s, axis=0)
    t /= np.linalg.norm(t, axis=1, keepdims=True)
    if r * np.linalg.norm(np.gradient(t, s, axis=0), axis=1).max() > 0.98:
        raise EndError("the bend is tighter than the ball")
    e = 1e-3 * r                            # end directions from the motion itself, not from chords
    c = np.repeat(_a(sf.Center)[None], 4, axis=0)
    q = poses.place(np.array([0.0, e, L - e, L]), c)
    t0, t1 = (q[1] - q[0]) / np.linalg.norm(q[1] - q[0]), (q[3] - q[2]) / np.linalg.norm(q[3] - q[2])
    spine = []
    if edges:
        w = Part.Wire(Part.__sortEdges__(list(edges)))
        a0, a1 = w.OrderedVertexes[0].Point, w.OrderedVertexes[-1].Point
        if max(w.distToShape(Part.Vertex(_v(x)))[0] for x in C[::max(1, n // 12)]) < 2e-3 * r:     # (the poses of Exact: 1e-3)
            if (a0 - _v(C[0])).Length > (a1 - _v(C[0])).Length:
                C, t0, t1 = C[::-1], -t1, -t0
            C = np.concatenate([[_a(w.OrderedVertexes[0].Point)], C[1:-1], [_a(w.OrderedVertexes[-1].Point)]])

            def direction(e, x, d):             # the path's own tangent, so the half balls meet the pipe's end circle
                f, g = e.FirstParameter, e.LastParameter
                q = _a(e.tangentAt(f if (e.valueAt(f) - _v(x)).Length < (e.valueAt(g) - _v(x)).Length else g))
                return q if q @ d > 0 else -q
            t0, t1 = direction(w.OrderedEdges[0], C[0], t0), direction(w.OrderedEdges[-1], C[-1], t1)
            spine.append(w)
    for k in (n, n // 2, n // 4):               # fewer points: OCC gave a kinked pipe on a densely sampled curve
        x = np.linspace(0, len(C) - 1, max(4, k)).round().astype(int)
        b = Part.BSplineCurve()
        b.interpolate(Points=[_v(C[i]) for i in x], InitialTangent=_v(t0), FinalTangent=_v(t1))
        spine.append(Part.Wire(b.toShape()))
    side, best = None, 0.0
    for w in spine:
        try:
            q = w.makePipe(Part.Wire(Part.makeCircle(r, _v(C[0]), _v(t0))))
        except Part.OCCError:
            continue
        off = _uneven(q, w, r)
        if side is None or off < 0.5 * best:               # OCC's pipe swelled by 22 % on a densely sampled curve, still valid
            side, best = q, off
        if best < 1e-3:
            break
    if side is None or best > 0.01:
        raise EndError("no even pipe along the way of the ball's centre")
    ends = []
    for x, d in ((C[0], -t0), (C[-1], t1)):
        # the half ball starts its seam where the side has it
        near = min((w for w in side.Edges if w.isClosed()), key=lambda w: (w.CenterOfMass - _v(x)).Length)
        h = Part.makeSphere(r, _v(x), _v(d), 0, 90, 360)
        a = [w for w in h.Edges if w.isClosed() and not w.Degenerated][0].Vertexes[0].Point - _v(x)
        g = near.Vertexes[0].Point - _v(x)
        h.rotate(_v(x), _v(d), math.degrees(math.atan2(a.cross(g).dot(_v(d)), a.dot(g))))
        ends += [f for f in h.Faces if f.Surface.TypeId == "Part::GeomSphere"]
    for tol in (1e-5 * r, 1e-4 * r, 1e-3 * r):
        c = Part.Compound(side.Faces + ends)
        c.sewShape(tol)
        if len(c.Shells) == 1 and c.Shells[0].isClosed():
            q = Part.Solid(c.Shells[0])
            if q.Volume < 0:
                q.reverse()
            if q.isValid():
                return q
    raise EndError("the side of the ball and its halves do not close")
