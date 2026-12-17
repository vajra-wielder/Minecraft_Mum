# Data and Format Report — Mumbai 1:1 in Minecraft

## 1. Input data

### 1.1 Elevation — `data/dem/srtm/`

| File | Covers | Size | Grid | Min / max (m) | Voids |
|---|---|---|---|---|---|
| `N18E072.hgt` | 18–19° N, 72–73° E | 25.9 MB | 3601 × 3601 | −27 / 415 | 0 |
| `N18E073.hgt` | 18–19° N, 73–74° E | 25.9 MB | 3601 × 3601 | −33 / 1,425 | 0 |
| `N19E072.hgt` | 19–20° N, 72–73° E | 25.9 MB | 3601 × 3601 | −60 / 666 | 0 |
| `N19E073.hgt` | 19–20° N, 73–74° E | 25.9 MB | 3601 × 3601 | −29 / 1,537 | 0 |

* **Source:** NASA SRTM GL1, 1 arc-second (about 30 m). It is a surface model, so it includes rooftops and tree canopy.
* **Encoding:** raw signed 16-bit big-endian integers, in metres above the EGM96 geoid. Rows run north to south, and neighbouring tiles share their edge row and column.
* **Voids:** the void value is −32,768. There are none, and any that appeared would be read as 0 m.
* **Reading:** the tiles are joined into one float32 grid and sampled bilinearly in longitude and latitude (`sources.SRTM`).

### 1.2 Vector layers — `data/vector/<layer>/`

The layers are pre-rendered from OpenStreetMap and then collated into these larger vectors. Every layer is an ESRI Shapefile set: `.shp` geometry, `.shx` index, `.dbf` attributes, `.prj` projection, and a `.cpg` code page where present. Text is UTF-8. All layers are stored in the shifted frame described in `SPECIFICATIONS.md` section 2.

| Layer folder | Geometry | Records | Size | Fields (DBF type, width) |
|---|---|---|---|---|
| `Greater Bombay Polygon` | Polygon | 1 | 0.1 MB | `ID` (N 11) |
| `Building outlines` | Polygon | 145,952 | 63.6 MB | `heights` (N 100), `levels` (N 120), `fclass` (C 25) |
| `Roads` | Polyline | 34,135 | 11.8 MB | `osm_id`, `code`, `fclass`, `name`, `layer`, `bridge`, `tunnel` |
| `Railway lines` | Polyline | 1,315 | 0.5 MB | `osm_id`, `code`, `fclass`, `name`, `layer`, `bridge`, `tunnel` |
| `Parks _ Gardens` | Polygon | 1,655 | 0.5 MB | `fclass` (C 28) |
| `Beaches` | Polygon | 16 | < 0.1 MB | `osm_id`, `code`, `fclass`, `name` |
| `Wetland and Water prints` | Polygon | 584 | 0.7 MB | `osm_id`, `code`, `fclass`, `name` |
| `Drains and Streams` | Polyline | 701 | 0.3 MB | `osm_id`, `code`, `fclass`, `width` (N 11), `name` |
| `Markers` | Point | 8,808 | 3.4 MB | `osm_id`, `code`, `fclass`, `name`, `Type` (C 200) |

Only six fields are read: `fclass`, `heights`, `levels`, `width`, `tunnel` and `Type` (`sources.FIELDS`). The other columns are skipped.

### 1.3 Attribute values in the data

**Buildings, `fclass`:**

| Value | Count | Value | Count |
|---|---|---|---|
| structures | 124,236 | educational | 310 |
| residence | 19,564 | worship | 182 |
| civic | 603 | transport | 118 |
| commercial | 457 | leisure | 56 |
| industrial | 426 | | |

**Building heights:** 3,302 buildings have `levels` (median 7, highest 117) and 116 have `heights` in metres (median 43.5, highest 504). The other 142,534 get the default height.

**Roads, `fclass`:** residential 15,659, service 4,512, unclassified 3,337, footway 2,653, tertiary 1,700, secondary 1,315, living_street 879, steps 849, primary 648, trunk 583, path 512, track 482, trunk_link 228, primary_link 222, and other values for the rest. 122 records have `tunnel = T`.

**Railways, `fclass`:** rail 1,177, subway 112, monorail 23, narrow_gauge 2, miniature_railway 1. 37 records have `tunnel = T`.

**Parks, `fclass`:** park 906, grass 381, recreation_ground 165, scrub 84, forest 78, farm 28, meadow 7, nature_reserve 6.

**Beaches, `fclass`:** beach 11, tree 4, cliff 1. All 16 are treated as beach.

**Water bodies, `fclass`:** water 279, wetland 210, reservoir 49, river 27, dock 19. All are treated as water.

**Streams, `fclass`:** drain 439, stream 171, river 74, canal 17. 12 records carry a `width`.

