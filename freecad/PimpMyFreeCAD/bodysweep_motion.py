# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Body Sweep: the tool's position along the path, for the slider in the panel.
# Copyright (c) 2026 Sedat Kuran - MIT License
"""Only a picture of the motion: nothing is swept. The tool is meshed once; moving it is one matrix per step.
Every method has its own motion and the picture shows that one: the Ray-traced method starts a closed path at the point
nearest to the tool, and only the Exact method uses a support face. A twist turns the same way in all of them."""
import math

import numpy as np

import FreeCAD as App

ANGLE = 0.05                                               # rad, facets of the tool's picture
POINTS = 1500                                              # path samples, whatever the length


def _z_ups(pts):
    """World Z up. Where the path is vertical that says nothing: the last direction is kept, as the ray-traced method does.
    Returns the directions and whether the Exact method refuses these points (same limit as in bodysweep.run)."""
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
    tg = np.gradient(pts, s, axis=0)
    tg /= np.linalg.norm(tg, axis=1, keepdims=True)
    ups = np.array([0, 0, 1.0]) - tg * tg[:, 2:3]
    n = np.linalg.norm(ups, axis=1)
    last = np.array([1.0, 0, 0])
    for i in range(len(ups)):
        if n[i] < 1e-6:
            ups[i] = last
        else:
            ups[i] /= n[i]
            last = ups[i]
    return ups, bool(n.min() < 1e-3)


class ToolMotion(object):
    def __init__(self, tool, edges, orient="path", support=None, twist_deg=0.0, method="exact"):
        self.vertical, self.rt = False, None
        from .bodysweep_closed3d import is_closed
        if method == "raytraced" or (method == "analytic" and is_closed(edges)):       # (the same motion on a closed path)
            import Part
            from .bodysweep_raytraced import PathFrames
            b = tool.BoundBox
            self.rt = PathFrames(Part.Compound(edges), b.Center, step=min(0.5, max(b.XLength, b.YLength, b.ZLength) / 40),
                                 mode="rmf" if orient == "path" else "zup", twist_deg=twist_deg)
            self.L = self.rt.L
            self.p0, self.M0 = self._frame(0.0)
            self._ends = np.array(tuple(self.rt.P[0])), np.array(tuple(self.rt.P[-1]))
            self.jump = self._jump(twist_deg)
            return
        if method == "analytic":                           # no support face either
            support = None
        from . import bodysweep as bs
        from .bodysweep_fast import frames_for
        c = tool.CenterOfMass
        c = np.array([c.x, c.y, c.z])
        pts, _ = bs.guide_points(edges, c, step=sum(e.Length for e in edges) / float(POINTS))
        pts = pts[np.r_[True, np.linalg.norm(np.diff(pts, axis=0), axis=1) > 1e-9]]
        # vertical: World Z, and the Exact method would refuse the path
        if support is not None:
            ups = bs.surface_ups(support, pts)
        elif orient == "path":
            ups = None
        else:
            ups = _z_ups(pts)[0]
            self.vertical = _z_ups(bs.guide_points(edges, c)[0])[1]       # judged on the points the Exact method uses
        self.s, self.T, ups = frames_for(pts, "path", ups)
        self.P, self.L = pts, float(self.s[-1])
        if twist_deg:
            th = (-np.radians(twist_deg) * self.s / self.L)[:, None]
            ups = ups * np.cos(th) + np.cross(self.T, ups) * np.sin(th)
        self.U = ups
        self._ends = pts[0], pts[-1]
        self.p0, self.M0 = self._frame(0.0)
        self.jump = self._jump(twist_deg)

    def _jump(self, twist_deg):
        """A closed path and a twist that is not a whole turn: the tool does not come back as it started."""
        a, b = self._ends
        return bool(np.linalg.norm(a - b) < 1e-3 and abs(math.remainder(twist_deg, 360.0)) > 1e-6)

    def _frame(self, s):
        if self.rt is not None:
            return tuple(np.array(q) for q in (lambda o, t, r, b: (tuple(o), np.column_stack([tuple(t), tuple(b), tuple(r)])))(
                *self.rt.frame(s)))
        p, t, u = (np.array([np.interp(s, self.s, A[:, i]) for i in range(3)]) for A in (self.P, self.T, self.U))
        t /= np.linalg.norm(t)
        u -= t * (t @ u)
        u /= np.linalg.norm(u)
        return p, np.column_stack([t, np.cross(u, t), u])

    def at(self, f):
        """(R, d) at the fraction f (0..1) of the path: a point x of the tool goes to R x + d; f = 0 is the tool itself."""
        p, M = self._frame(min(max(float(f), 0.0), 1.0) * self.L)
        R = M @ self.M0.T
        return R, p - R @ self.p0

    def placement(self, f):
        R, d = self.at(f)
        return App.Placement(App.Matrix(*[float(x) for i in range(3) for x in (R[i, 0], R[i, 1], R[i, 2], d[i])], 0, 0, 0, 1))


def tool_mesh(tool):
    """Picture of the tool: points, triangles, edge polylines. Round parts get about 125 pieces a turn (the angle decides
    there, tessellate() alone stays at 63)."""
    import MeshPart
    defl = max(tool.BoundBox.DiagonalLength / 1000.0, 1e-4)
    pts, tris = MeshPart.meshFromShape(Shape=tool.copy(True, False), LinearDeflection=defl, AngularDeflection=ANGLE,
                                       Relative=False).Topology
    lines = []
    for e in tool.Edges:
        try:
            lines.append([tuple(p) for p in e.discretize(Angular=ANGLE, Curvature=defl, Minimum=2)])
        except Exception:
            pass                                           # a degenerated edge (cone tip) has no line
    return [tuple(p) for p in pts], tris, lines
