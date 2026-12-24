# -*- coding: utf-8 -*-
# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Body Sweep (work in progress, no toolbar command yet). Copyright (c) 2026 Sedat Kuran - MIT License
"""Body sweep: sweep a convex solid tool along a guide and cut a target, in one go.

The swept envelope is built directly (exact sections perpendicular to the path -> corner tracks -> B-spline
strip faces), not as a boolean of many tool copies. In FreeCAD select, in this order: tool solid, guide
(edges / wire / sketch), target solid, [optional] support face (the tool stays normal to it), then:

    from freecad.PimpMyFreeCAD import bodysweep; bodysweep.run_selection()

Needs numpy, scipy and shapely. Every step is logged to log_file() (in FreeCAD's per-user cache folder) and kept
in LAST_LOG; the last result dict is kept in LAST_RESULT, for inspection from the Python console.
"""
import os
import tempfile
import time
import numpy as np
import FreeCAD as App, Part
from .i18n import translate

LAST_LOG = []           # son calismanin gunlugu (konsoldan incelemek icin; eskiden builtins._bslog)
LAST_RESULT = None      # son calismanin sonuc sozlugu (eskiden builtins._BS)


def log_file():
    """Gunluk dosyasi kullanicinin kendi FreeCAD onbellek klasorunde: paylasilan /tmp'de sabit adli dosya baska bir
    kullanicinin onceden actigi bir dosyaya ya da baglantiya yazmaya yol acabilirdi."""
    try:
        base = App.getUserCachePath()
    except Exception:
        base = None
    if not base or not os.path.isdir(base):
        base = tempfile.mkdtemp(prefix="pimpmyfreecad_")      # yalniz bu kullanicinin okuyabildigi yeni klasor
    folder = os.path.join(base, "PimpMyFreeCAD")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "bodysweep_log.txt")


# ----------------------------------------------------------------- geometry inputs
def guide_points(edges, start_hint, step=0.25):
    """Ordered points of a chain of edges, starting at the end nearest start_hint,
    plus the path lengths where its pieces meet (curvature may jump there)."""
    edges = list(edges)
    V = lambda v: np.array([v.X, v.Y, v.Z])
    ends = [V(e.Vertexes[0]) for e in edges] + [V(e.Vertexes[-1]) for e in edges]
    cur = min(ends, key=lambda p: np.linalg.norm(p - start_hint))
    chain, breaks, acc = [], [], 0.0
    while edges:
        nxt = None
        for e in edges:
            a, b = V(e.Vertexes[0]), V(e.Vertexes[-1])
            if np.linalg.norm(a - cur) < 1e-4:
                nxt = (e, False, b); break
            if np.linalg.norm(b - cur) < 1e-4:
                nxt = (e, True, a); break
        if nxt is None:
            break
        e, rev, cur = nxt; edges.remove(e)
        ps = np.array([[p.x, p.y, p.z] for p in e.discretize(max(4, int(e.Length / step)))])
        chain.append(ps[::-1] if rev else ps)
        acc += e.Length; breaks.append(acc)
    if edges:
        raise ValueError(translate("PimpMyFreeCAD", "Body Sweep (Exact): the path edges do not form a single chain"))
    pts = np.concatenate([chain[0]] + [c[1:] for c in chain[1:]])
    breaks = breaks[:-1]
    if np.linalg.norm(pts[0] - pts[-1]) < 1e-4:            # closed path: it starts at the tool, not at the joint
        d = np.linalg.norm(pts - start_hint, axis=1)
        k = int(d.argmin())
        if d[0] - d[k] > 0.05 * acc:
            s0 = float(np.linalg.norm(np.diff(pts[:k + 1], axis=0), axis=1).sum())
            pts = np.concatenate([pts[k:], pts[1:k + 1]])
            breaks = sorted([(b - s0) % acc for b in breaks] + [acc - s0])
    return pts, breaks


def surface_ups(face, pts):
    ups = []
    for p in pts:
        u, v = face.Surface.parameter(App.Vector(*p))
        n = face.normalAt(u, v); ups.append((n.x, n.y, n.z))
    return np.array(ups)


