# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Analytic Solid Sweep (FreeCAD baglantisi). Copyright (c) 2026 Sedat Kuran - MIT License
"""Analitik solid sweep: bilinen govdeler icin zarfi dogrudan matematikle kur, hafif
mesh onizlemesi uret.

Kullanim (FreeCAD Python konsolu). Secim sirasi: once ALET (kati), sonra YOL (kenar /
tel / eskiz):

    import pda_solidsweep as ss
    ss.preview_selection(twist=90)          # hafif mesh onizleme
    ss.cage_selection(twist=90)             # sadece cage satirlari (tel kafes)

Desteklenen govdeler (`recognize`):
  * silindir           (kola kutusu: 2 duzlem kapak + silindirik yuzey)
  * ekstrude prizma    (kutu, ters-T, hac, I, L ... iki paralel kapak + duz yan yuzler)
Egri kenarli profiller poligona cevrilerek desteklenir (yaklasik).

Matematik tamamen pda_solidsweep_math.py icinde ve FreeCAD'siz calisir; bu dosya yalnizca
sekil tanima, yol cikarma ve belge nesnesi uretimini yapar. Turetilisi ve dogrulama:
docs/ANALYTIC_SWEEP.md
"""
import numpy as np
import FreeCAD as App
import Part

import pda_solidsweep_math as M

try:
    import pda_bodysweep as _bs
    guide_points = _bs.guide_points
except Exception:                                    # pda_bodysweep yoksa basit yedek
    def guide_points(edges, start_hint, step=0.25):
        chain = []
        for e in edges:
            n = max(4, int(e.Length / step))
            chain.append(np.array([[p.x, p.y, p.z] for p in e.discretize(n)]))
        pts = np.concatenate([chain[0]] + [c[1:] for c in chain[1:]])
        if np.linalg.norm(pts[-1] - start_hint) < np.linalg.norm(pts[0] - start_hint):
            pts = pts[::-1]
        return pts, []

TOL = 1e-6
V3 = lambda v: np.array([v.x, v.y, v.z])


# =====================================================================  sekil tanima
def _surf_kind(face):
    return face.Surface.__class__.__name__


def _plane_normal(face):
    n = face.normalAt(*face.Surface.parameter(face.Vertexes[0].Point))
    return V3(n) * (1.0 if face.Orientation == "Forward" else -1.0)


def recognize(shape, arc_seg=16):
    """shape -> (Body, Rt, ct, kind)   Body govdenin KENDI cercevesinde (merkezli),
    Rt (3,3) sutunlari o cercevenin dunya eksenleri, ct merkezin dunya konumu.
    Taninmazsa ValueError."""
    faces = shape.Faces
    planes = [f for f in faces if _surf_kind(f) == "Plane"]
    cyls = [f for f in faces if _surf_kind(f) == "Cylinder"]

    # ---- silindir: 2 duzlem kapak + silindirik yan yuzey
    if cyls and len(planes) == 2 and len(faces) == len(cyls) + 2:
        ax = V3(cyls[0].Surface.Axis)
        ax /= np.linalg.norm(ax)
        r = float(cyls[0].Surface.Radius)
        c0 = np.array(planes[0].CenterOfMass)
        c1 = np.array(planes[1].CenterOfMass)
        if abs(np.dot(_plane_normal(planes[0]), ax)) < 0.99:
            raise ValueError("silindir kapaklari eksene dik degil")
        h = float(abs(np.dot(c1 - c0, ax)))
        ct = 0.5 * (c0 + c1)
        e1 = _perp(ax)
        e2 = np.cross(ax, e1)
        body = M.cylinder_body(r, h, nseg=48, axis=2)
        return body, np.column_stack([e1, e2, ax]), ct, "cylinder r=%.3f h=%.3f" % (r, h)

    # ---- ekstrude prizma: iki paralel kapak, geri kalan yan yuzler kapaga dik
    if len(planes) == len(faces) and len(faces) >= 3:
        best = None
        for i in range(len(planes)):
            ni = _plane_normal(planes[i])
            for j in range(i + 1, len(planes)):
                nj = _plane_normal(planes[j])
                if abs(abs(np.dot(ni, nj)) - 1.0) > 1e-4:
                    continue
                if abs(planes[i].Area - planes[j].Area) > 1e-4 * max(planes[i].Area, 1.0):
                    continue
                rest = [planes[k] for k in range(len(planes)) if k not in (i, j)]
                if rest and max(abs(np.dot(_plane_normal(f), ni)) for f in rest) > 1e-4:
                    continue
                if best is None or planes[i].Area > best[2]:
                    best = (i, j, planes[i].Area)
        if best is not None:
            i, j, _ = best
            cap = planes[i]
            ax = _plane_normal(cap)
            ct = 0.5 * (np.array(cap.CenterOfMass) + np.array(planes[j].CenterOfMass))
            thick = float(abs(np.dot(np.array(planes[j].CenterOfMass)
                                     - np.array(cap.CenterOfMass), ax)))
            e1 = _perp(ax)
            e2 = np.cross(ax, e1)
            prof = _wire_profile(cap.OuterWire, ct, e1, e2, arc_seg)
            if len(prof) < 3:
                raise ValueError("kapak profili okunamadi")
            body = M.prism_body(prof, thick / 2.0, axis=0)
            return body, np.column_stack([ax, e1, e2]), ct, "prism %d kenar" % len(prof)

    raise ValueError("bu govde henuz analitik olarak desteklenmiyor "
                     "(silindir ve ekstrude prizma destekleniyor; %d yuz, %d duzlem, %d silindir)"
                     % (len(faces), len(planes), len(cyls)))


