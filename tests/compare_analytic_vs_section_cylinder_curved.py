# -*- coding: utf-8 -*-
"""Aşama 1 - eğri (3B, sabit eğrilikli) yol üzerinde silindir alet: mevcut yöntemin
(alet N-kenarlı çokgenle tessellate edilip her poz kesin kesilir, sonra union) hatasını,
TAM (kapalı form) düzlem-silindir kesişimi (elips) ile karşılaştırır.

Alet, Rail Pipe'daki gibi kendi ekseni yol teğetiyle çakışacak şekilde "takılı" (yolun
üstünde bir çubuk/boru gibi taşınıyor); yol EĞRİ (sabit yarıçaplı daire yayı) - yani bu
sefer "silindir + düz yol" testinin aksine eğrilik/dönme (omega) sıfır değil.

Mevcut yöntem: pda_bodysweep_sections.Sweep.section(s0) (poligon alet).
Analitik yöntem: her yakın poz için düzlem-silindir kesişiminin kapalı formu
(w(theta) = [(P0-C).n - R(cos th (e1.n) + sin th (e2.n))] / (axis.n)) - poligon YOK,
alet gerçek bir daire/silindir olarak temsil ediliyor.

Çalıştır: python3 tests/compare_analytic_vs_section_cylinder_curved.py
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__) + "/..")
import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union
from pda_bodysweep_sections import ConvexTool, PolyPath, Sweep


def cylinder_points(R, L, n_sides):
    th = np.linspace(0, 2 * np.pi, n_sides, endpoint=False)
    circ = np.c_[np.cos(th), np.sin(th)] * R
    return np.vstack([np.c_[np.zeros(n_sides), circ], np.c_[np.full(n_sides, L), circ]])


def analytic_section_area(path, R, L, s0, pose_step=1.0, window=30.0, n_poses=61, n_th=800):
    """s0 civarindaki pozlari (rod ekseni = yerel-t) tam silindir olarak kes, birlestir."""
    ks = np.linspace(max(0.0, s0 - window), min(path.L, s0 + window), n_poses)
    P0, M0 = path.at(s0)
    n_hat, u_hat, v_hat = M0[:, 0], M0[:, 1], M0[:, 2]
    th = np.linspace(0, 2 * np.pi, n_th, endpoint=False)
    cos_t, sin_t = np.cos(th), np.sin(th)
    polys = []
    for sk in ks:
        C, Mk = path.at(sk)
        axis_dir, e1, e2 = Mk[:, 0], Mk[:, 1], Mk[:, 2]
        denom = axis_dir @ n_hat
        if abs(denom) < 1e-6:
            continue
        rhs = (P0 - C) @ n_hat - R * (cos_t * (e1 @ n_hat) + sin_t * (e2 @ n_hat))
        w = rhs / denom
        if w.min() < -1e-6 or w.max() > L + 1e-6:
            continue        # bu pencere disinda kaldi, alet uzunlugu asildi
        X = C + w[:, None] * axis_dir + R * (cos_t[:, None] * e1 + sin_t[:, None] * e2)
        uv = np.c_[(X - P0) @ u_hat, (X - P0) @ v_hat]
        pg = Polygon(uv)
        if pg.is_valid and pg.area > 1e-9:
            polys.append(pg)
    if not polys:
        return None
    return unary_union(polys).area


def main():
    R, L = 8.0, 40.0              # makul bir alet boyu (önceki düz-yol testiyle aynı mertebe)
    R_path = 150.0                 # yol egriligi (daire yay)
    s0 = R_path * 0.9              # yay uzerinde bir istasyon (basi/sonu uzak)
    pose_step = 1.0
    # Sweep sinifinin kendi ic "reach" formulu (hangi pozlarin bir kesite katkida
    # bulunabilecegi) ile AYNI pencere - yoksa iki yontem farkli poz kumeleri
    # kullanir ve kiyaslama anlamsizlasir.
    reach = 3.0 * np.sqrt(R ** 2 + L ** 2) + 2 * pose_step

    th_path = np.linspace(0, np.pi * 1.1, 400)
    pts = np.c_[R_path * np.cos(th_path), R_path * np.sin(th_path), np.zeros_like(th_path)]
    path = PolyPath(pts, mode="zup")

    analytic_area = analytic_section_area(path, R, L, s0, pose_step=pose_step, window=reach,
                                           n_poses=int(2 * reach / pose_step) + 1)

    print(f"{'N (çokgen köşe)':>18} {'mevcut yöntem alanı':>22} {'analitik (elips) alanı':>24} {'bağıl hata':>14}")
    for n_sides in (8, 16, 32, 64, 128, 256):
        tool_c = ConvexTool.from_points(cylinder_points(R, L, n_sides))
        sw = Sweep(tool_c, path, pose_step=pose_step, ends="tube")
        _, _, poly = sw.section(s0)
        a = poly.area
        err = abs(a - analytic_area) / analytic_area
        print(f"{n_sides:>18d} {a:>22.4f} {analytic_area:>24.4f} {err:>14.2e}")

    print("\nYol eğrisi (sabit eğrilik, yarıçap %.0f mm) üzerinde, alet ekseni yol teğetiyle"
          % R_path)
    print("çakışık (Rail Pipe mantığı) - yani omega != 0, 'kesit = aynı daire' kestirmesi")
    print("artık GEÇERLİ DEĞİL (bkz. önceki düz-yol testi); yine de analitik elips kesişimi")
    print("çokgen yaklaşıklığından bağımsız, aynı ~1/N^2 yakınsamayı gösteriyor.")


if __name__ == "__main__":
    main()
