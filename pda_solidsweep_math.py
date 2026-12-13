# -*- coding: utf-8 -*-
# Pimp My FreeCAD - Analytic Solid Sweep, math core. Copyright (c) 2026 Sedat Kuran - MIT License
"""Analitik kati supurme (solid sweep) cekirdegi: SADECE numpy, FreeCAD gerekmez.

Temel denklem
-------------
Govde B, sinirinda p noktasi ve dis normali n(p). Hareket  x(p,u) = r(u) + Q(u) p .
Govde cercevesinde iki vektor yeterlidir:

    t(u) = Q(u)^T r'(u)          yol hizi
    w(u) = Q(u)^T omega(u)       aci hizi    (omega: Q'(u) Q(u)^T 'nin vektoru)

Degme (grazing) kosulu, yani zarfin karakteristik denklemi:

    g(p,u) = n(p) . [ t(u) + w(u) x p ] = 0

Zarf  E = { r(u) + Q(u) p : p in Gamma(u) },  Gamma(u) = { p in dB : g(p,u) = 0 } .

Cokyuzlu govdede g her yuzde AFFINE olur:  g_f(p) = n_f.t + p.(n_f x w) .
Dolayisiyla
  * bir yuzde sifir kumesi bir DOGRU parcasidir (kesin, iterasyonsuz),
  * bir kenar, iki komsu yuzun g degerleri ters isaretliyken siluete girer
    (normal konisi kosulu; esitlik degil ESITSIZLIK),
  * bir kose, komsu yuzlerin g degerleri 0'i sariyorsa siluete girer.

Bu modul siluet parcalarini uclarindan birbirine baglayip KAPALI HALKALAR uretir;
ardisik halkalar dogrudan quad cage satirlaridir.

Kirpma
------
g=0 sinirin bir UST kumesini verir: bazi noktalar supurulen katinin icinde kalir.
Kesin kriter   Phi(x) = min_u f( Q(u)^T (x - r(u)) ) ,  f = govdenin isaretli uzaklik
fonksiyonu;  Phi < 0  olan nokta icerdedir. Burada f her ilkel icin ANALITIK, grid yok.

Kaynak: bu modulun turetilisi ve dogrulama sonuclari docs/ANALYTIC_SWEEP.md icinde.
"""
import numpy as np

__all__ = ["rmf_frames", "Motion", "Body", "box_body", "prism_body", "cylinder_body",
           "transform_body", "build_tracks",
           "silhouette_loops", "resample_loop", "trim_mask", "build_cage", "cage_to_mesh"]

EPS = 1e-12


# =====================================================================  yol ve cerceve
def rmf_frames(pts, up0=None):
    """Donmeyi en aza indiren cerceve (RMF, cift yansima - Wang 2008).

    pts : (n,3) yol noktalari.  Doner: T,(n,3) birim teget;  M1,M2 (n,3) birim normaller.
    Frenet'ten farki: egrilik sifir olan duz kisimda tanimsiz kalmaz ve bukulme
    noktasinda ters donmez."""
    pts = np.asarray(pts, float)
    n = len(pts)
    T = np.zeros_like(pts)
    T[1:-1] = pts[2:] - pts[:-2]
    T[0] = pts[1] - pts[0]
    T[-1] = pts[-1] - pts[-2]
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), EPS)
    if up0 is None:
        up0 = np.array([0.0, 0.0, 1.0])
        if np.linalg.norm(np.cross(T[0], up0)) < 1e-3:
            up0 = np.array([1.0, 0.0, 0.0])
    m2 = up0 - T[0] * (T[0] @ up0)
    m2 /= np.linalg.norm(m2)
    M1 = np.zeros_like(pts)
    M2 = np.zeros_like(pts)
    M2[0] = m2
    M1[0] = np.cross(m2, T[0])
    r = M1[0].copy()
    for i in range(n - 1):
        v1 = pts[i + 1] - pts[i]
        c1 = v1 @ v1
        if c1 > 1e-24:
            rL = r - (2.0 / c1) * (v1 @ r) * v1
            tL = T[i] - (2.0 / c1) * (v1 @ T[i]) * v1
            v2 = T[i + 1] - tL
            c2 = v2 @ v2
            r = rL - (2.0 / c2) * (v2 @ rL) * v2 if c2 > 1e-24 else rL
        r = r - T[i + 1] * (T[i + 1] @ r)
        r /= max(np.linalg.norm(r), EPS)
        M1[i + 1] = r
        M2[i + 1] = np.cross(T[i + 1], r)
    return T, M1, M2


class Motion:
    """Yol + cerceve + burulma -> her poz icin R, Q ve govde cercevesinde t, w.

    pts    : (n,3) yol noktalari (acik ya da kapali)
    twist  : yol boyunca toplam burulma, DERECE
    mode   : "follow" (RMF, govde x = teget)  ya da  "zup" (sabit dunya ekseni)
    """

    def __init__(self, pts, twist=0.0, mode="follow", up0=None, end_pad=2):
        """end_pad: yolun iki ucuna eklenen SANAL poz sayisi (ikinci derece disdegerleme).

        Uclarda turev tek yanli alinirsa alet sanki orada henuz hareket etmiyormus gibi
        cikar. Sabit egrilikli bir yayda olculdu (gercek |w| = kappa):

            sanal poz 0 -> poz0 %50, poz1 %75 ; 1 -> %75, %100 ; 2 -> %100, %100

        Yani iki sanal poz uclari da tam dogru yapiyor. Noktayi AYNALAMAK (2R0 - R1)
        ise ucteki uc noktayi dogrusal yapar, egriligi sifirlar ve isi BOZAR (%25)."""
        pts = np.asarray(pts, float)
        k = int(end_pad) if len(pts) >= 3 else 0
        self.end_pad = k
        if k:
            pre, post = [], []
            for j in range(1, k + 1):
                d0 = pts[0] - pts[1]; c0 = d0 - (pts[1] - pts[2])
                d1 = pts[-1] - pts[-2]; c1 = d1 - (pts[-2] - pts[-3])
                pre.insert(0, pts[0] + j * d0 + 0.5 * j * (j + 1) * c0)
                post.append(pts[-1] + j * d1 + 0.5 * j * (j + 1) * c1)
            pts = np.vstack(pre + [pts] + post)
        self.pts = pts
        self.n = len(self.pts)
        self.mode = mode
        seg = np.linalg.norm(np.diff(self.pts, axis=0), axis=1)
        self.s = np.concatenate([[0.0], np.cumsum(seg)])          # yay uzunlugu
        self.length = float(self.s[-1])
        self.R = self.pts
        if mode == "zup":
            self.Q = np.tile(np.eye(3), (self.n, 1, 1))
        else:
            T, M1, M2 = rmf_frames(self.pts, up0)
            # burulma GERCEK yol boyunca dagitilir; sanal pozlar hesaba katilirsa
            # yolun basinda tau 0 yerine ~4 derece, sonunda 90 yerine ~86 cikiyor
            s0 = self.s[k] if k else 0.0
            sL = (self.s[-1 - k] if k else self.s[-1]) - s0
            tau = np.radians(twist) * ((self.s - s0) / max(sL, EPS))
            ct, st = np.cos(tau)[:, None], np.sin(tau)[:, None]
            self.Q = np.stack([T, ct * M1 + st * M2, -st * M1 + ct * M2], axis=2)
        self.t, self.w = self._motion_vectors()
        if k:                                      # sanal pozlari at
            for a in ("pts", "R", "Q", "t", "w", "s"):
                setattr(self, a, getattr(self, a)[k:-k])
            self.n = len(self.pts)
            self.s = self.s - self.s[0]
            self.length = float(self.s[-1])

    def _motion_vectors(self):
        """t = Q^T r' ,  w = Q^T omega  (omega: Q' Q^T 'nin vektoru). s'ye gore turev."""
        s = self.s
        dR = np.gradient(self.R, s, axis=0)
        dQ = np.gradient(self.Q, s, axis=0)
        OM = np.einsum('kij,klj->kil', dQ, self.Q)                # Omega = Q' Q^T (antisimetrik)
        om = np.stack([OM[:, 2, 1], OM[:, 0, 2], OM[:, 1, 0]], axis=1)
        t = np.einsum('kji,kj->ki', self.Q, dR)                   # Q^T r'
        w = np.einsum('kji,kj->ki', self.Q, om)                   # Q^T omega
        return t, w

    def to_world(self, i, P):
        """Govde koordinatlarindaki P (m,3) -> dunya."""
        P = np.atleast_2d(np.asarray(P, float))
        return self.R[i] + P @ self.Q[i].T

    def to_body(self, i, X):
        X = np.atleast_2d(np.asarray(X, float))
        return (X - self.R[i]) @ self.Q[i]


