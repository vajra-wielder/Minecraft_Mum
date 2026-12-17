# Mumbai 1:1 in Minecraft

This project builds Mumbai in Minecraft at a scale of one metre to one block. It takes elevation data and map layers of the city and turns them into a Minecraft world that can be opened like any other save. Every road, railway line, park, beach, lake and building outline in the data is placed where it really is.

The world is generated in two parts. Terrain generation uses the Digital Elevation Model from a NASA project (SRTM) to make the landmass of Greater Mumbai and the sea around it. Structure generation then places the buildings, roads, railways, parks, water bodies and markers on top of that land. Both parts are combined into one point cloud and written straight into Minecraft region files. We piggy back off Minecraft's world generation and point cloud math to handle the interactivity of the map and player immersion.

The generator is written in Python. We first built this in FME, and that earlier build is kept in `legacy-fme/` along with why we moved away from it.

## Documents

| File | What it covers |
|---|---|
| `README.md` | Setting up, running the generator and opening the world |
| `SPECIFICATIONS.md` | The model: coordinate systems, how terrain and each layer are built, the blocks used, the settings and the limits |
| `DATA_AND_FORMAT.md` | The files: every input dataset, how the code processes it, and the exact format of what is written |
| `legacy-fme/README.md` | The earlier FME build and what changed since |

## What you need

* Windows, macOS or Linux, with Python 3.11 or newer.
* Building the city model in an 11th Gen Intel(R) Core i5-1145G7 with 4 Cores takes about 2 GB for 30 minutes, and each worker process takes about 0.7 GB on top of that. If you have less memory, use fewer workers (`--workers 2`).
* Disk space for the world you build (see the table below).
* Minecraft Java Edition 1.20.1 or newer, and a launcher, to open the world.

All the data is already in this repository. Nothing is downloaded during a build.

Install the Python packages from the repository folder:

```bash
python -m pip install -r requirements.txt
```

## Building a world

All commands are run from the repository folder.

| Build | Command | Time (4 cores) | Size |
|---|---|---|---|
| Gateway of India area | `python -m mumbai_mc build --area gateway` | under 1 minute | 170 MB |
| Whole city at 1:4 (1 block = 4 m) | `python -m mumbai_mc build --scale 0.25 --name "Mumbai 1-4"` | about 3 minutes | 900 MB |
| Whole city at 1:1 (3,663 regions) | `python -m mumbai_mc build` | — | 13 GB |

The Gateway area is the quickest way to see it working. The 1:4 build is useful for getting a feel of the whole layout.

To list the named areas:

```bash
python -m mumbai_mc areas
```

To build any other part of the city, give its corners as south, west, north, east in degrees. For example, Bandra:

```bash
python -m mumbai_mc build --bbox 19.05,72.82,19.10,72.86 --name "Bandra 1-1"
```

Each build writes the world to `output/<world name>/` and a top-down map of it to `output/<world name> - map.png`. The `output/` folder is not part of the repository.

Other options are `--workers N`, `--output DIR`, `--config FILE`, `--max-regions N` (stop early, for a quick test) and `--clean` (delete the old world first).

To check a world after building it:

```bash
python -m mumbai_mc inspect "output/Mumbai 1-1"
```

This reads the world back, checks its format and counts the blocks.

## Opening the world in Minecraft

The world folder has to go into the Minecraft saves folder. For the ready-made sample, unzip `sample/Mumbai 1-1 sample - Gateway of India.zip` first. For your own build, take the folder from `output/`.

* On Windows, press the Windows key + R, type `%appdata%` and press enter. The `.minecraft` folder has a `saves` folder inside it.
* On Mac, it is `~/Library/Application Support/minecraft/saves`.
* On Linux, it is `~/.minecraft/saves`.

Then open the world from Singleplayer. You start at the Gateway of India in Creative mode. The game rules are set so that nothing in the city changes on its own.

The world carries a small data pack that raises the height limit so the hills and tallest towers fit. Because of it, Minecraft may warn about experimental settings when you open the world. That is expected and fine to accept, and so is the offer to upgrade the world in newer versions.

