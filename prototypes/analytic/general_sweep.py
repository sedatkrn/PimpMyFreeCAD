# -*- coding: utf-8 -*-
"""Kabuk-bolme (shell-split) supurme motoru + (HENUZ CALISMAYAN) yol katmani.

== TEK ADIM MOTORU: KANITLANDI ==================================================
Sabit eksen etrafinda donme icin

    V_adim = B  u  revolve(Shell(g<0))  u  revolve(Shell(g>0))

Yuzler once grazing egrisinde (g = v.n = 0) bolunur ki her yarim kabugun
supurulmesi kendi kendini kesmesin. UC parca -> OCC birlesimi saglam.

Olculen (11 Aralik 2026):
  kutu + Z ekseni 30 deg : kapali-form referansa gore  +6.7e-14 %   (0.12 s)
  ters T                 : exact_prism_sweep'e gore    +2.8e-13 %   (0.91 s)
  kola kutusu DIK montaj : 107857.22 ; bagimsiz multiFuse yolu 107857.09 (1e-4 %)
                           -- bu montaj yuz-yuz yontemiyle HIC birlesmiyordu
  on eleme (has_sign_change) tek basina 3.7x ; adim 6-8 s -> 0.9 s

NEDEN KABUK: yuz yuz supurup birlestirmek (7-14 parca) OCC'de CALISMAZ. Parcalar
aletin kendi yuzleriyle birebir cakisan yuzler paylasir; multiFuse tol=1e-4/1e-5/
1e-6/0, kademeli fuse ve dengeli ikili agac -- hepsi ValueError veriyor.

== YOL KATMANI (sweep_path): CALISMIYOR =========================================
Adim hareketinin kurulumu DOGRU dogrulandi: bagil hareket 1e-14, saf-donme
yaklasimi 0.006 mm. Biarc fizibilitesi olculdu -- duzgun spline'larda adim basi
eksenel artik N=8'de 0.001 mm (aletin %0.002'si), yani N=8-16 yetiyor.

AMA:
  * N=4 bir kati uretiyor, dogrulugu TEYIT EDILMEDI
  * N>=8 "OCCError: FuseEdges : Fusion failed" ile dusuyor
  * oteleme dali (duz yol parcalari) YANLIS: hacim N ile zipliyor (+30 %, -31 %),
    sonuc tek kati degil 3 ayri kati
  * yayli profilli alet (karmasik-spline-test / Pad) tek adimda bile
    isValid()=False veriyor

UYARI -- OLCUM TUZAGI: bu katilarda `tool.cut(V).Volume` ile tasma olcmek
GUVENILIR DEGIL; boolean basarisiz olunca aleti OLDUGU GIBI geri donduruyor ve
tasma tam aletin hacmi cikiyor (yanlis alarm). Nokta ornekli isInside testi
dogrusu ama cok yavas -- ve GUI thread'inde CALISTIRILMAMALI, FreeCAD'i kilitler.
"""
import math, time
import numpy as np
import FreeCAD as App, Part
import BOPTools.SplitAPI as SA


# --------------------------------------------------------------- grazing alani
def g_at(face, u, v, velfun):
    P = face.valueAt(float(u), float(v))
    N = face.normalAt(float(u), float(v))
    nn = np.array([N.x, N.y, N.z])
    if face.Orientation == "Reversed":
        nn = -nn
    return float(velfun(np.array([P.x, P.y, P.z])) @ nn)


def g_grid(face, velfun, nu, nv):
    u0, u1, v0, v1 = face.ParameterRange
    U = np.linspace(u0, u1, nu); V = np.linspace(v0, v1, nv)
    G = np.zeros((nu, nv)); M = np.zeros((nu, nv), bool)
    for i, u in enumerate(U):
        for j, v in enumerate(V):
            try:
                M[i, j] = face.isPartOfDomain(float(u), float(v))
                G[i, j] = g_at(face, u, v, velfun)
            except Exception:
                M[i, j] = False
    return U, V, G, M