# =====================================================================  govdeler
class Body(object):
    """Cokyuzlu govde + ANALITIK isaretli uzaklik.

    V     : (nv,3) kose
    faces : her biri kose indislerinden olusan, disaridan bakinca CCW, duzlemsel poligon
    sdf   : (m,3) -> (m,) isaretli uzaklik, govde cercevesinde
    """

    def __init__(self, V, faces, sdf, name="body"):
        self.V = np.asarray(V, float)
        self.faces = [np.asarray(f, int) for f in faces]
        self.sdf = sdf
        self.name = name
        self.N = np.array([self._face_normal(f) for f in self.faces])
        self.rho = float(np.linalg.norm(self.V, axis=1).max())    # cevrel yaricap
        self.edges = self._edge_map()

    def _face_normal(self, f):
        P = self.V[f]
        c = P.mean(0)
        nrm = np.zeros(3)
        for i in range(len(P)):                                   # Newell
            a, b = P[i] - c, P[(i + 1) % len(P)] - c
            nrm += np.cross(a, b)
        return nrm / max(np.linalg.norm(nrm), EPS)

    def _edge_map(self):
        """(i,j) -> komsu yuz indisleri. Kapali manifoldda her kenarda tam 2 yuz."""
        d = {}
        for fi, f in enumerate(self.faces):
            for k in range(len(f)):
                a, b = int(f[k]), int(f[(k + 1) % len(f)])
                d.setdefault((min(a, b), max(a, b)), []).append(fi)
        return d

    def triangles(self):
        """Onizleme icin ucgenleme (basit poligonlarda kulak kirpma)."""
        tris = []
        for f in self.faces:
            tris.extend(_earclip(self.V[f], f))
        return np.array(tris, int) if tris else np.zeros((0, 3), int)


def box_body(hx, hy, hz):
    """Dikdortgen kutu, yari boyutlar (hx,hy,hz); merkezi orijinde."""
    s = np.array([[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
                  [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]], float)
    V = s * np.array([hx, hy, hz])
    faces = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4],
             [2, 3, 7, 6], [1, 2, 6, 5], [0, 4, 7, 3]]
    h = np.array([hx, hy, hz], float)

    def sdf(P):
        q = np.abs(np.atleast_2d(P)) - h
        return (np.linalg.norm(np.maximum(q, 0.0), axis=1)
                + np.minimum(q.max(axis=1), 0.0))
    return Body(V, faces, sdf, "box")


def prism_body(profile, half_thick, axis=0):
    """Profil poligonu (kapali olmayan (k,2) dizi, CCW) 'axis' yonunde +-half_thick kadar
    uzatilir. Ters-T, hac, I gibi ICBUKEY profiller desteklenir."""
    pr = np.asarray(profile, float)
    if len(pr) > 2 and np.allclose(pr[0], pr[-1]):
        pr = pr[:-1]
    if _signed_area(pr) < 0:
        pr = pr[::-1]
    k = len(pr)
    a1, a2 = (axis + 1) % 3, (axis + 2) % 3
    V = np.zeros((2 * k, 3))
    for i, (p, q) in enumerate(pr):
        for s, sg in ((0, -1.0), (1, 1.0)):
            V[s * k + i, axis] = sg * half_thick
            V[s * k + i, a1] = p
            V[s * k + i, a2] = q
    faces = [list(range(k))[::-1], list(range(k, 2 * k))]          # iki kapak
    for i in range(k):                                             # yan yuzler
        j = (i + 1) % k
        faces.append([i, j, k + j, k + i])
    ht = float(half_thick)

    def sdf(P):
        P = np.atleast_2d(P)
        d2 = _poly_sdf2(P[:, [a1, a2]], pr)
        dz = np.abs(P[:, axis]) - ht
        return (np.hypot(np.maximum(d2, 0.0), np.maximum(dz, 0.0))
                + np.minimum(np.maximum(d2, dz), 0.0))
    b = Body(V, faces, sdf, "prism")
    b.profile = pr
    b.axis = axis
    return b


def cylinder_body(radius, height, nseg=48, axis=2):
    """Silindir (kola kutusu): ekseni 'axis', yuksekligi height, merkezi orijinde.
    Onizleme ve siluet icin nseg kenarli prizmaya cevrilir; SDF ise TAM silindir
    (kirpma boylece tessellasyon hatasindan etkilenmez)."""
    th = np.linspace(0, 2 * np.pi, nseg, endpoint=False)
    pr = np.column_stack([radius * np.cos(th), radius * np.sin(th)])
    b = prism_body(pr, height / 2.0, axis=axis)
    r, hh = float(radius), float(height) / 2.0
    a1, a2 = (axis + 1) % 3, (axis + 2) % 3

    def sdf(P):
        P = np.atleast_2d(P)
        dr = np.hypot(P[:, a1], P[:, a2]) - r
        dz = np.abs(P[:, axis]) - hh
        return (np.hypot(np.maximum(dr, 0.0), np.maximum(dz, 0.0))
                + np.minimum(np.maximum(dr, dz), 0.0))
    b.sdf = sdf
    b.name = "cylinder"
    b.rho = float(np.hypot(r, hh))
    return b


