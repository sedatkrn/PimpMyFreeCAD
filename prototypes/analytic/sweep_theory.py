# -*- coding: utf-8 -*-
"""Adsul-Machchhar-Sohoni "Local and Global Analysis of Parametric Solid Sweeps"
cercevesinin saf-donme hali icin arac kutusu.

  f(u,v,t) = <A(t)N(u,v), V(u,v,t)>        (grazing / huni fonksiyonu)
  SAF DONMEDE f, t'den BAGIMSIZ:  f(u,v) = <N, d x (S-c)>   => f_t = 0
  theta = n*f_u + m*f_v - f_t ,  V = n*S_u + m*S_v          (Tanim 33)
  Teorem 34: huni uzerinde her yerde theta>0 -> sweep AYRISTIRILABILIR
             bir yerde theta<0        -> AYRISTIRILAMAZ
  Lemma 38 : theta=0  <=>  temas kumesinde cusp-tekilligi
"""
import numpy as np, math
import FreeCAD as App, Part
import BOPTools.SplitAPI as SA


# ------------------------------------------------------------- temel alanlar
def surf_data(f, u, v, c, d):
    S = np.array(f.valueAt(float(u), float(v)))
    Su = np.array(f.Surface.getDN(float(u), float(v), 1, 0))
    Sv = np.array(f.Surface.getDN(float(u), float(v), 0, 1))
    N = np.array(f.normalAt(float(u), float(v)))
    if f.Orientation == "Reversed":
        N = -N
    V = np.cross(d, S - c)
    return S, Su, Sv, N, V


def gfun(f, u, v, c, d):
    S, Su, Sv, N, V = surf_data(f, u, v, c, d)
    return float(N @ V)


def theta_at(f, u, v, c, d, h=1e-5):
    S, Su, Sv, N, V = surf_data(f, u, v, c, d)
    G = np.array([[Su @ Su, Su @ Sv], [Sv @ Su, Sv @ Sv]])
    rhs = np.array([Su @ V, Sv @ V])
    try:
        n, m = np.linalg.solve(G, rhs)
    except Exception:
        return None, None
    res = np.linalg.norm(V - (n * Su + m * Sv)) / max(1e-12, np.linalg.norm(V))
    gu = (gfun(f, u + h, v, c, d) - gfun(f, u - h, v, c, d)) / (2 * h)
    gv = (gfun(f, u, v + h, c, d) - gfun(f, u, v - h, c, d)) / (2 * h)
    return float(n * gu + m * gv), float(res)


# --------------------------------------------------------- huni (f=0) konturu
def g_grid(face, c, d, nu, nv):
    u0, u1, v0, v1 = face.ParameterRange
    U = np.linspace(u0, u1, nu); V = np.linspace(v0, v1, nv)
    G = np.zeros((nu, nv)); M = np.zeros((nu, nv), bool)
    for i, u in enumerate(U):
        for j, v in enumerate(V):
            try:
                M[i, j] = face.isPartOfDomain(float(u), float(v))
                G[i, j] = gfun(face, u, v, c, d)
            except Exception:
                M[i, j] = False
    return U, V, G, M


def marching(U, V, G, M):
    segs = []; nu, nv = G.shape
    def ip(a, b, ga, gb):
        t = ga / (ga - gb); return a + t * (b - a)
    for i in range(nu - 1):
        for j in range(nv - 1):
            if not (M[i, j] and M[i + 1, j] and M[i, j + 1] and M[i + 1, j + 1]):
                continue
            cs = [(U[i], V[j], G[i, j]), (U[i + 1], V[j], G[i + 1, j]),
                  (U[i + 1], V[j + 1], G[i + 1, j + 1]), (U[i], V[j + 1], G[i, j + 1])]
            pts = []
            for k in range(4):
                (ua, va, ga) = cs[k]; (ub, vb, gb) = cs[(k + 1) % 4]
                if ga == 0: pts.append((ua, va))
                elif ga * gb < 0: pts.append((ip(ua, ub, ga, gb), ip(va, vb, ga, gb)))
            if len(pts) >= 2: segs.append((pts[0], pts[1]))
    return segs


def chain(segs, tol=1e-7):
    segs = list(segs); out = []
    while segs:
        a, b = segs.pop(0); ch = [a, b]; moved = True
        while moved:
            moved = False
            for k, (p, q) in enumerate(segs):
                if abs(p[0]-ch[-1][0])<tol and abs(p[1]-ch[-1][1])<tol: ch.append(q); segs.pop(k); moved=True; break
                if abs(q[0]-ch[-1][0])<tol and abs(q[1]-ch[-1][1])<tol: ch.append(p); segs.pop(k); moved=True; break
                if abs(p[0]-ch[0][0])<tol and abs(p[1]-ch[0][1])<tol: ch.insert(0,q); segs.pop(k); moved=True; break
                if abs(q[0]-ch[0][0])<tol and abs(q[1]-ch[0][1])<tol: ch.insert(0,p); segs.pop(k); moved=True; break
        out.append(ch)
    return out