**Markers, `Type`:** POI 5,263, Stations 1,440, Road details 1,305, Area type 544, Worship 256.

## 2. Processing

```
               ┌──────────── model.Model (once) ────────────────────┐
 .hgt tiles ─► │ 10 m terrain grids: elevation, sea, depth, coast    │
 shapefiles ─► │ vector layers in world coords + STRtree indexes     │ ─► passed to workers
               └─────────────────────────────────────────────────────┘
                                        │
               ┌──── tile.RegionBuilder (per 512×512 region, parallel) ────┐
               │ rasterise layers → column grids → h×512×512 volume        │
               │ → heightmaps → chunk NBT → zlib → r.X.Z.mca               │
               └───────────────────────────────────────────────────────────┘
                                        │
                     world.py: level.dat, data pack, preview map
```

### 2.1 City model (`model.py`)

The model is built once, in about 17 seconds for the whole city, and then shared with every worker.

| Step | What the code does | Result |
|---|---|---|
| Read | pyshp reads the shapes and the six fields. Every coordinate of a layer is reprojected in one vectorised call (`shapely.transform`), and invalid polygons are repaired (`make_valid`). | Geometries in world coordinates |
| Extent | Union of the extent polygons | Model bounds |
| Terrain grid | SRTM sampled and smoothed; negative values set to 0 | `c_elev` |
| Sea | Low cells joined to the grid border by connected-component labelling, then blurred by 1.2 cells for a smooth coast | `c_sea` (0 to 1) |
| Depth | Euclidean distance to land, scaled and clipped | `c_depth` |
| Coast band | Sea near a beach polygon | `c_band` |
| Roads | Buffered, then sorted from tier 4 to tier 1 so the larger roads are drawn last | Layer and STRtree |
| Water | Polygons, plus buffered stream lines | Layer and STRtree |
| Rails | Each centre line is sampled 4 times per metre and floored to cells. A diagonal step gets an elbow cell. Vectorised, then de-duplicated with `np.unique`. | `rail_cells` (N × 2) |
| Buildings | Base y from the terrain at the footprint's representative point; the top is capped at the top of the world | Layer, `building_top`, `building_block` |
| Markers | Points floored to cells | `marker_cells`, `marker_blocks` |

### 2.2 Region build (`tile.py`)

A region is worked on as 528 × 528 columns: the 512 × 512 region plus 8 columns on every side. The extra border lets wall edges, water levelling and rail shapes see across into the next region. Only the 512 × 512 core is written.

1. **Early out.** A region of plain open sea with no features is not written. It takes under 0.1 s.
2. **Column grids.** Ground y, water top, surface block, subsoil block and biome are sampled from the model's grids.
3. **Rasterise.** Each layer is burned in with `rasterio.features.rasterize`, using only the features the STRtree returns for this window.
4. **Apply the layers** in order.
5. **Assemble the volume** as `uint8[h, 512, 512]`, one byte per block. h is the region's tallest column rounded up to whole sections plus a margin. The columns are filled from bedrock up, then the decks, sea plants, building shells, rails, vegetation and markers are added.
6. **Random choices.** Vegetation and seabed choices hash (x, z, seed, salt) with splitmix64. Thus they do not depend on region order or the number of workers, regions join without seams, and the same data always gives the same world.
7. **Write.** Heightmaps are computed and each chunk is encoded. Chunks that match the flat ocean the game would generate anyway are skipped.

A dense city region (1,024 chunks) takes about 1.5 s on one worker.

## 3. Output format

### 3.1 World folder

```
output/<world name>/
├── level.dat                  gzip-compressed NBT: world settings
├── datapacks/mumbai_height/   sets the world's height range
└── region/
    └── r.<rx>.<rz>.mca        one file per 512 × 512 block region (Anvil)
output/<world name> - map.png  preview map
```

The region file for block (x, z) is `r.⌊x/512⌋.⌊z/512⌋.mca`.

### 3.2 Region file (`.mca`)

| Offset | Size | Content |
|---|---|---|
| 0 | 4,096 B | Location table: 1,024 big-endian u32 = (sector offset << 8) \| sector count. Index = (cx mod 32) + 32·(cz mod 32). 0 means the chunk is absent, and the game generates it as flat ocean. |
| 4,096 | 4,096 B | Timestamp table: 1,024 big-endian u32 (Unix seconds) |
| 8,192 | n × 4,096 B | Chunks, each padded to whole 4 KiB sectors: u32 length (big-endian), u8 compression = 2 (zlib), then the zlib-compressed NBT |

Chunks are written in z-major order from sector 2. A chunk may use at most 255 sectors.

### 3.3 Chunk NBT (Java 1.20.1, DataVersion 3465)

