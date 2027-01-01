# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Body Sweep: is a finished sweep the right shape? Copyright (c) 2026 Sedat Kuran - MIT License
"""OCC calls a solid valid when its faces close, also when a whole corner of the sweep is missing. This compares it with the
moving tool itself, on meshes, independent of how the solid was made:

  missing  points a little below the tool's surface, at poses along the path, must lie in the solid;
  excess   points a little below the solid's surface must lie in the tool at some pose.

"A little" is the largest error let pass. No package imports: the ray-traced worker loads this file by its path."""
import math

import numpy as np

LIMIT = 0.01           # of the tool's size: errors up to this are let pass


def _mesh(shape, tols):
    """Triangles of a shape, from coarse to fine; a mesh that is dense already stays (OCC gives a ball 260000 triangles and
    takes minutes at a tolerance where 8000 are enough)."""
    for tol in tols:
        v, t = shape.copy().tessellate(tol)
        if len(t) > 15000:
            break
    v, t = np.array([(p.x, p.y, p.z) for p in v]), np.array(t, int)
    a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
    n = np.cross(b - a, c - a)
    w = np.linalg.norm(n, axis=1)
    k = w > 1e-12 * max(w.max(), 1e-30)
    if np.einsum("ij,ij->", a, n) < 0:
        n = -n
    return a[k], b[k], c[k], (n / np.maximum(w, 1e-300)[:, None])[k], w[k] / 2


