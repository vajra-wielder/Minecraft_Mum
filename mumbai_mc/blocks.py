"""Block states (uint8 indexes into STATES), with legacy ID:Data codes as comments."""
from __future__ import annotations

import numpy as np

STATES: list[tuple[str, dict]] = []
_INDEX: dict[tuple, int] = {}


def state(name: str, **props) -> int:
    """Return (registering on first use) the id of a block state."""
    name = name if ":" in name else "minecraft:" + name
    key = (name, tuple(sorted((k, str(v).lower()) for k, v in props.items())))
    if key not in _INDEX:
        if len(STATES) >= 255:
            raise RuntimeError("Block-state registry is full (uint8)")
        _INDEX[key] = len(STATES)
        STATES.append((name, {k: str(v).lower() for k, v in props.items()}))
    return _INDEX[key]


AIR = state("air")                                  # 0
BEDROCK = state("bedrock")                          # 7:0
STONE = state("stone")                              # 1:0
DIRT = state("dirt")                                # 3:0
GRASS_BLOCK = state("grass_block", snowy=False)     # 2:0
SAND = state("sand")                                # 12:0
GRAVEL = state("gravel")                            # 13:0
CLAY = state("clay")                                # 82:0
WATER = state("water", level=0)                     # 9:0 (still water)
SEAGRASS = state("seagrass")                        # sea grass
KELP = state("kelp", age=25)                        # kelp (top, fully grown)
KELP_PLANT = state("kelp_plant")                    # kelp (stem)
REDSTONE_BLOCK = state("redstone_block")            # 152:0, powers rails

# Roads (tiers 1-4)
GRAY_CONCRETE = state("gray_concrete")              # 251:7
OBSIDIAN = state("obsidian")                        # 49:0
DIRT_PATH = state("dirt_path")                      # 208:0 (grass path; renamed in 1.17)

# Ground cover / vegetation
TALL_GRASS = state("grass")                         # 31:1 ("grass" plant)
SAPLINGS = [state(f"{w}_sapling", stage=0) for w in      # 6:0 - 6:5
            ("oak", "spruce", "birch", "jungle", "acacia", "dark_oak")]
FLOWERS = [state(n) for n in (                       # 38:0 - 38:8
    "poppy", "blue_orchid", "allium", "azure_bluet", "red_tulip",
    "orange_tulip", "white_tulip", "pink_tulip", "oxeye_daisy")]
WOODS = ("oak", "spruce", "birch", "jungle", "acacia", "dark_oak")
LOGS = [state(f"{w}_log", axis="y") for w in WOODS]
LEAVES = [state(f"{w}_leaves", distance=1, persistent=True) for w in WOODS]

# Buildings: glazed terracotta colour per land-use class
BUILDING_BLOCKS = {
    "worship": state("white_glazed_terracotta", facing="north"),        # 235
    "commercial": state("orange_glazed_terracotta", facing="north"),    # 236
    "leisure": state("magenta_glazed_terracotta", facing="north"),      # 237
    "residence": state("light_blue_glazed_terracotta", facing="north"), # 238
    "industrial": state("gray_glazed_terracotta", facing="north"),      # 242
    "civic": state("light_gray_glazed_terracotta", facing="north"),     # 243
    "transport": state("brown_glazed_terracotta", facing="north"),      # 247
}
BUILDING_DEFAULT = state("black_glazed_terracotta", facing="north")     # 250 ("structures")

# Point-of-interest markers: stained glass colour per marker Type
MARKER_BLOCKS = {
    "Area type": state("orange_stained_glass"),       # 95:1
    "POI": state("magenta_stained_glass"),            # 95:2
    "Road details": state("light_blue_stained_glass"),  # 95:3
    "Worship": state("yellow_stained_glass"),         # 95:4
    "Stations": state("lime_stained_glass"),          # 95:5
}
MARKER_DEFAULT = MARKER_BLOCKS["Stations"]

# Rails
_RAIL_SHAPES = ("north_south", "east_west", "ascending_east", "ascending_west",
                "ascending_north", "ascending_south")
POWERED_RAIL = {s: state("powered_rail", shape=s, powered=True) for s in _RAIL_SHAPES}  # 27
RAIL = {s: state("rail", shape=s) for s in _RAIL_SHAPES + (                              # 66
    "south_east", "south_west", "north_west", "north_east")}

# Blocks that do not stop motion / rain (used for heightmaps)
NON_MOTION_BLOCKING = {AIR, TALL_GRASS, *SAPLINGS, *FLOWERS,
                       *POWERED_RAIL.values(), *RAIL.values()}
LEAF_SET = set(LEAVES)
FLUIDS = {WATER, SEAGRASS, KELP, KELP_PLANT}


def lookup_tables():
    """Boolean lookup arrays (index = state id) used when building heightmaps:
    (blocks motion, is leaves, is fluid)."""
    solid_motion, leaves, fluid = np.ones(256, bool), np.zeros(256, bool), np.zeros(256, bool)
    solid_motion[list(NON_MOTION_BLOCKING)] = False
    leaves[list(LEAF_SET)] = True
    fluid[list(FLUIDS)] = True
    return solid_motion, leaves, fluid


# Approximate top-down colours used for the preview map (RGB)
PREVIEW_COLOURS = {
    "minecraft:air": (0, 0, 0), "minecraft:water": (48, 92, 200),
    "minecraft:seagrass": (40, 110, 150), "minecraft:kelp": (40, 110, 120),
    "minecraft:kelp_plant": (40, 110, 120), "minecraft:sand": (219, 207, 163),
    "minecraft:gravel": (136, 126, 126), "minecraft:clay": (160, 166, 179),
    "minecraft:dirt": (134, 96, 67), "minecraft:grass_block": (98, 158, 60),
    "minecraft:stone": (125, 125, 125), "minecraft:bedrock": (60, 60, 60),
    "minecraft:gray_concrete": (55, 58, 62), "minecraft:obsidian": (20, 18, 30),
    "minecraft:dirt_path": (148, 122, 65), "minecraft:grass": (110, 170, 70),
    "minecraft:redstone_block": (175, 24, 5), "minecraft:powered_rail": (150, 110, 60),
    "minecraft:rail": (125, 110, 90),
    "minecraft:white_glazed_terracotta": (230, 230, 225),
    "minecraft:orange_glazed_terracotta": (220, 130, 50),
    "minecraft:magenta_glazed_terracotta": (200, 90, 190),
    "minecraft:light_blue_glazed_terracotta": (100, 160, 210),
    "minecraft:gray_glazed_terracotta": (85, 95, 100),
    "minecraft:light_gray_glazed_terracotta": (150, 155, 155),
    "minecraft:brown_glazed_terracotta": (120, 90, 60),
    "minecraft:black_glazed_terracotta": (50, 30, 35),
}


def preview_palette() -> np.ndarray:
    pal = np.zeros((256, 3), np.uint8)
    for i, (name, _props) in enumerate(STATES):
        if name in PREVIEW_COLOURS:
            pal[i] = PREVIEW_COLOURS[name]
        elif name.endswith("_leaves"):
            pal[i] = (55, 120, 40)
        elif name.endswith("_log"):
            pal[i] = (100, 80, 50)
        elif name.endswith("_sapling") or name in ("minecraft:poppy",):
            pal[i] = (80, 150, 60)
        elif name.endswith("_stained_glass"):
            pal[i] = (240, 240, 80)
        else:
            pal[i] = (110, 160, 80)  # flowers etc.
    return pal