# =====================================================================  siluet
def silhouette_loops(body, t, w, tol=1e-9):
    """g(p) = n.(t + w x p) = 0 karakteristigi -> govde cercevesinde KAPALI halkalar.

    Yuz parcalari (g=0 dogrusu) ile kenar parcalari (iki yuzun g'si ters isaretli)
    uc uca eklenir. Doner: liste of (m,3) dizi; her biri kapali bir halka."""
    V, N = body.V, body.N
    c = N @ t                                   # n.t          (nf,)
    A = np.cross(N, w)                          # n x w        (nf,3)
    G = c[:, None] + A @ V.T                    # g_f(v)       (nf,nv)
    scale = max(np.abs(G).max(), EPS)
    lim = tol * scale
    pieces = []

    # --- yuzler: g=0 dogrusunun poligon icindeki parcalari
    for fi, f in enumerate(body.faces):
        g = G[fi, f]
        if g.min() > lim or g.max() < -lim:
            continue
        if np.abs(g).max() <= lim:
            continue            # dejenere yuz (hiz yuzeye tamamen paralel): kenarlar halleder
        P = V[f]
        hits = []
        for k in range(len(f)):
            g0, g1 = g[k], g[(k + 1) % len(f)]
            if (g0 > lim and g1 < -lim) or (g0 < -lim and g1 > lim):
                a = g0 / (g0 - g1)
                hits.append(P[k] + a * (P[(k + 1) % len(f)] - P[k]))
            elif abs(g0) <= lim:
                hits.append(P[k])
        if len(hits) < 2:
            continue
        H = np.array(hits)
        d = np.cross(N[fi], A[fi])              # g=0 dogrusunun yuz duzlemindeki yonu
        nd = np.linalg.norm(d)
        if nd <= 1e-9 * max(np.linalg.norm(A[fi]), EPS):
            continue                            # dejenere: dogru tanimsiz
        d /= nd
        order = np.argsort(H @ d)
        H = _dedup(H[order])
        for k in range(0, len(H) - 1, 2):       # cift-tek kurali (icbukey yuzler icin)
            if np.linalg.norm(H[k + 1] - H[k]) > 1e-9:
                pieces.append((H[k], H[k + 1]))

    # --- kenarlar: g_f1 ve g_f2 ters isaretli oldugu araliklar
    for (i, j), fs in body.edges.items():
        if len(fs) != 2:
            continue
        f1, f2 = fs
        a0, a1 = G[f1, i], G[f1, j]
        b0, b1 = G[f2, i], G[f2, j]
        lo, hi = 0.0, 1.0
        for (p0, p1) in ((a0, a1), (b0, b1)):   # her yuzun isaret araligi
            pass
        # s in [0,1] boyunca  ga(s) = a0+(a1-a0)s , gb(s) = b0+(b1-b0)s
        # istenen: ga*gb <= 0  ->  isaret degisim noktalarini bulup aralik sec
        cuts = [0.0, 1.0]
        for (p0, p1) in ((a0, a1), (b0, b1)):
            if (p0 > 0) != (p1 > 0) and abs(p1 - p0) > EPS:
                cuts.append(p0 / (p0 - p1))
        cuts = sorted(set(min(max(x, 0.0), 1.0) for x in cuts))
        for k in range(len(cuts) - 1):
            lo, hi = cuts[k], cuts[k + 1]
            if hi - lo < 1e-12:
                continue
            m = 0.5 * (lo + hi)
            ga = a0 + (a1 - a0) * m
            gb = b0 + (b1 - b0) * m
            if ga * gb <= 0.0:
                Pa = V[i] + lo * (V[j] - V[i])
                Pb = V[i] + hi * (V[j] - V[i])
                if np.linalg.norm(Pb - Pa) > 1e-9:
                    pieces.append((Pa, Pb))
    return _link_pieces(pieces)


def _link_pieces(pieces, q=1e-7, with_labels=False):
    """Parcalari uclarindan baglayip halkalara cevir.

    Uclar tam ayni sayi olmayabilir (CAD cekirdeginden gelen ~1e-9 gurultu, ayri
    parcalarda hesaplanan ayni nokta), bu yuzden hucre aramasi KOMSU 26 hucreyi de
    tarar. Sadece tam hucre eslemesi yapilirsa, 1e-9 farkli iki uc hucre sinirina
    denk geldiginde baglanamaz; halka acik kalir ve kapatmak icin atilan kiris
    zarfta uzun bir sicrama (nokta firlamasi) olarak gorunur."""
    if not pieces:
        return []
    cell = lambda p: (int(np.floor(p[0] / q)), int(np.floor(p[1] / q)), int(np.floor(p[2] / q)))
    inc = {}
    for idx, pc in enumerate(pieces):
        inc.setdefault(cell(pc[0]), []).append((idx, 0))
        inc.setdefault(cell(pc[1]), []).append((idx, 1))
    NB = [(i, j, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)]
    tol2 = (2.0 * q) ** 2

    def find(pt, used):
        c = cell(pt)
        best = None
        for off in NB:
            for (idx, end) in inc.get((c[0] + off[0], c[1] + off[1], c[2] + off[2]), ()):
                if used[idx]:
                    continue
                d2 = float(np.dot(pieces[idx][end] - pt, pieces[idx][end] - pt))
                if d2 <= tol2 and (best is None or d2 < best[0]):
                    best = (d2, idx, end)
        return None if best is None else (best[1], best[2])

    used = [False] * len(pieces)
    loops = []
    lab = lambda i: (pieces[i][2] if len(pieces[i]) > 2 else None)
    for start in range(len(pieces)):
        if used[start]:
            continue
        used[start] = True
        pts = [pieces[start][0], pieces[start][1]]
        labs = [lab(start)]
        for _ in range(2):
            while True:
                nxt = find(pts[-1], used)
                if nxt is None:
                    break
                idx, end = nxt
                used[idx] = True
                pts.append(pieces[idx][1 - end])
                labs.append(lab(idx))
            pts = pts[::-1]; labs = labs[::-1]
        P, L = _dedup_lab(np.array(pts), labs)
        if len(P) >= 3:
            loops.append((P, L) if with_labels else P)
    return loops


def loop_is_closed(P, tol):
    """Halka kendiliginden kapaniyor mu (zorla kiris atmadan)?"""
    return float(np.linalg.norm(P[0] - P[-1])) <= tol


def order_loop(P, axis):
    """Halkayi SABIT bir referansa gore sirala: 'axis' etrafinda CCW, baslangic noktasi
    +u1 yari duzleminin EN DISTAKI kesisimi. Ardisik pozlarda sutunlar boylece kaymaz."""
    P = np.asarray(P, float)
    a = np.asarray(axis, float)
    a = a / max(np.linalg.norm(a), EPS)
    ref = np.array([0.0, 0.0, 1.0])
    if abs(a @ ref) > 0.9:
        ref = np.array([1.0, 0.0, 0.0])
    u1 = ref - a * (a @ ref)
    u1 /= max(np.linalg.norm(u1), EPS)
    u2 = np.cross(a, u1)
    c = P.mean(0)
    y = (P - c) @ u1
    z = (P - c) @ u2
    if 0.5 * float(np.dot(y, np.roll(z, -1)) - np.dot(z, np.roll(y, -1))) < 0:
        P, y, z = P[::-1], y[::-1], z[::-1]
    n = len(P)
    start, best = None, -np.inf
    for i in range(n):
        j = (i + 1) % n
        if z[i] < 0.0 <= z[j]:
            t = z[i] / (z[i] - z[j]) if abs(z[j] - z[i]) > EPS else 0.0
            yc = y[i] + t * (y[j] - y[i])
            if yc > 0.0 and yc > best:
                start, best = (i, t), yc
    if start is None:
        return P
    i, t = start
    p0 = P[i] + t * (P[(i + 1) % n] - P[i])
    return np.vstack([p0, np.roll(P, -(i + 1), axis=0)])


