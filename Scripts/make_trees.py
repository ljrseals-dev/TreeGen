#!/usr/bin/env python3
"""Generate TreeGen trees and package them for Unreal Engine.

    python make_trees.py "English Oak" "Scots Pine"            # make these species
    python make_trees.py --default-set                          # the bundled starter forest
    python make_trees.py --list                                 # every species the generator knows
    python make_trees.py "English Oak" --seed 7 --suffix " v2"   # another random oak, saved as English_Oak_v2
    python make_trees.py "English Oak" --lod0 balanced --lod1 game --out TreesHD   # full-detail LOD0 (e.g. for Nanite)
    python make_trees.py --ptt Oak.ptt --name "My Oak"          # convert a PTT1 you already have

Needs: Node.js 18+ (runs generator/generator.cjs), Python 3.9+, numpy, Pillow.
Output (default ./Trees):  <Tree>/SM_<Tree>_LOD0.fbx, _LOD1.fbx, Textures/*.png  and tree_manifest.json
"""
import argparse, json, os, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ptt2unreal as u
from ptt import read_ptt

DEFAULT_SET = [
    "English Oak", "European Beech", "Sugar Maple", "Red Maple", "American Sycamore", "Silver Birch",
    "Quaking Aspen", "Weeping Willow", "Ginkgo", "Sweet Chestnut", "Lombardy",
    "Scots Pine", "Norway Spruce", "Blue Spruce", "Douglas Fir", "Coast Redwood", "Italian Cypress",
    "Atlas Cedar", "European Larch", "Bald Cypress", "Monkey Puzzle",
    "Cherry Bloom", "Jacaranda", "Japanese Maple", "Royal Poinciana", "Eastern Redbud", "Southern Magnolia",
    "Coconut Palm", "Canary Island Date Palm", "African Baobab", "Flat-top Acacia", "Joshua Tree",
    "Mediterranean Olive", "Moreton Bay Fig", "River Red Gum", "Rainbow Eucalyptus",
]


def find_generator():
    for c in (os.path.join(HERE, "..", "generator", "generator.cjs"), os.path.join(HERE, "generator.cjs"),
              os.path.join(HERE, "..", "dist", "blender", "generator.cjs")):
        if os.path.exists(c):
            return os.path.abspath(c)
    sys.exit("generator.cjs not found - pass --generator /path/to/generator.cjs")


def run_generator(gen, species, profile, out_ptt, seed=None, extra=None):
    recipe = {"species": species, "profile": profile}
    if seed is not None:
        recipe["seed"] = seed
    recipe.update(extra or {})
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(recipe, f)
        rp = f.name
    try:
        r = subprocess.run(["node", gen, out_ptt, rp], capture_output=True, text=True, timeout=600)
    finally:
        os.unlink(rp)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip() or "generator failed")


def contact_sheet(items, path, cell=300, cols=6):
    from PIL import Image, ImageDraw
    rows = (len(items) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows * (cell + 22)), (226, 233, 240))
    d = ImageDraw.Draw(sheet)
    for i, (label, img) in enumerate(items):
        x, y = (i % cols) * cell, (i // cols) * (cell + 22)
        sheet.paste(img.resize((cell, cell)), (x, y))
        d.text((x + 8, y + cell + 4), label, fill=(30, 40, 50))
    sheet.save(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("species", nargs="*", help='species names, e.g. "English Oak"')
    ap.add_argument("--out", default="Trees")
    ap.add_argument("--generator", default=None)
    ap.add_argument("--lod0", default="game", help="profile for LOD0: game | balanced | full | closeup | mobile")
    ap.add_argument("--lod1", default="mobile", help="profile for LOD1 ('' = no second LOD)")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--suffix", default="", help='appended to the asset name, e.g. --seed 7 --suffix " v2"')
    ap.add_argument("--no-collision", action="store_true")
    ap.add_argument("--previews", action="store_true", help="write a quick preview PNG per tree + contact sheet")
    ap.add_argument("--default-set", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--ptt", nargs="+", help="convert existing PTT1 file(s): LOD0 first")
    ap.add_argument("--name", default=None, help="asset name for --ptt")
    a = ap.parse_args()

    if a.ptt:
        name = a.name or os.path.splitext(os.path.basename(a.ptt[0]))[0]
        m = u.convert_tree(name, {i: f for i, f in enumerate(a.ptt)}, a.out, collision=not a.no_collision)
        _merge_manifest(a.out, [m]); return
    gen = a.generator or find_generator()
    if a.list:
        tmp = tempfile.mktemp(suffix=".json")
        subprocess.run(["node", gen, "--catalog", tmp], check=True)
        names = json.load(open(tmp)); os.unlink(tmp)
        print("\n".join(names)); print("\n%d species (trees, shrubs, grasses, flowers, ferns, crops...)" % len(names)); return
    names = list(DEFAULT_SET) if a.default_set else a.species
    if not names:
        ap.error("give species names, --default-set, --list or --ptt")
    os.makedirs(a.out, exist_ok=True)
    results, previews, failed = [], [], []
    t0 = time.time()
    for k, sp in enumerate(names, 1):
        print("[%d/%d] %s" % (k, len(names), sp), flush=True)
        try:
            with tempfile.TemporaryDirectory() as td:
                files, profiles = {}, [a.lod0] + ([a.lod1] if a.lod1 else [])
                for lod, prof in enumerate(profiles):
                    p = os.path.join(td, "lod%d.ptt" % lod)
                    try:
                        run_generator(gen, sp, prof, p, a.seed)
                    except RuntimeError:
                        if lod == 0: raise
                        print("  (no %s level for this species; skipping LOD%d)" % (prof, lod)); continue
                    files[lod] = p
                m = u.convert_tree(sp + a.suffix, files, a.out, species=sp, collision=not a.no_collision)
                if a.previews:
                    from preview import render
                    _, parts = read_ptt(files[0])
                    os.makedirs(os.path.join(a.out, "_previews"), exist_ok=True)
                    img = render(parts, 360)
                    img.save(os.path.join(a.out, "_previews", m["asset"] + ".png"))
                    previews.append((sp, img))
            results.append(m)
        except Exception as e:
            print("  FAILED: %s" % e); failed.append((sp, str(e)))
    _merge_manifest(a.out, results)
    if previews:
        contact_sheet(previews, os.path.join(a.out, "_previews", "contact_sheet.png"))
    print("\nDone: %d trees, %d failed, %.0fs" % (len(results), len(failed), time.time() - t0))
    for sp, e in failed: print("  failed:", sp, "-", e)


def _merge_manifest(out, results):
    path = os.path.join(out, "tree_manifest.json")
    cur = {"format": "treegen-unreal-1", "tint_scale": u.TINT_SCALE, "alpha_cutoff": u.CUTOFF, "trees": []}
    if os.path.exists(path):
        cur = json.load(open(path))
    byname = {t["asset"]: t for t in cur["trees"]}
    for m in results:
        byname[m["asset"]] = m
    cur["trees"] = sorted(byname.values(), key=lambda t: t["asset"])
    json.dump(cur, open(path, "w"), indent=1)


if __name__ == "__main__":
    main()
