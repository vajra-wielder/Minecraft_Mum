"""Conversions between the stored layer frame, UTM and world blocks."""
from __future__ import annotations

import numpy as np
import shapely
from pyproj import Transformer


class Frames:
    def __init__(self, cfg):
        d, w = cfg["data"], cfg["world"]
        self.scale = float(w["scale"])
        self.ox, self.oy = float(d["source_offset_x"]), float(d["source_offset_y"])
        self._src_to_model = Transformer.from_crs(d["source_crs"], d["model_crs"], always_xy=True)
        self._ll_to_model = Transformer.from_crs("EPSG:4326", d["model_crs"], always_xy=True)
        self._model_to_ll = Transformer.from_crs(d["model_crs"], "EPSG:4326", always_xy=True)
        self.e0, self.n0 = self._ll_to_model.transform(float(w["origin_lon"]), float(w["origin_lat"]))

    # --- points -----------------------------------------------------------
    def source_to_world(self, xy: np.ndarray) -> np.ndarray:
        e, n = self._src_to_model.transform(xy[:, 0] + self.ox, xy[:, 1] + self.oy)
        return np.column_stack([(np.asarray(e) - self.e0) * self.scale,
                                (self.n0 - np.asarray(n)) * self.scale])

    def world_to_lonlat(self, x, z):
        e = np.asarray(x, float) / self.scale + self.e0
        n = self.n0 - np.asarray(z, float) / self.scale
        return self._model_to_ll.transform(e, n)

    def lonlat_to_world(self, lon, lat):
        e, n = self._ll_to_model.transform(lon, lat)
        return (np.asarray(e) - self.e0) * self.scale, (self.n0 - np.asarray(n)) * self.scale

    # --- geometries -------------------------------------------------------
    def geom_to_world(self, geom):
        return shapely.transform(geom, self.source_to_world)
