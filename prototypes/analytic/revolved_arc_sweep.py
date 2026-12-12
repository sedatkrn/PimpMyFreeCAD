# -*- coding: utf-8 -*-
"""Dönel alet + düzlemsel YAY yol (alet eksenine paralel dönme ekseni): iki yönlü kurulum.

Kullanım (FreeCAD içinde, belgede 'Revolve' nesnesi ve eskizi olan dönel alet):
    from revolved_arc_sweep import add_arc_sweep
    add_arc_sweep(doc, R=140.0, L=77.0, side=+1)   # -X'e kıvrılan (merkez x=-R)
    add_arc_sweep(doc, R=140.0, L=77.0, side=-1)   # +X'e kıvrılan (merkez x=+R)

Algoritma: yay alet orijininden +Y yönünde başlar; dönme ekseni +Z, merkez (-side*R,0,0),
açı theta = side*L/R. sweep_revolved_parallel meridyen çokgenini (R-rho <= r <= R+rho)
döndürür ve B(0) u B(theta) ile birleştirir.

DİKKAT: ayna yönü için eksen -Z VERİLMEZ (hacim yanlış çıktı: 451650 yerine ~340188).
Eksen hep +Z, açı negatif verilir. Ölçülen (ters vida başı, R=140, L=77):
  side=+1  V=340187.775  16 yüz  geçerli
  side=-1  V=340131.560  16 yüz  geçerli (-%0.017), taşma 0.000000 mm3
"""
import math
import Part, FreeCAD as App
from revolved_parallel_sweep import sweep_revolved_parallel, place_rot


def add_arc_sweep(doc, R=140.0, L=77.0, side=+1, tool="Revolve", suffix=None):
    rv = doc.getObject(tool); th = side * L / R
    c = (-side * R, 0.0, 0.0)
    U, _ = sweep_revolved_parallel(rv.Shape, doc, rv, c, (0, 0, 1.0), th)
    end = place_rot(rv.Shape, c, (0, 0, 1.0), th)
    a = abs(th)
    arc = Part.ArcOfCircle(Part.Circle(App.Vector(*c), App.Vector(0, 0, 1), R),
                           0.0 if side > 0 else math.pi - a, a if side > 0 else math.pi).toShape()
    sfx = suffix or ("_%s" % ("sol" if side > 0 else "sag"))
    out = {}
    for n, s in (("Yol" + sfx, arc), ("Supurme_TAM" + sfx, U), ("Alet_bitis" + sfx, end)):
        o = doc.addObject("Part::Feature", n); o.Shape = s; out[n] = o
    doc.recompute()
    return U, out
