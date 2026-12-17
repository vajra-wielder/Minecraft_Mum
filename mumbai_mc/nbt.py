"""Minimal, dependency-free NBT (Named Binary Tag) writer.

Only the tag types needed to write Minecraft Java Edition worlds are
implemented. Python values are mapped to tags as follows:

    Byte(v) / Short(v) / Int(v) / Long(v) / Float(v) / Double(v)  -> wrapped scalars
    str                                                         -> TAG_String
    dict                                                        -> TAG_Compound
    List(tag_id, items)                                         -> TAG_List
    numpy int8 array                                            -> TAG_Byte_Array
    numpy int32 array                                           -> TAG_Int_Array
    numpy int64 array                                           -> TAG_Long_Array
"""
from __future__ import annotations

import gzip
import struct

import numpy as np

TAG_END, TAG_BYTE, TAG_SHORT, TAG_INT, TAG_LONG = 0, 1, 2, 3, 4
TAG_FLOAT, TAG_DOUBLE, TAG_BYTE_ARRAY, TAG_STRING = 5, 6, 7, 8
TAG_LIST, TAG_COMPOUND, TAG_INT_ARRAY, TAG_LONG_ARRAY = 9, 10, 11, 12


class _Scalar:
    __slots__ = ("value",)
    tag_id, fmt = 0, ""

    def __init__(self, value):
        self.value = value


def _scalar(name, tag_id, fmt):
    return type(name, (_Scalar,), {"__slots__": (), "tag_id": tag_id, "fmt": fmt})


Byte = _scalar("Byte", TAG_BYTE, ">b")
Short = _scalar("Short", TAG_SHORT, ">h")
Int = _scalar("Int", TAG_INT, ">i")
Long = _scalar("Long", TAG_LONG, ">q")
Float = _scalar("Float", TAG_FLOAT, ">f")
Double = _scalar("Double", TAG_DOUBLE, ">d")
_ARRAY_TAGS = {np.dtype(np.int8): TAG_BYTE_ARRAY, np.dtype(np.int32): TAG_INT_ARRAY,
               np.dtype(np.int64): TAG_LONG_ARRAY}


class List:
    __slots__ = ("tag_id", "items")

    def __init__(self, tag_id: int, items=()):
        self.tag_id = tag_id
        self.items = list(items)


def _tag_id(value) -> int:
    if isinstance(value, _Scalar):
        return value.tag_id
    if isinstance(value, str):
        return TAG_STRING
    if isinstance(value, dict):
        return TAG_COMPOUND
    if isinstance(value, List):
        return TAG_LIST
    if isinstance(value, np.ndarray):
        return _ARRAY_TAGS[value.dtype]
    raise TypeError(f"Cannot encode {type(value)!r} as NBT")


def _write_payload(out: list, value) -> None:
    tid = _tag_id(value)
    if isinstance(value, _Scalar):
        out.append(struct.pack(value.fmt, value.value))
    elif tid == TAG_STRING:
        raw = value.encode("utf-8")
        out.append(struct.pack(">H", len(raw)))
        out.append(raw)
    elif tid == TAG_COMPOUND:
        for key, item in value.items():
            _write_named(out, key, item)
        out.append(b"\x00")
    elif tid == TAG_LIST:
        out.append(struct.pack(">bi", value.tag_id if value.items else TAG_END, len(value.items)))
        for item in value.items:
            _write_payload(out, item)
    else:  # arrays
        big = value.astype(value.dtype.newbyteorder(">"), copy=False)
        out.append(struct.pack(">i", value.size))
        out.append(big.tobytes())


def _write_named(out: list, name: str, value) -> None:
    raw = name.encode("utf-8")
    out.append(struct.pack(">bH", _tag_id(value), len(raw)))
    out.append(raw)
    _write_payload(out, value)


def encode(root: dict, root_name: str = "") -> bytes:
    """Serialise a root compound to uncompressed NBT bytes."""
    out: list = []
    _write_named(out, root_name, root)
    return b"".join(out)


def write_gzip_file(path, root: dict) -> None:
    with gzip.open(path, "wb") as fh:
        fh.write(encode(root))
