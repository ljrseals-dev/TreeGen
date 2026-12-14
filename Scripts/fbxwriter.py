"""Small binary FBX 7.4 writer for static meshes (positions, normals, UVs, vertex colours,
per-polygon material ids, extra collision hulls).  Structure follows what Blender's
exporter writes (which Unreal imports without trouble); no FBX SDK is needed.
"""
import struct, zlib
import numpy as np

HEAD = b"Kaydara FBX Binary  \x00\x1a\x00"
FOOT_ID = b"\xfa\xbc\xab\x09\xd0\xc8\xd4\x66\xb1\x76\xfb\x83\x1c\xf7\x26\x7e"
FOOT_MAGIC = b"\xf8\x5a\x8c\x6a\xde\xf5\xd9\x7e\xec\xe9\x0c\xe3\x75\x8f\x29\x0b"
VERSION = 7400
SENT = b"\x00" * 13

# ---- typed property helpers -------------------------------------------------
def I(v): return ("I", int(v))
def L(v): return ("L", int(v))
def D(v): return ("D", float(v))
def S(v): return ("S", v if isinstance(v, bytes) else str(v).encode("utf-8"))
def C(v): return ("C", bool(v))
def R(v): return ("R", bytes(v))
def AD(a): return ("d", np.ascontiguousarray(a, dtype="<f8").ravel())
def AI(a): return ("i", np.ascontiguousarray(a, dtype="<i4").ravel())

class Node:
    def __init__(self, name, *props, children=None):
        self.name, self.props, self.children = name, list(props), list(children or [])
    def add(self, n):
        self.children.append(n); return n

def P(name, ptype, label, flags, *vals):
    """A Properties70 entry."""
    out = []
    for v in vals:
        if isinstance(v, bool): out.append(I(int(v)))
        elif isinstance(v, int): out.append(I(v))
        elif isinstance(v, float): out.append(D(v))
        elif isinstance(v, tuple): out.append(v)
        else: out.append(S(v))
    return Node("P", S(name), S(ptype), S(label), S(flags), *out)

def _enc(p):
    t, v = p
    if t == "I": return b"I" + struct.pack("<i", v)
    if t == "L": return b"L" + struct.pack("<q", v)
    if t == "D": return b"D" + struct.pack("<d", v)
    if t == "C": return b"C" + struct.pack("<B", 1 if v else 0)
    if t == "S": return b"S" + struct.pack("<I", len(v)) + v
    if t == "R": return b"R" + struct.pack("<I", len(v)) + v
    if t in ("d", "i"):
        raw = v.tobytes()
        n = len(v)
        if len(raw) >= 128:
            z = zlib.compress(raw, 6)
            if len(z) < len(raw):
                return t.encode() + struct.pack("<III", n, 1, len(z)) + z
        return t.encode() + struct.pack("<III", n, 0, len(raw)) + raw
    raise TypeError(t)

def _write(buf, node, is_last):
    start = len(buf)
    nm = node.name.encode()
    buf += struct.pack("<III", 0, 0, 0)
    buf.append(len(nm)); buf += nm
    ps = len(buf)
    for p in node.props: buf += _enc(p)
    plen = len(buf) - ps
    if node.children:
        for i, c in enumerate(node.children):
            _write(buf, c, i == len(node.children) - 1)
        buf += SENT
    elif not node.props:
        if not is_last: buf += SENT
    struct.pack_into("<III", buf, start, len(buf), len(node.props), plen)

def serialize(top_nodes):
    buf = bytearray(HEAD + struct.pack("<I", VERSION))
    for n in top_nodes: _write(buf, n, False)
    buf += SENT
    buf += FOOT_ID + b"\x00" * 4
    pad = ((len(buf) + 15) & ~15) - len(buf)
    if pad == 0: pad = 16
    buf += b"\x00" * pad
    buf += struct.pack("<I", VERSION)
    buf += b"\x00" * 120 + FOOT_MAGIC
    return bytes(buf)

# ---- scene construction -----------------------------------------------------
def _name(n, cls): return S(n.encode() + b"\x00\x01" + cls.encode())

