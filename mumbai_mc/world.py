"""World build orchestration: region scheduling, level.dat and preview map."""
from __future__ import annotations

import json
import logging
import math
import multiprocessing as mp
import os
import pickle
import shutil
import time
from pathlib import Path

import numpy as np
from PIL import Image
from shapely.geometry import box

from . import anvil, blocks, nbt
from .model import Model
from .tile import REGION, RegionBuilder

log = logging.getLogger(__name__)

# Named build areas: (south, west, north, east) in degrees
AREAS = {
    "full": None,
    "gateway": (18.905, 72.815, 18.940, 72.850),         # Colaba / Fort around Gateway of India
    "south-mumbai": (18.890, 72.795, 19.045, 72.880),    # Colaba to Mahim / Sion
    "bandra-bkc": (19.040, 72.815, 19.075, 72.880),      # Bandra, Bandra-Kurla Complex
}

_BUILDER: RegionBuilder | None = None


def _init_worker(model_path: str):
    global _BUILDER
    with open(model_path, "rb") as fh:
        model = pickle.load(fh)
    _BUILDER = RegionBuilder(model)


def _build_one(args):
    rx, rz, out = args
    t = time.time()
    n, prev = _BUILDER.build(rx, rz, out)
    return rx, rz, n, prev, time.time() - t


def select_regions(model: Model, area=None, bbox_latlon=None, max_regions=None):
    minx, minz, maxx, maxz = model.bounds
    target = box(minx, minz, maxx, maxz)
    bb = bbox_latlon or (AREAS.get(area) if area else None)
    if bb:
        s, w, n, e = bb
        xs, zs = model.frames.lonlat_to_world([w, e, w, e], [s, s, n, n])
        target = box(min(xs), min(zs), max(xs), max(zs))
    footprint = model.extent.buffer(64).intersection(target)
    if footprint.is_empty:
        raise SystemExit("The requested area does not overlap the model extent")
    x0, z0, x1, z1 = footprint.bounds
    regions = []
    for rz in range(math.floor(z0 / REGION), math.floor(z1 / REGION) + 1):
        for rx in range(math.floor(x0 / REGION), math.floor(x1 / REGION) + 1):
            cell = box(rx * REGION, rz * REGION, (rx + 1) * REGION, (rz + 1) * REGION)
            if footprint.intersects(cell):
                regions.append((rx, rz))
    # build from the origin outwards so partial builds are useful
    regions.sort(key=lambda r: (r[0] + 0.5) ** 2 + (r[1] + 0.5) ** 2)
    if max_regions:
        regions = regions[:max_regions]
    return regions


def build(cfg, area=None, bbox_latlon=None, workers=None, max_regions=None, clean=False):
    t0 = time.time()
    out_root = cfg.path("world", "output_dir")
    world_dir = out_root / cfg["world"]["name"]
    if clean and world_dir.exists():
        shutil.rmtree(world_dir)
    (world_dir / "region").mkdir(parents=True, exist_ok=True)

    log.info("Loading GIS data and building the city model ...")
    model = Model(cfg)
    regions = select_regions(model, area, bbox_latlon, max_regions)
    log.info("Model ready in %.0f s; %d regions to write", time.time() - t0, len(regions))

    model_path = out_root / ".model.pickle"
    with open(model_path, "wb") as fh:
        pickle.dump(model, fh, protocol=pickle.HIGHEST_PROTOCOL)

    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    jobs = [(rx, rz, str(world_dir / "region" / f"r.{rx}.{rz}.mca")) for rx, rz in regions]
    previews, total_chunks = {}, 0
    if workers == 1:
        _init_worker(str(model_path))
        results = map(_build_one, jobs)
        pool = None
    else:
        pool = mp.get_context("spawn").Pool(workers, _init_worker, (str(model_path),))
        results = pool.imap_unordered(_build_one, jobs)
    try:
        for i, (rx, rz, n, prev, dt) in enumerate(results, 1):
            total_chunks += n
            if prev is not None:
                previews[(rx, rz)] = prev
            log.info("[%d/%d] region r.%d.%d: %d chunks (%.1f s)", i, len(jobs), rx, rz, n, dt)
    finally:
        if pool:
            pool.close()
            pool.join()
        model_path.unlink(missing_ok=True)

    spawn = _spawn_point(model)
    write_datapack(world_dir)
    write_level_dat(world_dir / "level.dat", cfg, model, spawn)
    preview_path = out_root / f"{cfg['world']['name']} - map.png"
    save_preview(previews, preview_path)
    log.info("Done: %d regions, %d chunks in %.1f min -> %s", len(jobs), total_chunks,
             (time.time() - t0) / 60, world_dir)
    return world_dir


def _spawn_point(model):
    y = int(model.ground_y(np.array([0.5]), np.array([0.5]))[0])
    return 0, min(model.max_y, y + 2), 0


DATAPACK = "mumbai_height"


