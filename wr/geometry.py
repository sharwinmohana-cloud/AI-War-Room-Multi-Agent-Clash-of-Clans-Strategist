"""Isometric map <-> screenshot pixels.
The user clicks the 4 corners of the base's grass build area (top, right, bottom, left).
Tile coords (u, v): u runs top->right edge, v runs top->left edge, both 0..44."""
import math

import numpy as np

from .gamedata import N


class MapGrid:
    def __init__(self, top, right, bottom, left):
        self.top, self.right, self.bottom, self.left = map(np.asarray, (top, right, bottom, left))
        # least-squares affine fit through all 4 corners (robust to imprecise clicks)
        src = np.array([[0, 0, 1], [N, 0, 1], [N, N, 1], [0, N, 1]], dtype=float)
        dst = np.array([self.top, self.right, self.bottom, self.left], dtype=float)
        self.A, *_ = np.linalg.lstsq(src, dst, rcond=None)      # 3x2: [u v 1] @ A = [x y]
        M = np.vstack([self.A.T, [0, 0, 1]])                      # 3x3
        self.Minv = np.linalg.inv(M)

    def to_px(self, u, v):
        x, y = np.array([u, v, 1.0]) @ self.A
        return float(x), float(y)

    def to_tile(self, x, y):
        u, v, _ = self.Minv @ np.array([x, y, 1.0])
        return float(u), float(v)

    def ring(self, u, v, r, n=72):
        """Points of a range circle (in tile space) as screen pixels: an ellipse on screen."""
        return [self.to_px(u + r * math.cos(2 * math.pi * k / n), v + r * math.sin(2 * math.pi * k / n))
                for k in range(n)]

    def fit_error_px(self):
        """How far the clicked corners are from a perfect parallelogram (calibration quality)."""
        pred = [self.to_px(0, 0), self.to_px(N, 0), self.to_px(N, N), self.to_px(0, N)]
        act = [self.top, self.right, self.bottom, self.left]
        return max(math.dist(p, a) for p, a in zip(pred, act))


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])