def rmf_ups(pts, tg, up0=None):
    """Yolu takip et: donmeyi en aza indiren cerceve (cift yansima, Wang 2008). Baslangicta yukari yon dunya Z (yol
    oradan dikeyse X), sonra yol boyunca burulmadan tasinir: Frenet gibi duz kisimda tanimsiz kalmaz, egrilik yon
    degistirince ters donmez."""
    if up0 is None:
        up0 = np.array([0, 0, 1.0])
        if np.linalg.norm(np.cross(tg[0], up0)) < 1e-3:
            up0 = np.array([1.0, 0, 0])
    r = up0 - tg[0] * (tg[0] @ up0)
    r /= np.linalg.norm(r)
    out = np.zeros_like(pts)
    out[0] = r
    for i in range(len(pts) - 1):
        v1 = pts[i + 1] - pts[i]
        c1 = v1 @ v1
        if c1 < 1e-24:
            out[i + 1] = r
            continue
        rL = r - (2 / c1) * (v1 @ r) * v1
        tL = tg[i] - (2 / c1) * (v1 @ tg[i]) * v1
        v2 = tg[i + 1] - tL
        c2 = v2 @ v2
        r = rL - (2 / c2) * (v2 @ rL) * v2 if c2 > 1e-24 else rL
        r = r - tg[i + 1] * (tg[i + 1] @ r)
        r /= np.linalg.norm(r)
        out[i + 1] = r
    return out


def min_turn_radius(pts, ups=None):
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
    tg = np.gradient(pts, s, axis=0); tg /= np.linalg.norm(tg, axis=1, keepdims=True)
    dt = np.gradient(tg, s, axis=0)
    if ups is not None:                     # bend within the support surface only
        dt = dt - ups * np.sum(dt * ups, axis=1, keepdims=True)
    k = np.linalg.norm(dt, axis=1)[3:-3]
    return 1.0 / max(k.max(), 1e-12)


def mesh_volume(s, tol=0.05):
    v, t = s.tessellate(tol)
    V = np.array([(p.x, p.y, p.z) for p in v]); T = np.array(t)
    a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    return np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6


def _matrix(A, b):
    return App.Matrix(A[0, 0], A[0, 1], A[0, 2], b[0], A[1, 0], A[1, 1], A[1, 2], b[1],
                      A[2, 0], A[2, 1], A[2, 2], b[2], 0, 0, 0, 1)


def halfspace(P, n, S):
    n = n / np.linalg.norm(n); a = np.cross(n, [0, 0, 1.0])
    if np.linalg.norm(a) < 1e-6:
        a = np.cross(n, [1.0, 0, 0])
    a /= np.linalg.norm(a); b = np.cross(n, a); o = P - a * S / 2 - b * S / 2
    bx = Part.makeBox(S, S, S); bx.transformShape(_matrix(np.c_[n, a, b], o)); return bx


def _shape(x):
    return x.Shape if hasattr(x, "Shape") else x


def _solid(x):
    """A single solid from an object / shape (compounds of one solid are unwrapped)."""
    s = _shape(x)
    if s.ShapeType != "Solid":
        if len(s.Solids) != 1:
            raise ValueError(translate("PimpMyFreeCAD", "Body Sweep (Exact): the tool must be a single solid"))
        s = s.Solids[0]
    return s


# ---------------------------------------------------------------------- main
class Cancelled(Exception):
    pass


