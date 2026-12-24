# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Body Sweep, analytic method: tools whose contact edges stay the same. Copyright (c) 2026 Sedat Kuran - MIT License
"""Sedat's rule for the envelope: however the tool turns, its contact lines stay (mostly) where they were at the start.

A tool with flat faces only. On a face with normal n the speed towards the outside, g = <n, v>, is linear, so its sign is known
from the corners. If no face changes its sign along the whole path, then
    faces with g < 0 are the start cap (at the first pose), faces with g > 0 the end cap (at the last pose),
    every edge between the two kinds sweeps ONE ruled surface from the first pose to the last,
    a face with g = 0 all the time slides in its own plane: one flat face.
No sections, layers or booleans, and nothing is approximated but the splines through the edge tracks. The tool may stand in
any direction to the path; its walls may slant. The path may be planar or 3D, with a twist or World Z."""
import math

import numpy as np

from . import bodysweep_analytic3d as a3
from .bodysweep_analytic3d import Unsupported, E_TOOL

ZERO = 1e-7


class EdgeSweep:
    def __init__(self, path, tool):
        self.p = path
        if any(type(f.Surface).__name__ != "Plane" for f in tool.Faces) or len(tool.Shells) != 1:
            raise Unsupported(E_TOOL)
        p0, F = path.frame(0.0)
        self.X, self.faces = [], []                        # corners in the frame of the path start; (normal, corner loop)
        for f in tool.Faces:
            if len(f.Wires) != 1:
                raise Unsupported(E_TOOL)
            loop = [self._corner(F.T @ (np.array(tuple(v.Point)) - p0)) for v in f.OuterWire.OrderedVertexes]
            u0, u1, v0, v1 = f.ParameterRange
            n = F.T @ np.array(tuple(f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)))
            q = np.array([self.X[i] for i in loop])
            if n @ np.cross(q, np.roll(q, -1, axis=0)).sum(0) < 0:
                loop = loop[::-1]                          # counter-clockwise seen from outside
            self.faces.append((n, loop))
        self.X = np.array(self.X)
        self._signs()
        self._loop()
        self._covered(tool)
        path.check_room(self.X[:, 1:], float(np.ptp(self.X[:, 0])))

    def _corner(self, x):
        for i, q in enumerate(self.X):
            if np.linalg.norm(x - q) < 1e-6:
                return i
        self.X.append(x)
        return len(self.X) - 1

    def _signs(self):
        s = np.unique(np.r_[np.linspace(0, self.p.L, 400), self.p.s[::max(1, len(self.p.s) // 400)]])
        k = np.array([np.interp(s, self.p.s, self.p.kb[:, i]) for i in (0, 1)])
        w = np.stack([np.interp(s, self.p.s, self.p.rate) if hasattr(self.p, "rate") else 0 * s, -k[1], k[0]], 1)
        size = float(np.ptp(self.X, axis=0).max())
        top = 1 + size * np.abs(w).max()
        self.sign, self.flux = [], np.zeros(len(s))
        for n, loop in self.faces:
            q = self.X[loop]
            g = n[0] + np.einsum("sij,j->si", np.cross(w[:, None, :], q[None]), n)
            if np.abs(g).max() < ZERO * top:
                self.sign.append(0)
                continue
            if g.min() < -ZERO * top and g.max() > ZERO * top:
                raise Unsupported(E_TOOL)                  # the contact line runs over this face
            self.sign.append(1 if g.max() > ZERO * top else -1)
            if self.sign[-1] > 0:
                a = np.cross(q - q[0], np.roll(q, -1, axis=0) - q[0]) @ n / 2
                c = ((q + np.roll(q, -1, axis=0) + q[0]) / 3 * a[:, None]).sum(0) / a.sum()
                self.flux += a.sum() * (n[0] + np.cross(w, c) @ n)
        self.swept = float(((self.flux[1:] + self.flux[:-1]) / 2 * np.diff(s)).sum())

    def _loop(self):
        """The contact edges (a, b), each with the start face on its left; the corners where the loop crosses a sliding face."""
        side = {}
        for j, (_n, loop) in enumerate(self.faces):
            for a, b in zip(loop, loop[1:] + loop[:1]):
                side[(a, b)] = j
        self.edges, self.turn = [], {}
        for (a, b), j in side.items():
            i = side.get((b, a))
            if i is None:
                raise Unsupported(E_TOOL)
            if self.sign[j] == -1 and self.sign[i] == 1:
                n1, n2 = self.faces[j][0], self.faces[i][0]
                if np.cross(n1, n2) @ (self.X[b] - self.X[a]) < 0:
                    raise Unsupported(E_TOOL)              # a hollow edge: its track lies inside the sweep
                self.edges.append((a, b))
        nxt = {a: b for a, b in self.edges}
        for j, (_n, loop) in enumerate(self.faces):
            if self.sign[j]:
                continue
            kinds = [self.sign[side[(b, a)]] for a, b in zip(loop, loop[1:] + loop[:1])]
            if 0 in kinds:
                raise Unsupported(E_TOOL)
            ch = [loop[k] for k in range(len(loop)) if kinds[k] != kinds[k - 1]]
            if len(ch) != 2:
                raise Unsupported(E_TOOL)
            self.turn[j] = ch
            # the loop of contact edges goes on at the other corner
            a, b = ch if ch[0] not in nxt else ch[::-1]
            if a in nxt:
                raise Unsupported(E_TOOL)
            nxt[a] = b
        if not self.edges:
            raise Unsupported(E_TOOL)
        a, n = self.edges[0][0], 0                         # one closed loop
        q = a
        while True:
            q, n = nxt.get(q), n + 1
            if q is None or n > len(nxt):
                raise Unsupported(E_TOOL)
            if q == a:
                break
        if n != len(nxt):
            raise Unsupported(E_TOOL)

    def _covered(self, tool):
        """A tool that is not convex: a contact edge must not run through another part of the tool at a nearby pose."""
        if all(((self.X - self.X[loop[0]]) @ n).max() < 1e-6 for n, loop in self.faces):
            return
        from FreeCAD import Vector as V
        p0, F0 = self.p.frame(0.0)
        size = float(np.ptp(self.X, axis=0).max())
        mid = np.array([(self.X[a] + self.X[b]) / 2 for a, b in self.edges])
        for t in np.linspace(0, self.p.L, 5):
            p, F = self.p.frame(t)
            Y = p + mid @ F.T
            for d in np.r_[-np.geomspace(1.2, 0.02, 14), np.geomspace(0.02, 1.2, 14)] * size:
                if not 0 <= t + d <= self.p.L:
                    continue
                q, G = self.p.frame(t + d)
                for y in p0 + ((Y - q) @ G) @ F0.T:
                    if tool.isInside(V(*map(float, y)), 1e-4 * size, False):
                        raise Unsupported(E_TOOL)

    def build(self, step, tick=None):
        """(face grids, flat faces as lists of edge rows, volume)."""
        L = self.p.L
        turn = np.linalg.norm(self.p.kb, axis=1).max() + (np.abs(self.p.rate).max() if hasattr(self.p, "rate") else 0.0)
        n = max(12, int(math.ceil(L / min(step, 0.15 / max(turn, 1e-9)))) + 1)
        S = np.linspace(0, L, min(n, a3.MAX_STATIONS))
        if tick:
            tick(0.0)
        P, T, U, W = self.p.frames(S)
        M = np.stack([T, U, W], -1)
        track = P[None] + np.einsum("sij,cj->csi", M, self.X)              # corner, station, xyz
        u = np.linspace(0, 1, 4)[:, None, None]
        grids = [track[a][None] + (track[b] - track[a])[None] * u for a, b in self.edges]
        flats = []

        def row(a, b, k):
            return track[a, k] + (track[b, k] - track[a, k]) * np.linspace(0, 1, 4)[:, None]
        side = {}
        for j, (_n, loop) in enumerate(self.faces):
            for a, b in zip(loop, loop[1:] + loop[:1]):
                side[(a, b)] = j
        for j, (_n, loop) in enumerate(self.faces):
            e = list(zip(loop, loop[1:] + loop[:1]))
            if self.sign[j]:
                flats.append([row(a, b, 0 if self.sign[j] < 0 else -1) for a, b in e])
            else:
                flats.append([row(a, b, 0 if self.sign[side[(b, a)]] < 0 else -1) for a, b in e]
                             + [track[c] for c in self.turn[j]])
        return grids, flats, self.swept


def recognise(tool, path):
    """EdgeSweep; raises Unsupported when a contact line wanders over a face."""
    return EdgeSweep(path, tool)
