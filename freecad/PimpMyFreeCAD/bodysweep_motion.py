# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Body Sweep: the tool's position along the path, for the slider in the panel.
# Copyright (c) 2026 Sedat Kuran - MIT License
"""Only a picture of the motion: nothing is swept. The tool is meshed once; moving it is one matrix per step.
Same frames as the methods (Follow path / World Z / support face, twist spread evenly over the length)."""
import numpy as np

import FreeCAD as App

ANGLE = 0.05                                               # rad, facets of the tool's picture
POINTS = 1500                                              # path samples, whatever the length


class ToolMotion(object):
    def __init__(self, tool, edges, orient="path", support=None, twist_deg=0.0):
        from . import bodysweep as bs
        from .bodysweep_fast import frames_for
        c = tool.CenterOfMass
        c = np.array([c.x, c.y, c.z])
        pts, _ = bs.guide_points(edges, c, step=sum(e.Length for e in edges) / float(POINTS))
        pts = pts[np.r_[True, np.linalg.norm(np.diff(pts, axis=0), axis=1) > 1e-9]]
        ups = bs.surface_ups(support, pts) if support is not None else None
        self.s, self.T, ups = frames_for(pts, orient, ups)
        self.P, self.L = pts, float(self.s[-1])
        if twist_deg:
            th = (np.radians(twist_deg) * self.s / self.L)[:, None]
            ups = ups * np.cos(th) + np.cross(self.T, ups) * np.sin(th)
        self.U = ups
        self.p0, self.M0 = self._frame(0.0)

    def _frame(self, s):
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
