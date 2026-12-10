# -*- coding: utf-8 -*-
"""Analytic (closed-form) solid sweep of a REVOLVED tool along a 3-D path.

Prototype for the `solidsweep-math` line of work (see docs/ANALYTIC_SWEEP_NOTES.md, section 19).

Idea
----
* The tool is a solid of revolution. Its axis is the world Z axis through the START point of
  the path; the profile is a polyline of (w, r) points (w = distance along the axis measured
  from the path start point, r = radius).
* The tool is carried along the path with a rotation-minimising frame (RMF): the pose at s=0
  is the tool exactly as drawn, no twist is added afterwards.
* For every profile segment (a cone / cylinder) the envelope condition  n . v = 0  reduces to
      A cos(th) + B sin(th) + C = 0
  (th = angle around the tool axis). Two roots per (s, u) are obtained in closed form: no
  Newton, no ODE integration, no sampling-step dependence.   See `grazing_roots`.
* A single frustum (one cone + its two end discs) is convex, so its sweep is a SIMPLE sweep and
  needs no trimming. Its swept solid has exactly 8 faces:
      2 flank sheets (contact curves of the cone),
      2 rim sweeps (top rim front arc, bottom rim back arc: edge contact),
      2 cap halves of the cone (start: g<=0 half, end: g>=0 half),
      2 end discs (top disc at the start pose, bottom disc at the end pose).
* A NON-convex tool (hourglass) is split into frusta that overlap slightly past the concave
  vertices (the extension lies inside the neighbouring frustum, so the union is unchanged).
  The union of the swept frusta is the swept tool; OCCT's fuse does the trimming of the
  concave crease. Overlap instead of touching avoids coincident faces in the boolean.

Limitations (honest list)
-------------------------
* only concave inner vertices between segments are supported (convex junctions raise
  ValueError) - needs merging of convex neighbours into one piece;
* path folding (curvature radius < tool radius) is only warned about, not solved;
* the tool has to be star-shaped around its axis, r(w) >= 0 single valued, no apex cones.

Usage inside FreeCAD (see tests/validate_hourglass_sweep.py):
    import pda_bodysweep_revolve as rv
    solid = rv.sweep_revolved(path_edge, [(0,0),(0,110),(60,74),(120,110),(120,0)])
"""
import numpy as np

# --------------------------------------------------------------------------- path + frame
def sample_path(edge, n=6001):
    """Arclength-uniform samples of a FreeCAD edge: P (n,3), T (n,3) unit tangent, s (n,)."""
    from scipy.interpolate import CubicSpline
    us = np.linspace(edge.FirstParameter, edge.LastParameter, n)
    P0 = np.array([list(edge.valueAt(u)) for u in us])
    S0 = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P0, axis=0), axis=1))]
    L = S0[-1]
    s = np.linspace(0.0, L, n)
    cs = CubicSpline(S0, P0)
    P = cs(s)
    T = cs(s, 1)
    T /= np.linalg.norm(T, axis=1)[:, None]
    return P, T, s


def rmf_frames(P, T, s, F0=None):
    """Rotation-minimising propagation (double reflection) of the tool frame.

    F[i] rows = tool axes (e1, e2, a) expressed in world coordinates at sample i.
    W[i]   = angular velocity (RMF:  omega = T x dT/ds)."""
    n = len(s)
    F = np.zeros((n, 3, 3))
    F[0] = np.eye(3) if F0 is None else F0
    for i in range(n - 1):
        v1 = P[i + 1] - P[i]
        c1 = v1 @ v1
        tL = T[i] - 2.0 / c1 * (v1 @ T[i]) * v1
        v2 = T[i + 1] - tL
        c2 = v2 @ v2
        FL = F[i] - 2.0 / c1 * np.outer(F[i] @ v1, v1)
        F[i + 1] = FL - 2.0 / c2 * np.outer(FL @ v2, v2) if c2 > 1e-30 else FL
    dT = np.gradient(T, s, axis=0)
    W = np.cross(T, dT)
    kappa = np.linalg.norm(dT, axis=1)
    return F, W, kappa


# --------------------------------------------------------------------------- closed form
def grazing_roots(F, W, T, i, w, r, wp, rp):
    """Two grazing angles at sample i for a cone point (w, r) with profile slope (wp, rp).

    n . v = e_r.(wp*Pv - K*(a x om)) - rp*(a.Pv),   K = wp*w + rp*r
          = A cos(th) + B sin(th) + C
    Returns (th0, th1) = p0 + d, p0 - d  (g > 0 for th between th1 and th0)."""
    e1, e2, a = F[i]
    Pv = T[i]
    aw = np.cross(a, W[i])
    K = wp * w + rp * r
    A = wp * (e1 @ Pv) - K * (e1 @ aw)
    B = wp * (e2 @ Pv) - K * (e2 @ aw)
    C = -rp * (a @ Pv)
    R = np.hypot(A, B)
    if R < 1e-12 or abs(C) >= R:
        return None
    p0 = np.arctan2(B, A)
    d = np.arccos(-C / R)
    return p0 + d, p0 - d