def _geometry(gid, name, V, tris, N=None, UV=None, COL=None, matid=None):
    g = Node("Geometry", L(gid), _name(name, "Geometry"), S("Mesh"))
    g.add(Node("GeometryVersion", I(124)))
    g.add(Node("Vertices", AD(V)))
    pv = np.asarray(tris, dtype="<i4").copy()
    pv[:, 2] = ~pv[:, 2]                       # last index of each polygon is stored as -(i+1)
    g.add(Node("PolygonVertexIndex", AI(pv)))
    layers = []
    if N is not None:
        e = Node("LayerElementNormal", I(0))
        e.add(Node("Version", I(101))); e.add(Node("Name", S("")))
        e.add(Node("MappingInformationType", S("ByControlPoint")))
        e.add(Node("ReferenceInformationType", S("Direct")))
        e.add(Node("Normals", AD(N)))
        g.add(e); layers.append("LayerElementNormal")
    if matid is not None:
        e = Node("LayerElementMaterial", I(0))
        e.add(Node("Version", I(101))); e.add(Node("Name", S("")))
        e.add(Node("MappingInformationType", S("ByPolygon")))
        e.add(Node("ReferenceInformationType", S("IndexToDirect")))
        e.add(Node("Materials", AI(matid)))
        g.add(e); layers.append("LayerElementMaterial")
    if UV is not None:
        e = Node("LayerElementUV", I(0))
        e.add(Node("Version", I(101))); e.add(Node("Name", S("UVMap")))
        e.add(Node("MappingInformationType", S("ByControlPoint")))
        e.add(Node("ReferenceInformationType", S("Direct")))
        e.add(Node("UV", AD(UV)))
        g.add(e); layers.append("LayerElementUV")
    if COL is not None:
        e = Node("LayerElementColor", I(0))
        e.add(Node("Version", I(101))); e.add(Node("Name", S("TreeTint")))
        e.add(Node("MappingInformationType", S("ByControlPoint")))
        e.add(Node("ReferenceInformationType", S("Direct")))
        e.add(Node("Colors", AD(COL)))
        g.add(e); layers.append("LayerElementColor")
    if layers:
        ly = Node("Layer", I(0)); ly.add(Node("Version", I(100)))
        for t in layers:
            le = Node("LayerElement"); le.add(Node("Type", S(t))); le.add(Node("TypedIndex", I(0)))
            ly.add(le)
        g.add(ly)
    return g

def _model(mid, name):
    m = Node("Model", L(mid), _name(name, "Model"), S("Mesh"))
    m.add(Node("Version", I(232)))
    pr = m.add(Node("Properties70"))
    pr.add(P("InheritType", "enum", "", "", 1))
    pr.add(P("DefaultAttributeIndex", "int", "Integer", "", 0))
    pr.add(P("Lcl Translation", "Lcl Translation", "", "A", 0.0, 0.0, 0.0))
    pr.add(P("Lcl Rotation", "Lcl Rotation", "", "A", 0.0, 0.0, 0.0))
    pr.add(P("Lcl Scaling", "Lcl Scaling", "", "A", 1.0, 1.0, 1.0))
    m.add(Node("Shading", C(True)))
    m.add(Node("Culling", S("CullingOff")))
    return m

def _material(mid, name, rgb):
    m = Node("Material", L(mid), _name(name, "Material"), S(""))
    m.add(Node("Version", I(102)))
    m.add(Node("ShadingModel", S("phong")))
    m.add(Node("MultiLayer", I(0)))
    pr = m.add(Node("Properties70"))
    pr.add(P("EmissiveColor", "Color", "", "A", 0.0, 0.0, 0.0))
    pr.add(P("AmbientColor", "Color", "", "A", 0.2, 0.2, 0.2))
    pr.add(P("DiffuseColor", "Color", "", "A", float(rgb[0]), float(rgb[1]), float(rgb[2])))
    pr.add(P("TransparencyFactor", "Number", "", "A", 0.0))
    pr.add(P("SpecularColor", "Color", "", "A", 0.2, 0.2, 0.2))
    pr.add(P("Shininess", "Number", "", "A", 20.0))
    pr.add(P("Opacity", "Number", "", "A", 1.0))
    pr.add(P("Reflectivity", "Number", "", "A", 0.0))
    return m

def _template(name, props):
    t = Node("PropertyTemplate", S(name))
    pr = t.add(Node("Properties70"))
    for p in props: pr.add(p)
    return t

