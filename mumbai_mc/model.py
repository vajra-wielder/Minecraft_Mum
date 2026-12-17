"""City model: terrain grids and every layer in world coordinates, built once and shared with the workers."""
from __future__ import annotations

import logging
import math

import numpy as np
import shapely
from rasterio import features
from rasterio.transform import Affine
from scipy import ndimage
from shapely.strtree import STRtree

from . import blocks
from .geo import Frames
from .sources import SRTM, read_shapefile

log = logging.getLogger(__name__)

PARK_CLASSES = ["park", "farm", "meadow", "nature_reserve", "grass", "scrub",
                "forest", "recreation_ground"]


class Layer:
    """Geometries + integer values with a spatial index."""

    def __init__(self, geoms, values):
        self.geoms = np.array(geoms, dtype=object)
        self.values = np.asarray(values)
        self.tree = STRtree(self.geoms) if len(self.geoms) else None

    def query(self, box):
        if self.tree is None:
            return np.zeros(0, int)
        return np.sort(self.tree.query(box))


class Model:
    def __init__(self, cfg):
        self.cfg = cfg
        self.frames = Frames(cfg)
        w, t = cfg["world"], cfg["terrain"]
        self.scale = float(w["scale"])
        self.sea_level = int(w["sea_level"])
        self.max_y = int(t["max_height"])
        self.seed = int(w["seed"])
        self._load_extent()
        self._build_terrain()
        self._load_layers()

    # ------------------------------------------------------------------
    def _load_extent(self):
        geoms = [g for g, _ in read_shapefile(self.cfg.path("data", "extent"), self.frames)]
        self.extent = shapely.union_all(geoms)
        minx, minz, maxx, maxz = self.extent.bounds
        self.bounds = (math.floor(minx), math.floor(minz), math.ceil(maxx), math.ceil(maxz))
        log.info("Extent: x %d..%d, z %d..%d (%.1f x %.1f km)", self.bounds[0], self.bounds[2],
                 self.bounds[1], self.bounds[3], (maxx - minx) / 1000 / self.scale,
                 (maxz - minz) / 1000 / self.scale)

    # ------------------------------------------------------------------
    def _build_terrain(self):
        """Coarse grids: elevation, sea mask, sea depth (all in world units)."""
        t = self.cfg["terrain"]
        res = float(t["coarse_resolution"]) * self.scale
        margin = 64 + 4 * res
        x0, z0 = self.bounds[0] - margin, self.bounds[1] - margin
        nx = int(math.ceil((self.bounds[2] + margin - x0) / res)) + 1
        nz = int(math.ceil((self.bounds[3] + margin - z0) / res)) + 1
        self.c_x0, self.c_z0, self.c_res = x0, z0, res
        xs = x0 + np.arange(nx) * res
        zs = z0 + np.arange(nz) * res
        gx, gz = np.meshgrid(xs, zs)
        lon, lat = self.frames.world_to_lonlat(gx.ravel(), gz.ravel())
        srtm = SRTM(self.cfg.path("data", "dem_tiles"))
        elev = srtm.sample(lon, lat).reshape(nz, nx).astype(np.float32)
        # the sea / land split below uses the unsmoothed values
        smooth = float(t.get("dem_smoothing", 0.0))
        land_elev = elev
        if smooth > 0:
            land_elev = ndimage.gaussian_filter(elev, smooth / float(t["coarse_resolution"]))
        self.c_elev = np.maximum(land_elev, 0.0) * self.scale

        transform = Affine(res, 0, x0 - res / 2, 0, res, z0 - res / 2)
        inside = features.rasterize([(self.extent, 1)], out_shape=(nz, nx),
                                    transform=transform, fill=0, dtype="uint8").astype(bool)
        low = (elev <= 0.0) | ~inside
        lab, _ = ndimage.label(low)
        border = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
        sea = np.isin(lab, border[border > 0])
        self.c_sea = ndimage.gaussian_filter(sea.astype(np.float32), 1.2)
        dist = ndimage.distance_transform_edt(sea) * float(t["coarse_resolution"])  # metres
        depth = 1.0 + dist * float(t["sea_depth_per_100m"]) / 100.0
        # whole blocks, so open-sea columns match the flat generator
        self.sea_max_depth = max(1, int(round(float(t["sea_max_depth"]) * self.scale)))
        self.c_depth = np.clip(depth * self.scale, 1.0, self.sea_max_depth).astype(np.float32)

        beaches = read_shapefile(self.cfg.path("data", "beaches"), self.frames)
        self.beaches = Layer([g for g, _ in beaches], np.ones(len(beaches), np.int32))
        bmask = np.zeros((nz, nx), np.uint8)
        if beaches:
            bmask = features.rasterize([(g, 1) for g, _ in beaches], out_shape=(nz, nx),
                                       transform=transform, fill=0, dtype="uint8")
        bdist = ndimage.distance_transform_edt(bmask == 0) * float(t["coarse_resolution"])
        self.c_band = ((bdist <= float(self.cfg["coast"]["band_width"])) & sea).astype(np.float32)
        log.info("Terrain grid %d x %d at %.0f m; max elevation %.0f m", nx, nz,
                 t["coarse_resolution"], float(elev.max()))

    def sample(self, grid, x, z, order=1):
        r = (np.asarray(z) - self.c_z0) / self.c_res
        c = (np.asarray(x) - self.c_x0) / self.c_res
        return ndimage.map_coordinates(grid, [r, c], order=order, mode="nearest")

    def ground_y(self, x, z):
        """Ground y for land at world positions (uses the coarse elevation)."""
        e = self.sample(self.c_elev, x, z)
        return self.sea_level + np.maximum(1, np.rint(e)).astype(np.int32)

    # ------------------------------------------------------------------
    def _load_layers(self):
        cfg, s = self.cfg, self.scale
        f = self.frames

        parks = read_shapefile(cfg.path("data", "parks"), f)
        self.parks = Layer([g for g, _ in parks],
                           [PARK_CLASSES.index(a.get("fclass")) if a.get("fclass") in PARK_CLASSES else 0
                            for _, a in parks])

        wcfg = cfg["water"]
        water = [g for g, _ in read_shapefile(cfg.path("data", "water"), f)]
        for g, a in read_shapefile(cfg.path("data", "streams"), f):
            width = float(a.get("width") or 0) or float(wcfg["default_width"])
            water.append(g.buffer(width * s / 2, quad_segs=4))
        self.water = Layer(water, np.ones(len(water), np.int32))

        rcfg = cfg["roads"]
        tiers = {name: 1 for name in rcfg["tier1"]}
        tiers.update({name: 2 for name in rcfg["tier2"]})
        tiers.update({name: 3 for name in rcfg["tier3"]})
        road_geoms, road_vals = [], []
        for g, a in read_shapefile(cfg.path("data", "roads"), f):
            if rcfg["skip_tunnels"] and a.get("tunnel") == "T":
                continue
            tier = tiers.get(a.get("fclass"), 4)
            width = float(rcfg["widths"][tier - 1])
            road_geoms.append(g.buffer(width * s / 2, quad_segs=2))
            road_vals.append(tier)
        order = np.argsort(-np.asarray(road_vals), kind="stable")   # tier 4 first, tier 1 last
        self.roads = Layer([road_geoms[i] for i in order], [road_vals[i] for i in order])
        self.road_blocks = [blocks.state(b) for b in rcfg["blocks"]]

        self._load_rails()
        self._load_buildings()
        self._load_markers()

    def _load_rails(self):
        cells = [_four_connected_cells(np.asarray(line.coords))
                 for g, a in read_shapefile(self.cfg.path("data", "railways"), self.frames)
                 if not (self.cfg["railways"]["skip_tunnels"] and a.get("tunnel") == "T")
                 for line in getattr(g, "geoms", [g])]
        cells = np.concatenate(cells) if cells else np.zeros((0, 2), np.int64)
        self.rail_cells = np.unique(cells, axis=0)               # sorted by x, then z
        log.info("Railways: %d track cells", len(self.rail_cells))

    def _load_buildings(self):
        b = self.cfg["buildings"]
        geoms, block_ids, tops = [], [], []
        recs = read_shapefile(self.cfg.path("data", "buildings"), self.frames)
        cent = np.array([g.representative_point().coords[0] for g, _ in recs]).reshape(-1, 2)
        base = self.ground_y(cent[:, 0], cent[:, 1]) if len(recs) else np.zeros(0, int)
        for (g, a), y0 in zip(recs, base):
            height = (b["use_height_attribute"] and _positive(a.get("heights"))) or \
                (_positive(a.get("levels")) or 0) * float(b["storey_height"]) or float(b["default_height"])
            geoms.append(g)
            block_ids.append(blocks.BUILDING_BLOCKS.get(a.get("fclass"), blocks.BUILDING_DEFAULT))
            tops.append(min(self.max_y, int(y0) + max(2, int(round(height * self.scale)))))
        self.buildings = Layer(geoms, np.arange(len(geoms), dtype=np.int32) + 1)
        self.building_block = np.array([0] + block_ids, np.uint8)
        self.building_top = np.array([0] + tops, np.int32)
        log.info("Buildings: %d", len(geoms))

    def _load_markers(self):
        pts, ids = [], []
        for g, a in read_shapefile(self.cfg.path("data", "markers"), self.frames):
            for p in getattr(g, "geoms", [g]):
                pts.append((math.floor(p.x), math.floor(p.y)))
                ids.append(blocks.MARKER_BLOCKS.get(a.get("Type"), blocks.MARKER_DEFAULT))
        self.marker_cells = np.array(pts, np.int64).reshape(-1, 2)
        self.marker_blocks = np.array(ids, np.uint8)
        log.info("Markers: %d", len(pts))


