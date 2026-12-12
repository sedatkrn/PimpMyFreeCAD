#!/usr/bin/env python3
"""
Analitik zarf adayları + gömülü testi + bağımsız referans (FreeCAD'siz, numpy/scipy).

Alet: ters-T prizma (içbükey kenarlı), yol: BSpline001 (yol_ve_alet.json), çerçeve: dönme-minimum.
Yöntem (parçacık yayıcı + analitik g süzgeci):
  * her pozda yüz temas çizgileri (g=0) ve dışbükey kenarlarda g1*g2<=0 noktaları üretilir,
  * üretilen noktalar dünyada sabit kalır, başka pozların içinde kalanlar atılır,
  * uç kapaklar: poz 0'da g<=0, son pozda g>=0 olan alet yüzeyi.
Doğrulama: (a) referans süpürmenin sınırıyla iki yönlü mesafe, (b) yönlü nokta kümesinden voksel
sınıflaması ile hacim ve voksel-voksel karşılaştırma.

Kullanım: python3 sweep_cloud_invT.py yol_ve_alet.json --alpha 0 --twist 0 --h 1.0 --step 4 --log out.log
"""
import argparse, json, sys, time
import numpy as np
from scipy.spatial import cKDTree
from scipy import ndimage

p2_base = np.array([(-20, 0), (20, 0), (20, 10), (5, 10), (5, 40), (-5, 40), (-5, 10), (-20, 10)], float)
H = 20.0
ezv = np.array([0, 0, 1.0])


class Log:
    def __init__(self, path):
        self.f = open(path, "a", buffering=1) if path else None
        self.t0 = time.time()

    def __call__(self, *a):
        s = "[%5.0fs] " % (time.time() - self.t0) + " ".join(str(x) for x in a)
        print(s, flush=True)
        if self.f:
            self.f.write(s + "\n")


def rmf(P, T):
    N = len(P)
    t0 = T[0]
    ref = np.array([1.0, 0, 0]) if abs(t0[0]) < 0.9 else np.array([0, 1.0, 0])
    u0 = np.cross(ref, t0); u0 /= np.linalg.norm(u0)
    Ms = np.zeros((N, 3, 3)); Ms[0] = np.column_stack([t0, u0, np.cross(t0, u0)])
    for i in range(N - 1):
        ti, tj = T[i], T[i + 1]; ui = Ms[i][:, 1]
        v1 = P[i + 1] - P[i]; c1 = v1 @ v1
        rL = ui - (2 / c1) * (v1 @ ui) * v1; tL = ti - (2 / c1) * (v1 @ ti) * v1
        v2 = tj - tL; c2 = v2 @ v2
        uj = rL - (2 / c2) * (v2 @ rL) * v2 if c2 > 1e-30 else rL
        uj /= np.linalg.norm(uj)
        Ms[i + 1] = np.column_stack([tj, uj, np.cross(tj, uj)])
    return Ms


class World:
    def __init__(self, path_json, which="BSpline001", twist_deg=0.0):
        d = json.load(open(path_json))[which]
        self.L = d["L"]; self.Ps = np.array(d["P"]); self.Ts = np.array(d["T"]); self.N = len(self.Ps)
        self.ss = np.linspace(0, self.L, self.N); self.dsp = self.ss[1] - self.ss[0]
        Ms = rmf(self.Ps, self.Ts)
        if twist_deg:
            ph = np.deg2rad(twist_deg) * self.ss / self.L
            Mt = Ms.copy()
            for i in range(self.N):
                c, s = np.cos(ph[i]), np.sin(ph[i]); u = Ms[i][:, 1]; v = Ms[i][:, 2]
                Mt[i][:, 1] = c * u + s * v; Mt[i][:, 2] = -s * u + c * v
            Ms = Mt
        self.Ms = Ms; self.P0 = self.Ps[0]; M0 = Ms[0]
        self.Rs = np.einsum("nij,kj->nik", Ms, M0)
        dM = (Ms[2:] - Ms[:-2]) / (2 * self.dsp)
        Om = np.einsum("nij,nkj->nik", dM, Ms[1:-1])
        OM = np.zeros((self.N, 3)); OM[1:-1] = np.stack([Om[:, 2, 1], Om[:, 0, 2], Om[:, 1, 0]], 1)
        OM[0] = OM[1]; OM[-1] = OM[-2]; self.OM = OM

    def to_world(self, i, X0):
        return self.Ps[i] + (X0 - self.P0) @ self.Rs[i].T