def build(path, mesh_name, V, tris, N, UV, COL, tri_mat, materials, hulls=()):
    """V,N: (n,3) cm / unit vectors; UV: (n,2) FBX convention (v up); COL: (n,4) rgba;
    tris: (m,3) int; tri_mat: (m,) material slot per triangle; materials: [(name, rgb)];
    hulls: [(name, V, tris)] collision hulls (UCX_ prefix is added by caller)."""
    ids = iter(range(1000000001, 1000000001 + 10000))
    root_id = 0
    geo_id, mod_id = next(ids), next(ids)
    mat_ids = [next(ids) for _ in materials]
    hull_ids = [(next(ids), next(ids)) for _ in hulls]
    n_models = 1 + len(hulls)

    top = []
    ext = Node("FBXHeaderExtension")
    ext.add(Node("FBXHeaderVersion", I(1003)))
    ext.add(Node("FBXVersion", I(VERSION)))
    ts = ext.add(Node("CreationTimeStamp"))
    for k, v in (("Version", 1000), ("Year", 2026), ("Month", 12), ("Day", 13), ("Hour", 12),
                 ("Minute", 0), ("Second", 0), ("Millisecond", 0)):
        ts.add(Node(k, I(v)))
    ext.add(Node("Creator", S("TreeGen PTT1 to FBX converter")))
    si = ext.add(Node("SceneInfo", S(b"SceneInfo\x00\x01GlobalInfo"), S("UserData")))
    si.add(Node("Type", S("UserData"))); si.add(Node("Version", I(100)))
    md = si.add(Node("MetaData"))
    md.add(Node("Version", I(100)))
    for k in ("Title", "Subject", "Author", "Keywords", "Revision", "Comment"):
        md.add(Node(k, S("")))
    pr = si.add(Node("Properties70"))
    pr.add(P("DocumentUrl", "KString", "Url", "", "/tree.fbx"))
    pr.add(P("SrcDocumentUrl", "KString", "Url", "", "/tree.fbx"))
    pr.add(P("Original", "Compound", "", ""))
    pr.add(P("Original|ApplicationVendor", "KString", "", "", "TreeGen"))
    pr.add(P("Original|ApplicationName", "KString", "", "", "TreeGen PTT1 converter"))
    pr.add(P("Original|ApplicationVersion", "KString", "", "", "1.0"))
    pr.add(P("Original|DateTime_GMT", "DateTime", "", "", "01/01/1970 00:00:00.000"))
    pr.add(P("Original|FileName", "KString", "", "", "/tree.fbx"))
    pr.add(P("LastSaved", "Compound", "", ""))
    pr.add(P("LastSaved|ApplicationVendor", "KString", "", "", "TreeGen"))
    pr.add(P("LastSaved|ApplicationName", "KString", "", "", "TreeGen PTT1 converter"))
    pr.add(P("LastSaved|ApplicationVersion", "KString", "", "", "1.0"))
    pr.add(P("LastSaved|DateTime_GMT", "DateTime", "", "", "01/01/1970 00:00:00.000"))
    top.append(ext)
    top.append(Node("FileId", R(b"\x28\xb3\x2a\xeb\xb6\x24\xcc\xc2\xbf\xc8\xb0\x2a\xa9\x2b\xfc\xf1")))
    top.append(Node("CreationTime", S("1970-01-01 10:00:00:000")))
    top.append(Node("Creator", S("TreeGen PTT1 to FBX converter")))

    gs = Node("GlobalSettings"); gs.add(Node("Version", I(1000)))
    pr = gs.add(Node("Properties70"))
    for k, v in (("UpAxis", 1), ("UpAxisSign", 1), ("FrontAxis", 2), ("FrontAxisSign", 1),
                 ("CoordAxis", 0), ("CoordAxisSign", 1), ("OriginalUpAxis", -1), ("OriginalUpAxisSign", 1)):
        pr.add(P(k, "int", "Integer", "", v))
    pr.add(P("UnitScaleFactor", "double", "Number", "", 1.0))
    pr.add(P("OriginalUnitScaleFactor", "double", "Number", "", 1.0))
    pr.add(P("AmbientColor", "ColorRGB", "Color", "", 0.0, 0.0, 0.0))
    pr.add(P("DefaultCamera", "KString", "", "", "Producer Perspective"))
    pr.add(P("TimeMode", "enum", "", "", 11))
    pr.add(P("TimeSpanStart", "KTime", "Time", "", ("L", 0)))
    pr.add(P("TimeSpanStop", "KTime", "Time", "", ("L", 46186158000)))
    pr.add(P("CustomFrameRate", "double", "Number", "", 24.0))
    top.append(gs)

    docs = Node("Documents"); docs.add(Node("Count", I(1)))
    d = docs.add(Node("Document", L(1234567890), S("Scene"), S("Scene")))
    dp = d.add(Node("Properties70"))
    dp.add(P("SourceObject", "object", "", ""))
    dp.add(P("ActiveAnimStackName", "KString", "", "", ""))
    d.add(Node("RootNode", L(0)))
    top.append(docs)
    top.append(Node("References"))

    n_geo = 1 + len(hulls)
    defs = Node("Definitions"); defs.add(Node("Version", I(100)))
    defs.add(Node("Count", I(1 + n_models + n_geo + len(materials))))
    ot = defs.add(Node("ObjectType", S("GlobalSettings"))); ot.add(Node("Count", I(1)))
    ot = defs.add(Node("ObjectType", S("Model"))); ot.add(Node("Count", I(n_models)))
    ot.add(_template("FbxNode", [
        P("QuaternionInterpolate", "enum", "", "", 0),
        P("RotationOrder", "enum", "", "", 0),
        P("InheritType", "enum", "", "", 0),
        P("Lcl Translation", "Lcl Translation", "", "A", 0.0, 0.0, 0.0),
        P("Lcl Rotation", "Lcl Rotation", "", "A", 0.0, 0.0, 0.0),
        P("Lcl Scaling", "Lcl Scaling", "", "A", 1.0, 1.0, 1.0),
        P("Visibility", "Visibility", "", "A", 1.0),
        P("Visibility Inheritance", "Visibility Inheritance", "", "", 1)]))
    ot = defs.add(Node("ObjectType", S("Geometry"))); ot.add(Node("Count", I(n_geo)))
    ot.add(_template("FbxMesh", [
        P("Color", "ColorRGB", "Color", "", 0.8, 0.8, 0.8),
        P("BBoxMin", "Vector3D", "Vector", "", 0.0, 0.0, 0.0),
        P("BBoxMax", "Vector3D", "Vector", "", 0.0, 0.0, 0.0)]))
    ot = defs.add(Node("ObjectType", S("Material"))); ot.add(Node("Count", I(len(materials))))
    ot.add(_template("FbxSurfacePhong", [
        P("ShadingModel", "KString", "", "", "Phong"),
        P("DiffuseColor", "Color", "", "A", 0.8, 0.8, 0.8),
        P("Opacity", "Number", "", "A", 1.0)]))
    top.append(defs)

    objs = Node("Objects")
    objs.add(_geometry(geo_id, mesh_name, V, tris, N, UV, COL, tri_mat))
    for (hg, hm), (hname, hv, ht) in zip(hull_ids, hulls):
        objs.add(_geometry(hg, hname, hv, ht))
    objs.add(_model(mod_id, mesh_name))
    for (hg, hm), (hname, hv, ht) in zip(hull_ids, hulls):
        objs.add(_model(hm, hname))
    for mid, (mname, rgb) in zip(mat_ids, materials):
        objs.add(_material(mid, mname, rgb))
    top.append(objs)

    cn = Node("Connections")
    def oo(c, p): cn.add(Node("C", S("OO"), L(c), L(p)))
    oo(mod_id, root_id); oo(geo_id, mod_id)
    for (hg, hm) in hull_ids:
        oo(hm, root_id); oo(hg, hm)
    for mid in mat_ids: oo(mid, mod_id)
    top.append(cn)

    tk = Node("Takes"); tk.add(Node("Current", S(""))); top.append(tk)
    open(path, "wb").write(serialize(top))

