# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Rail Pipe: supurme, cizilen bir yol boyunca. Copyright (c) 2026 Sedat Kuran - MIT License
"""Profiles carried along a path that may have sharp corners (Rail Pipe with a Path).

The path is split into smooth runs: at its corners, and where its curvature jumps (line to arc), so that a straight piece gets
straight, flat walls. In every run the profile moves with a frame that does not twist
(magicloft.Bend); at a corner the frame takes the shortest turn. The walls of two neighbouring runs are followed, straight on
beyond the corner or back before it, to where they meet: a mitre, as in a picture frame. Both runs end on that same row of
points, so the whole is sewn into one solid without any boolean."""
import copy
import math

import numpy as np

import Part

from . import magicloft as ml
from .i18n import QT_TRANSLATE_NOOP

CORNER = 1e-4                                              # rad: a smaller kink counts as smooth
FLAT = 1e-6                                                # mm
SHARPEST = math.radians(150)                               # a mitre beyond this would be a long spike
E_CORNER = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Rail Pipe: the path has a sharp corner; round it first")
E_TIGHT = QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Rail Pipe: the path bends too tightly for this profile")


class Run(ml.Bend):
    """A smooth piece of the path, evenly sampled by length."""

    def __init__(self, C, u=None, ends=(None, None)):
        """ends: the exact directions at the two ends, where known."""
        self.ends = ends
        self.vn, self.v = np.array([0.0, 1.0]), np.linspace(0, 1, self.N)
        self.L = float(np.linalg.norm(np.diff(C, axis=0), axis=1).sum())
        self._build(C, u)

    def far(self, s):
        """Centres and frames, straight on beyond the ends."""
        C, F = self.plain(s)
        return C + ((s - np.clip(s, 0.0, 1.0)) * self.L)[:, None] * F[:, :, 0], F


def _bend_at(e, x):
    """Curvature vector of an edge."""
    k = e.curvatureAt(x)
    return k * np.array(tuple(e.normalAt(x))) if k > 1e-9 else np.zeros(3)


def _pieces(wire):
    """The smooth runs of the wire: [(points, lengths along the wire, begins with a corner, exact directions at its ends)]."""
    E, out, last, bend, at = wire.OrderedEdges, [], None, None, 0.0
    total = sum(e.Length for e in E)
    end = None
    for i, e in enumerate(E):
        n = max(400, int(4000 * e.Length / total))
        P = np.array([tuple(p) for p in e.discretize(Number=n + 1)], float)
        t = [np.array(tuple(e.tangentAt(x))) for x in (e.FirstParameter, e.LastParameter)]
        if np.linalg.norm(P[0] - np.array(tuple(e.valueAt(e.FirstParameter)))) > np.linalg.norm(
                P[0] - np.array(tuple(e.valueAt(e.LastParameter)))):
            t = [-t[1], -t[0]]
        if end is None and len(E) > 1:                     # the first edge runs toward the second one
            nxt = [np.array(tuple(v.Point)) for v in E[1].Vertexes]
            back = min(np.linalg.norm(P[-1] - q) for q in nxt) > min(np.linalg.norm(P[0] - q) for q in nxt)
        else:
            back = end is not None and np.linalg.norm(P[-1] - end) < np.linalg.norm(P[0] - end)
        k = [_bend_at(e, x) for x in (e.FirstParameter, e.LastParameter)]
        if (P[0] - np.array(tuple(e.valueAt(e.FirstParameter)))) @ (P[0] - P[-1]) > 0.5 * ((P[0] - P[-1]) ** 2).sum():
            k = k[::-1]
        if back:
            P, t, k = P[::-1], [-t[1], -t[0]], k[::-1]
        s = at + e.Length * np.linspace(0, 1, n + 1)
        turn = 0.0 if last is None else math.atan2(np.linalg.norm(np.cross(last, t[0])), last @ t[0])
        if turn > SHARPEST:
            raise ValueError(E_CORNER)
        if last is None or turn > CORNER or \
                np.linalg.norm(k[0] - bend) > 0.05 * max(np.linalg.norm(k[0]), np.linalg.norm(bend)):
            out.append((P, s, turn > CORNER, (t[0], t[1])))
        else:
            out[-1] = np.vstack([out[-1][0], P[1:]]), np.r_[out[-1][1], s[1:]], out[-1][2], (out[-1][3][0], t[1])
        last, bend, end, at = t[1], k[1], P[-1], at + e.Length
    return out, total


