"""Build the block volume of one region (512 x 512 columns) and write it."""
from __future__ import annotations

import numpy as np
from rasterio import features
from rasterio.transform import Affine
from scipy import ndimage
from shapely.geometry import box

from . import anvil, blocks
from .model import PARK_CLASSES

REGION = 512
HALO = 8
BIOME_OCEAN, BIOME_PLAINS, BIOME_RIVER, BIOME_BEACH = 0, 1, 7, 16


# ----------------------------------------------------------------------------
def cell_random(x, z, seed: int, salt: int) -> np.ndarray:
    """Uniform [0, 1) value per integer cell, from a splitmix64 hash."""
    with np.errstate(over="ignore"):
        h = (np.asarray(x, np.int64).astype(np.uint64) * np.uint64(0x9E3779B97F4A7C15)
             ^ np.asarray(z, np.int64).astype(np.uint64) * np.uint64(0xC2B2AE3D27D4EB4F)
             ^ np.uint64((seed * 1000003 + salt) & 0xFFFFFFFFFFFFFFFF))
        h ^= h >> np.uint64(30)
        h *= np.uint64(0xBF58476D1CE4E5B9)
        h ^= h >> np.uint64(27)
        h *= np.uint64(0x94D049BB133111EB)
        h ^= h >> np.uint64(31)
    return (h >> np.uint64(11)).astype(np.float64) / float(1 << 53)


def weighted_choice(u: np.ndarray, weights) -> np.ndarray:
    w = np.asarray(weights, float)
    edges = np.cumsum(w) / w.sum()
    return np.searchsorted(edges, u, side="right").clip(0, len(w) - 1)