def resample_loop(P, ncol, closed=True):
    """Halkayi yay uzunluguna gore ncol noktaya esit araliklarla orneklendir."""
    P = np.asarray(P, float)
    Q = np.vstack([P, P[:1]]) if closed else P
    d = np.linalg.norm(np.diff(Q, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(d)])
    if s[-1] < EPS:
        return np.repeat(P[:1], ncol, axis=0)
    tgt = np.linspace(0.0, s[-1], ncol, endpoint=False)
    out = np.empty((ncol, 3))
    for k in range(3):
        out[:, k] = np.interp(tgt, s, Q[:, k])
    return out


# =====================================================================  kirpma
def resample_phase(P, ncol, prev=None, nphase=6):
    """Kapali halkayi ncol noktaya ornekler. prev verilirse ornekleme FAZI (ve yonu)
    onceki satira toplam uzakligi en kucuk yapacak sekilde SUREKLI secilir - tam
    sutunluk kaydirmanin aksine, sutunlarin yay boyunca kaymasini da giderir."""
    P = np.asarray(P, float)
    Q = np.vstack([P, P[:1]])
    d = np.linalg.norm(np.diff(Q, axis=0), axis=1)
    sarc = np.concatenate([[0.0], np.cumsum(d)])
    L = sarc[-1]
    if L < EPS:
        return np.repeat(P[:1], ncol, axis=0)
    base = np.linspace(0.0, L, ncol, endpoint=False)

    def at(phase, rev):
        t = np.mod((L - base - phase) if rev else (base + phase), L)
        return np.column_stack([np.interp(t, sarc, Q[:, q]) for q in range(3)])
    if prev is None or len(prev) != ncol:
        return at(0.0, False)
    bestv, bestr = np.inf, None
    for rev in (False, True):
        for ph in np.linspace(0.0, L, nphase * ncol, endpoint=False):
            R = at(ph, rev)
            v = float(np.linalg.norm(R - prev, axis=1).sum())
            if v < bestv:
                bestv, bestr = v, R
    return bestr


def trim_mask(X, motion, body, skip=None, tol=1e-6):
    """X (m,3) dunya noktalari icin  Phi(x) = min_u f(Q^T(x-r))  < -tol  olanlari isaretle.
    Yerel poz penceresi + ucuz kure reddi ile O(m * W).  True = ICERDE, atilmali."""
    X = np.atleast_2d(np.asarray(X, float))
    R, Q, rho = motion.R, motion.Q, body.rho
    best = np.full(len(X), np.inf)
    r2 = rho * rho
    for i in range(0, motion.n, 1 if skip is None else skip):
        d = X - R[i]
        near = (d * d).sum(1) <= r2
        if not near.any():
            continue
        p = d[near] @ Q[i]
        f = body.sdf(p)
        cur = best[near]
        best[near] = np.minimum(cur, f)
    return best < -tol


# =====================================================================  cage / mesh
def build_tracks(motion, body, ncol=48, rows=None, trim=False):
    """Her poz icin siluet halkalarini cikar, kirp ve ardisik pozlar arasinda eslestir.

    Icbukey govdelerde (ters-T, hac) bir pozda birden fazla halka olabilir ve sayisi
    yol boyunca degisebilir. Halkalar agirlik merkezlerine gore eslestirilir; sayi
    degisince o noktada iz (track) kesilir ve yenisi baslar.

    trim=False (onizleme icin varsayilan): kirpma yapilmaz. Kirpilacak noktalar zaten
    supurulen katinin ICINDE kalir, dolayisiyla disaridan gorunmezler; buna karsilik
    kirpma halkayi acik birakip sahte bir kiris uretir ve onizleme yuzeyi taraklanir.
    Su sizdirmaz kati uretiminde trim=True gerekir (o zaman acik uclarin komsu
    yuzeylerle dikilmesi de gerekir - bkz. docs/ANALYTIC_SWEEP.md, acik maddeler).

    Doner: liste of dict(rows=(nr,ncol,3), index=[...]) + istatistik dict'i."""
    idx = list(range(motion.n)) if rows is None else list(rows)
    tracks = []            # acik izler: {"rows": [...], "index": [...], "c": centroid}
    done = []
    ntrim = ntot = 0
    nloops = []
    miss = 0
    minper = 1e-3 * body.rho
    for i in idx:
        loops = [L for L in silhouette_loops(body, motion.t[i], motion.w[i])
                 if np.linalg.norm(np.diff(np.vstack([L, L[:1]]), axis=0), axis=1).sum() > minper]
        cur = []
        prevrow = (tracks[0]["rows"][-1] if (len(tracks) == 1 and tracks[0]["rows"]) else None)
        for L in loops:
            L = order_loop(L, motion.t[i])          # sabit dikis referansi
            W = motion.to_world(i, L)
            if trim:
                bad = trim_mask(W, motion, body)
                ntrim += int(bad.sum())
                ntot += len(W)
                if bad.any():
                    W = W[~bad]
            if len(W) >= 4:
                cur.append(resample_phase(W, ncol, prevrow if len(loops) == 1 else None))
        nloops.append(len(cur))
        if not cur:
            done.extend(tracks)
            tracks = []
            continue
        cents = [r.mean(0) for r in cur]
        if len(tracks) == len(cur):                       # birebir esle
            taken, order = set(), []
            for tr in tracks:
                d = [(np.linalg.norm(c - tr["c"]), k) for k, c in enumerate(cents) if k not in taken]
                k = min(d)[1]
                taken.add(k)
                order.append(k)
            miss = 0
            for tr, k in zip(tracks, order):
                row = cur[k] if len(cur) == 1 else _align_seam(cur[k], tr["rows"][-1])
                tr["rows"].append(row)
                tr["index"].append(i)
                tr["c"] = cents[k]
        elif tracks and miss < 2:
            miss += 1          # tek tuk dejenere poz: izi kirma, o pozu atla
            continue
        else:                                             # topoloji degisti: izleri yenile
            done.extend(tracks)
            tracks = [{"rows": [r], "index": [i], "c": c} for r, c in zip(cur, cents)]
    done.extend(tracks)
    out = [dict(rows=np.array(t["rows"]), index=t["index"]) for t in done if len(t["rows"]) >= 2]
    out.sort(key=lambda d: -len(d["index"]))
    stat = dict(trimmed=(ntrim / ntot if ntot else 0.0),
                loops_per_pose=(float(np.mean(nloops)) if nloops else 0.0),
                ntracks=len(out))
    return out, stat


def _align_seam(row, prev):
    """Dikis hizalama: onceki satirin ilk noktasina en yakin sutundan basla,
    gerekirse yonu cevir (cage'in burulmamasi icin)."""
    k = int(np.argmin(((row - prev[0]) ** 2).sum(1)))
    row = np.roll(row, -k, axis=0)
    fwd = np.linalg.norm(row - prev, axis=1).sum()
    rev = np.vstack([row[:1], row[:0:-1]])
    if np.linalg.norm(rev - prev, axis=1).sum() < fwd:
        row = rev
    return row