def _one_piece(sw, tool, Vl, start, breaks, sec_tol, fit_tol, min_strip, min_track_len, workers, log, edges=()):
    """The swept solid without any boolean: exact sections between the two shadow caps, sides that start on the
    caps' own outline (bodysweep_ends)."""
    from . import bodysweep_sections as es
    from . import bodysweep_brep as bb
    from . import bodysweep_ends as be
    from . import bodysweep_raytraced as rt
    p0, M0 = start
    L = sw.path.L
    local = tool.copy()
    local.transformShape(_matrix(M0.T, -M0.T @ p0))
    size = float(np.ptp(Vl, axis=0).max())
    st = np.linspace(0.0, L, max(200, int(L / 0.25)))
    PM = [sw.path.at(x) for x in st]
    poses = be.Poses(st, [q[0] for q in PM], [q[1] for q in PM])
    b = be.ball(poses, L, local, edges)
    if b is not None:
        return b
    faces = [rt.shadow_cap(local, end, size, log)[0] for end in (False, True)]
    if not faces[0] or not faces[1]:
        raise be.EndError("no usable cap")
    gap = 0.03 * size
    c0, c1 = be.Cap(faces[0], size), be.Cap(faces[1], size)
    lo = c0.X[:, 0].max() + gap
    hi = L + c1.X[:, 0].min() - gap
    feats = be.outline_features(c0, c1, size)
    if hi - lo < 4 * gap:
        raise be.EndError("the path is too short")
    env = es.build_envelope_adaptive(sw, tol=sec_tol, fixed=breaks, span=(lo, hi), ramp0=2 * gap, features=feats, ds_min=max(0.1, min(0.25, L / 2000)),
                                     seg_step=min(1.0, size / 12.0), min_strip=min_strip, min_track_len=min_track_len,
                                     log=log, workers=workers)
    m = env["m"]
    bounds = [int(x) for x in np.r_[0, np.cumsum(m)[:-1]]]
    return be.finish(bb, poses, L, local, faces, env["rings"], np.array([S["s"] for S in env["secs"]]), bounds,
                     be.Hull(local), size, fit_tol, breaks, log, feats)