def theta_on_face(face, c, d, nu=70, nv=30):
    U, V, G, M = g_grid(face, c, d, nu, nv)
    vals = []
    for (p, q) in marching(U, V, G, M):
        u = 0.5 * (p[0] + q[0]); v = 0.5 * (p[1] + q[1])
        th, res = theta_at(face, u, v, c, d)
        if th is not None and res is not None and res < 1e-3:
            vals.append(th)
    return np.array(vals)


def split_face_grazing(face, c, d, nu=90, nv=40, ext=0.15):
    """Yuzu grazing egrisinde bol; egri uclari yuzun SINIRINI gececek sekilde uzatilir."""
    U, V, G, M = g_grid(face, c, d, nu, nv)
    segs = marching(U, V, G, M)
    if not segs: return [face], "kontur yok"
    chs = [ch for ch in chain(segs) if len(ch) >= 3]
    if not chs: return [face], "kontur kisa"
    u0, u1, v0, v1 = face.ParameterRange
    diag = math.hypot(u1 - u0, v1 - v0)
    edges = []
    for ch in chs:
        pts = [ch[0]]
        for p in ch[1:]:
            if abs(p[0]-pts[-1][0])>1e-9 or abs(p[1]-pts[-1][1])>1e-9: pts.append(p)
        if len(pts) < 3: continue
        step = max(1, len(pts)//60); pts = pts[::step]
        closed = (abs(pts[0][0]-pts[-1][0])<1e-7 and abs(pts[0][1]-pts[-1][1])<1e-7)
        if not closed:
            def ex(a, b):
                vx, vy = a[0]-b[0], a[1]-b[1]; L = math.hypot(vx, vy)
                if L < 1e-12: return a
                s = ext*diag/L; return (a[0]+vx*s, a[1]+vy*s)
            pts = [ex(pts[0], pts[1])] + pts + [ex(pts[-1], pts[-2])]
        try:
            bs = Part.Geom2d.BSplineCurve2d()
            bs.interpolate([App.Base.Vector2d(u, v) for u, v in pts])
            edges.append(bs.toShape(face.Surface))
        except Exception:
            pass
    if not edges: return [face], "egri kurulamadi"
    try:
        fs = SA.slice(face, edges, 'Split').Faces
        return (fs if len(fs) > 1 else [face]), "%d kontur -> %d parca" % (len(chs), len(fs))
    except Exception as ex:
        return [face], "slice HATA %s" % type(ex).__name__


# ----------------------------------------------------------------- yardimci
def rodr(ax, a):
    ax = ax/np.linalg.norm(ax)
    K = np.array([[0,-ax[2],ax[1]],[ax[2],0,-ax[0]],[-ax[1],ax[0],0]])
    return np.eye(3)+math.sin(a)*K+(1-math.cos(a))*(K@K)


def place_rot(shape, c, d, ang):
    R = rodr(d, ang); off = c - R@c
    m = App.Matrix(R[0,0],R[0,1],R[0,2],off[0], R[1,0],R[1,1],R[1,2],off[1],
                   R[2,0],R[2,1],R[2,2],off[2], 0,0,0,1)
    return shape.copy().transformGeometry(m)


DOCS = {"ters T":        ("/home/sedat/BodySweepProto/ters_t.FCStd", "Extrude"),
        "hac":           ("/home/sedat/BodySweepProto/haç_cross_bar.FCStd", "Extrude"),
        "ters vida basi":("/home/sedat/BodySweepProto/ters-vida _ basi.FCStd", "Revolve"),
        "kola kutusu":   ("/home/sedat/BodySweepProto/kola -kutusu-23.FCStd", "Revolve")}


def load(lab):
    import os
    path, objn = DOCS[lab]
    doc = None
    for d in App.listDocuments().values():
        if d.FileName == path: doc = d; break
    if doc is None: doc = App.openDocument(path)
    sh = doc.getObject(objn).Shape
    bb = sh.BoundBox
    ctr = np.array([bb.Center.x, bb.Center.y, bb.Center.z])
    span = max(bb.XLength, bb.YLength, bb.ZLength)
    if objn == "Extrude":
        ex = doc.getObject(objn); ad = np.array([ex.Dir.x, ex.Dir.y, ex.Dir.z], float)
        ad /= np.linalg.norm(ad)
    else:
        ad = np.array([0., 1., 0.])
    c = ctr.copy()
    # donme eksenini sekilden uzakta, ad'ye paralel konumlandir
    k = int(np.argmax(np.abs(ad)))
    off_axis = [0, 1, 2]; off_axis.remove(k)
    c[off_axis[1]] -= 1.6 * span
    return doc, sh, c, ad
