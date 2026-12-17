"""Command line interface.

    python -m mumbai_mc build [--area NAME | --bbox S,W,N,E] [--workers N] [--scale S]
    python -m mumbai_mc areas
    python -m mumbai_mc inspect <world folder>
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import __version__, config, world
from .inspect_world import inspect


def main(argv=None):
    p = argparse.ArgumentParser(prog="mumbai_mc",
                                description="Build a 1:1 Minecraft model of Mumbai from GIS data.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="generate the Minecraft world")
    b.add_argument("--config", help="TOML configuration file (default: config/mumbai.toml)")
    b.add_argument("--area", choices=sorted(world.AREAS), default="full",
                   help="named area to build (default: full)")
    b.add_argument("--bbox", help="custom area as south,west,north,east in degrees")
    b.add_argument("--workers", type=int, help="parallel processes (default: CPU count - 1)")
    b.add_argument("--scale", type=float, help="override world.scale (1.0 = 1 block per metre)")
    b.add_argument("--output", help="override world.output_dir")
    b.add_argument("--name", help="override world.name (world folder name)")
    b.add_argument("--max-regions", type=int, help="stop after N regions (quick test)")
    b.add_argument("--clean", action="store_true", help="delete an existing world folder first")

    sub.add_parser("areas", help="list the named areas")

    i = sub.add_parser("inspect", help="summarise a generated world")
    i.add_argument("world")

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    if args.cmd == "areas":
        for name, bb in world.AREAS.items():
            print(f"{name:14s} {'whole model extent' if bb is None else bb}")
        return 0
    if args.cmd == "inspect":
        return inspect(args.world)

    overrides = {}
    if args.scale:
        overrides["world.scale"] = args.scale
    if args.output:  # command-line paths are relative to the current directory
        overrides["world.output_dir"] = str(Path(args.output).resolve())
    if args.name:
        overrides["world.name"] = args.name
    cfg = config.load(args.config, overrides)
    bbox = tuple(float(v) for v in args.bbox.split(",")) if args.bbox else None
    world.build(cfg, area=None if args.area == "full" else args.area, bbox_latlon=bbox,
                workers=args.workers, max_regions=args.max_regions, clean=args.clean)
    return 0


if __name__ == "__main__":
    sys.exit(main())
