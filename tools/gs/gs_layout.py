"""gs_layout.py - GS local-memory addressing helpers shared by the tools in this folder.

Origin: <decomp>/tools/c7cap_partb.py @ 61be81f3 (gs_word_map)
Origin: <decomp>/tools/extract_textures.py @ 61be81f3 (PAGE32 / COL32 / COL8, psmct32_word, psmt8_byte)
Origin: <decomp>/tools/clut.py @ 61be81f3 (CSM1 index swap, PNG writer)
        Only these small helpers were lifted; the three source tools themselves are
        game-specific and were not copied here. (One Origin line per source file:
        tools/sync_sources.py reads them line by line.)
Status: generic
Adapt:  nothing. The tables describe GS hardware (page / block / column order), not a game.

What is here
- PAGE32 / COL32 / COL8: the block order inside a page and the word / byte order inside
  a block column, for PSMCT32 and PSMT8. PSMZ32 / PSMZ24 use the PSMCT32 block order
  XOR 24. (PS2 hardware fact; the conformance `layout` batch measured the CT32, CT16,
  Z32 and Z16 maps from known uploads and found them equal to these tables:
  knowledge/ps2/gs_conformance_method.md.)
- gs_word_map(): numpy map pixel (x, y) -> local-memory word index for a CT32 or Z32/Z24
  buffer; psmct32_word() / psmt8_byte(): the scalar forms.
- psmct8_csm1_swizzle(): the CSM1 CLUT index exchange (entries 8..15 <-> 16..23 in each
  group of 32).
- localmem_of_freeze(): the 4 MiB local memory inside a PCSX2 GS freeze blob (tool
  behaviour, PCSX2 save-state format v9: 425 header bytes, 4 MiB, 84 trailing bytes; the
  offset is a container fact of that emulator build, re-check it on another build by
  decoding a known upload).
- write_png_rgba(): a dependency-free PNG writer.
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

GS_LOCALMEM_SIZE = 0x400000        # 4 MiB of GS local memory
FREEZE_TRAILER = 84                # bytes after local memory in a PCSX2 v9 GS freeze
PAGE_BYTES = 8192                  # one GS page (64x32 CT32, 64x64 CT16, 128x64 T8, 128x128 T4)

# Block order inside a 64x32 PSMCT32 page (8 columns x 4 rows of 8x8-pixel blocks).
PAGE32 = [0, 1, 4, 5, 16, 17, 20, 21, 2, 3, 6, 7, 18, 19, 22, 23,
          8, 9, 12, 13, 24, 25, 28, 29, 10, 11, 14, 15, 26, 27, 30, 31]
# Word order inside one 8x2 column of a PSMCT32 block.
COL32 = [0, 1, 4, 5, 8, 9, 12, 13, 2, 3, 6, 7, 10, 11, 14, 15]
# Byte order inside one 16x4 column pair of a PSMT8 block.
COL8 = [
    0, 4, 16, 20, 32, 36, 48, 52, 2, 6, 18, 22, 34, 38, 50, 54,
    8, 12, 24, 28, 40, 44, 56, 60, 10, 14, 26, 30, 42, 46, 58, 62,
    33, 37, 49, 53, 1, 5, 17, 21, 35, 39, 51, 55, 3, 7, 19, 23,
    41, 45, 57, 61, 9, 13, 25, 29, 43, 47, 59, 63, 11, 15, 27, 31,
    32, 36, 48, 52, 0, 4, 16, 20, 34, 38, 50, 54, 2, 6, 18, 22,
    40, 44, 56, 60, 8, 12, 24, 28, 42, 46, 58, 62, 10, 14, 26, 30,
    1, 5, 17, 21, 33, 37, 49, 53, 3, 7, 19, 23, 35, 39, 51, 55,
    9, 13, 25, 29, 41, 45, 57, 61, 11, 15, 27, 31, 43, 47, 59, 63,
]


def psmct32_word(x: int, y: int, ppr: int) -> int:
    """Word address (relative to the buffer base) of a PSMCT32 pixel in a buffer
    `ppr` pages wide (ppr = buffer width / 64)."""
    page = (y // 32) * ppr + (x // 64)
    px = (y % 32 % 8) * 8 + (x % 64 % 8)
    block = PAGE32[(y % 32 // 8) * 8 + (x % 64 // 8)]
    return page * 2048 + block * 64 + (px // 16) * 16 + COL32[px % 16]


def psmt8_byte(x: int, y: int, ppr: int) -> int:
    """Byte address (relative to the buffer base) of a PSMT8 texel in a buffer
    `ppr` pages wide (ppr = buffer width / 128)."""
    page = (y // 64) * ppr + (x // 128)
    px = (y % 64 % 16) * 16 + (x % 128 % 16)
    block = PAGE32[(y % 64 // 16) * 8 + (x % 128 // 16)]
    return page * 8192 + block * 256 + (px // 64) * 64 + COL8[px % 128]


def gs_word_map(w: int, h: int, fbw_px: int, z: bool = False):
    """numpy (h, w) array: the local-memory word index (relative to the buffer
    base) of each pixel of a PSMCT32 (z=False) or PSMZ32 / PSMZ24 (z=True) buffer
    whose width register is fbw_px / 64."""
    import numpy as np
    ppr = fbw_px // 64
    y, x = np.mgrid[0:h, 0:w]
    page = (y // 32) * ppr + x // 64
    blk = np.array(PAGE32)[(y % 32 // 8) * 8 + (x % 64 // 8)]
    if z:
        blk = blk ^ 24
    px = (y % 8) * 8 + x % 8
    return page * 2048 + blk * 64 + (px // 16) * 16 + np.array(COL32)[px % 16]


# CSM1 CLUT order: in every group of 32 entries, 8..15 and 16..23 are exchanged.
_CSM1_PERM = []
for _base in range(0, 256, 32):
    for _i in range(32):
        if 8 <= _i < 16:
            _CSM1_PERM.append(_base + _i + 8)
        elif 16 <= _i < 24:
            _CSM1_PERM.append(_base + _i - 8)
        else:
            _CSM1_PERM.append(_base + _i)
_CSM1_PERM = tuple(_CSM1_PERM)


def psmct8_csm1_swizzle(clut1024: bytes) -> bytes:
    """Exchange entries 8..15 with 16..23 in each 32-entry group (its own inverse)."""
    if len(clut1024) != 1024:
        raise ValueError(f"CLUT must be 1024 bytes, got {len(clut1024)}")
    out = bytearray(1024)
    for dst, src in enumerate(_CSM1_PERM):
        out[dst * 4: dst * 4 + 4] = clut1024[src * 4: src * 4 + 4]
    return bytes(out)


def localmem_base(gs_freeze: bytes) -> int:
    """Offset of local-memory word 0 inside a PCSX2 GS freeze blob."""
    if len(gs_freeze) < GS_LOCALMEM_SIZE + FREEZE_TRAILER:
        raise ValueError(f"GS freeze too small ({len(gs_freeze)} bytes)")
    return len(gs_freeze) - GS_LOCALMEM_SIZE - FREEZE_TRAILER


def localmem_of_freeze(gs_freeze: bytes) -> bytes:
    base = localmem_base(gs_freeze)
    return gs_freeze[base:base + GS_LOCALMEM_SIZE]


def _png_chunk(typ: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + typ + data + struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF)


def write_png_rgba(path: Path, width: int, height: int, rgba: bytes) -> None:
    """Write an 8-bit RGBA PNG."""
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    raw = bytearray()
    row = width * 4
    for y in range(height):
        raw.append(0)
        raw += rgba[y * row:(y + 1) * row]
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr)
                           + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + _png_chunk(b"IEND", b""))
