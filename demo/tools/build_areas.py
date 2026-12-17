"""Build the two demo areas and export them into demo/.

    python demo/tools/build_areas.py

The worlds are written to output/demo/.
"""
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from mumbai_mc import config, world  # noqa: E402
from export import export  # noqa: E402

# name: (south, west, north, east) to build, and (x0, z0, size) in blocks to export
AREAS = {
    "girgaon": ((18.9520, 72.8085, 18.9670, 72.8260), (-2560, -4800, 1472)),   # Nana Chowk to C.P. Tank
    "gateway": ((18.9140, 72.8250, 18.9310, 72.8390), (-512, -704, 832)),      # Gateway of India and Fort
}
OUTPUT = ROOT / "output" / "demo"


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    for name, (bbox, window) in AREAS.items():
        cfg = config.load(None, {"world.name": name, "world.output_dir": str(OUTPUT)})
        world.build(cfg, bbox_latlon=bbox, clean=True)
        export(OUTPUT / name, name, *window)


if __name__ == "__main__":
    main()