class Route(ml.Bend):
    """The path from the place of the first profile (sa, 0..1 of its length) to that of the last one (sb), as one frame."""

    def __init__(self, wire, sa, sb):
        runs, L = _pieces(wire)
        a, b = min(sa, sb) * L, max(sa, sb) * L
        self.runs, lengths, u = [], [], None
        parts, sharp, tips = [], [], []
        for P, s, corner, t in runs:
            x0, x1 = max(a, s[0]), min(b, s[-1])
            if x1 - x0 > 1e-6 * L:
                x = np.linspace(x0, x1, self.N)
                parts.append(np.stack([np.interp(x, s, P[:, k]) for k in range(3)], axis=-1))
                sharp.append(corner)
                tips.append((t[0] if x0 == s[0] else None, t[1] if x1 == s[-1] else None))
        if sb < sa:
            parts = [P[::-1] for P in parts[::-1]]
            sharp = [False] + sharp[:0:-1]
            tips = [tuple(None if x is None else -x for x in t[::-1]) for t in tips[::-1]]
        self.sharp = sharp[1:]                             # per joint between two runs: corner or smooth
        for P, tip in zip(parts, tips):
            if self.runs:                                  # the shortest turn from the last direction to the new one
                old = self.runs[-1]
                t0, t1 = old.T[-1], P[1] - P[0] if tip[0] is None else tip[0]
                t1 = t1 / np.linalg.norm(t1)
                h = t0 + t1
                u = old.U[-1] - h * (t1 @ old.U[-1]) * 2 / (h @ h)
                u = u - (u @ t1) * t1
            self.runs.append(Run(P, u, tip))
            lengths.append(self.runs[-1].L)
        self.ends = np.r_[0.0, np.cumsum(lengths)] / sum(lengths)
        self.ends[-1] = 1.0
        self.vn, self.w, self.oriented = np.array([0.0, 1.0]), np.zeros((2, 3)), False

    def _where(self, v):
        i = np.clip(np.searchsorted(self.ends, v, side="right") - 1, 0, len(self.runs) - 1)
        return i, (v - self.ends[i]) / (self.ends[i + 1] - self.ends[i])

    def plain(self, v):
        v = np.clip(np.asarray(v, float), 0.0, 1.0)
        i, s = self._where(v)
        C, F = np.zeros((len(v), 3)), np.zeros((len(v), 3, 3))
        for k, r in enumerate(self.runs):
            m = i == k
            if m.any():
                C[m], F[m] = r.plain(s[m])
        return C, F

    def at(self, v):
        C, F = self.plain([v])
        return C[0], F[0, :, 0]


class _RunSkin(ml.Skin):
    """The walls along one run; v = 0..1 between its two ends (a profile or a corner)."""

    def __init__(self, skin, k):
        self.__dict__.update(copy.copy(skin.__dict__))
        self.k, self.top, self.min_patch, self.min_nu, self.nu, self.holes = k, skin, {}, 0, None, []

    def grid(self, u, v):
        u, v = np.asarray(u, float), np.clip(np.asarray(v, float), 0.0, 1.0)
        top, B, k = self.top, self.bend, self.k
        a, b = B.ends[k], B.ends[k + 1]
        Q = top.local(u, a + (b - a) * v)
        s0, s1 = np.zeros(len(u)), np.ones(len(u))
        d0 = d1 = np.zeros((len(u), 3))
        if k > 0:
            _, s0, _, d0 = top.corner(k - 1, u)
        if k < len(B.runs) - 1:
            s1, _, d1, _ = top.corner(k, u)
        s = s0[:, None] + (s1 - s0)[:, None] * v
        C, F = B.runs[k].far(s.ravel())
        X = (C + np.einsum("nab,nb->na", F, Q.reshape(-1, 3))).reshape(Q.shape)
        e = (v * v * (3 - 2 * v))[None, :, None]
        return X + d0[:, None, :] * (1 - e) + d1[:, None, :] * e

    base = grid


def _edge(c):
    """The curve as an edge; a straight one as a true line."""
    P = np.array([tuple(p) for p in c.getPoles()])
    d = P[-1] - P[0]
    n = np.linalg.norm(d)
    if n > 1e-7 and np.linalg.norm(np.cross(P - P[0], d / n), axis=1).max() < FLAT:
        return Part.makeLine(c.StartPoint, c.EndPoint)
    return c.toShape()


def _face(s):
    """The surface as a face; a flat one as a true plane (sketches can be put on it)."""
    P = np.array([tuple(p) for r in s.getPoles() for p in r])
    c = P.mean(axis=0)
    if not s.isUPeriodic() and np.abs((P - c) @ np.linalg.svd(P - c, full_matrices=False)[2][2]).max() < FLAT:
        u0, u1, v0, v1 = s.bounds()
        try:
            f = Part.Face(Part.Wire([_edge(x) for x in (s.vIso(v0), s.uIso(u1), s.vIso(v1), s.uIso(u0))]))
            if f.isValid():
                return f
        except Exception:
            pass
    return s.toShape()


