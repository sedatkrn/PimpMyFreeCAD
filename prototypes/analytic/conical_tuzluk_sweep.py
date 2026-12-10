import numpy as np
from shapely.geometry import LineString, LinearRing


class ConicalTuzlukSweep:
    """Konik tuzluk (frustum) süpürme zarfı hesaplayıcısı."""

    def __init__(self, R1, R2, H):
        """
        R1: alt yarıçap (taban)
        R2: üst yarıçap (ağız)
        H:  yükseklik
        """
        assert R1 > 0 and R2 > 0 and H > 0
        self.R1, self.R2, self.H = R1, R2, H

    # --------------------------------------------------------------
    # Geometri
    # --------------------------------------------------------------
    def rho(self, w):
        """Yükseklik w'deki kesit yarıçapı."""
        return self.R1 + (self.R2 - self.R1) * (w / self.H)

    # --------------------------------------------------------------
    # Hızlı yöntem: 2B buffer = Minkowski toplamı
    # --------------------------------------------------------------
    def envelope_2d(self, path_pts, w, quad_segs=32):
        """
        Verilen w yüksekliğinde 2B zarf bölgesi.

        Frustum kesiti her yükseklikte disk olduğundan:
            swept_disk(path, rho) = path.buffer(rho)
        """
        pts = np.asarray(path_pts, dtype=float)
        closed = np.allclose(pts[0], pts[-1])
        geom = LinearRing(pts) if closed else LineString(pts)
        return geom.buffer(self.rho(w), quad_segs=quad_segs,
                           cap_style='round', join_style='round')

    # --------------------------------------------------------------
    # Analitik yöntem: karakteristik eğriler
    # X±(w, t) = r(t) ± rho(w) * n̂(t)
    # --------------------------------------------------------------
    def characteristic_curves(self, path_fn, deriv_fn, t_range, w, n=2000):
        t_vals = np.linspace(t_range[0], t_range[1], n)
        rho_w = self.rho(w)
        left = np.zeros((n, 2))
        right = np.zeros((n, 2))

        for i, t in enumerate(t_vals):
            r = np.asarray(path_fn(t), dtype=float)
            d = np.asarray(deriv_fn(t), dtype=float)
            s = np.linalg.norm(d)
            if s < 1e-12:
                left[i] = right[i] = r
                continue
            n_hat = np.array([-d[1], d[0]]) / s
            left[i] = r + rho_w * n_hat
            right[i] = r - rho_w * n_hat

        return t_vals, left, right

    # --------------------------------------------------------------
    # Hacim: V = ∫ A(w) dw
    # --------------------------------------------------------------
    def volume(self, path_pts, n_w=200):
        pts = np.asarray(path_pts, dtype=float)
        w_vals = np.linspace(0, self.H, n_w)
        dw = w_vals[1] - w_vals[0]

        V = 0.0
        areas = np.zeros(n_w)
        for i, w in enumerate(w_vals):
            areas[i] = self.envelope_2d(pts, w).area
            V += areas[i] * dw

        return V, areas, w_vals

    # --------------------------------------------------------------
    # Dairesel yol için kapalı form (doğrulama)
    # --------------------------------------------------------------
    def volume_analytic_circular(self, R_path, n_w=2000):
        w_vals = np.linspace(0, self.H, n_w)
        dw = w_vals[1] - w_vals[0]
        V = 0.0
        for w in w_vals:
            rho_w = self.rho(w)
            if R_path > rho_w:
                A = 4 * np.pi * R_path * rho_w    # halka
            else:
                A = np.pi * (R_path + rho_w)**2   # tam disk
            V += A * dw
        return V
