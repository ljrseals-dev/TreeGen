"""
TreeGen -> Unreal Engine importer  (Unreal Editor Python, UE 5.x)

HOW TO RUN
  1. Edit > Plugins: enable "Python Editor Script Plugin" and "Editor Scripting Utilities", restart the editor.
  2. Main menu > Execute Python Script...  (it sits under Tools or File depending on the engine version) and pick
     this file, or type in the Output Log (Cmd box):   py "C:/path/to/TreeGen-Unreal/Scripts/TreeGen_ImportToUnreal.py"
  3. Trees appear under /Game/TreeGen/<Tree>/  (mesh, Textures/, Materials/).  Drag SM_<Tree> into a level.

WHAT IT DOES (per tree)
  - imports the textures with the right compression/sRGB settings (BC = colour, N = normal, ORM = masks)
  - builds two master materials once (M_TreeGen_Bark: opaque, M_TreeGen_Leaf: masked + two-sided foliage)
  - makes a material instance per tree and part
  - imports SM_<Tree>_LOD0.fbx as a Static Mesh (normals + vertex colour imported, trunk collision from the UCX_ shape)
  - imports SM_<Tree>_LOD1.fbx as LOD 1 and sets the LOD screen sizes
  - assigns the material instances to the slots

Anything that fails is logged with a [TreeGen] prefix in the Output Log and the script carries on with the next step.
"""
import glob
import json
import os

import unreal

# ------------------------------------------------------------------ settings
TREES_DIR = None             # folder that contains the tree folders.  None = the "Trees" folder next to "Scripts"
DEST_ROOT = "/Game/TreeGen"  # where assets are created
ONLY = []                    # e.g. ["English_Oak", "Scots_Pine"]  - empty = every tree found
ENABLE_NANITE = False        # also build Nanite data for LOD0 (UE 5.x; masked foliage is slower in Nanite)
SPAWN_ROW = False            # place every imported tree in the open level, in a row (handy for a first look)
REBUILD_MASTER_MATERIALS = False   # True = delete and rebuild M_TreeGen_Bark / M_TreeGen_Leaf
LOD1_SCREEN_SIZE = 0.20      # LOD1 takes over below this screen size
ALPHA_CLIP = 0.43            # leaf cut-out threshold (same value TreeGen's own Blender material uses)
TINT_SCALE = 2.0             # vertex colour holds TreeGen tint / 2 (8-bit colours cannot exceed 1); must match the converter
# ------------------------------------------------------------------------------------------------

EAL = unreal.EditorAssetLibrary
MEL = unreal.MaterialEditingLibrary
ATOOLS = unreal.AssetToolsHelpers.get_asset_tools()


def log(msg):
    unreal.log("[TreeGen] " + str(msg))


def warn(msg):
    unreal.log_warning("[TreeGen] " + str(msg))


def try_set(obj, prop, value):
    try:
        obj.set_editor_property(prop, value)
        return True
    except Exception as exc:  # property names differ a little between engine versions
        warn("could not set %s (%s)" % (prop, exc))
        return False


def here():
    try:
        return os.path.dirname(os.path.abspath(__file__))
    except NameError:
        return os.getcwd()


def find_trees_dir():
    cands = []
    if TREES_DIR:
        cands.append(TREES_DIR)
    h = here()
    cands += [os.path.join(h, "..", "Trees"), os.path.join(h, "Trees"), os.path.join(os.getcwd(), "Trees")]
    for c in cands:
        c = os.path.abspath(c)
        if os.path.isdir(c) and glob.glob(os.path.join(c, "*", "tree.json")):
            return c
    raise RuntimeError("Trees folder not found (looked for <folder>/*/tree.json). Set TREES_DIR at the top of this script.")


def load_trees(tdir):
    out = []
    for jf in sorted(glob.glob(os.path.join(tdir, "*", "tree.json"))):
        t = json.load(open(jf))
        t["_dir"] = os.path.dirname(jf)
        if ONLY and t["asset"] not in ONLY:
            continue
        out.append(t)
    return out


def ensure_dir(path):
    if not EAL.does_directory_exist(path):
        EAL.make_directory(path)