def write_datapack(world_dir: Path):
    """Data pack that sets the overworld height to anvil.HEIGHT."""
    root = world_dir / "datapacks" / DATAPACK
    (root / "data/minecraft/dimension_type").mkdir(parents=True, exist_ok=True)
    (root / "pack.mcmeta").write_text(json.dumps({"pack": {
        "pack_format": 15,                                   # 1.20.1
        "supported_formats": {"min_inclusive": 15, "max_inclusive": 99},
        "description": "Mumbai 1:1 - world height y 0 to %d" % (anvil.HEIGHT - 1)}}, indent=2))
    (root / "data/minecraft/dimension_type/overworld.json").write_text(json.dumps({
        "min_y": anvil.MIN_Y, "height": anvil.HEIGHT, "logical_height": anvil.HEIGHT,
        "ultrawarm": False, "natural": True, "coordinate_scale": 1.0,
        "has_skylight": True, "has_ceiling": False, "ambient_light": 0.0,
        "piglin_safe": False, "bed_works": True, "respawn_anchor_works": False, "has_raids": True,
        "monster_spawn_light_level": 0, "monster_spawn_block_light_limit": 0,
        "infiniburn": "#minecraft:infiniburn_overworld", "effects": "minecraft:overworld"}, indent=2))


def write_level_dat(path: Path, cfg, model: Model, spawn):
    S = model.sea_level
    bed = S - model.sea_max_depth
    layers = [("minecraft:bedrock", 1), ("minecraft:stone", bed - 4),
              ("minecraft:sand", 4), ("minecraft:water", S - bed)]
    seed = nbt.Long(int(cfg["world"]["seed"]))
    gamerules = {
        "doDaylightCycle": "false", "doWeatherCycle": "false", "doMobSpawning": "false",
        "randomTickSpeed": "0", "doFireTick": "false", "mobGriefing": "false",
        "doTraderSpawning": "false", "doPatrolSpawning": "false", "keepInventory": "true",
    }

    def noise(dim, biome_source):
        return {"type": "minecraft:" + dim, "generator": {
            "type": "minecraft:noise", "settings": "minecraft:" + dim.replace("the_", ""),
            "biome_source": biome_source}}

    dimensions = {
        "minecraft:overworld": {"type": "minecraft:overworld", "generator": {
            "type": "minecraft:flat", "settings": {
                "layers": nbt.List(nbt.TAG_COMPOUND, [{"block": b, "height": nbt.Int(h)} for b, h in layers]),
                "biome": "minecraft:ocean", "features": nbt.Byte(0), "lakes": nbt.Byte(0),
                "structure_overrides": nbt.List(nbt.TAG_STRING)}}},
        "minecraft:the_nether": noise("the_nether", {"type": "minecraft:multi_noise",
                                                     "preset": "minecraft:nether"}),
        "minecraft:the_end": noise("the_end", {"type": "minecraft:the_end"}),
    }
    data = {
        "DataVersion": nbt.Int(anvil.DATA_VERSION),
        "version": nbt.Int(19133),
        "Version": {"Id": nbt.Int(anvil.DATA_VERSION), "Name": anvil.VERSION_NAME,
                    "Series": "main", "Snapshot": nbt.Byte(0)},
        "LevelName": cfg["world"]["name"],
        "WorldGenSettings": {"seed": seed, "generate_features": nbt.Byte(0),
                             "bonus_chest": nbt.Byte(0), "dimensions": dimensions},
        "GameType": nbt.Int(1),              # creative
        "hardcore": nbt.Byte(0),
        "Difficulty": nbt.Byte(0),           # peaceful
        "allowCommands": nbt.Byte(1),
        "initialized": nbt.Byte(1),
        "SpawnX": nbt.Int(spawn[0]), "SpawnY": nbt.Int(spawn[1]), "SpawnZ": nbt.Int(spawn[2]),
        "SpawnAngle": nbt.Float(0.0),
        "Time": nbt.Long(0), "DayTime": nbt.Long(6000),
        "LastPlayed": nbt.Long(int(time.time() * 1000)),
        "raining": nbt.Byte(0), "rainTime": nbt.Int(0),
        "thundering": nbt.Byte(0), "thunderTime": nbt.Int(0), "clearWeatherTime": nbt.Int(0),
        "GameRules": gamerules,
        "DataPacks": {"Enabled": nbt.List(nbt.TAG_STRING, ["vanilla", "file/" + DATAPACK]),
                      "Disabled": nbt.List(nbt.TAG_STRING, [])},
        "enabled_features": nbt.List(nbt.TAG_STRING, ["minecraft:vanilla"]),
    }
    nbt.write_gzip_file(path, {"Data": data})


def save_preview(previews: dict, path: Path):
    if not previews:
        return
    step = REGION // 4
    rxs = [k[0] for k in previews]
    rzs = [k[1] for k in previews]
    w = (max(rxs) - min(rxs) + 1) * step
    h = (max(rzs) - min(rzs) + 1) * step
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = (48, 92, 200)
    pal = blocks.preview_palette()
    for (rx, rz), (top, height) in previews.items():
        rgb = pal[top].astype(np.float32)
        hs = np.zeros_like(height, dtype=np.float32)
        hs[1:, 1:] = (height[1:, 1:] - height[:-1, :-1]).astype(np.float32)
        rgb *= np.clip(1.0 + hs[..., None] * 0.08, 0.6, 1.4)
        oz, ox = (rz - min(rzs)) * step, (rx - min(rxs)) * step
        img[oz:oz + step, ox:ox + step] = np.clip(rgb, 0, 255).astype(np.uint8)
    Image.fromarray(img).save(path)
    log.info("Preview map (1 pixel = 4 blocks): %s", path)
