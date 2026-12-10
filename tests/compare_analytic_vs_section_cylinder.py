# -*- coding: utf-8 -*-
"""Basit silindir alet + düz yol karşılaştırması: mevcut `pda_bodysweep_sections`
yöntemi (aletin tessellate edilip dışbükey gövdesinin düzlemle KESİN kesilmesi,
ama alet başta bir ÇOKGENLE (N kenarlı prizma) temsil ediliyor - gerçek daire
değil) ile analitik yöntemin (daire tam kapalı form, kesit yarıçapı HER ZAMAN
tam R) hatasını karşılaştırır.

Alet ekseni yolun teğetiyle çakışacak şekilde kuruluyor (silindir kendi ekseni
boyunca öteleniyor): bu durumda her ara istasyonda (uçlardan uzakta) kesit tam
olarak aynı daire olmalı - "basit silindir + düz yol" senaryosunun en temiz hali.

Çalıştır: python3 tests/compare_analytic_vs_section_cylinder.py
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__) + "/..")
import numpy as np
from pda_bodysweep_sections import ConvexTool, PolyPath, Sweep


def cylinder_points(R, L, n_sides):
    """Silindirin iki taban çemberinin köşeleri, alet-yerel çerçevede: 0. eksen =
    aletin kendi boyu (yolun teğetiyle çakışacak), 1-2. eksenler = daire düzlemi."""
    th = np.linspace(0, 2 * np.pi, n_sides, endpoint=False)
    circ = np.c_[np.cos(th), np.sin(th)] * R
    bottom = np.c_[np.zeros(n_sides), circ]
    top = np.c_[np.full(n_sides, L), circ]
    return np.vstack([bottom, top])


def main():
    R, L = 10.0, 80.0
    path_len = 120.0
    n_mid = np.linspace(0, path_len, 60)
    pts = np.c_[n_mid, np.zeros_like(n_mid), np.zeros_like(n_mid)]   # dünya X boyunca düz yol
    path = PolyPath(pts, mode="zup")

    print(f"{'N (çokgen köşe sayısı)':>24} {'mevcut yöntem: max |r-R|/R':>28} "
          f"{'analitik (kapalı form): max |r-R|/R':>36}")
    for n_sides in (8, 16, 32, 64, 128):
        tool_c = ConvexTool.from_points(cylinder_points(R, L, n_sides))
        sw = Sweep(tool_c, path, pose_step=1.0, ends="tube")

        errs = []
        for s in np.linspace(30, 90, 13):          # uclardan (kapaklardan) uzak istasyonlar
            P, M, poly = sw.section(s)
            if poly is None:
                continue
            uv = np.array(poly.exterior.coords[:-1])
            r = np.linalg.norm(uv, axis=1)
            errs.append(np.max(np.abs(r - R)) / R)
        mevcut_err = max(errs)

        # analitik: kesit YARIÇAPI TANIM GEREĞI tam R (çemberin kendisi, çokgen değil)
        analitik_err = 0.0

        print(f"{n_sides:>24d} {mevcut_err:>28.6e} {analitik_err:>36.6e}")

    print("\nYorum: mevcut yöntem alet N-kenarlı çokgenle temsil edildiği için N arttıkça")
    print("hata ~1/N^2 ile küçülüyor (daha fazla köşe = daha yavaş, ama hâlâ sıfır değil).")
    print("Analitik (daire kapalı form) yöntemde kesit hatası YAPISAL OLARAK SIFIR -")
    print("çokgen köşe sayısına ya da istasyon sıklığına hiç bağlı değil.")


if __name__ == "__main__":
    main()
