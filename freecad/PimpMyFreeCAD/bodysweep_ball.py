# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Body Sweep, analytic method: balls. Copyright (c) 2026 Sedat Kuran - MIT License
"""A ball touches its envelope, at every pose, along the circle square to the motion of its centre. So the sweep is that
circle carried along the centre's path, with a half ball at each end (none on a closed path). Turning the ball about its
centre changes nothing: twist and World Z only matter when the centre does not lie on the path.

At a corner of the path the ball itself rounds the outer side: the smooth runs, each with its half balls, are united."""
import math

import numpy as np

from .bodysweep_analytic3d import E_CLOSED, E_PATH, E_TIGHT, Path, Unsupported, _chain

CORNER = math.radians(0.5)


def radius(tool):
    """(centre, radius) of a whole ball, or None."""
    if len(tool.Faces) != 1 or type(tool.Faces[0].Surface).__name__ != "Sphere":
        return None
    f = tool.Faces[0].Surface
    if abs(tool.Volume / (4 / 3 * math.pi * f.Radius ** 3) - 1) > 1e-4:
        return None
    return np.array(tuple(f.Center)), float(f.Radius)


def grown(tool, off):
    """The ball with its radius larger by off."""
    import Part
    from FreeCAD import Vector as V
    c, r = radius(tool)
    return Part.makeSphere(r + off, V(*map(float, c)))


class _Poses:
    """What bodysweep_ends.ball asks of the motion, from the frames of a Path."""

    def __init__(self, path):
        self.p = path

    def place(self, s, X):
        P, T, U, W = self.p.frames(s)
        return P + X[:, :1] * T + X[:, 1:2] * U + X[:, 2:] * W


def _tangents(e, rev):
    a, b = (e.LastParameter, e.FirstParameter) if rev else (e.FirstParameter, e.LastParameter)
    return [np.array(tuple(e.tangentAt(q))) * (-1 if rev else 1) for q in (a, b)]