def build_cage(motion, body, ncol=48, rows=None, trim=False):
    """En uzun izi tek bir cage olarak dondurur (disbukey govdelerde tek iz olur).

    Doner: dict(rows=(nr,ncol,3), index=[...], skipped=[...], trimmed=..., ntracks=...)"""
    tracks, stat = build_tracks(motion, body, ncol=ncol, rows=rows, trim=trim)
    if not tracks:
        return dict(rows=np.zeros((0, ncol, 3)), index=[], skipped=[],
                    trimmed=stat["trimmed"], ntracks=0, stat=stat)
    best = tracks[0]
    used = set(best["index"])
    idx = list(range(motion.n)) if rows is None else list(rows)
    return dict(rows=best["rows"], index=best["index"],
                skipped=[i for i in idx if i not in used],
                trimmed=stat["trimmed"], ntracks=stat["ntracks"], stat=stat)


def cage_to_mesh(cage, motion=None, body=None, caps=True):
    """Cage satirlarindan hafif ucgen mesh (onizleme). Doner: (V, F).

    NOT: onizleme mesh'i su an su sizdirmaz (watertight) DEGILDIR - uclar govdenin
    kendi kabugu ile kapatilir. Kati uretimi bir sonraki adim."""
    rows = cage["rows"]
    if len(rows) < 2:
        return np.zeros((0, 3)), np.zeros((0, 3), int)
    nr, nc, _ = rows.shape
    V = rows.reshape(-1, 3)
    F = []
    for i in range(nr - 1):
        for j in range(nc):
            a = i * nc + j
            b = i * nc + (j + 1) % nc
            c = (i + 1) * nc + (j + 1) % nc
            d = (i + 1) * nc + j
            F.append([a, b, c])
            F.append([a, c, d])
    V = list(V)
    if caps and motion is not None and body is not None and cage["index"]:
        for i in (cage["index"][0], cage["index"][-1]):
            base = len(V)
            W = motion.to_world(i, body.V)
            V.extend(W)
            for tri in body.triangles():
                F.append([base + tri[0], base + tri[1], base + tri[2]])
    return np.array(V), np.array(F, int)


# =====================================================================  yardimcilar
def _dedup_lab(P, labs, tol=1e-9):
    """_dedup gibi, ama her segmentin etiketini de tasir (len(labs) == len(P)-1)."""
    out = [P[0]]; ol = []
    for k, p in enumerate(P[1:]):
        if np.linalg.norm(p - out[-1]) > tol:
            out.append(p); ol.append(labs[k] if k < len(labs) else None)
    return np.array(out), ol


def _dedup(P, tol=1e-9):
    out = [P[0]]
    for p in P[1:]:
        if np.linalg.norm(p - out[-1]) > tol:
            out.append(p)
    return np.array(out)


