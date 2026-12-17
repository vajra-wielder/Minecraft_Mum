"""Region and chunk writer for Minecraft 1.20.1."""
from __future__ import annotations

import struct
import time
import zlib

import numpy as np

from . import blocks, nbt

DATA_VERSION = 3465          # Minecraft 1.20.1
VERSION_NAME = "1.20.1"
MIN_Y, HEIGHT = 0, 576       # set by the world's data pack
N_SECTIONS = HEIGHT // 16
BIOMES = {0: "minecraft:ocean", 1: "minecraft:plains", 7: "minecraft:river", 16: "minecraft:beach"}

_SOLID_MOTION, _LEAVES, _FLUID = blocks.lookup_tables()
_NON_AIR = np.ones(256, bool)
_NON_AIR[blocks.AIR] = False


def pack_indices(values: np.ndarray, bits: int) -> np.ndarray:
    """Pack unsigned ints into int64 longs (1.16+ rule)."""
    per = 64 // bits
    v = np.asarray(values, np.uint64).ravel()
    v = np.concatenate([v, np.zeros(-v.size % per, np.uint64)]).reshape(-1, per)
    shifts = np.arange(per, dtype=np.uint64) * np.uint64(bits)
    return np.bitwise_or.reduce(v << shifts, axis=1).view(np.int64)


def _palette_entry(state_id: int) -> dict:
    name, props = blocks.STATES[state_id]
    entry = {"Name": name}
    if props:
        entry["Properties"] = dict(props)
    return entry


HEIGHTMAP_TYPES = {
    "MOTION_BLOCKING": _SOLID_MOTION | _FLUID,
    "MOTION_BLOCKING_NO_LEAVES": (_SOLID_MOTION | _FLUID) & ~_LEAVES,
    "OCEAN_FLOOR": _SOLID_MOTION & ~_FLUID,
    "WORLD_SURFACE": _NON_AIR,
}
# One bit per heightmap type, so a single lookup per layer serves all four.
_FLAGS = sum(t.astype(np.uint8) << k for k, t in enumerate(HEIGHTMAP_TYPES.values())).astype(np.uint8)


def heightmaps(vol: np.ndarray) -> dict:
    """Heightmaps for a [y, z, x] volume; higher layers overwrite lower ones."""
    out = np.zeros((len(HEIGHTMAP_TYPES),) + vol.shape[1:], np.uint16)
    occupied = np.flatnonzero(vol.reshape(vol.shape[0], -1).max(axis=1) != blocks.AIR)
    for y in occupied:
        f = _FLAGS[vol[y]]
        for k in range(len(out)):
            np.copyto(out[k], np.uint16(y + 1), where=(f & (1 << k)).astype(bool))
    return dict(zip(HEIGHTMAP_TYPES, out))


def _palette(values: np.ndarray, size: int, min_bits: int):
    """(palette ids, packed indices or None) for one section's entries."""
    ids = np.flatnonzero(np.bincount(values, minlength=size))
    if len(ids) == 1:
        return ids, None                       # single-entry palette: no data array
    lut = np.zeros(size, np.uint64)
    lut[ids] = np.arange(len(ids))
    return ids, pack_indices(lut[values], max(min_bits, int(len(ids) - 1).bit_length()))


_AIR_SECTION = {"palette": nbt.List(nbt.TAG_COMPOUND, [_palette_entry(blocks.AIR)])}


def encode_chunk(cx: int, cz: int, vol: np.ndarray, biomes: np.ndarray, hmaps: dict) -> bytes:
    """Encode one chunk. ``vol`` is uint8 [y, z, x] (h, 16, 16), air above h;
    ``biomes`` is (4, 4); ``hmaps`` maps name -> (16, 16)."""
    ids, packed = _palette(biomes.ravel().astype(np.intp), 256, 0)
    biome_nbt = {"palette": nbt.List(nbt.TAG_STRING, [BIOMES[int(i)] for i in ids])}
    if packed is not None:                     # 4x4x4 cells, index y*16 + z*4 + x
        biome_nbt["data"] = pack_indices(np.searchsorted(ids, np.tile(biomes.ravel(), 4)),
                                         int(len(ids) - 1).bit_length())
    sections = []
    for sy in range(N_SECTIONS):
        sec = vol[sy * 16:(sy + 1) * 16]
        if len(sec) and _NON_AIR[sec].any():
            pal, data = _palette(sec.ravel(), 256, 4)
            states = {"palette": nbt.List(nbt.TAG_COMPOUND, [_palette_entry(int(i)) for i in pal])}
            if data is not None:
                states["data"] = data
        else:
            states = _AIR_SECTION
        sections.append({"Y": nbt.Byte(MIN_Y // 16 + sy), "block_states": states, "biomes": biome_nbt})

    hm_bits = int(HEIGHT).bit_length()         # ceil(log2(HEIGHT + 1))
    root = {
        "DataVersion": nbt.Int(DATA_VERSION),
        "xPos": nbt.Int(cx), "yPos": nbt.Int(MIN_Y // 16), "zPos": nbt.Int(cz),
        "Status": "minecraft:full",
        "LastUpdate": nbt.Long(0),
        "InhabitedTime": nbt.Long(0),
        "isLightOn": nbt.Byte(0),
        "sections": nbt.List(nbt.TAG_COMPOUND, sections),
        "Heightmaps": {k: pack_indices(v.reshape(256), hm_bits) for k, v in hmaps.items()},
        "block_entities": nbt.List(nbt.TAG_COMPOUND),
        "block_ticks": nbt.List(nbt.TAG_COMPOUND),
        "fluid_ticks": nbt.List(nbt.TAG_COMPOUND),
        "structures": {"References": {}, "starts": {}},
    }
    return zlib.compress(nbt.encode(root), 6)


def write_region(path, chunks: dict) -> int:
    """Write a region file.  ``chunks`` maps (local_x, local_z) -> compressed bytes."""
    locations = bytearray(4096)
    timestamps = bytearray(4096)
    body = []
    sector = 2
    now = int(time.time())
    for (lx, lz), data in sorted(chunks.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        payload = struct.pack(">IB", len(data) + 1, 2) + data
        n_sectors = (len(payload) + 4095) // 4096
        if n_sectors > 255:
            raise ValueError("Chunk too large for region format")
        payload += b"\x00" * (n_sectors * 4096 - len(payload))
        idx = 4 * (lx + lz * 32)
        locations[idx:idx + 4] = struct.pack(">I", (sector << 8) | n_sectors)
        timestamps[idx:idx + 4] = struct.pack(">I", now)
        body.append(payload)
        sector += n_sectors
    with open(path, "wb") as fh:
        fh.write(locations)
        fh.write(timestamps)
        for payload in body:
            fh.write(payload)
    return len(chunks)