# ------------------------------------------------------------------ textures
def import_textures(tree, dest_dir):
    """Returns {part: {"BC": asset_path, "N": ..., "ORM": ...}}"""
    ensure_dir(dest_dir)
    tasks, paths = [], {}
    for part, pinfo in tree["parts"].items():
        paths[part] = {}
        for key, fn in pinfo["textures"].items():
            name = os.path.splitext(fn)[0]
            t = unreal.AssetImportTask()
            t.set_editor_property("filename", os.path.join(tree["_dir"], "Textures", fn))
            t.set_editor_property("destination_path", dest_dir)
            t.set_editor_property("destination_name", name)
            t.set_editor_property("automated", True)
            t.set_editor_property("replace_existing", True)
            t.set_editor_property("save", False)
            tasks.append(t)
            paths[part][key] = "%s/%s" % (dest_dir, name)
    ATOOLS.import_asset_tasks(tasks)
    for part, keys in paths.items():
        for key, path in keys.items():
            tex = EAL.load_asset(path)
            if tex is None:
                warn("texture did not import: " + path)
                continue
            if key == "N":      # PNG kept as exported: green channel already matches Unreal's convention (see README)
                try_set(tex, "compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
                try_set(tex, "srgb", False)
                try_set(tex, "flip_green_channel", False)
            elif key == "ORM":  # R = ambient occlusion, G = roughness, B = metallic
                try_set(tex, "compression_settings", unreal.TextureCompressionSettings.TC_MASKS)
                try_set(tex, "srgb", False)
            else:
                try_set(tex, "srgb", True)
            EAL.save_loaded_asset(tex)
    return paths


# ------------------------------------------------------------------ materials
def build_master(name, masked, default_paths):
    folder = DEST_ROOT + "/Materials"
    ensure_dir(folder)
    full = "%s/%s" % (folder, name)
    if EAL.does_asset_exist(full):
        if not REBUILD_MASTER_MATERIALS:
            return EAL.load_asset(full)
        EAL.delete_asset(full)
    mat = ATOOLS.create_asset(name, folder, unreal.Material, unreal.MaterialFactoryNew())

    def node(cls, x, y):
        return MEL.create_material_expression(mat, cls, x, y)

    def tex_param(pname, key, sampler, x, y):
        n = node(unreal.MaterialExpressionTextureSampleParameter2D, x, y)
        n.set_editor_property("parameter_name", pname)
        n.set_editor_property("sampler_type", sampler)
        t = EAL.load_asset(default_paths[key])
        if t is not None:       # a default texture keeps the master compilable; instances override it
            n.set_editor_property("texture", t)
        return n

    bc = tex_param("BaseColor", "BC", unreal.MaterialSamplerType.SAMPLERTYPE_COLOR, -900, -350)
    nm = tex_param("Normal", "N", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL, -900, 0)
    orm = tex_param("ORM", "ORM", unreal.MaterialSamplerType.SAMPLERTYPE_MASKS, -900, 350)
    vcol = node(unreal.MaterialExpressionVertexColor, -900, -650)
    scale = node(unreal.MaterialExpressionScalarParameter, -900, -520)
    scale.set_editor_property("parameter_name", "TintScale")
    scale.set_editor_property("default_value", TINT_SCALE)
    m1 = node(unreal.MaterialExpressionMultiply, -520, -420)
    m2 = node(unreal.MaterialExpressionMultiply, -330, -420)

    MEL.connect_material_expressions(bc, "RGB", m1, "A")
    MEL.connect_material_expressions(vcol, "RGB", m1, "B")
    MEL.connect_material_expressions(m1, "", m2, "A")
    MEL.connect_material_expressions(scale, "", m2, "B")
    MEL.connect_material_property(m2, "", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.connect_material_property(nm, "RGB", unreal.MaterialProperty.MP_NORMAL)
    MEL.connect_material_property(orm, "R", unreal.MaterialProperty.MP_AMBIENT_OCCLUSION)
    MEL.connect_material_property(orm, "G", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.connect_material_property(orm, "B", unreal.MaterialProperty.MP_METALLIC)
    if masked:
        MEL.connect_material_property(bc, "A", unreal.MaterialProperty.MP_OPACITY_MASK)
        MEL.connect_material_property(m2, "", unreal.MaterialProperty.MP_SUBSURFACE_COLOR)
        try_set(mat, "blend_mode", unreal.BlendMode.BLEND_MASKED)
        try_set(mat, "opacity_mask_clip_value", ALPHA_CLIP)
        try_set(mat, "two_sided", True)
        try_set(mat, "shading_model", unreal.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE)
    try_set(mat, "used_with_instanced_static_meshes", True)   # foliage painting / instancing
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    log("built master material " + full)
    return mat


def make_instance(name, folder, master, tex_paths):
    full = "%s/%s" % (folder, name)
    if EAL.does_asset_exist(full):
        EAL.delete_asset(full)
    mi = ATOOLS.create_asset(name, folder, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mi.set_editor_property("parent", master)
    for param, key in (("BaseColor", "BC"), ("Normal", "N"), ("ORM", "ORM")):
        tex = EAL.load_asset(tex_paths[key])
        if tex is None or not MEL.set_material_instance_texture_parameter_value(mi, param, tex):
            warn("%s: could not set parameter %s" % (name, param))
    MEL.update_material_instance(mi)
    EAL.save_loaded_asset(mi)
    return mi


# ------------------------------------------------------------------ meshes
def fbx_options():
    o = unreal.FbxImportUI()
    try_set(o, "import_mesh", True)
    try_set(o, "import_textures", False)
    try_set(o, "import_materials", False)
    try_set(o, "import_as_skeletal", False)
    try_set(o, "automated_import_should_detect_type", False)
    try_set(o, "mesh_type_to_import", unreal.FBXImportType.FBXIT_STATIC_MESH)
    sm = o.static_mesh_import_data
    try_set(sm, "combine_meshes", True)
    try_set(sm, "auto_generate_collision", False)       # the trunk collision comes from the UCX_ shape in the FBX
    try_set(sm, "generate_lightmap_u_vs", False)
    try_set(sm, "remove_degenerates", True)
    try_set(sm, "reorder_material_to_fbx_order", True)
    try_set(sm, "normal_import_method", unreal.FBXNormalImportMethod.FBXNIM_IMPORT_NORMALS)
    try_set(sm, "normal_generation_method", unreal.FBXNormalGenerationMethod.MIKK_T_SPACE)
    try_set(sm, "vertex_color_import_option", unreal.VertexColorImportOption.REPLACE)
    try_set(sm, "import_uniform_scale", 1.0)
    try_set(sm, "build_nanite", bool(ENABLE_NANITE))
    return o


def import_lod0(tree, folder):
    lod0 = [l for l in tree["lods"] if l["lod"] == 0][0]
    task = unreal.AssetImportTask()
    task.set_editor_property("filename", os.path.join(tree["_dir"], lod0["file"]))
    task.set_editor_property("destination_path", folder)
    task.set_editor_property("destination_name", "SM_" + tree["asset"])
    task.set_editor_property("automated", True)
    task.set_editor_property("replace_existing", True)
    task.set_editor_property("save", False)
    task.set_editor_property("options", fbx_options())
    ATOOLS.import_asset_tasks([task])
    return EAL.load_asset("%s/SM_%s" % (folder, tree["asset"]))


def mesh_subsystem():
    try:
        return unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    except Exception:
        return None


def import_extra_lods(sm, tree):
    sub = mesh_subsystem()
    libs = [x for x in (sub, getattr(unreal, "EditorStaticMeshLibrary", None)) if x is not None]
    count = 1
    for l in tree["lods"]:
        if l["lod"] == 0:
            continue
        src = os.path.join(tree["_dir"], l["file"])
        ok = False
        for lib in libs:
            try:
                r = lib.import_lod(sm, l["lod"], src)
                if r is not None and int(r) >= 0:
                    ok = True
                    break
            except Exception as exc:
                warn("import_lod via %s failed: %s" % (type(lib).__name__, exc))
        if ok:
            count += 1
        else:
            warn("LOD%d not imported for %s - add it by hand: Static Mesh Editor > LOD Settings > Import LOD Level (%s)"
                 % (l["lod"], tree["asset"], l["file"]))
    if count > 1 and sub is not None:
        try_set(sm, "auto_compute_lod_screen_size", False)
        sizes = [1.0] + [LOD1_SCREEN_SIZE * (0.5 ** i) for i in range(count - 1)]
        try:
            sub.set_lod_screen_sizes(sm, sizes)
        except Exception as exc:
            warn("could not set LOD screen sizes: %s" % exc)
    return count


def assign_materials(sm, tree, instances):
    try:
        slots = sm.get_editor_property("static_materials")
    except Exception as exc:
        warn("cannot read material slots: %s" % exc)
        return
    for i, slot in enumerate(slots):
        sname = str(slot.get_editor_property("material_slot_name")).lower()
        target = None
        for part, mi in instances.items():
            if sname.endswith("_" + part.lower()) or sname == part.lower():
                target = mi
        if target is None and len(instances) == len(slots):   # fall back to FBX slot order (bark first)
            target = list(instances.values())[i]
        if target is not None:
            sm.set_material(i, target)
        else:
            warn("no material instance for slot '%s' on %s" % (sname, tree["asset"]))


def enable_nanite(sm):
    sub = mesh_subsystem()
    try:
        ns = sub.get_nanite_settings(sm)
        ns.enabled = True
        sub.set_nanite_settings(sm, ns, True)
    except Exception as exc:
        warn("could not enable Nanite on %s: %s (tick Enable Nanite Support in the Static Mesh Editor)" % (sm.get_name(), exc))


# ------------------------------------------------------------------ driver
def import_tree(tree, masters):
    asset = tree["asset"]
    folder = "%s/%s" % (DEST_ROOT, asset)
    ensure_dir(folder)
    tex = import_textures(tree, folder + "/Textures")
    for part, pinfo in tree["parts"].items():
        key = "leaf" if pinfo.get("masked") else "bark"
        if key not in masters:
            masters[key] = build_master("M_TreeGen_Leaf" if key == "leaf" else "M_TreeGen_Bark",
                                        key == "leaf", tex[part])
    mi_folder = folder + "/Materials"
    ensure_dir(mi_folder)
    instances = {}
    for part, pinfo in tree["parts"].items():
        master = masters["leaf" if pinfo.get("masked") else "bark"]
        instances[part] = make_instance("MI_%s_%s" % (asset, part.capitalize()), mi_folder, master, tex[part])
    sm = import_lod0(tree, folder)
    if sm is None:
        raise RuntimeError("FBX import produced no static mesh (see the Output Log for the importer's message)")
    lods = import_extra_lods(sm, tree)
    assign_materials(sm, tree, instances)
    if ENABLE_NANITE:
        enable_nanite(sm)
    EAL.save_loaded_asset(sm)
    log("%s: %d LOD(s), %d material instance(s)" % (asset, lods, len(instances)))
    return sm


def spawn_row(imported):
    x = 0.0
    for tree, sm in imported:
        width = max(600.0, float(tree.get("crown_diameter_m", 6.0)) * 100.0)
        x += width * 0.5
        loc = unreal.Vector(x, 0.0, 0.0)
        try:
            actor = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).spawn_actor_from_object(sm, loc)
        except Exception:
            actor = unreal.EditorLevelLibrary.spawn_actor_from_object(sm, loc)
        if actor:
            actor.set_actor_label(tree["asset"])
        x += width * 0.5 + 200.0


def main():
    tdir = find_trees_dir()
    trees = load_trees(tdir)
    if not trees:
        raise RuntimeError("no trees found in " + tdir)
    log("importing %d tree(s) from %s into %s" % (len(trees), tdir, DEST_ROOT))
    masters, imported, failed = {}, [], []
    with unreal.ScopedSlowTask(len(trees), "Importing TreeGen trees") as slow:
        slow.make_dialog(True)
        for tree in trees:
            if slow.should_cancel():
                break
            slow.enter_progress_frame(1, tree["name"])
            try:
                imported.append((tree, import_tree(tree, masters)))
            except Exception as exc:
                failed.append(tree["asset"])
                unreal.log_error("[TreeGen] %s failed: %s" % (tree["asset"], exc))
    if SPAWN_ROW and imported:
        spawn_row(imported)
    log("done: %d imported, %d failed%s" % (len(imported), len(failed), (" (" + ", ".join(failed) + ")") if failed else ""))


main()