class Tool:
    """Ters-T prizma; yerel koordinatlarda taban alt-orta noktası = P0, alpha: xy düzleminde dönüklük."""
    def __init__(self, P0, alpha_deg=0.0):
        al = np.deg2rad(alpha_deg); Rr = np.array([[np.cos(al), -np.sin(al)], [np.sin(al), np.cos(al)]])
        self.Rr = Rr; self.P0 = P0
        self.VP = p2_base @ Rr.T + P0[None, :2]; self.nV = len(self.VP)
        self.ZLO = P0[2] - 10; self.ZHI = self.ZLO + H
        V = self.VP
        self.corners = np.array([[x, y, z] for x in (V[:, 0].min(), V[:, 0].max()) for y in (V[:, 1].min(), V[:, 1].max())
                                 for z in (self.ZLO, self.ZHI)])
        self.cen = self.corners.mean(0)
        self.rb = 0.5 * np.linalg.norm(self.corners.max(0) - self.corners.min(0)) + 0.5
        self.sides = []
        for k in range(self.nV):
            A = V[k]; B = V[(k + 1) % self.nV]; d = B - A; Lk = np.linalg.norm(d)
            self.sides.append(dict(n0=np.array([d[1], -d[0], 0]) / Lk, c=np.array([A[0], A[1], self.ZLO]),
                                   eu=np.array([d[0], d[1], 0]) / Lk, len=Lk, k=k))
        self.convex = [(V[k][0] - V[k - 1][0]) * (V[(k + 1) % self.nV][1] - V[k][1]) -
                       (V[k][1] - V[k - 1][1]) * (V[(k + 1) % self.nV][0] - V[k][0]) > 0 for k in range(self.nV)]
        self.caps = [("z-", self.ZLO, np.array([0, 0, -1.0])), ("z+", self.ZHI, np.array([0, 0, 1.0]))]
        self.edges = []  # yalnızca dışbükey kenarlar: (ad, X0, N1, N2)
        zz = np.linspace(self.ZLO, self.ZHI, 41)

        def adde(nm, X0, N1, N2):
            n = len(X0)
            self.edges.append((nm, X0, np.broadcast_to(N1, (n, 3)).copy(), np.broadcast_to(N2, (n, 3)).copy()))
        for k in range(self.nV):
            if self.convex[k]:
                adde(f"dik{k}", np.column_stack([np.full(41, V[k][0]), np.full(41, V[k][1]), zz]),
                     self.sides[k - 1]["n0"], self.sides[k]["n0"])
        for k in range(self.nV):
            A = V[k]; B = V[(k + 1) % self.nV]
            for cn, zc, Nc in self.caps:
                adde(f"kapak{cn} s{k}", seg3((A[0], A[1], zc), (B[0], B[1], zc)), Nc, self.sides[k]["n0"])

    def sd2d(self, Pp):
        V = self.VP; nV = self.nV
        M = len(Pp); dm = np.full(M, np.inf); par = np.zeros(M, bool)
        for k in range(nV):
            A = V[k]; B = V[(k + 1) % nV]; AB = B - A
            t = np.clip(((Pp - A) @ AB) / (AB @ AB), 0, 1)
            dm = np.minimum(dm, np.linalg.norm(Pp - (A + t[:, None] * AB), axis=1))
            c = ((A[1] > Pp[:, 1]) != (B[1] > Pp[:, 1]))
            with np.errstate(divide="ignore", invalid="ignore"):
                xi = (B[0] - A[0]) * (Pp[:, 1] - A[1]) / (B[1] - A[1]) + A[0]
            par ^= c & (Pp[:, 0] < xi)
        return np.where(par, dm, -dm)

    def depth(self, X):
        return np.minimum(self.sd2d(X[:, :2]), np.minimum(X[:, 2] - self.ZLO, self.ZHI - X[:, 2]))

    def inside_fast(self, X):
        rel = (X[:, :2] - self.P0[None, :2]) @ self.Rr
        x, y = rel[:, 0], rel[:, 1]; z = X[:, 2]
        zin = (z >= self.ZLO) & (z <= self.ZHI)
        return zin & (((x >= -20) & (x <= 20) & (y >= 0) & (y <= 10)) | ((x >= -5) & (x <= 5) & (y >= 10) & (y <= 40)))


def seg3(p, q, step=0.5):
    p = np.array(p, float); q = np.array(q, float)
    n = max(2, int(np.ceil(np.linalg.norm(q - p) / step)) + 1)
    return p[None, :] + np.linspace(0, 1, n)[:, None] * (q - p)[None, :]


def gvec(N, X0, P0, a, w):
    return N @ a + np.einsum("ij,ij->i", X0 - P0, np.cross(N, w))


