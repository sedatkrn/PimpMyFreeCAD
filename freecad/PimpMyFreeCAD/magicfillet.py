# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Magic Fillet: kenar boyunca degisen yaricapli fillet (PartDesign). Copyright (c) 2026 Sedat Kuran -
# MIT License
#
# Fillet'i OCCT hesaplar. Python'daki makeFillet butun kenarlara tek bir yaricap cifti verir; kenar kenar yaricap yalniz
# Part::Fillet'te var, o yuzden hesap gizli ve gecici bir belgede yapilir. Yaricap noktalari kenari boler; OCCT teget
# parcalari tek zincir sayip arada puruzsuz gecer, sonucta yine tek fillet yuzu kalir.
#
# Topolojik adlar: hesap adsiz ve etiketli bir kopyada yapilir, OCCT'nin gecmisi (hangi yuz hangi kenardan / yuzden)
# geri okunur ve mapShapes ile asil govdenin adlarina baglanir. Boylece ne gecici belge ne de kenarin bolunmesi adlara
# karisir: fillet yuzunun adi secilen kenardan, digerleri kendi eski yuzlerinden gelir.
import copy
import math
import re
import time

import numpy as np

import FreeCAD as App
import Part

from . import ICONPATH
from .i18n import translate, QT_TRANSLATE_NOOP

V = App.Vector
PROPS = "RadiusPoints"                    # nesneyi tanitan ozellik
TANGENT = math.radians(0.6)               # iki kenar bu acidan az kirilirsa ayni zincir
OP = "MFL"                                # ad ekindeki islem kodu
END = 1e-6
LAW_TOL = 0.02                            # mm: OCCT'nin ara gecisi bizim yasadan en cok bu kadar ayrilsin
MAX_CUTS = 80


# ------------------------------------------------------------------ zincir ve yaricap yasasi
def _ends(e):
    """Kenarin parametre yonunde iki ucu ve oralardaki birim teget."""
    a, b = e.ParameterRange
    ta, tb = e.tangentAt(a), e.tangentAt(b)
    return e.valueAt(a), e.valueAt(b), ta, tb


def _sharp(shape, e):
    """Kenar gercekten kose mi: iki yuzu teget gecen kenar ve dikis fillet'lenmez."""
    F = _faces_of(shape, e)
    if len(F) != 2:
        return False
    a, b = e.ParameterRange
    p = e.valueAt((a + b) / 2)
    n = []
    for f in F:
        u, v = f.Surface.parameter(p)
        n.append(f.normalAt(u, v))
    return n[0].cross(n[1]).Length > math.sin(TANGENT)


class Chain(object):
    """Teget sureklilikte kenar zinciri: items [(kenar sirasi, ileri mi, s0, boy)], L toplam boy."""

    def __init__(self, shape, items, closed, E=None):
        self.shape, self.closed = shape, closed
        self.items, s = [], 0.0
        E = E or shape.Edges                               # buyuk govdede pahali (2113 kenar 60 ms): parcalar hazir alir
        for i, fwd in items:
            n = E[i].Length
            self.items.append((i, fwd, s, n))
            s += n
        self.L = s
        self.edges = {i: E[i] for i, _f, _s, _n in self.items}
        self.others = self.mates = ()                      # birlikte secilen oteki kenarlar / zincirler
        self.cuts, self.parts = {}, None                   # olculmus kesitler, tek tek kenarlar
        self.walls = {}                                    # uclarin dayandigi duvarlar (onizleme)
        self.stops = (False, False)                        # yalniz secili parca: basinda / sonunda teget komsu var, orada durulur
        self.extend = False                                # secili parca iki ucundan uzatilir, yanlari da keser
        self.cut = ()                                      # kesme duzlemleri: fillet yapilacak bolgeler (cut_regions)

    def at(self, s):
        """(nokta, teget) zincirin s boyunda."""
        s = min(max(s, 0.0), self.L)
        for i, fwd, s0, n in self.items:
            if s <= s0 + n + 1e-9:
                break
        e = self.edges[i]
        d = min(max(s - s0, 0.0), n)
        u = e.getParameterByLength(d if fwd else n - d)
        t = e.tangentAt(u)
        return e.valueAt(u), t if fwd else t * -1

    def s_of(self, i, t):
        """Kenar i'nin parametre yonunde t (0..1) oranindaki yeri: zincir boyu."""
        for j, fwd, s0, n in self.items:
            if j == i:
                return s0 + n * (t if fwd else 1.0 - t)
        return None

    def edge_at(self, s):
        """(kenar sirasi, kenarin parametre yonunde t)."""
        for i, fwd, s0, n in self.items:
            if s <= s0 + n + 1e-9:
                break
        t = min(max((s - s0) / n, 0.0), 1.0)
        return i, t if fwd else 1.0 - t


def chains(shape, idx, only=False):
    """Secili kenarlardan zincirler. Teget komsular secilmemis olsa da zincire girer (OCCT de oyle surdurur); only: girmez,
    zincir orada durur (stops)."""
    E = shape.Edges
    info = {}

    def inf(i):
        if i not in info:
            info[i] = _ends(E[i])
        return info[i]

    at = {}
    for i, e in enumerate(E):
        if e.Degenerated:
            continue
        for v in e.Vertexes:
            at.setdefault(v.hashCode(), []).append((v, i))

    def step(i, end):
        """i kenarinin end (0/1) ucundan teget devam eden kenar: (kenar, ileri mi) ya da None."""
        P0, P1, t0, t1 = inf(i)
        p, out = (P1, t1) if end else (P0, t0 * -1)
        v = min(E[i].Vertexes, key=lambda w: w.Point.distanceToPoint(p))
        found = []
        for w, j in at.get(v.hashCode(), []):
            if j == i or not w.isSame(v) or j in [f[0] for f in found]:
                continue
            Q0, Q1, q0, q1 = inf(j)
            fwd = Q0.distanceToPoint(p) <= Q1.distanceToPoint(p)
            into = q0 if fwd else q1 * -1
            if out.getAngle(into) < TANGENT and _sharp(shape, E[j]):
                found.append((j, fwd))
        if len(found) != 1:
            return None
        return found[0]

    out, used = [], set()
    for i in idx:
        if i in used:
            continue
        items, closed, stops = [(i, True)], False, [False, False]
        P0, P1, t0, t1 = inf(i)
        if P0.distanceToPoint(P1) < 1e-7 and len(E[i].Vertexes) == 1:
            closed = t0.getAngle(t1) < TANGENT
        else:
            while True:                                    # ileri
                j, fwd = items[-1]
                n = step(j, 1 if fwd else 0)
                if only and n is not None and n[0] not in idx:
                    n, stops[1] = None, True
                if n is None or n[0] in [x[0] for x in items]:
                    closed = n is not None and n[0] == items[0][0]
                    break
                items.append(n)
            while not closed:                              # geri
                j, fwd = items[0]
                n = step(j, 0 if fwd else 1)
                if only and n is not None and n[0] not in idx:
                    n, stops[0] = None, True
                if n is None or n[0] in [x[0] for x in items]:
                    break
                items.insert(0, (n[0], not n[1]))
        used.update(x[0] for x in items)
        out.append(Chain(shape, items, closed))
        out[-1].stops = tuple(stops)
    return out


class Law(object):
    """Zincir boyunca yaricap: noktalarin arasinda asmayan (monoton) kubik; ucta nokta yoksa orada ana yaricap."""

    def __init__(self, chain, pts, radius):
        self.pts, self.radius = list(pts), radius          # hesap surecine bunlar gider
        L = chain.L
        P = {}
        for s, r in pts:
            s = 0.0 if s < END * L else L if s > (1 - END) * L else s
            P[s] = r
        self.constant, self.closed = not P, chain.closed
        if chain.closed and (0.0 in P or L in P):
            P[0.0] = P[L] = P.get(0.0, P.get(L))
        P.setdefault(0.0, radius)
        P.setdefault(L, P[0.0] if chain.closed else radius)
        if chain.closed:
            P[L] = P[0.0]
        self.S = sorted(P)
        self.R = [P[s] for s in self.S]
        if max(self.R) - min(self.R) < 1e-9:
            self.constant = True
        n = len(self.S)
        d = [(self.R[k + 1] - self.R[k]) / (self.S[k + 1] - self.S[k]) for k in range(n - 1)]
        m = [0.0] * n                                      # uclarda egim 0
        for k in range(1, n - 1):
            if d[k - 1] * d[k] > 0:
                a, b = self.S[k] - self.S[k - 1], self.S[k + 1] - self.S[k]
                w1, w2 = 2 * b + a, b + 2 * a
                m[k] = (w1 + w2) / (w1 / d[k - 1] + w2 / d[k])
        self.m = m

    def stations(self, joints):
        """Yaricapin OCCT'ye verilecegi yerler (zincirin kose noktalari dahil). OCCT bunlarin arasindan kendi kubik
        spline'ini gecirir; seyrek ya da duzensiz aralikta spline salinip yaricapi 2 mm bozuyordu (olculdu). Ayni spline
        burada hesaplanir ve yasadan ayrildigi araliklar bolunur: onizleme = sonuc."""
        S = sorted(set(joints) | {s for s in self.S if min(abs(s - j) for j in joints) > 1e-3})
        while len(S) < MAX_CUTS:
            f = _spline(S, [self(s) for s in S], self.closed)
            h = [b - a for a, b in zip(S, S[1:])]
            add = set()
            for k, (a, b) in enumerate(zip(S, S[1:])):
                if any(abs(f(k, t) - self(a + t * h[k])) > LAW_TOL for t in (0.2, 0.35, 0.5, 0.65, 0.8)):
                    add.add((a + b) / 2)
            if not add:
                break
            S = sorted(set(S) | add)
        return S

    def __call__(self, s):
        S, R = self.S, self.R
        s = min(max(s, S[0]), S[-1])
        k = max(i for i in range(len(S) - 1) if S[i] <= s)
        h = S[k + 1] - S[k]
        t = (s - S[k]) / h
        return (R[k] * (1 + 2 * t) * (1 - t) ** 2 + self.m[k] * h * t * (1 - t) ** 2
                + R[k + 1] * t * t * (3 - 2 * t) + self.m[k + 1] * h * t * t * (t - 1))


def _spline(S, R, closed=False):
    """OCCT'nin S, R noktalari arasindaki kendi gecisi, birebir (olculdu, sapma 0): C2 kubik spline; acik zincirde iki
    uca yarim boy sabit uzatma eklenir ve egim orada 0'dir, kapali zincirde periyodiktir. f(aralik, t)."""
    if not closed:
        e = (S[-1] - S[0]) / 2
        S, R = [S[0] - e] + list(S) + [S[-1] + e], [R[0]] + list(R) + [R[-1]]
    n = len(S)
    h = [S[k + 1] - S[k] for k in range(n - 1)]
    d = [(R[k + 1] - R[k]) / h[k] for k in range(n - 1)]
    A = np.zeros((n, n))
    y = np.zeros(n)
    for k in range(1, n - 1):
        A[k, k - 1], A[k, k], A[k, k + 1] = h[k], 2 * (h[k - 1] + h[k]), h[k - 1]
        y[k] = 3 * (h[k] * d[k - 1] + h[k - 1] * d[k])
    if closed and n > 2:
        A[0, 0], A[0, -1] = 1.0, -1.0
        A[-1, -1], A[-1, -2], A[-1, 1] = 2 * (h[-1] + h[0]), h[0], h[-1]
        y[-1] = 3 * (h[0] * d[-1] + h[-1] * d[0])
    else:
        A[0, 0] = A[-1, -1] = 1.0
    m = np.linalg.solve(A, y)
    o = 0 if closed else 1

    def f(k, t):
        k += o
        return (R[k] * (1 + 2 * t) * (1 - t) ** 2 + m[k] * h[k] * t * (1 - t) ** 2
                + R[k + 1] * t * t * (3 - 2 * t) + m[k + 1] * h[k] * t * t * (t - 1))
    return f


# ------------------------------------------------------------------ OCCT hesabi
def _bare(shape, tag):
    """Adsiz, etiketli kopya: gecmis yalin 'Edge5' adlariyla okunur."""
    r = shape.copy()
    r.ElementMap = {}
    r.Tag = tag
    return r


def _occt(shape, spec):
    """Part::Fillet gecici belgede: spec [(kenar no 1.., r ilk uc, r son uc)]. Adli sonuc ya da None."""
    active = App.ActiveDocument
    doc = App.newDocument("MagicFilletTemp", hidden=True, temp=True)
    try:
        if active is not None:
            App.setActiveDocument(active.Name)
        f = doc.addObject("Part::Feature", "Base")
        f.Shape = shape
        o = doc.addObject("Part::Fillet", "Fillet")
        o.Base = f
        o.Edges = spec
        o.recompute()
        res = o.Shape
        if "Invalid" in o.State or res.isNull() or not res.Solids:
            return None
        return res.copy()
    except Exception:
        return None
    finally:
        App.closeDocument(doc.Name)
        if active is not None:
            App.setActiveDocument(active.Name)


def _split(raw, points):
    """Kenarlari verilen noktalarda bol. (sekil, {yeni kenar no: eski kenar no})."""
    res = raw.generalFuse([Part.Vertex(p) for p in points])[0]
    sol = res.Solids
    if len(sol) != len(raw.Solids):
        return None
    res = sol[0] if len(sol) == 1 else Part.makeCompound(sol)
    return res


def _history(shape, src=None, tags=None, bare=False):
    """{'Face3': ('Edge9', uretildi mi)}: sekildeki her elemanin kaynagi. src: bir onceki adimin gecmisi (zincirlenir);
    tags: birden cok girdide {etiket: gecmisi}. bare: islem degismeyen elemani yalin adiyla ("Face8") birakiyor (Refine)."""
    out = {}
    for kind, n in (("Face", len(shape.Faces)), ("Edge", len(shape.Edges)), ("Vertex", len(shape.Vertexes))):
        for i in range(1, n + 1):
            el = "%s%d" % (kind, i)
            name = shape.getElementMappedName(el)
            if bare and name and re.match(r"(Face|Edge|Vertex)\d+$", name):
                if name in src:
                    out[el] = src[name]
                continue
            if not name or name == el or not re.match(r"[A-Z][a-z]+\d+;", name) or ";:U" in name or ";:L" in name:
                continue                                   # yuzlerinden turetilen adlar: mapShapes kendisi verir
            h = shape.getElementHistory(name)
            if not h:
                continue
            s, gen = h[1], ";:G" in name
            if tags is not None:
                src = tags.get(h[0], {})
            if src is not None:
                if s not in src:
                    continue
                s, g0 = src[s]
                gen = gen or g0
            out[el] = (s, gen)
    return out


def _named(res, hist, base, cut=()):
    """Sonucu adsizlastirip adlarini base'in (asil govde) elemanlarina bagla. cut: kesme duzlemleri; fillet'in yuzu de
    uclarindaki kapaklar da ayni kenardan ad alir, siralari yuz numarasina birakilirsa model degisince adlar yer degistirir."""
    out = res.copy()
    out.ElementMap = {}
    out.Tag = 0                                            # gecici belgenin etiketi adlara girmesin: her hesapta baska
    gen, mod = [], []

    def rank(item):                                        # once fillet yuzleri (bolge sirasiyla), sonra kapaklar
        el, (_s, g) = item
        if not g or not cut or not el.startswith("Face"):
            return 0
        f = out.getElement(el)
        planes = [h for r in cut for h in r]
        on = next((k for k, h in enumerate(planes) if _level(f) and all(abs(_within(v.Point, (h,))) < 1e-5 for v in f.Vertexes)), -1)
        c = f.CenterOfMass
        return 100 * (on + 1) + next((k for k, r in enumerate(cut) if _within(c, r) > -1e-5), 0)
    for el, (s, g) in sorted(hist.items(), key=rank):
        (gen if g else mod).append((base.getElement(s), out.getElement(el)))
    out.mapShapes(gen, mod, OP)
    return out


# ------------------------------------------------------------------ silindirin dikis cizgisi fillet'in yolunda
def _match(new, old):
    """Ayni govdenin iki kurulusu: {'Edge7': ('Edge5', False)} geometriyle. Eslesmeyen (kayan dikis) atlanir."""
    def key(x, kind):
        if kind == "Vertex":
            return x.Point, 0.0
        if kind == "Edge":
            c = x.Curve
            if x.isClosed() and "Circle" in c.TypeId:
                return c.Location, x.Length
            return x.valueAt(sum(x.ParameterRange) / 2), x.Length
        return x.CenterOfMass, x.Area

    out = {}
    for kind, A, B in (("Face", new.Faces, old.Faces), ("Edge", new.Edges, old.Edges),
                       ("Vertex", new.Vertexes, old.Vertexes)):
        K = [key(x, kind) for x in B]
        for i, x in enumerate(A, 1):
            p, m = key(x, kind)
            hit = [j for j, (q, n) in enumerate(K, 1) if abs(m - n) < 1e-4 * (1 + n) and p.distanceToPoint(q) < 1e-4
                   and (kind != "Face" or x.Surface.TypeId == B[j - 1].Surface.TypeId)]
            if len(hit) == 1:
                out["%s%d" % (kind, i)] = ("%s%d" % (kind, hit[0]), False)
    return out


def _spread(base, ch):
    """Degme uzakligi / yaricap (iki yuzun acisindan)."""
    _q, _t, a, b, _i, _F = _faces_at(base, ch.edges[ch.items[0][0]])
    return math.tan(a.getAngle(b) / 2)


def _carry(start, jobs):
    """Zincirleri hazirlanmis govdeye (sekil, gecmis) tasi: sabit yaricapli yeni jobs ya da None."""
    cur, hist = start
    out = []
    for ch, law in jobs:
        want = [("Edge%d" % (x[0] + 1), False) for x in ch.items]
        idx = [i for i in range(len(cur.Edges)) if hist.get("Edge%d" % (i + 1)) in want]
        if not law.constant or not idx:
            return None
        out += [(c, Law(c, [], law.R[0])) for c in chains(cur, idx)]
    return out


def _through(start, res):
    """Hazirlanmis govdedeki sonucun gecmisini asil govdeye bagla."""
    if res is None:
        return None
    return res[0], {k: (start[1][v[0]][0], v[1]) for k, v in res[1].items() if v[0] in start[1]}


def _reseam(base, jobs):
    """Secili kenarlara degen tam silindir duvarlarin dikisini fillet'ten uzaga tasir: duvarin ince halkasi kesilip
    dikisi donuk aynisi konur (dikis yuzeyin basladigi yerdir, gercek kenar degil; OCCT fillet'i orada duruyor).
    (adsiz sekil, gecmisi) ya da None (tasinacak dikis yok / olmadi)."""
    P = [e for ch, _l in jobs for e in ch.edges.values()]
    ends = [v for e in P for v in e.Vertexes]
    cur = base
    for F in base.Faces:
        su = F.Surface
        if "Cylinder" not in su.TypeId or not any(v.isSame(w) for v in F.Vertexes for w in ends):
            continue
        seam = [e for e in F.Edges if e.isSeam(F)]
        rims = [e for e in F.Edges if e.isClosed() and "Circle" in e.Curve.TypeId and abs(e.Curve.Radius - su.Radius) < 1e-6]
        if len(seam) != 1 or len(rims) != 2:
            continue
        ax = su.Axis
        a, b = sorted((v.Point for v in seam[0].Vertexes), key=lambda q: q.dot(ax))
        near = Part.makeCompound(P + [e for e in F.Edges if not e.isSame(seam[0]) and not any(e.isSame(r) for r in rims)])
        # en yakin bos yer: fillet'in izinin hemen disi. Tam karsiya konunca polar dizide oteki kaburgaya denk geliyordu
        room = 1.6 * max(max(law.R) * _spread(base, ch) for ch, law in jobs) + 0.5
        if seam[0].distToShape(near)[0] >= room:
            continue
        ang = next((g for k in range(1, 91) for g in (2 * k, -2 * k)
                    if seam[0].rotated(su.Center, ax, g).distToShape(near)[0] >= room), None)
        if ang is None:
            continue
        c = su.Center + ax * (a - su.Center).dot(ax)
        h = (b - a).dot(ax)
        u, v = su.parameter(F.Edges[0].valueAt(F.Edges[0].FirstParameter))
        out = F.normalAt(u, v).dot(su.value(u, v) - (su.Center + ax * (su.value(u, v) - su.Center).dot(ax))) > 0
        for t in (0.2, 0.05, 0.01):                        # halka malzemenin icinde kalmali
            r = su.Radius * (1 - t if out else 1 + t)
            big, small = max(r, su.Radius), min(r, su.Radius)
            ring = Part.makeCylinder(big, h, c, ax).cut(Part.makeCylinder(small, h, c, ax))
            if abs(cur.common(ring).Volume - ring.Volume) < 1e-6 * ring.Volume:
                break
        else:
            continue
        # donus: yeni halkanin dikisi eskisinden ang kadar uzakta
        s0 = [e for f in ring.Faces for e in f.Edges if e.isSeam(f)][0].valueAt(0) - c
        s1 = a - c
        s0, s1 = s0 - ax * s0.dot(ax), s1 - ax * s1.dot(ax)
        turn = math.degrees(s0.getAngle(s1)) * (1 if s0.cross(s1).dot(ax) >= 0 else -1)
        new = cur.cut(ring).fuse(ring.rotated(c, ax, turn + ang)).removeSplitter()
        if len(new.Solids) == 1 and len(new.Faces) == len(base.Faces) and new.isValid() \
                and abs(new.Volume - base.Volume) < 1e-6 * base.Volume:
            cur = new.Solids[0]
    if cur is base:
        return None
    hist = _match(cur, base)
    have = {s for s, _g in hist.values()}
    if any("Edge%d" % (x[0] + 1) not in have for ch, _l in jobs for x in ch.items):
        return None
    return cur, hist


def _direct(base, jobs, start=None):
    """OCCT hepsini birlikte: (sekil, gecmisi) ya da None. start: hazirlanmis govde ve gecmisi (_reseam)."""
    raw = _bare(start[0] if start else base, 1)
    cuts = []
    for ch, law in jobs:
        if not law.constant:
            joints = [x[2] for x in ch.items] + [ch.L]
            cuts += [ch.at(s)[0] for s in law.stations(joints) if s not in joints]
    hist = start[1] if start else None
    work = raw
    if cuts:
        work = _split(raw, cuts)
        if work is None:
            return None
        hist = _history(work, hist)
        work = _bare(work, 2)
    pieces = {}                                            # asil kenar sirasi -> parcalari
    all_ = work.Edges                                      # bir kez: buyuk govdede her sorulusu 60 ms
    for k in range(len(all_)):
        s = hist.get("Edge%d" % (k + 1), (None,))[0] if hist is not None else "Edge%d" % (k + 1)
        if s and s.startswith("Edge"):
            pieces.setdefault(int(s[4:]) - 1, []).append(k)
    spec = []
    for ch, law in jobs:
        # OCCT yaricap ciftini parcanin degil, zincirinin yonunde okur; zincirin yonu ilk eklenen kenarin yonudur
        along = ch.items[0][1]
        for i, fwd, s0, n in ch.items:
            whole = ch.edges[i]
            a = whole.ParameterRange[0]
            for k in pieces.get(i, []):
                e = all_[k]
                if law.constant:
                    spec.append((k + 1, law.R[0], law.R[0]))
                    continue
                d = []
                for u in e.ParameterRange:
                    u = whole.Curve.parameter(e.valueAt(u)) if start else u   # bolunmus parca ayni egride: u ayni
                    x = whole.Curve.length(a, u) if abs(u - a) > 1e-12 else 0.0
                    d.append(s0 + (x if fwd else n - x))
                d.sort(reverse=not along)
                spec.append((k + 1, law(d[0]), law(d[1])))
    if not spec:
        return None
    res = _occt(work, spec)
    if res is None:
        return None
    return res, _history(res, hist)


