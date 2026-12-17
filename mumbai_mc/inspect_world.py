"""Read a generated world back and print a summary (format check + block census)."""
from __future__ import annotations

import collections
import gzip
import json
import struct
import zlib
from pathlib import Path

import numpy as np


def _read(buf, pos, tid):
    if tid == 1:
        return struct.unpack_from(">b", buf, pos)[0], pos + 1
    if tid == 2:
        return struct.unpack_from(">h", buf, pos)[0], pos + 2
    if tid == 3:
        return struct.unpack_from(">i", buf, pos)[0], pos + 4
    if tid == 4:
        return struct.unpack_from(">q", buf, pos)[0], pos + 8
    if tid == 5:
        return struct.unpack_from(">f", buf, pos)[0], pos + 4
    if tid == 6:
        return struct.unpack_from(">d", buf, pos)[0], pos + 8
    if tid in (7, 11, 12):
        n = struct.unpack_from(">i", buf, pos)[0]
        dt = {7: ">i1", 11: ">i4", 12: ">i8"}[tid]
        size = np.dtype(dt).itemsize * n
        return np.frombuffer(buf, dt, n, pos + 4), pos + 4 + size
    if tid == 8:
        n = struct.unpack_from(">H", buf, pos)[0]
        return buf[pos + 2:pos + 2 + n].decode("utf-8"), pos + 2 + n
    if tid == 9:
        et, n = struct.unpack_from(">bi", buf, pos)
        pos += 5
        out = []
        for _ in range(n):
            v, pos = _read(buf, pos, et)
            out.append(v)
        return out, pos
    if tid == 10:
        out = {}
        while True:
            t = buf[pos]
            pos += 1
            if t == 0:
                return out, pos
            n = struct.unpack_from(">H", buf, pos)[0]
            name = buf[pos + 2:pos + 2 + n].decode("utf-8")
            out[name], pos = _read(buf, pos + 2 + n, t)
    raise ValueError(f"bad tag {tid}")


def read_nbt(raw: bytes) -> dict:
    assert raw[0] == 10
    n = struct.unpack_from(">H", raw, 1)[0]
    return _read(raw, 3 + n, 10)[0]


def unpack(longs: np.ndarray, bits: int, count: int = 4096) -> np.ndarray:
    """Inverse of the 1.16+ packing: floor(64 / bits) entries per long, low bits first."""
    per = 64 // bits
    u = np.asarray(longs).astype(np.int64).view(np.uint64)
    shifts = np.arange(per, dtype=np.uint64) * np.uint64(bits)
    return ((u[:, None] >> shifts) & np.uint64((1 << bits) - 1)).ravel()[:count]


def section_blocks(sec: dict) -> tuple[list[str], np.ndarray]:
    """(palette names without namespace, 4096 palette indices in y, z, x order)."""
    bs = sec["block_states"]
    names = [p["Name"].split(":")[1] for p in bs["palette"]]
    if "data" not in bs:
        return names, np.zeros(4096, np.uint64)
    idx = unpack(bs["data"], max(4, (len(names) - 1).bit_length()))
    if idx.max() >= len(names):
        raise ValueError("palette index out of range")
    return names, idx


def iter_chunks(region_path: Path):
    data = region_path.read_bytes()
    for i in range(1024):
        loc = struct.unpack_from(">I", data, i * 4)[0]
        if not loc:
            continue
        off = (loc >> 8) * 4096
        length, comp = struct.unpack_from(">IB", data, off)
        assert comp == 2, "expected zlib compression"
        yield read_nbt(zlib.decompress(data[off + 5:off + 4 + length]))


def inspect(world: str) -> int:
    root = Path(world)
    level = read_nbt(gzip.decompress((root / "level.dat").read_bytes()))["Data"]
    print(f"World      : {level['LevelName']}  (DataVersion {level['DataVersion']}, "
          f"Minecraft {level['Version']['Name']})")
    print(f"Spawn      : {level['SpawnX']}, {level['SpawnY']}, {level['SpawnZ']}")
    dim = root / "datapacks/mumbai_height/data/minecraft/dimension_type/overworld.json"
    if dim.exists():
        d = json.loads(dim.read_text())
        print(f"Height     : y {d['min_y']} to {d['min_y'] + d['height'] - 1} (data pack)")
    regions = sorted((root / "region").glob("r.*.mca"))
    print(f"Regions    : {len(regions)}  ({sum(p.stat().st_size for p in regions) / 1e6:.1f} MB)")
    census = collections.Counter()
    chunks, top = 0, -1
    for k, reg in enumerate(regions):
        for chunk in iter_chunks(reg):
            chunks += 1
            if chunk["DataVersion"] != level["DataVersion"]:
                raise ValueError("chunk DataVersion differs from level.dat")
            if k % max(1, len(regions) // 8):        # census on a sample of regions
                continue
            for sec in chunk["sections"]:
                names, idx = section_blocks(sec)
                for i, c in zip(*np.unique(idx, return_counts=True)):
                    census[names[int(i)]] += int(c)
                if names != ["air"]:
                    top = max(top, sec["Y"] * 16 + 15)
    print(f"Chunks     : {chunks}")
    print(f"Top section: up to y {top} (sampled regions)")
    print("Block census (sampled regions, excluding stone/air):")
    for name, c in census.most_common():
        if name not in ("air", "stone"):
            print(f"  {name:32s} {c:>12,d}")
    return 0