def gen_cands(W, T, step):
    """Aday noktaları, dünya normalleri ve poz indeksleri."""
    P0 = W.P0; Xs = []; Ns = []; PI = []; TG = []; names = []

    def push(i, X0, nl, nm):
        if len(X0) == 0: return
        if nm not in names: names.append(nm)
        Xs.append(W.to_world(i, X0)); Ns.append(nl @ W.Rs[i].T); PI.append(np.full(len(X0), i)); TG.append(np.full(len(X0), names.index(nm)))
    for i in list(range(1, W.N - 1, step)):
        R = W.Rs[i]; a = R.T @ W.Ts[i]; w = R.T @ W.OM[i]
        for (nm, X0, N1, N2) in T.edges:
            g1 = gvec(N1, X0, P0, a, w); g2 = gvec(N2, X0, P0, a, w); m = (g1 * g2) <= 0
            if m.any():
                den = g2[m] - g1[m]; ok = np.abs(den) > 1e-14
                al = np.where(ok, g2[m] / np.where(ok, den, 1), 0.5)
                nl = al[:, None] * N1[m] + (1 - al)[:, None] * N2[m]; nl /= np.linalg.norm(nl, axis=1, keepdims=True)
                push(i, X0[m], nl, "kenar:" + nm)
        for s_ in T.sides:
            n0, c, eu, Lk = s_["n0"], s_["c"], s_["eu"], s_["len"]
            k_ = np.cross(n0, w); g0 = n0 @ a + (c - P0) @ k_; gu = eu @ k_; gv = ezv @ k_; nrm = np.hypot(gu, gv)
            if nrm < 1e-12: continue
            q0 = np.array([-g0 * gu / nrm ** 2, -g0 * gv / nrm ** 2]); dr = np.array([-gv, gu]) / nrm
            tt = np.arange(-300, 300, 0.25); UV = q0[None, :] + tt[:, None] * dr[None, :]
            ins = (UV[:, 0] >= 0) & (UV[:, 0] <= Lk) & (UV[:, 1] >= 0) & (UV[:, 1] <= H)
            if ins.any():
                push(i, c + UV[ins, 0:1] * eu + UV[ins, 1:2] * ezv, np.broadcast_to(n0, (ins.sum(), 3)), f"yuz s{s_['k']}")
        for cn, zc, Nc in T.caps:
            k_ = np.cross(Nc, w); g0 = Nc @ a + (np.array([0, 0, zc]) - P0) @ k_; gx, gy = k_[0], k_[1]; nrm = np.hypot(gx, gy)
            if nrm < 1e-12: continue
            p0 = np.array([-g0 * gx / nrm ** 2, -g0 * gy / nrm ** 2]); dr = np.array([-gy, gx]) / nrm
            tt = np.arange(-150, 150, 0.25); XY = p0[None, :] + tt[:, None] * dr[None, :]; ins = T.sd2d(XY) >= 0
            if ins.any():
                push(i, np.column_stack([XY, np.full(len(tt), zc)])[ins][::2], np.broadcast_to(Nc, (ins.sum(), 3))[::2], f"yuz kapak{cn}")
    # uç kapaklar
    S = []
    for s_ in T.sides:
        u = np.arange(0, s_["len"] + 1e-9, 0.5); v = np.arange(0, H + 1e-9, 0.5); U, V = np.meshgrid(u, v, indexing="ij")
        X = s_["c"] + U.reshape(-1, 1) * s_["eu"] + V.reshape(-1, 1) * ezv; S.append((X, np.broadcast_to(s_["n0"], X.shape).copy()))
    VP = T.VP
    xs = np.arange(VP[:, 0].min(), VP[:, 0].max() + 1e-9, 0.5); ys = np.arange(VP[:, 1].min(), VP[:, 1].max() + 1e-9, 0.5)
    gx, gy = np.meshgrid(xs, ys, indexing="ij"); XY = np.column_stack([gx.ravel(), gy.ravel()]); XY = XY[T.sd2d(XY) >= 0]
    for cn, zc, Nc in T.caps:
        X = np.column_stack([XY, np.full(len(XY), zc)]); S.append((X, np.broadcast_to(Nc, X.shape).copy()))
    SX = np.vstack([s[0] for s in S]); SN = np.vstack([s[1] for s in S])
    for i, sg, nm in ((0, -1, "uc-kapak:sol"), (W.N - 1, 1, "uc-kapak:sag")):
        R = W.Rs[i]; a = R.T @ W.Ts[i]; w = R.T @ W.OM[i]; g = gvec(SN, SX, P0, a, w)
        m = (g <= 0) if sg < 0 else (g >= 0)
        push(i, SX[m], SN[m], nm)
    return np.vstack(Xs), np.vstack(Ns), np.concatenate(PI), np.concatenate(TG), names


