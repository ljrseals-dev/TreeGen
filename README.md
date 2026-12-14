# TreeGen trees for Unreal Engine

36 trees made with the TreeGen generator from `TreeGen-Blender.zip` and repackaged for Unreal Engine 5:
FBX static meshes (two LODs and a trunk collision shape each), 512x512 PBR textures, and an editor script that
builds the materials and imports everything for you.

LOD0 is TreeGen's **game** profile, LOD1 is its **mobile** profile.

## What is in the three zips

Extract all three into the same place (they share the folder name `TreeGen-Unreal`; merge when asked).
Zip 1 also holds the scripts and the generator; zips 2 and 3 only add trees.

```
TreeGen-Unreal/
  README.md
  Preview/contact_sheet.png          rough software render of all 36 trees (not an Unreal screenshot)
  Scripts/TreeGen_ImportToUnreal.py  run this inside Unreal
  Scripts/make_trees.py (+ helpers)  makes more trees; needs Node.js and Python
  generator/                         the TreeGen generator you uploaded (MIT licence included)
  Trees/<Tree>/
    SM_<Tree>_LOD0.fbx               mesh + UCX_ trunk collision
    SM_<Tree>_LOD1.fbx               lower-detail mesh
    Textures/T_<Tree>_<Bark|Leaf>_<BC|N|ORM>.png
    tree.json                        what the import script reads
```

## Quick start

1. In Unreal: **Edit > Plugins**, enable *Python Editor Script Plugin* and *Editor Scripting Utilities*, restart.
2. Run `Scripts/TreeGen_ImportToUnreal.py`: main menu **Execute Python Script...** (under Tools or File, depending on the
   version), or in the Output Log type `py "C:/path/to/TreeGen-Unreal/Scripts/TreeGen_ImportToUnreal.py"`.
3. Everything lands in the Content Browser under `/Game/TreeGen/<Tree>/` (mesh, `Textures/`, `Materials/`), with two
   shared master materials in `/Game/TreeGen/Materials/`.

For a first test set `ONLY = ["English_Oak"]` and `SPAWN_ROW = True` at the top of the script; it then drops the tree into
the open level. Other switches there: `ENABLE_NANITE`, `DEST_ROOT`, `LOD1_SCREEN_SIZE`, `REBUILD_MASTER_MATERIALS`.
Problems are logged with a `[TreeGen]` prefix in the Output Log, and the script carries on with the next step or tree.

## Importing by hand

- **FBX**: Static Mesh, *Import Materials* off, *Import Textures* off, *Combine Meshes* on, *Generate Lightmap UVs* off,
  *Normal Import Method* = Import Normals, *Normal Generation* = MikkTSpace, *Vertex Color Import Option* = Replace.
  LOD1: Static Mesh Editor > LOD Settings > Import LOD Level.
- **Textures**: `_BC` default (sRGB). `_N` compression Normalmap, sRGB off. `_ORM` compression Masks, sRGB off.
- **Materials**: Base Color = `BC.rgb x VertexColor.rgb x 2`. Normal = `N`. Ambient Occlusion / Roughness / Metallic =
  ORM red / green / blue. Leaf material also: Blend Mode Masked, clip value 0.43, Opacity Mask = `BC.alpha`,
  Two Sided, shading model Two Sided Foliage (Subsurface Color = the base colour).

## Conventions

- FBX is in centimetres and Y-up (Maya style); Unreal's importer converts the axes. Trunk base is at the origin.
- Vertex colour is TreeGen's per-vertex tint divided by 2, because 8-bit vertex colours cannot hold values above 1.
  The master materials multiply it back with the `TintScale` parameter (2.0).
- Texture rows and FBX V coordinates are set up so every texel lands where it does in TreeGen. The normal maps are
  therefore left exactly as TreeGen wrote them. **If the bark relief looks inverted, tick *Flip Green Channel* on the
  `_N` textures.**
- ORM maps: red = ambient occlusion, green = roughness, blue = metallic.
- Collision: `UCX_SM_<Tree>_01` is a 12-sided convex prism around the lower trunk (up to 3 m high).

## The trees

**Temperate broadleaf (part 1)**

| Tree | Height | LOD0 tris | LOD1 tris | Trunk collision |
|---|---|---|---|---|
| American Sycamore | 25.2 m | 23,432 | 6,828 | r 40 cm |
| English Oak | 10.1 m | 39,006 | 11,488 | r 42 cm |
| European Beech | 18.5 m | 31,282 | 9,324 | r 27 cm |
| Ginkgo | 15.5 m | 28,954 | 8,428 | r 24 cm |
| Lombardy | 17.5 m | 21,458 | 5,920 | r 27 cm |
| Quaking Aspen | 16.2 m | 21,158 | 6,012 | r 20 cm |
| Red Maple | 9.8 m | 16,256 | 4,482 | r 31 cm |
| Silver Birch | 14.3 m | 15,164 | 3,958 | r 20 cm |
| Sugar Maple | 20.7 m | 30,856 | 9,004 | r 26 cm |
| Sweet Chestnut | 15.8 m | 27,056 | 8,016 | r 64 cm |
| Weeping Willow | 11.8 m | 35,752 | 8,430 | r 52 cm |

