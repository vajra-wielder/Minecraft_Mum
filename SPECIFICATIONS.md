# Model Specifications — Mumbai 1:1 in Minecraft

Every value comes from `config/mumbai.toml`, and its config key is given next to it.

## 1. Summary

| Item | Value |
|---|---|
| Area | The Greater Mumbai extent polygon, 36.5 km east–west × 47.0 km north–south |
| Scale | 1 block = 1 m, horizontally and vertically (`world.scale`) |
| World origin (0, 0) | Gateway of India, 18.92197° N 72.83466° E |
| Sea level | y 40, which is 0 m elevation (`world.sea_level`) |
| Height range | y 0 to 575 |
| Output | Minecraft Java Edition world, 1.20.1 format |

## 2. Coordinate systems

The map layers are stored in NAD83 / BC Albers (EPSG:3005), the projection we used for the FME build, but moved to a local origin. Their `.prj` files say plain EPSG:3005, so the move is not recorded anywhere in the files. The shift, (−5,370,558.1, +11,062,915.1) m, was found in the original project. The generator adds this shift back to get true BC Albers coordinates (`data.source_offset_x`, `data.source_offset_y`, `data.source_crs`).

BC Albers is centred on British Columbia. Used directly for Mumbai, it turns the city by about 133° and stretches it. Thus the generator reprojects everything to WGS 84 / UTM zone 43N (EPSG:32643, `data.model_crs`), the standard metric grid for Mumbai, which keeps distances and north correct.

Minecraft coordinates come from UTM:

```
x = (Easting  − E₀) × scale        east  = +x
z = (N₀ − Northing) × scale        south = +z
y = sea_level + round(elevation × scale)
```

where (E₀, N₀) is the UTM position of the Gateway of India. North on the map is −z in the game, and at full scale 1,000 blocks is one kilometre.

## 3. How the world is built

### 3.1 Terrain and sea

* The SRTM elevation is sampled onto a 10 m grid (`terrain.coarse_resolution`) and smoothed with a Gaussian of 60 m (`terrain.dem_smoothing`). SRTM measures rooftops and tree canopy as well as the ground, and the smoothing takes those bumps out of dense blocks. The grid is then interpolated to every block column.
* Sea is every cell at or below 0 m that connects to the open sea, plus everything outside the extent polygon. The seabed slopes away from the shore at 4 m per 100 m (`terrain.sea_depth_per_100m`) down to at most 12 m (`terrain.sea_max_depth`).
* A land column, from the top down, is the surface block, 3 dirt, stone, and bedrock at y 0. A sea column is the seabed block, 3 sand, stone and bedrock, with water up to sea level.
* Beyond the model the world carries on as flat ocean: bedrock, stone, 4 sand up to y 28, and water up to y 40.

### 3.2 Layer order

The layers are applied in this order, and a later layer replaces an earlier one where they overlap:

terrain → seabed → beaches → parks → inland water → roads → railways → buildings → vegetation → markers

### 3.3 Rules per layer

| Layer | Rule |
|---|---|
| Seabed | Shallow seabed is patterned by Matrix 1. Within 75 m of a beach (`coast.band_width`), seabed patches of 25 m (`coast.patch_size`) get sea plants by Matrix 2. |
| Beaches | The surface and subsoil become sand. |
| Parks | The surface becomes grass block. Vegetation points sit on a 3 m lattice (`greenery.cell_size`) and are chosen by Matrix 3. |
| Inland water | Water polygons, plus stream lines widened to their `width` attribute, or 6 m when there is none (`water.default_width`). The water surface is levelled to one block below the lowest bank within 9 m, but never below sea level. Water is 2 blocks deep (`water.depth`) on a sand bed. |
| Roads | Road lines are widened to their tier width and paint the ground surface. Over water they become a deck one block above the water. Tunnels are left out. |
| Railways | Track centre lines are traced cell by cell with no diagonal steps, so the rails connect. Each rail's shape (straight, curve or slope) comes from the track cells around it. Tunnels are left out. |
| Buildings | The footprint is raised from the ground level at its centre. The height is the `heights` attribute if there is one, otherwise `levels` × 3 m (`buildings.storey_height`), otherwise 10 m (`buildings.default_height`). Buildings are hollow shells with outer walls and a roof. |
| Markers | A 3-block stained glass pillar on top of whatever stands at the point. |

### 3.4 Biomes

Ocean for the sea, River for inland water, Beach for beaches and Plains for all other land, at Minecraft's 4 × 4 biome resolution.

## 4. Block legend

