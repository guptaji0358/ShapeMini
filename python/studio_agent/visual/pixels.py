"""Reading evidence out of screenshots. Standard library only (8-bit RGB/RGBA PNG)."""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


@dataclass
class Image:
    width: int
    height: int
    channels: int
    data: bytes  # rows top to bottom

    def pixel(self, x: int, y: int) -> tuple:
        i = (y * self.width + x) * self.channels
        return tuple(self.data[i:i + 3])

    def clip(self, box: Sequence[int]) -> tuple:
        x0, y0, x1, y1 = box
        return max(0, x0), max(0, y0), min(self.width, x1), min(self.height, y1)


def read_png(path: Path) -> Image:
    raw = Path(path).read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path} is not a PNG file")
    pos, idat, header = 8, [], None
    while pos < len(raw):
        length, kind = struct.unpack(">I4s", raw[pos:pos + 8])
        body = raw[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat.append(body)
        pos += 12 + length
    if header is None:
        raise ValueError(f"{path} has no IHDR chunk")
    width, height, depth, colour, _, _, interlace = header
    if depth != 8 or colour not in (2, 6) or interlace:
        raise ValueError(f"unsupported PNG layout (depth {depth}, colour type {colour}, interlace {interlace})")
    bpp = 3 if colour == 2 else 4
    stride = width * bpp
    packed = zlib.decompress(b"".join(idat))
    out = bytearray(height * stride)
    prev = bytearray(stride)
    for y in range(height):
        start = y * (stride + 1)
        kind = packed[start]
        row = bytearray(packed[start + 1:start + 1 + stride])
        if kind == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 255
        elif kind == 2:
            row = bytearray((a + b) & 255 for a, b in zip(row, prev))
        elif kind == 3:
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((left + prev[i]) >> 1)) & 255
        elif kind == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                row[i] = (row[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        elif kind != 0:
            raise ValueError(f"unknown PNG filter {kind}")
        out[y * stride:(y + 1) * stride] = row
        prev = row
    return Image(width, height, bpp, bytes(out))


def is_selection_orange(rgb: Sequence[int]) -> bool:
    """Blender's outline colours: about (255,160,40) for the active object, (241,88,0) for other selected ones."""
    r, g, b = rgb
    return r >= 200 and 60 <= g <= 195 and b <= 90 and r - g >= 50


def orange_pixels(image: Image, box: Sequence[int]) -> int:
    x0, y0, x1, y1 = image.clip(box)
    return sum(1 for y in range(y0, y1) for x in range(x0, x1) if is_selection_orange(image.pixel(x, y)))


def changed_fraction(before: Image, after: Image, box: Sequence[int], tolerance: int = 24) -> float:
    """Share of the pixels in box whose colour moved by more than tolerance in any channel."""
    if (before.width, before.height) != (after.width, after.height):
        return 1.0
    x0, y0, x1, y1 = before.clip(box)
    total = max(0, x1 - x0) * max(0, y1 - y0)
    if not total:
        return 0.0
    changed = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            a, b = before.pixel(x, y), after.pixel(x, y)
            if abs(a[0] - b[0]) > tolerance or abs(a[1] - b[1]) > tolerance or abs(a[2] - b[2]) > tolerance:
                changed += 1
    return changed / total
