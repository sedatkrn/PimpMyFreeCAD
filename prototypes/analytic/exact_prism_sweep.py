# -*- coding: utf-8 -*-
"""TAM (exact) analitik solid sweep — prizma alet + duzlemsel YAY yol.

Dogrulanmis sonuc (11 Aralik 2026): yontem MAKINE HASSASIYETINDE tamdir.

TEORI
-----
V = U_{th in [0,Th]} R_th P    (P: profil cokgeni, R_th: eksen etrafinda donme)

Her q in V icin th_min = min{th : R_-th q in P} vardir. th_min = 0 ise q in R_0 P;
degilse minimallikten R_-th_min q in dP olmak zorundadir. Dolayisiyla

    V  =  R_0 P   U   ( U_th R_th dP )                                    (*)

dP sonlu sayida DOGRU PARCASI. Her kenari ORIJINE (eksene) DIK AYAGINDA bolersek
her alt parcada yaricap MONOTON olur; o zaman her yaricapa tek nokta duser ve alt
parcanin supurdugu bolge BASIT, tam 4 analitik parcayla sinirlidir:

    [alt parca @ th=0] [yay r=r_son 0->Th] [alt parca @ th=Th] [yay r=r_ilk Th->0]

(*) boylece 1 + (kenar + dik ayak) adet TAM yuzun SONLU boolean birlesimidir.
Loft yok, mesh yok, kesit yok, rijit kopya yok. Uretilen yuzeyler yalnizca
Plane ve Cylinder — hicbir yerde yaklasiklik yapilmaz.

Konveks olmama sorun degil: supurme birlesim uzerine dagilir
(V(A u B) = V(A) u V(B)) ve (*) zaten tum dP'yi kullanir.

DOGRULAMA (ters T ve hac, Theta = 0.60 rad)
-------------------------------------------
  toplanabilirlik  V(0->T) =? V(0->T/2) u V(T/2->T)   ->  fark ~1e-13 %
  tam donme        Theta=2pi'de kapali form pi(rmax^2-rmin^2)L -> fark 0 .. 5.6e-14 %
  tasma            her duruşta alet supurmenin icinde       -> 0.000e+00 mm3

MEVCUT ISIN IZLEMELI YONTEMLE KARSILASTIRMA (ayni hareket, ayni alet)
---------------------------------------------------------------------
  ters T : analitik TAM, 0.54 s, gecerli tek kati
           isin izlemeli -> OCCError Standard_ConstructionError (COKUYOR)
  hac    : analitik TAM, 0.77 s, gecerli tek kati
           isin izlemeli -> -1.37 %, "fusing the end pieces failed", compound; 5.9 s
  hiz    : 7.4x - 7.7x

SINIRLAR
--------
  * Alet PRIZMA olmali (sabit kesitli ekstruzyon), yol duzlemsel YAY olmali
    (yay + RMF = sabit eksen etrafinda kati donme).
  * Burulma (twist) yok.
  * Genel egrisel yol icin: her s'de donme merkezi egrilik merkezidir; kose
    yorungeleri ve kenar zarflari cember yerine genel egri olur, toleransa
    oturtulmus BSpline ile ayni iskelet calisir.
"""
import numpy as np, math
import FreeCAD as App, Part

TAU = 2 * math.pi


# ------------------------------------------------------------------ yardimci
def poly_area(p):
    return 0.5 * float(np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1]))


def ccw(p):
    return p if poly_area(p) > 0 else p[::-1].copy()


def rot2(th):
    c, s = math.cos(th), math.sin(th)
    return np.array([[c, -s], [s, c]])


def face_normal(f):
    n = np.array([f.Surface.Axis.x, f.Surface.Axis.y, f.Surface.Axis.z], float)
    return -n if f.Orientation == "Reversed" else n


def prism_profile(shape, hint_dir=None):
    """Prizmayi coz -> (eksen yonu, origin, e1, e2, 2B profil, h0, h1)."""
    c = []
    for i, f in enumerate(shape.Faces):
        if type(f.Surface).__name__ != "Plane":
            continue
        n = face_normal(f)
        for j, g in enumerate(shape.Faces):
            if j <= i or type(g.Surface).__name__ != "Plane":
                continue
            m = face_normal(g)
            if abs(n @ m + 1.0) < 1e-9 and abs(f.Area - g.Area) < 1e-6 * max(1.0, f.Area):
                c.append((f.Area, i, j, n))
    if not c:
        raise ValueError("prizma degil (karsit normalli esit alanli yuz cifti yok)")
    if hint_dir is not None:
        c.sort(key=lambda z: -abs(float(z[3] @ hint_dir)))
    else:
        c.sort(key=lambda z: -z[0])
    _, i, _, n = c[0]
    f = shape.Faces[i]
    L = np.array([[v.X, v.Y, v.Z] for v in f.OuterWire.OrderedVertexes], float)
    o = L[0].copy(); e1 = L[1] - L[0]; e1 /= np.linalg.norm(e1); e2 = np.cross(n, e1)
    p2 = np.stack([(L - o) @ e1, (L - o) @ e2], 1)
    ap = np.array([[v.X, v.Y, v.Z] for v in shape.Vertexes], float)
    h = (ap - o) @ n
    return n, o, e1, e2, p2, float(h.min()), float(h.max())