# ------------------------------------------------------------------ karsilikli kenarlar: yaricaplar aradaki yuze sigmiyor
def _slab(surf, q, n, size, mid):
    """Yuzun tasidigi sonsuz govde: duzlemde normalin tersindeki blok, silindirde dolu silindir; q yakininda.
    mid: zincirin ortasi; silindirin dikisi onun tam karsisina konur."""
    if "Plane" in surf.TypeId:
        x = V(1, 0, 0) if abs(n.x) < 0.9 else V(0, 1, 0)
        u = n.cross(x).normalize()
        w = n.cross(u)
        P = [q + u * (size * i) + w * (size * j) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        return Part.Face(Part.makePolygon(P + P[:1])).extrude(n * -size)
    ax = surf.Axis
    c = surf.Center + ax * (q - surf.Center).dot(ax)
    cyl = Part.makeCylinder(surf.Radius, 2 * size, c - ax * size, ax)
    d = [e for f in cyl.Faces for e in f.Edges if e.isSeam(f)][0].valueAt(size) - c
    o = c - mid
    d, o = d - ax * d.dot(ax), o - ax * o.dot(ax)
    return cyl.rotated(c, ax, math.degrees(d.getAngle(o)) * (1 if d.cross(o).dot(ax) >= 0 else -1))


def _profile(q, u, n, r):
    """Kosesi q olan, iki kenari u ve n yonunde r boyunda, ucuncusu iceri donuk ceyrek daire yuz."""
    c = q + (u + n) * r
    A, B, M = q + u * r, q + n * r, c - (u + n) * (r / math.sqrt(2))
    return Part.Face(Part.Wire([Part.makeLine(q, A), Part.Arc(A, M, B).toShape(), Part.makeLine(B, q)]))


def _half(p, m, x, size):
    """p'den gecen, normali m olan duzlemin arkasindaki blok (x: duzlemde bir yon)."""
    y = m.cross(x)
    P = [p + x * (size * i) + y * (size * j) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    return Part.Face(Part.makePolygon(P + P[:1])).extrude(m * -size)


def _outside(f, p, w, n):
    """Duz yuzun p'den w yonunde giden kenarinda, yuzden disari bakan yuz ici yon."""
    m = n.cross(w).normalize()
    h = 1e-3 * f.Length
    return m * -1 if f.distToShape(Part.Vertex(p + w * h + m * (h * 0.02)))[0] < 1e-9 else m


def _bit(base, ch, info, r):
    """Eklenecek dolgu (ic kose) ya da alinacak pay (dis kose). Yuz, teget bir cizgi - yay arasinda sifira iniyorsa
    parca dogrudan kurulur (kesit dondurulur / otelenir): genel boolean yolu orada gecerli gorunen yanlis hacim
    veriyordu (olculdu)."""
    q, t, a, b, inner, F = info[0]
    size = 3.0 * (base.BoundBox.DiagonalLength + r)
    ends = []                                              # (uc, disari yon, duz yuz, yuzun oradaki oteki kenari, sivri mi)
    for s in (0.0, ch.L):
        p, d = ch.at(s)
        d = d if s else d * -1
        flat = []
        for g in [g for x in info for g in x[5]]:
            if "Plane" in g.Surface.TypeId and not any(g.isSame(k) for k in flat):
                flat.append(g)
        for f in flat:
            for e in f.Edges:
                if any(e.isSame(c) for c in ch.edges.values()) or not any(v.Point.distanceToPoint(p) < 1e-6 for v in e.Vertexes):
                    continue
                P0, P1, t0, t1 = _ends(e)
                w = t0 if P0.distanceToPoint(p) < 1e-6 else t1 * -1
                ends.append((p, d, f, e, w, w.getAngle(d * -1) < 1e-3))
    cusp = any(x[5] for x in ends)
    cyl = [(f, n) for f, n in zip(F, (a, b)) if "Cylinder" in f.Surface.TypeId]
    if inner and len(cyl) == 1 and "Circle" in ch.edges[ch.items[0][0]].Curve.TypeId:
        return _ring_bit(ch, info, r, ends, size)
    if not cusp:
        return _cut_bit(base, ch, info, r)
    if inner or len(ch.items) != 1 or abs(a.dot(b)) > 1e-6 or "Line" not in ch.edges[ch.items[0][0]].Curve.TypeId:
        return None
    return _bar_bit(ch, r, a, b, F, ends, size)


def _bar_bit(ch, r, a, b, F, ends, size):
    """Dis kose, duz kenar: ucta duz yuz, kenara teget bir silindirle sifira iniyor (silindir govdede kalir)."""
    L = ch.L
    p0, p1 = ch.at(0.0)[0], ch.at(L)[0]
    ax = (p1 - p0).normalize()
    tips = []
    for p in (p0, p1):
        E = [x for x in ends if x[0].distanceToPoint(p) < 1e-6]
        tips.append(([x for x in E if x[5]], [x for x in E if not x[5]]))
    flat = [t[0][0][2] for t in tips if t[0]]
    if any(len(t[0]) > 1 for t in tips) or any(not f.isSame(flat[0]) for f in flat):
        return None
    x, y = (b * -1, a * -1) if flat[0].isSame(F[0]) else (a * -1, b * -1)   # x: duz yuzun icine, y: govdenin icine
    R = []
    for p, (tip, rest) in zip((p0, p1), tips):
        if tip:
            c = tip[0][3].Curve
            if "Circle" not in c.TypeId or (c.Location - p - x * c.Radius).Length > 1e-4 or c.Radius <= r:
                return None
            R.append(c.Radius)
        elif len(rest) == 2 and all("Line" in e[3].Curve.TypeId for e in rest):
            R.append(None)                                 # kenarin bittigi duvar: iki kenar cizgisinden gecen duzlem
        else:
            return None
    far = 5.0 * r
    bit = _bar_solid(p0 if R[0] else p0 - ax * far, ax, x, y, L + sum(0.0 if k else far for k in R), r, R)
    for p, k, (_tip, rest) in zip((p0, p1), R, tips):
        if bit is not None and k is None:
            m = rest[0][4].cross(rest[1][4])
            if m.Length < 1e-3:
                return None
            m = m.normalize()
            if m.dot(ax) * (1 if p is p1 else -1) < 0:
                m = m * -1
            bit = bit.common(_half(p, m, rest[0][4], size))
    return bit


def _bar_solid(o, ax, x, y, L, r, R):
    """Dis kosenin payi yuz yuz: o'dan ax boyunca L; R: uclardaki silindirin yaricapi ya da None (dik biter)."""
    def P(s, i, j):
        return o + ax * s + x * i + y * j

    def h(i):
        return r - math.sqrt(max(2 * r * i - i * i, 0.0))

    f = [math.acos(1.0 - r / k) if k else 0.0 for k in R]
    s0 = R[0] * math.sin(f[0]) if R[0] else 0.0
    s1 = L - (R[1] * math.sin(f[1]) if R[1] else 0.0)
    if s1 - s0 < 1e-3:
        return None
    wall = [Part.makeLine(P(0, 0, 0), P(L, 0, 0)), Part.makeLine(P(L, 0, 0), P(L, 0, r)),
            Part.makeLine(P(L, 0, r), P(0, 0, r)), Part.makeLine(P(0, 0, r), P(0, 0, 0))]
    inner = Part.makeLine(P(s0, r, 0), P(s1, r, 0))
    faces, low, side = [Part.Face(Part.Wire(wall))], [], []
    for s, e, k, g, up in ((0.0, s0, R[0], f[0], wall[3]), (L, s1, R[1], f[1], wall[1])):
        d = 1 if s == 0.0 else -1
        if k:
            line = Part.Arc(P(s, 0, 0), P(s + d * k * math.sin(g / 2), k * (1 - math.cos(g / 2)), 0), P(e, r, 0)).toShape()
            Q = [P(s + d * k * math.sin(g * i / 40), k * (1 - math.cos(g * i / 40)), h(k * (1 - math.cos(g * i / 40))))
                 for i in range(41)]
            c = Part.BSplineCurve()
            c.interpolate(Q)
            curve = c.toShape()
            cyl = Part.makeCylinder(k, 4 * r, P(s, k, -2 * r), y)
            faces.append(_on_surface(cyl, P(s, k, 0), y, P(s, 2 * k, 0) - P(s, k, 0), [line, curve, up]))
        else:
            line = Part.makeLine(P(s, 0, 0), P(s, r, 0))
            curve = Part.Arc(P(s, 0, r), P(s, r - r / math.sqrt(2), r - r / math.sqrt(2)), P(s, r, 0)).toShape()
            faces.append(Part.Face(Part.Wire(Part.sortEdges([line, curve, up])[0])))
        low.append(line)
        side.append(curve)
    faces.append(Part.Face(Part.Wire(Part.sortEdges([wall[0], low[1], inner, low[0]])[0])))
    cyl = Part.makeCylinder(r, 2 * L, P(-L / 2, r, r), ax)
    faces.append(_on_surface(cyl, P(0, r, r), ax, x + y, [wall[2], side[1], inner, side[0]]))
    return _sewn(faces)


def _on_surface(solid, c, ax, away, edges):
    """Donel govdenin yan yuzeyinde, verilen kenarlarla sinirli yuz. Dikis away yonune cevrilir ki yuzun disinda
    kalsin."""
    d = solid.Faces[0].Surface.value(0.0, 0.0) - c
    d, away = d - ax * d.dot(ax), away - ax * away.dot(ax)
    turn = math.degrees(d.getAngle(away)) * (1 if d.cross(away).dot(ax) >= 0 else -1)
    f = Part.Face(solid.rotated(c, ax, turn).Faces[0].Surface, Part.Wire(Part.sortEdges(edges)[0]))
    f.validate()                                           # egrilerin yuzeydeki izleri burada kurulur
    return f


def _sewn(faces):
    """Yuzlerden kapali kati ya da None."""
    shell = Part.makeCompound(faces)
    shell.sewShape()
    shell = shell.Shells[0] if shell.Shells else None
    if shell is None or not shell.isClosed():
        return None
    body = Part.makeSolid(shell)
    if body.Volume < 0:
        body.reverse()
    return body if body.isValid() else None


def _ring_bit(ch, info, r, ends, size):
    """Silindir dibi (duz yuze dik): kesit eksen cevresinde dondurulur, uclarda duz yuzun kenar cizgisinde dik kesilir."""
    q, _t, a, b, _i, F = info[0]
    k = 0 if "Cylinder" in F[0].Surface.TypeId else 1
    su, n = F[k].Surface, (b, a)[k]
    if su.Axis.cross(n).Length > 1e-6:
        return None
    c = su.Center + su.Axis * (q - su.Center).dot(su.Axis)
    R = su.Radius
    p0, t0 = ch.at(0.0)
    u = (p0 - c).normalize()
    ax = u.cross(t0).normalize()
    cuts, more = [], []
    for s in (0.0, ch.L):
        E = [x for x in ends if x[0].distanceToPoint(ch.at(s)[0]) < 1e-6]
        if len(E) != 1 or "Line" not in E[0][3].Curve.TypeId:
            return None
        p, _d, f, _e, w, sharp = E[0]
        m = n.cross(w).normalize()                         # duz yuzun icinden disari
        if sharp:
            m = m if m.dot(c - p) < 0 else m * -1
        else:
            m = _outside(f, p, w, n)
        cuts.append(_half(p, m, w, size))
        more.append(0.0 if sharp else math.degrees(math.acos(R / (R + r))) + 1.0)
    ang = math.degrees(ch.L / R)
    if ang + sum(more) > 359.0:
        return None
    sharp = [m == 0.0 for m in more]
    v = ax.cross(u)
    A, B = -math.radians(more[0]), math.radians(ang + more[1])
    bit = _ring_solid(c, u, v, n, R, r, A, B, sharp)
    if bit is None:
        return None
    for h, k in zip(cuts, sharp):
        if not k:
            bit = bit.common(h)
    return bit


def _ring_solid(c, u, v, n, R, r, A, B, sharp):
    """Silindir dibindeki dolgu, A..B acisi arasinda, yuz yuz: sivri ucta silindire teget duvarin duzlemi keser. Orada
    kesisim egrisi bilinir (yaricap R / cos), boolean'a birakilmaz: teget degen yuzeylerde hacim %5 sasiyordu."""
    def P(t, rho, h):
        return c + (u * math.cos(t) + v * math.sin(t)) * rho + n * h

    def arc_(rho, h, t0, t1):
        return Part.Arc(P(t0, rho, h), P((t0 + t1) / 2, rho, h), P(t1, rho, h)).toShape()

    f1 = math.acos(R / (R + r))                            # fillet'in duz yuzdeki izi duvara burada varir
    A1, B1 = A + (f1 if sharp[0] else 0.0), B - (f1 if sharp[1] else 0.0)
    if B1 - A1 < 1e-3:
        return None
    foot, top, out = arc_(R, 0.0, A, B), arc_(R, r, A, B), arc_(R + r, 0.0, A1, B1)
    faces, low, side = [foot.extrude(n * r)], [], []
    for t, t1, k in ((A, A1, sharp[0]), (B, B1, sharp[1])):
        a0, a1, b1 = P(t, R, 0.0), P(t, R, r), P(t1, R + r, 0.0)
        if k:
            Q = []
            for i in range(41):
                x = f1 * i / 40
                d = R / math.cos(x) - R
                Q.append(P(t + (x if t1 > t else -x), R + d, r - math.sqrt(max(2 * r * d - d * d, 0.0))))
            Q[0], Q[-1] = a1, b1
            g = Part.BSplineCurve()
            g.interpolate(Q)
            curve = g.toShape()
        else:
            curve = Part.Arc(a1, P(t, R + r - r / math.sqrt(2), r - r / math.sqrt(2)), b1).toShape()
        line = Part.makeLine(a0, b1)
        faces.append(Part.Face(Part.Wire(Part.sortEdges([line, curve, Part.makeLine(a1, a0)])[0])))
        low.append(line)
        side.append(curve)
    faces.append(Part.Face(Part.Wire(Part.sortEdges([foot, low[1], out, low[0]])[0])))
    torus = Part.makeTorus(R + r, r, c + n * r, n)
    faces.append(_on_surface(torus, c + n * r, n, P((A + B) / 2 + math.pi, 1.0, 0.0) - c, [top, side[1], out, side[0]]))
    return _sewn(faces)


def _cut_bit(base, ch, info, r):
    """Genel yol: fillet iki yuzun sonsuz govdesinde, sonra duz yuzlerin siniriyla kesilir."""
    q, _t, a, b, inner, F = info[0]
    size = 3.0 * (base.BoundBox.DiagonalLength + r)
    sides = []
    for f, n in zip(F, (a, b)):
        kind = f.Surface.TypeId
        if "Plane" not in kind and not ("Cylinder" in kind and inner):
            return None
        if "Cylinder" in kind and n.dot(q - f.Surface.Center) < 0:   # delik duvari: dolu govdesi yok
            return None
        sides.append(_slab(f.Surface, q, n, size, ch.at(ch.L / 2)[0]))
    whole = sides[0].fuse(sides[1]) if inner else sides[0].common(sides[1])
    if len(whole.Solids) != 1:
        return None
    whole = whole.Solids[0]
    probe = Part.Vertex(q)
    k = [i for i, e in enumerate(whole.Edges) if e.distToShape(probe)[0] < 1e-5]
    if len(k) != 1:
        return None
    done = _occt(_bare(whole, 1), [(k[0] + 1, r, r)])
    if done is None or not done.isValid():
        return None
    flat = [(f, n) for x in info for f, n in zip(x[5], x[2:4]) if "Plane" in f.Surface.TypeId]
    seen, bit = [], None
    depth = r * (1.0 + math.tan(a.getAngle(b) / 2)) * 1.05
    for f, n in flat:                                      # her duz yuzun siniri dik bir kalip
        if any(f.isSame(g) for g in seen):
            continue
        seen.append(f)
        mould = f.extrude(n * (depth if inner else -depth))
        bit = mould if bit is None else bit.common(mould)
    bit = bit.common(done) if inner else bit.cut(done)
    return bit


def _runout(base, job):
    """Kenar, komsu duvarin egri duvara teget gectigi yerde bitiyor: yuz sifira iner, yuvarlanan top tutunamaz, OCCT
    durur. Kenar uzatilmis gibi yapilir ama yalniz kucuk dolgu (ic kose) ya da pay (dis kose) kurulur; yuzlerin
    sinirinda yan duvar gibi dik kesilip govdeye eklenir / govdeden alinir. Duz - duz ve duz - dolu silindir
    kenarlar, sabit yaricap. (sekil, gecmis) ya da None."""
    ch, law = job
    if ch.closed or not law.constant:
        return None
    r = law.R[0]
    info = [_faces_at(base, ch.edges[x[0]]) for x in ch.items]
    q, t, a, b, inner, F = info[0]
    if len({x[4] for x in info}) != 1:                     # yarisi ic yarisi dis: ayri is
        return None
    bit = _bit(base, ch, info, r)
    if bit is None:
        return None
    if not bit.Solids or bit.Volume < 1e-9:
        return None
    return _apply(base, bit, ch.items[0][0], inner)


def _apply(base, bit, i0, inner, fuzzy=0.0, merge=True):
    """Kucuk parcayi govdeye ekle (ic kose) / govdeden al (dis kose); adlar: uzantilar kendi yuzunden, kalani i0
    kenarindan (ya da i0 = [(kenar, parca)] icinden en yakin parcanin kenarindan)."""
    A, B = _bare(base, 1), bit.copy()
    B.ElementMap = {}
    B.Tag = 2
    # dolgunun yuzleri: govdenin bir yuzunun uzantisi (adi oradan) ya da filletin kendisi (adi kenardan)
    names = {}
    bf = base.Faces
    surfs = [g.Surface for g in bf]
    for i, f in enumerate(B.Faces, 1):
        u0, u1, v0, v1 = f.ParameterRange
        M = [f.valueAt(u0 + (u1 - u0) * x, v0 + (v1 - v0) * y) for x, y in ((0.5, 0.5), (0.3, 0.6), (0.7, 0.2))]
        own = [j for j, g in enumerate(surfs, 1) if all(_near(m, g) for m in M)]
        if len(own) > 1:
            own = [min(own, key=lambda j: bf[j - 1].distToShape(f)[0])]
        src = i0 if not isinstance(i0, list) else min(i0, key=lambda x: max(x[1].distToShape(Part.Vertex(m))[0] for m in M))[0]
        names["Face%d" % i] = ("Face%d" % own[0], False) if own else ("Edge%d" % (src + 1), True)
    res = (A.fuse([B], fuzzy) if fuzzy else A.fuse(B)) if inner else A.cut([B], fuzzy) if fuzzy else A.cut(B)
    if len(res.Solids) != 1:
        return None
    same = {"%s%d" % (n, i): ("%s%d" % (n, i), False) for n, x in
            (("Face", base.Faces), ("Edge", base.Edges), ("Vertex", base.Vertexes)) for i in range(1, len(x) + 1)}
    res = res.Solids[0]
    h = _history(res, tags={1: same, 2: names})
    if merge is False:                                     # yuz bolunmediyse gerek yok: buyuk govdede 10 s
        return res, h
    flat_ = _bare(res, 3).removeSplitter()
    if merge == "quick":                                   # siki denetimi solve yapacak
        return (flat_.Solids[0], _history(flat_.Solids[0], h, bare=True)) if flat_.isValid() and len(flat_.Solids) == 1 else (res, h)
    if flat_.isValid() and len(flat_.Solids) == 1:         # yan duvarin uzantisi duvarla tek yuz olsun
        raw = (flat_.Solids[0], None)
        one = _tidy(raw)                                   # birlesme siki denetimden gecmezse ayri kalir
        if one is not raw:
            return one[0], _history(flat_.Solids[0], h, bare=True)
    return res, h


def _near(p, surf, tol=1e-4):
    try:
        return surf.value(*surf.parameter(p)).distanceToPoint(p) < tol
    except Exception:
        return False


def _groups(jobs):
    """Ortak kosesi olan zincirler ayni grupta: kosedeki kure yamasini OCCT birlikte kurmali."""
    out = []
    for j in jobs:
        V_ = [v for e in j[0].edges.values() for v in e.Vertexes]
        hit = [g for g in out if any(v.isSame(w) for v in V_ for w in g[1])]
        new = ([x for g in hit for x in g[0]] + [j], [w for g in hit for w in g[1]] + V_)
        out = [g for g in out if g not in hit] + [new]
    return [g[0] for g in out]


_nets = []                                 # [(govde, {kenar kodu: [(kenar, [yuzler])]})]: son govdelerin komsuluk listesi


def _faces_of(shape, e):
    """ancestorsOfType(e, Face), ama liste govde basina bir kez cikarilir: her sorguda butun govdeyi taramak 65 kenarlik
    zincirde paneli bir dakika kilitliyordu (olculdu)."""
    net = next((n for b, n in _nets if b.isSame(shape) and b.isEqual(shape)), None)
    if net is None:
        net = {}
        for f in shape.Faces:
            for x in f.Edges:
                row = net.setdefault(x.hashCode(), [])
                hit = next((h for h in row if h[0].isSame(x)), None)
                if hit is None:
                    row.append((x, [f]))
                elif not hit[1][-1].isSame(f):
                    hit[1].append(f)
        _nets.insert(0, (shape, net))
        del _nets[4:]
    return list(next((h[1] for h in net.get(e.hashCode(), ()) if h[0].isSame(e)), ()))


def _on(f, p, tol):
    """p yuzun uzerinde mi. Sinirli yuzey (BSpline) disaridaki noktayi kenarina yapistirir: uzakligi da bakilir."""
    uv = f.Surface.parameter(p)
    return f.isPartOfDomain(*uv) and f.Surface.value(*uv).distanceToPoint(p) < tol


def _into(f, q, t, n, eps):
    """q'da kenardan yuzun icine bakan birim yon ya da None (belirsiz)."""
    d = n.cross(t)
    if d.Length < 1e-9:
        return None
    d = d.normalize()
    hit = [x for x in (d, d * -1) if _on(f, q + x * eps, 0.5 * eps)]
    return hit[0] if len(hit) == 1 else None


def _inner(shape, e, q, t, a, b, F):
    """Ic kose mi: birinci yuz, ikincinin disina dogru gidiyorsa evet. Belirsizse kati sorulur (buyuk govdede 85 ms)."""
    eps = min(1e-3 * e.Length, 0.01)
    if len(F) == 2 and abs(t.Length - 1) < 1e-6:
        d = _into(F[0], q, t, a, eps)
        if d is not None and abs(d.dot(b)) > 0.1:         # neredeyse teget kenarda yerel bakis yanilabiliyor
            return d.dot(b) > 0
    solid = shape.Solids[0] if shape.Solids else shape
    return solid.isInside(q + (a - b) * eps, 1e-7, False)


def _faces_at(shape, e):
    """Kenarin ortasinda: (nokta, teget, normal 1, normal 2, ic kose mi, yuzler)."""
    u = sum(e.ParameterRange) / 2
    q = e.valueAt(u)
    F = _faces_of(shape, e)[:2]
    a, b = (f.normalAt(*f.Surface.parameter(q)) for f in F)
    return q, e.tangentAt(u), a, b, _inner(shape, e, q, e.tangentAt(u), a, b, F), F


def _wide(base, job):
    """Yaricap yuzun butun genisliginden de buyuk: fillet, iki duzlemin sonsuz kamasinda yapilir, govdeyle kesisimi
    alinir. Yalniz duz dis kenar, duz yuzler, sabit yaricap ve govde iki duzlemin de icindeyse. (sekil, gecmis)."""
    ch, law = job
    if len(ch.items) != 1 or not law.constant:
        return None
    e = ch.edges[ch.items[0][0]]
    q, t, a, b, inner, F = _faces_at(base, e)
    if inner or "Line" not in e.Curve.TypeId or any("Plane" not in f.Surface.TypeId for f in F):
        return None
    sec = _section(base, ch)
    if sec is None:
        return None
    x = [[(v - u).normalize() for u, v in zip(k, k[1:])] for k in sec[2]]
    reach = law.R[0] * math.tan(a.getAngle(b) / 2)
    for j in (0, 1):                                       # yuz bitti: ancak karsi duvar oteki yuze paralelse kesilir,
        if reach > sec[2][j][0].distanceToPoint(sec[2][j][1]) and \
                (len(x[j]) < 2 or x[j][1].cross(x[1 - j][0]).Length > 1e-3):   # egikse centik kalirdi (_steps)
            return None
    d1, d2 = t.cross(a), t.cross(b)                        # yuzlerin icine dogru, kenara dik
    d1, d2 = (d1 if d1.dot(b) < 0 else -d1), (d2 if d2.dot(a) < 0 else -d2)
    D = 4.0 * (base.BoundBox.DiagonalLength + law.R[0]) / max(d1.cross(d2).Length, 0.05)
    o = q - t * D
    P = [o, o + d1 * D, o + d1 * D + d2 * D, o + d2 * D]
    w = Part.Face(Part.makePolygon(P + P[:1])).extrude(t * (2 * D))
    if w.Volume < 0:
        w.reverse()
    k = [i for i, x in enumerate(w.Edges) if abs(x.Length - 2 * D) < 1e-6 * D and x.distToShape(Part.Vertex(q))[0] < 1e-6]
    if len(k) != 1 or abs(w.common(base).Volume - base.Volume) > 1e-6 * base.Volume:
        return None
    r = _occt(_bare(w, 1), [(k[0] + 1, law.R[0], law.R[0])])
    if r is None:
        return None
    hist = {}
    for i, f in enumerate(r.Faces, 1):
        if "Cylinder" in f.Surface.TypeId:
            hist["Face%d" % i] = ("Edge%d" % (ch.items[0][0] + 1), True)
    same = {"%s%d" % (n, i): ("%s%d" % (n, i), False) for n, x in
            (("Face", base.Faces), ("Edge", base.Edges), ("Vertex", base.Vertexes)) for i in range(1, len(x) + 1)}
    return _meet((base, same), (r, hist), False)


def _meet(x, y, inner):
    """Iki sonuc tek govdede: dis kosede ikisinin de biraktigi (kesisim), ic kosede ikisinin de doldurdugu (birlesim).
    Yaylar kesisirse sivri sirt, tam yarida bulusursa yarim daire cikar."""
    a, b = _bare(x[0], 1), _bare(y[0], 2)
    c = a.fuse(b) if inner else a.common(b)
    if len(c.Solids) != 1:
        return None
    c = c.Solids[0]
    return c, _history(c, tags={1: x[1], 2: y[1]})


def _section(base, ch, at=0.5):
    """Zincirin ortasinda (at: boyun orani) dik kesit: (nokta, eksen, [iki yana disari giden kirik cizgi]); duz kenarlar boyunca."""
    key = (base.hashCode(), at)
    if key not in ch.cuts:
        ch.cuts[key] = _cut_through(base, ch, at)
    return ch.cuts[key]


def _cut_through(base, ch, at):
    """Yuzden yuze yuruyerek: her adimda yalniz o yuz kesilir. Butun govdeyi kesmek 757 yuzlu bir govdede kenar basina
    onlarca saniye suruyor, panel FreeCAD'i donduruyordu (olculdu)."""
    m, ax = ch.at(ch.L * at)
    d = ax.dot(m)
    start = min(ch.edges.values(), key=lambda e: e.distToShape(Part.Vertex(m))[0])

    def lines(f, p):
        """Kesitin f uzerinde p'den baslayan parcalari: [(kenar, oteki uc)]."""
        out = []
        for w in f.copy().slice(ax, d):                    # kopyada: slice govdenin koselerini yerinde gevsetiyor (olculdu)
            for e in w.Edges:
                q = [e.valueAt(u) for u in e.ParameterRange]
                hit = [k for k in (0, 1) if q[k].distanceToPoint(p) < 1e-6]
                if len(hit) == 1:
                    out.append((e, q[1 - hit[0]]))
        return out

    def beyond(f, p):
        """p'de f'ye komsu yuzler."""
        out = []
        for e in f.Edges:
            if not e.Degenerated and _touches(e, p):
                out += [g for g in _faces_of(base, e) if not g.isSame(f) and not any(g.isSame(h) for h in out)]
        return out
    sides = []
    for f in _faces_of(base, start):
        first = lines(f, m)
        if len(first) != 1:
            return None
        pts, step = [m], first[0]
        while len(pts) < 14:                               # daha uzagi hicbir kurala gerekmez
            if "Line" not in step[0].Curve.TypeId or step[1].distanceToPoint(m) < 1e-6:
                break
            pts.append(step[1])
            on = [(g, x) for g in beyond(f, step[1]) for x in lines(g, step[1])]
            if len(on) != 1:
                break
            f, step = on[0]
        sides.append(pts)
    if len(sides) != 2 or min(len(x) for x in sides) < 2 or min(x[0].distanceToPoint(x[1]) for x in sides) < 1e-3:
        return None
    return m, ax, sides


def _steps(base, job, plain=False):
    """Yaricap yuze sigmayinca ne olur, kenara dik kesitte. Kural: hangi yuz once biterse top onun son kenarina dokunur
    (kenar yerinde kalir), oteki yuze teget oturur; o da biterse iki kenara dokunur. Biten yuzun arkasindaki yuz topa
    dogru donuyorsa (kademe) kenarda durmaz, o yuze teget oturur. Biten kenar da secilmisse (karsilikli kenarlar)
    karismaz: orada iki yay sirtta bulusur. Sabit yaricap.
    (kesit yuzu, zincir yonu, yay uzerinde 17 nokta) ya da None; yuzler yetiyorsa yalniz plain ile verilir."""
    ch, law = job
    if not law.constant or not plain and any("Line" not in ch.edges[x[0]].Curve.TypeId for x in ch.items):
        return None
    sec = _section(base, ch)
    if sec is None or any(_melts(base, ch, k) and law.R[0] * _spread(base, ch) > k[0].distanceToPoint(k[1]) for k in sec[2]):
        return None                                        # yuz yumusakca surup gidiyor: top durmaz, OCCT yuvarlar
    return _ball(ch, law.R[0], sec, plain, True) or _ball(ch, law.R[0], sec, plain, False)


def _ball(ch, r, sec, plain, climb):
    """_steps'in kesit hesabi. climb: topa dogru donen sonraki yuze gecilsin mi; sonuc vermezse kenarda durulur."""
    m, ax, sides = sec
    d = [(x[1] - x[0]).normalize() for x in sides]
    n = [d[1] - d[0] * d[0].dot(d[1]), d[0] - d[1] * d[0].dot(d[1])]     # merkezin oldugu yana bakan normaller
    if n[0].Length < 1e-6:
        return None
    n = [x.normalize() for x in n]
    k, first = [0, 0], True
    held = [None, None]                                    # topun yalniz dokundugu kenar
    c = T = None
    for _i in range(40):
        o = [sides[0][k[0]], sides[1][k[1]]]
        if held[0] is None and held[1] is None:            # iki dogruya da r uzaklikta merkez: c = o0 + d0 x + n0 r
            den = d[0].dot(n[1])
            if abs(den) < 1e-9:
                return None                                # karsilikli yuzler: iki duvara birden teget top yok
            c = o[0] + d[0] * ((r - (o[0] + n[0] * r - o[1]).dot(n[1])) / den) + n[0] * r
        elif None in held:                                 # bir kenardan gecer, oteki dogruya teget
            j = held.index(None)
            v = held[1 - j] - o[j]
            h = v.dot(n[j])
            if not 0.0 < h < 2.0 * r:
                return None
            c = o[j] + d[j] * (v.dot(d[j]) + math.sqrt(2.0 * r * h - h * h)) + n[j] * r
        else:                                              # iki kenardan da gecer
            v = held[1] - held[0]
            if v.Length >= 2.0 * r:
                return None
            if v.Length < 1e-6:
                return None
            u = (held[0] - m) - v * ((held[0] - m).dot(v) / v.dot(v))
            c = (held[0] + held[1]) * 0.5 + u.normalize() * math.sqrt(r * r - v.dot(v) / 4)
        t = [None if held[j] is not None else (c - o[j]).dot(d[j]) for j in (0, 1)]
        size = [sides[j][k[j] + 1].distanceToPoint(o[j]) for j in (0, 1)]
        over = [j for j in (0, 1) if t[j] is not None and t[j] > size[j] + 1e-7]
        if not over:
            if min([x for x in t if x is not None] + [0.0]) < -1e-7:
                return None
            T = [o[j] + d[j] * t[j] if held[j] is None else held[j] for j in (0, 1)]
            break
        j = max(over, key=lambda j: t[j] / size[j])
        first = False
        v = sides[j][k[j] + 1]
        if any(e.distToShape(Part.Vertex(v))[0] < 1e-6 for e in ch.others):
            return None
        e = (sides[j][k[j] + 2] - v).normalize() if k[j] + 2 < len(sides[j]) else None
        if not climb or e is None or e.dot(n[j]) < 1e-9 or held[1 - j] is None and e.cross(d[1 - j]).Length < 1e-3:
            held[j] = v                                    # arkasi topa donmuyor ya da oteki yuze paralel
            continue
        ne = (n[j] - e * n[j].dot(e)).normalize() if abs(n[j].dot(e)) < 1 - 1e-12 else d[j] * -1
        k[j] += 1
        d[j], n[j] = e, ne
    if T is None or first and not plain:
        return None
    a0, a1 = T[0] - c, T[1] - c
    bis = (a0 + a1)
    if bis.Length < 1e-9 or T[0].distanceToPoint(T[1]) < 1e-6:
        return None
    bis = bis.normalize()
    line = [T[0]] + [q for q in sides[0][k[0]:0:-1] if q.distanceToPoint(T[0]) > 1e-7] + [m] \
        + [q for q in sides[1][1:k[1] + 1] if q.distanceToPoint(T[1]) > 1e-7] + [T[1]]
    arc_ = Part.Arc(T[1], c + bis * r, T[0])
    E = [Part.makeLine(p, q) for p, q in zip(line, line[1:])] + [arc_.toShape()]
    face = Part.Face(Part.Wire(E))
    if not face.isValid():
        return None
    w = a0.getAngle(a1)
    P = [c + (a0 * math.sin(w * (1 - i / 16)) + a1 * math.sin(w * i / 16)) * (1.0 / math.sin(w)) for i in range(17)]
    return face, ax, P


def _overrun(base, job):
    """Yaricap komsu yuzu asiyor ama ne sonraki yuze gecilebiliyor (_steps) ne de karsida oteki yuze paralel duvar var:
    burada cikan her sonuc centiklidir, OCCT 'gecerli' dese de."""
    ch, law = job
    if ch.closed or not law.constant or any("Line" not in ch.edges[x[0]].Curve.TypeId for x in ch.items):
        return False
    sec = _section(base, ch)
    if sec is None:
        return False
    d = [[(v - u).normalize() for u, v in zip(k, k[1:])] for k in sec[2]]
    reach = law.R[0] * _spread(base, ch)
    over = [j for j in (0, 1) if reach > sec[2][j][0].distanceToPoint(sec[2][j][1]) * (1 + 1e-9)]
    over = [j for j in over if not _melts(base, ch, sec[2][j])]
    if not over or all(len(d[j]) > 1 and d[j][1].cross(d[1 - j][0]).Length < 1e-3 for j in over):
        return False
    return _steps(base, job) is None or not _even(base, ch)


def stepped(base, ch, law, fr):
    """Onizleme: yuz gecisi varsa zincirin iki ucundaki yay noktalari (dis yuzu bakana), yoksa None. Yuz asilmadiysa
    kesit hic alinmaz (surukleme hizli kalsin)."""
    if not law.constant or all(law.R[0] * f.k <= min(f.x1, f.x2) for f in fr[1:-1]):
        return None
    try:
        st = _steps(base, (ch, law)) if _even(base, ch) else None
    except Exception:
        return None
    if st is None:
        return None
    _face, ax, P = st
    rows = [[q + ax * x for q in P] for x in (-ch.L / 2, ch.L / 2)]
    f = fr[len(fr) // 2]
    if (P[-1] - P[0]).cross(ax).dot(f.a + f.b) < 0:
        rows.reverse()
    return rows


def _pieces(ch):
    """Zincirin her kenari tek basina: (zincir, basinda komsu var mi, sonunda komsu var mi)."""
    if ch.parts is not None:
        for c, _a, _b in ch.parts:
            c.others = list(ch.others) + [e for j, e in ch.edges.items() if j != c.items[0][0]]
        return ch.parts
    out = []
    for k, (i, fwd, _s, _n) in enumerate(ch.items):
        c = Chain(ch.shape, [(i, fwd)], ch.closed and len(ch.items) == 1, ch.edges)
        c.others = list(ch.others) + [e for j, e in ch.edges.items() if j != i]
        out.append((c, ch.closed or k > 0, ch.closed or k < len(ch.items) - 1))
    ch.parts = out
    return out


def _fill(base, ch, r, joints, inner):
    """Tek kenarin dolgusu / payi: _steps'teki kesit duz kenarda otelenir, yayda eksen cevresinde dondurulur. Uclar:
    zincirin komsusunda dik kesilir; duvara dayaniyorsa (ic kose) duvara kadar uzar, bosta bitiyorsa kenarin bittigi
    duz yuzde kesilir. Kati ya da None."""
    e = ch.edges[ch.items[0][0]]
    st = _steps(base, (ch, Law(ch, [], r)), True)
    if st is None:
        return None
    face, ax, P = st
    size = 3.0 * (base.BoundBox.DiagonalLength + r)
    solid = base.Solids[0]
    own = _faces_of(base, e)
    _q, _t, a, b, _i, _F = _faces_at(base, e)
    into = (a + b).normalize()
    line = "Line" in e.Curve.TypeId
    if not line and "Circle" not in e.Curve.TypeId:
        return None
    more, wall, cuts = [], [], []
    for s, joint in ((0.0, joints[0]), (ch.L, joints[1])):
        p, d = ch.at(s)
        d = d if s else d * -1
        wall.append(not joint and inner and _walled(solid, ch, p, d, into))
        if joint or wall[-1]:
            more.append(1.0 if wall[-1] else 0.0)
            continue
        F = [f for f in base.Faces if any(v.Point.distanceToPoint(p) < 1e-6 for v in f.Vertexes)
             and not any(f.isSame(g) for g in own)]
        if len(F) != 1 or "Plane" not in F[0].Surface.TypeId:
            return None
        n = F[0].normalAt(*F[0].Surface.parameter(p))
        if abs(n.dot(d)) < 1e-3:
            return None
        n = n if n.dot(d) > 0 else n * -1
        x = V(1, 0, 0) if abs(n.x) < 0.9 else V(0, 1, 0)
        cuts.append(_half(p, n, n.cross(x).normalize(), size))
        more.append(0.0 if n.dot(d) > 1 - 1e-9 else 1.0)
    mid = ch.at(ch.L / 2)[0]
    if line:
        far = [ch.L / 2 + k * base.BoundBox.DiagonalLength for k in more]
        start = face.translated(ax * -far[0])
        bit = start.extrude(ax * (far[0] + far[1]))
        tips = [start, face.translated(ax * far[1])]
    else:
        c, z = e.Curve.Center, e.Curve.Axis
        z = z if z.cross(mid - c).dot(ax) > 0 else z * -1
        out = (mid - c).normalize()
        if min((x - c).dot(out) for x in P + [v.Point for v in face.Vertexes]) < 1e-6:
            return None                                    # kesit donme eksenini asiyor: yuzey kendini keserdi
        full = math.degrees(ch.L / e.Curve.Radius)
        start = face.rotated(c, z, -full / 2)
        bit = start.revolve(c, z, 360.0 if ch.closed else full)
        tips = [start, face.rotated(c, z, full / 2)]
        for i, d in ((0, ch.at(0.0)[1] * -base.BoundBox.DiagonalLength), (1, ch.at(ch.L)[1] * base.BoundBox.DiagonalLength)):
            if more[i]:                                    # yay bitince teget dogrultuda duz devam eder
                bit = bit.fuse(tips[i].extrude(d))
                tips[i] = tips[i].translated(d)
    for h in cuts:
        bit = bit.common(h)
    if any(wall):                                          # duvarlarin icinde kalan atilir, kenara degen parca kalir
        near = Part.Vertex(mid)
        S = [x for x in bit.cut(base).Solids if x.distToShape(near)[0] < 1e-6]
        if len(S) != 1 or any(k and S[0].common(t).Area > 1e-6 for k, t in zip(wall, tips)):
            return None                                    # duvar alcak: dolgu ustunden tasti
        return S[0]
    return bit.Solids[0] if len(bit.Solids) == 1 else None


def _walled(solid, ch, p, d, into):
    """Kenar p ucunda (d disari) bir duvara mi dayaniyor."""
    eps = min(1e-3 * ch.L, 0.01)
    return solid.isInside(p + d * eps + into * (eps * 0.02), 1e-7, False)


def to_wall(base, ch, fr, row, last):
    """Onizleme: ic kosede uctaki yay noktalarinin duvara kadar uzatilmisi; kenar duvara dayanmiyorsa None."""
    f = fr[-1 if last else 0]
    p, d = ch.at(ch.L if last else 0.0)
    d = d if last else d * -1
    if last not in ch.walls:
        solid = base.Solids[0] if base.Solids else base
        F = near = None
        if not ch.closed and f.inner and _walled(solid, ch, p, d, (f.a + f.b).normalize()):
            own = [g for e in ch.edges.values() for g in _faces_of(base, e)]
            F = [g for g in base.Faces if not any(g.isSame(h) for h in own)]
            near = [g for g in F if any(v.Point.distanceToPoint(p) < 1e-6 for v in g.Vertexes)]
        ch.walls[last] = (F, near)
    F, near = ch.walls[last]
    if F is None:
        return None
    return _onto(near, row, d) or _onto(F, row, d)


def _onto(F, row, d):
    """row noktalarindan d yonunde F yuzlerinin en yakini; biri bosa giderse None."""
    out = []
    for q in row:
        best = None
        for g in F:
            try:
                hit = Part.Line(q, q + d).intersectCS(g.Surface)[0]
            except Exception:                              # paralel: kesisme yok
                continue
            for h in hit:
                h = V(h.X, h.Y, h.Z)
                x = (h - q).dot(d)
                if x > -1e-5 and (best is None or x < best[0]) and g.isInside(h, 1e-4, True):
                    best = (x, h)
        if best is None:
            return None
        out.append(best[1])
    return out


def _swallow(base, jobs, plain=False):
    """Yuzune sigmayan yaricap (_steps): birbirine degen kenarlarin dolgulari / paylari birlestirilip govdeye islenir.
    plain: sigan yaricapta da (OCCT'nin yapamadigi yerde). Yaricap yuzle tam ayni anda bitiyorsa yay o yuze boydan
    boya teget kapanir ve boolean orada kati vermez: on binde bir buyugu kurulur. (sekil, gecmis) ya da None."""
    if any(not law.constant for _c, law in jobs) or any(_mixed(base, j) for j in jobs) or not plain and not any(_held(base, j) for j in jobs):
        return None
    res = _joined(base, jobs)
    if res is not None and clean(res[0])[0]:
        return res
    more = []
    for ch, law in jobs:
        r = law.R[0]
        for c, _a, _b in _pieces(ch):
            lim = [q for q in _limits(base, c) if abs(r / q - 1) < 1e-4]
            if lim:
                q = max(lim) * (1 + 1e-4)
                a, b = (_steps(base, (c, Law(c, [], x)), True) for x in (r, q))
                if a is None or b is None or max(x.distanceToPoint(y) for x, y in zip(a[2], b[2])) > 0.05 * r:
                    return None                            # hemen ustunde kademe var: yaricap oraya atlardi
                r = q
        more.append((ch, Law(ch, [], r)))
    return _joined(base, more) if any(a[1].R[0] != b[1].R[0] for a, b in zip(jobs, more)) else None


def _widths(base, ch, at):
    """Iki yuz kenardan ne kadar uzaga gidiyor: [[p, yuzun bittigi yer]] ya da None (egri yuz). _section'in ilk adimi, kesmeden."""
    key = ("width", at)
    if key not in ch.cuts:
        ch.cuts[key] = None
        p, t = ch.at(ch.L * at)
        e = ch.edges[ch.edge_at(ch.L * at)[0]]
        out = []
        F = _faces_of(base, e)
        i = ("rims", ch.edge_at(ch.L * at)[0])
        if i not in ch.cuts:
            ch.cuts[i] = [_Rim(f, e) for f in F]
        rims = ch.cuts[i]
        for f, rim in zip(F, rims):
            d = _into(f, p, t, f.normalAt(*f.Surface.parameter(p)), min(1e-3 * e.Length, 0.01))
            w = rim.reach(p, d) if d is not None else 0.0
            if not 1e-3 < w < float("inf"):
                break
            out.append([p, p + d * w])
        if len(out) == 2:
            ch.cuts[key] = out
    return ch.cuts[key]


def _limits(base, ch, places=(0.5,)):
    """Topun iki yuze birden teget kalabildigi yaricaplar, yuz yuz. Yuzun oteki kenari da seciliyse genisligi
    ikisi paylasir."""
    out = []
    for at in places:
        sides = _widths(base, ch, at)
        if sides is None:
            continue
        k = _spread(base, ch)
        for x in sides:
            if _melts(base, ch, x):                        # yuz bitmiyor, arkasindakine teget suruyor
                continue
            w, more = x[0].distanceToPoint(x[1]), 0.0
            for c in ch.mates:
                if any(e.distToShape(Part.Vertex(x[1]))[0] < 1e-6 for e in c.edges.values()):
                    more = _spread(base, c)
            out.append(w / (k + more))
    return out


def largest(base, all_chains):
    """Secili kenarlarin hepsinde iki yuze birden teget kalan en buyuk yaricap ya da None (yuzler egri: olculemedi)."""
    out = []
    for ch in all_chains:
        for c, _a, _b in _pieces(ch):
            c.mates = [x for x in all_chains if x is not ch]
            out += _limits(base, c, (0.25, 0.5, 0.75))
    return min(out) if out else None


def _joined(base, jobs):
    """_swallow'un isi: parcalari kur, birlestir, govdeye isle."""
    I = [_faces_at(base, ch.edges[x[0]])[4] for ch, _l in jobs for x in ch.items]
    if len(set(I)) != 1:
        return None
    marks = []
    for ch, law in jobs:
        for c, j0, j1 in _pieces(ch):
            x = _fill(base, c, law.R[0], (j0, j1), I[0])
            if x is None:
                return None
            marks.append((c.items[0][0], x))
    bit = marks[0][1]
    if len(marks) > 1:
        bit = bit.multiFuse([x for _i, x in marks[1:]]).removeSplitter()
    if len(bit.Solids) != 1:
        return None
    bit = bit.Solids[0]
    res = _apply(base, bit, marks if len(marks) > 1 else marks[0][0], I[0])
    if res is None or abs(abs(res[0].Volume - base.Volume) - bit.Volume) > 1e-4 * bit.Volume:
        return None                                        # yuzler kenar boyunca ayni degil: kesit her yerde gecerli olmaz
    return res


def _touches(e, p, tol=1e-6):
    """Kenar p'den geciyor mu; once kutusuna bakilir (uzaklik olcumu pahali)."""
    b = e.BoundBox
    return b.XMin - tol <= p.x <= b.XMax + tol and b.YMin - tol <= p.y <= b.YMax + tol \
        and b.ZMin - tol <= p.z <= b.ZMax + tol and e.distToShape(Part.Vertex(p))[0] < tol


def _melts(base, ch, side):
    """Yuz bu yanda keskin kenarda degil, teget gecen bir kenarda mi bitiyor (arkasindaki yuzle kesintisiz)."""
    v = side[1]
    key = ("melt",) + tuple(round(x, 6) for x in v)
    if key not in ch.cuts:
        E = [e for i in ch.edges for f in _faces_of(base, ch.edges[i]) for e in f.Edges]
        E = [e for e in E if not e.Degenerated and _touches(e, v)]
        ch.cuts[key] = bool(E) and not any(_sharp(base, e) for e in E)
    return ch.cuts[key]


def _mixed(base, job):
    """Yaricap zincirin bir yerinde yuze sigmiyor ama yuzun genisligi orada degisiyor: sabit kenar kurali o parcada
    uygulanamaz; komsusunda tek basina uygulanirsa birlesme yerinde kilcik kalir (olculdu)."""
    ch, law = job
    for c, _a, _b in _pieces(ch):
        lim = _limits(base, c, (0.02, 0.25, 0.5, 0.75, 0.98))
        if lim and min(lim) < law.R[0] * (1 - 1e-6) and not _even(base, c):
            return True
    return False


def _held(base, job):
    """Zincirin herhangi bir kenarinda yaricap yuze sigmiyor ve kural butun zincirde uygulanabiliyor mu."""
    ch, law = job
    return law.constant and any(_short(base, c, law.R[0]) and _even(base, c) and _steps(base, (c, Law(c, [], law.R[0])), True) is not None
                                for c, _a, _b in _pieces(ch)) \
        and not _mixed(base, job)


def _even(base, ch):
    """Yuzler kenar boyunca ayni genislikte mi. Degilse (uca dogru sifira inen yuz) sabit kenar kurali uygulanmaz."""
    W = []
    for at in (0.2, 0.5, 0.8):
        sec = _section(base, ch, at)
        if sec is None:
            return False
        W.append(sorted(x[0].distanceToPoint(x[1]) for x in sec[2])[0])
    return max(W) - min(W) < 1e-3 * max(W)


def _short(base, ch, r):
    """Yaricap bu kenarin yuzlerinden birine sigmiyor (ya da tam bitiyor)."""
    W = _widths(base, ch, 0.5)
    return W is not None and r * _spread(base, ch) > min(x[0].distanceToPoint(x[1]) for x in W) * (1 - 1e-6)


def _tip(base, job):
    """Zincirin bir ucunda duz yuz sifira mi iniyor (kenar, yuzun oteki kenarina teget)."""
    ch, law = job
    if ch.closed or not law.constant:
        return False
    F = [f for x in ch.items for f in _faces_of(base, ch.edges[x[0]]) if "Plane" in f.Surface.TypeId]
    for s in (0.0, ch.L):
        p, d = ch.at(s)
        d = d * -1 if s else d
        for e in [e for f in F for e in f.Edges]:
            if any(e.isSame(c) for c in ch.edges.values()):
                continue
            P0, P1, t0, t1 = _ends(e)
            if P0.distanceToPoint(p) < 1e-6 and t0.getAngle(d) < 1e-3 or P1.distanceToPoint(p) < 1e-6 and (t1 * -1).getAngle(d) < 1e-3:
                return True
    return False


def _skew(base, g):
    """Birbirine degen ic koselerin duvarla acilari farkli mi (OCCT orada kose yamasi koyuyor)."""
    if len(g) < 2 or any(ch.closed or not law.constant for ch, law in g):
        return False
    I = [_faces_at(base, ch.edges[x[0]]) for ch, _l in g for x in ch.items]
    W = [x[2].getAngle(x[3]) for x in I]
    return all(x[4] for x in I) and max(W) - min(W) > 1e-3


def _crossing(base, jobs):
    """Her grup tek basina yapilip birlestirilir."""
    G = _groups(jobs)
    inner = {_faces_at(base, ch.edges[x[0]])[4] for ch, _l in jobs for x in ch.items}
    if len(inner) != 1 and len(G) > 1:                                    # dis ve ic kose karisik: ne kesisim ne birlesim dogru
        return None
    out = None
    for g in G:
        r = _swallow(base, g)
        r = r or (_runout(base, g[0]) if len(g) == 1 and _tip(base, g[0]) else None)
        if _skew(base, g):
            start = _reseam(base, g)                       # dikis fillet'in izindeyse once kenara
            moved = _carry(start, g) if start else None
            r = _through(start, _mitre(start[0], moved)) if moved else _mitre(base, g)
        r = r or _direct(base, g)
        if len(g) == 1 and (r is None or clean(r[0]) != (True, True) or not _fits(base, r[0], g)):
            r = _runout(base, g[0]) or _wide(base, g[0]) or r
        if r is None:
            return None
        out = r if out is None else _meet(out, r, inner == {True})
        if out is None:
            return None
    return out


def _solid_of(f, q, n, size, mid):
    """_slab gibi, delik duvari da olur: malzeme silindirin disinda."""
    su = f.Surface
    if "Cylinder" in su.TypeId:
        c = su.Center + su.Axis * (q - su.Center).dot(su.Axis)
        if n.dot(q - c) < 0:
            hole = _slab(su, q, n, size, mid)
            return Part.makeBox(4 * size, 4 * size, 2 * size, c - V(2 * size, 2 * size, size)).transformed(
                App.Placement(V(), App.Rotation(V(0, 0, 1), su.Axis), c).toMatrix()).cut(hole)
    return _slab(su, q, n, size, mid)


def _mitre(base, jobs):
    """Bir cikintinin dibini dolanan ic koseler (ortak duvar C, aralarinda keskin dis kenar): duvarla acilari farkliysa
    OCCT koseye, bir ucu sifira inen ucgen bir yama koyuyor. Burada her fillet kendi iki yuzunun sonsuz govdesinde
    yapilir; hepsinin ortak kismi, cikintinin dibini tam verir ve iki fillet kosede tek cizgide bulusur. Duvara yakin
    dilimi govdeye eklenir. (sekil, gecmis) ya da None."""
    if len(jobs) < 2:
        return None
    J = []
    for ch, law in jobs:
        if ch.closed or not law.constant:
            return None
        info = [_faces_at(base, ch.edges[x[0]]) for x in ch.items]
        if any(not x[4] for x in info):
            return None
        J.append((ch, law, info))
    walls = [f for f in J[0][2][0][5] if all(any(f.isSame(g) for g in x[2][0][5]) for x in J)]
    if len(walls) != 1:                                    # hepsi ayni duvara degmeli
        return None
    C = walls[0]
    size = 2.0 * base.BoundBox.DiagonalLength
    q0, _t, a0, b0, _i, F0 = J[0][2][0]
    nC = a0 if F0[0].isSame(C) else b0
    wall = _solid_of(C, q0, nC, size, J[0][0].at(J[0][0].L / 2)[0])
    local, own, blends, deep = None, [], [], 0.0
    for ch, law, info in J:
        q, _t, a, b, _i, F = info[0]
        k = 0 if F[0].isSame(C) else 1
        P, n = F[1 - k], (b, a)[k]
        if "Plane" not in P.Surface.TypeId or not ("Plane" in C.Surface.TypeId or "Cylinder" in C.Surface.TypeId):
            return None
        whole = _solid_of(P, q, n, size, q).fuse(wall)
        e = [i for i, x in enumerate(whole.Edges) if x.distToShape(Part.Vertex(q))[0] < 1e-5]
        if len(whole.Solids) != 1 or len(e) != 1:
            return None
        done = _occt(_bare(whole.Solids[0], 1), [(e[0] + 1, law.R[0], law.R[0])])
        if done is None or not done.isValid():
            return None
        m = ch.at(ch.L / 2)[0]                             # fillet yuzu: kenarin ortasindan iceri bakan yayin uzerinde
        near = q + _bisector(info, law.R[0])
        blends.append([f.Surface for f in done.Faces if "Plane" not in f.Surface.TypeId
                       and not _near(m, f.Surface) and _near(near, f.Surface, 0.05 * law.R[0])])
        own.append(P)
        deep = max(deep, law.R[0] * math.tan(a.getAngle(b) / 2))
        local = done if local is None else local.common(done)
    joints = 0
    for i, (ch, _law, _info) in enumerate(J):
        for p in (ch.at(0.0)[0], ch.at(ch.L)[0]):
            other = [f for f in base.Faces if not f.isSame(C) and not f.isSame(own[i])
                     and any(v.Point.distanceToPoint(p) < 1e-6 for v in f.Vertexes)]
            if len(other) != 1 or "Plane" not in other[0].Surface.TypeId:
                return None
            f = other[0]
            m = f.normalAt(*f.Surface.parameter(p))
            if m.dot(own[i].CenterOfMass - p) > 0:         # kose ice dogru kapaniyor: baska is
                return None
            if any(f.isSame(g) for g in own):
                joints += 1
            else:                                          # secilmemis yan: fillet onun hizasinda duz biter
                local = local.common(_solid_of(f, p, m, size, p).fuse(wall))
    if not joints:
        return None
    # duvarin onundeki dilim: fillet'lerin cikintidaki izinden biraz kalin
    deep *= 1.2
    if "Plane" in C.Surface.TypeId:
        zone = _slab(C.Surface, q0 + nC * deep, nC, size, q0).cut(wall)
    else:
        su = C.Surface
        c = su.Center + su.Axis * (q0 - su.Center).dot(su.Axis)
        R, R2 = su.Radius, su.Radius + (deep if nC.dot(q0 - c) > 0 else -deep)
        if R2 <= 0:
            return None
        away = c * 2 - J[0][0].at(J[0][0].L / 2)[0]
        ring = [Part.makeCylinder(x, 2 * size, c - su.Axis * size, su.Axis) for x in (max(R, R2), min(R, R2))]
        d = ring[0].Faces[0].Surface.value(0.0, 0.0) - c
        d, away = d - su.Axis * d.dot(su.Axis), away - c
        away = away - su.Axis * away.dot(su.Axis)
        turn = math.degrees(d.getAngle(away)) * (1 if d.cross(away).dot(su.Axis) >= 0 else -1)
        zone = ring[0].cut(ring[1]).rotated(c, su.Axis, turn)
    probe = Part.makeCompound([e for ch, _l, _i in J for e in ch.edges.values()])
    foot = [x for x in local.common(zone).Solids if x.distToShape(probe)[0] < 1e-6]
    if len(foot) != 1:
        return None
    A, B = _bare(base, 1), foot[0].copy()
    B.ElementMap = {}
    B.Tag = 2
    names, bs = {}, [f.Surface for f in base.Faces]
    for k, f in enumerate(B.Faces, 1):
        u0, u1, v0, v1 = f.ParameterRange
        m = f.valueAt((u0 + u1) / 2, (v0 + v1) / 2)
        hit = [x for x in range(len(J)) if any(_near(m, g) for g in blends[x])]
        mine = [x for x, g in enumerate(bs, 1) if _near(m, g)]
        if hit:
            names["Face%d" % k] = ("Edge%d" % (J[hit[0]][0].items[0][0] + 1), True)
        elif mine:
            names["Face%d" % k] = ("Face%d" % mine[0], False)
    same = {"%s%d" % (n, i): ("%s%d" % (n, i), False) for n, x in
            (("Face", base.Faces), ("Edge", base.Edges), ("Vertex", base.Vertexes)) for i in range(1, len(x) + 1)}
    res = A.fuse(B)
    if len(res.Solids) != 1:
        return None
    res = res.Solids[0]
    h = _history(res, tags={1: same, 2: names})
    one = _bare(res, 3).removeSplitter()
    if not one.isValid() or len(one.Solids) != 1:
        return res, h
    return one.Solids[0], _history(one.Solids[0], h, bare=True)


def _bisector(info, r):
    """Kenardan fillet yuzunun ortasina giden vektor (ilk kesit)."""
    _q, _t, a, b, _i, _F = info[0]
    m = (a + b).normalize()
    w = a.getAngle(b) / 2
    return m * (r / math.cos(w) - r)


def _floor(base, jobs):
    """Butun ic koselerin ortak duz tabani: (nokta, normal) ya da None."""
    I = [_faces_at(base, ch.edges[x[0]]) for ch, _l in jobs for x in ch.items]
    if any(not law.constant for _c, law in jobs) or any(not x[4] for x in I):
        return None
    for q, n, f in ((I[0][0], I[0][2 + k], I[0][5][k]) for k in (0, 1)):
        if "Plane" in f.Surface.TypeId and all(any("Plane" in g.Surface.TypeId and m.dot(n) > 1 - 1e-9 and abs((x[0] - q).dot(n)) < 1e-6
                                                   for m, g in zip(x[2:4], x[5])) for x in I):
            return q, n
    return None


def _at_rim(base, jobs):
    """Taban, cikintinin bir kosesinde (iki secili zincir orada bulusuyor) ya da teget noktasinda sifira iniyor mu."""
    fl = _floor(base, jobs)
    if fl is None or any(all(_short(base, c, law.R[0]) for c, _a, _b in _pieces(ch)) for ch, law in jobs):
        return False
    ends = [ch.at(s)[0] for ch, _l in jobs if not ch.closed for s in (0.0, ch.L)]
    mine = [e for ch, _l in jobs for e in ch.edges.values()]
    for p in ends:
        if sum(p.distanceToPoint(x) < 1e-6 for x in ends) < 2 and not any(_tip(base, j) for j in jobs):
            continue
        for e in base.Edges:                               # tabanin secilmemis dis kenari bu noktadan geciyor
            if e.Degenerated or any(e.isSame(x) for x in mine) or not any(v.Point.distanceToPoint(p) < 1e-6 for v in e.Vertexes):
                continue
            if all(abs((e.valueAt(u) - fl[0]).dot(fl[1])) < 1e-6 for u in e.ParameterRange + (sum(e.ParameterRange) / 2,)) \
                    and not _faces_at(base, e)[4]:
                return True
    return False


def _straight(e):
    """Kenar gercekte duz mu (egimli Pad'in kenarlari BSpline olarak kayitli)."""
    a, b = (e.valueAt(u) for u in e.ParameterRange)
    return a.distanceToPoint(b) > 1e-7 and abs(e.Length - a.distanceToPoint(b)) < 1e-7 * (1 + e.Length)


def _level(f):
    """Yuz gercekte duz mu."""
    if "Plane" in f.Surface.TypeId:
        return True
    u0, u1, v0, v1 = f.ParameterRange
    G = [(u0 + (u1 - u0) * x, v0 + (v1 - v0) * y) for x in (0.1, 0.5, 0.9) for y in (0.1, 0.5, 0.9)]
    p, n = f.valueAt(*G[4]), f.normalAt(*G[4])
    return all(abs((f.valueAt(*g) - p).dot(n)) < 1e-6 and f.normalAt(*g).getAngle(n) < 1e-6 for g in G)


def _three(base, job, tall=1.3):
    """Uclu kural (Sedat Kuran): secilen duz dip kenari, tabanin dis kenari ve uclarda yukari cikan iki kenar. Iki dik kenar
    ayni duvarda oldugundan bir tepede bulusur ya da paraleldir; tabanin dis kenarindan o tepeye yukselen duvar ikisine de
    yaslanir. Fillet'in bu duvarin icinde kalan parcasi kosede tam dik kenarda biter, komsusuna karismaz; alttaki duvarin
    egimi onemsizdir. (parca, tabanin kosedeki en dar acisi) ya da None."""
    ch, law = job
    if len(ch.items) != 1 or ch.closed or not law.constant:
        return None
    i = ch.items[0][0]
    e = ch.edges[i]
    q, t, a, b, inner, F = _faces_at(base, e)
    if not inner or not _straight(e) or not all(_level(f) for f in F):
        return None
    ends = [v.Point for v in e.Vertexes]
    t = V(t).normalize()

    def side(f):
        """Yuzun kenarlari, uclardan e'den baska cikan: [yon], yon birim."""
        out = []
        for p in ends:
            d = None
            for x in f.Edges:
                if x.isSame(e) or x.Degenerated:
                    continue
                P0, P1, t0, t1 = _ends(x)
                if P0.distanceToPoint(p) < 1e-6 or P1.distanceToPoint(p) < 1e-6:
                    if d is not None:
                        return None
                    d = (t0 if P0.distanceToPoint(p) < 1e-6 else t1 * -1, x)
            if d is None:
                return None
            out.append(d)
        return out

    def outward(k):
        """Uclarda taban F[k]'nin kenari disari donuk mu (secilmemis, dis kose)."""
        s = side(F[k])
        return s if s and not any(_faces_at(base, x)[4] for _d, x in s) else None
    best = None
    for k in (0, 1):                                       # taban: dis kenari uclardan gecen yuz; digeri duvar
        floor, wall, n, m = F[k], F[1 - k], (a, b)[k], (b, a)[k]
        rim, up = outward(k), side(wall)
        if not rim or not up or len(floor.Wires) != 1 or not all(_straight(x) for _d, x in up):
            continue
        mid = [(ends[1] - ends[0]).normalize(), (ends[0] - ends[1]).normalize()]
        narrow = min(d.getAngle(z) for (d, _x), z in zip(rim, mid))
        if best is None or narrow < best[0]:
            best = (narrow, floor, n, m, [d for d, _x in up])
    if best is None:
        return None
    narrow, floor, n, m, up = best
    R = law.R[0]
    u, w = m - n * m.dot(n), n - m * n.dot(m)
    if min(u.Length, w.Length) < 1e-6:
        return None
    u, w = u.normalize(), w.normalize()
    reach = R / math.tan(u.getAngle(w) / 2)
    rise = reach * w.dot(n)                                # fillet'in duvarda ciktigi yukseklik
    if any(d.dot(n) < 1e-3 for d in up):
        return None
    d0, d1 = (d * (1 / d.dot(n)) for d in up)              # bir birim yukselirken yana kayma
    span, close = (ends[1] - ends[0]).dot(mid[0]), (d0 - d1).dot(mid[0])
    high = tall * rise + 1e-3
    out = floor.OuterWire
    if abs(close) < 1e-9:
        body = Part.Face(out).extrude(d0 * high)
    else:
        top = span / close                                 # tepenin yuksekligi (eksi: duvar yukari dogru aciliyor)
        if top > 0:
            if rise > 0.95 * top:
                return None
            high = min(high, 0.98 * top)
        apex, k = ends[0] + d0 * top, 1.0 - high / top
        M = App.Matrix()
        M.move(apex * -1)
        M.scale(k, k, k)
        M.move(apex)
        body = Part.makeLoft([out, out.transformGeometry(M).Wires[0]], True, True)
    if not body.Solids:
        return None
    body = body.Solids[0]
    if body.Volume < 0:
        body.reverse()
    c = q + u * reach + n * R
    far = 2.0 * base.BoundBox.DiagonalLength
    A, B, Q = (x - t * far for x in (q + u * reach, q + w * reach, q))
    C = c + (q - c).normalize() * R - t * far
    strip = Part.Face(Part.Wire([Part.Arc(A, C, B).toShape()] + Part.makePolygon(   # duvarin ve tabanin arkasina tasar: orada
        [B, B - m * R, Q - (m + n) * R, A - n * R, A]).Edges)).extrude(t * (2 * far))                 # body kirpar, yuzler ust uste gelmez
    bit = strip.common(body)
    bits = [x for x in bit.Solids if x.distToShape(Part.Vertex(q))[0] < 1e-6]
    return (bits[0], narrow) if len(bits) == 1 and bits[0].isValid() else None


def _ringed(base, jobs, need=False):
    """Her kenar uclu kuralla (_three), hepsi birlikte govdeye. need: yalniz taban bir kosede daraliyor mu (89 dereceden dar).
    Parcalar govdeye tam degiyor; OCCT birlesimi bazi yaricaplarda dagitiyor: duvar boyu ve hosgoru degistirilip denenir."""
    for tall in (1.3, 1.7, 2.3):
        got = [(j[0].items[0][0], _three(base, j, tall)) for j in jobs]
        if need:
            if all(x for _i, x in got):
                return any(x[1] < math.radians(89) for _i, x in got)
            continue
        if not all(x for _i, x in got):
            continue
        want = sum(x[0].Volume for _i, x in got)
        bit = got[0][1][0] if len(got) == 1 else Part.makeCompound([x[0] for _i, x in got])
        for fuzzy in (1e-5, 3e-4, 1e-3):
            rough = _bare(base, 0).fuse([bit], fuzzy)      # ucuz deneme; adlar ve denetim yalniz tutana
            if len(rough.Solids) != 1 or not rough.isValid() or abs(rough.Volume - base.Volume - want) > 0.01 * want + 1e-6 * base.Volume:
                continue
            res = _apply(base, bit, [(i, x[0]) for i, x in got], True, fuzzy)
            if res is not None and usable(res[0]):
                return res
    return False if need else None


def _trimmed(base, jobs):
    """Taban kenarinda bitmiyormus gibi uzatilir, fillet o genis duzlemde yapilir, tabanin yan duvarlari yukari uzatilip
    tasan kisim kirpilir. Yan duvarlar tabana dik olmali. (sekil, gecmis) ya da None."""
    fl = _floor(base, jobs)
    if fl is None:
        return None
    q, n = fl
    raw = _bare(base, 0)
    size, high = 2.0 * base.BoundBox.DiagonalLength, 3.0 * max(law.R[0] for _c, law in jobs)
    turn = App.Placement(q, App.Rotation(V(0, 0, 1), n))
    feet = [(i, ch.edges[i]) for ch, _l in jobs for i in ch.edges]

    def block(h0, h1):
        b = Part.makeBox(2 * size, 2 * size, h1 - h0, V(-size, -size, h0))
        b.Placement = turn
        return b
    probe = Part.makeCompound([e for _i, e in feet])
    boss = [x for x in raw.common(block(0.0, size)).Solids if x.distToShape(probe)[0] < 1e-6]
    if not boss:
        return None
    # tabanin hemen altindaki kesit: uzatilan yan duvarlarin izi
    cut = []
    for d in (1e-3, 0.05):
        W = [w for w in raw.copy().slice(n, n.dot(q) - d) if w.isClosed()]
        f = Part.makeFace(W, "Part::FaceMakerBullseye").Faces if W else []
        f = [x for x in f if all(x.distToShape(Part.Vertex(e.CenterOfMass - n * d))[0] < 1e-5 for _i, e in feet)]
        if len(f) != 1:
            return None
        cut.append(f[0])
    if abs(cut[0].Area - cut[1].Area) > 1e-5 * cut[0].Area:                # yan duvar egik
        return None
    wide = block(-0.1 * size, 0.0).fuse(boss).removeSplitter()
    if len(wide.Solids) != 1:
        return None
    wide = _bare(wide.Solids[0], 1)
    mid = [e.valueAt(sum(e.ParameterRange) / 2) for _i, e in feet]
    idx = [i for i, e in enumerate(wide.Edges) if not e.Degenerated and any(
        e.valueAt(sum(e.ParameterRange) / 2).distanceToPoint(m) < 1e-5 for m in mid)]
    if len(idx) != len(feet):
        return None
    if max(law.R[0] for _c, law in jobs) - min(law.R[0] for _c, law in jobs) > 1e-9:
        return None
    done = _direct(wide, _outer_first(wide, [(c, Law(c, [], jobs[0][1].R[0])) for c in chains(wide, idx)]))
    if done is None or not usable(done[0]):
        return None
    column = cut[0].extrude(n * high)
    column.translate(n * 1e-3)
    where = [(i, e) for i, e in feet]
    if len(boss) == 1 and len(done[0].Solids) == 1 and all(x[0] in idx for c in chains(wide, idx) for x in c.items):
        # cikintinin tamami (fillet'iyle) kirpilip govdeyle birlestirilir: ince parcadan cok daha saglam (olculdu)
        tall = cut[0].extrude(n * (size + 1.0))
        tall.translate(n * 1e-3)
        full = _bare(done[0], 0).common(tall)
        more = full.Volume - boss[0].Volume
        if len(full.Solids) == 1 and more > 0:
            got = _apply(base, full.Solids[0], where, True)
            # secilmemis yanda OCCT cikintidan da yiyor: hacim tutmuyorsa asagidaki yol
            if got is not None and usable(got[0]) and abs(got[0].Volume - base.Volume - more) < 0.005 * more:
                return got
    bit = _bare(done[0], 0).cut(_bare(wide, 0)).common(column)
    # genis duzlemde teget kenarlar tek zincir olur: secilmemis yanin parcasi alinmaz
    bits = [x for x in bit.Solids if x.Volume > 1e-6 and any(x.distToShape(Part.Vertex(m))[0] < 1e-5 for m in mid)]
    cur = None
    for x in bits:                                         # yanlar birbirine degmiyorsa birer birer
        got = _apply(base if cur is None else cur[0], x, where, True)
        if got is None:
            return None
        cur = got if cur is None else (got[0], {k: (cur[1][v[0]][0], cur[1][v[0]][1]) if not v[1] and v[0] in cur[1] else v
                                               for k, v in got[1].items() if v[1] or v[0] in cur[1]})
    return cur


SEAM = math.radians(5.0)                   # kesitte bundan az kirilan iki duvar parcasi tek duvar sayilir


class _Side(object):
    """Kesitte koseden baslayan duvar cizgisi: yuz sinirlarina bakmadan puruzsuz suren kenarlar. at(s): (nokta, teget)."""

    def __init__(self, first, p, rest, room, loose):
        self.parts, self.L, used = [], 0.0, []
        e, q, t = first, p, None
        while e is not None and self.L < room:
            fwd = e.valueAt(e.FirstParameter).distanceToPoint(q) <= e.valueAt(e.LastParameter).distanceToPoint(q)
            self.parts.append((e, fwd, self.L, e.Length))
            self.L += e.Length
            used.append(e)
            u = e.LastParameter if fwd else e.FirstParameter
            q, t = e.valueAt(u), e.tangentAt(u) * (1 if fwd else -1)
            e = None
            for x in rest:
                if any(x.isSame(y) for y in used):
                    continue
                for v, k in ((x.FirstParameter, 1), (x.LastParameter, -1)):
                    if e is None and x.valueAt(v).distanceToPoint(q) < loose and (x.tangentAt(v) * k).getAngle(t) < SEAM:
                        e = x

    def at(self, s):
        s = min(max(s, 0.0), self.L)
        e, fwd, s0, n = next(x for x in reversed(self.parts) if s >= x[2] - 1e-12)
        u = e.getParameterByLength(min(max(s - s0 if fwd else n - s + s0, 0.0), n))
        return e.valueAt(u), e.tangentAt(u).normalize() * (1 if fwd else -1)

    def upto(self, s):
        """Koseden s'ye kadarki kenarlar."""
        out = []
        for e, fwd, s0, n in self.parts:
            d = min(s - s0, n)
            if d > 1e-7:
                a = e.getParameterByLength(0.0 if fwd else n - d)
                b = e.getParameterByLength(d if fwd else n)
                out.append(e.Curve.toShape(a, b))
        return out


def _profiled(base, jobs, ask=False):
    """Duz kenar, ona paralel duvarlar: fillet kesitte cozulur. Duvari bolen yuz sinirlari (ayni duzlemde ya da yumusak suren)
    topu durdurmaz. Uclarda kenara dik duz yuz olmali. ask: yalniz, top ilk yuzun disina tasiyor mu. (sekil, gecmis) ya da None."""
    cur, over = None, False
    for ch, law in jobs:
        if ch.closed or not law.constant or len(ch.items) != 1:
            return None
        e, R = ch.edges[ch.items[0][0]], law.R[0]
        if not _straight(e):
            return None
        q, _t, a, b, inner, F = _faces_at(base, e)
        (p0, t), p1 = ch.at(0.0), ch.at(ch.L)[0]
        t = V(t).normalize()
        for p in (p0, p1):                                 # uctaki yuzler: kenara dik
            ends = [f for f in base.Faces if not any(f.isSame(g) for g in F) and f.distToShape(Part.Vertex(p))[0] < 1e-6]
            if not any(abs(f.normalAt(*f.Surface.parameter(p)).dot(t)) > 1 - 1e-6 for f in ends):
                return None
        first = []
        loose = min(max([1e-5] + [1.1 * v.Tolerance for v in e.Vertexes]), 0.01)     # Pocket'in kosesi 0.00005 mm acik olabiliyor (olculdu)
        for p in (p0, p1):                                 # duvarlarin uc duzlemindeki kendi kenarlari: kesitten daha kesin
            W = [x.translated(q - p) for x in base.Edges if not x.Degenerated and all(
                abs((x.valueAt(x.FirstParameter + (x.LastParameter - x.FirstParameter) * k / 4) - p).dot(t)) < 1e-6 for k in range(5))]
            first = [x for x in W if min(x.valueAt(u).distanceToPoint(q) for u in x.ParameterRange) < loose]
            if len(first) == 2:
                break
        if len(first) != 2:
            return None
        room = 4.0 * R * max(1.0, _spread(base, ch))
        A, B = (_Side(x, q, W, room, loose) for x in first)
        mid = (a + b) * (1 if inner else -1)               # topun bulundugu yan

        def centre(S, s):
            p, d = S.at(s)
            n = t.cross(d)
            if n.dot(S.turn) < 0:
                n = n * -1
            return p + n * R, p, d
        for S, O in ((A, B), (B, A)):                      # kesitte duvarin top tarafina bakan dikmesi
            S.turn = t.cross(S.at(0.0)[1])
            if S.turn.dot(mid) < 0:
                S.turn = S.turn * -1
        # iki duvarin R kadar oteleri nerede kesisiyor: once kaba, sonra ince
        N = 60
        PA, PB = ([centre(S, S.L * k / N)[0] for k in range(N + 1)] for S in (A, B))
        u = t.cross(V(1, 0, 0) if abs(t.x) < 0.9 else V(0, 1, 0)).normalize()
        w = t.cross(u)
        hit = None
        for i in range(N):
            for j in range(N):
                x, y, z = PA[i + 1] - PA[i], PB[j + 1] - PB[j], PB[j] - PA[i]
                D = x.dot(u) * y.dot(w) - x.dot(w) * y.dot(u)
                if abs(D) < 1e-15:
                    continue
                f = (z.dot(u) * y.dot(w) - z.dot(w) * y.dot(u)) / D
                g = (z.dot(u) * x.dot(w) - z.dot(w) * x.dot(u)) / D
                if -1e-9 <= f <= 1 + 1e-9 and -1e-9 <= g <= 1 + 1e-9 and (hit is None or i + j < hit[0]):
                    hit = (i + j, A.L * (i + f) / N, B.L * (j + g) / N)
        if hit is None:
            return None
        s, r = hit[1:]
        for _k in range(40):
            (c0, _p, _d), (c1, _q, _e) = centre(A, s), centre(B, r)
            z = c1 - c0
            if z.Length < 1e-10:
                break
            h = 1e-6 * R
            x, y = (centre(A, s + h)[0] - centre(A, s - h)[0]) * (0.5 / h), (centre(B, r + h)[0] - centre(B, r - h)[0]) * (0.5 / h)
            D = x.dot(u) * y.dot(w) - x.dot(w) * y.dot(u)
            if abs(D) < 1e-15:
                return None
            s += (z.dot(u) * y.dot(w) - z.dot(w) * y.dot(u)) / D
            r += (z.dot(u) * x.dot(w) - z.dot(w) * x.dot(u)) / D
        (c0, pa, _d), (c1, pb, _e) = centre(A, s), centre(B, r)
        if (c1 - c0).Length > 1e-7 or not 0 < s < A.L or not 0 < r < B.L:
            return None
        if Part.Vertex(c0).distToShape(Part.makeCompound(W))[0] < R - 1e-5:         # top baska bir duvara giriyor
            return None
        # gevsek kosede OCCT uzun uzun deneyip vazgeciyor: orada da bu kural one gecer
        over = over or loose > 1e-4 or s > A.parts[0][3] - 1e-6 or r > B.parts[0][3] - 1e-6
        if ask:
            continue
        far = c0 + (q - c0).normalize() * R
        g = A.at(0.0)[0] - B.at(0.0)[0]                    # aciklik: B tarafi A'nin ucuna tasinir
        ring = A.upto(s) + [Part.Arc(pa, far, pb + g).toShape()] + [x.translated(g) for x in B.upto(r)]
        face = Part.Face(Part.Wire(Part.__sortEdges__(ring)))
        if not face.isValid():
            return None
        bit = face.translated(t * -(q - p0).dot(t)).extrude(p1 - p0)
        if bit.Volume < 0:
            bit.reverse()
        same = _bare(base, 0).common(_bare(bit, 0)).Volume
        if abs(same - (0.0 if inner else bit.Volume)) > 1e-4 * bit.Volume:           # dolgu boslukta, pay malzemede olmali
            return None
        src = base if cur is None else cur[0]
        for fuzzy in (0.0, 2.0 * loose) if inner else (0.0,):
            got = _apply(src, bit, list(ch.edges.items()), inner, fuzzy, merge="quick")
            if got is not None and usable(got[0]) and \
                    abs(abs(got[0].Volume - src.Volume) - bit.Volume) < max(1e-3 * bit.Volume, 1e-6 * src.Volume):
                break
        else:
            return None
        if cur is not None:                                # kenar adlari hep asil govdenin; oteki adlar zincirlenir
            got = (got[0], {k: v if v[1] and v[0].startswith("Edge") else cur[1][v[0]] for k, v in got[1].items()
                            if v[1] and v[0].startswith("Edge") or v[0] in cur[1]})
        cur = got
    return over if ask else cur


# ------------------------------------------------------------------ parcali yuzlerin uzerinden yuvarlanan top (Sedat Kuran)
# Kenarin bir yani birbirine yumusak baglanan cok sayida kucuk yuzse OCCT bir yuzden otekine gecemiyor. Burada her yan tek yuzey
# sayilir: topun merkezi adim adim bulunur (iki yana da yaricap kadar uzak), degme yerlerinden yuzey ve kesici kurulur.
class _Skin(object):
    """Kenarin bir yaninda yumusak suren butun yuzler, tek yuzey gibi."""

    def __init__(self, base, seeds, avoid, reach, line):
        F, todo = list(seeds), list(seeds)
        while todo:
            f = todo.pop()
            for e in f.Edges:
                if e.Degenerated or e.isSeam(f) or e.distToShape(line)[0] > reach:
                    continue
                p = e.valueAt(sum(e.ParameterRange) / 2)
                for g in _faces_of(base, e):
                    if any(g.isSame(x) for x in F) or any(g.isSame(x) for x in avoid):
                        continue
                    if f.normalAt(*f.Surface.parameter(p)).getAngle(g.normalAt(*g.Surface.parameter(p))) < SEAM:
                        F.append(g)
                        todo.append(g)
        self.faces, self.boxes, self.last = F, [f.BoundBox for f in F], 0

    def near(self, c):
        """(uzaklik, nokta, yuz)."""
        v, best = Part.Vertex(c), None
        for i in [self.last] + [k for k in range(len(self.faces)) if k != self.last]:
            if best is not None:
                b = self.boxes[i]
                if V(max(b.XMin - c.x, 0, c.x - b.XMax), max(b.YMin - c.y, 0, c.y - b.YMax),
                     max(b.ZMin - c.z, 0, c.z - b.ZMax)).Length >= best[0]:
                    continue
            d, pts = self.faces[i].distToShape(v)[:2]
            if best is None or d < best[0] - 1e-12:
                best = (d, pts[0][0], i)
        self.last = best[2]
        return best[0], best[1], self.faces[best[2]]


def _seat(A, B, p, t, n, r, side, c=None):
    """Topun yeri: merkezi p'deki dik duzlemde, iki yana da r uzaklikta: (merkez, degme yeri A, B) ya da None (yuzun sonunda kaliyor)."""
    if c is None:
        c = p - (n[0] + n[1]) * (side * r / (1 + n[0].dot(n[1])))
    for _k in range(60):
        c = c - t * (c - p).dot(t)
        (da, qa, fa), (db, qb, fb) = A.near(c), B.near(c)
        if da < 1e-9 or db < 1e-9:
            return None
        a, b, ea, eb = (c - qa) * (1 / da), (c - qb) * (1 / db), r - da, r - db
        if max(abs(ea), abs(eb)) < 1e-8 * max(1.0, r):
            break
        a, b = a - t * a.dot(t), b - t * b.dot(t)
        aa, ab, bb = a.dot(a), a.dot(b), b.dot(b)
        D = aa * bb - ab * ab
        if abs(D) < 1e-12:
            return None
        d = a * ((ea * bb - eb * ab) / D) + b * ((eb * aa - ea * ab) / D)
        k = (0.25 if _k < 30 else 0.1) * r                 # kavisli yuzde uzun adim ileri geri sicriyor
        c = c + (d * (k / d.Length) if d.Length > k else d)
    else:
        return None
    for q, f in ((qa, fa), (qb, fb)):                      # yuze teget mi, yoksa kenarina mi dayaniyor
        if -side * (c - q).normalize().dot(f.normalAt(*f.Surface.parameter(q))) < math.cos(SEAM):
            return None
    return c, qa, qb


class _Roll(object):
    """Zincirin [lo, hi] parcasinda yuvarlanan topun kesici / dolgu parcasi."""

    def __init__(self, base, ch, r, lo, hi):
        self.ch, self.r, self.lo, self.hi = ch, r, lo, hi
        self.F, last = {}, None
        for i, _f, s0, n in ch.items:
            x = _faces_at(base, ch.edges[i])
            f = list(x[5])
            if len(f) != 2:
                raise ValueError("faces")
            N = [g.normalAt(*g.Surface.parameter(ch.at(s0)[0])) for g in f]
            if last is not None and N[0].dot(last[0]) + N[1].dot(last[1]) < N[1].dot(last[0]) + N[0].dot(last[1]):
                f.reverse()
            last = [g.normalAt(*g.Surface.parameter(ch.at(s0 + n)[0])) for g in f]
            self.F[i] = f
        self.inner = _faces_at(base, ch.edges[ch.items[0][0]])[4]
        self.side = -1 if self.inner else 1
        line = Part.makeCompound([e.copy() for e in ch.edges.values()])
        a, b = [x[0] for x in self.F.values()], [x[1] for x in self.F.values()]
        self.A = _Skin(base, a, b, 4.0 * r, line)
        self.B = _Skin(base, b, self.A.faces, 4.0 * r, line)
        self.got = self._march()

    def _cut(self, s, c=None):
        p, t = self.ch.at(s)
        t, r = V(t).normalize(), self.r
        n = [f.normalAt(*f.Surface.parameter(p)) for f in self.F[self.ch.edge_at(s)[0]]]
        x = _seat(self.A, self.B, p, t, n, r, self.side, c)
        if x is None:
            return None
        return self._profile(s, p, t, *x)

    def _profile(self, s, p, t, c, qa, qb):
        r = self.r
        a, b = (qa - c) * (1 / r), (qb - c) * (1 / r)
        up, half = (a + b).normalize(), a.getAngle(b) / 2
        o = 0.3 * r
        return {"s": s, "p": p, "t": t, "c": c, "w": math.cos(half), "up": up,
                "P": [qa, c + up * (r / math.cos(half)), qb, qa + a * o, p + (a + b) * (o / (1 + a.dot(b))), qb + b * o]}

    def _march(self):
        S = {self.lo, self.hi}
        for _i, _f, s0, n in self.ch.items:
            S |= {s0 + n * k / 4 for k in range(5) if self.lo < s0 + n * k / 4 < self.hi}
        got, c = {}, None
        for s in sorted(S):                                # once kendi tahmininden, olmazsa komsu kesitin merkezinden
            g = self._cut(s)
            if g is None and c is not None:
                g = self._cut(s, self.ch.at(s)[0] + c)
            got[s] = g
            c = None if g is None else g["c"] - g["p"]
        for _k in range(8):                                # kesitler, aradaki egri 0.0002 r'ye oturana kadar siklasir
            if any(g is None for g in got.values()):
                return None
            K = sorted(got)
            C = [_through_points([got[k]["P"][j] for k in K], K) for j in range(3)]
            add = {}
            for x, y in zip(K, K[1:]):
                if y - x < 0.02 * self.r:
                    continue
                g = self._cut((x + y) / 2, (got[x]["c"] + got[y]["c"]) * 0.5)
                if g is None or max(c.value(g["s"]).distanceToPoint(g["P"][j]) for j, c in enumerate(C)) > 2e-4 * self.r:
                    add[(x + y) / 2] = g
            if not add or len(got) > 500:
                break
            got.update(add)
        return None if any(g is None for g in got.values()) else [got[k] for k in sorted(got)]

    def seen_in(self, shape):
        """Sonuc dogru mu, hacme bakmadan: parcali BSpline yuzlerde OCCT'nin hacmi iki katina kadar sapiyor (olculdu). Yayin noktalari
        sonucun yuzeyinde, yayin iki yani dolu / bos, degme yerinin hemen otesinde eski yuz yerinde olmali."""
        shell, solid = shape.Shells[0], shape.Solids[0]
        n, r = len(self.got), self.r
        lo, hi = self.got[0]["s"], self.got[-1]["s"]
        rim = [g for g in self.got if min(g["s"] - lo, hi - g["s"]) > min(0.25 * (hi - lo), 1.5 * r)] or [self.got[n // 2]]
        odd = 0                                            # OCCT'nin ic / dis cevabi tek tuk noktada yanilabiliyor
        for g in rim[::max(1, len(rim) // 20)]:
            c, half = g["c"], math.acos(min(1.0, g["w"]))
            w = (g["P"][2] - g["P"][0]).normalize()
            for x in (-0.7, 0.0, 0.7):
                d = g["up"] * math.cos(half * x) + w * math.sin(half * x)
                if shell.distToShape(Part.Vertex(c + d * r))[0] > 2e-3 * r:
                    return False
                odd += solid.isInside(c + d * (0.98 * r), 1e-6, False) == self.inner
                odd += solid.isInside(c + d * (1.02 * r), 1e-6, False) != self.inner
            for q, S, k in ((g["P"][0], self.A, -1), (g["P"][2], self.B, 1)):
                e = (q - c).normalize()
                z = w * k - e * (w * k).dot(e)             # yuz boyunca, yaydan uzaga
                y = S.near(q + z.normalize() * (0.1 * r))[1]
                if shell.distToShape(Part.Vertex(y))[0] > 2e-3 * r:
                    return False
        return odd <= 2

    def beyond(self, end, far):
        """Gonye icin kosenin otesi: top, suren yuzun gercek sekli ile kosede biten duvarin duz uzantisi arasinda yuvarlanir.
        Uzaklasan kesitler ya da None."""
        g = self.got[end]
        t = g["t"] * (1 if end else -1)
        S = [self.A, self.B]
        size = 20.0 * (self.r + far)
        for k, j in ((0, 0), (1, 2)):
            n = (g["P"][j] - g["c"]).normalize()
            if min(f.distToShape(Part.Vertex(g["P"][j] + t * (0.3 * self.r)))[0] for f in S[k].faces) > 0.05 * self.r:
                w = Part.makePlane(size, size, V(-size / 2, -size / 2, 0))
                w.Placement = App.Placement(g["P"][j], App.Rotation(V(0, 0, 1), n * (1 if self.side > 0 else -1)))
                S[k] = _Skin.__new__(_Skin)
                S[k].faces, S[k].boxes, S[k].last = [w], [w.BoundBox], 0
        out, c = [], g["c"]
        for k in range(1, 9):
            p = g["p"] + t * (far * k / 8)
            x = _seat(S[0], S[1], p, g["t"], None, self.r, self.side, c + t * (far / 8))
            if x is None:
                return None
            c = x[0]
            out.append(self._profile(g["s"] + far * k / 8 * (1 if end else -1), p, g["t"], *x))
        return out

    def solids(self, ends, far, more=(None, None)):
        """(yuva, yuvarlak parca). Yuva: kenardan topun merkezine kadar, yuzlere dik yanlarla; parca: merkezden yaya kadar. ends: iki uctaki sinir (nokta, iceri
        bakan normal)."""
        r = self.r
        G = [dict(g) for g in (more[0] or [])[::-1] + self.got + (more[1] or [])]
        for g in G:
            g["P"] = g["P"] + [g["c"]]

        def moved(g, d):                                   # ucun disinda ayni kesit, duz uzar
            t = g["t"]
            return dict(g, s=g["s"] + d, P=[q - t * (q - g["p"]).dot(t) + t * d for q in g["P"]])
        G = [moved(G[0], -far), moved(G[0], -0.5 * far)] + G + [moved(G[-1], 0.5 * far), moved(G[-1], far)]
        par = [g["s"] for g in G]
        R = [_through_points([g["P"][j] * (g["w"] if j == 1 else 1.0) for g in G], par) for j in range(7)]
        W = _through_points([V(g["w"], g["s"], 0) for g in G], par)
        kn, mu, w = W.getKnots(), W.getMultiplicities(), [q.x for q in W.getPoles()]

        def face(*rows):
            k = len(rows)
            P = [[q * (1 / x) if i == 1 else q for q, x in zip(R[i].getPoles(), w)] for i in rows]
            f = Part.BSplineSurface()
            f.buildFromPolesMultsKnots(P, [k, k], mu, [0.0, 1.0], kn, False, False, k - 1, 3,
                                       [list(w) if i == 1 else [1.0] * len(w) for i in rows])
            return f.toShape()

        def body(faces):
            ends_ = [Part.Face(Part.Wire(Part.__sortEdges__([f.Surface.vIso(v).toShape(0, 1) for f in faces]))) for v in (par[0], par[-1])]
            c = Part.Compound(faces + ends_)
            c.sewShape(1e-5)
            if len(c.Shells) != 1:
                return None
            x = Part.Solid(c.Shells[0])
            if x.Volume < 0:
                x.reverse()
            for (p, t), m, g in zip(ends, more, (G[0], G[-1])):        # ucun disi; yalniz orada, halkanin karsi yani kirpilmasin
                deep = g["p"].distanceToPoint(p) + far + (m and abs(m[-1]["s"] - m[0]["s"]) * 1.2 or 0.0) + 2.0 * r
                wide = deep + 3.0 * r
                b = Part.makeBox(2 * wide, 2 * wide, deep, V(-wide, -wide, 0))
                b.Placement = App.Placement(p, App.Rotation(V(0, 0, 1), t * -1))
                x = x.cut(b)
            if not x.Solids:
                return None
            x = max(x.Solids, key=lambda q: q.Volume)
            return x if x.isValid() else None
        return body([face(3, 6), face(6, 5), face(5, 4), face(4, 3)]), body([face(0, 1, 2), face(2, 6), face(6, 0)])


def _through_points(P, par):
    c = Part.BSplineCurve()
    c.interpolate(Points=P, Parameters=[float(x) for x in par])
    return c


def _patched(base, jobs):
    """Zincirin bir yaninda yumusak baglanan birden cok yuz var mi: _rolled orada ise yarar."""
    for ch, _law in jobs:
        for i in ch.edges:
            for f in _faces_of(base, ch.edges[i]):
                for e in f.Edges:
                    if not e.Degenerated and not e.isSeam(f) and not e.isSame(ch.edges[i]) and not _sharp(base, e) \
                            and len(_faces_of(base, e)) == 2:
                        return True
    return False


def _rolled(base, jobs, tick=lambda: None):
    """Butun zincirler yuvarlanan topla (_Roll). Zincirlerin bulustugu kosede iki kesici aciortay duzleminde gonye birlesir.
    (sekil, gecmis) ya da None."""
    if any(not law.constant or not ch.items for ch, law in jobs):
        return None
    parts = []                                             # [_Roll, [(nokta, iceri normal)] * 2, kosenin otesindeki kesitler * 2]
    for ch, law in jobs:
        cuts = [0.0, ch.L / 2, ch.L] if ch.closed else [0.0, ch.L]
        for lo, hi in zip(cuts, cuts[1:]):
            x = _Roll(base, ch, law.R[0], lo, hi)
            tick()                                         # hesap suruyor: FreeCAD takildi sanip sureci kapatmasin
            if x.got is None:
                return None
            E = [(x.got[0]["p"], x.got[0]["t"]), (x.got[-1]["p"], x.got[-1]["t"] * -1)]
            parts.append([x, E, [None, None]])
    plain = [list(x[1]) for x in parts]
    for i, x in enumerate(parts):
        for k in (0, 1):
            p, t = plain[i][k]
            mates = [(j, m) for j in range(len(parts)) for m in (0, 1) if (j, m) != (i, k) and plain[j][m][0].distanceToPoint(p) < 5e-3]
            if len(mates) > 1:
                return None                                # uc kenarin kosesi: kure yamasi gerekir
            for j, m in mates:
                u = plain[j][m][1]
                if parts[j][0].inner != x[0].inner or parts[j][0].r != x[0].r or (t - u).Length < 0.5:
                    return None
                x[1][k] = (p, (t - u).normalize())
                turn = (t * -1).getAngle(u)                # iki kenar duz devam etseydi 0
                if turn > SEAM:
                    far = x[0].r * math.tan(min(turn, 2.4) / 2) * max(1.0, _spread(base, x[0].ch))
                    x[2][k] = next((m for m in (x[0].beyond(-1 if k else 0, far * z + 0.2 * x[0].r) for z in (1.4, 1.15, 1.0)) if m), None)
                    if x[2][k] is None:
                        return None
    tools = []
    for x in parts:                                        # ucun payi: kirpma bir boyda tutmazsa otekinde tutuyor
        for k in (0.5, 0.3, 0.8, 1.2):
            t = x[0].solids(x[1], k * x[0].r, x[2])
            if t[0] is not None and t[1] is not None:
                one = t[0].cut(t[1])                       # kesici: yuva eksi yuvarlak parca
                if len(one.Solids) == 1 and one.isValid():
                    break
        else:
            return None
        tools.append((x[0], one.Solids[0], t))
        tick()

    def linked(got, cur):                                  # kenar adlari hep asil govdenin; oteki adlar zincirlenir
        return got if cur is None else (got[0], {k: v if v[1] and v[0].startswith("Edge") else cur[1][v[0]] for k, v in got[1].items()
                                                 if v[1] and v[0].startswith("Edge") or v[0] in cur[1]})
    for fuzzy in (0.0, 1e-4, 1e-3):
        cur = None
        for x, one, (slot, plug) in tools:
            # tek kesici yuze teget gelir, bazen bir parcayi atliyor; yuva + parca'da teget kesim yok
            for steps in (((one, x.inner),), ((slot, x.inner), (plug, not x.inner))):
                now = cur
                for t, add in steps:
                    tick()
                    try:
                        got = _apply(base if now is None else now[0], t, list(x.ch.edges.items()), add, fuzzy, merge=False)
                    except Exception:                      # bos sonuc: siradaki yol
                        got = None
                    if got is None or not usable(got[0]):
                        now = None
                        break
                    now = linked(got, now)
                if now is not None and x.seen_in(now[0]):
                    break
                now = None
            cur = now
            if cur is None:
                break
        if cur is None:
            continue
        for tol in (1e-5, 1e-4, 1e-3, 5e-3):               # elle kurulan yuzeyin izi yuze 0.00001 mm'den uzak olabiliyor
            c = cur[0].copy()
            c.limitTolerance(tol)
            if clean(c)[1] and len(c.Edges) == len(cur[0].Edges):
                return c, cur[1]
            tick()
        return cur                                         # sekli dogru, siki denetimde kucuk kusuru var: yeniden denemek duzeltmiyor
    return None


def _outlined(base, jobs):
    """Ic kose, duz zemin ve ona dik duvarlar; zemin bir ucta sifira iniyor ya da bir delikte bitiyor. Zemin her yana uzatilir, fillet
    sade govdede yapilir (zincir uclarindan tegetle surer), dolgu zeminin kendi cizgisinden yukari cikan duvarla kirpilir."""
    cur = None
    for ch, law in jobs:
        if ch.closed or not law.constant:
            return None
        R = law.R[0]
        I = [_faces_at(base, ch.edges[x[0]]) for x in ch.items]
        if any(not x[4] or len(x[5]) != 2 for x in I):
            return None
        E = [ch.edges[x[0]] for x in ch.items]
        q = ch.at(ch.L / 2)[0]
        bit = None
        for f in [g for g in I[0][5] if _level(g) and all(any(g.isSame(h) for h in x[5]) for x in I)]:
            n = next(m for m, g in zip(I[0][2:4], I[0][5]) if g.isSame(f))
            rest = [next(g for g in x[5] if not g.isSame(f)) for x in I]
            if any(abs(g.normalAt(*g.Surface.parameter(x[0])).dot(n)) > 1e-6 for g, x in zip(rest, I)):
                continue
            (p0, t0), (p1, t1) = ch.at(0.0), ch.at(ch.L)
            far = 4.0 * R
            line = Part.Wire(Part.__sortEdges__([Part.makeLine(p0 - t0 * far, p0)] + [e.copy() for e in E]
                                                + [Part.makeLine(p1, p1 + t1 * far)]))
            near_ = min(range(len(E)), key=lambda i: E[i].distToShape(Part.Vertex(q))[0])
            out = rest[near_].normalAt(*rest[near_].Surface.parameter(q))
            big = line.BoundBox.DiagonalLength + 20.0 * R
            plate = Part.makeBox(2 * big, 2 * big, 2 * R, V(-big, -big, -2 * R))
            plate.Placement = App.Placement(q, App.Rotation(V(0, 0, 1), n))
            for deep in (3.0 * R, 1.5 * R, 0.5 * R, -3.0 * R, -1.5 * R, -0.5 * R):        # duvar: cizginin malzeme yanindaki seridi
                try:
                    strip = line.makeOffset2D(deep, join=0, fill=True, openResult=True).Faces[0]
                    if not strip.isValid() or not _on(strip, q - out * (0.5 * abs(deep)), 1e-4):
                        continue
                    plain = plate.fuse(strip.extrude(n * (3.0 * R))).removeSplitter()
                except Exception:
                    continue
                if len(plain.Solids) != 1:
                    continue
                plain = _bare(plain.Solids[0], 1)
                mids = [Part.Vertex(e.valueAt(sum(e.ParameterRange) / 2)) for e in E]
                idx = [i for i, e in enumerate(plain.Edges) if not e.Degenerated and _sharp(plain, e) and any(
                    e.distToShape(m)[0] < 1e-6 for m in mids) and all(abs((v.Point - q).dot(n)) < 1e-6 for v in e.Vertexes)]
                if not idx:
                    continue
                done = _direct(plain, [(c, Law(c, [], R)) for c in chains(plain, idx)])
                if done is None or not usable(done[0]):
                    continue
                fill = _bare(done[0], 0).cut(_bare(plain, 0)).common(_bare(f.copy().extrude(n * (2.0 * R)), 0))
                for p, t in ((p0, t0 * -1), (p1, t1)):     # zemin zincirin ucundan sonra da suruyor: dolgu uzatilmaz, orada biter
                    if _on(f, p + t * (0.02 * R), 1e-6):
                        end = Part.makeBox(2 * big, 2 * big, 2 * big, V(-big, -big, 0))
                        end.Placement = App.Placement(p, App.Rotation(V(0, 0, 1), t * -1))
                        fill = fill.common(end)
                S = [x for x in fill.Solids if x.isValid() and x.Volume > 1e-9 and any(x.distToShape(m)[0] < 1e-5 for m in mids)]
                if len(S) == 1:
                    bit = S[0]
                    break
            if bit is not None:
                break
        if bit is None:
            return None
        src = base if cur is None else cur[0]
        got = _apply(src, bit, list(ch.edges.items()), True, merge="quick")
        if got is None or not usable(got[0]) or abs(got[0].Volume - src.Volume - bit.Volume) > 1e-3 * bit.Volume:
            return None
        if cur is not None:                                # kenar adlari hep asil govdenin; oteki adlar zincirlenir
            got = (got[0], {k: v if v[1] and v[0].startswith("Edge") else cur[1][v[0]] for k, v in got[1].items()
                            if v[1] and v[0].startswith("Edge") or v[0] in cur[1]})
        cur = got
    return cur


def _outer_first(base, jobs):
    """Dis kenarlar once. OCCT'nin sonucu kenarlarin verilis sirasina bagli; dis kenar onceyken hacim beklenene daha
    yakin (olculdu) ve sonuc tiklama sirasina bagli kalmaz."""
    return sorted(jobs, key=lambda j: _faces_at(base, j[0].edges[j[0].items[0][0]])[4])


def _one_by_one(base, groups):
    """Gruplar birer birer: her adim bir oncekinin sonucunda yapilir, kenarlar gecmisten bulunur. Yalniz sabit yaricap."""
    cur, hist = base, None
    for g in groups:
        now, idx, same = [], [], None
        for ch, law in g:
            want = {("Edge%d" % (x[0] + 1), False) for x in ch.items}
            k = [i for i in range(len(cur.Edges)) if (("Edge%d" % (i + 1), False) if hist is None
                                                      else hist.get("Edge%d" % (i + 1))) in want]
            if not k and hist is not None:                 # FreeCAD 1.0 degismeyen kenarin gecmisini vermiyor: yerinden
                same = same or _match(cur, base)
                k = [i for i in range(len(cur.Edges)) if same.get("Edge%d" % (i + 1)) in want]
            if not k:
                return None
            now += [(c, Law(c, [], law.R[0])) for c in chains(cur, k)]
            idx += k
        res = solve(cur, now, True)
        if res is None:
            return None
        step = res[1]
        hist = step if hist is None else {k: (hist[v[0]][0], hist[v[0]][1] or v[1]) for k, v in step.items() if v[0] in hist}
        cur = res[0]
    return cur, hist


def _sequence(base, jobs):
    """Zincirler birer birer, once ic koseler."""
    if len(jobs) < 2 or any(not law.constant for _c, law in jobs):
        return None
    return _one_by_one(base, [[j] for j in reversed(_outer_first(base, jobs))])


def _sides(base, jobs):
    """Zincirler sifira inen duz bir yuzun iki kenarinda ve boyle birkac yuz ucta birbirine degiyor (diskin kenarina icten
    teget cikinti): hangi zincirler ayni yuzde. [grup] ya da None. OCCT hepsini birlikte yaparsa 'gecerli' ama bozuk."""
    if len(jobs) < 2 or any(not law.constant for _c, law in jobs) or not any(_tip(base, j) for j in jobs):
        return None
    out = []
    for j in jobs:
        F = [f for e in j[0].edges.values() for f in _faces_of(base, e) if "Plane" in f.Surface.TypeId]
        hit = [g for g in out if any(f.isSame(h) for f in F for h in g[1])]
        out = [g for g in out if g not in hit] + [([x for g in hit for x in g[0]] + [j], [h for g in hit for h in g[1]] + F)]
    return [g[0] for g in out] if len(out) > 1 else None


def _tidy(res):
    """Gecerli ama siki denetimden gecmeyen sonucta tolerans gereksiz dar kalmis olabilir: 0.00001 - 0.001 mm'ye acmak
    cogu kez yeter (olculdu). Yuzler ve sekil degismez."""
    for tol in (1e-5, 1e-4, 1e-3) if len(res[0].Faces) < 300 else (1e-4, 1e-3):    # buyuk govdede her deneme 5 s
        c = res[0].copy()
        c.limitTolerance(tol)
        if clean(c)[1] and len(c.Edges) == len(res[0].Edges):
            return c, res[1]
    return res


def _fits(base, shape, jobs):
    """Hacim bekcisi: fillet'in ekledigi / aldigi miktar yaricaptan bellidir (kesit alani r^2 (tan w/2 - w/2)). OCCT
    'gecerli' deyip binlerce mm3 eksik kati verebiliyor (olculdu); yon ya da buyukluk tutmuyorsa sonuc alinmaz."""
    loose = max(v.Tolerance for v in shape.Vertexes)       # kosesi yaricapin yarisi kadar gevsek kati: OCCT kapatamamis
    if loose > max(0.4 * min(min(law.R) for _c, law in jobs), 2 * max(v.Tolerance for v in base.Vertexes)):
        return False
    lo = hi = 0.0
    for ch, law in jobs:
        if _overrun(base, (ch, law)):
            return False
        if _held(base, (ch, law)):                         # yuz bitti: kesit dogrudan biliniyor, yay da oradan gecmeli
            for c, _a, _b in _pieces(ch):
                st = _steps(base, (c, Law(c, [], law.R[0])), True)
                if st is None or shape.Shells[0].distToShape(Part.Vertex(st[2][8]))[0] > 1e-3:
                    return False
                v = 3.0 * st[0].Area * c.L + 1e-6
                lo, hi = (lo, hi + v) if _faces_at(base, c.edges[c.items[0][0]])[4] else (lo - v, hi)
            continue
        for i, _f, s0, n in ch.items:
            _q, _t, a, b, inner, F = _faces_at(base, ch.edges[i])
            w = a.getAngle(b) / 2
            r2 = sum(law(s0 + n * k / 8) ** 2 for k in range(9)) / 9
            round_ = min([f.Surface.Radius for f in F if hasattr(f.Surface, "Radius")] or [1e9])
            v = (math.tan(w) - w) * r2 * n * (1.5 + 1.5 * max(law.R) / round_) + 1e-6
            lo, hi = (lo, hi + v) if inner else (lo - v, hi)
    return lo <= shape.Volume - base.Volume <= hi


def _mended(base):
    """Gecersiz gorunen govdenin onarilmis kopyasi; eleman sirasi ayni kalir. Onceki adimlardan gelen govdede kenar toleransi bazen
    0.0000001 mm'ye inmis oluyor: yuzler yerinde ama 'kapanmiyor' (olculdu). Kopyada tolerans gerektigi kadar acilir."""
    for tol in (1e-6, 1e-5, 1e-4, 2e-4, 5e-4, 1e-3, 2e-3, 5e-3):
        c = base.copy()
        c.limitTolerance(tol)
        if c.isValid():
            return c if len(c.Edges) == len(base.Edges) and len(c.Faces) == len(base.Faces) else None
    return None


def _moved(base, jobs):
    """Ayni isler, elemanlari ayni sirada olan baska bir kopyada."""
    out = []
    for ch, law in jobs:
        c = Chain(base, [x[:2] for x in ch.items], ch.closed)
        c.cut, c.stops, c.extend = ch.cut, ch.stops, ch.extend
        out.append((c, Law(c, law.pts, law.radius)))
    return out


def solve(base, jobs, last=False, watch=None):
    """jobs: [(Chain, Law)]. (adsiz sekil, gecmisi, siki denetimden gecti mi) ya da None (yapilamadi). Sira: OCCT, dikisi
    kaydirip OCCT, karsilikli kenarlari ayri ayri, zincirleri sirayla; siki denetimden gecen ilk sonuc, yoksa gecerli
    olan ilki. watch: hesap sureci ilerlemeyi oradan izler, coken / takilan yollari (skip) atlatir."""
    if not last and not base.isValid():
        good = _mended(base)
        if good is not None:
            return solve(good, _moved(good, jobs), last, watch)
    if any(ch.extend for ch, _law in jobs):
        return _extended(base, jobs, watch)
    if any(ch.cut for ch, _law in jobs):
        return _segment(base, jobs, watch) if any(any(ch.stops) for ch, _law in jobs) else _windowed(base, jobs, watch)
    first = None
    jobs = _outer_first(base, jobs)
    for ch, _law in jobs:
        ch.others = [e for c, _l in jobs if c is not ch for e in c.edges.values()]
    ways = [lambda: _tighter(base, jobs), lambda: _reseamed(base, jobs), lambda: _crossing(base, jobs),
            lambda: _mitre(base, jobs), lambda: None if last else _sequence(base, jobs)]       # sira icinde sira yok
    S = None if last else _sides(base, jobs)
    near = _just_under(base, jobs)
    G = _groups(jobs)
    if any(_held(base, j) for j in jobs) or any(_skew(base, g) for g in G) or any(_tip(base, j) for j in jobs) and all(len(g) == 1 for g in G):
        far = ways.pop(2)                                  # OCCT burada duracak ya da kotu bitirecek
        easy = not any(_held(base, j) for j in jobs) and not any(_skew(base, g) for g in G)
        ways.insert(1 if easy else 0, far)                 # yalniz ucu sifira iniyorsa once duz yol: cogu kez temiz (olculdu)
    if len(G) == 1:
        ways.append(lambda: _swallow(base, jobs, True))
    ring = not any(_held(base, j) for j in jobs) and _ringed(base, jobs, True)
    rim = ring or _at_rim(base, jobs)
    if rim:                                                # kural bu: oteki yollar koseyi buzuyor
        ways.insert(0, lambda: (_ringed(base, jobs) if ring else None) or _trimmed(base, jobs))
    else:
        ways.append(lambda: _trimmed(base, jobs))
    if S and not rim:                                      # her yan ayri; olmazsa oteki siradan
        ways[:0] = [lambda: _one_by_one(base, S), lambda: _one_by_one(base, S[::-1])]
    if near:                                               # yaricap yuzle tam ayni anda bitiyor: OCCT orada duruyor
        # tam yarim daire (karsilikli kenarlar) kendi yolunda kusursuz cikiyor: orada kucultme en sona, ucu sifira inenlerde basa
        shared = _just_under(base, jobs, False) is None and not any(_tip(base, j) for j in jobs)
        ways.insert(len(ways) if shared else 0, lambda: _direct(base, near))
        trim, rim = ways[-1] if shared else ways[0], rim and shared
    else:
        trim = None
    own = None
    if not last and not near:
        # yuz bir kenar boyunca hep ayni genislikte bitiyorsa sabit kenar kurali gecerlidir, bu kural hic denenmez
        tight = [c for ch, law in jobs for c, _a, _b in _pieces(ch) if _short(base, c, law.R[0])]
        wide = bool(tight)
        stay = any(_even(base, c) for c in tight)

        def own():
            return None if stay else _cornered(base, jobs)
        # cikintinin dik kenari zeminin tam kenarina basiyorsa OCCT bitis duzlemini tutturamiyor: bu kural one gecer
        if not wide and all(law.constant and len(ch.items) == 1 for ch, law in jobs) and _on_rim(base, jobs):
            got = [_wedge(base, j) for j in jobs]
            wide = all(x and x[1] and x[2] for x in got)
        # yaricap bir yerde yuze sigmiyorsa once bu kural (top yuze baska yerde degiyorsa gecerli), degilse yedek
        ways.insert(0 if wide else min(1, len(ways)), own)
        rim = rim and not wide
    line = flat = ball = snap = None
    if not last:
        def snap():
            return _snapped(base, jobs)
        try:
            meets = _snapped(base, jobs, True)
        except Exception:
            meets = None
        def ball():
            return _rolled(base, jobs, lambda: watch is not None and watch.way(ways.index(ball)))
        try:
            many = _patched(base, jobs)
        except Exception:
            many = False
        if many:
            ways.insert(min(2, len(ways)), ball)

        def flat():
            return _profiled(base, jobs)
        try:
            jump = _profiled(base, jobs, True)
        except Exception:
            jump = None
        if jump is not None:                               # top bir yuz sinirini asiyorsa bu kural one gecer: OCCT orada duruyor
            ways.insert(0 if jump else min(1, len(ways)), flat)

        def line():
            return _outlined(base, jobs)
        ways.append(line)
        if meets:                                          # fillet'in kenari duvarin kenarina biniyor: once bu
            ways.insert(0, snap)
    for k, way in enumerate(ways):
        if watch is not None:
            if k in watch.skip:
                continue
            watch.way(k)
        try:
            res = way()
        except Exception:                                  # bir yol patlarsa siradaki denenir
            res = None
        if res is None or way not in (own, line, flat, ball, snap) and not _fits(base, res[0], near if way is trim else jobs) or not usable(res[0]):
            continue
        if first is None:
            first = (res[0], res[1], False)
        if watch is not None:
            watch.have(first)                              # siki denetim bazi sekillerde hic bitmiyor (olculdu)
        if _strict(res[0]):
            return res[0], res[1], True
        tidy = _tidy(res)
        if tidy is not res:
            return tidy[0], tidy[1], True
        if rim and k == 0 or way is ball:
            return first
    return first


def _tighter(base, jobs):
    """OCCT'nin sonucu kenarlarin verilis sirasina bagli. Dis ve ic kenarlar bir aradaysa iki sira da denenir, koseleri daha
    siki olan alinir (disk, 7 mm: 1,15 ve 3,0 mm gevseklik olculdu); digerlerinde tek deneme yeter."""
    a = _direct(base, jobs)
    if len({_faces_at(base, ch.edges[ch.items[0][0]])[4] for ch, _l in jobs}) < 2:
        return a
    b = _direct(base, jobs[::-1])
    got = [x for x in (a, b) if x is not None and usable(x[0])]
    if len(got) < 2:
        return got[0] if got else a
    loose = [max(v.Tolerance for v in x[0].Vertexes) for x in got]
    return got[1] if loose[1] < 0.8 * loose[0] else got[0]


def _between(base, tool, ch, R, ends, over=0.0):
    """Kesici parcanin iki uc arasinda kalan kismi. ends: [(uc, o uctaki kenar, (iki yuz))]. Uctaki yuzlerden birinin orada
    baslayan ic kenarlari zeminin profilidir; zeminin yuzu govdenin icine uzatilir (duzlem: kendisi, silindir: ekseni
    boyunca) ve parcayi orada bitirir. (parca ya da None, zemin var mi)."""
    sheets, floor = [], False
    big = 20.0 * R + tool.BoundBox.DiagonalLength

    def plane(p, e, g):
        k = g.normalAt(*g.Surface.parameter(p))
        a = (e.valueAt(e.ParameterRange[1]) - e.valueAt(e.ParameterRange[0])).normalize()
        b = k.cross(a).normalize()
        sheets.append(Part.Face(Part.makePolygon([p + a * x + b * y for x, y in ((-big, -big), (big, -big), (big, big), (-big, big),
                                                                                 (-big, -big))])))
    for p, last, faces in ends:
        for f in faces:
            if not _level(f):
                continue
            n = f.normalAt(*f.Surface.parameter(p))
            at, used, run = p, [last], 0.0
            while run < 4.0 * R:
                nxt = [e for e in f.Edges if not e.Degenerated and not any(e.isSame(x) for x in used)
                       and any(v.Point.distanceToPoint(at) < 1e-6 for v in e.Vertexes)]
                if len(nxt) != 1 or len(_faces_of(base, nxt[0])) != 2:
                    break
                e = nxt[0]
                g = next(x for x in _faces_of(base, e) if not x.isSame(f))
                if not _faces_at(base, e)[4]:              # kapak: duzlemi parcayi bitirir, arkasindaki malzemeye dokunulmaz
                    if len(used) == 1 and _level(g) and _sharp(base, e):
                        plane(p, e, g)
                    break
                floor = True
                used.append(e)
                run += e.Length
                if len(used) == 2 and _level(g):           # duz zemin tek basina yeter
                    plane(p, e, g)
                    break
                d = n
                if "Cylinder" in g.Surface.TypeId and len(used) == 2 and _straight(e):      # duvar silindirik: kendi yuzeyi
                    su = g.Surface
                    c0 = su.Center + su.Axis * (p - su.Center).dot(su.Axis)
                    sheets.append(Part.makeCylinder(su.Radius, 2 * big, c0 - su.Axis * big, su.Axis).Faces[0])
                    break
                if "Cylinder" in g.Surface.TypeId and abs(g.Surface.Axis.dot(n)) > 0.1:
                    d = g.Surface.Axis * (1.0 / g.Surface.Axis.dot(n))
                if over:                                   # serit kendi boyu kadar: tasan pay ustunden sizar
                    return None, True
                sheets.append(e.copy().translated(d * (0.03 * R)).extrude(d * (-1.6 * R)))
                if len(e.Vertexes) != 2:
                    break
                at = next(v.Point for v in e.Vertexes if v.Point.distanceToPoint(at) > 1e-6)
    if sheets:
        tool = tool.generalFuse(sheets, 1e-6)[0]
    q = Part.Vertex(ch.at(ch.L / 2)[0])
    bits = [x for x in tool.Solids if x.distToShape(q)[0] < 1e-6]
    return (bits[0] if len(bits) == 1 and bits[0].isValid() else None), floor


def _on_rim(base, jobs):
    """Kenarlardan birinin ucu, dayandigi zeminin dis kenarinda mi (cikintinin kosesi silindirin tam kenarinda)."""
    for ch, _law in jobs:
        E = ch.edges[ch.items[0][0]]
        for p in (ch.at(0.0)[0], ch.at(ch.L)[0]):
            foot = [x for f in _faces_of(base, E) for x in f.Edges if not x.isSame(E) and not x.Degenerated and _touches(x, p)
                    and len(_faces_of(base, x)) == 2 and _faces_at(base, x)[4]]
            rim = [e for x in foot for g in _faces_of(base, x) for e in g.Edges if not e.isSame(E) and not e.Degenerated
                   and _touches(e, p) and len(_faces_of(base, e)) == 2 and not _faces_at(base, e)[4]]
            if rim:
                return True
    return False


def _wedge(base, job, over=0.02):
    """_corner, tek duz kenar ve iki duz yuz, aralarindaki aci ne olursa olsun: kesici dogrudan kesitinden kurulur."""
    ch, law = job
    R = law.R[0]
    e = ch.edges[ch.items[0][0]]
    q, t, a, b, inner, F = _faces_at(base, e)
    if inner or len(F) != 2 or not _straight(e) or not all(_level(f) for f in F):
        return None
    t = V(t).normalize()
    eps = min(1e-3 * e.Length, 0.01)
    u, w = _into(F[0], q, t, a, eps), _into(F[1], q, t, b, eps)
    if u is None or w is None:
        return None
    reach = R / math.tan(u.getAngle(w) / 2)
    A, B = q + u * reach, q + w * reach
    c = A - a * R
    o = over * R                                           # yuzlerin biraz disina tasar: yuz yuze kesim zayif
    out = q + (a + b) * (o / (1.0 + a.dot(b)))
    far = t * (e.Length / 2 + 4.0 * reach + 4.0 * R)
    S = [Part.Arc(A, c + (q - c).normalize() * R, B).toShape()] + Part.makePolygon([B, B + b * o, out, A + a * o, A] if o else [B, q, A]).Edges
    tool = Part.Face(Part.Wire([x.translated(far * -1) for x in S])).extrude(far * 2)
    if tool.Volume < 0:
        tool.reverse()
    p0, p1 = ch.at(0.0)[0], ch.at(ch.L)[0]
    bit, floor = _between(base, tool, ch, R, ((p0, e, F), (p1, e, F)), over)
    if bit is None:
        return _wedge(base, job, 0.0) if over else None
    lies = [sum(_on(f, q + d * reach + t * (e.Length * k / 20.0), 1e-4) for k in range(-9, 10))
            for f, d in ((F[0], u), (F[1], w))]
    return bit, min(lies) > 0, floor


def _corner(base, job, over=0.02):
    """Uzatilmis kose kurali (Sedat Kuran), dis kenar: fillet govdede degil, kosenin iki yuzunun uzatildigi sade govdede
    yapilir; aldigi parca asil govdeden kesilir, aradaki oyuk ve kivrimlara bakilmaz. Zincirin ucunda duvara dayanan bir
    zemin varsa (duz, ardindan yuvarlak donen) duvarin icine dogru uzatilir ve parcanin ucunu o keser.
    (parca, degme cizgileri iki yuzun de uzerinde mi, zemin uzatildi mi) ya da None."""
    ch, law = job
    if ch.closed or not law.constant:
        return None
    R = law.R[0]
    if len(ch.items) == 1:
        x = _wedge(base, job, over)
        if x is not None:
            return x
    I = [_faces_at(base, ch.edges[x[0]]) for x in ch.items]
    if any(x[4] or len(x[5]) != 2 for x in I):
        return None
    wall = [f for f in I[0][5] if _level(f) and all(any(f.isSame(g) for g in x[5]) for x in I)]
    for w in wall:                                         # butun zincirin ortak duz yuzu; digerleri ona dik olmali
        m = next(n for n, f in zip(I[0][2:4], I[0][5]) if f.isSame(w))
        rest = [next((n, f) for n, f in zip(x[2:4], x[5]) if not f.isSame(w)) for x in I]
        if any(abs(n.dot(m)) > 1e-6 for n, _f in rest):
            continue
        E = [ch.edges[x[0]] for x in ch.items]
        p0, t0 = ch.at(0.0)
        p1, t1 = ch.at(ch.L)
        ins = [n * -1 for n, _f in (rest[0], rest[-1])]    # duvarin icine dogru: on yuzun arkasi
        box = Part.makeCompound(E).BoundBox.DiagonalLength
        ext, deep = 4.0 * R, 3.0 * R + box
        A, B = p0 - t0 * ext, p1 + t1 * ext
        ring = [Part.makeLine(A, p0)] + [e.copy() for e in E] + Part.makePolygon([p1, B, B + ins[1] * deep, A + ins[0] * deep, A]).Edges
        try:
            f = Part.Face(Part.Wire(Part.__sortEdges__(ring)))
        except Exception:
            continue
        if not f.isValid():
            continue
        plain = f.extrude(m * (-3.0 * R))
        if plain.Volume < 0:
            plain.reverse()
        mid = E[len(E) // 2].valueAt(sum(E[len(E) // 2].ParameterRange) / 2)
        k = [i for i, e in enumerate(plain.Edges) if e.distToShape(Part.Vertex(mid))[0] < 1e-6]
        if len(k) != 1 or not plain.isValid():
            continue
        done = _direct(plain, [(c, Law(c, [], R)) for c in chains(plain, k)])
        if done is None or not done[0].isValid():
            continue
        tool = _bare(plain, 0).cut(_bare(done[0], 0))
        bit, sheets = _between(base, tool, ch, R, ((p0, E[0], (w, rest[0][1])), (p1, E[-1], (w, rest[-1][1]))))
        if bit is None:
            continue
        # top yuze hala degiyor mu: degme cizgisi yuzun uzerinden bir yerde geciyor
        lies = [0, 0]
        for i, (n, g) in zip(ch.items, rest):
            e = ch.edges[i[0]]
            for u in (0.03, 0.1, 0.25, 0.4, 0.5, 0.6, 0.75, 0.9, 0.97):
                a, b = e.ParameterRange
                x = e.valueAt(a + (b - a) * u)
                ng = g.normalAt(*g.Surface.parameter(x))
                for j, (face, y) in enumerate(((w, x - ng * R), (g, x - m * R))):
                    lies[j] += _on(face, y, 1e-4)
        return bit, min(lies) > 0, sheets
    return None


def _cornered(base, jobs):
    """Her kenar uzatilmis kosede (_corner), hepsi govdeden kesilir; tasma payiyla olmazsa paysiz. (sekil, gecmis) ya da None."""
    return _cut_all(base, jobs, 0.02) or _cut_all(base, jobs, 0.0)


def _cut_all(base, jobs, over):
    cur = None
    for ch, law in jobs:
        x = _corner(base, (ch, law), over)
        if x is None or not x[1]:
            return None
        src = base if cur is None else cur[0]
        got = _apply(src, x[0], [(i, ch.edges[i]) for i in ch.edges], False, merge="quick" if x[2] else False)
        if got is None or not usable(got[0]) or got[0].Volume >= src.Volume or src.Volume - got[0].Volume > x[0].Volume * 1.001:
            return None
        if cur is not None:                                # kenar adlari hep asil govdenin; oteki adlar zincirlenir
            got = (got[0], {k: v if v[1] and v[0].startswith("Edge") else cur[1][v[0]] for k, v in got[1].items()
                            if v[1] and v[0].startswith("Edge") or v[0] in cur[1]})
        cur = got
    return cur


def _just_under(base, jobs, mates=True):
    """Yaricap bir yuzun genisligiyle tam ayniysa (0,6 mm serit, 0,6 mm yaricap) binde bir kucugu: [(zincir, yasa)] ya da
    None. OCCT tam sinirda sonuc vermiyor; fark olculemeyecek kadar kucuk."""
    out, hit = [], False
    for ch, law in jobs:
        if not law.constant:
            return None
        R = law.R[0]
        lim = []                                           # yumusakca suren yuz de sayilir: serit tam orada bitiyor
        for c, _a, _b in _pieces(ch):
            W = _widths(base, c, 0.5)
            if W:
                k = _spread(base, c)
                for x in W:                                # karsi kenar da seciliyse yuzu paylasirlar: tam yari da sinirdir
                    w, share = x[0].distanceToPoint(x[1]), 0.0
                    for o in jobs:
                        if mates and o[0] is not ch and any(_touches(e, x[1]) for e in o[0].edges.values()):
                            share = _spread(base, o[0]) * o[1].R[0] / R
                    lim += [q for q in [w / (k + share)] if abs(R / q - 1) < 1e-4]
        hit = hit or bool(lim)
        out.append((ch, Law(ch, [], min(lim) * (1 - 1e-3)) if lim else law))
    return out if hit else None


SNAP = 0.005                               # mm: bundan yakin kenarlar tek kenar sayilir


def _snapped(base, jobs, ask=False):
    """Kenar yakinsama (Sedat Kuran): fillet'in kenari duvarin oteki kenarina SNAP'ten (ya da govdenin kendi kose payindan) yakin
    bitiyorsa ikisi tek kenardir, yaricap tam duvar boyu alinir. OCCT aradaki ince seridi cozemiyor. Duz zemin, ona dik duvarlar:
    fillet zeminden yukseltilen temiz bir blokta yapilir (orada duvar bitmiyor), blogun yuvarlanan kosesi govdeye islenir.
    ask: yalniz kural gecerli mi. (sekil, gecmis) ya da None."""
    R = [law.R[0] for _ch, law in jobs]
    if any(not law.constant for _c, law in jobs) or max(R) - min(R) > 1e-9:
        return None
    picked = [(i, e) for ch, _l in jobs for i, e in ch.edges.items()]
    faces = [_faces_of(base, e) for _i, e in picked]
    if any(len(x) != 2 for x in faces):
        return None

    def upright(f, e, n):                                  # duvar zemine dik: normali her yerde n'ye dik
        a, b = e.ParameterRange
        return all(abs(f.normalAt(*f.Surface.parameter(e.valueAt(a + (b - a) * k))).dot(n)) < 1e-6 for k in (0.02, 0.35, 0.7, 0.98))

    def height(f, e, n):                                   # duvarin boyu kenar boyunca: (en az, en cok)
        out, (a, b) = [], e.ParameterRange
        size = f.BoundBox.DiagonalLength + 1.0
        for k in (0.03, 0.25, 0.5, 0.75, 0.97):
            q = e.valueAt(a + (b - a) * k)
            ray = f.common(Part.makeLine(q, q + n * size))
            out.append(ray.Length)
        return min(out), max(out)
    for F in faces[0]:
        if F.Surface.TypeId != "Part::GeomPlane" or not all(any(x.isSame(F) for x in y) for y in faces):
            continue
        n = F.normalAt(0, 0)
        kind = {_faces_at(base, e)[4] for _i, e in picked}
        if len(kind) != 1:
            return None
        inner = kind.pop()
        up = n if inner else n * -1
        walls = [next(x for x in y if not x.isSame(F)) for y in faces]
        if not all(upright(w, e, n) for w, (_i, e) in zip(walls, picked)):
            continue
        ends = [v for _i, e in picked for v in e.Vertexes]
        rest = [e for e in F.Edges if not any(e.isSame(x) for _i, x in picked) and any(v.isSame(w) for v in e.Vertexes for w in ends)]

        def stands(e):                                     # zincirin dayandigi yan duvar da dik olmali, yoksa ucu baska biter
            w = [x for x in _faces_of(base, e) if not x.isSame(F)]
            return len(w) == 1 and upright(w[0], e, n) and _faces_at(base, e)[4] == inner and height(w[0], e, up)[0] >= R[0] - SNAP
        if not all(stands(e) for e in rest):
            continue
        H = [height(w, e, up) for w, (_i, e) in zip(walls, picked)]
        loose = max(SNAP, 2.0 * max(v.Tolerance for w in walls for v in w.Vertexes))
        lim = [h for x in H for h in x if abs(h - R[0]) <= loose * 1.01]
        if not lim or min(x[0] for x in H) < R[0] - loose * 1.01:
            continue
        if ask:
            return True
        r = min(lim)
        block = F.extrude(up * (2.0 * r + 1.0))
        block = block.Solids[0]
        E = []
        for _i, e in picked:
            q = Part.Vertex(e.valueAt(sum(e.ParameterRange) / 2))
            E.append(min(block.Edges, key=lambda x: x.distToShape(q)[0]))
        bit = block.cut(block.makeFillet(r, E))
        if not bit.Solids or not bit.isValid():
            return None
        for fuzzy in (0.0, 1e-3, SNAP):
            res = _apply(base, bit, picked, inner, fuzzy, merge=False)
            if res is not None and usable(res[0]) and abs(abs(res[0].Volume - base.Volume) / bit.Volume - 1) < 5e-3:
                return res
        return None
    return None


def _reseamed(base, jobs):
    start = _reseam(base, jobs)
    return None if start is None else _direct(base, jobs, start)


# ------------------------------------------------------------------ kesme duzlemleri (Sedat Kuran)
# Fillet yalniz secilen duzlemlerin arasinda yapilir, disarida kenar keskin surer. Hesap govdenin o bolgede kalan parcasinda
# yapilir: disaridaki sorunlu uc onu bozamaz. Cikan parca asil govdeye eklenir / govdeden alinir.
def add_cut_properties(obj):
    """Eski dosyalardaki nesnede bu ozellikler yok: panel acilirken eklenir."""
    if "CutPlanes" not in obj.PropertiesList:
        obj.addProperty("App::PropertyLinkSubList", "CutPlanes", "Fillet", "One or two planes: the fillet is made only between them")
    if "OnlySelected" not in obj.PropertiesList:
        obj.addProperty("App::PropertyBool", "OnlySelected", "Fillet",
                        "Round only the selected edges, not the edges that run smoothly on from them")
    if "Extended" not in obj.PropertiesList:
        obj.addProperty("App::PropertyBool", "Extended", "Fillet",
                        "With OnlySelected: the fillet runs straight on past both ends of an outer edge and cuts the sides too")
    if "CutOtherSide" not in obj.PropertiesList:
        obj.addProperty("App::PropertyBool", "CutOtherSide", "Fillet",
                        "One plane: the fillet is on its other side. Two planes: outside them instead of between them")


def only_selected(obj):
    return "OnlySelected" in obj.PropertiesList and obj.OnlySelected


def extended(obj):
    return only_selected(obj) and "Extended" in obj.PropertiesList and obj.Extended


def _long_tool(base, ch, law):
    """Uzatilmis parca (Sedat Kuran): zincir iki ucundan tegeti boyunca uzatilir, iki yuzu de onunla gider. Bu sade kosede yapilan
    fillet'in aldigi parca; ucta bir duvar varsa orada biter. None: yuzler uygun degil (en az biri duz olmali)."""
    I = [_faces_at(base, ch.edges[x[0]]) for x in ch.items]
    if any(len(x[5]) != 2 for x in I):
        return None
    R = max(law.R)
    size = base.BoundBox.DiagonalLength
    p0, t0 = ch.at(0.0)
    p1, t1 = ch.at(ch.L)
    t0, t1 = V(t0).normalize(), V(t1).normalize()
    far = size + 2.0 * R
    plain = None
    if len(ch.items) == 1 and _straight(ch.edges[ch.items[0][0]]) and all(_level(f) for f in I[0][5]):
        q, t, a, b, _i, F = I[0]
        eps = min(1e-3 * ch.L, 0.01)
        u, w = _into(F[0], q, t, a, eps), _into(F[1], q, t, b, eps)
        if u is None or w is None:
            return None
        deep = 2.0 * R / math.tan(u.getAngle(w) / 2) + R
        o = p0 - t0 * far
        plain = Part.Face(Part.makePolygon([o, o + u * deep, o + w * deep, o])).extrude(t0 * (ch.L + 2.0 * far))
    else:                                                  # egri parca: butun zincirin ortak duz yuzu, oteki yuzler ona dik
        for w in [f for f in I[0][5] if _level(f) and all(any(f.isSame(g) for g in x[5]) for x in I)]:
            m = next(n for n, f in zip(I[0][2:4], I[0][5]) if f.isSame(w))
            rest = [next((n, f) for n, f in zip(x[2:4], x[5]) if not f.isSame(w)) for x in I]
            if any(abs(n.dot(m)) > 1e-6 for n, _f in rest):
                continue
            E = [ch.edges[x[0]] for x in ch.items]
            A, B = p0 - t0 * far, p1 + t1 * far
            n0, n1 = (-1.0 * n for n in (rest[0][1].normalAt(*rest[0][1].Surface.parameter(p0)),
                                         rest[-1][1].normalAt(*rest[-1][1].Surface.parameter(p1))))
            wide = 3.0 * R + 0.1 * size                    # duvarin icine dogru; iki uc birbirini kesmesin diye dar
            ring = [Part.makeLine(A, p0)] + [e.copy() for e in E] + [Part.makeLine(p1, B)]
            for deep in (wide + far, wide):
                try:
                    back = Part.makePolygon([B, B + n1 * deep, A + n0 * deep, A]).Edges
                    f = Part.Face(Part.Wire(Part.__sortEdges__(ring + back)))
                    if f.isValid():
                        plain = f.extrude(m * (-3.0 * R))
                        break
                except Exception:
                    continue
            if plain is not None:
                break
    if plain is None:
        return None
    if plain.Volume < 0:
        plain.reverse()
    mid = Part.Vertex(ch.at(ch.L / 2)[0])
    k = [i for i, e in enumerate(plain.Edges) if e.distToShape(mid)[0] < 1e-6]
    if len(k) != 1 or not plain.isValid():
        return None
    c = chains(plain, k)[0]
    if law.constant:
        new = Law(c, [], law.R[0])
    else:
        ahead = c.at(0.0)[0].distanceToPoint(p0) < c.at(c.L)[0].distanceToPoint(p0)
        new = Law(c, [((far + x) if ahead else c.L - far - x, r) for x, r in zip(law.S, law.R)], law.R[0])
        if not ahead:
            new.radius = law.R[-1]
        new = Law(c, new.pts + [(0.0, law.R[0 if ahead else -1]), (c.L, law.R[-1 if ahead else 0])], law.R[0])
    done = _direct(plain, [(c, new)])
    if done is None or not done[0].isValid():
        return None
    tool = _bare(plain, 0).cut(_bare(done[0], 0))
    for p, d, n in ((p0, t0 * -1, I[0]), (p1, t1, I[-1])):  # kosenin hemen disinda ilerlerken malzemeye girilen ilk yer
        out = (n[2] + n[3]).normalize() * (0.02 * R)
        ray = Part.makeLine(p + out + d * 1e-4, p + out + d * far)
        hit = ray.common(base).Edges
        if not hit:
            continue
        x = min((v.Point for e in hit for v in e.Vertexes), key=lambda q: (q - p).dot(d))
        face = min(base.Faces, key=lambda f: f.distToShape(Part.Vertex(x))[0])
        nrm = d
        if _level(face):
            g = face.normalAt(*face.Surface.parameter(x))
            nrm = g if g.dot(d) > 0 else g * -1
            if nrm.dot(d) < 0.05:
                nrm = d
        keep = Part.makeBox(4 * far, 4 * far, 4 * far, V(-2 * far, -2 * far, 0))
        keep.Placement = App.Placement(x, App.Rotation(V(0, 0, 1), nrm * -1))
        tool = tool.common(keep)
    for_mid = [q for q in tool.Solids if q.distToShape(mid)[0] < 1e-6]
    return for_mid[0] if len(for_mid) == 1 else None


def _extended(base, jobs, watch=None, way=0):
    """Uzatilmis parcalar: her birinin kesicisi govdeden alinir; yalniz secili kenara degen parca (arkadaki baska cikintiya
    dokunulmaz). Ic kose zincirleri once, kendi yollariyla. (adsiz sekil, gecmisi, siki denetim) ya da None."""
    rest = [j for j in jobs if not j[0].extend]
    cur = None
    if rest:
        cur = solve(base, rest)
        if cur is None:
            return None
    if watch is not None:
        if way in watch.skip:
            return None
        watch.way(way)
    for ch, law in [j for j in jobs if j[0].extend]:
        tool = _long_tool(base, ch, law)
        if tool is None:
            return None
        bits = []
        for r in ch.cut or ((),):                          # kesme duzlemleri kesiciyi de sinirlar
            x = tool
            for h in r:
                p, n = V(*h[:3]), V(*h[3:])
                big = 4.0 * (base.BoundBox.DiagonalLength + tool.BoundBox.DiagonalLength)
                c = tool.CenterOfMass
                p = c - n * (c - p).dot(n)
                room = Part.makeBox(2 * big, 2 * big, big, V(-big, -big, 0))
                room.Placement = App.Placement(p, App.Rotation(V(0, 0, 1), n))
                x = x.common(room)
            bits += x.Solids
        edges = Part.makeCompound([e.copy() for e in ch.edges.values()])
        for t in bits:
            for x in _bare(base, 0).common(_bare(t, 0)).Solids:
                if x.distToShape(edges)[0] > 1e-6:
                    continue
                src = base if cur is None else cur[0]
                got = _apply(src, x, list(ch.edges.items()), False, merge="quick")
                if got is None or not usable(got[0]) or got[0].Volume >= src.Volume:
                    return None
                if cur is not None:                        # kenar adlari hep asil govdenin; oteki adlar zincirlenir
                    got = (got[0], {k: v if v[1] and v[0].startswith("Edge") else cur[1][v[0]] for k, v in got[1].items()
                                    if v[1] and v[0].startswith("Edge") or v[0] in cur[1]})
                cur = got
    if cur is None:
        return None
    first = (cur[0], cur[1], False)
    if watch is not None:
        watch.have(first)
    if _strict(first[0]):
        return first[0], first[1], True
    tidy = _tidy(first[:2])
    return (tidy[0], tidy[1], True) if tidy[0] is not first[0] else first


def _segment(base, jobs, watch=None):
    """Yalniz secili parca. Iki ucu da teget komsuda duran dis kenarda uzatilmis kesici (_long_tool) uclardaki duzlemlerde kirpilir:
    hizli ve saglam. Digerlerinde, ya da olmazsa, govdenin o bolgesinde fillet (_windowed); o da olmazsa yine kesici."""
    def tool():
        J = []
        for ch, law in jobs:
            c = copy.copy(ch)
            c.extend = True
            J.append((c, law))
        return _extended(base, J, watch, TOOL_WAY)
    outer = not any(_faces_at(base, e)[4] for ch, _l in jobs for e in ch.edges.values())
    easy = False
    if outer and all(all(ch.stops) for ch, _l in jobs):    # top iki yuze de degiyorsa iki yol ayni sonucu verir
        try:
            big = largest(base, [ch for ch, _l in jobs])
            easy = big is not None and max(max(law.R) for _c, law in jobs) <= big
        except Exception:
            easy = False
    first = tool() if easy else None
    if first is not None and first[2]:
        return first
    got = _windowed(base, jobs, watch)
    if got is None and outer and not easy:
        got = tool()
    return got if got is not None and (got[2] or first is None) else first


TOOL_WAY = 900000                          # watch: kesici yolunun sirasi, parcalarinkiyle karismasin


def _stopped(ch, cut):
    """Yalniz secili parca: zincirin durdugu uclara tegete dik duzlem; kesme duzlemlerinin bolgeleriyle birlikte. Cok donen
    parca (yay) 120 dereceyi asmayan dilimlere bolunur: iki yari uzayin arasi daha genis bir yayi tutamaz."""
    if not any(ch.stops):
        return cut
    n = 48
    T = [ch.at(ch.L * k / n)[1].normalize() for k in range(n + 1)]
    turn = [0.0]
    for a, b in zip(T, T[1:]):
        turn.append(turn[-1] + math.acos(min(1.0, max(-1.0, a.dot(b)))))
    m = max(1, int(math.ceil(turn[-1] / math.radians(120) - 1e-6)))
    S = [0.0] + [ch.L * min(k for k in range(n + 1) if turn[k] >= turn[-1] * i / m) / n for i in range(1, m)] + [ch.L]
    own = []
    for i, (a, b) in enumerate(zip(S, S[1:])):
        h = []
        for s, k, on in ((a, 1.0, i > 0 or ch.stops[0]), (b, -1.0, i < m - 1 or ch.stops[1])):
            if on:
                p, t = ch.at(s)
                t = V(t).normalize() * k
                h.append(tuple(round(x, 9) for x in (p.x, p.y, p.z, t.x, t.y, t.z)))
        own.append(tuple(h))
    return tuple(r + h for r in (cut or ((),)) for h in own)


def _all_cuts(jobs):
    out = []
    for ch, _law in jobs:
        out += [r for r in ch.cut if r not in out]
    return tuple(out)


def _tasks(base, jobs):
    """[(bolge, zincirler)]: ayni bolgedekiler birlikte. Tek bolgeli komsu gruplar (ortak kose ya da ortak yuz), birinin duzlemi
    otekinin fillet'ini kesmiyorsa birlestirilir: kosedeki yama ve karsilikli kenarlar birlikte hesaplanmali."""
    B = []
    for j in jobs:
        cut = j[0].cut or ((),)
        hit = next((b for b in B if b[0] == cut), None)
        if hit is None:
            B.append([cut, [j]])
        else:
            hit[1].append(j)

    def near(a, b):
        E, F = ([e for ch, _l in x for e in ch.edges.values()] for x in (a, b))
        return any(v.isSame(w) for e in E for v in e.Vertexes for f in F for w in f.Vertexes) \
            or any(x.isSame(y) for e in E for x in _faces_of(base, e) for f in F for y in _faces_of(base, f))

    def free(region, group):                               # duzlemler grubun fillet'lerine degmiyor, olsa olsa dik kesiyor
        for ch, law in group:
            room = 3.0 * max(law.R)
            for k in range(25):
                p, t = ch.at(ch.L * k / 24)
                for h in region:
                    d = (p - V(*h[:3])).dot(V(*h[3:]))
                    if d < -1e-6 or d < room and abs(V(t).normalize().dot(V(*h[3:]))) < 0.9:
                        return False
        return True
    again = True
    while again:
        again = False
        for i, a in enumerate(B):
            for b in B[i + 1:]:
                if len(a[0]) == len(b[0]) == 1 and near(a[1], b[1]) and free(a[0][0], b[1]) and free(b[0][0], a[1]):
                    a[0], a[1] = (a[0][0] + tuple(h for h in b[0][0] if h not in a[0][0]),), a[1] + b[1]
                    B.remove(b)
                    again = True
                    break
            if again:
                break
    return [(r, g) for cut, g in B for r in cut if not r or any(_within(q, r) > 1e-6 for ch, _l in g for q in _walk(ch))]


def plane_of(obj, link, sub):
    """(nokta, birim normal) fillet'in govdesinin koordinatinda; duz degilse None."""
    try:
        if sub.split(".")[-1].startswith("Face"):
            f = link.Shape.getElement(sub.split(".")[-1])
            if not _level(f):
                return None
            p, n = f.CenterOfMass, f.normalAt(*f.Surface.parameter(f.CenterOfMass))
        elif link.TypeId in ("App::Plane", "PartDesign::Plane", "Part::DatumPlane"):
            p, n = link.Placement.Base, link.Placement.Rotation.multVec(V(0, 0, 1))
        else:
            return None
        own = obj.getGlobalPlacement().multiply(obj.Placement.inverse())
        T = own.inverse().multiply(link.getGlobalPlacement().multiply(link.Placement.inverse()))
        return T.multVec(p), T.Rotation.multVec(n).normalize()
    except Exception:
        return None


def cut_links(obj):
    """[(nesne, alt ad)]: secili duzlemler, secilis sirasiyla."""
    if "CutPlanes" not in obj.PropertiesList:
        return []
    return [(o, s) for o, subs in obj.CutPlanes for s in (subs if isinstance(subs, (tuple, list)) else (subs,)) or ("",)]


def _walk(ch, n=200):
    return [ch.at(ch.L * k / n)[0] for k in range(n + 1)]


def cut_regions(obj, CH):
    """Fillet yapilacak bolgeler: ((yari uzay, ...), ...), yari uzay (x, y, z, nx, ny, nz), normal iceri bakar. Duzlem yoksa
    (). Bolgeler birbirine girmez. Hata metni: duzlem kaybolmus ya da bolgede hic kenar yok."""
    P = []
    for o, sub in cut_links(obj):
        x = plane_of(obj, o, sub)
        if x is None:
            return QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Magic Fillet: a cutting plane no longer exists or is not flat; select it again")
        P.append(x)
    if not P:
        return ()
    W = [_walk(ch) for ch in CH]
    half = lambda p, n, k: tuple(round(x, 9) for x in (p.x, p.y, p.z, k * n.x, k * n.y, k * n.z))
    if len(P) == 1:
        out = ((half(P[0][0], P[0][1], -1 if obj.CutOtherSide else 1),),)
    else:
        def meets(p, n):                                   # duzlemin kenarlari kestigi yer; kesmiyorsa kenarlarin ortasindan inen dik
            X = []
            for w in W:
                d = [(q - p).dot(n) for q in w]
                X += [a + (b - a) * (x / (x - y)) for a, b, x, y in zip(w, w[1:], d, d[1:]) if x * y < 0 or x == 0 and y != 0]
            if X:
                return sum(X, V()) * (1.0 / len(X))
            m = sum((w[len(w) // 2] for w in W), V()) * (1.0 / len(W))
            return m - n * (m - p).dot(n)
        C = [meets(*x) for x in P[:2]]
        K = [1 if (C[1 - i] - p).dot(n) >= 0 else -1 for i, (p, n) in enumerate(P[:2])]
        a, b = P[0] + (K[0],), P[1] + (K[1],)
        no = lambda x: half(x[0], x[1], -x[2])
        out = ((no(a),), (half(*a), no(b))) if obj.CutOtherSide else ((half(*a), half(*b)),)
    if not any(_within(q, r) > 1e-6 for r in out for w in W for q in w):
        return QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Magic Fillet: no selected edge lies on this side of the cutting planes")
    return out


def _within(q, region):
    """Noktanin bolgenin en yakin duzlemine uzakligi; disaridaysa eksi."""
    return min((q - V(*h[:3])).dot(V(*h[3:])) for h in region)


def cut_rows(rows, regions, closed=False):
    """Onizleme seridi (n kesit, m nokta, 3) -> bolgelerin icinde kalan parcalari. Her sutun kendi kesisme yerinde biter."""
    Q = np.asarray(rows, float)
    if len(Q) < 24:
        x = np.linspace(0, len(Q) - 1, 49)
        i = np.minimum(x.astype(int), len(Q) - 2)
        Q = Q[i] + (Q[i + 1] - Q[i]) * (x - i)[:, None, None]
    out = []
    for r in regions:
        A = Q
        d = np.min([(A - np.array(h[:3])) @ np.array(h[3:]) for h in r], axis=0)
        on = (d > 0).any(1)
        if closed and on[0] and not on.all():              # baslangic bolgenin icinde: halkayi disaridan baslat
            k = int(np.argmin(on))
            A, d = np.roll(A[:-1], -k, 0), np.roll(d[:-1], -k, 0)
            A, d = np.concatenate([A, A[:1]]), np.concatenate([d, d[:1]])
            on = (d > 0).any(1)
        edge = np.flatnonzero(np.diff(np.concatenate([[0], on.astype(int), [0]])))
        for i0, i1 in zip(edge[::2], edge[1::2]):
            m = A.shape[1]
            t0, t1 = np.zeros(m), np.zeros(m)
            for j in range(m):
                I = np.flatnonzero(d[i0:i1, j] > 0) + i0
                if not len(I):
                    t0[j] = t1[j] = i0 + np.argmax(d[i0:i1, j])
                    continue
                a, b = I[0], I[-1]
                t0[j] = a if a == 0 else a - d[a, j] / (d[a, j] - d[a - 1, j])
                t1[j] = b if b == len(A) - 1 else b + d[b, j] / (d[b, j] - d[b + 1, j])
            x = t0 + (t1 - t0) * np.linspace(0, 1, i1 - i0 + 2)[:, None]
            k = np.minimum(x.astype(int), len(A) - 2)
            J = np.arange(m)
            out.append(A[k, J] + (A[k + 1, J] - A[k, J]) * (x - k)[..., None])
    return out


class _Window(Law):
    """Zincirin bir parcasinda ayni yaricap yasasi: dugumleri ve egimleri asil yasadan."""

    def __init__(self, ch, whole, law):
        self.pts, self.radius, self.closed, self.constant = [], law.radius, ch.closed, law.constant
        p, t = ch.at(ch.L / 2)
        mid, t0 = min(((e.distToShape(Part.Vertex(p))[0], s0 + (x if fwd else n - x), fwd)
                       for i, fwd, s0, n in whole.items for e in (whole.edges[i],)
                       for x in (min(max(e.Curve.length(e.FirstParameter, e.Curve.parameter(p)), 0.0), n)
                                 if e.Curve.parameter(p) > e.FirstParameter else 0.0,)), key=lambda x: x[0])[1:]
        k = 1 if whole.at(mid)[1].dot(t) > 0 else -1
        old = lambda s: mid + k * (s - ch.L / 2)
        wrap = (lambda s: s % whole.L) if whole.closed else (lambda s: min(max(s, 0.0), whole.L))
        S = {0.0, ch.L}
        for x in law.S:
            for turn in ((-1, 0, 1) if whole.closed else (0,)):
                s = ch.L / 2 + k * (x + turn * whole.L - mid)
                if 1e-4 * ch.L < s < (1 - 1e-4) * ch.L:
                    S.add(s)
        self.S = sorted(S)
        self.R = [law(wrap(old(s))) for s in self.S]
        h = 1e-5 * whole.L
        self.m = [k * (law(wrap(old(s) + h)) - law(wrap(old(s) - h))) / (2 * h) for s in self.S]


class _Step(object):
    """Bolgenin tek parcasindaki solve'un izleyicisi: yollarin sirasi parcalar arasinda karismaz."""

    def __init__(self, watch, k, whole):
        self.watch, self.k, self.whole = watch, 1000 * k, whole
        self.skip = [x - self.k for x in watch.skip]

    def way(self, k):
        self.watch.way(k + self.k)

    def have(self, res):
        if self.whole is not None:
            got = self.whole(res)
            if got is not None:
                self.watch.have(got)


def _windowed(base, jobs, watch=None):
    """Kesme duzlemleri arasinda fillet: (adsiz sekil, gecmisi, siki denetim) ya da None."""
    box = base.BoundBox
    size = 4.0 * box.DiagonalLength + 1.0
    same = {"%s%d" % (n, i): ("%s%d" % (n, i), False) for n, x in
            (("Face", base.Faces), ("Edge", base.Edges), ("Vertex", base.Vertexes)) for i in range(1, len(x) + 1)}
    parts = []                                             # [(parca, zincirleri, asil kenarlari)]
    for region, group in _tasks(base, jobs):
        part, tags = _bare(base, 1), {1: same}
        for h in region:
            p, n = V(*h[:3]), V(*h[3:])
            p = p + (box.Center - p) - n * (box.Center - p).dot(n)
            room = Part.makeBox(2 * size, 2 * size, size, V(-size, -size, 0))
            room.Placement = App.Placement(p, App.Rotation(V(0, 0, 1), n))
            part = part.common(_bare(room, 2))
            src = _history(part, tags=tags)
            part = _bare(part, 1)
            tags = {1: src}
        src = tags[1]
        for solid in part.Solids:
            raw = _bare(solid, 0)
            index = {}                                     # bilesigin kenari -> bu parcanin kenari
            for i, e in enumerate(solid.Edges):
                index.setdefault(e.hashCode(), []).append((i, e))
            todo, own = [], []
            for ch, law in group:
                idx = []
                for j, e in enumerate(part.Edges, 1):
                    s = src.get("Edge%d" % j, ("",))[0]
                    if s.startswith("Edge") and int(s[4:]) - 1 in ch.edges:
                        idx += [i for i, x in index.get(e.hashCode(), ()) if x.isSame(e)]
                todo += [(c, _Window(c, ch, law)) for c in chains(raw, idx)]
                own += list(ch.edges.items()) if idx else []
            if todo:
                parts.append((raw, todo, own))
    if not parts:
        return None
    bits = []

    def change(raw, todo, res):
        signs = {_faces_at(raw, c.edges[x[0]])[4] for c, _l in todo for x in c.items}
        return _change(raw, res[0], signs.pop() if len(signs) == 1 else None, res[1])

    def whole(extra=None):
        """Butun parcalarin degisiklikleri asil govdede."""
        cur = None
        for (up, down), own in bits + ([extra] if extra else []):
            for bit, add in ((down, False), (up, True)):
                for x in bit.Solids if bit is not None else ():
                    got = _apply(base if cur is None else cur[0], x, own, add, merge="quick")
                    if got is None or not usable(got[0]):
                        return None
                    if cur is not None:                    # kenar adlari hep asil govdenin; oteki adlar zincirlenir
                        got = (got[0], {k: v if v[1] and v[0].startswith("Edge") else cur[1][v[0]] for k, v in got[1].items()
                                        if v[1] and v[0].startswith("Edge") or v[0] in cur[1]})
                    cur = got
        return None if cur is None else (cur[0], cur[1], False)

    for k, (raw, todo, own) in enumerate(parts):
        end = k == len(parts) - 1
        step = None if watch is None else _Step(watch, k, (lambda r: whole((change(raw, todo, r), own))) if end else None)
        res = solve(raw, todo, watch=step)
        if res is None:
            return None
        bits.append((change(raw, todo, res), own))
    got = whole()
    if got is None:
        return None
    if watch is not None:
        watch.have(got)
    if _strict(got[0]):
        return got[0], got[1], True
    tidy = _tidy(got[:2])
    return (tidy[0], tidy[1], True) if tidy[0] is not got[0] else got


_last = []                                 # [(govde, anahtar, sonuc)]: onizlemenin hesabi OK'te bir daha yapilmasin
_now = [None]                              # surecte suren isin (govde, anahtar)'i
_begun = [0.0]                             # o isin baslama ani
_cost = {}                                 # {anahtar: saniye}: uzun suren basarisizlikta suclu kenar aranmaz


def _key(jobs):
    return tuple((tuple(x[:2] for x in ch.items), tuple(law.S), tuple(law.R), ch.cut, ch.extend) for ch, law in jobs)


def _same(a, b):
    return a is not None and a[1] == b[1] and a[0].isSame(b[0]) and a[0].isEqual(b[0])


def _known(want):
    return next((x[2] for x in _last if _same(x, want)), None)


def _store(want, got):
    _now[0] = None
    _cost[want[1]] = time.monotonic() - _begun[0]
    _last.insert(0, (want[0], want[1], got))
    del _last[6:]
    return got


def _solved(base, jobs, wait=True):
    """(sonuc, sorun): sonuc (adsiz sekil, gecmisi, siki denetim) ya da None; sorun: cekirdek coktu ya da takildi.
    Hesap ayri bir surecte yapilir (magicfillet_worker). wait=False: bitmediyse None, sonra yeniden sorulur."""
    from .magicfillet_worker import client
    want = (base, _key(jobs))
    got = _known(want)
    if got is not None:
        return got
    if not client.off:
        if client.job is None or not _same(_now[0], want):
            _begun[0] = time.monotonic()
            client.start(base, jobs)
            _now[0] = want
        got = client.wait() if wait else client.poll()
        if got is None:
            return None
        if got != "off":
            return _store(want, got)
    _begun[0] = time.monotonic()
    return _store(want, (solve(base, jobs), False))        # freecadcmd yok: FreeCAD'in icinde


def fillet(base, jobs):
    """Adlari base'e bagli yeni sekil ya da None."""
    res = _solved(base, jobs)[0]
    return None if res is None else _named(res[0], res[1], base, _all_cuts(jobs))


def blend_faces(base, jobs, wait=True):
    """Gercek fillet yuzleri (onizleme icin); yapilamiyorsa [], denetimi bitmeyen kusurlu
    sonucta True (yuzunu aga cevirmek de saniyeler suruyor). wait=False: hesap suruyorsa None."""
    got = _solved(base, jobs, wait)
    if got is None:
        return None
    res = got[0]
    if res is None:                                        # olan sonucun gecerliligi hesap surecinde denetlendi
        return []
    if res[2] is None:
        return True
    F = res[0].Faces
    return [F[int(el[4:]) - 1] for el, (_s, gen) in res[1].items() if gen and el.startswith("Face")]


def early_faces(base, jobs):
    """Hesap surerken: gecerli sonuc hazir ama siki denetimi bitmemisse fillet yuzleri, degilse None."""
    from .magicfillet_worker import client
    if client.job is None or not _same(_now[0], (base, _key(jobs))):
        return None
    res = client.early()
    if res is None:
        return None
    F = res[0].Faces
    return [F[int(el[4:]) - 1] for el, (_s, gen) in res[1].items() if gen and el.startswith("Face")]


def usable(shape):
    return shape is not None and not shape.isNull() and shape.isValid() and shape.Volume > 0


def _strict(shape):
    """Siki boolean denetimi (gecerli oldugu bilinen sekilde)."""
    try:
        shape.check(True)
        return True
    except Exception:
        return False


def clean(shape):
    """Sonuc kullanilabilir mi: (gecerli, siki boolean denetiminden de temiz)."""
    return (True, _strict(shape)) if usable(shape) else (False, False)


# ------------------------------------------------------------------ nesne
def _skin(base, res, hist):
    """Eklenen ya da alinan parca, butun govdeyi kesmeden: fillet yuzleri + eski yuzlerin degisen seritleri dikilir. Buyuk
    govdede boolean 9 s, bu 0,3 s (olculdu). Kapanmazsa ya da hacmi tutmazsa None."""
    RF, own, F = res.Faces, {}, []
    for el, (s, gen) in hist.items():
        if el.startswith("Face"):
            if gen:
                F.append(RF[int(el[4:]) - 1].copy())
            else:
                own.setdefault(s, []).append(RF[int(el[4:]) - 1])
    if not F or len(F) + sum(len(x) for x in own.values()) != len(RF):
        return None
    for k, f in enumerate(base.Faces, 1):
        new = own.get("Face%d" % k, [])
        if new and abs(f.Area - sum(x.Area for x in new)) < 1e-9 * max(f.Area, 1.0):
            continue
        old = f.copy()
        for x in new:
            old = old.cut(x.copy())
            F += x.copy().cut(f.copy()).Faces
        F += old.Faces
    sh = Part.makeShell(F)
    sh.sewShape()
    s = Part.makeSolid(sh)
    if s.Volume < 0:
        s.reverse()
    want = abs(res.Volume - base.Volume)
    return s if s.isValid() and abs(s.Volume - want) < 1e-3 * want else None


def _change(base, res, inner=None, hist=None):
    """(eklenen parca, alinan parca); olmayan None. inner: butun kenarlar ic (True) / dis (False) kose: tek yon yeter."""
    if inner is not None and hist:
        try:
            s = _skin(base, res, hist)
        except Exception:
            s = None
        if s is not None:
            return [s, None] if inner else [None, s]
    out = []
    for x, y, skip in ((res, base, inner is False), (base, res, inner is True)):
        if skip:
            out.append(None)
            continue
        c = _bare(x, 1).cut(_bare(y, 2))
        S = [k for k in c.Solids if k.Volume > 1e-6]
        out.append(None if not S else S[0] if len(S) == 1 else Part.makeCompound(S))
    return out


def base_shape(obj):
    b = obj.Edges[0] if obj.Edges else obj.BaseFeature
    if b is None or b.Shape.isNull():
        return None
    return b.Shape


def edge_dir(e):
    """Kenarin yonunu taniyan vektor: ucundan ucuna, kapaliysa basindaki teget."""
    a, b, ta, _tb = _ends(e)
    d = b - a
    return d.normalize() if d.Length > 1e-7 else ta


def edge_names(obj):
    """Secili kenar adlari (panel secimsiz acildiysa bos)."""
    return [s for s in (obj.Edges[1] if obj.Edges else []) if s]


def edge_index(obj, shape):
    """Secili kenarlarin sirasi (0..); kaybolmus kenar varsa hata metni."""
    out = []
    for s in edge_names(obj):
        m = re.search(r"Edge(\d+)$", s)
        if not m or s.startswith("?") or int(m.group(1)) > len(shape.Edges):
            return QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Magic Fillet: a selected edge no longer exists; select it again")
        out.append(int(m.group(1)) - 1)
    if not out:
        return QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Magic Fillet: select at least one edge")
    return out


def read(obj, shape=None, ready=None):
    """[(Chain, Law, [(nokta sirasi, s)])] ya da hata metni. ready: ayni kenarlarin onceden kurulmus zincirleri."""
    shape = shape or base_shape(obj)
    if shape is None:
        return QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Magic Fillet: the Body has no solid yet")
    idx = edge_index(obj, shape)
    if isinstance(idx, str):
        return idx
    dirs = list(obj.EdgeDirections)
    CH = ready or chains(shape, idx, only_selected(obj))
    out = []
    pts = list(obj.RadiusPoints)
    cut = cut_regions(obj, CH)
    if isinstance(cut, str):
        return cut
    for ch in CH:
        # ic kosede uzatilan dolgu bosa cikar: orada yalniz parcanin kendisi
        ch.extend = extended(obj) and not ch.closed and not any(_faces_at(shape, e)[4] for e in ch.edges.values())
        ch.cut = cut if ch.extend else _stopped(ch, cut)
        mine = []
        for k, p in enumerate(pts):
            e = int(round(p.x))
            if not 0 <= e < len(idx) or idx[e] not in ch.edges:
                continue
            t = min(max(p.y, 0.0), 1.0)
            if e < len(dirs) and edge_dir(shape.Edges[idx[e]]).dot(dirs[e]) < 0:
                t = 1.0 - t                                # ust ozellik kenari ters cevirmis
            mine.append((k, ch.s_of(idx[e], t)))
        ch.others = [e for c in CH if c is not ch for e in c.edges.values()]
        out.append((ch, Law(ch, [(s, max(pts[k].z, 1e-3)) for k, s in mine], obj.Radius.Value), mine))
    return out


def _never(base, job):
    """Yaricap kucultmek de ise yaramaz mi: ucunda teget biten bir egri kenar var ve kucuk yaricap da olmuyor."""
    ch = job[0]
    if ch.closed:
        return False
    for s in (0.0, ch.L):
        p, t = ch.at(s)
        E = [e for e in base.Edges if not e.Degenerated and any(v.Point.distanceToPoint(p) < 1e-6 for v in e.Vertexes)]
        if any(not _sharp(base, e) for e in E):            # iki duvar teget birlesiyor
            small = Law(ch, [], min(0.02 * ch.L, 0.1 * min(job[1].R)))
            return _solved(base, [(ch, small)])[0] is None
    return False


def compute(obj):
    """Fillet'li sekil; olmazsa nedenini soyleyen RuntimeError."""
    base = base_shape(obj)
    jobs = read(obj, base)
    if isinstance(jobs, str):
        raise RuntimeError(translate("PimpMyFreeCAD", jobs))
    if obj.Radius.Value <= 0:
        raise RuntimeError(translate("PimpMyFreeCAD", "Magic Fillet: the radius must be larger than zero"))
    jobs = [(ch, law) for ch, law, _m in jobs]
    got, trouble = _solved(base, jobs)
    if got is None and trouble:
        raise RuntimeError(translate("PimpMyFreeCAD", "Magic Fillet: the geometry kernel crashed or hung on this radius. FreeCAD is "
                                     "not affected. Try a slightly different radius"))
    if got is None and _cost.get(_key(jobs), 0.0) > 6.0:   # her kenari yeniden denemek FreeCAD'i dakikalarca bekletiyordu
        raise RuntimeError(translate("PimpMyFreeCAD", "Magic Fillet: the fillet failed. Try a smaller radius"))
    if got is None:
        bad = []
        if len(jobs) > 1:                                  # hangisi: her zincir tek basina denenir
            bad = [j for j in jobs if _solved(base, [j])[0] is None]
        names = ", ".join("Edge%d" % (x[0] + 1) for j in bad or jobs for x in j[0].items)
        fixed = [(c, Law(c, [], max(law.R))) for c, law in bad or jobs]
        if any(not law.constant for _c, law in jobs) and _solved(base, fixed)[0] is not None:
            raise RuntimeError(translate("PimpMyFreeCAD", "Magic Fillet: %s works with one radius for now, not with a changing one")
                               % names)
        if any(_never(base, j) for j in bad or jobs):
            raise RuntimeError(translate("PimpMyFreeCAD", "Magic Fillet: %s cannot be rounded yet, a smaller radius will not help. "
                                         "The edge ends where a flat wall runs smoothly into a curved one") % names)
        if bad:
            raise RuntimeError(translate("PimpMyFreeCAD", "Magic Fillet: these edges cannot take this radius: %s") % names)
        raise RuntimeError(translate("PimpMyFreeCAD", "Magic Fillet: the fillet failed. Try a smaller radius"))
    if got[2] is None:
        App.Console.PrintWarning(translate("PimpMyFreeCAD", "%s: the result is valid, but its strict check did not finish. A slightly "
                                           "different radius is safer.\n") % obj.Label)
    elif not got[2]:
        App.Console.PrintWarning(translate("PimpMyFreeCAD", "%s: the result is valid but has a small flaw that can disturb later "
                                           "steps. A slightly different radius usually helps.\n") % obj.Label)
    return _named(got[0], got[1], base, _all_cuts(jobs))


lazy = False                               # commands: yeni nesne kurulurken hesap yok, onu panel yapacak


class MagicFillet:
    """Magic Fillet (PartDesign::FeatureAddSubPython) nesnesinin Proxy'si."""

    def __init__(self, obj):
        obj.addProperty("App::PropertyLinkSub", "Edges", "Fillet", "Edges to round")
        obj.addProperty("App::PropertyLength", "Radius", "Fillet", "Radius where no point says otherwise").Radius = 2.0
        obj.addProperty("App::PropertyVectorList", PROPS, "Fillet",
                        "Radius points: x = number of the edge in Edges (from 0), y = place on it (0..1), z = radius")
        obj.addProperty("App::PropertyVectorList", "EdgeDirections", "Fillet", "Direction of the edges when the points were set")
        obj.setEditorMode("EdgeDirections", 2)
        add_cut_properties(obj)
        obj.Proxy = self

    def execute(self, obj):
        if lazy or not edge_names(obj):                    # panel aciliyor ya da secim yok: govde oldugu gibi, hata degil
            base = base_shape(obj)
            if base is None:
                raise RuntimeError(translate("PimpMyFreeCAD", "Magic Fillet: the Body has no solid yet"))
            obj.Shape = base
            return
        res = compute(obj)
        self.share(obj, res)
        obj.Shape = res

    @staticmethod
    def share(obj, res):
        """Desen ve ayna araclari (Polar / Linear Pattern, Mirrored) icin fillet'in ekledigi ya da aldigi parca."""
        if "AddSubShape" not in obj.PropertiesList:
            return
        base = base_shape(obj)
        from .magicfillet_worker import client
        want = (base, _key([j[:2] for j in read(obj, base)]))
        known = _known(want)
        if known and known[0] and known[0][2] is None:     # siki denetimi bitmeyen sekil: bu kesisim de bitmez
            got = None
        else:
            E = base.Edges
            signs = {_faces_at(base, E[x[0]])[4] for j in read(obj, base) for x in j[0].items}
            inner = signs.pop() if len(signs) == 1 else None
            got = "off" if client.off else client.change(base, res, inner, known and known[0] and known[0][1])
        if got == "off":
            got = _change(base, res, inner, known and known[0] and known[0][1])
        if got is None:                                    # kusurlu sekilde bitmiyor (45 s olculdu): desen hata verir, fillet kalir
            obj.AddSubShape = Part.Shape()
            return
        up, down = got
        op = "Subtraction" if up is None or down is not None and down.Volume > up.Volume else "Union"
        if "Operation" in obj.PropertiesList:
            if obj.Operation != op:
                obj.Operation = op
        elif op == "Subtraction":                          # FreeCAD 1.0 / 1.1: ozellik yok, tur hep "ekle". Alinan parca
            obj.AddSubShape = Part.Shape()                 # verilirse desen onu ekler; bos birakilinca desen hata verir
            return
        obj.AddSubShape = (down if op == "Subtraction" else up) or Part.Shape()
        if up is not None and down is not None:
            App.Console.PrintWarning(translate("PimpMyFreeCAD", "%s rounds inner and outer edges together: patterns can copy only "
                                               "one of them. Use separate fillets, or the pattern mode Whole shape.\n") % obj.Label)

    def onChanged(self, obj, prop):
        """Araya adim eklenince / silinince Body BaseFeature'i degistirir: kenarlar yeni govdede adlariyla bulunur."""
        if prop != "BaseFeature" or "Edges" not in obj.PropertiesList or obj.Document.Restoring:
            return
        new, link = obj.BaseFeature, obj.Edges
        if new is None or not link or link[0] is None or link[0] is new:
            return
        obj.Edges = (new, moved_edges(link[0].Shape, new.Shape, link[1]))

    def dumps(self):
        return None

    def loads(self, state):
        return None


def moved_edges(old, new, subs):
    """Kenar adlari bir govdeden otekine: once ayni topolojik ad, yoksa ayni yerdeki kenar; bulunamazsa ad oldugu gibi."""
    out = []
    for s in subs:
        r = None
        try:
            name = old.getElementMappedName(s)
            el = new.getElementIndexedName(name) if name else ""
            if el and el != name and re.match(r"Edge\d+$", el):
                r = el
            else:
                e = old.getElement(s)
                c, n = e.valueAt(sum(e.ParameterRange) / 2), e.Length
                for i, x in enumerate(new.Edges, 1):
                    if not x.Degenerated and abs(x.Length - n) < 1e-6 and \
                            x.valueAt(sum(x.ParameterRange) / 2).distanceToPoint(c) < 1e-6:
                        r = "Edge%d" % i
                        break
        except Exception:
            pass
        out.append(r or s)
    return out


class ViewProviderMagicFillet:
    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object

    def doubleClicked(self, vobj):
        import FreeCADGui as Gui
        Gui.ActiveDocument.setEdit(vobj.Object, 0)
        return True

    def setEdit(self, vobj, mode=0):
        if mode != 0:
            return None
        from . import magicfillet_gui
        magicfillet_gui.start(vobj.Object)
        return True

    def unsetEdit(self, vobj, mode=0):
        if mode != 0:
            return None
        from . import magicfillet_gui
        magicfillet_gui.stop()
        return True

    def getIcon(self):
        import os
        return os.path.join(ICONPATH, "pda_magicfillet.svg")

    def dumps(self):
        return None

    def loads(self, state):
        return None


def set_edges(obj, base, subs):
    """Kenarlari ata; yonleri de sakla (noktalarin yeri kenarin yonune gore)."""
    obj.Edges = (base, list(subs))
    obj.EdgeDirections = [edge_dir(base.Shape.getElement(s)) for s in subs]


def place(obj, chain, s):
    """Zincirin s yeri -> (Edges'teki sira, kenardaki t). Zincire tegetlikle girmis, secilmemis kenarsa listeye eklenir."""
    shape = base_shape(obj)
    i, t = chain.edge_at(s)
    idx = edge_index(obj, shape)
    d = edge_dir(shape.Edges[i])
    if i not in idx:
        old = list(obj.EdgeDirections)
        obj.Edges = (obj.Edges[0], list(obj.Edges[1]) + ["Edge%d" % (i + 1)])
        obj.EdgeDirections = old + [d]
        return len(idx), t
    k = idx.index(i)
    dirs = obj.EdgeDirections
    return k, 1.0 - t if k < len(dirs) and d.dot(dirs[k]) < 0 else t


def change_edges(obj, add=(), remove=()):
    """Kenar ekle / cikar; kalan noktalar kendi kenarinda kalir."""
    base, subs = obj.Edges[0] if obj.Edges else obj.BaseFeature, edge_names(obj)
    dirs = list(obj.EdgeDirections)
    keep = [k for k, s in enumerate(subs) if s not in remove]
    new = [s for s in add if s not in subs]
    pts = [V(keep.index(int(p.x)), p.y, p.z) for p in obj.RadiusPoints if int(p.x) in keep]
    obj.RadiusPoints = pts
    obj.EdgeDirections = [dirs[k] for k in keep] + [edge_dir(base.Shape.getElement(s)) for s in new]
    obj.Edges = (base, [subs[k] for k in keep] + new)
    return True


class Frame(object):
    """Zincirin bir yerindeki kesit duzlemi (onizleme): p nokta, a / b yuz normalleri, d1 / d2 yuzlerin icine dogru
    kenara dik yonler, x1 / x2 yuzun o yonde bittigi uzaklik, inner ic kose mi; mate: karsi kenarin (kesit, zincir)."""

    def __init__(self, s, p, t, a, b, inner):
        self.s, self.p, self.t, self.a, self.b, self.inner = s, p, t, a, b, inner
        g = 1.0 if inner else -1.0
        d1, d2 = t.cross(a), t.cross(b)
        self.d1 = d1 if d1.dot(b) * g > 0 else d1 * -1
        self.d2 = d2 if d2.dot(a) * g > 0 else d2 * -1
        self.x1 = self.x2 = float("inf")
        self.mates, self.near = [], []
        self.even = False                                  # kisa yuz kenar boyunca ayni genislikte mi (_even)
        self.g = g
        self.w = a.getAngle(b)
        self.k = math.tan(self.w / 2)                      # degme uzakligi / yaricap

    def center(self, r):
        return self.p + (self.a + self.b) * (self.g * r / max(1.0 + self.a.dot(self.b), 1e-3))

    def coords(self, q):
        """q'nun d1, d2 uzerindeki bilesenleri (egik eksen)."""
        v = q - self.p
        c = self.d1.dot(self.d2)
        u1, u2 = v.dot(self.d1), v.dot(self.d2)
        n = max(1.0 - c * c, 1e-9)
        return (u1 - c * u2) / n, (u2 - c * u1) / n

    def removes(self, q, r):
        """Bu kenarin r yaricapli fillet'i q'yu goturur mu (ic kosede: doldurur mu)."""
        x, y = self.coords(q)
        if x > self.k * r or y > self.k * r:
            return False
        v = q - self.center(r)
        return (v - self.t * v.dot(self.t)).Length > r


class _Rim(object):
    """Yuzun siniri kirik cizgi olarak: bir noktadan bir yonde yuzun nerede bittigi (duzlem; silindirde eksen yonu).
    Boolean kesisimle ayni sonucu yuzlerce kat hizli verir."""

    def __init__(self, face, own):
        self.su = face.Surface
        self.flat = "Plane" in self.su.TypeId
        self.round = "Cylinder" in self.su.TypeId
        A, B, own_ = [], [], []
        if self.flat or self.round:
            for e in face.Edges:
                if e.Degenerated or self.round and e.isSeam(face):
                    continue
                Q = [tuple(q) for q in (e.discretize(2) if "Line" in e.Curve.TypeId else e.discretize(QuasiDeflection=0.002))]
                A += Q[:-1]
                B += Q[1:]
                own_ += [0.02 if e.isSame(own) else 1e-7] * (len(Q) - 1)   # kirik cizgi yaydan 0.002 mm sapar
        self.low = np.array(own_)
        self.A, self.B = np.array(A).reshape(-1, 3), np.array(B).reshape(-1, 3)

    def reach(self, p, d):
        if self.round and self.su.Axis.cross(d).Length > 1e-6 or not (self.flat or self.round) or not len(self.A):
            return float("inf")
        o, d_ = np.array(p), np.array(d)
        X, Y = self.A - o, self.B - o
        if self.flat:
            side = np.cross(np.array(self.su.Axis), d_)
            u, w = X @ side, Y @ side
        else:
            c = self.su.Center
            r = p - c
            r = np.array(r - d * r.dot(d))
            e2 = np.cross(d_, r)
            C = np.array(c)
            u, w = (np.arctan2((Z - C) @ e2, (Z - C) @ r) for Z in (self.A, self.B))
        k = 1e-7 / (self.su.Radius if self.round else 1.0)   # tam koseden gecen isin iki kenarin arasindan kacmasin
        u, w = u + k, w + k
        hit = ((u < 0) != (w < 0)) & (np.abs(u - w) < (math.pi if self.round else np.inf))
        if not hit.any():
            return 0.0
        u, w = u[hit], w[hit]
        x, y = X[hit] @ d_, Y[hit] @ d_
        z = x + (y - x) * u / (u - w)
        z = z[z > self.low[hit]]
        return float(z.min()) if len(z) else 0.0


def loops(shape, i, toward):
    """Kenar i'nin (0..) iki yuzundeki halkalari, kenar adlariyla. Once toward yonune (bakana) daha donuk yuzunki.
    Yuzde delik varsa yalniz kenarin kendi halkasi; teget gecen kenarlar ve dikisler alinmaz."""
    e = shape.Edges[i]
    q = e.valueAt(sum(e.ParameterRange) / 2)
    F = _faces_of(shape, e)
    F.sort(key=lambda f: -f.normalAt(*f.Surface.parameter(q)).dot(toward))
    out = []
    for f in F:
        for w in f.Wires:
            if any(x.isSame(e) for x in w.Edges):
                own = {}
                for y in w.Edges:
                    own.setdefault(y.hashCode(), []).append(y)
                names = ["Edge%d" % (k + 1) for k, x in enumerate(shape.Edges) if any(x.isSame(y) for y in own.get(x.hashCode(), ()))]
                names = expand(shape, names)
                if len(names) > 1 and names not in out:
                    out.append(names)
                break
    return out


def frames(shape, chain, n):
    """Zincir boyunca n+1 kesit (Frame)."""
    out = []
    inner, faces, rims = {}, {}, {}
    for k in range(n + 1):
        s = chain.L * (k / n if chain.closed else (1 - math.cos(math.pi * k / n)) / 2)   # uclarda sik: kose kesimi duzgun
        p, t = chain.at(s)
        i, _u = chain.edge_at(s)
        e = chain.edges[i]
        if i not in inner:
            faces[i] = _faces_of(shape, e)[:2]
            rims[i] = [_Rim(f, e) for f in faces[i]]
            q = e.valueAt(sum(e.ParameterRange) / 2)
            M = [f.normalAt(*f.Surface.parameter(q)) for f in faces[i]]
            inner[i] = _inner(shape, e, q, e.tangentAt(sum(e.ParameterRange) / 2), M[0], M[1], faces[i])
        F, G = list(faces[i]), list(rims[i])
        N = [f.normalAt(*f.Surface.parameter(p)) for f in F]
        if out and N[0].dot(out[-1].a) + N[1].dot(out[-1].b) < N[1].dot(out[-1].a) + N[0].dot(out[-1].b):
            N.reverse()                                    # serit burulmasin: ayni yuz hep ayni yanda
            G.reverse()
        fr = Frame(s, p, t, N[0], N[1], inner[i])
        q = p if chain.closed else chain.at(min(max(s, 1e-4 * chain.L), (1 - 1e-4) * chain.L))[0]   # uc: yuzun ici
        fr.x1, fr.x2 = G[0].reach(q, fr.d1), G[1].reach(q, fr.d2)
        fr.edge = i
        out.append(fr)
    for i in inner:
        X = [min(f.x1, f.x2) for f in out if f.edge == i][2:-2]
        f = next((f for f in out[len(out) // 2:] + out if f.edge == i), None)
        v = f and f.p + (f.d1 * f.x1 if f.x1 <= f.x2 else f.d2 * f.x2)
        if X and max(X) < float("inf") and max(X) - min(X) < 1e-3 * max(X) and not _melts(shape, chain, (f.p, v)):
            for f in out:
                f.even = f.even or f.edge == i
    return out


def pair(all_frames):
    """Karsi karsiya duran kenarlar: her kesite, yuzun bittigi yerdeki oteki zincirin en yakin kesiti yazilir."""
    for i, fr in enumerate(all_frames):
        for f in fr:
            f.mates = []
            for x, d in ((f.x1, f.d1), (f.x2, f.d2)):
                if x == float("inf") or x < 1e-6:
                    continue
                q = f.p + d * x
                for j, other in enumerate(all_frames):
                    if j == i:
                        continue
                    m = min(other, key=lambda o: o.p.distanceToPoint(q))
                    step = 2.0 * other[-1].s / (len(other) - 1)
                    if m.p.distanceToPoint(q) <= step and m.inner == f.inner:
                        f.mates.append((m, j, x))


def corners(all_frames, all_chains):
    """Ortak kosede bulusan kenarlar: serit, komsusunun goturdugu yerde kesilir (komsu ucundan sonsuz uzar sayilir)."""
    for i, (fr, ch) in enumerate(zip(all_frames, all_chains)):
        if ch.closed:
            continue
        ends = []
        for f in (fr[0], fr[-1]):
            ends.append([(o, j) for j, (ot, c) in enumerate(zip(all_frames, all_chains)) if j != i and not c.closed
                         for o in (ot[0], ot[-1]) if o.p.distanceToPoint(f.p) < 1e-6 and o.inner == f.inner])
        for f in fr:
            f.near = ends[0] if f.s < ch.L / 2 else ends[1]


class Strip(object):
    """Bir zincirin onizleme seridi: butun kesitlerin yaylari tek seferde (numpy). Kurallar arc() ile ayni. pair() ve
    corners() bittikten sonra kurulur."""

    def __init__(self, fr):
        self.fr = fr
        v = lambda name: np.array([tuple(getattr(f, name)) for f in fr])
        x = lambda name: np.array([getattr(f, name) for f in fr], float)
        self.p, self.a, self.b, self.w, self.k, self.s = v("p"), v("a"), v("b"), x("w"), x("k"), x("s")
        self.me = self._side(fr)
        self.x1, self.x2, self.g = x("x1"), x("x2"), x("g")
        self.free = np.array([f.even and not f.mates for f in fr])
        near = [f.near + [m[:2] for m in f.mates] for f in fr]
        self.slots = []
        for n in range(max(len(q) for q in near)):
            mask = np.array([len(q) > n for q in near])
            O = [q[n][0] if len(q) > n else f for q, f in zip(near, fr)]
            self.slots.append((mask, self._side(O), [q[n][1] if len(q) > n else None for q in near]))

    @staticmethod
    def _side(fr):
        """Kesitlerin removes() / coords() icin gereken dizileri."""
        A = [np.array([tuple(getattr(f, n)) for f in fr]) for n in ("p", "d1", "d2", "a", "b", "t")]
        c = np.sum(A[1] * A[2], 1)
        q = np.array([f.g / max(1.0 + f.a.dot(f.b), 1e-3) for f in fr])
        return A + [c, np.maximum(1.0 - c * c, 1e-9), (A[3] + A[4]) * q[:, None], np.array([f.k for f in fr]),
                    np.array([f.s for f in fr])]

    @staticmethod
    def _coords(S, Q):
        X = Q - S[0][:, None]
        u, v = np.einsum("nmk,nk->nm", X, S[1]), np.einsum("nmk,nk->nm", X, S[2])
        c, n = S[6][:, None], S[7][:, None]
        return (u - c * v) / n, (v - c * u) / n

    def rows(self, law, laws, m=16):
        """Her kesitin yayi (m+1, 3) ya da None (tamami kesildi). laws: zincir sirasi -> yasasi."""
        n = len(self.fr)
        r = np.full(n, law.R[0]) if law.constant else np.array([law(s) for s in self.s])
        c = self.p + self.me[8] * r[:, None]
        w = np.maximum(self.w, 1e-9)[:, None]
        size = (self.g * r)[:, None] / np.sin(w)
        others = []
        for mask, S, J in self.slots:
            R = np.array([0.0 if j is None else laws[j].R[0] if laws[j].constant else laws[j](x) for j, x in zip(J, S[10])])
            others.append((mask, S, R, S[0] + S[8] * R[:, None]))

        def at(T):
            return c[:, None] - (self.a[:, None] * (np.sin(w * (1 - T)) * size)[..., None]
                                 + self.b[:, None] * (np.sin(w * T) * size)[..., None])

        def ok(T):
            Q = at(T)
            x, y = self._coords(self.me, Q)
            good = (x <= self.x1[:, None] + 1e-6) & (y <= self.x2[:, None] + 1e-6)
            for mask, S, R, C in others:
                x, y = self._coords(S, Q)
                far = (S[9] * R)[:, None]
                X = Q - C[:, None]
                X = X - S[5][:, None] * np.einsum("nmk,nk->nm", X, S[5])[..., None]
                gone = (x <= far) & (y <= far) & (np.linalg.norm(X, axis=2) > R[:, None])
                good &= ~(gone & mask[:, None])
            return good

        T = np.tile(np.arange(m + 1) / m, (n, 1))
        good = ok(T)
        some = good.any(1)
        i0, i1 = good.argmax(1), m - good[:, ::-1].argmax(1)
        inside = np.stack([i0, i1], 1) / m
        out = np.stack([np.maximum(i0 - 1, 0), np.minimum(i1 + 1, m)], 1) / m
        if (inside != out)[some].any():
            for _i in range(16):
                h = (inside + out) / 2
                g = ok(h)
                inside, out = np.where(g, h, inside), np.where(g, out, h)
        Q = at(inside[:, :1] + (inside[:, 1:] - inside[:, :1]) * T)
        res = [Q[i] if some[i] else None for i in range(n)]
        for i in np.nonzero(self.free & (self.k * r > np.minimum(self.x1, self.x2) * (1 + 1e-9)))[0]:
            row = _held_arc(self.fr[i], r[i], m)
            if row is not None:
                res[i] = np.array([tuple(q) for q in row])
        return res


def contact(f, r, j):
    """Topun j. yuze (0: d1, 1: d2) degdigi yer: kenardan uzaklik ve sabit kenarda mi durdugu."""
    x = (f.x1, f.x2)
    if f.even and not f.mates and f.k * r > min(x) * (1 + 1e-9):
        row = _held_arc(f, r, 1)
        if row is not None:
            t = (row[j] - f.p).dot((f.d1, f.d2)[j])
            return t, t > x[j] - 1e-9
    return f.k * r, False


def radius_at(f, j, t):
    """contact()'in tersi: degme yeri t olan yaricap. Yuz bitmisse None (orada yaricap yerden okunmaz)."""
    x = (f.x1, f.x2)
    if not f.even or f.mates or f.k < 1e-9 or t <= min(x):
        return t / max(f.k, 1e-9)
    if t >= x[j]:
        return None
    lo, hi = min(x) / f.k, 2.0 * t / f.k + 1.0
    while contact(f, hi, j)[0] < t and hi < 1e6:
        hi *= 2.0
    for _i in range(50):
        r = (lo + hi) / 2
        lo, hi = (r, hi) if contact(f, r, j)[0] < t else (lo, r)
    return (lo + hi) / 2


def _held_arc(f, r, m):
    """_steps'teki kural tek kesitte: once biten yuzun kenari sabit, oteki yuze teget (o da biterse iki kenar sabit)."""
    j = 0 if f.x1 <= f.x2 else 1
    d, x, n = (f.d1, f.d2), (f.x1, f.x2), (f.a * f.g, f.b * f.g)
    v = f.p + d[j] * x[j]
    h = (v - f.p).dot(n[1 - j])
    if not 0.0 < h < 2.0 * r:
        return None
    t = (v - f.p).dot(d[1 - j]) + math.sqrt(2.0 * r * h - h * h)
    T = [v, f.p + d[1 - j] * t]
    c = T[1] + n[1 - j] * r
    if t > x[1 - j]:
        T[1] = f.p + d[1 - j] * x[1 - j]
        e = T[1] - T[0]
        if e.Length >= 2.0 * r:
            return None
        u = (T[0] - f.p) - e * ((T[0] - f.p).dot(e) / e.dot(e))
        c = (T[0] + T[1]) * 0.5 + u.normalize() * math.sqrt(r * r - e.dot(e) / 4)
    if j:
        T.reverse()
    a, b = T[0] - c, T[1] - c
    w = a.getAngle(b)
    if math.sin(w) < 1e-9:
        return None
    return [c + (a * math.sin(w * (1 - i / m)) + b * math.sin(w * i / m)) * (1.0 / math.sin(w)) for i in range(m + 1)]


def arc(f, r, m=16, mate_r=None):
    """Kesitteki fillet yayi, m+1 nokta: yuzlerin bittigi yerde ve karsi kenarin yayiyla kesistigi yerde kesilir.
    mate_r: oteki zincirin sirasi, yeri -> yaricapi. Yayin
    tamami kesildiyse None."""
    if f.w < 1e-6:
        return [f.p] * (m + 1)
    if f.even and not f.mates and f.k * r > min(f.x1, f.x2) * (1 + 1e-9):
        row = _held_arc(f, r, m)
        if row is not None:
            return row
    c, g, w = f.center(r), f.g, f.w

    def at(t):
        return c - (f.a * math.sin(w * (1 - t)) + f.b * math.sin(w * t)) * (g * r / math.sin(w))

    def ok(t):
        q = at(t)
        x, y = f.coords(q)
        if x > f.x1 + 1e-6 or y > f.x2 + 1e-6:
            return False
        return mate_r is None or not any(o.removes(q, mate_r(j, o.s)) for o, j in f.near + [x[:2] for x in f.mates])

    def edge(good, bad):
        for _i in range(18):
            h = (good + bad) / 2
            good, bad = (h, bad) if ok(h) else (good, h)
        return good

    T = [k / m for k in range(m + 1)]
    good = [k for k in range(m + 1) if ok(T[k])]
    if not good:
        return None
    lo = edge(T[good[0]], T[good[0] - 1]) if good[0] > 0 else 0.0
    hi = edge(T[good[-1]], T[good[-1] + 1]) if good[-1] < m else 1.0
    return [at(lo + (hi - lo) * t) for t in T]


def expand(shape, subs):
    """Secim -> kenar adlari: yuz secildiyse kenarlari; dikis ve teget kenarlar atilir, sira korunur."""
    out = []
    for s in subs:
        if s.startswith("Face"):
            E = shape.getElement(s).Edges
            names = ["Edge%d" % (i + 1) for i, e in enumerate(shape.Edges) if any(e.isSame(x) for x in E)]
        else:
            names = [s] if s.startswith("Edge") else []
        for n in names:
            if n not in out and _sharp(shape, shape.getElement(n)):
                out.append(n)
    return out


def make(body, base, subs, radius=2.0):
    """Body'de yeni Magic Fillet: nesne ya da hata metni. subs bos: kenarlar panelde secilecek."""
    empty = not subs
    tip = body.Tip
    if tip is not None and tip is not base and hasattr(tip, "Shape") and not tip.Shape.isNull():
        subs = moved_edges(base.Shape, tip.Shape, expand(base.Shape, subs))    # eski bir adimda secilmis
        base = tip
    subs = expand(base.Shape, subs)
    if not subs and not empty:
        return QT_TRANSLATE_NOOP("PimpMyFreeCAD", "Magic Fillet: select at least one edge")
    obj = body.newObject("PartDesign::FeatureAddSubPython", "MagicFillet")
    MagicFillet(obj)
    set_edges(obj, base, subs)
    obj.Radius = radius
    if App.GuiUp:
        ViewProviderMagicFillet(obj.ViewObject)
        obj.ViewObject.Deviation = 0.05
        obj.ViewObject.AngularDeflection = 5.0
    return obj


def needs_relink(o):
    return PROPS in getattr(o, "PropertiesList", []) and not isinstance(getattr(o, "Proxy", None), MagicFillet)


def relink(o):
    o.Proxy = MagicFillet.__new__(MagicFillet)
    if App.GuiUp and not isinstance(getattr(o.ViewObject, "Proxy", None), ViewProviderMagicFillet):
        o.ViewObject.Proxy = ViewProviderMagicFillet.__new__(ViewProviderMagicFillet)
    o.touch()