# ----------------------------------------------------------------------------
class RegionBuilder:
    def __init__(self, model):
        self.m = model
        cfg = model.cfg
        self.cfg = cfg
        S = model.sea_level
        self.bed = S - model.sea_max_depth
        # open-sea column; chunks that match it are not written
        prof = np.full(anvil.HEIGHT, blocks.AIR, np.uint8)
        prof[0] = blocks.BEDROCK
        prof[1:self.bed - 3] = blocks.STONE
        prof[self.bed - 3:self.bed + 1] = blocks.SAND
        prof[self.bed + 1:S + 1] = blocks.WATER
        self.sea_profile = prof
        coast = cfg["coast"]
        self.seabed_states = [blocks.GRAVEL, blocks.SAND, blocks.DIRT, blocks.CLAY]
        self.seabed_weights = [coast["seabed"][k] for k in ("gravel", "sand", "dirt", "clay")]
        self.plant_weights = [coast["plants"][k] for k in ("seagrass", "kelp", "none")]
        self.surface = blocks.state(cfg["terrain"]["surface_block"])
        g = cfg["greenery"]
        self.veg_matrix = np.array([g["matrix"].get(c, g["matrix"]["park"]) for c in PARK_CLASSES], float)

    # ------------------------------------------------------------------
    def build(self, rx: int, rz: int, out_path) -> tuple[int, np.ndarray | None]:
        m, cfg = self.m, self.cfg
        S, seed, H = m.sea_level, m.seed, HALO
        n = REGION + 2 * H
        x0, z0 = rx * REGION - H, rz * REGION - H
        xs = np.arange(x0, x0 + n)
        zs = np.arange(z0, z0 + n)
        X, Z = np.meshgrid(xs, zs)                   # [z, x]
        win = box(x0, z0, x0 + n, z0 + n)
        transform = Affine(1, 0, x0, 0, 1, z0)
        if self._open_sea(xs, zs, win):
            return 0, None

        def raster(layer, values=None, dtype="int32"):
            idx = layer.query(win)
            if len(idx) == 0:
                return np.zeros((n, n), dtype)
            vals = layer.values[idx] if values is None else values[idx]
            return features.rasterize(zip(layer.geoms[idx], vals.tolist()), out_shape=(n, n),
                                      transform=transform, fill=0, dtype=dtype)

        # ---------------- terrain -------------------------------------
        cx, cz = X + 0.5, Z + 0.5
        sea = m.sample(m.c_sea, cx, cz) > 0.5
        elev = m.sample(m.c_elev, cx, cz)
        depth = np.rint(m.sample(m.c_depth, cx, cz)).astype(np.int32)
        band = m.sample(m.c_band, cx, cz, order=0) > 0.5

        G = np.where(sea, S - depth, S + np.maximum(1, np.rint(elev))).astype(np.int32)
        G = np.clip(G, 2, m.max_y - 1)
        WT = np.where(sea, S, -1).astype(np.int32)              # water top (-1 = none)
        surf = np.full((n, n), self.surface, np.uint8)
        sub = np.full((n, n), blocks.DIRT, np.uint8)
        sub[sea] = blocks.SAND
        biome = np.where(sea, BIOME_OCEAN, BIOME_PLAINS).astype(np.int32)

        # Seabed (Matrix 1)
        patch = float(cfg["coast"]["patch_size"]) * m.scale
        px, pz = np.floor(X / patch).astype(np.int64), np.floor(Z / patch).astype(np.int64)
        shallow = sea & ((depth < m.sea_max_depth) | band)
        mix = np.array(self.seabed_states, np.uint8)[
            weighted_choice(cell_random(px, pz, seed, 1), self.seabed_weights)]
        surf[sea] = blocks.SAND
        surf[shallow] = mix[shallow]

        # Beaches
        beach = raster(m.beaches) > 0
        surf[beach] = blocks.SAND
        sub[beach] = blocks.SAND
        biome[beach & ~sea] = BIOME_BEACH

        # Parks / gardens
        park_raw = raster(m.parks, values=m.parks.values + 1)
        park = (park_raw > 0) & ~sea
        surf[park & ~beach] = blocks.GRASS_BLOCK
        park_class = park_raw - 1

        # ---------------- inland water ---------------------------------
        water = (raster(m.water) > 0) & ~sea
        if water.any():
            wcfg = cfg["water"]
            level = ndimage.minimum_filter(np.where(water, G, 10_000), size=int(wcfg["level_window"]))
            level = np.maximum(level - 1, S)
            WT = np.where(water, level, WT)
            G = np.where(water, level - int(wcfg["depth"]), G)
            surf[water] = blocks.SAND
            biome[water] = BIOME_RIVER
        wet = WT >= 0
        top = np.where(wet, WT, G)                          # highest filled block so far

        # ---------------- roads ----------------------------------------
        tier = raster(m.roads)
        road = tier > 0
        road_block = np.array([0] + m.road_blocks, np.uint8)[tier]
        deck = road & wet                                   # road over water = bridge deck
        surf = np.where(road & ~wet, road_block, surf)
        deck_y = np.where(deck, top + 1, -1)
        top = np.where(deck, top + 1, top)

        # ---------------- buildings ------------------------------------
        bid = raster(m.buildings)
        bmask = bid > 0
        btop = m.building_top[bid]
        bblock = m.building_block[bid]
        edge = np.zeros_like(bmask)
        edge[1:-1, 1:-1] = bmask[1:-1, 1:-1] & (
            (bid[1:-1, 1:-1] != bid[:-2, 1:-1]) | (bid[1:-1, 1:-1] != bid[2:, 1:-1]) |
            (bid[1:-1, 1:-1] != bid[1:-1, :-2]) | (bid[1:-1, 1:-1] != bid[1:-1, 2:]))
        btop = np.where(bmask, np.maximum(btop, top + 2), 0)

        # ---------------- rails ----------------------------------------
        rails = self._rails(x0, z0, n, top + 1 + (wet & ~deck), bmask)

        # ---------------- assemble the core volume ----------------------
        c = slice(H, H + REGION)
        Gc, WTc, topc = G[c, c], WT[c, c], top[c, c]
        # the margin leaves room for trees and markers
        hv = min(anvil.HEIGHT, (int(max(top[c, c].max(), btop[c, c].max())) + 16) // 16 * 16 + 16)
        yy = np.arange(hv, dtype=np.int32)[:, None, None]
        vol = np.where(yy <= Gc, np.uint8(blocks.STONE), np.uint8(blocks.AIR))
        subsoil = int(cfg["terrain"]["subsoil_depth"])
        sub_mask = (yy < Gc) & (yy >= Gc - subsoil)
        vol = np.where(sub_mask, sub[c, c], vol)
        vol = np.where(yy == Gc, surf[c, c], vol)
        vol = np.where((yy > Gc) & (yy <= WTc), blocks.WATER, vol)
        vol[0] = blocks.BEDROCK

        dk = deck[c, c]
        if dk.any():
            zi, xi = np.nonzero(dk)
            vol[deck_y[c, c][zi, xi], zi, xi] = road_block[c, c][zi, xi]

        self._sea_plants(vol, sea[c, c] & band[c, c], Gc, X[c, c], Z[c, c], seed, S)

        bm = bmask[c, c]
        if bm.any():
            bt = btop[c, c]
            bb = bblock[c, c]
            walls = edge[c, c] & bm
            fill = ((yy > topc) & (yy <= bt) & walls) | ((yy == bt) & bm)
            vol = np.where(fill, bb, vol)

        for (rzi, rxi, ry, rblock, base_block) in rails:
            if H <= rzi < H + REGION and H <= rxi < H + REGION and 0 < ry < hv:
                vol[ry - 1, rzi - H, rxi - H] = base_block
                vol[ry, rzi - H, rxi - H] = rblock

        self._vegetation(vol, park[c, c] & ~road[c, c] & ~wet[c, c] & ~bm & ~beach[c, c],
                         park_class[c, c], Gc, x0 + H, z0 + H, seed)
        self._markers(vol, x0 + H, z0 + H)

        # ---------------- write chunks ---------------------------------
        bio = biome[c, c]
        hm = anvil.heightmaps(vol)
        chunks = {}
        for lz in range(32):
            for lx in range(32):
                sl = (slice(None), slice(lz * 16, lz * 16 + 16), slice(lx * 16, lx * 16 + 16))
                cv = vol[sl]
                if np.array_equal(cv, np.broadcast_to(self.sea_profile[:hv, None, None], cv.shape)):
                    continue
                biomes = bio[lz * 16 + 2:lz * 16 + 16:4, lx * 16 + 2:lx * 16 + 16:4]   # 4x4 samples
                hmc = {k: v[sl[1], sl[2]] for k, v in hm.items()}
                chunks[(lx, lz)] = anvil.encode_chunk(rx * 32 + lx, rz * 32 + lz,
                                                      np.ascontiguousarray(cv), biomes, hmc)
        if chunks:
            anvil.write_region(out_path, chunks)

        # preview: top block colour, 4x downsampled
        surface_idx = np.maximum(hm["WORLD_SURFACE"].astype(np.int32) - 1, 0)
        top_blocks = np.take_along_axis(vol, surface_idx[None], axis=0)[0]
        height = surface_idx.astype(np.int16)
        return len(chunks), (top_blocks[::4, ::4], height[::4, ::4])

    # ------------------------------------------------------------------
    def _open_sea(self, xs, zs, win) -> bool:
        """True if the region is plain open sea."""
        m = self.m
        X, Z = np.meshgrid(xs[::4] + 0.5, zs[::4] + 0.5)
        if (m.sample(m.c_sea, X, Z) <= 0.5).any():
            return False
        if (np.rint(m.sample(m.c_depth, X, Z)) < m.sea_max_depth).any():
            return False
        if (m.sample(m.c_band, X, Z, order=0) > 0.5).any():
            return False
        for layer in (m.beaches, m.parks, m.water, m.roads, m.buildings):
            if len(layer.query(win)):
                return False
        x0, z0, x1, z1 = win.bounds
        for cells in (m.rail_cells, m.marker_cells):
            if len(cells) and ((cells[:, 0] >= x0) & (cells[:, 0] < x1) &
                               (cells[:, 1] >= z0) & (cells[:, 1] < z1)).any():
                return False
        return True

    def _rails(self, x0, z0, n, ry, bmask):
        m = self.m
        cells = m.rail_cells
        if len(cells) == 0:
            return []
        sel = (cells[:, 0] >= x0) & (cells[:, 0] < x0 + n) & (cells[:, 1] >= z0) & (cells[:, 1] < z0 + n)
        cells = cells[sel]
        if len(cells) == 0:
            return []
        mask = np.zeros((n, n), bool)
        xi, zi = cells[:, 0] - x0, cells[:, 1] - z0
        mask[zi, xi] = True
        mask &= ~bmask
        pad = np.pad(mask, 1)
        N, Sd = pad[:-2, 1:-1], pad[2:, 1:-1]                # north = -z, south = +z
        W, E = pad[1:-1, :-2], pad[1:-1, 2:]
        ypad = np.pad(ry, 1, mode="edge")
        yN, yS, yW, yE = ypad[:-2, 1:-1], ypad[2:, 1:-1], ypad[1:-1, :-2], ypad[1:-1, 2:]
        powered = bool(self.cfg["railways"]["powered"])
        out = []
        for zc, xc in zip(*np.nonzero(mask)):
            n_, s_, w_, e_ = N[zc, xc], Sd[zc, xc], W[zc, xc], E[zc, xc]
            y = int(ry[zc, xc])
            ns, ew = (n_ or s_), (w_ or e_)
            if ns and not ew or (n_ and s_):
                shape = "north_south"
                if n_ and yN[zc, xc] == y + 1:
                    shape = "ascending_north"
                elif s_ and yS[zc, xc] == y + 1:
                    shape = "ascending_south"
            elif ew and not ns or (w_ and e_):
                shape = "east_west"
                if e_ and yE[zc, xc] == y + 1:
                    shape = "ascending_east"
                elif w_ and yW[zc, xc] == y + 1:
                    shape = "ascending_west"
            elif ns and ew:
                shape = ("north" if n_ else "south") + "_" + ("east" if e_ else "west")
            else:
                shape = "north_south"
            if powered and shape in blocks.POWERED_RAIL:
                out.append((zc, xc, y, blocks.POWERED_RAIL[shape], blocks.REDSTONE_BLOCK))
            else:
                out.append((zc, xc, y, blocks.RAIL[shape], blocks.GRAVEL))
        return out

    def _sea_plants(self, vol, mask, G, X, Z, seed, S):
        if not mask.any():
            return
        cfg = self.cfg["coast"]
        patch = float(cfg["patch_size"]) * self.m.scale
        px, pz = np.floor(X / patch).astype(np.int64), np.floor(Z / patch).astype(np.int64)
        kind = weighted_choice(cell_random(px, pz, seed, 2), self.plant_weights)
        take = mask & (cell_random(X, Z, seed, 3) < float(cfg["plant_density"])) & (G < S - 1)
        zi, xi = np.nonzero(take & (kind == 0))
        vol[G[zi, xi] + 1, zi, xi] = blocks.SEAGRASS
        zi, xi = np.nonzero(take & (kind == 1))
        if len(zi):
            room = S - 1 - G[zi, xi]                          # keep the top block as water
            h = 1 + (cell_random(X[zi, xi], Z[zi, xi], seed, 4) * room).astype(np.int32)
            h = np.minimum(h, room)
            for k in range(int(h.max())):
                sel = k < h
                y = G[zi[sel], xi[sel]] + 1 + k
                vol[y, zi[sel], xi[sel]] = np.where(k == h[sel] - 1, blocks.KELP, blocks.KELP_PLANT)

    def _vegetation(self, vol, mask, park_class, G, ox, oz, seed):
        if not mask.any():
            return
        step = max(1, int(round(float(self.cfg["greenery"]["cell_size"]) * self.m.scale)))
        tree_mode = self.cfg["greenery"]["trees"] == "tree"
        gx = np.arange(ox, ox + REGION)
        gz = np.arange(oz, oz + REGION)
        lat_x = gx[gx % step == step // 2]
        lat_z = gz[gz % step == step // 2]
        if not len(lat_x) or not len(lat_z):
            return
        LX, LZ = np.meshgrid(lat_x, lat_z)
        lx, lz = LX.ravel() - ox, LZ.ravel() - oz              # indices in the core
        inside = (lx >= 0) & (lx < REGION) & (lz >= 0) & (lz < REGION)
        lx, lz, LXv, LZv = lx[inside], lz[inside], LX.ravel()[inside], LZ.ravel()[inside]
        ok = mask[lz, lx]
        lx, lz, LXv, LZv = lx[ok], lz[ok], LXv[ok], LZv[ok]
        if not len(lx):
            return
        cls = park_class[lz, lx].clip(0, len(self.veg_matrix) - 1)
        u = cell_random(LXv, LZv, seed, 10)
        # Matrix 3: tree / flower / grass / air
        cum = np.cumsum(self.veg_matrix, axis=1)
        cum = cum / cum[:, -1:]
        kind = (u[:, None] >= cum[cls]).sum(axis=1)
        variety = cell_random(LXv, LZv, seed, 11)
        y = G[lz, lx] + 1
        valid = y < len(vol) - 1
        valid[valid] &= vol[y[valid], lz[valid], lx[valid]] == blocks.AIR   # e.g. rails
        for k, b in ((1, blocks.FLOWERS), (2, [blocks.TALL_GRASS])):
            sel = (kind == k) & valid
            vol[y[sel], lz[sel], lx[sel]] = np.array(b, np.uint8)[(variety[sel] * len(b)).astype(int)]
        sel = np.nonzero((kind == 0) & valid)[0]
        species = (variety[sel] * 6).astype(int)
        if not tree_mode:
            vol[y[sel], lz[sel], lx[sel]] = np.array(blocks.SAPLINGS, np.uint8)[species]
            return
        hrand = cell_random(LXv[sel], LZv[sel], seed, 12)
        for i, sp, hr in zip(sel, species, hrand):
            _tree(vol, int(lx[i]), int(lz[i]), int(y[i]), int(sp), 4 + int(hr * 3))

    def _markers(self, vol, ox, oz):
        m = self.m
        cells = m.marker_cells
        if len(cells) == 0:
            return
        xi, zi = cells[:, 0] - ox, cells[:, 1] - oz
        sel = (xi >= 0) & (xi < REGION) & (zi >= 0) & (zi < REGION)
        xi, zi, ids = xi[sel], zi[sel], m.marker_blocks[sel]
        if not len(xi):
            return
        col = vol[:, zi, xi]
        topy = len(vol) - 1 - np.argmax(col[::-1] != blocks.AIR, axis=0)
        h = int(self.cfg["markers"]["height"])
        for k in range(h):
            y = topy + 1 + k
            ok = y < len(vol)
            vol[y[ok], zi[ok], xi[ok]] = ids[ok]


def _tree(vol, x, z, y, species, height):
    """Simple procedural tree; crowns are clipped at the region border."""
    log, leaf = blocks.LOGS[species], blocks.LEAVES[species]
    if y + height + 2 >= len(vol):
        return
    top = y + height
    if species == 1:   # spruce: cone
        layers = [(top + 1, 0), (top, 1), (top - 1, 1), (top - 2, 2), (top - 3, 2), (top - 4, 1)]
    else:
        layers = [(top + 1, 1), (top, 1), (top - 1, 2), (top - 2, 2)]
    for ly, r in layers:
        if ly <= y:
            continue
        z0, z1 = max(0, z - r), min(REGION, z + r + 1)
        x0, x1 = max(0, x - r), min(REGION, x + r + 1)
        if z0 >= z1 or x0 >= x1:
            continue
        dz = np.arange(z0, z1)[:, None] - z
        dx = np.arange(x0, x1)[None, :] - x
        crown = (dz * dz + dx * dx) <= r * r + (1 if r > 1 else r)
        sl = vol[ly, z0:z1, x0:x1]
        sl[crown & (sl == blocks.AIR)] = leaf
    vol[y:top, z, x] = log