def _positive(v):
    """float(v) if it is a positive number, else None."""
    try:
        return float(v) if float(v) > 0 else None
    except (TypeError, ValueError):
        return None


def _four_connected_cells(coords: np.ndarray) -> np.ndarray:
    """Cells crossed by a polyline, joined edge-to-edge (rails cannot run diagonally)."""
    if len(coords) < 2:
        return np.zeros((0, 2), np.int64)
    a, b = coords[:-1], coords[1:]
    n = np.maximum(2, (np.hypot(*(b - a).T) * 4).astype(int) + 1)      # samples per segment
    seg = np.repeat(np.arange(len(a)), n)
    i = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
    t = i * np.repeat(1.0 / (n - 1), n)                    # as np.linspace(0, 1, n) ...
    t[np.cumsum(n) - 1] = 1.0                              # ... whose last sample is exact
    cells = np.floor(a[seg] + (b - a)[seg] * t[:, None]).astype(np.int64)
    cells = cells[np.r_[True, np.any(cells[1:] != cells[:-1], axis=1)]]
    prev, nxt = cells[:-1], cells[1:]
    elbow = np.column_stack([nxt[:, 0], prev[:, 1]])                     # for diagonal steps
    diag = (prev[:, 0] != nxt[:, 0]) & (prev[:, 1] != nxt[:, 1])
    steps = np.stack([elbow, nxt], axis=1)                               # [elbow, cell] per step
    keep = np.column_stack([diag, np.ones_like(diag)])
    return np.concatenate([cells[:1], steps[keep]])