# --------------------------------------------------------------------------- one frustum
def sweep_frustum(P, T, s, F, W, w_lo, r_lo, w_hi, r_hi, n_s=301, n_u=9, n_t=29, tol=0.01):
    """Closed swept solid (8 faces) of the convex frustum (w_lo,r_lo)-(w_hi,r_hi)."""
    import Part
    import FreeCAD as App
    V = lambda p: App.Vector(float(p[0]), float(p[1]), float(p[2]))
    n = len(s)
    KS = np.round(np.linspace(0, n - 1, n_s)).astype(int)
    wp, rp = w_hi - w_lo, r_hi - r_lo

    def roots(i, u):
        w, r = w_lo + wp * u, r_lo + rp * u
        th = grazing_roots(F, W, T, i, w, r, wp, rp)
        if th is None:
            raise ValueError("no grazing roots (tool axis parallel to motion?) at s=%.1f" % s[i])
        return w, r, th

    def Q(i, w, r, th):
        e1, e2, a = F[i]
        return P[i] + w * a + r * (np.cos(th) * e1 + np.sin(th) * e2)

    def surf(G):
        b = Part.BSplineSurface()
        b.interpolate([[V(p) for p in row] for row in G])
        return b.toShape()

    ul = np.linspace(0, 1, n_u)
    tl = np.linspace(0, 1, n_t)
    faces = []
    def flank(k):
        G = []
        for i in KS:
            row = []
            for u in ul:
                w, r, th = roots(i, u)
                row.append(Q(i, w, r, th[k]))
            G.append(row)
        return G
    faces.append(surf(flank(0)))                                 # flank sheets
    faces.append(surf(flank(1)))

    def arcs(u, mode):
        G = []
        for i in KS:
            w, r, th = roots(i, u)
            a, b = (th[1], th[0]) if mode == 'front' else (th[0], th[1] + 2 * np.pi)
            G.append([Q(i, w, r, a + (b - a) * t) for t in tl])
        return G
    faces.append(surf(arcs(1.0, 'front')))                       # top rim front arc sweep
    faces.append(surf(arcs(0.0, 'back')))                        # bottom rim back arc sweep

    def patch(i, which):
        G = []
        for u in ul:
            w, r, th = roots(i, u)
            a, b = (th[0], th[1] + 2 * np.pi) if which == 'start' else (th[1], th[0])
            G.append([Q(i, w, r, a + (b - a) * t) for t in tl])
        return G
    faces.append(surf(patch(0, 'start')))                        # start cap: back half of cone
    faces.append(surf(patch(n - 1, 'end')))                      # end cap: front half of cone

    def disc(i, w, r, u_rim):                                    # split at the roots so edges match
        _, _, th = roots(i, u_rim)
        c = P[i] + w * F[i, 2]
        circ = Part.Circle()
        circ.Center, circ.Axis, circ.XAxis, circ.Radius = V(c), V(F[i, 2]), V(F[i, 0]), r
        e_a = Part.ArcOfCircle(circ, th[1], th[0]).toShape()
        e_b = Part.ArcOfCircle(circ, th[0], th[1] + 2 * np.pi).toShape()
        return Part.Face(Part.Wire([e_a, e_b]))
    faces.append(disc(0, w_hi, r_hi, 1.0))                       # start cap: top disc
    faces.append(disc(n - 1, w_lo, r_lo, 0.0))                   # end cap: bottom disc

    comp = Part.Compound(faces)
    comp.sewShape(tol)
    sh = comp.Shells
    if len(sh) != 1 or not sh[0].isClosed():
        raise RuntimeError("frustum sweep: shell not closed (tol=%g)" % tol)
    return Part.Solid(sh[0])


# --------------------------------------------------------------------------- whole tool
def split_profile(profile, overlap=10.0):
    """profile = [(0,0),(0,r0),...,(wN,rN),(wN,0)] closed polyline: axis, rim, ..., rim, axis.
    Returns frusta [(w_lo,r_lo,w_hi,r_hi)], extended by `overlap` past concave inner vertices."""
    pts = [tuple(map(float, p)) for p in profile[1:-1]]          # drop the two axis points
    segs = list(zip(pts[:-1], pts[1:]))
    out = []
    for j, ((w0, r0), (w1, r1)) in enumerate(segs):
        dw, dr = w1 - w0, r1 - r0
        ext_lo = ext_hi = 0.0
        if j > 0:
            pw, pr = segs[j - 1][1][0] - segs[j - 1][0][0], segs[j - 1][1][1] - segs[j - 1][0][1]
            if pw * dr - pr * dw <= 0:                          # convex (or flat) junction
                raise ValueError("convex junction at vertex %d is not supported yet" % j)
            ext_lo = overlap
        if j < len(segs) - 1:
            nw, nr = segs[j + 1][1][0] - segs[j + 1][0][0], segs[j + 1][1][1] - segs[j + 1][0][1]
            if dw * nr - dr * nw <= 0:
                raise ValueError("convex junction at vertex %d is not supported yet" % (j + 1))
            ext_hi = overlap
        L = np.hypot(dw, dr)
        ux, uy = dw / L, dr / L
        out.append((w0 - ext_lo * ux, r0 - ext_lo * uy, w1 + ext_hi * ux, r1 + ext_hi * uy))
    return out


def sweep_revolved(path_edge, profile, overlap=10.0, n_s=301, n_path=6001):
    """Swept solid of a revolved tool along `path_edge` (FreeCAD edge)."""
    P, T, s = sample_path(path_edge, n_path)
    F, W, kappa = rmf_frames(P, T, s)
    rmax = max(r for _, r in profile)
    if 1.0 / kappa.max() < rmax:
        import FreeCAD as App
        App.Console.PrintWarning("path curvature radius %.1f < tool radius %.1f: folding possible\n"
                                 % (1.0 / kappa.max(), rmax))
    sol = None
    for fr in split_profile(profile, overlap):
        so = sweep_frustum(P, T, s, F, W, *fr, n_s=n_s)
        sol = so if sol is None else sol.fuse(so)
    return sol.removeSplitter() if sol is not None else None
