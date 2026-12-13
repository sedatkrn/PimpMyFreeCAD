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


# =====================================================================  donel govde
def revolve_from_shape(shape, ns=26):
    """Donel (torna) govdeyi tani ve profilini KESIN olarak cikar.

    Govde, ekseni iceren bir duzlemle dilimlenir; r >= 0 tarafindaki Line / Circle
    kenarlari profil parcalarina ('L' / 'A') cevrilir ve bir zincire dizilir.
    Doner: (Revolve, Rt, ct)  --  Rt sutunlari (e1, e2, eksen), ct eksen noktasi."""
    sol = shape.Solids[0] if shape.Solids else shape
    ax = apt = None
    for f in sol.Faces:
        S = f.Surface
        if S.__class__.__name__ in ("Cylinder", "Toroid"):
            ax = V3(S.Axis); apt = np.array([S.Center.x, S.Center.y, S.Center.z])
            break
    if ax is None:
        raise ValueError("donel yuzey bulunamadi (silindir/torus yok)")
    ax = ax / np.linalg.norm(ax)
    if ax[2] < 0 or (abs(ax[2]) < 1e-9 and ax[0] < 0):
        ax = -ax
    for f in sol.Faces:                                  # butun donel yuzeyler es eksenli mi
        S = f.Surface
        if S.__class__.__name__ in ("Cylinder", "Toroid"):
            if abs(abs(V3(S.Axis) @ ax) - 1.0) > 1e-6:
                raise ValueError("donel yuzeyler ayni eksende degil")
    e1 = _perp(ax); e2 = np.cross(ax, e1)
    rz = lambda P: np.array([float((np.array([P.x, P.y, P.z]) - apt) @ e1),
                             float((np.array([P.x, P.y, P.z]) - apt) @ ax)])
    raw = []
    for w in sol.slice(App.Vector(*e2), float(apt @ e2)):
        for e in w.Edges:
            a, b = rz(e.Vertexes[0].Point), rz(e.Vertexes[-1].Point)
            k = e.Curve.__class__.__name__
            if k == "Line":
                if a[0] < -TOL and b[0] < -TOL:
                    continue
                if a[0] < 0 or b[0] < 0:                 # ekseni gecen kenari r=0'da kirp
                    tpar = a[0] / (a[0] - b[0]); m = a + tpar * (b - a); m[0] = 0.0
                    a, b = (m, b) if a[0] < 0 else (a, m)
                raw.append(("L", tuple(a), tuple(b)))
            elif k == "Circle":
                if a[0] < -TOL or b[0] < -TOL:
                    continue
                c = rz(App.Vector(e.Curve.Center)); mid = rz(e.discretize(3)[1])
                a0 = np.arctan2(a[1]-c[1], a[0]-c[0]); a1 = np.arctan2(b[1]-c[1], b[0]-c[0])
                am = np.arctan2(mid[1]-c[1], mid[0]-c[0])
                ccw = ((am - a0) % (2*np.pi)) < ((a1 - a0) % (2*np.pi))
                raw.append(("A", tuple(a), tuple(b), tuple(c), bool(ccw)))
            else:
                raise ValueError("profilde desteklenmeyen kenar: %s" % k)
    if not raw:
        raise ValueError("profil cikarilamadi")
    ends = lambda s: (np.array(s[1]), np.array(s[2]))
    flip = lambda s: ("L", s[2], s[1]) if s[0] == "L" else ("A", s[2], s[1], s[3], not s[4])
    start = None                                          # r=0'daki en kucuk z'den basla
    for i, sg in enumerate(raw):
        for j, P in enumerate(ends(sg)):
            if abs(P[0]) < TOL and (start is None or P[1] < ends(raw[start[0]])[start[1]][1]):
                start = (i, j)
    if start is None:
        start = (0, 0)
    chain = [raw[start[0]] if start[1] == 0 else flip(raw[start[0]])]
    used = {start[0]}
    while len(used) < len(raw):
        cur = ends(chain[-1])[1]; nxt = None
        for i, sg in enumerate(raw):
            if i in used:
                continue
            A, B = ends(sg)
            if np.linalg.norm(A - cur) < 1e-6: nxt = (i, sg); break
            if np.linalg.norm(B - cur) < 1e-6: nxt = (i, flip(sg)); break
        if nxt is None:
            break
        used.add(nxt[0]); chain.append(nxt[1])
    rev = M.Revolve(chain, axis=2, ns=ns)
    P = rev._at(chain[len(chain) // 2], [0.5])[0]         # normal disa mi bakiyor
    pw = apt + P[1] * ax + P[0] * e1
    if sol.isInside(App.Vector(*(pw + 1e-3 * rev.rho * (P[2] * e1 + P[3] * ax))), 1e-7, True):
        raise ValueError("profil normalleri ice bakiyor (zincir yonu ters)")
    return rev, np.column_stack([e1, e2, ax]), apt


def setup_any(tool_shape, guide_edges, twist=0.0, mode="follow", step=0.4, poses=None):
    """Alet + yol -> (body, Rp, Qp, t, w).  Govde silindir/prizma ya da DONEL olabilir.
    Poz 0'da alet su anki yerindedir."""
    try:
        body, Rt, ct, kind = recognize(tool_shape)
    except ValueError:
        body, Rt, ct = revolve_from_shape(tool_shape)
        kind = "revolve (%d profil parcasi)" % len(body.segs)
    pts, _ = guide_points(list(guide_edges), ct, step=step)
    if poses:
        k = max(1, len(pts) // int(poses)); pts = np.vstack([pts[::k], pts[-1:]])
    mo = M.Motion(pts, twist=twist, mode=mode)
    K = mo.Q[0].T @ Rt
    o = mo.Q[0].T @ (ct - mo.R[0])
    Rp = mo.R + np.einsum('kij,j->ki', mo.Q, o)
    Qp = np.einsum('kij,jl->kil', mo.Q, K)
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(Rp, axis=0), axis=1))])
    dR = np.gradient(Rp, s, axis=0); dQ = np.gradient(Qp, s, axis=0)
    OM = np.einsum('kij,klj->kil', dQ, Qp)
    om = np.stack([OM[:, 2, 1], OM[:, 0, 2], OM[:, 1, 0]], axis=1)
    t = np.einsum('kji,kj->ki', Qp, dR); w = np.einsum('kji,kj->ki', Qp, om)
    App.Console.PrintMessage("Analytic Solid Sweep: %s, %d poz, cevrel yaricap %.2f\n"
                             % (kind, len(Rp), body.rho))
    return body, Rp, Qp, t, w


