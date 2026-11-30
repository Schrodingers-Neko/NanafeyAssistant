"""Decode a Sophon manifest (the protobuf HoYoPlay serves for each build) without a protobuf dependency.

Schema, as FufuLauncher's generated code and the 2026-11-29 probe show it:
  Manifest   { repeated Asset assets = 1; }
  Asset      { string name = 1; repeated Chunk chunks = 2; int32 type = 3; uint64 size = 4; string md5 = 5; }
  Chunk      { string name = 1; string md5 = 2; uint64 offset = 3; uint64 size = 4;
               uint64 size_decompressed = 5; uint64 hash = 6; string hash_md5 = 7; }
`size` is the compressed (downloaded) size and `md5` the MD5 of the decompressed chunk. Unknown fields are
skipped, so an extra field in a future manifest doesn't break reading it.
"""
from __future__ import annotations

from dataclasses import dataclass


class ManifestError(ValueError):
    """The manifest bytes aren't the expected shape."""


@dataclass(frozen=True)
class Chunk:
    name: str
    md5: str               # MD5 of the decompressed bytes
    offset: int            # Where the decompressed bytes go in the file
    size: int              # Compressed size (what's downloaded)
    size_decompressed: int


@dataclass(frozen=True)
class Asset:
    name: str              # Path relative to the game folder, with "/" separators
    chunks: tuple[Chunk, ...]
    size: int
    md5: str
    type: int = 0          # 64 marks a directory in HoYoPlay's manifests

    @property
    def is_directory(self):
        return self.type == 64


def _varint(data, index):
    result = shift = 0
    while True:
        if index >= len(data):
            raise ManifestError("truncated varint")
        byte = data[index]
        index += 1
        result |= (byte & 0x7F) << shift
        if byte < 0x80:
            return result, index
        shift += 7
        if shift > 63:
            raise ManifestError("varint too long")


def _fields(data):
    """(field number, wire type, value) for each field of one message."""
    index = 0
    while index < len(data):
        key, index = _varint(data, index)
        number, wire = key >> 3, key & 7
        if wire == 0:
            value, index = _varint(data, index)
        elif wire == 2:
            length, index = _varint(data, index)
            if index + length > len(data):
                raise ManifestError("truncated field")
            value = bytes(data[index:index + length])
            index += length
        elif wire == 1:
            value, index = data[index:index + 8], index + 8
        elif wire == 5:
            value, index = data[index:index + 4], index + 4
        else:
            raise ManifestError(f"unsupported wire type {wire}")
        yield number, wire, value


def _text(value):
    return value.decode("utf-8") if isinstance(value, bytes) else ""


def _chunk(data):
    name = md5 = ""
    offset = size = size_decompressed = 0
    for number, wire, value in _fields(data):
        if number == 1 and wire == 2:
            name = _text(value)
        elif number == 2 and wire == 2:
            md5 = _text(value)
        elif number == 3 and wire == 0:
            offset = value
        elif number == 4 and wire == 0:
            size = value
        elif number == 5 and wire == 0:
            size_decompressed = value
    if not name:
        raise ManifestError("chunk without a name")
    return Chunk(name, md5.lower(), offset, size, size_decompressed)


def _asset(data):
    name = md5 = ""
    size = kind = 0
    chunks = []
    for number, wire, value in _fields(data):
        if number == 1 and wire == 2:
            name = _text(value)
        elif number == 2 and wire == 2:
            chunks.append(_chunk(value))
        elif number == 3 and wire == 0:
            kind = value
        elif number == 4 and wire == 0:
            size = value
        elif number == 5 and wire == 2:
            md5 = _text(value)
    if not name or name.startswith(("/", "\\")) or ".." in name.replace("\\", "/").split("/"):
        raise ManifestError(f"unsafe or empty file name: {name!r}")
    return Asset(name.replace("\\", "/"), tuple(chunks), size, md5.lower(), kind)


def parse(data: bytes) -> tuple[Asset, ...]:
    """Every asset in a decompressed manifest. Raises ManifestError."""
    return tuple(_asset(value) for number, wire, value in _fields(data) if number == 1 and wire == 2)