class CornerSkin(ml.Skin):
    """Skin on a Route with corners."""

    def __init__(self, secs, tol, bend):
        ml.Skin.__init__(self, secs, tol=tol, bend=bend)
        self.parts = [_RunSkin(self, k) for k in range(len(bend.runs))]

    def local(self, u, v):
        """The blended profile in the frames that only follow the path: (len(u), len(v), 3)."""
        Cn, Hn = self.bend.frames(self.bend.vn)
        q = [(self.secs[i].at(self._warp(i, u)) - Cn[i]).dot(Hn[i]) for i in (0, 1)]
        Q = q[0][:, None, :] * (1 - v)[None, :, None] + q[1][:, None, :] * v[None, :, None]
        return np.einsum("jab,ijb->ija", self.bend.turn(v), Q)

    def corner(self, k, u):
        """Where the walls of the runs k and k + 1 meet: their stations, and what each still lacks to the common point (only
        where a curved run ends in a corner out of its plane)."""
        A, B = self.bend.runs[k], self.bend.runs[k + 1]
        q = self.local(u, np.array([self.bend.ends[k + 1]]))[:, 0]

        def at(r, s):
            C, F = r.far(s)
            return C + np.einsum("nab,nb->na", F, q)
        if not self.bend.sharp[k]:
            sa, sb = np.ones(len(u)), np.zeros(len(u))
            a, b = at(A, sa), at(B, sb)
            return sa, sb, (b - a) / 2, (a - b) / 2
        FA, FB = A.plain([1.0])[1][0], B.plain([0.0])[1][0]
        m = FA[:, 0] + FB[:, 0]
        sa = 1.0 - q.dot(FA.T).dot(m) / (FA[:, 0] @ m) / A.L
        sb = -q.dot(FB.T).dot(m) / (FB[:, 0] @ m) / B.L
        h = 1e-5
        for _ in range(12):
            a, b = at(A, sa), at(B, sb)
            da, db = (at(A, sa + h) - at(A, sa - h)) / (2 * h), (at(B, sb + h) - at(B, sb - h)) / (2 * h)
            r = b - a
            aa, bb, ab = (da * da).sum(1), (db * db).sum(1), (da * db).sum(1)
            x, y = (da * r).sum(1), -(db * r).sum(1)       # least squares: da * x - db * y = r
            det = aa * bb - ab * ab
            dx, dy = (x * bb + y * ab) / det, (y * aa + x * ab) / det
            sa, sb = sa + np.clip(dx, -0.3, 0.3), sb + np.clip(dy, -0.3, 0.3)
            if max(np.abs(dx).max(), np.abs(dy).max()) < 1e-11:
                break
        a, b = at(A, sa), at(B, sb)
        return sa, sb, (b - a) / 2, (a - b) / 2

    def base(self, u, v):
        """For the preview: rows spread over the runs."""
        u, v = np.asarray(u, float), np.asarray(v, float)
        i, s = self.bend._where(np.clip(v, 0.0, 1.0))
        G = np.zeros((len(u), len(v), 3))
        for k, p in enumerate(self.parts):
            if (i == k).any():
                G[:, i == k] = p.grid(u, s[i == k])
        return G

    grid = base

    def folds(self):
        """True where a wall runs backwards: the bend, or the piece between two corners, is too small for the profile."""
        u, v = np.arange(96) / 96.0, np.linspace(0, 1, 101)
        for p in self.parts:
            T = p.bend.runs[p.k].plain(v)[1][:, :, 0]
            if (np.gradient(p.grid(u, v), v, axis=1) * T[None]).sum(axis=2).min() <= 0:
                return True
        return False

    def surfaces(self, Nv=None):
        """All runs with the same control points around the profile, so that neighbours share their edges."""
        for _ in range(4):
            S = [p.surfaces(Nv) for p in self.parts]
            if not self.breaks:
                n = max(p.nu for p in self.parts)
                if all(p.nu == n for p in self.parts):
                    break
                for p in self.parts:
                    p.min_nu = n - 1
                continue
            n = [max(s[j].NbUPoles for s in S) for j in range(len(S[0]))]
            if all(s[j].NbUPoles == n[j] for s in S for j in range(len(n))):
                break
            for p in self.parts:
                p.min_patch = dict(enumerate(n))
        self.nu = None
        self._first, self._last = S[0], S[-1]
        return [f for s in S for f in s]

    def _outer_solid(self):
        faces = [_face(s) for s in self.surfaces()]
        caps = [ml._cap([_edge(s.vIso(s.bounds()[k])) for s in q]) for q, k in ((self._first, 2), (self._last, 3))]
        sh = Part.Shell(faces + caps)
        sh.sewShape()
        sol = Part.Solid(sh)
        if sol.Volume < 0:
            sol.reverse()
        return sol


def skin(secs, tol, route):
    """Skin along the route; ValueError with the text when the profile does not fit."""
    if len(route.runs) > 1 or len(secs[0].corners) > 1:
        sk = CornerSkin(secs, tol, route)
        if sk.folds():
            raise ValueError(E_TIGHT)
        return sk
    sk = ml.Skin(secs, tol=tol, bend=route)
    v = np.linspace(0, 1, 201)
    if (np.gradient(sk.base(np.arange(48) / 48.0, v), v, axis=1) * route.frames(v)[1][None, :, :, 0]).sum(axis=2).min() <= 0:
        raise ValueError(E_TIGHT)
    return sk
