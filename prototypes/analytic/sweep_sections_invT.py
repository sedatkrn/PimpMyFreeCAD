#!/usr/bin/env python3
"""
Kesit + loft denemesi (kullanıcı fikri): yayıcı nokta bulutundan, yola dik düzlemlerle kesitler alınır,
her kesitin dış sınırı kapalı eğri olarak çıkarılır. Eğriler loft için ortak başlangıç + eşit sayıda noktaya
yeniden örneklenir ve 3B'de kaydedilir.

Doğrulama (bulut kullanılmadan): kesit düzlemindeki her piksel için "süpürmenin içinde mi" doğrudan
poz üyeliğiyle sınanır (referans kesit). Bulut-kesit maskesi ile IoU ve alan farkı raporlanır.
"""
import argparse, json, sys
import numpy as np
from scipy import ndimage
from skimage import measure
sys.path.insert(0, "/home/claude/pimpmyfreecad/prototypes/analytic")
import sweep_cloud_invT as S


def plane_basis(W, k):
    return W.Ms[k][:, 1], W.Ms[k][:, 2]   # RMF u, v (yola dik)


def cloud_mask(Xe, W, k, u, v, half, pix, delta):
    t = W.Ts[k]; P = W.Ps[k]
    d = (Xe - P) @ t; m = np.abs(d) < delta
    q = Xe[m] - P; a = q @ u; b = q @ v
    n = int(2 * half / pix)
    ia = np.floor((a + half) / pix).astype(int); ib = np.floor((b + half) / pix).astype(int)
    ok = (ia >= 0) & (ia < n) & (ib >= 0) & (ib < n)
    mk = np.zeros((n, n), bool); mk[ia[ok], ib[ok]] = True
    return mk, int(m.sum())


def filled(mk, close=2, extra=0):
    cl = ndimage.binary_dilation(mk, iterations=close)   # nokta aralıklarını kapat
    cl = ndimage.binary_fill_holes(cl)
    cl = ndimage.binary_erosion(cl, iterations=close + extra)  # dilation'ı geri al (+extra: piksel taraflılığı düzeltmesi)
    lab, nl = ndimage.label(cl)
    if nl > 1:
        sizes = ndimage.sum(cl, lab, range(1, nl + 1)); cl = lab == (1 + int(np.argmax(sizes)))
    return cl, nl


def ref_mask(W, T, k, u, v, half, pix, step=2, reach=70.0):
    n = int(2 * half / pix); g = (np.arange(n) + 0.5) * pix - half
    A, B = np.meshgrid(g, g, indexing="ij")
    Q = W.Ps[k] + A.reshape(-1, 1) * u + B.reshape(-1, 1) * v
    inside = np.zeros(len(Q), bool)
    js = [j for j in range(0, W.N, step) if abs(W.ss[j] - W.ss[k]) < reach]
    for j in js:
        todo = np.where(~inside)[0]
        if len(todo) == 0: break
        loc = W.P0 + (Q[todo] - W.Ps[j]) @ W.Rs[j]
        inside[todo[T.inside_fast(loc)]] = True
    return inside.reshape(n, n)


def contour_resample(mk, half, pix, M):
    cs = measure.find_contours(mk.astype(float), 0.5)
    c = max(cs, key=len)                       # (row, col) piksel koordinatı
    pts = (c + 0.5) * pix - half               # (a, b) mm — find_contours köşe-merkezi kayması dahil yaklaşık
    # yönelim: saat yönü tersi
    area = 0.5 * np.sum(pts[:-1, 0] * pts[1:, 1] - pts[1:, 0] * pts[:-1, 1])
    if area < 0: pts = pts[::-1]
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1); s = np.concatenate([[0], np.cumsum(seg)])
    # başlangıç: +a ekseninde (b≈0) en uzak nokta
    cen = pts.mean(0); ang = np.arctan2(pts[:, 1] - cen[1], pts[:, 0] - cen[0]); i0 = int(np.argmin(np.abs(ang)))
    pts = np.roll(pts[:-1], -i0, axis=0); pts = np.vstack([pts, pts[:1]])
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1); s = np.concatenate([[0], np.cumsum(seg)])
    t = np.linspace(0, s[-1], M, endpoint=False)
    return np.column_stack([np.interp(t, s, pts[:, 0]), np.interp(t, s, pts[:, 1])]), abs(area)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("json"); ap.add_argument("--alpha", type=float, default=0.0)
    ap.add_argument("--twist", type=float, default=0.0); ap.add_argument("--ds", type=float, default=10.0)
    ap.add_argument("--s0", type=float, default=30.0); ap.add_argument("--M", type=int, default=240)
    ap.add_argument("--pix", type=float, default=0.25); ap.add_argument("--delta", type=float, default=0.4)
    ap.add_argument("--close", type=int, default=4); ap.add_argument("--extra", type=int, default=1)
    ap.add_argument("--step", type=float, default=4)
    ap.add_argument("--out", default="/home/claude/out/sections.json"); ap.add_argument("--path", default="BSpline001")
    a = ap.parse_args(); log = S.Log(None)
    W = S.World(a.json, a.path, a.twist); T = S.Tool(W.P0, a.alpha)
    X, Nn, PI, TG, names = S.gen_cands(W, T, a.step); bur = S.bury(W, T, X, PI); Xe = X[~bur]
    log("açıkta aday:", len(Xe))
    half, pix, delta = 70.0, a.pix, a.delta
    ks = [int(np.argmin(np.abs(W.ss - s))) for s in np.arange(a.s0, W.L - a.s0 + 1e-9, a.ds)]
    out = []; stats = []
    for k in ks:
        u, v = plane_basis(W, k)
        mk, npt = cloud_mask(Xe, W, k, u, v, half, pix, delta)
        cm, ncomp = filled(mk, a.close, a.extra)
        rm = ref_mask(W, T, k, u, v, half, pix)
        inter = np.sum(cm & rm); uni = np.sum(cm | rm)
        Ac, Ar = cm.sum() * pix ** 2, rm.sum() * pix ** 2
        pts2, _ = contour_resample(cm, half, pix, a.M)
        P3 = W.Ps[k] + pts2[:, 0:1] * u + pts2[:, 1:2] * v
        holes = int(ndimage.label(~cm)[1] - 1)     # arka plan bileşenleri − 1 = delik sayısı (kenara değmeyenler dahil)
        stats.append(dict(s=float(W.ss[k]), npt=npt, ncomp=int(ncomp), iou=float(inter / uni), A_cloud=float(Ac), A_ref=float(Ar), dA=float(100 * (Ac - Ar) / Ar)))
        out.append(dict(s=float(W.ss[k]), P=P3.tolist(), t=W.Ts[k].tolist()))
        log("s=%6.1f  nokta=%5d  bileşen=%d delik=%d  IoU=%.4f  alan bulut=%7.1f ref=%7.1f (%+.2f%%)" %
            (W.ss[k], npt, ncomp, holes, inter / uni, Ac, Ar, 100 * (Ac - Ar) / Ar))
    ious = np.array([s["iou"] for s in stats]); dA = np.array([s["dA"] for s in stats])
    log("ÖZET: IoU min/medyan = %.4f / %.4f ; alan farkı %% min/medyan/max = %.2f / %.2f / %.2f" %
        (ious.min(), np.median(ious), dA.min(), np.median(dA), dA.max()))
    json.dump(dict(sections=out, stats=stats), open(a.out, "w"))
    log("yazıldı", a.out)


if __name__ == "__main__":
    main()
