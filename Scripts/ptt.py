"""Minimal PTT1 reader (format taken from plugins/blender/treegen.py)."""
import json, struct, zlib
from io import BytesIO
import numpy as np

def read_ptt(path):
    data = open(path, "rb").read()
    magic, size = struct.unpack_from("<4sI", data)
    if magic != b"PTT1" or size > 1048576:
        raise ValueError("not a PTT1 file")
    info = json.loads(data[8:8 + size])
    d = zlib.decompressobj()
    body = d.decompress(data[8 + size:], 512 * 1024 * 1024)
    if not d.eof or d.unused_data:
        raise ValueError("bad zlib body")
    s = BytesIO(body)

    def block(n, comps, dt="<f4"):
        ln = n * comps * np.dtype(dt).itemsize
        if not (0 < ln <= len(body) - s.tell()):
            raise ValueError("bad array length")
        return np.frombuffer(s.read(ln), dt).reshape(n, comps)

    parts = []
    for p in info["parts"]:
        n = p["n"]
        pos, nor, tint, uv = [block(n, k) for k in (3, 3, 3, 2)]
        idx = block(p["i"] // 3, 3, "<i4")
        if idx.min() < 0 or idx.max() >= n:
            raise ValueError("bad indices")
        maps = []
        for w, h in p["maps"]:
            maps.append(block(w * h, 4, "u1").reshape(h, w, 4))
        parts.append(dict(name=p["name"], pos=pos, nor=nor, tint=tint, uv=uv, idx=idx, maps=maps))
    if s.read(1):
        raise ValueError("trailing data")
    return info, parts
