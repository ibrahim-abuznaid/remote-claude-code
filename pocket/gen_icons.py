"""Generate Pocket Claude PWA icons with zero dependencies (stdlib PNG writer).

Mark: a '◐' half-filled circle in the accent mint on a dark tile — matches the
brand glyph used across the UI.
"""
import math
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent / "web" / "icons"
OUT.mkdir(parents=True, exist_ok=True)

BG = (11, 15, 20)
ACCENT = (94, 234, 212)


def write_png(path, w, h, rgba):
    def chunk(typ, data):
        return (struct.pack(">I", len(data)) + typ + data
                + struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    stride = w * 4
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw += rgba[y * stride:(y + 1) * stride]
    idat = zlib.compress(bytes(raw), 9)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                     + chunk(b"IDAT", idat) + chunk(b"IEND", b""))


def sample(fx, fy, n, maskable):
    cx = cy = n / 2.0
    # tile (rounded for normal icons, full-bleed for maskable)
    if maskable:
        base = (*BG, 255)
    else:
        rad = n * 0.22
        inset = 0.0
        x, y = fx, fy
        # rounded-rect signed test
        dx = max(inset - x, x - (n - inset), 0)
        dy = max(inset - y, y - (n - inset), 0)
        # corner rounding
        inx = min(max(x, rad), n - rad)
        iny = min(max(y, rad), n - rad)
        cdist = math.hypot(x - inx, y - iny)
        if (x < rad or x > n - rad) and (y < rad or y > n - rad):
            base = (*BG, 255) if cdist <= rad else (0, 0, 0, 0)
        else:
            base = (*BG, 255)
    if base[3] == 0:
        return base
    # circle mark
    scale = 0.62 if maskable else 0.74   # smaller for maskable safe-zone
    R = n * 0.29 * scale
    t = R * 0.16
    d = math.hypot(fx - cx, fy - cy)
    on_ring = abs(d - R) <= t
    left_fill = (d < R - t * 0.4) and (fx < cx)
    if on_ring or left_fill:
        return (*ACCENT, 255)
    return base


def render(n, maskable=False):
    buf = bytearray(n * n * 4)
    for y in range(n):
        for x in range(n):
            r = g = b = a = 0
            for sx in (0.25, 0.75):
                for sy in (0.25, 0.75):
                    pr, pg, pb, pa = sample(x + sx, y + sy, n, maskable)
                    r += pr; g += pg; b += pb; a += pa
            i = (y * n + x) * 4
            buf[i] = r // 4; buf[i + 1] = g // 4; buf[i + 2] = b // 4; buf[i + 3] = a // 4
    return buf


for size, name, mask in [(192, "icon-192.png", False), (512, "icon-512.png", False),
                         (512, "maskable-512.png", True), (180, "apple-touch-icon.png", True)]:
    write_png(OUT / name, size, size, render(size, mask))
    print("wrote", name)