def _loops(body, t, w, labels=False):
    try:
        return body.silhouette(t, w, labels=labels)
    except TypeError:
        return M.silhouette_loops(body, t, w)


def curves(doc, tool_shape, guide_edges, twist=0.0, mode="follow", poses=120,
           base="Analitik_Kesit"):
    """Her poz icin siluet egrilerini koyar: kapali olanlar ve ACIK olanlar ayri ayri.
    Acik egriler zorla kapatilmaz - kapatmak zarfi boydan boya kesen sahte bir kiris
    birakir (dejenere yuzlerde siluet gercekten acik yaylardan olusur)."""
    body, Rp, Qp, t, w = setup_any(tool_shape, guide_edges, twist, mode, poses=poses)
    cl, op = [], []
    for i in range(len(Rp)):
        for L in _loops(body, t[i], w[i]):
            W = Rp[i] + L @ Qp[i].T
            if len(W) < 3:
                continue
            pl = [App.Vector(*p) for p in W]
            (cl if M.loop_is_closed(W, 1e-6 * body.rho) else op).append(Part.makePolygon(pl))
    out = []
    for nm, shp, col in ((base + "_Kapali", cl, (0.10, 0.95, 0.35)),
                         (base + "_Acik", op, (1.0, 0.55, 0.0))):
        if doc.getObject(nm):
            doc.removeObject(nm)
        if not shp:
            continue
        o = doc.addObject("Part::Feature", nm); o.Shape = Part.Compound(shp)
        o.ViewObject.LineColor = col; o.ViewObject.LineWidth = 2
        out.append(o)
    doc.recompute()
    App.Console.PrintMessage("  kapali %d, acik %d egri\n" % (len(cl), len(op)))
    return out