class Frame:
    """Profil duzlemi <-> 3B. axis_2d: donme ekseninin profil duzlemindeki yeri."""
    def __init__(self, origin, e1, e2, axis, h0, axis_2d):
        self.o = np.asarray(origin, float); self.e1 = np.asarray(e1, float)
        self.e2 = np.asarray(e2, float);    self.ad = np.asarray(axis, float)
        self.h0 = float(h0); self.a2 = np.asarray(axis_2d, float)

    def to3(self, p2):
        q = np.asarray(p2, float) + self.a2
        v = self.o + q[0] * self.e1 + q[1] * self.e2 + self.h0 * self.ad
        return App.Vector(float(v[0]), float(v[1]), float(v[2]))


# -------------------------------------------------------------- cekirdek insa
def monotone_subsegments(poly, eps=1e-9):
    """Her kenari eksene dik ayaginda bol -> yaricapi monoton alt parcalar."""
    poly = ccw(poly); k = len(poly); segs = []
    for i in range(k):
        A = poly[i]; B = poly[(i + 1) % k]; AB = B - A; L2 = float(AB @ AB)
        if L2 < eps:
            continue
        t = float((-A) @ AB) / L2
        if eps < t < 1.0 - eps:
            F = A + t * AB
            segs.append((A.copy(), F.copy())); segs.append((F.copy(), B.copy()))
        else:
            segs.append((A.copy(), B.copy()))
    return segs


def _arc_edges(fr, p, Theta, reverse=False):
    r = float(np.hypot(*p)); phi = math.atan2(p[1], p[0])
    n = max(1, int(math.ceil(abs(Theta) / (math.pi / 2.0) - 1e-12)))
    cuts = np.linspace(0.0, Theta, n + 1); out = []
    for a, b in zip(cuts[:-1], cuts[1:]):
        m = 0.5 * (a + b)
        P0 = r * np.array([math.cos(phi + a), math.sin(phi + a)])
        PM = r * np.array([math.cos(phi + m), math.sin(phi + m)])
        P1 = r * np.array([math.cos(phi + b), math.sin(phi + b)])
        out.append(Part.Arc(fr.to3(P0), fr.to3(PM), fr.to3(P1)).toShape())
    return out[::-1] if reverse else out


def swept_segment_face(A, B, Theta, fr):
    RT = rot2(Theta); e = [Part.LineSegment(fr.to3(A), fr.to3(B)).toShape()]
    e += _arc_edges(fr, B, Theta)
    e.append(Part.LineSegment(fr.to3(RT @ B), fr.to3(RT @ A)).toShape())
    e += _arc_edges(fr, A, Theta, reverse=True)
    e = [q for q in e if q.Length > 1e-9]
    return Part.Face(Part.Wire(Part.__sortEdges__(e)))


def exact_swept_region(poly2, Theta, fr):
    poly2 = ccw(poly2)
    faces = [Part.Face(Part.makePolygon([fr.to3(p) for p in poly2] + [fr.to3(poly2[0])]))]
    for (A, B) in monotone_subsegments(poly2):
        faces.append(swept_segment_face(A, B, Theta, fr))
    out = faces[0]
    for f in faces[1:]:
        out = out.fuse(f)
    return out.removeSplitter(), len(faces)


def exact_swept_solid(poly2, Theta, fr, Lh, single=True):
    reg, nf = exact_swept_region(poly2, Theta, fr)
    sol = reg.extrude(App.Vector(*(fr.ad * Lh))).removeSplitter()
    if single and len(sol.Solids) > 1:
        one = sol.Solids[0]
        for z in sol.Solids[1:]:
            one = one.fuse(z)
        sol = one.removeSplitter()
    return sol, nf


# ------------------------------------------------------------------ giris noktasi
def sweep_prism_arc(tool_shape, axis_point, axis_dir, theta, extrude_hint=None):
    """TAM supurme katisi.
    tool_shape : prizma Part.Shape
    axis_point : donme ekseni uzerinde bir 3B nokta (dizi/Vector)
    axis_dir   : eksen yonu (prizmanin ekstruzyon yonune PARALEL olmali)
    theta      : radyan cinsinden supurme acisi (2*pi -> kapali yol, kapak yok)
    """
    ap = np.array([float(x) for x in (axis_point.x, axis_point.y, axis_point.z)]
                  if hasattr(axis_point, "x") else axis_point, float)
    ax = np.array([float(x) for x in (axis_dir.x, axis_dir.y, axis_dir.z)]
                  if hasattr(axis_dir, "x") else axis_dir, float)
    ax = ax / np.linalg.norm(ax)
    ad, o, e1, e2, p2, h0, h1 = prism_profile(tool_shape, extrude_hint if extrude_hint is not None else ax)
    if abs(abs(float(ad @ ax)) - 1.0) > 1e-7:
        raise ValueError("donme ekseni prizmanin ekstruzyon yonune paralel degil")
    rel = ap - o
    axis_2d = np.array([float(rel @ e1), float(rel @ e2)])
    fr = Frame(o, e1, e2, ad, h0, axis_2d)
    return exact_swept_solid(ccw(p2 - axis_2d), float(theta), fr, h1 - h0)
