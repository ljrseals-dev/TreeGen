#!/usr/bin/env python3
"""TreeGen PTT1  ->  Unreal-ready FBX + PNG textures (+ manifest entry).

Library use:  convert_tree(name, {0: "oak_game.ptt", 1: "oak_mobile.ptt"}, out_dir)
Needs: numpy, Pillow.   No Blender and no FBX SDK required.

Conventions (see README):
  * PTT1 is Y-up, metres, right-handed (three.js).  The FBX is written Y-up in centimetres;
    Unreal's importer converts the axes, so the tree stands upright at the right size.
  * PTT1 texture rows start at v=0.  PNGs are saved as-is (row 0 = top) and the FBX V coordinate
    is written as 1-v, which Unreal flips back on import, so every texel lands where it did in the source.
    Normal maps keep their green channel for the same reason (see README, "Normal maps").
  * Vertex colour = TreeGen tint / TINT_SCALE (8-bit vertex colours cannot hold values above 1);
    the master material multiplies it back by TINT_SCALE.
"""
import json, os, re, sys, unicodedata
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ptt import read_ptt
import fbxwriter

TINT_SCALE = 2.0
CUTOFF = 0.43          # alpha clip used by TreeGen's own Blender material


def sanitize(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")
    return s or "Tree"


def _unit(n):
    n = n.astype(np.float64)
    l = np.linalg.norm(n, axis=1, keepdims=True)
    bad = (l[:, 0] < 1e-8)
    n[bad] = (0.0, 1.0, 0.0)
    l[bad] = 1.0
    n = n / l
    return n.astype(np.float32).astype(np.float64)   # float32 precision compresses far better


def merge_parts(parts):
    V, N, UV, C, T, M = [], [], [], [], [], []
    off = 0
    for slot, p in enumerate(parts):
        n = len(p["pos"])
        V.append((p["pos"].astype(np.float32) * np.float32(100.0)).astype(np.float64))   # m -> cm
        N.append(_unit(p["nor"]))
        uv = p["uv"].astype(np.float32).astype(np.float64)
        uv[:, 1] = 1.0 - uv[:, 1]
        UV.append(uv)
        c = np.clip(p["tint"].astype(np.float32) / np.float32(TINT_SCALE), 0, 1).astype(np.float64)
        C.append(np.concatenate([c, np.ones((n, 1))], axis=1))
        T.append(p["idx"].astype(np.int64) + off)
        M.append(np.full(len(p["idx"]), slot, np.int32))
        off += n
    return (np.concatenate(V), np.concatenate(N), np.concatenate(UV), np.concatenate(C),
            np.concatenate(T).astype(np.int32), np.concatenate(M))


def trunk_hull(parts, name, recipe_radius=None, sides=12):
    """Convex prism around the trunk base (cm) for a UCX_ collision shape.
    Radius = median distance of bark vertices in the 0.4-0.8 m band from the base centre, capped at
    1.6 x the recipe's trunk radius so low branches (spruce, fir...) cannot inflate it."""
    bark = next((p for p in parts if p["name"] == "bark"), parts[0])
    P = bark["pos"].astype(np.float64)
    height = float(max(p["pos"][:, 1].max() for p in parts))
    base = P[P[:, 1] < 0.12]
    if len(base) < 6:
        base = P[P[:, 1] < max(0.5, P[:, 1].min() + 0.3)]
    if len(base) < 3:
        return None
    cx, cz = float(base[:, 0].mean()), float(base[:, 2].mean())
    band = P[(P[:, 1] > 0.4) & (P[:, 1] < 0.8)]
    if len(band) >= 8:
        r = float(np.median(np.hypot(band[:, 0] - cx, band[:, 2] - cz)))
    else:
        r = float(recipe_radius or 0.3)
    if recipe_radius:
        r = min(r, 1.6 * float(recipe_radius))
    r = float(np.clip(r, 0.05, 6.0))
    top = float(np.clip(height * 0.3, 1.0, 3.0))
    a = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    ring = np.stack([cx + r * np.cos(a), np.zeros(sides), cz + r * np.sin(a)], 1)
    ringt = ring.copy(); ringt[:, 1] = top
    V = np.concatenate([ring, ringt, [[cx, 0, cz]], [[cx, top, cz]]]) * 100.0
    bc, tc = 2 * sides, 2 * sides + 1
    tris = []
    for i in range(sides):
        j = (i + 1) % sides
        tris += [(i, sides + j, j), (i, sides + i, sides + j)]      # outward sides
        tris += [(bc, i, j), (tc, sides + j, sides + i)]            # caps (outward)
    return (name, V, np.array(tris, np.int32)), dict(radius_cm=round(r * 100, 1), height_cm=round(top * 100, 1))


def save_textures(parts, name, tex_dir):
    os.makedirs(tex_dir, exist_ok=True)
    info = {}
    for p in parts:
        alb, nrm, orm = p["maps"]
        pn = p["name"]
        masked = bool(alb[..., 3].min() < 255)
        files = {}
        for key, arr, keep_alpha in (("BC", alb, masked), ("N", nrm, False),
                                      ("ORM", orm, bool(orm[..., 3].min() != orm[..., 3].max()))):
            fn = "T_%s_%s_%s.png" % (name, pn.capitalize(), key)
            img = Image.fromarray(np.ascontiguousarray(arr if keep_alpha else arr[..., :3]))
            img.save(os.path.join(tex_dir, fn), optimize=True, compress_level=9)
            files[key] = fn
        info[pn] = dict(textures=files, masked=masked, size=[int(alb.shape[1]), int(alb.shape[0])])
    return info


def convert_tree(name, lod_files, out_dir, species=None, collision=True, verbose=True):
    """lod_files: {lod_index: path_to_ptt}. Writes <out_dir>/<name>/..., returns manifest dict."""
    asset = sanitize(name)
    tdir = os.path.join(out_dir, asset)
    os.makedirs(tdir, exist_ok=True)
    manifest = dict(name=name, asset=asset, species=species or name, lods=[])
    first = True
    for lod in sorted(lod_files):
        info, parts = read_ptt(lod_files[lod])
        parts = sorted(parts, key=lambda p: (p["name"] != "bark", p["name"]))   # bark first
        if first:
            tex = save_textures(parts, asset, os.path.join(tdir, "Textures"))
            manifest["parts"] = tex
            manifest["recipe"] = info["recipe"]
            allp = np.concatenate([p["pos"] for p in parts])
            manifest["bounds_m"] = dict(min=[round(float(x), 3) for x in allp.min(0)],
                                        max=[round(float(x), 3) for x in allp.max(0)])
            manifest["height_m"] = round(float(allp[:, 1].max()), 2)
            manifest["crown_diameter_m"] = round(float(max(np.ptp(allp[:, 0]), np.ptp(allp[:, 2]))), 2)
        V, N, UV, COL, T, M = merge_parts(parts)
        mats = [("%s_%s" % (asset, p["name"].capitalize()), (0.4, 0.4, 0.4)) for p in parts]
        hulls = []
        if first and collision:
            h = trunk_hull(parts, "UCX_SM_%s_01" % asset, info["recipe"].get("radius"))
            if h:
                hulls.append(h[0]); manifest["collision"] = h[1]
        fbx = "SM_%s_LOD%d.fbx" % (asset, lod)
        fbxwriter.build(os.path.join(tdir, fbx), "SM_%s" % asset, V, T, N, UV, COL, M, mats, hulls)
        manifest["lods"].append(dict(lod=lod, profile=info["profile"], file=fbx, triangles=int(len(T)),
                                     vertices=int(len(V)), bytes=os.path.getsize(os.path.join(tdir, fbx))))
        if verbose:
            print("  LOD%d %-8s %7d tris %7d verts  %.2f MB" % (lod, info["profile"], len(T), len(V),
                  os.path.getsize(os.path.join(tdir, fbx)) / 1e6))
        first = False
    manifest["material_slots"] = ["%s_%s" % (asset, p["name"].capitalize()) for p in parts]
    json.dump(manifest, open(os.path.join(tdir, "tree.json"), "w"), indent=1)
    return manifest


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name"); ap.add_argument("out")
    ap.add_argument("ptt", nargs="+", help="PTT1 files, LOD0 first")
    a = ap.parse_args()
    m = convert_tree(a.name, {i: f for i, f in enumerate(a.ptt)}, a.out)
    print(json.dumps(m, indent=1)[:400])