The legacy `ID:Data` codes are the ones from our original FME specification.

### Terrain, water and coast
| Feature | Block | Legacy ID:Data |
|---|---|---|
| Land surface | Dirt | 3:0 |
| Park ground | Grass Block | 2:0 |
| Sea, lakes and rivers | Water | 9:0 |
| Beach | Sand | 12:0 |
| Seabed | Gravel / Sand / Dirt / Clay (Matrix 1) | 13 / 12 / 3 / 82 |
| Sea plants | Seagrass / Kelp (Matrix 2) | — |
| Bottom of the world | Bedrock | 7:0 |

### Buildings (glazed terracotta by land use)
| `fclass` | Block | Legacy ID |
|---|---|---|
| worship | White Glazed Terracotta | 235 |
| commercial | Orange Glazed Terracotta | 236 |
| leisure | Magenta Glazed Terracotta | 237 |
| residence | Light Blue Glazed Terracotta | 238 |
| industrial | Gray Glazed Terracotta | 242 |
| civic | Light Gray Glazed Terracotta | 243 |
| transport | Brown Glazed Terracotta | 247 |
| structures, educational, other | Black Glazed Terracotta | 250 |

### Roads (widths in `roads.widths`)
| Tier | OSM `fclass` | Width | Block | Legacy ID:Data |
|---|---|---|---|---|
| 1 | primary, motorway and their links | 8 m | Gray Concrete | 251:7 |
| 2 | secondary, trunk and their links | 6 m | Obsidian | 49:0 |
| 3 | tertiary and its link, residential, unclassified, service, living street, cycleway | 4 m | Stone | 1:0 |
| 4 | all others (footway, path, steps, track, pedestrian and so on) | 3 m | Dirt Path | 208:0 |

### Railways
| Track | Block | Legacy ID |
|---|---|---|
| Straight or sloped | Powered Rail on a Block of Redstone | 27 (152) |
| Curve | Rail on Gravel | 66 (13) |

### Markers (stained glass by `Type`)
| Type | Block | Legacy ID:Data |
|---|---|---|
| Area type | Orange Stained Glass | 95:1 |
| POI | Magenta Stained Glass | 95:2 |
| Road details | Light Blue Stained Glass | 95:3 |
| Worship | Yellow Stained Glass | 95:4 |
| Stations | Lime Stained Glass | 95:5 |

### Vegetation
| Type | Blocks | Legacy ID |
|---|---|---|
| Tree | Oak, spruce, birch, jungle, acacia or dark oak, with a trunk of 4 to 6 blocks and leaves that do not decay (or a sapling, with `trees = "sapling"`) | 17/18 (6:0–6:5) |
| Flower | Poppy, blue orchid, allium, azure bluet, the 4 tulips, oxeye daisy | 38:0–38:8 |
| Grass | Grass | 31:1 |

## 5. Matrices

### Matrix 1 — Underwater terrain (weights out of 10)
| Gravel | Sand | Dirt | Clay |
|---|---|---|---|
| 2 | 6 | 1 | 1 |

### Matrix 2 — Ocean vegetation (weights out of 10)
| Seagrass | Kelp | None |
|---|---|---|
| 3 | 3 | 4 |

In a planted patch, 60% of the columns get the plant. Kelp grows to a random height below the water surface.

### Matrix 3 — Vegetation per park class (weights out of 10)
| `fclass` | Tree | Flower | Grass | Air |
|---|---|---|---|---|
| park | 2 | 4 | 4 | 0 |
| farm | 1 | 8 | 1 | 0 |
| meadow | 1 | 5 | 3 | 1 |
| nature_reserve | 5 | 2 | 3 | 0 |
| grass | 0 | 2 | 6 | 2 |
| scrub | 5 | 0 | 4 | 1 |
| forest | 6 | 2 | 2 | 0 |
| recreation_ground | 1 | 1 | 4 | 4 |

## 6. Limits

* **Height.** Everything up to 535 m above sea level fits. That covers the 496 m summit in Sanjay Gandhi National Park and the tallest tower in the data (504 m). Anything higher would be cut flat.
* **Terrain detail.** SRTM is a 30 m model, so small slopes and embankments are smoothed out, and the ground can sit slightly high under thick trees or dense buildings.
* **Sea depth.** There is no measured depth data, so the depth comes from the distance to the shore.
* **Buildings.** Most buildings in the data have no height, so they get the default height. They have no floors inside.
* **Tunnels and raised structures.** Tunnels are left out. Flyovers, bridges and the metro lie on the ground, except where they cross water.
