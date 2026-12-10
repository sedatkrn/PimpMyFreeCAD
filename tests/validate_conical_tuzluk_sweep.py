# -*- coding: utf-8 -*-
"""Aşama-0 doğrulama: ConicalTuzlukSweep'in karakteristik-eğri (analitik n.v=0 ozel
hali) sonucunun, Minkowski-buffer (sayısal) sonucuyla ve dairesel-yol kapalı formuyla
örtüştüğünü göster. Konik (frustum) alet + düzlemsel dairesel yol, dikey eksen.

Çalıştır: python3 tests/validate_conical_tuzluk_sweep.py
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "prototypes", "analytic"))
import numpy as np
from shapely.geometry import Polygon
from conical_tuzluk_sweep import ConicalTuzlukSweep


def main():
    R1, R2, H = 5.0, 15.0, 40.0
    sw = ConicalTuzlukSweep(R1, R2, H)
    R_path = 30.0

    # --- 1) karakteristik eğri (sol/sağ ofset) alanı vs buffer alanı, tek w'de ---
    def path_fn(t):
        return (R_path * np.cos(t), R_path * np.sin(t))

    def deriv_fn(t):
        return (-R_path * np.sin(t), R_path * np.cos(t))

    for w in (0.0, H / 2, H):
        rho_w = sw.rho(w)
        t_vals, left, right = sw.characteristic_curves(path_fn, deriv_fn, (0, 2 * np.pi), w, n=4000)
        # n_hat yönü (ic/dis) t'ye bagli degismiyor burada, ama hangisinin (left/right)
        # dis/ic oldugu isaret kuralina bagli: buyuk alanli olan dis halka.
        ring_area_char = abs(Polygon(left).area - Polygon(right).area)

        pts = np.c_[R_path * np.cos(t_vals), R_path * np.sin(t_vals)]
        buf_area = sw.envelope_2d(pts, w, quad_segs=256).area

        err = abs(ring_area_char - buf_area) / buf_area
        print(f"w={w:6.2f}  rho={rho_w:6.3f}  char_eğri alanı={ring_area_char:10.3f}  "
              f"buffer alanı={buf_area:10.3f}  bağıl hata={err:.2e}")
        assert err < 2e-3, "karakteristik eğri alanı buffer ile örtüşmüyor"

    # --- 2) toplam hacim: integral(buffer) vs kapalı form ---
    t_vals = np.linspace(0, 2 * np.pi, 400)
    pts = np.c_[R_path * np.cos(t_vals), R_path * np.sin(t_vals)]
    V_num, _, _ = sw.volume(pts, n_w=300)
    V_closed = sw.volume_analytic_circular(R_path, n_w=3000)
    err_v = abs(V_num - V_closed) / V_closed
    print(f"\nhacim (sayısal integral) = {V_num:.3f}")
    print(f"hacim (kapalı form)      = {V_closed:.3f}")
    print(f"bağıl hata               = {err_v:.2e}")
    assert err_v < 1e-2, "hacim kapalı formla örtüşmüyor"

    print("\nTÜM KONTROLLER GEÇTİ: karakteristik eğri (n.v=0 özel hali) == buffer/Minkowski == kapalı form.")


if __name__ == "__main__":
    main()