# ---- reader (used only to validate what we write) ---------------------------
def read(path):
    data = open(path, "rb").read()
    assert data.startswith(HEAD), "bad magic"
    ver = struct.unpack_from("<I", data, 23)[0]
    pos = 27

    def rec(p):
        end, nprops, plen = struct.unpack_from("<III", data, p)
        if end == 0:
            return None, p + 13
        nl = data[p + 12]
        name = data[p + 13:p + 13 + nl].decode()
        q = p + 13 + nl
        props = []
        for _ in range(nprops):
            t = chr(data[q]); q += 1
            if t == "I": props.append(struct.unpack_from("<i", data, q)[0]); q += 4
            elif t == "L": props.append(struct.unpack_from("<q", data, q)[0]); q += 8
            elif t == "D": props.append(struct.unpack_from("<d", data, q)[0]); q += 8
            elif t == "C": props.append(bool(data[q])); q += 1
            elif t in "SR":
                ln = struct.unpack_from("<I", data, q)[0]; q += 4
                raw = data[q:q + ln]; q += ln
                props.append(raw.decode("utf-8", "replace") if t == "S" else raw)
            elif t in "di":
                n, enc, cl = struct.unpack_from("<III", data, q); q += 12
                raw = data[q:q + cl]; q += cl
                if enc == 1: raw = zlib.decompress(raw)
                props.append(np.frombuffer(raw, "<f8" if t == "d" else "<i4", n))
            else:
                raise ValueError("unknown prop type " + t)
        assert q - (p + 13 + nl) == plen, "property length mismatch in " + name
        children = []
        while q < end:
            c, q = rec(q)
            if c is None: break
            children.append(c)
        if q != end:
            raise ValueError("node %s ends at %d, expected %d" % (name, q, end))
        return (name, props, children), end

    top = []
    while True:
        n, pos = rec(pos)
        if n is None: break
        top.append(n)
    foot = data[pos:]
    assert foot.startswith(FOOT_ID), "footer id missing"
    assert data.endswith(FOOT_MAGIC), "footer magic missing"
    assert (len(data) - 140) % 16 == 0, "footer version dword not 16-aligned"
    return ver, top
