# -*- coding: utf-8 -*-
"""TAM analitik solid sweep: DONEL alet + supurme ekseni aletin kendi eksenine PARALEL.

Neden ayri bir yol: genel yontem (V = B u U_F revolve(F)) bu sekillerde cokuyor,
cunku her yuzun supurdugu kati aletin kendi yuzleriyle BIREBIR CAKISAN yuzler
paylasiyor ve OCC bu 7+ parcali birlesimi hicbir toleransla yapamiyor
(multiFuse 1e-4/1e-5/1e-6/0, kademeli fuse, dengeli agac -> hepsi ValueError).

Indirgeme: supurme ekseni aletin devir eksenine paralelse, her yukseklikteki
kesit bir DAIREDIR. Supurme hacminin meridyeni bu yuzden basitce

        R - rho(z)  <=  r  <=  R + rho(z)

poligonudur (R = eksenler arasi uzaklik, rho(z) = aletin o yukseklikteki yaricapi).
Dolayisiyla

        V  =  revolve(meridyen poligonu, Theta)  u  B(0)  u  B(Theta)

Uc parca. Prizma yonteminin ("exact_prism_sweep.py") birebir donel karsiligi.

Olculen (11 Aralik 2026, Theta = 0.60 rad):
  kola kutusu    V=106900.991  0.18 s  gecerli tek kati, 16 yuz
                 tasma = 0.000000 mm3 ; Monte Carlo 106767.9+-126.3 -> +0.125 %
                 toplanabilirlik +2.9e-3 %
  ters vida basi V=301774.416  0.19 s  gecerli tek kati, 16 yuz
                 tasma = 0.000000 mm3 ; Monte Carlo 301396.0+-479.6 -> +0.126 %
                 toplanabilirlik +2.5e-4 %
  Iki sekilde de MC sapmasi ayni yonde/buyuklukte: MC'nin aci izgarasindan gelen
  bilinen ALTTAN tahmini, yontemin hatasi degil. Tasmanin TAM sifir olmasi asil kanit.

SINIR: prizmadaki gibi makine hassasiyetinde DEGIL. Sonuctaki 5 yuz BSplineSurface
olarak cikiyor; boolean bazi yuzleri yeniden yaklasikliyor. Bandi ve kapaklari
fuse'a hic sokmadan dogrudan dikmek bunu duzeltir (yapilacak).

GECERLILIK: montajin uygun olup olmadigi sweep_theory.theta_on_face ile ONCEDEN
olculur. Paralel montajda her iki alette de theta > 0 (0/3046 ve 0/3104 negatif),
yani ayristirilabilir. DIK montajda duz uc yuzunde theta < 0 cikiyor; orada bu
yontem gecerli degil, {theta<=0} bolgesinin cikarilmasi gerekir.
"""
import math
import numpy as np
import FreeCAD as App, Part


def rodr(ax, a):
    ax = np.asarray(ax, float); ax = ax / np.linalg.norm(ax)
    K = np.array([[0,-ax[2],ax[1]],[ax[2],0,-ax[0]],[-ax[1],ax[0],0]])
    return np.eye(3) + math.sin(a)*K + (1-math.cos(a))*(K@K)


def place_rot(shape, c, d, ang):
    Rm = rodr(d, ang); off = np.asarray(c, float) - Rm @ np.asarray(c, float)
    m = App.Matrix(Rm[0,0],Rm[0,1],Rm[0,2],off[0], Rm[1,0],Rm[1,1],Rm[1,2],off[1],
                   Rm[2,0],Rm[2,1],Rm[2,2],off[2], 0,0,0,1)
    return shape.copy().transformGeometry(m)


def meridian_poly(doc, revobj):
    """Donel aletin meridyen cokgeni (r, z); r = kendi devir eksenine uzaklik."""
    sk = [o for o in doc.Objects if o.TypeId == 'Sketcher::SketchObject'][0]
    tax = np.array([revobj.Axis.x, revobj.Axis.y, revobj.Axis.z], float)
    tax /= np.linalg.norm(tax)
    tb = np.array([revobj.Base.x, revobj.Base.y, revobj.Base.z], float)
    pl = sk.Placement; seq = []
    for g in sk.Geometry:
        if g.TypeId == 'Part::GeomLineSegment':
            for p in (g.StartPoint, g.EndPoint):
                w = pl.multVec(App.Vector(p.x, p.y, p.z))
                v = np.array([w.x, w.y, w.z]) - tb
                z = float(v @ tax); r = float(np.linalg.norm(v - z*tax))
                seq.append((r, z))
    poly = []
    for p in seq:
        if not poly or abs(p[0]-poly[-1][0]) > 1e-9 or abs(p[1]-poly[-1][1]) > 1e-9:
            poly.append(p)
    if abs(poly[0][0]-poly[-1][0]) < 1e-9 and abs(poly[0][1]-poly[-1][1]) < 1e-9:
        poly = poly[:-1]
    return np.array(poly), tax, tb


def outer_profile(poly):
    """Eksen (r=0) parcasini atip dis profili sirali don."""
    n = len(poly); onax = [i for i in range(n) if abs(poly[i][0]) < 1e-9]
    if len(onax) < 2:
        return poly.copy()
    best = None
    for a in onax:
        for b in onax:
            if a == b: continue
            ch = []; i = a
            while True:
                i = (i+1) % n
                if i == b: break
                ch.append(poly[i])
            if all(p[0] > 1e-9 for p in ch) and (best is None or len(ch) > len(best[2])):
                best = (a, b, ch)
    a, b, ch = best
    return np.array([poly[a]] + ch + [poly[b]])


def sweep_revolved_parallel(shape, doc, revobj, axis_point, axis_dir, theta, tol=1e-6):
    """V = revolve(meridyen bolgesi, theta) u B(0) u B(theta).  Donen: (kati, R)."""
    c = np.array([float(x) for x in axis_point], float)
    d = np.array([float(x) for x in axis_dir], float); d /= np.linalg.norm(d)
    poly, tax, tb = meridian_poly(doc, revobj)
    if abs(abs(float(tax @ d)) - 1.0) > 1e-7:
        raise ValueError("supurme ekseni aletin devir eksenine paralel degil")
    ax_off = tb - c; zoff = float(ax_off @ d); radial = ax_off - zoff*d
    R = float(np.linalg.norm(radial)); u1 = radial / R
    prof = outer_profile(poly)
    pts = [(R+r, z) for (r, z) in prof] + [(R-r, z) for (r, z) in prof][::-1]
    reg = [pts[0]]
    for p in pts[1:]:
        if abs(p[0]-reg[-1][0]) > 1e-9 or abs(p[1]-reg[-1][1]) > 1e-9:
            reg.append(p)
    if abs(reg[0][0]-reg[-1][0]) < 1e-9 and abs(reg[0][1]-reg[-1][1]) < 1e-9:
        reg = reg[:-1]
    P3 = [App.Vector(*(c + rr*u1 + (zz+zoff)*d)) for (rr, zz) in reg]
    band = Part.Face(Part.makePolygon(P3 + [P3[0]])).revolve(
        App.Vector(*c), App.Vector(*d), math.degrees(theta))
    U = band.multiFuse([shape.copy(), place_rot(shape, c, d, theta)], tol).removeSplitter()
    if len(U.Solids) > 1:
        o = U.Solids[0]
        for z in U.Solids[1:]:
            o = o.fuse(z)
        U = o.removeSplitter()
    return U, R
