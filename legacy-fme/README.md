# Earlier FME build (for reference)

Before the Python generator, we built the Mumbai world in FME (Feature Manipulation Engine) by Safe Software. This folder keeps that work as it was, as a record of how the project started. Nothing in here is needed to run the current generator.

## What is in here

| Path | What it is |
|---|---|
| `workspaces/DEM Render.fmw` | The FME workspace we used for the render. It reads the DEM and the shapefiles, sorts roads into tiers, buffers them, raises buildings from their floors and heights, and writes the Minecraft world. |
| `workspaces/Mumbai (earlier version).fmw` | An earlier version of the same workspace. |
| `docs/FME Guide.docx` | Our guide to how FME works and how we used it for Minecraft (readers, transformers, writers, and special blocks like vegetation and rails). |
| `docs/Variables in FME.docx` | The values we set in FME: road widths, storey height, shoreline buffer, and the three block matrices. |
| `docs/Block used in Pre build.docx` | The blocks we chose for each feature, with their block IDs. |
| `docs/Data report.docx` | Where our data came from, what we tried, and why we picked the sets we did. |
| `docs/Instructions for using render.docx` | How to open the FME render in Minecraft. |
| `render/Point cloud test/` | The world FME produced (see below). |

The workspaces open in FME Desktop (saved with build 20787). The file paths inside them point to the computer they were made on (`C:\Users\...\Documents\FME\Modeling data`), so the readers have to be pointed at `data/` in this repository before they can run.

## The FME render

`render/Point cloud test/` is the world the workspace produced on 22 October 2020, unzipped and exactly as FME wrote it (2.5 GB, 660 region files). To open it, copy the `Point cloud test` folder into the Minecraft saves folder, as `docs/Instructions for using render.docx` explains. It needs Minecraft 1.15.2 or newer.

## Why we moved off FME

The Python generator uses the same rules, blocks and values as the documents above. We moved because FME is paid software, which made the project hard to share, run and change. A few problems with the FME build were fixed along the way:

* It worked directly in BC Albers, which distorts Mumbai. The generator now reprojects to UTM.
* Its world stopped at 256 blocks, which cut off the tops of the hills. The generator now uses a taller world.
* Rails had to be checked by hand on slopes. The generator now works out curves and slopes from the neighbouring track.
