"""Export the top surface of a built world for the web demo.

    python demo/tools/export.py <world folder> <id> <x0> <z0> <size>

build_areas.py runs this for both demo areas.

Writes demo/<id>.data.js (merged boxes, 7 × uint16 each, base64) and demo/<id>-zoom.webp.
"""
import argparse
import base64
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from mumbai_mc.blocks import PREVIEW_COLOURS  # noqa: E402
from mumbai_mc.inspect_world import iter_chunks, section_blocks  # noqa: E402

DEMO = ROOT / "demo"
SEA_LEVEL = 40
LEAF_COLOURS = {"oak": (64, 128, 40), "spruce": (50, 95, 60), "birch": (110, 150, 70),
                "jungle": (55, 140, 35), "acacia": (90, 140, 40), "dark_oak": (45, 100, 30)}
GLASS_COLOURS = {"orange": (235, 140, 40), "magenta": (200, 80, 200), "light_blue": (100, 170, 230),
                 "yellow": (240, 220, 60), "lime": (130, 210, 40)}


class Palette:
    """Block names in order of first appearance."""

    def __init__(self):
        self.names, self._ids = [], {}

    def id(self, name):
        if name not in self._ids:
            self._ids[name] = len(self.names)
            self.names.append(name)
        return self._ids[name]


def colour(name):
    if "minecraft:" + name in PREVIEW_COLOURS:
        return PREVIEW_COLOURS["minecraft:" + name]
    if name.endswith("_leaves"):
        return LEAF_COLOURS[name[:-len("_leaves")]]
    if name.endswith("_log"):
        return (100, 80, 50)
    if name.endswith("_stained_glass"):
        return GLASS_COLOURS[name[:-len("_stained_glass")]]
    if name.endswith("_sapling"):
        return (80, 150, 60)
    return (200, 90, 110)                                   # flowers


def read_surface(world, x0, z0, size, palette):
    """Height and block id of the top non-air block of every column in the area."""
    x1, z1 = x0 + size, z0 + size
    height = np.zeros((size, size), np.int16)
    block = np.zeros((size, size), np.int32)
    for rx in range(x0 // 512, (x1 - 1) // 512 + 1):
        for rz in range(z0 // 512, (z1 - 1) // 512 + 1):
            path = Path(world) / "region" / f"r.{rx}.{rz}.mca"
            if not path.exists():
                continue
            for chunk in iter_chunks(path):
                cx, cz = chunk["xPos"] * 16, chunk["zPos"] * 16
                if cx + 16 <= x0 or cx >= x1 or cz + 16 <= z0 or cz >= z1:
                    continue
                vol = np.full((len(chunk["sections"]) * 16, 16, 16), -1, np.int32)
                for sec in chunk["sections"]:
                    names, idx = section_blocks(sec)
                    ids = np.array([palette.id(n) for n in names])
                    y = (sec["Y"] - chunk["yPos"]) * 16
                    vol[y:y + 16] = ids[idx.astype(int)].reshape(16, 16, 16)
                solid = (vol >= 0) & (vol != palette.id("air"))
                top = len(vol) - 1 - np.argmax(solid[::-1], axis=0)
                top_block = np.take_along_axis(vol, top[None], 0)[0]
                # copy the part of the chunk that lies inside the area
                ax0, az0 = max(cx, x0), max(cz, z0)
                ax1, az1 = min(cx + 16, x1), min(cz + 16, z1)
                src = np.s_[az0 - cz:az1 - cz, ax0 - cx:ax1 - cx]
                dst = np.s_[az0 - z0:az1 - z0, ax0 - x0:ax1 - x0]
                height[dst] = top[src]
                block[dst] = top_block[src]
    return height, block


def merge_boxes(key):
    """Greedy rectangles of equal key: runs along x, extended down z while unchanged.
    Returns [(x, z, width, depth, key)]."""
    depth, width = key.shape
    rects, open_runs = [], {}                               # (x0, x1, key) -> start z
    for z in range(depth):
        row, runs, x = key[z], [], 0
        while x < width:
            end = x + 1
            while end < width and row[end] == row[x]:
                end += 1
            runs.append((x, end, int(row[x])))
            x = end
        still_open = {r: open_runs.pop(r, z) for r in runs}
        rects += [(a, z0, b - a, z - z0, k) for (a, b, k), z0 in open_runs.items()]
        open_runs = still_open
    rects += [(a, z0, b - a, depth - z0, k) for (a, b, k), z0 in open_runs.items()]
    return rects


def export(world, area_id, x0, z0, size):
    palette = Palette()
    height, block = read_surface(world, x0, z0, size, palette)
    names = palette.names

    # one box per run of equal height and block; buildings get a label so the page can pick them
    rects = merge_boxes(height.astype(np.int64) * 1000 + block)
    is_building = np.isin(block, [i for i, n in enumerate(names) if n.endswith("glazed_terracotta")])
    label, _ = ndimage.label(is_building)
    boxes = np.array([(x, z, w, d, k // 1000, k % 1000, label[z, x] % 65536)
                      for x, z, w, d, k in rects], np.uint16)
    print(area_id, "boxes", len(boxes), "height", height.min(), "to", height.max(), "blocks", len(names))

    # zoom image: 1 pixel per block, hill-shaded
    rgb = np.array([colour(n) for n in names], np.float32)[block]
    gz, gx = np.gradient(height.astype(np.float32))
    shade = np.clip(1 + (gx * -0.5 + gz * -0.5) * 0.12, 0.55, 1.45)
    image = np.clip(rgb * shade[..., None], 0, 255).astype(np.uint8)
    Image.fromarray(image).save(DEMO / f"{area_id}-zoom.webp", quality=85)

    meta = {"x0": x0, "z0": z0, "w": size, "d": size,
            "floor": int(height[height > 0].min()) - 1, "sea": SEA_LEVEL,
            "colors": [list(colour(n)) for n in names], "names": names, "count": len(boxes)}
    (DEMO / f"{area_id}.data.js").write_text(
        "window.MUMBAI_AREAS = window.MUMBAI_AREAS || {};\n"
        f"window.MUMBAI_AREAS[{json.dumps(area_id)}] = {{meta: {json.dumps(meta, separators=(',', ':'))},\n"
        f'data: "{base64.b64encode(boxes.tobytes()).decode()}"}};\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("world")
    ap.add_argument("id")
    ap.add_argument("x0", type=int)
    ap.add_argument("z0", type=int)
    ap.add_argument("size", type=int)
    a = ap.parse_args()
    export(a.world, a.id, a.x0, a.z0, a.size)


if __name__ == "__main__":
    main()