def bury(W, T, X, PI, tol=0.05, win=1.0):
    tree = cKDTree(X); bur = np.zeros(len(X), bool)
    for j in range(W.N):
        Cj = W.Ps[j] + (T.cen - W.P0) @ W.Rs[j].T
        idx = np.array(tree.query_ball_point(Cj, T.rb), dtype=int)
        if len(idx) == 0: continue
        idx = idx[np.abs(W.ss[PI[idx]] - W.ss[j]) > win]
        if len(idx) == 0: continue
        bur[idx[T.depth(W.P0 + (X[idx] - W.Ps[j]) @ W.Rs[j]) > tol]] = True
    return bur


def sweep_occ(W, T, h, step=1):
    idx = np.arange(0, W.N, step)
    if idx[-1] != W.N - 1: idx = np.append(idx, W.N - 1)
    lo = np.full(3, 1e9); hi = np.full(3, -1e9); boxes = {}
    for i in idx:
        w = W.Ps[i] + (T.corners - W.P0) @ W.Rs[i].T
        boxes[i] = (w.min(0), w.max(0)); lo = np.minimum(lo, w.min(0)); hi = np.maximum(hi, w.max(0))
    org = lo - 2 * h; dims = np.ceil((hi + 2 * h - org) / h).astype(int); occ = np.zeros(dims, bool)
    for i in idx:
        a, b = boxes[i]; i0 = np.floor((a - org) / h).astype(int); i1 = np.ceil((b - org) / h).astype(int)
        ax = [np.arange(i0[k], i1[k] + 1) for k in range(3)]
        G = np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3)
        Q = (G + 0.5) * h + org; loc = W.P0 + (Q - W.Ps[i]) @ W.Rs[i]
        sub = G[T.inside_fast(loc)]
        occ[sub[:, 0], sub[:, 1], sub[:, 2]] = True
    return occ, org


def classify(P, Nn, org, dims, h, log=None):
    tr = cKDTree(P); out = np.zeros(dims, bool)
    J, K = np.meshgrid(np.arange(dims[1]), np.arange(dims[2]), indexing="ij")
    JK = np.column_stack([J.ravel(), K.ravel()])
    for a_ in range(dims[0]):
        Q = np.column_stack([np.full(len(JK), a_), JK]); Qw = (Q + 0.5) * h + org
        d, ix = tr.query(Qw, workers=2)
        out[a_] = (np.einsum("ij,ij->i", Qw - P[ix], Nn[ix]) < 0).reshape(dims[1], dims[2])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("json"); ap.add_argument("--alpha", type=float, default=0.0); ap.add_argument("--twist", type=float, default=0.0)
    ap.add_argument("--h", type=float, default=1.0); ap.add_argument("--step", type=int, default=4); ap.add_argument("--log", default=None)
    ap.add_argument("--path", default="BSpline001")
    a = ap.parse_args(); log = Log(a.log)
    log(f"başla: alpha={a.alpha} twist={a.twist} h={a.h} step={a.step} yol={a.path}")
    W = World(a.json, a.path, a.twist); T = Tool(W.P0, a.alpha)
    log("içbükey (atlanan) dik kenarlar:", [k for k, c in enumerate(T.convex) if not c])
    occ, org = sweep_occ(W, T, a.h); Vref = occ.sum() * a.h ** 3
    log(f"referans süpürme: hacim={Vref:.0f} mm3, ızgara={occ.shape}")
    X, Nn, PI, TG, names = gen_cands(W, T, a.step); log(f"aday nokta: {len(X)}")
    bur = bury(W, T, X, PI); Xe = X[~bur]; Ne = Nn[~bur]; log(f"açıkta: {len(Xe)}  gömülü: {bur.sum()}")
    for t_, nm in enumerate(names):
        m = TG == t_; log(f"   {nm:20s} {m.sum():8d}  gömülü {100 * bur[m].mean():5.1f}%")
    # iki yönlü mesafe
    er = ndimage.binary_erosion(occ, structure=ndimage.generate_binary_structure(3, 1))
    Bc = org + (np.argwhere(occ & ~er) + 0.5) * a.h
    df, _ = cKDTree(Xe).query(Bc, workers=2); dr, _ = cKDTree(Bc).query(Xe, workers=2)
    log(f"kapsama İLERİ p50/p99/max = {np.percentile(df, [50, 99, 100]).round(2)}  GERİ = {np.percentile(dr, [50, 99, 100]).round(2)}")
    sh = classify(Xe, Ne, org, occ.shape, a.h); Vs = sh.sum() * a.h ** 3; xor = int(np.sum(sh ^ occ))
    log(f"KABUK hacmi={Vs:.0f}  referans={Vref:.0f}  fark={100 * (Vs - Vref) / Vref:+.3f}%  voksel uyuşmazlığı={xor} ({100 * xor / occ.sum():.3f}%)")
    log("BITTI")


if __name__ == "__main__":
    main()