def run(doc, tool, guide, target=None, support=None, commit=None, fit_tol=0.01, min_strip=1.0,
        min_track_len=10.0, twist_deg=0.0, result_name="BodySweepResult", show=True,
        verify=True, adaptive=True, sec_tol=0.01, fuzzy=0.05, workers=None, orient="z", progress=None,
        cancel=None):
    """tool / target: objects or shapes; guide: object, shape or list of edges;
    support: a face (or object whose first face is used) the tool stays normal to;
    workers: threads for the exact sections (default cpu count - 2; 1 = serial);
    fuzzy: boolean fuzzy value (mm) gluing the tube end caps to the exact end pieces;
    twist_deg: total roll of the tool about the path tangent, spread evenly over the
    path length (a Draft polar array along its own axis is such a screw motion).
    orient: "z" (the tool's up stays toward world Z), "path" (follows the path with a rotation-minimizing frame;
    works on vertical and 3D paths) - a support face overrides both.
    progress(text): called with every log line; cancel: threading.Event, stops the run (out["error"] = "cancelled").
    Without a target the result is the swept solid itself."""
    from . import bodysweep_sections as es
    from . import bodysweep_brep as bb
    global LAST_RESULT
    log = LAST_LOG
    del log[:]
    logf = open(log_file(), "w", encoding="utf-8")
    T0 = time.time()
    def L_(s):
        line = "%5.1fs %s" % (time.time() - T0, s); log.append(line); logf.write(line + "\n"); logf.flush()
        if progress is not None:
            progress(s)
        if cancel is not None and cancel.is_set():
            raise Cancelled()
    out = None
    try:
        tsh = _solid(tool)
        tgt = _shape(target) if target is not None else None
        gsh = guide if isinstance(guide, (list, tuple)) else _shape(guide)
        gedges = list(guide) if isinstance(guide, (list, tuple)) else list(gsh.Edges)
        # convexity: the tool must equal its convex hull
        tess = max(0.005, tsh.BoundBox.DiagonalLength / 5000)     # tool hull resolution
        if any(f.Surface.TypeId not in ("Part::GeomPlane", "Part::GeomCylinder", "Part::GeomCone") for f in tsh.Faces):
            tess *= 5                                   # balls, fillets: the triangles grow with the square
        v, _ = tsh.tessellate(tess, True)
        while len(v) > 1500 and tess < tsh.BoundBox.DiagonalLength / 400:
            tess *= 2
            v, _ = tsh.tessellate(tess, True)
        Pw = np.array([(q.x, q.y, q.z) for q in v])
        from scipy.spatial import ConvexHull
        hv = ConvexHull(Pw).volume
        if hv > tsh.Volume * 1.01:
            raise ValueError(translate("PimpMyFreeCAD", "Body Sweep (Exact): the tool must be convex (without hollows); use the "
                                       "Ray-traced method"))
        c = tsh.CenterOfMass
        pts, breaks = guide_points(gedges, np.array([c.x, c.y, c.z]))
        if not tsh.isInside(App.Vector(*pts[0]), 1e-3, True):
            L_("UYARI: kilavuzun baslangici aletin icinde degil")
        sv = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
        tg = np.gradient(pts, sv, axis=0); tg /= np.linalg.norm(tg, axis=1, keepdims=True)
        if support is not None:
            face = support if isinstance(support, Part.Face) else _shape(support).Faces[0]
            ups = surface_ups(face, pts); frame = "destek yuzeyi normali"
        elif orient == "path":
            ups = rmf_ups(pts, tg); frame = "yolu takip (RMF)"
        else:
            ups = np.array([0, 0, 1.0]) - tg * tg[:, 2:3]; frame = "dunya Z"
            if np.linalg.norm(ups, axis=1).min() < 1e-3:
                raise ValueError(translate("PimpMyFreeCAD", "Body Sweep (Exact): the path is vertical somewhere, World Z cannot be "
                                           "kept up; use Follow path or a support face"))
        ups = ups - tg * np.sum(ups * tg, axis=1, keepdims=True)
        ups /= np.linalg.norm(ups, axis=1, keepdims=True)
        if twist_deg:
            th = -np.radians(twist_deg) * sv / sv[-1]      # the same direction as the Ray-traced and Analytic methods
            ups = ups * np.cos(th)[:, None] + np.cross(tg, ups) * np.sin(th)[:, None]
            frame += ", burulma %.1f derece" % twist_deg
        path = es.PolyPath(pts, mode="up", ups=ups)
        ups_bend = ups if support is not None else None
        p0, M0 = path.at(0.0)
        tool_c = es.ConvexTool.from_points((Pw - p0) @ M0)
        half_w = np.abs(tool_c.V[:, 1]).max()
        rmin = min_turn_radius(pts, ups_bend)
        L_("yol %.2f mm, %d parca, yukari yon: %s, en dar viraj %.1f mm (alet yari genisligi %.1f)"
           % (path.L, len(breaks) + 1, frame, rmin, half_w))
        if rmin < half_w:
            L_("UYARI: viraj aletten dar, kesit duzlemleri zarfin icinde kesisebilir")
        # neighbouring poses are joined by their hull, which fills the hollow a turning face leaves: the faster the
        # tool turns, the closer the poses
        turn = np.linalg.norm(np.diff(ups, axis=0), axis=1) + np.linalg.norm(np.diff(tg, axis=0), axis=1)
        turn = float(np.quantile(turn / np.maximum(np.diff(sv), 1e-9), 0.99))
        far = np.linalg.norm(tool_c.V, axis=1).max()
        pose_step = float(np.clip(0.012 / max(turn * far, 1e-9), 0.25, 1.0))
        pose_step = max(pose_step, path.L / 2000)
        sw = es.Sweep(tool_c, path, pose_step=pose_step, ends="tube")
        sw.cancel = cancel
        if tgt is None:
            try:
                res = _one_piece(sw, tsh, (Pw - p0) @ M0, (p0, M0), breaks, sec_tol, fit_tol, min_strip,
                                 min_track_len, workers, L_, gedges)
                out = dict(env=None, sw=sw, path=path, sol=res, pieces=[], res=res)
                LAST_RESULT = out
                L_("tek parca kati: %d yuz" % len(res.Faces))
                return out
            except Cancelled:
                raise
            except Exception as e:
                L_("uclar tek parca kurulamadi (%s); uc parcalari yapistiriliyor" % e)
        # how far the tube must reach past the path ends: behind the start, back to
        # the rearmost point of the tool's forward-facing faces; past the end, up to the
        # foremost point of its backward-facing faces (0 for a tool centred on the path)
        (pa, Ma), (pb, Mb) = sw.PM[0], sw.PM[-1]
        b0, _ = tool_c.silhouette_extent(Ma, pa, Ma[:, 0])
        _, a1 = tool_c.silhouette_extent(Mb, pb, Mb[:, 0])
        ext = (max(0.0, -b0), max(0.0, a1))
        # a turning tool: later poses swing out behind / ahead of the static end bodies
        # (corner flares); the tube must carry on until they have vanished, otherwise the
        # end body is a step smaller than the envelope next to it
        rch = (sw.protrusion_reach(0), sw.protrusion_reach(1))
        if max(rch) > 0:
            L_("donen aletin tasmasi: basta %.2f mm, sonda %.2f mm" % rch)
        ext = (max(ext[0], rch[0]), max(ext[1], rch[1]))
        L_("tup uzatmasi: basta %.2f mm, sonda %.2f mm" % ext)
        if adaptive:
            # few stations where the envelope is calm, dense where it changes; every
            # interval is checked against a true mid section (sec_tol mm)
            env = es.build_envelope_adaptive(sw, tol=sec_tol, tube_ext=ext, fixed=breaks,
                                             ds_min=max(0.1, min(0.25, path.L / 2000)),
                                             seg_step=1.0, min_strip=min_strip,
                                             min_track_len=min_track_len, log=L_, workers=workers)
        else:
            ds = max(0.25, min(4.0, path.L / 80))     # station spacing scales with the path
            env = es.build_envelope(sw, ds_mid=ds, seg_step=1.0, min_strip=min_strip,
                                    min_track_len=min_track_len, tube_ext=ext)
        env["breaks"] = breaks
        if tgt is None and (env["K"] > 12 and len(env["secs"]) > 150):
            # so many short strips never fuse with the end pieces: OCC works on it for minutes and holds FreeCAD up
            raise ValueError(translate("PimpMyFreeCAD", "Body Sweep (Exact): this tool with this twist is too much for the "
                                       "method; use another method"))
        L_("kafes: istasyon %d, kose izi %d, halka noktasi %d" % (len(env["secs"]), env["K"], env["N"]))
        # slot ends: the exact tool at the first / last pose, clipped at the tube end planes;
        # the tube's end rings are snapped onto those exact sections so the seam is shared
        S = 4 * tsh.BoundBox.DiagonalLength
        pieces = []
        for ri, (pm, (Pc, nc)) in ((0, (sw.PM[0], env["clip"][0])), (-1, (sw.PM[-1], env["clip"][1]))):
            A = pm[1] @ M0.T
            b_ = pm[0] - A @ p0
            body = tsh.copy(); body.transformShape(_matrix(A, b_))
            # clip in the tool's own frame, then move the clipped piece: clipping the
            # turned world copy produced invalid pieces (rotation round-off)
            loc = tsh.common(halfspace(A.T @ (Pc - b_), A.T @ nc, S))
            pc = loc.copy(); pc.transformShape(_matrix(A, b_))
            if not pc.isValid():
                pc = body.common(halfspace(Pc, nc, S))
            if pc.Volume < 1e-3 * tsh.Volume:
                # the tube already covers (almost) all of the tool here: a hair-thin
                # leftover would only add sliver faces at the seam - the tube cap closes it
                L_("%s parcasi ihmal edildi (hacim %.3f mm3)" % ("baslangic" if ri == 0 else "bitis", pc.Volume))
                continue
            pieces.append(pc)
            ws = body.slice(App.Vector(*nc), float(nc @ Pc))
            if not ws:
                continue
            comp = Part.Compound(ws)
            ring = env["rings"][ri]
            for j, p in enumerate(ring):
                dd, pr, _ = Part.Vertex(App.Vector(*p)).distToShape(comp)
                if dd < 0.05:
                    q = pr[0][1]; ring[j] = (q.x, q.y, q.z)
        sol = bb.build_solid(env, st_step=1, sew_tol=0.01, fit_tol=fit_tol, log=L_)
        L_("zarf tupu: isValid %s, %d yuz" % (sol.isValid(), len(sol.Faces)))
        if tgt is not None:
            t = time.time(); res = tgt.cut([sol] + pieces, fuzzy)
            L_("KESME %.1fs: isValid %s, %d yuz, en buyuk kenar toleransi %.4f"
               % (time.time() - t, res.isValid(), len(res.Faces), max(e.Tolerance for e in res.Edges)))
            if verify:
                vt = max(0.01, res.BoundBox.DiagonalLength / 5000)
                exp = mesh_volume(tgt, vt) - mesh_volume(tgt.common(sol.fuse(pieces) if pieces else sol), vt)
                L_("hacim: OCC %.1f | ag %.1f | beklenen %.1f" % (res.Volume, mesh_volume(res, vt), exp))
        else:
            t = time.time()
            # uc parcalarini tupe yapistir. Fuzzy fuse bazen sessizce gecersiz, 3 yuzlu, hacimsiz sonuc veriyordu
            # (pahli kutu, burulmasiz 3B yol): sonuc denetlenir, baska fuzzy degerleri denenir; hicbiri tutmazsa tup
            # ve uc parcalari tek bilesik olarak verilir (hedeften kesmek icin yeterli: cut bilesigi de kabul eder)
            want = sol.Volume + sum(q.Volume for q in pieces)
            res = None
            for fz in ((fuzzy, 0.01, 1e-3, 0.0) if pieces else (None,)):
                try:
                    if fz is None:
                        r_ = sol.copy()
                    else:
                        r_ = sol.fuse(pieces, fz) if fz > 0 else sol.fuse(pieces)
                    try:
                        r_ = r_.removeSplitter()
                    except Exception:
                        pass
                    if r_.Solids and len(r_.Solids) == 1:
                        r_ = r_.Solids[0]
                except Exception:
                    continue
                if r_.isValid() and r_.Solids and 0.9 * sol.Volume <= r_.Volume <= 1.001 * want:
                    res = r_
                    break
                L_("uc parcalari birlesimi gecersiz (fuzzy %s), yeniden deneniyor" % fz)
            if res is None:
                L_("UYARI: uc parcalari yapistirilamadi, tup ve uc parcalari bilesik olarak verildi")
                res = Part.makeCompound([sol] + pieces)
            L_("ZARF KATISI %.1fs: isValid %s, %d katı, %d yuz, en buyuk kenar toleransi %.4f"
               % (time.time() - t, res.isValid(), len(res.Solids), len(res.Faces), max(e.Tolerance for e in res.Edges)))
            if verify:
                vt = max(0.01, res.BoundBox.DiagonalLength / 5000)
                L_("hacim: OCC %.1f | ag %.1f" % (res.Volume, mesh_volume(res, vt)))
        out = dict(env=env, sw=sw, path=path, sol=sol, pieces=pieces, res=res)
        LAST_RESULT = out
        if show and commit is not None:
            def apply():
                o = doc.getObject(result_name) or doc.addObject("Part::Feature", result_name)
                o.Shape = res; o.ViewObject.Visibility = True
                if hasattr(target, "ViewObject"):
                    target.ViewObject.Visibility = False
                doc.recompute()
            commit(apply)
    except Cancelled:
        out = dict(error="cancelled")
    except Exception as e:
        import traceback
        log.append("HATA " + traceback.format_exc()[-1500:]); logf.write(log[-1] + "\n")
        out = dict(error=str(e) or e.__class__.__name__)
    log.append("bitti"); logf.write("bitti\n"); logf.close()
    return out


def selection():
    """(doc, tool, guide, target, support) from the current GUI selection order."""
    import FreeCADGui as Gui
    sel = Gui.Selection.getSelectionEx()
    if len(sel) < 3:
        raise ValueError("sirayla secin: alet, kilavuz, hedef, [destek yuzeyi]")
    tool, guide, target = sel[0].Object, sel[1], sel[2].Object
    gedges = [s for s in guide.SubObjects if isinstance(s, Part.Edge)] or list(guide.Object.Shape.Edges)
    support = None
    if len(sel) > 3:
        subs = [s for s in sel[3].SubObjects if isinstance(s, Part.Face)]
        support = subs[0] if subs else sel[3].Object.Shape.Faces[0]
    return App.ActiveDocument, tool, gedges, target, support


def run_selection(**kw):
    """Run on the GUI selection (blocks the GUI for a few seconds)."""
    doc, tool, guide, target, support = selection()
    res = run(doc, tool, guide, target, support, commit=lambda f: f(), **kw)
    App.Console.PrintLog("\n".join(LAST_LOG) + "\n")
    return res
