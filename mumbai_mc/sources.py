"""Readers for the input GIS data (shapefiles and SRTM .hgt tiles)."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import shapefile  # pyshp
import shapely
from scipy.ndimage import map_coordinates
from shapely.geometry import shape


# Attribute fields the model reads; other DBF columns are not decoded.
FIELDS = ("fclass", "width", "tunnel", "heights", "levels", "Type")


def read_shapefile(path: Path, frames) -> list[tuple[object, dict]]:
    """Return [(geometry in world coordinates, attributes)] for every record."""
    reader = shapefile.Reader(str(path))
    fields = [f[0] for f in reader.fields[1:] if f[0] in FIELDS]
    recs = [(s, r) for s, r in zip(reader.shapes(), reader.records(fields=fields))
            if s.shapeType != shapefile.NULL and s.points]
    geoms = np.array([shape(s.__geo_interface__) for s, _ in recs], dtype=object)
    geoms = shapely.transform(geoms, frames.source_to_world)       # one reprojection call
    bad = ~shapely.is_valid(geoms)
    geoms[bad] = shapely.make_valid(geoms[bad])
    return [(g, r.as_dict()) for g, (_, r) in zip(geoms, recs) if not g.is_empty]


class SRTM:
    """Mosaic of 1 arc-second SRTM .hgt tiles with bilinear sampling (lon/lat)."""

    def __init__(self, folder: Path):
        tiles = {}
        for p in Path(folder).rglob("*.hgt"):
            m = re.match(r"([NS])(\d{2})([EW])(\d{3})", p.name.upper())
            if not m:
                continue
            lat = int(m[2]) * (1 if m[1] == "N" else -1)
            lon = int(m[4]) * (1 if m[3] == "E" else -1)
            raw = np.fromfile(p, ">i2")
            n = int(round(np.sqrt(raw.size)))
            tiles[(lat, lon)] = raw.reshape(n, n)
        if not tiles:
            raise FileNotFoundError(f"No .hgt tiles found in {folder}")
        n = next(iter(tiles.values())).shape[0]
        self.step = n - 1
        lats = [k[0] for k in tiles]
        lons = [k[1] for k in tiles]
        self.lat_top = max(lats) + 1
        self.lon_left = min(lons)
        rows = (max(lats) - min(lats) + 1) * self.step + 1
        cols = (max(lons) - min(lons) + 1) * self.step + 1
        self.grid = np.zeros((rows, cols), np.float32)
        for (lat, lon), arr in tiles.items():
            r0 = (self.lat_top - 1 - lat) * self.step
            c0 = (lon - self.lon_left) * self.step
            a = arr.astype(np.float32)
            a[arr == -32768] = 0.0                     # voids -> sea level
            self.grid[r0:r0 + n, c0:c0 + n] = a

    def sample(self, lon, lat) -> np.ndarray:
        r = (self.lat_top - np.asarray(lat)) * self.step
        c = (np.asarray(lon) - self.lon_left) * self.step
        return map_coordinates(self.grid, [r, c], order=1, mode="nearest")