def corner_tracks(doc, tool_shape, guide_edges, twist=0.0, mode="follow", poses=120,
                  base="Analitik_KoseIzi"):
    """Kose izleri: yamalarin boyuna sinirlari. Her iz ayri renkte konur."""
    body, Rp, Qp, t, w = setup_any(tool_shape, guide_edges, twist, mode, poses=poses)
    poselist = [(i, Rp[i], Qp[i], t[i], w[i]) for i in range(len(Rp))]
    trk = M.build_corner_tracks(body, poselist)
    pal = [(1.0,0.25,0.25),(0.25,0.95,0.4),(0.3,0.6,1.0),(1.0,0.8,0.1),(0.9,0.3,0.9),
           (0.1,0.9,0.9),(1.0,0.55,0.1),(0.6,1.0,0.3),(0.7,0.5,1.0),(0.95,0.95,0.95)]
    for o in list(doc.Objects):
        if o.Name.startswith(base):
            doc.removeObject(o.Name)
    grp = {}
    for j, tr in enumerate(trk):
        grp.setdefault(j % len(pal), []).append(
            Part.makePolygon([App.Vector(*p) for p in tr["pts"]]))
    objs = []
    for ci, wires in grp.items():
        o = doc.addObject("Part::Feature", "%s_%d" % (base, ci))
        o.Shape = Part.Compound(wires)
        o.ViewObject.LineColor = pal[ci]; o.ViewObject.LineWidth = 3
        objs.append(o)
    doc.recompute()
    uz = [len(d["index"]) for d in trk]
    App.Console.PrintMessage("  %d kose izi, uzunluk medyan %d / en uzun %d poz\n"
                             % (len(trk), int(np.median(uz)) if uz else 0, max(uz) if uz else 0))
    return objs, trk


def curves_selection(**kw):
    tool, edges, doc = _selection()
    return curves(doc, tool, edges, **kw)


def tracks_selection(**kw):
    tool, edges, doc = _selection()
    return corner_tracks(doc, tool, edges, **kw)


# =====================================================================  BRep
def _ring_order(patches, tol=1e-9, min_common=5):
    """Yamalari halkalara zincirle: bir yamanin SON sutunu = sonrakinin ILK sutunu."""
    n = len(patches)
    nxt = {}
    for a in range(n):
        ia = patches[a]["index"]; A = patches[a]["rows"][:, -1, :]
        for b in range(n):
            if b == a:
                continue
            ib = patches[b]["index"]
            comm = sorted(set(ia) & set(ib))
            if len(comm) < min_common:
                continue
            ja = [ia.index(x) for x in comm]; jb = [ib.index(x) for x in comm]
            if float(np.linalg.norm(A[ja] - patches[b]["rows"][jb, 0, :], axis=1).max()) < tol:
                nxt[a] = b
                break
    rings, seen = [], set()
    for a in range(n):
        if a in seen or a not in nxt:
            continue
        r = [a]; seen.add(a); c = nxt[a]
        while c != a and c not in seen:
            r.append(c); seen.add(c); c = nxt.get(c, a)
        if c == a:
            rings.append(r)
    return rings


def _pose_matrix(Rp, Qp, i):
    Q, R = Qp[i], Rp[i]
    return App.Matrix(Q[0][0], Q[0][1], Q[0][2], R[0],
                      Q[1][0], Q[1][1], Q[1][2], R[1],
                      Q[2][0], Q[2][1], Q[2][2], R[2], 0, 0, 0, 1)


def cap_faces(tool_shape, Rp, Qp, t, w, i, i0, loops, trailing):
    """Uc kapagi: aletin KENDI yuzeyi, siluet egrileriyle bolunup isaret testiyle secilir.

    trailing=True  -> n.(t + w x p) < 0  olan parca (baslangic kapagi)
    trailing=False -> > 0 olan parca      (bitis kapagi)

    Dolgu yuzeyle (makeFilledFace) kapatmak YANLIS: siluet halkasi duzlemsel olmadigi
    icin dolgu yuzeyi balon gibi sisiyor ve uclarda tuhaf cikintilar olusuyor."""
    import BOPTools.SplitAPI as SA
    wires = []
    for L in loops:
        pl = [App.Vector(*p) for p in L] + [App.Vector(*L[0])]
        wires.append(Part.makePolygon(pl))
    mat = _pose_matrix(Rp, Qp, i).multiply(_pose_matrix(Rp, Qp, i0).inverse())
    sh = tool_shape.transformGeometry(mat)
    eps = 1e-3 * max(sh.BoundBox.DiagonalLength, 1.0)
    keep = []
    for f in SA.slice(sh, wires, "Split").Faces:
        c = f.CenterOfMass
        cv = np.array([c.x, c.y, c.z])
        nrm = np.array(list(f.normalAt(*f.Surface.parameter(c))))
        # DIS normali adim atarak belirle: f.Orientation bolunmus yuzlerde guvenilir
        # degil ve isareti ters okununca iki uc kapagi AYNA olmuyor (olculen 3/12
        # yerine dogrusu 5/10).
        if sh.isInside(App.Vector(*(cv + eps * nrm)), 1e-7, True):
            nrm = -nrm
        pb = (cv - Rp[i]) @ Qp[i]
        nb = nrm @ Qp[i]
        if (float(nb @ (t[i] + np.cross(w[i], pb))) < 0) == trailing:
            keep.append(f)
    return keep