**Conifers (part 2)**

| Tree | Height | LOD0 tris | LOD1 tris | Trunk collision |
|---|---|---|---|---|
| Atlas Cedar | 16.6 m | 33,734 | 9,496 | r 23 cm |
| Bald Cypress | 18.4 m | 44,412 | 12,940 | r 82 cm |
| Blue Spruce | 14.2 m | 33,110 | 8,790 | r 45 cm |
| Coast Redwood | 29.2 m | 46,002 | 12,840 | r 34 cm |
| Douglas Fir | 30.0 m | 25,262 | 6,562 | r 35 cm |
| European Larch | 20.8 m | 35,240 | 10,306 | r 21 cm |
| Italian Cypress | 15.3 m | 44,350 | 13,108 | r 20 cm |
| Monkey Puzzle | 13.6 m | 17,970 | 6,262 | r 31 cm |
| Norway Spruce | 23.5 m | 27,842 | 7,408 | r 41 cm |
| Scots Pine | 16.4 m | 26,048 | 7,180 | r 24 cm |

**Flowering, tropical and dry-climate (part 3)**

| Tree | Height | LOD0 tris | LOD1 tris | Trunk collision |
|---|---|---|---|---|
| African Baobab | 13.0 m | 11,460 | 3,134 | r 141 cm |
| Canary Island Date Palm | 11.7 m | 8,300 | 2,804 | r 57 cm |
| Cherry Bloom | 7.5 m | 17,506 | 4,966 | r 31 cm |
| Coconut Palm | 12.6 m | 4,174 | 1,324 | r 30 cm |
| Eastern Redbud | 6.7 m | 29,966 | 9,814 | r 23 cm |
| Flat-top Acacia | 9.3 m | 15,846 | 4,264 | r 37 cm |
| Jacaranda | 10.9 m | 19,056 | 5,568 | r 30 cm |
| Japanese Maple | 5.1 m | 16,964 | 4,762 | r 19 cm |
| Joshua Tree | 7.0 m | 4,148 | 1,418 | r 21 cm |
| Mediterranean Olive | 5.8 m | 21,862 | 6,596 | r 42 cm |
| Moreton Bay Fig | 16.7 m | 31,672 | 9,540 | r 81 cm |
| Rainbow Eucalyptus | 28.6 m | 18,306 | 5,280 | r 36 cm |
| River Red Gum | 17.6 m | 12,270 | 3,228 | r 25 cm |
| Royal Poinciana | 9.3 m | 24,804 | 7,254 | r 38 cm |
| Southern Magnolia | 15.2 m | 26,808 | 7,584 | r 35 cm |

## Making more trees

Needs Node.js 18+, Python 3.9+ and `pip install numpy pillow`. From the `TreeGen-Unreal` folder:

```
python Scripts/make_trees.py --list                          # every species the generator knows (896: shrubs, grasses, flowers too)
python Scripts/make_trees.py "Black Oak" "Kauri"             # new trees land in ./Trees, ready for the import script
python Scripts/make_trees.py "English Oak" --seed 7 --suffix " v2"        # another random oak, saved as English_Oak_v2
python Scripts/make_trees.py "English Oak" --lod0 balanced --lod1 game --out TreesHD   # full-detail LOD0 (about 216k triangles)
python Scripts/make_trees.py --ptt MyTree.ptt --name "My Tree"            # convert a .ptt you already have
```

Point `TREES_DIR` at the new folder in the import script (or just keep `Trees/`).

## Honest notes

- I could not run Unreal Engine where this was built. The FBX files were read back with a separate parser and match
  the source meshes exactly, the generated trees were rendered to check shape and texture mapping, and the import
  script's logic was dry-run against a stub, but **your first import is the real test.** If something fails, the
  Output Log line starting `[TreeGen]` says which step; the "Importing by hand" settings above cover every step.
- No wind. The generator's `.ptt` output carries no wind data (that only exists in TreeGen Studio's `.treegen` format,
  which needs the Studio app), so these are static trees.
- Leaves are alpha-masked cards, 512x512 textures, one material set per tree.

## Licence

The generator is MIT licensed (`generator/LICENSE`, `generator/NOTICE.txt`). The scripts here were written for this
pack. The trees you generate are yours to use.