def _perp(ax):
    a = np.array([0.0, 0.0, 1.0])
    if abs(np.dot(a, ax)) > 0.9:
        a = np.array([1.0, 0.0, 0.0])
    e = a - ax * np.dot(ax, a)
    return e / np.linalg.norm(e)


def _wire_profile(wire, origin, e1, e2, arc_seg):
    """Kapak telini sirali 2B poligona cevir; egri kenarlar arc_seg parcaya bolunur."""
    pts = []
    for e in wire.OrderedEdges:
        if e.Curve.__class__.__name__ == "Line":
            ps = [e.Vertexes[0].Point, e.Vertexes[-1].Point]
        else:
            ps = e.discretize(max(3, arc_seg))
        if e.Orientation == "Reversed":
            ps = ps[::-1]
        for p in ps[:-1]:
            v = np.array([p.x, p.y, p.z]) - origin
            pts.append((float(np.dot(v, e1)), float(np.dot(v, e2))))
    out = [pts[0]]
    for p in pts[1:]:
        if (p[0] - out[-1][0]) ** 2 + (p[1] - out[-1][1]) ** 2 > 1e-14:
            out.append(p)
    return np.array(out)


# =====================================================================  kurulum
def setup(tool_shape, guide_edges, twist=0.0, mode="follow", step=0.25, poses=None):
    """Alet + yol -> (Motion, Body). Body, poz 0'da aletin SU ANKI yerini birebir verir."""
    start = np.array(tool_shape.CenterOfMass)
    pts, _ = guide_points(list(guide_edges), start, step=step)
    if poses:
        k = max(1, len(pts) // int(poses))
        pts = np.vstack([pts[::k], pts[-1:]])
    motion = M.Motion(pts, twist=twist, mode=mode)
    body, Rt, ct, kind = recognize(tool_shape)
    Q0 = motion.Q[0]
    K = Q0.T @ Rt                                    # govde ekseni -> poz 0 cercevesi
    o = Q0.T @ (ct - motion.R[0])                    # aletin yol basina gore ofseti
    body = M.transform_body(body, K, o)
    App.Console.PrintMessage("Analytic Solid Sweep: %s, %d poz, cevrel yaricap %.3f\n"
                             % (kind, motion.n, body.rho))
    return motion, body


def _selection():
    import FreeCADGui as Gui
    sel = Gui.Selection.getSelectionEx()
    if len(sel) < 2:
        raise ValueError("once ALETI (kati), sonra YOLU (kenar/tel/eskiz) sec")
    tool = sel[0].Object.Shape
    edges = []
    for s in sel[1:]:
        edges.extend(s.SubObjects if s.SubObjects else s.Object.Shape.Edges)
    edges = [e for e in edges if isinstance(e, Part.Edge)] or sel[1].Object.Shape.Edges
    return tool, edges, sel[0].Object.Document


# =====================================================================  cikti
def preview(doc, tool_shape, guide_edges, twist=0.0, mode="follow",
            ncol=48, poses=160, trim=False, name="AnalyticSweepPreview"):
    """Hafif mesh onizleme uretir (Mesh::Feature). Su sizdirmaz kati DEGILDIR.

    trim=False (varsayilan): kirpilan noktalar katinin icinde kaldigi icin disaridan
    gorunmez; kirpmak halkayi acik birakip onizleme yuzeyini taraklar."""
    import Mesh
    motion, body = setup(tool_shape, guide_edges, twist, mode, poses=poses)
    tracks, stat = M.build_tracks(motion, body, ncol=ncol, trim=trim)
    if not tracks:
        raise ValueError("siluet halkasi uretilemedi")
    tris = []
    for tr in tracks:
        V, F = M.cage_to_mesh(dict(rows=tr["rows"], index=tr["index"]),
                              motion, body, caps=(tr is tracks[0]))
        for f in F:
            tris.append([tuple(V[f[0]]), tuple(V[f[1]]), tuple(V[f[2]])])
    m = Mesh.Mesh(tris)
    obj = doc.addObject("Mesh::Feature", name)
    obj.Mesh = m
    doc.recompute()
    App.Console.PrintMessage(
        "  iz: %d, halka/poz %.2f, kirpilan %%%.1f, ucgen %d\n"
        % (stat["ntracks"], stat["loops_per_pose"], 100 * stat["trimmed"], len(tris)))
    if stat["ntracks"] > 1:
        App.Console.PrintWarning(
            "  Govde icbukey: siluet birden fazla halkaya ayriliyor, izler ayri ayri "
            "orulduzu icin onizlemede dikis olabilir.\n")
    return obj


def cage(doc, tool_shape, guide_edges, twist=0.0, mode="follow",
         ncol=48, poses=120, trim=False, name="AnalyticSweepCage"):
    """Sadece cage satirlarini tel olarak koyar - hizli gorsel kontrol icin."""
    motion, body = setup(tool_shape, guide_edges, twist, mode, poses=poses)
    tracks, stat = M.build_tracks(motion, body, ncol=ncol, trim=trim)
    wires = []
    for tr in tracks:
        for row in tr["rows"]:
            pl = [App.Vector(*p) for p in row] + [App.Vector(*row[0])]
            wires.append(Part.makePolygon(pl))
    if not wires:
        raise ValueError("cage satiri uretilemedi")
    obj = doc.addObject("Part::Feature", name)
    obj.Shape = Part.Compound(wires)
    doc.recompute()
    App.Console.PrintMessage("  %d satir, %d iz, kirpilan %%%.1f\n"
                             % (len(wires), stat["ntracks"], 100 * stat["trimmed"]))
    return obj


def preview_selection(**kw):
    tool, edges, doc = _selection()
    return preview(doc, tool, edges, **kw)


def cage_selection(**kw):
    tool, edges, doc = _selection()
    return cage(doc, tool, edges, **kw)