def _signed_area(pr):
    x, y = pr[:, 0], pr[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def _poly_sdf2(P, pr):
    """Basit (icbukey olabilir) poligonun 2B isaretli uzakligi; disarisi +."""
    P = np.atleast_2d(P)
    k = len(pr)
    d = np.full(len(P), np.inf)
    sign = np.ones(len(P))
    for i in range(k):
        a, b = pr[i], pr[(i + 1) % k]
        e = b - a
        v = P - a
        tt = np.clip((v @ e) / max(e @ e, EPS), 0.0, 1.0)
        pq = v - tt[:, None] * e
        d = np.minimum(d, (pq * pq).sum(1))
        c1 = P[:, 1] >= a[1]
        c2 = P[:, 1] < b[1]
        c3 = e[0] * v[:, 1] > e[1] * v[:, 0]
        allin = c1 & c2 & c3
        allout = (~c1) & (~c2) & (~c3)
        sign[allin | allout] *= -1.0
    return sign * np.sqrt(d)


def _earclip(P3, idx):
    """Basit duzlemsel poligonu ucgenle (kulak kirpma). P3: (k,3), idx: global indisler."""
    k = len(P3)
    if k < 3:
        return []
    if k == 3:
        return [[int(idx[0]), int(idx[1]), int(idx[2])]]
    c = P3.mean(0)
    nrm = np.zeros(3)
    for i in range(k):
        nrm += np.cross(P3[i] - c, P3[(i + 1) % k] - c)
    nrm /= max(np.linalg.norm(nrm), EPS)
    u = P3[1] - P3[0]
    u -= nrm * (nrm @ u)
    u /= max(np.linalg.norm(u), EPS)
    v = np.cross(nrm, u)
    Q = np.column_stack([(P3 - c) @ u, (P3 - c) @ v])
    if _signed_area(Q) < 0:
        Q = Q[::-1]
        idx = list(idx)[::-1]
    rem = list(range(k))
    tris = []
    guard = 0
    while len(rem) > 3 and guard < 4 * k:
        guard += 1
        done = False
        for m in range(len(rem)):
            i0, i1, i2 = rem[m - 1], rem[m], rem[(m + 1) % len(rem)]
            a, b, cc = Q[i0], Q[i1], Q[i2]
            cr = (b[0] - a[0]) * (cc[1] - a[1]) - (b[1] - a[1]) * (cc[0] - a[0])
            if cr <= 1e-14:
                continue
            bad = False
            for j in rem:
                if j in (i0, i1, i2):
                    continue
                if _in_tri(Q[j], a, b, cc):
                    bad = True
                    break
            if bad:
                continue
            tris.append([int(idx[i0]), int(idx[i1]), int(idx[i2])])
            rem.pop(m)
            done = True
            break
        if not done:
            break
    if len(rem) == 3:
        tris.append([int(idx[rem[0]]), int(idx[rem[1]]), int(idx[rem[2]])])
    return tris


def _in_tri(p, a, b, c):
    d = lambda u, v, w: (v[0] - u[0]) * (w[1] - u[1]) - (v[1] - u[1]) * (w[0] - u[0])
    s1, s2, s3 = d(a, b, p), d(b, c, p), d(c, a, p)
    return (s1 >= 0 and s2 >= 0 and s3 >= 0) or (s1 <= 0 and s2 <= 0 and s3 <= 0)


def transform_body(body, K, o):
    """Govdeyi sabit bir kati donusumle yeni bir cerceveye tasi:  p' = K p + o .
    SDF de birlikte tasinir, boylece kirpma dogru kalir."""
    K = np.asarray(K, float)
    o = np.asarray(o, float)
    base = body.sdf

    def sdf(P):
        P = np.atleast_2d(np.asarray(P, float))
        return base((P - o) @ K)                 # K ortonormal: K^{-1} = K^T
    nb = Body(body.V @ K.T + o, body.faces, sdf, body.name)
    if hasattr(body, "profile"):
        nb.profile = body.profile
        nb.axis = body.axis
    return nb


# =====================================================================  donel govde (analitik)
#
#  Eksen a, profil (r(s), z(s)), profil normali (n_r, n_a) olsun.  Yuzey noktasi ve normali
#
#       p(th,s) = z(s) a + r(s) u(th),      u(th) = cos(th) e1 + sin(th) e2
#       n(th,s) = n_r(s) u(th) + n_a(s) a
#
#  g = n . (t + w x p) acilirsa  u.(w x u) = 0  ve  a.(w x a) = 0  dustugu icin
#
#       g(th,s) = A(s) cos(th) + B(s) sin(th) + C(s)
#       A = n_r (t.e1) + (z n_r - r n_a)(q.e1),   q = w x a
#       B = n_r (t.e2) + (z n_r - r n_a)(q.e2)
#       C = n_a (t.a)
#
#  kalir. Kokler KAPALI FORMDA:  th = atan2(B,A) +- arccos(-C / sqrt(A^2+B^2)),
#  |C| <= sqrt(A^2+B^2) oldugunda. Iterasyon yok, tessellasyon yok.
#  (Dogrulandi: |g_dogrudan - (A cos + B sin + C)| < 2e-15 .)

class Revolve(object):
    """Donel govde: profil parcalarindan ('L' dogru, 'A' yay) olusur, 'axis' etrafinda doner.

    seg listesi:
        ("L", (r0,z0), (r1,z1))
        ("A", (r0,z0), (r1,z1), (rc,zc), ccw)     yay: p0 -> p1, merkez c
    Profil, govdenin DISINI solunda birakacak sekilde sirali olmali (normal disa bakar).
    """

    def __init__(self, segs, axis=2, ns=24, name="revolve", corner_tol=1e-4, min_loop=1e-4):
        self.segs = list(segs)
        self.corner_tol = float(corner_tol)      # kose sayilmasi icin en kucuk normal acisi (rad)
        self.min_loop = float(min_loop)          # rho'nun kati: bundan kisa halkalar atilir
        self.axis = int(axis)
        self.ns = int(ns)
        self.name = name
        self.e1 = np.zeros(3); self.e1[(axis + 1) % 3] = 1.0
        self.e2 = np.zeros(3); self.e2[(axis + 2) % 3] = 1.0
        self.a = np.cross(self.e1, self.e2)
        rz = np.array([p for s in self.segs for p in self._sample(s, 8)[:, :2]])
        self.rho = float(np.sqrt((rz[:, 0] ** 2 + rz[:, 1] ** 2).max()))
        self.K = np.eye(3)
        self.o = np.zeros(3)

    # ---- profil orneklemesi: (r, z, n_r, n_a), u in [0,1]
    def _sample(self, seg, n):
        return self._at(seg, np.linspace(0.0, 1.0, n))

    def _at(self, seg, u):
        u = np.atleast_1d(np.asarray(u, float))
        if seg[0] == "L":
            (r0, z0), (r1, z1) = seg[1], seg[2]
            r = r0 + u * (r1 - r0); z = z0 + u * (z1 - z0)
            d = np.array([r1 - r0, z1 - z0]); L = np.linalg.norm(d)
            nv = np.array([d[1], -d[0]]) / max(L, EPS)
            return np.column_stack([r, z, np.full(len(u), nv[0]), np.full(len(u), nv[1])])
        (r0, z0), (r1, z1), (rc, zc), ccw = seg[1], seg[2], seg[3], seg[4]
        R = float(np.hypot(r0 - rc, z0 - zc))
        a0 = np.arctan2(z0 - zc, r0 - rc); a1 = np.arctan2(z1 - zc, r1 - rc)
        if ccw and a1 <= a0:
            a1 += 2 * np.pi
        if (not ccw) and a1 >= a0:
            a1 -= 2 * np.pi
        th = a0 + u * (a1 - a0)
        r = rc + R * np.cos(th); z = zc + R * np.sin(th)
        sg = 1.0 if ccw else -1.0
        d = np.column_stack([-np.sin(th), np.cos(th)]) * sg
        return np.column_stack([r, z, d[:, 1], -d[:, 0]])

    def _ABC(self, P, t, w):
        """P: (m,4) = (r,z,n_r,n_a).  Doner A,B,C (m,) -- g = A cos(th) + B sin(th) + C."""
        q = np.cross(w, self.a)
        r, z, nr, na = P[:, 0], P[:, 1], P[:, 2], P[:, 3]
        k = z * nr - r * na
        A = nr * (t @ self.e1) + k * (q @ self.e1)
        B = nr * (t @ self.e2) + k * (q @ self.e2)
        C = na * (t @ self.a)
        return A, B, C

    def _pt(self, r, z, th):
        return z * self.a + r * (np.cos(th) * self.e1 + np.sin(th) * self.e2)

    def _turn_u(self, seg, ua, ub, t, w, it=40):
        """R(u)^2 - C(u)^2 = 0 donus noktasi (ua'da kok var, ub'de yok): ikiye bolme."""
        f = lambda u: (lambda A, B, C: A * A + B * B - C * C)(*self._ABC(self._at(seg, [u]), t, w))
        fa = f(ua)[0]
        for _ in range(it):
            um = 0.5 * (ua + ub)
            if (f(um)[0] >= 0) == (fa >= 0):
                ua = um
            else:
                ub = um
        return 0.5 * (ua + ub)

    def _roots(self, A, B, C):
        """A cos th + B sin th + C = 0 -> kapali formda kokler."""
        R = float(np.hypot(A, B))
        if R < 1e-12 or abs(C) > R:
            return []
        ph = np.arctan2(B, A); d = np.arccos(np.clip(-C / R, -1.0, 1.0))
        return [float(np.mod(ph + d, 2 * np.pi)), float(np.mod(ph - d, 2 * np.pi))]

    def silhouette(self, t, w, labels=False):
        """g = 0 karakteristigi -> kapali halkalar (govde koordinatlarinda).
        th her zaman KAPALI FORMDA; sadece profil yonunde ornekleme var.

        labels=True ise her halka (noktalar, etiketler) ciftidir; etiket, o segmenti
        UReTEN govde ozelligidir: ("S", profil_parcasi, dal) ya da ("C", kose).
        Etiketin degistigi yer bir KOSE NOKTASIdir ve ardisik pozlarda ayni ozellik
        cifti ile eslesir -> kose izi. Yamalarin siniri bu izlerdir."""
        pieces = []
        # ---------- profil parcalari
        for seg in self.segs:
            u = np.linspace(0.0, 1.0, self.ns)
            P = self._at(seg, u)
            A, B, C = self._ABC(P, t, w)
            R = np.hypot(A, B)
            ok = (R > 1e-12) & (np.abs(C) <= R)
            if not ok.any():
                continue
            ph = np.arctan2(B, A)
            dd = np.arccos(np.clip(np.where(ok, -C / np.maximum(R, EPS), 1.0), -1.0, 1.0))
            i = 0
            while i < len(u):                              # ardisik "kok var" bloklari
                if not ok[i]:
                    i += 1; continue
                j = i
                while j + 1 < len(u) and ok[j + 1]:
                    j += 1
                head = tail = None
                if i > 0:
                    us = self._turn_u(seg, u[i], u[i - 1], t, w)
                    Q = self._at(seg, [us]); a2, b2, _ = self._ABC(Q, t, w)
                    head = self._pt(Q[0, 0], Q[0, 1], float(np.arctan2(b2[0], a2[0])))
                if j < len(u) - 1:
                    us = self._turn_u(seg, u[j], u[j + 1], t, w)
                    Q = self._at(seg, [us]); a2, b2, _ = self._ABC(Q, t, w)
                    tail = self._pt(Q[0, 0], Q[0, 1], float(np.arctan2(b2[0], a2[0])))
                si = self.segs.index(seg)
                for sgn in (1.0, -1.0):
                    run = [] if head is None else [head]
                    for k in range(i, j + 1):
                        run.append(self._pt(P[k, 0], P[k, 1], ph[k] + sgn * dd[k]))
                    if tail is not None:
                        run.append(tail)
                    _emit(pieces, run, ("S", si, int(sgn)))
                i = j + 1
        # ---------- profil koseleri: cember + normal konisi, kokler kapali formda
        for i in range(len(self.segs) - 1):
            P1 = self._at(self.segs[i], [1.0]); P2 = self._at(self.segs[i + 1], [0.0])
            if np.hypot(*(P1[0, :2] - P2[0, :2])) > 1e-7:
                continue
            if _normal_angle(P1[0], P2[0]) < self.corner_tol:
                continue      # TEGET gecis (pahin iki ucu gibi): kose yok.
                # Mutlak esik kullanilamaz: profil koordinatlari CAD cekirdeginden ~1e-9
                # gurultuyle gelir, teget birlesim "kose" sanilip oraya sahte bir cember
                # konur ve zarfta minik kopuk halkalar / nokta firlamalari olusur.
            A1, B1, C1 = [float(v[0]) for v in self._ABC(P1, t, w)]
            A2, B2, C2 = [float(v[0]) for v in self._ABC(P2, t, w)]
            cuts = sorted(set(self._roots(A1, B1, C1) + self._roots(A2, B2, C2) + [0.0, 2 * np.pi]))
            r0, z0 = float(P1[0, 0]), float(P1[0, 1])
            if r0 < 1e-9:
                continue
            for k in range(len(cuts) - 1):
                lo, hi = cuts[k], cuts[k + 1]
                if hi - lo < 1e-12:
                    continue
                m = 0.5 * (lo + hi)
                g1 = A1 * np.cos(m) + B1 * np.sin(m) + C1
                g2 = A2 * np.cos(m) + B2 * np.sin(m) + C2
                if g1 * g2 <= 0.0:
                    nth = max(2, int(np.ceil((hi - lo) / (2 * np.pi) * 4 * self.ns)))
                    th = np.linspace(lo, hi, nth)
                    _emit(pieces, [self._pt(r0, z0, x) for x in th], ("C", i))
        loops = _link_pieces(pieces, q=1e-6 * max(self.rho, 1.0), with_labels=labels)
        lim = self.min_loop * max(self.rho, 1.0)
        out = []
        for it in loops:
            P = it[0] if labels else it
            if np.linalg.norm(np.diff(np.vstack([P, P[:1]]), axis=0), axis=1).sum() > lim:
                out.append(it)
        return out


def _emit(pieces, run, label=None):
    for k in range(len(run) - 1):
        if np.linalg.norm(run[k + 1] - run[k]) > 1e-9:
            pieces.append((run[k], run[k + 1], label))


def _normal_angle(P1, P2):
    """Iki profil normali arasindaki aci (rad). Teget birlesimde ~0."""
    a = np.array([P1[2], P1[3]]); b = np.array([P2[2], P2[3]])
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na < EPS or nb < EPS:
        return 0.0
    return float(np.arccos(np.clip((a @ b) / (na * nb), -1.0, 1.0)))


def revolve_from_profile(points, arcs=None, axis=2, ns=24, **kw):
    """Kolay kurulum: (r,z) poligonu + istege bagli yay tanimlari -> Revolve."""
    pts = [tuple(map(float, p)) for p in points]
    arcs = arcs or {}
    segs = []
    for i in range(len(pts) - 1):
        if i in arcs:
            c, ccw = arcs[i]
            segs.append(("A", pts[i], pts[i + 1], tuple(map(float, c)), bool(ccw)))
        else:
            segs.append(("L", pts[i], pts[i + 1]))
    return Revolve(segs, axis=axis, ns=ns, **kw)


# =====================================================================  kose izleri / yamalar
def loop_transitions(P, L):
    """Etiketli halka -> gecis noktalari.  Doner: [(anahtar, indis, nokta)]

    Anahtar = (onceki ozellik, sonraki ozellik) sirali cifti. Bu AYRIK bir kimliktir:
    ardisik pozlarda ayni cift ayni kose izini verir, mesafeye bakmaya gerek kalmaz."""
    out = []
    n = len(P)
    m = len(L)
    if m < 2:
        return out
    for k in range(1, m):
        if L[k] != L[k - 1]:
            out.append(((L[k - 1], L[k]), k, P[k]))
    if L[0] != L[-1] and n > m:
        out.append(((L[-1], L[0]), n - 1, P[-1]))
    return out


def build_corner_tracks(body, poses, max_jump=None, labels_fn=None):
    """Kose izleri: her gecis, bir sonraki pozda AYNI ozellik cifti ile eslesir.

    poses : [(i, Rp, Qp, t, w)] -- dunya donusumu x = Rp + Qp p
    Doner : [{"key":..., "index":[poz...], "pts":(m,3)}]

    Ayni cift bir pozda birden fazla kez cikarsa (govde bunu yapabilir), aralarindan
    izin son noktasina EN YAKIN olani secilir: yol yonunde kisa adim kurali.
    """
    open_tr = {}          # key -> list of track dicts (hala devam edenler)
    done = []
    sil = labels_fn or (lambda b, t, w: b.silhouette(t, w, labels=True))
    for (i, Rp, Qp, t, w) in poses:
        found = {}
        for item in sil(body, t, w):
            P, L = item
            W = Rp + P @ Qp.T
            for key, k, _ in loop_transitions(P, L):
                found.setdefault(key, []).append(W[k])
        step = max_jump if max_jump is not None else 0.5 * body.rho
        for key, pts in found.items():
            trs = open_tr.setdefault(key, [])
            free = list(pts)
            for tr in trs:
                if not free:
                    tr["miss"] = tr.get("miss", 0) + 1
                    continue
                d = [float(np.linalg.norm(p - tr["pts"][-1])) for p in free]
                j = int(np.argmin(d))
                if d[j] > step:
                    tr["miss"] = tr.get("miss", 0) + 1
                    continue
                tr["pts"].append(free.pop(j)); tr["index"].append(i); tr["miss"] = 0
            for p in free:                                  # yeni iz basliyor
                trs.append({"key": key, "index": [i], "pts": [p], "miss": 0})
        for key in list(open_tr):                           # kaybolan izleri kapat
            keep = []
            for tr in open_tr[key]:
                if tr.get("miss", 0) > 1:
                    done.append(tr)
                else:
                    keep.append(tr)
            open_tr[key] = keep
    for key in open_tr:
        done.extend(open_tr[key])
    out = []
    for tr in done:
        if len(tr["pts"]) >= 2:
            out.append({"key": tr["key"], "index": tr["index"], "pts": np.array(tr["pts"])})
    out.sort(key=lambda d: -len(d["index"]))
    return out


def loop_arcs(P, L):
    """Etiketli halkayi KOSE NOKTALARINDAN yaylara bol.

    Doner: [(anahtar, noktalar)] ; anahtar = (onceki ozellik, bu ozellik, sonraki ozellik).
    Yayin iki ucu kose noktasidir, yani komsu yamalar o noktayi PAYLASIR -> dikis kapanir."""
    n = len(P)
    m = len(L)
    if m < 1 or n < 2:
        return []
    closed = np.linalg.norm(P[0] - P[-1]) < 1e-12 or m == n
    cuts = [k for k in range(1, m) if L[k] != L[k - 1]]
    out = []
    if not cuts:
        return [((None, L[0], None), P)]
    if closed:
        for a, b in zip(cuts, cuts[1:] + [cuts[0] + m]):
            idx = [(k % m) for k in range(a, b)]
            pts = np.array([P[k] for k in idx] + [P[(b) % m]])
            key = (L[(a - 1) % m], L[a % m], L[b % m])
            out.append((key, pts))
    else:
        bounds = [0] + cuts + [m]
        for j in range(len(bounds) - 1):
            a, b = bounds[j], bounds[j + 1]
            pts = P[a:b + 1]
            if len(pts) < 2:
                continue
            key = (L[a - 1] if a > 0 else None, L[a], L[b] if b < m else None)
            out.append((key, pts))
    return out


def resample_arc(P, ncol):
    """Acik yayi ncol noktaya ornekle; ILK ve SON nokta aynen korunur (kose noktalari)."""
    P = np.asarray(P, float)
    d = np.linalg.norm(np.diff(P, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(d)])
    if s[-1] < EPS:
        return np.repeat(P[:1], ncol, axis=0)
    tgt = np.linspace(0.0, s[-1], ncol)
    return np.column_stack([np.interp(tgt, s, P[:, q]) for q in range(3)])


def build_patches(body, poses, ncol=12, max_jump=None, min_rows=3):
    """Zarfi YAMALARA ayir: her yama tek bir govde ozelliginin urettigi yuzey parcasi.

    poses : [(i, Rp, Qp, t, w)]
    Doner : [{"key":..., "index":[poz...], "rows":(nr,ncol,3)}]

    Satirlar yollardaki pozlar, sutunlar yayin uzerindeki noktalar. Yayin ilk/son
    sutunu kose izlerinin uzerinde oldugu icin sutunlar kaymaz ve komsu yamalar
    sinirlarini paylasir. Ozellik siluetten cikinca yama biter, yenisi baslar -
    topoloji degisimi kafesi kirmaz."""
    open_p = {}
    done = []
    for (i, Rp, Qp, t, w) in poses:
        found = {}
        for item in body.silhouette(t, w, labels=True):
            P, L = item
            W = Rp + P @ Qp.T
            for key, pts in loop_arcs(W, L):
                found.setdefault(key, []).append(resample_arc(pts, ncol))
        step = max_jump if max_jump is not None else 0.6 * body.rho
        for key, rows in found.items():
            trs = open_p.setdefault(key, [])
            free = list(rows)
            for pt in trs:
                if not free:
                    pt["miss"] = pt.get("miss", 0) + 1
                    continue
                dd = [float(np.linalg.norm(r - pt["rows"][-1], axis=1).mean()) for r in free]
                j = int(np.argmin(dd))
                if dd[j] > step:
                    pt["miss"] = pt.get("miss", 0) + 1
                    continue
                pt["rows"].append(free.pop(j)); pt["index"].append(i); pt["miss"] = 0
            for r in free:
                trs.append({"key": key, "index": [i], "rows": [r], "miss": 0})
        for key in list(open_p):
            keep = []
            for pt in open_p[key]:
                (done if pt.get("miss", 0) > 1 else keep).append(pt)
            open_p[key] = keep
    for key in open_p:
        done.extend(open_p[key])
    out = []
    for p in done:
        R = np.array(p["rows"])
        if len(R) < 2:
            continue
        step = np.linalg.norm(np.diff(R, axis=0), axis=2).max(axis=1)   # satir basina en buyuk sutun adimi
        med = float(np.median(step)) if len(step) else 0.0
        cut = [0] + [k + 1 for k in range(len(step)) if med > 0 and step[k] > 4.0 * med] + [len(R)]
        for a, b in zip(cut, cut[1:]):
            if b - a >= min_rows:
                out.append(dict(key=p["key"], index=p["index"][a:b], rows=R[a:b]))
    out.sort(key=lambda d: -len(d["index"]))
    return out


# =====================================================================  icindelik (kesin)
def _profile_polygon(rev, n=96):
    """Donel govdenin profilini (r,z) poligonu olarak ver; eksen ustunde kapatilir."""
    pts = []
    for seg in rev.segs:
        S = rev._at(seg, np.linspace(0.0, 1.0, n))
        pts.extend(S[:, :2])
    P = np.array(pts)
    keep = [P[0]]
    for p in P[1:]:
        if np.hypot(*(p - keep[-1])) > 1e-9:
            keep.append(p)
    P = np.array(keep)
    if abs(P[0, 0]) > 1e-9 or abs(P[-1, 0]) > 1e-9:      # eksen uzerinde kapat
        P = np.vstack([[0.0, P[0, 1]], P, [0.0, P[-1, 1]]])
    return P


def revolve_inside(rev, Pb, poly=None, tol=0.0):
    """Govde cercevesindeki (m,3) noktalar govdenin ICINDE mi? Kesin, grid yok:
    nokta (r, z)'ye indirgenir ve profil poligonuna gore cift-tek testi yapilir."""
    Pb = np.atleast_2d(np.asarray(Pb, float))
    if poly is None:
        poly = _profile_polygon(rev)
    r = np.hypot(Pb @ rev.e1, Pb @ rev.e2)
    z = Pb @ rev.a
    if tol:
        r = r - tol
    inside = np.zeros(len(Pb), bool)
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        cond = ((a[1] > z) != (b[1] > z))
        if not cond.any():
            continue
        with np.errstate(divide="ignore", invalid="ignore"):
            xint = a[0] + (z - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
        inside ^= cond & (r < xint)
    return inside


def interior_mask(X, Rp, Qp, rev, rho=None, margin=1e-6, skip=None):
    """Dunya noktalari (m,3): HERHANGI bir pozda aletin icinde kaliyorsa True.

    Supurulen katinin sinirinda olmayan, yani zarfin kendi kendini kestigi yerlerde
    ICERDE kalan parcalari bulur - tunel yuzeyleri ve kapaktaki fazlaliklar bunlar.
    SDF yok: her poz icin nokta govde cercevesine goturulup profil poligonuna gore
    kesin cift-tek testi yapilir."""
    X = np.atleast_2d(np.asarray(X, float))
    poly = _profile_polygon(rev)
    rho = rho if rho is not None else rev.rho
    bad = np.zeros(len(X), bool)
    r2 = rho * rho
    for i in range(len(Rp)):
        if skip is not None and skip(i):
            continue
        d = X - Rp[i]
        near = (d * d).sum(1) <= r2
        if not near.any():
            continue
        pb = d[near] @ Qp[i]
        ins = revolve_inside(rev, pb, poly, tol=margin)
        idx = np.where(near)[0][ins]
        bad[idx] = True
    return bad