def has_sign_change(face, velfun, nu=12, nv=8):
    """Ucuz on eleme: kaba izgarada isaret degisiyor mu?"""
    U, V, G, M = g_grid(face, velfun, nu, nv)
    if not M.any():
        return True            # karar veremedik, ince izgaraya birak
    g = G[M]
    return bool((g < -1e-9).any() and (g > 1e-9).any())


def marching(U, V, G, M):
    segs = []; nu, nv = G.shape
    def ip(a, b, ga, gb):
        t = ga / (ga - gb); return a + t * (b - a)
    for i in range(nu - 1):
        for j in range(nv - 1):
            if not (M[i, j] and M[i+1, j] and M[i, j+1] and M[i+1, j+1]):
                continue
            cs = [(U[i], V[j], G[i, j]), (U[i+1], V[j], G[i+1, j]),
                  (U[i+1], V[j+1], G[i+1, j+1]), (U[i], V[j+1], G[i, j+1])]
            pts = []
            for k in range(4):
                (ua, va, ga) = cs[k]; (ub, vb, gb) = cs[(k+1) % 4]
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


def split_face(face, velfun, nu=48, nv=24, ext=0.15, prescreen=True):
    """Yuzu grazing egrisinde bol. Egri uclari yuzun sinirini gececek sekilde uzatilir."""
    if prescreen and not has_sign_change(face, velfun):
        return [face], "degisim yok"
    U, V, G, M = g_grid(face, velfun, nu, nv)
    segs = marching(U, V, G, M)
    if not segs: return [face], "kontur yok"
    chs = [ch for ch in chain(segs) if len(ch) >= 3]
    if not chs: return [face], "kontur kisa"
    u0, u1, v0, v1 = face.ParameterRange
    diag = math.hypot(u1-u0, v1-v0); edges = []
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
        return (fs if len(fs) > 1 else [face]), "%d->%d" % (len(chs), len(fs))
    except Exception as ex:
        return [face], "slice %s" % type(ex).__name__


def pt_on_face(f):
    """Yuz UZERINDE gercek nokta. CenterOfMass egri yuzde yuzeyde DEGILDIR."""
    try: return f.distToShape(Part.Vertex(f.CenterOfMass))[1][0][0]
    except Exception: return f.Vertexes[0].Point


def classify(solid, velfun, **kw):
    neg = []; pos = []; zer = []
    for f in solid.Faces:
        for s in split_face(f, velfun, **kw)[0]:
            P = pt_on_face(s); p = np.array([P.x, P.y, P.z])
            try:
                u, v = s.Surface.parameter(P)
                N = np.array(s.normalAt(u, v))
                if s.Orientation == "Reversed": N = -N
            except Exception:
                continue
            g = float(velfun(p) @ N)
            (neg if g < -1e-7 else (pos if g > 1e-7 else zer)).append(s)
    return neg, pos, zer


# ------------------------------------------------------------------- adimlar
def step_rot(solid, c, d, theta, **kw):
    dn = np.asarray(d, float); dn = dn/np.linalg.norm(dn); c = np.asarray(c, float)
    velfun = lambda p: np.cross(dn, p - c)
    neg, pos, _ = classify(solid, velfun, **kw)
    parts = [solid.copy()]
    for grp in (neg, pos):
        if not grp: continue
        try:
            r = Part.Shell(grp).revolve(App.Vector(*c), App.Vector(*dn), math.degrees(theta))
            if (not r.isNull()) and r.Volume > 1e-9: parts.append(r)
        except Exception:
            pass
    return parts


def step_trans(solid, v, **kw):
    v = np.asarray(v, float)
    velfun = lambda p: v
    neg, pos, _ = classify(solid, velfun, **kw)
    parts = [solid.copy()]
    for grp in (neg, pos):
        if not grp: continue
        try:
            r = Part.Shell(grp).extrude(App.Vector(*v))
            if (not r.isNull()) and r.Volume > 1e-9: parts.append(r)
        except Exception:
            pass
    return parts