```
(root) Compound
├── DataVersion               Int      3465
├── xPos, yPos, zPos          Int      chunk coordinates; yPos = 0 (lowest section)
├── Status                    String   "minecraft:full"
├── LastUpdate, InhabitedTime Long     0
├── isLightOn                 Byte     0  → the game works out light on first load
├── sections  List<Compound>  36 sections, Y = 0 … 35
│   └── { Y: Byte,
│         block_states: { palette: List<{Name, Properties?}>, data: LongArray (absent if 1 entry) },
│         biomes:       { palette: List<String>,              data: LongArray (absent if 1 entry) } }
├── Heightmaps  Compound      LongArray[43] each: 256 columns × 10 bits
│   ├── MOTION_BLOCKING             top solid-or-fluid block + 1
│   ├── MOTION_BLOCKING_NO_LEAVES   same, ignoring leaves
│   ├── OCEAN_FLOOR                 top solid block + 1
│   └── WORLD_SURFACE               top non-air block + 1
├── block_entities, block_ticks, fluid_ticks   empty Lists
└── structures  { References: {}, starts: {} }
```

**Block storage per section:**
* **Palette:** the distinct block states in the section, for example `{Name: "minecraft:rail", Properties: {shape: "north_east"}}`. A section with only one state has no `data` array. Sections above a region's assembled volume are written this way, as air.
* **Indices:** each of the 4,096 blocks (in y, z, x order) stores its palette index in *b* bits, where b = max(4, ⌈log₂ palette size⌉).
* **Packing (the 1.16+ rule):** ⌊64 / b⌋ indices per 64-bit long, least significant bits first. An index never spans two longs, and the leftover high bits are zero. The array length is ⌈4096 / ⌊64/b⌋⌉.
* **Biomes:** 4 × 4 × 4 cells per section (index y·16 + z·4 + x), with a palette of biome names and ⌈log₂ palette size⌉ bits per cell. They are sampled at the centre of each 4 × 4 column cell and are the same at every height.
* **Heightmaps** use the same packing at ⌈log₂ 577⌉ = 10 bits per column (6 per long, index z·16 + x), counted from the bottom of the world.

### 3.4 `level.dat` and the height data pack

`level.dat` is a gzip-compressed NBT `Data` compound:

| Key | Value |
|---|---|
| `DataVersion`, `Version` | 3465, {Name "1.20.1", Series "main", Snapshot 0} |
| `WorldGenSettings.dimensions` | The overworld uses the `flat` generator, layered like the model's open sea, with biome ocean and no features, lakes or structures. The Nether and End use the vanilla noise generators. |
| `WorldGenSettings.seed` | `world.seed` |
| `DataPacks.Enabled` | `vanilla`, `file/mumbai_height` |
| `enabled_features` | `minecraft:vanilla` |
| `GameType`, `Difficulty`, `allowCommands` | 1 (creative), 0 (peaceful), 1 |
| `DayTime`, `raining`, `thundering` | 6000 (midday), 0, 0 |
| `GameRules` | doDaylightCycle, doWeatherCycle, doMobSpawning, doFireTick, mobGriefing, doTraderSpawning and doPatrolSpawning = false; randomTickSpeed = 0; keepInventory = true |
| `SpawnX/Y/Z` | 0, ground + 2, 0 |

`datapacks/mumbai_height/` holds `pack.mcmeta` (pack format 15 for 1.20.1, with `supported_formats` 15 to 99 so that newer versions accept it) and `data/minecraft/dimension_type/overworld.json`. That file replaces the vanilla overworld range of y −64 to 319 with min_y = 0 and height = 576. Every other field keeps its vanilla value, except that monsters need light level 0 to spawn. The pack is inside the world folder and enabled in `level.dat`, so nothing has to be installed.

### 3.5 Block states

Inside the generator, each block state is a `uint8` index into `blocks.STATES`. There are 73 states, and 0 is air. Names are 1.20.1 identifiers, which newer versions of the game upgrade on load (for example `grass` becomes `short_grass` in 1.20.3). `blocks.py` lists the legacy `ID:Data` code next to each state.

### 3.6 Preview map (`… - map.png`)

An RGB PNG at 1 pixel per 4 × 4 blocks, north up. Each pixel is the colour of the top block (`blocks.PREVIEW_COLOURS`), shaded by the height difference to its north-west neighbour. Areas that were not built are drawn sea blue.

## 4. Checking the output

`python -m mumbai_mc inspect <world>` reads the world back with its own NBT and Anvil decoder (`inspect_world.py`), which shares no code with the writer. It checks every region header and chunk, the section packing, that every chunk's DataVersion matches `level.dat`, and the data pack's height range, and then counts the blocks.

We also opened the Gateway of India sample with the separate Amulet library. It reads the world as Java DataVersion 3465 with a height of 576 blocks from y 0, and 3,000 randomly sampled blocks matched what the generator placed.

After the code was made faster, the Gateway of India build was compared with the earlier build: the contents of all 45 region files were identical byte for byte.
