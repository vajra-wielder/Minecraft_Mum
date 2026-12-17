"""Configuration loading (TOML)."""
from __future__ import annotations

import tomllib
from pathlib import Path

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "mumbai.toml"


class Config(dict):
    """Parsed TOML; .path() resolves file paths against the config file."""

    def __init__(self, data: dict, base: Path):
        super().__init__(data)
        self.base = base

    def path(self, section: str, key: str) -> Path:
        return (self.base / self[section][key]).resolve()


def load(path: str | Path | None = None, overrides: dict | None = None) -> Config:
    path = Path(path) if path else DEFAULT_CONFIG
    with open(path, "rb") as fh:
        data = tomllib.load(fh)
    for dotted, value in (overrides or {}).items():
        section, key = dotted.split(".", 1)
        data.setdefault(section, {})[key] = value
    return Config(data, path.resolve().parent)