def solid(doc, tool_shape, guide_edges, twist=0.0, mode="follow", poses=60, ncol=10,
          name="Analitik_Kati"):
    """Zarftan BRep: yamalar -> halkalar -> ruled loft yan kabuk + aletin kendi uc kapaklari.

    DURUM (bkz. docs/ANALYTIC_SWEEP.md):
      * yan kabuk ve uc kapaklar dogru cikiyor
      * kabuk HENUZ KAPANMIYOR: FreeCAD ayri kabuklari dikmiyor, ayrica birden fazla
        halka varsa yan yuzeyler birbirini kesiyor ve kesisme egrisinden kirpilip tek
        kabuga indirilmeleri gerekiyor
    """
    body, Rp, Qp, t, w = setup_any(tool_shape, guide_edges, twist, mode, poses=poses)
    # ILK ve SON pozu da hesaba kat: atlanirsa supurme yolun ucuna ulasmaz
    # (olculen: baslangicta 11.9 mm, bitiste 1.7 mm eksik kaliyordu).
    plist = [(i, Rp[i], Qp[i], t[i], w[i]) for i in range(len(Rp))]
    pa = M.build_patches(body, plist, ncol=ncol)
    rings = _ring_order(pa)
    if not rings:
        raise ValueError("halka kurulamadi")
    common = sorted(set.intersection(*[set(pa[k]["index"]) for r in rings for k in r]))
    if len(common) < 3:
        raise ValueError("halkalarin ortak poz araligi cok kisa")

    def loop_pts(ring, i):
        pts = []
        for k in ring:
            pts.extend(pa[k]["rows"][pa[k]["index"].index(i)][:-1])   # son nokta sonrakinin ilki
        return pts

    lateral = []
    for r in rings:
        wires = [Part.makePolygon([App.Vector(*p) for p in loop_pts(r, i)]
                                  + [App.Vector(*loop_pts(r, i)[0])]) for i in common]
        lateral.append(Part.makeLoft(wires, False, True))
    i0, i1 = common[0], common[-1]
    c0 = cap_faces(tool_shape, Rp, Qp, t, w, i0, 0, [loop_pts(r, i0) for r in rings], True)
    c1 = cap_faces(tool_shape, Rp, Qp, t, w, i1, 0, [loop_pts(r, i1) for r in rings], False)
    allf = [f for s in lateral for f in s.Faces] + c0 + c1
    sh = Part.Shell(allf)
    free = [e for e in sh.Edges if len(sh.ancestorsOfType(e, Part.Face)) < 2]
    App.Console.PrintMessage(
        "  %d yama -> %d halka, yan yuz %s, kapak %d+%d, kabuk yuz %d, kapali=%s, serbest kenar %d\n"
        % (len(pa), len(rings), [len(s.Faces) for s in lateral], len(c0), len(c1),
           len(sh.Faces), sh.isClosed(), len(free)))
    if doc.getObject(name):
        doc.removeObject(name)
    o = doc.addObject("Part::Feature", name)
    if sh.isClosed():
        s = Part.Solid(sh)
        o.Shape = s
        App.Console.PrintMessage("  KATI gecerli=%s hacim=%.1f\n" % (s.isValid(), s.Volume))
    else:
        o.Shape = Part.Compound(allf)
        App.Console.PrintWarning("  kabuk kapanmadi, sonuc yuz kumesi olarak konuldu\n")
    o.ViewObject.ShapeColor = (0.45, 0.65, 0.85)
    doc.recompute()
    return o


def solid_selection(**kw):
    tool, edges, doc = _selection()
    return solid(doc, tool, edges, **kw)