def unite(parts, tol=1e-6):
    if len(parts) == 1: return parts[0]
    r = parts[0].multiFuse(parts[1:], tol)
    if r.isNull(): return None
    r = r.removeSplitter()
    if len(r.Solids) > 1:
        o = r.Solids[0]
        for z in r.Solids[1:]: o = o.fuse(z)
        r = o.removeSplitter()
    return r


def _pl2mat(pl):
    m = pl.Rotation.toMatrix()
    return (np.array([[m.A11,m.A12,m.A13],[m.A21,m.A22,m.A23],[m.A31,m.A32,m.A33]]),
            np.array([pl.Base.x, pl.Base.y, pl.Base.z]))


def sweep_path(tool, pf, N, tol=1e-6, log=None, **kw):
    """pf: pda_bodysweep_raytraced.PathFrames.  Donen (kati, bilgi).

    ONEMLI: butun adimlarin parcalarini TEK multiFuse'a vermek OCC'de coker
    (N=4'te bile "Null shape"). Her adim kendi icinde 3 parcayla birlestirilir,
    sonra adim KATILARI kademeli olarak birlestirilir.
    """
    pl0 = pf.placement(0); base = pl0.inverse().multiply(tool.Placement)
    ss = np.linspace(0, pf.L, N+1); solids = []; nrot = ntr = 0; nfail = 0
    for i in range(N):
        B = tool.copy(); B.Placement = pf.placement(float(ss[i])).multiply(base)
        R0, t0 = _pl2mat(pf.placement(float(ss[i])))
        R1, t1 = _pl2mat(pf.placement(float(ss[i+1])))
        Rr = R1 @ R0.T; tr = t1 - Rr @ t0
        ang = math.acos(max(-1.0, min(1.0, (np.trace(Rr)-1)/2)))
        if ang < 1e-6:
            parts = step_trans(B, tr, **kw); ntr += 1; kind = "oteleme"
        else:
            ax = np.array([Rr[2,1]-Rr[1,2], Rr[0,2]-Rr[2,0], Rr[1,0]-Rr[0,1]])
            ax = ax/np.linalg.norm(ax)
            cfix, *_ = np.linalg.lstsq(np.eye(3)-Rr, tr, rcond=None)
            parts = step_rot(B, cfix, ax, ang, **kw); nrot += 1; kind = "donme"
        Vi = unite(parts, tol)
        if Vi is None or Vi.isNull():
            nfail += 1
            if log: log("    adim %d/%d %s: BIRLESMEDI (parca=%d)" % (i+1, N, kind, len(parts)))
            continue
        solids.append(Vi)
        if log: log("    adim %d/%d %s V=%.2f gecerli=%s" % (i+1, N, kind, Vi.Volume, Vi.isValid()))
    if not solids:
        return None, {"donme": nrot, "oteleme": ntr, "adim_hata": nfail}
    acc = solids[0]
    for k, s in enumerate(solids[1:], 1):
        done = False
        for t in (tol, 1e-5, 1e-4):
            try:
                r = acc.fuse(s, t) if t != tol else acc.fuse(s)
                if (not r.isNull()) and r.Volume >= acc.Volume - 1e-6:
                    acc = r; done = True; break   # removeSplitter SON'a birakilir
            except Exception:
                pass
        if not done:
            nfail += 1
            if log: log("    adim %d birlestirilemedi" % (k+1))
    if len(acc.Solids) > 1:
        o = acc.Solids[0]
        for z in acc.Solids[1:]:
            o = o.fuse(z)
        acc = o
    try:
        acc = acc.removeSplitter()
    except Exception:
        pass          # kozmetik; basarisiz olursa ham hali kullanilir
    return acc, {"donme": nrot, "oteleme": ntr, "adim_hata": nfail, "adim_kati": len(solids)}