class BallSweep:
    """solid() -> (solid, exact volume or None)."""

    def __init__(self, edges, tool, orient="path", twist_deg=0.0):
        from . import bodysweep_closed3d as c3
        self.c, self.r = radius(tool)
        self.tool, self.runs = tool, None
        edges = [e for e in edges if e.Length > 1e-7]
        self.edges = edges
        self.closed = c3.is_closed(edges) or (len(edges) == 1 and edges[0].isClosed())
        loop = self._loop() if self.closed else None
        if loop:
            self._corners(loop)
            return
        if self.closed:
            self.path = c3.ClosedPath(edges, self.c, orient, twist_deg)
        else:
            chain, last, runs = _chain(edges, self.c), None, [[]]
            for e, rev in chain:
                t0, t1 = _tangents(e, rev)
                if last is not None and math.atan2(np.linalg.norm(np.cross(last, t0)), last @ t0) > CORNER:
                    if last @ t0 < math.cos(math.radians(175)):
                        raise Unsupported(E_TIGHT)         # the path doubles back
                    runs.append([])
                runs[-1].append((e, rev))
                last = t1
            if len(runs) > 1:
                self._corners(runs)
                return
            if orient != "path" or abs(twist_deg) > 1e-9:
                on = np.linalg.norm(np.array(tuple(chain[0][0].valueAt(
                    chain[0][0].LastParameter if chain[0][1] else chain[0][0].FirstParameter))) - self.c) < 1e-6 * self.r
                if on:                                     # the centre is on the path: turning it does nothing
                    self.path = Path(edges, self.c)
                else:
                    from .bodysweep_roll3d import RolledPath
                    self.path = RolledPath(edges, self.c, orient, twist_deg)
            else:
                self.path = Path(edges, self.c)
        P, F = self.path.frame(0.0)
        self.x = F.T @ (self.c - P)                        # the centre in the frame of the path's start
        t = np.linspace(0, 2 * math.pi, 48, endpoint=False)
        self.path.check_room(self.x[1:] + self.r * np.column_stack([np.cos(t), np.sin(t)]), 2 * self.r)

    def _loop(self):
        """The smooth runs of a closed path from one corner to the next; None when it has no corner."""
        left, chain, cur = list(self.edges), [], None
        while left:
            for i, e in enumerate(left):
                a, b = (np.array(tuple(e.valueAt(q))) for q in (e.FirstParameter, e.LastParameter))
                rev = bool(chain) and np.linalg.norm(a - cur) > 1e-4
                if not rev or np.linalg.norm(b - cur) < 1e-4:
                    break
            else:
                raise Unsupported(E_PATH)
            cur = a if rev else b
            chain.append((left.pop(i), rev))
        t = [_tangents(e, rev) for e, rev in chain]
        turn = [math.atan2(np.linalg.norm(np.cross(t[i - 1][1], t[i][0])), t[i - 1][1] @ t[i][0]) for i in range(len(t))]
        if max(turn) > math.radians(175):
            raise Unsupported(E_TIGHT)
        at = [i for i, q in enumerate(turn) if q > CORNER]
        if not at:
            return None
        chain = chain[at[0]:] + chain[:at[0]]
        at = [i - at[0] for i in at] + [len(chain)]
        return [chain[i:j] for i, j in zip(at[:-1], at[1:])]

    def _corners(self, runs):
        e, rev = runs[0][0]
        a = np.array(tuple(e.valueAt(e.LastParameter if rev else e.FirstParameter)))
        if self.closed:                                    # the ball may stand anywhere on a loop
            import Part
            a = self.c + Part.Compound(self.edges).distToShape(Part.Vertex(*map(float, self.c)))[0]
        if np.linalg.norm(a - self.c) > 1e-4 * self.r:
            raise Unsupported(E_PATH)                      # beside a corner the centre would jump
        self.runs, self.path = [], None
        for q in runs:
            e, rev = q[0]
            a = e.valueAt(e.LastParameter if rev else e.FirstParameter)
            import Part
            self.runs.append(BallSweep([e for e, _ in q], Part.makeSphere(self.r, a)))
        self.L = sum(q.path.L for q in self.runs)

    def solid(self, tick=None):
        if self.runs is None:
            return self._ring() if self.closed else self._run()
        out, most = None, 0.0
        for i, q in enumerate(self.runs):
            if tick:
                tick(self.L * i / len(self.runs))
            s, _ = q.solid()
            most += s.Volume
            if out is None:
                out = s
                continue
            f = out.fuse(s)
            if len(f.Solids) != 1:
                raise Unsupported(E_CLOSED)
            f = f.removeSplitter()
            if len(f.Solids) != 1 or not f.isValid() or not out.Volume < f.Volume < most:
                raise Unsupported(E_CLOSED)
            out = f.Solids[0]
        return out, None

    def _centres(self, n):
        s = np.linspace(0.0, self.path.L, n + 1)
        return _Poses(self.path).place(s, np.repeat(self.x[None], n + 1, axis=0))

    def _exact(self):
        """Volume of the tube: its section times the way of the centre (Pappus)."""
        C = self._centres(6000)
        return math.pi * self.r ** 2 * float(np.linalg.norm(np.diff(C, axis=0), axis=1).sum())

    def _run(self):
        import Part
        from FreeCAD import Vector as V
        from .bodysweep_ends import EndError, ball
        t = Part.makeSphere(self.r, V(*map(float, self.x)))
        try:
            s = ball(_Poses(self.path), self.path.L, t, self.edges)
        except EndError:
            raise Unsupported(E_CLOSED) from None
        return s, self._exact() + 4 / 3 * math.pi * self.r ** 3

    def _ring(self):
        import Part
        from .bodysweep_closed3d import ring_solid
        e = self.edges[0]
        if len(self.edges) == 1 and type(e.Curve).__name__ == "Circle" and np.linalg.norm(self.x) < 1e-6 * self.r:
            q = e.Curve
            return Part.makeTorus(q.Radius, self.r, q.Center, q.Axis), self._exact()
        p, r = self.path, self.r
        turn = float(np.linalg.norm(p.kb, axis=1).max() + np.abs(p.rate).max())
        n = int(min(500, max(48, math.ceil(p.L / min(0.5 * r, 0.1 / max(turn, 1e-9))))))
        s = np.arange(n) * p.L / n
        at = _Poses(p)
        X = np.repeat(self.x[None], n, axis=0)
        C, h = at.place(s, X), 1e-3 * p.L / n
        d = at.place(s + h, X) - at.place(s - h, X)        # the way of the centre: it turns with the frame when beside the path
        d /= np.linalg.norm(d, axis=1)[:, None]
        U = p.frames(s)[2]
        U = U - (U * d).sum(1)[:, None] * d
        U /= np.linalg.norm(U, axis=1)[:, None]
        B = np.cross(d, U)
        halves = []
        for a in (0.0, math.pi):
            th = a + np.linspace(0, math.pi, 33)
            halves.append(C[None] + r * (np.cos(th)[:, None, None] * U[None] + np.sin(th)[:, None, None] * B[None]))
        s = ring_solid(halves, 1e-4 * r)
        if s is None:
            raise Unsupported(E_CLOSED)
        return s, self._exact()