class Inside:
    """Which points lie in a closed mesh: crossings of a ray, two of three directions decide (a ray may graze an edge). The
    triangles are sorted into the cells of a grid across the ray, so a point meets only those above its cell."""

    def __init__(self, m, n=96):
        self.views = []
        for d in ((0.0123, 0.0311, 1.0), (0.0217, 1.0, -0.0173), (1.0, -0.0291, 0.0139)):
            d = np.array(d) / np.linalg.norm(d)
            e = np.cross(d, np.eye(3)[int(np.abs(d).argmin())])
            e /= np.linalg.norm(e)
            M = np.stack([e, np.cross(d, e), d])
            a, b, c = (q @ M.T for q in m[:3])
            lo = np.minimum(np.minimum(a, b), c)[:, :2]
            hi = np.maximum(np.maximum(a, b), c)[:, :2]
            o = lo.min(0)
            w = np.maximum((hi.max(0) - o) / n, 1e-12)
            i0 = np.clip(((lo - o) / w).astype(int), 0, n - 1)
            i1 = np.clip(((hi - o) / w).astype(int), 0, n - 1)
            nx, ny = (i1 - i0 + 1).T
            t = np.repeat(np.arange(len(a)), nx * ny)
            k = np.arange(len(t)) - np.repeat(np.r_[0, np.cumsum(nx * ny)[:-1]], nx * ny)
            cell = (i0[t, 0] + k // ny[t]) * n + i0[t, 1] + k % ny[t]
            q = np.argsort(cell, kind="stable")
            self.views.append((M, a, b, c, o, w, n, t[q], np.searchsorted(cell[q], np.arange(n * n + 1))))

    def _odd(self, X, view):
        M, a, b, c, o, w, n, tri, start = view
        Y = X @ M.T
        f = (Y[:, :2] - o) / w
        ok = ((f >= 0) & (f < n)).all(1)
        k = np.where(ok, np.clip(f[:, 0], 0, n - 1).astype(int) * n + np.clip(f[:, 1], 0, n - 1).astype(int), 0)
        cnt = np.where(ok, start[k + 1] - start[k], 0)
        hit = np.zeros(len(X), int)
        edge = np.r_[0, np.cumsum(cnt)]
        i = 0
        while i < len(X):
            j = max(i + 1, int(np.searchsorted(edge, edge[i] + 2000000, side="right")) - 1)
            m = cnt[i:j]
            p = np.repeat(np.arange(i, j), m)
            t = tri[np.repeat(start[k[i:j]], m) + np.arange(len(p)) - np.repeat(edge[i:j] - edge[i], m)]
            A, B, C, y = a[t], b[t], c[t], Y[p]
            u = (B[:, 0] - y[:, 0]) * (C[:, 1] - y[:, 1]) - (B[:, 1] - y[:, 1]) * (C[:, 0] - y[:, 0])
            v = (C[:, 0] - y[:, 0]) * (A[:, 1] - y[:, 1]) - (C[:, 1] - y[:, 1]) * (A[:, 0] - y[:, 0])
            z = (A[:, 0] - y[:, 0]) * (B[:, 1] - y[:, 1]) - (A[:, 1] - y[:, 1]) * (B[:, 0] - y[:, 0])
            g = u + v + z
            q = (((u > 0) & (v > 0) & (z > 0)) | ((u < 0) & (v < 0) & (z < 0))) & (g != 0)
            q[q] = ((u * A[:, 2] + v * B[:, 2] + z * C[:, 2])[q] / g[q]) > y[q, 2]
            hit += np.bincount(p[q], minlength=len(X))
            i = j
        return hit % 2

    def __call__(self, X):
        r = self._odd(X, self.views[0]) + self._odd(X, self.views[1])
        k = np.nonzero(r == 1)[0]
        if len(k):
            r[k] += self._odd(X[k], self.views[2])
        return r >= 2


def _pick(m, n, rng):
    """n points spread over a mesh by area, with the triangles' normals."""
    a, b, c, nn, w = m
    i = rng.choice(len(a), n, p=w / w.sum())
    u, v = rng.random(n), rng.random(n)
    f = u + v > 1
    u, v = np.where(f, 1 - u, u), np.where(f, 1 - v, v)
    return a[i] + u[:, None] * (b[i] - a[i]) + v[:, None] * (c[i] - a[i]), nn[i]


def _between(A, B):
    """Poses from A to B in steps of 2 degrees at most: at a corner of the path the tool turns on the spot."""
    (R0, p), (R1, q) = A, B
    D = R1 @ R0.T
    a = math.acos(min(1.0, max(-1.0, (np.trace(D) - 1) / 2)))
    n = int(a / math.radians(2.0))
    if n < 1 or a > math.radians(178):
        return
    k = np.array([D[2, 1] - D[1, 2], D[0, 2] - D[2, 0], D[1, 0] - D[0, 1]]) / (2 * math.sin(a))
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    for i in range(1, n + 1):
        f = i / (n + 1)
        yield (np.eye(3) + math.sin(f * a) * K + (1 - math.cos(f * a)) * K @ K) @ R0, p + f * (q - p)


def wrong(tool, solid, pose, L, limit=LIMIT):
    """None when the solid is the sweep of the tool, else (share of missing points, share of excess points).
    pose(s) -> (R, p): turn since the start, and the path's point; pose(0) = (identity, start of the path)."""
    b = tool.BoundBox
    size = max(b.XLength, b.YLength, b.ZLength)
    lim = limit * size
    rng = np.random.default_rng(3)
    T, S = _mesh(tool, (0.5 * lim, 0.25 * lim, 0.15 * lim)), _mesh(solid, (0.5 * lim, 0.25 * lim))
    in_tool, in_solid = Inside(T), Inside(S)
    X, n = _pick(T, 3000, rng)
    X = X - lim * n
    X = X[in_tool(X)]                               # (thin parts and edges have no point that deep)
    if len(X) < 20:
        return None                                        # nothing to judge by
    p0 = pose(0.0)[1]
    P = [pose(s) for s in np.linspace(0.0, L, 61)]
    Y = np.vstack([(X[k % 4::4] - p0) @ R.T + p for k, (R, p) in enumerate(P)])
    missing = 1.0 - float(in_solid(Y).mean())
    X, n = _pick(S, 4000, rng)
    X = X - 1.5 * lim * n
    X = X[in_solid(X)]
    left = np.ones(len(X), bool)
    c = np.array([b.Center.x, b.Center.y, b.Center.z])
    r = b.DiagonalLength / 2
    m = int(min(2000, max(60, math.ceil(L / (size / 30.0)))))
    P = [pose(s) for s in np.linspace(0.0, L, m + 1)]
    P += [q for A, B in zip(P[:-1], P[1:]) for q in _between(A, B)]
    for k in range(8):                                     # few poses first: most points are settled by them
        J, Q = [], []
        for R, p in P[k::8]:
            j = np.nonzero(left & (((X - (R @ (c - p0) + p)) ** 2).sum(1) < r * r))[0]
            J.append(j)
            Q.append((X[j] - p) @ R + p0)
        J = np.concatenate(J)
        if len(J):
            left[J[in_tool(np.vstack(Q))]] = False
    excess = float(left.mean()) if len(left) else 0.0
    return (missing, excess) if missing > 0.006 or excess > 0.012 else None