## Viewing the demo without Minecraft

Double-click `demo/index.html`. It shows two built areas in 3D (Girgaon from Nana Chowk to C.P. Tank, and the Gateway of India with Fort) with street, bird's eye and wireframe views. It needs an internet connection, because the 3D library is loaded from the web, and a browser with WebGL, which all recent browsers have.

## Changing the model

Every value the model uses is in `config/mumbai.toml`, with a comment next to each one. Values were chosen arbitrarily and for aesthetical difference, works if you have mod packs you want to introduce or update to new blocks. Copy the file, change what you want, and pass it in with `--config`:

```bash
python -m mumbai_mc build --config my_config.toml --area gateway
```

Paths inside a config file are read relative to where that file is.

## Files

The shapefile sets in `data/vector/` and the 660 region files of the FME render are shown one line each.

```
Minecraft_Mum/
├── README.md
├── SPECIFICATIONS.md
├── DATA_AND_FORMAT.md
├── LICENSE                         MIT licence
├── requirements.txt                Python packages
├── .gitignore                      keeps output/ and caches out of git
│
├── mumbai_mc/                      the generator
│   ├── __init__.py                 version number
│   ├── __main__.py                 commands: build, areas, inspect
│   ├── config.py                   reads the config file
│   ├── geo.py                      coordinate conversions
│   ├── sources.py                  reads the shapefiles and elevation tiles
│   ├── model.py                    builds the city model
│   ├── tile.py                     builds each 512 × 512 region
│   ├── anvil.py                    writes the region files
│   ├── nbt.py                      writes Minecraft's NBT data format
│   ├── blocks.py                   block list and map colours
│   ├── world.py                    runs the build, writes level.dat and the data pack
│   └── inspect_world.py            reads a world back to check it
│
├── config/
│   └── mumbai.toml                 every model value
│
├── data/
│   ├── dem/srtm/                   elevation tiles
│   │   ├── N18E072.hgt
│   │   ├── N18E073.hgt
│   │   ├── N19E072.hgt
│   │   └── N19E073.hgt
│   └── vector/                     map layers (shapefile sets)
│       ├── Greater Bombay Polygon/
│       ├── Building outlines/
│       ├── Roads/
│       ├── Railway lines/
│       ├── Parks _ Gardens/
│       ├── Beaches/
│       ├── Wetland and Water prints/
│       ├── Drains and Streams/
│       └── Markers/
│
├── sample/
│   ├── Mumbai 1-1 sample - Gateway of India.zip        ready-to-play world
│   ├── Mumbai 1-1 sample - Gateway of India - map.png  its top-down map
│   └── Full city map (preview).png                     map of the 1:4 build
│
├── demo/                           3D view in the browser
│   ├── index.html                  the page
│   ├── girgaon.data.js             Girgaon blocks
│   ├── girgaon-zoom.webp           Girgaon map
│   ├── gateway.data.js             Gateway of India blocks
│   ├── gateway-zoom.webp           Gateway of India map
│   ├── city-map.webp               whole city map
│   └── tools/
│       ├── build_areas.py          builds and exports the two demo areas
│       └── export.py               turns a built world into demo data
│
└── legacy-fme/                     the earlier FME build
    ├── README.md
    ├── workspaces/
    │   ├── DEM Render.fmw
    │   └── Mumbai (earlier version).fmw
    ├── docs/
    │   ├── FME Guide.docx
    │   ├── Variables in FME.docx
    │   ├── Block used in Pre build.docx
    │   ├── Data report.docx
    │   └── Instructions for using render.docx
    └── render/Point cloud test/    the world FME produced
        ├── level.dat
        └── region/                 660 region files
```

## Credits

* Map layers © OpenStreetMap contributors, under the Open Database Licence (ODbL).
* Elevation: NASA Shuttle Radar Topography Mission (SRTM), public domain.
* Code under the MIT licence (`LICENSE`).
