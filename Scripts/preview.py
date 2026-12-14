"""Tiny numpy point-splat preview renderer (sanity check only, not a real rasteriser)."""
import numpy as np
from PIL import Image

def _sample(tex, uv, wrap=True):
    h, w = tex.shape[:2]
    u = uv[:, 0] % 1.0 if wrap else np.clip(uv[:, 0], 0, 1)
    v = uv[:, 1] % 1.0 if wrap else np.clip(uv[:, 1], 0, 1)
    x = np.minimum((u * w).astype(np.int64), w - 1)
    y = np.minimum((v * h).astype(np.int64), h - 1)
    return tex[y, x]

def render(parts, size=420, yaw=35.0, pitch=12.0, bg=(226, 233, 240), cut=0.43, light=(0.5, 0.8, 0.35)):
    ya, pa = np.radians(yaw), np.radians(pitch)
    cy, sy, cp, sp = np.cos(ya), np.sin(ya), np.cos(pa), np.sin(pa)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    R = Rx @ Ry
    allp = np.concatenate([p["pos"] for p in parts])
    q = allp @ R.T
    lo, hi = q.min(0), q.max(0)
    ext = max(hi[0] - lo[0], hi[1] - lo[1]) * 1.06
    cx, cyy = (hi[0] + lo[0]) / 2, (hi[1] + lo[1]) / 2
    L = np.array(light, float); L /= np.linalg.norm(L)
    pts_x, pts_y, pts_z, cols = [], [], [], []
    lat = [(i / 3, j / 3) for i in range(4) for j in range(4 - i)]
    for p in parts:
        tri = p["idx"]
        A, B, C = (p["pos"][tri[:, k]] for k in range(3))
        n = p["nor"][tri].mean(1); n /= (np.linalg.norm(n, axis=1, keepdims=True) + 1e-9)
        tint = p["tint"][tri].mean(1)
        for (a, b) in lat:
            c = 1 - a - b
            P = A * a + B * b + C * c
            uv = p["uv"][tri[:, 0]] * a + p["uv"][tri[:, 1]] * b + p["uv"][tri[:, 2]] * c
            tex = _sample(p["maps"][0], uv)
            keep = tex[:, 3] / 255.0 > (cut if p["name"] == "leaf" else -1)
            nn = (n @ R.T)
            lam = np.clip(np.abs(n @ L) * 0.8 + 0.25, 0, 1.15)  # two-sided shading
            col = tex[:, :3] / 255.0 * np.clip(tint, 0, 1.5) * lam[:, None]
            Q = (P @ R.T)
            pts_x.append(Q[keep, 0]); pts_y.append(Q[keep, 1]); pts_z.append(Q[keep, 2]); cols.append(col[keep])
    X = np.concatenate(pts_x); Y = np.concatenate(pts_y); Z = np.concatenate(pts_z); Cc = np.concatenate(cols)
    sx = ((X - cx) / ext + 0.5) * size
    sy_ = (1 - ((Y - cyy) / ext + 0.5)) * size
    order = np.argsort(Z)  # far (small z) first, near last wins
    sx, sy_, Cc = sx[order], sy_[order], Cc[order]
    img = np.zeros((size, size, 3), np.float32); img[:] = np.array(bg, np.float32) / 255
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            xi = np.clip((sx + dx).astype(int), 0, size - 1); yi = np.clip((sy_ + dy).astype(int), 0, size - 1)
            img[yi, xi] = Cc
    img = np.clip(img, 0, 1) ** (1 / 2.2)
    return Image.fromarray((img * 255).astype(np.uint8))
