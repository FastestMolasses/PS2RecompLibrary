#!/usr/bin/env python3
# Origin: extermination-recomp/tools/export_spu2_effects.py @ bf0e9d25
# Status: reference
# Adapt: EXTERMINATION PATHS/ADDRESSES INSIDE (the sibling decomp checkout, its build/ folders, EE addresses of the game's sound tables): DECOMP, src/func_001FB210.c, --iso/--iop defaults, the EMRV format, the module names and bases, the pinned stack residue and reference digest (blank here: pin your own). Method: obtain reverb presets by executing the game's own driver and library setters, never by embedding a preset; build the IOP image from the disc's IRX files (tools/iop/iop_disc_image.py) and check it against a capture only when one exists.
"""Export private SPU2 effect settings by executing the user's original driver.

No presets are embedded. Resident LIBSD writes are observed through a separate
MMIO page (not aliased onto IOP RAM). No emulator source is used.

Two sources of the IOP RAM the driver and LIBSD run over:
- disc (always built): /IRX/LIBSD.IRX and /IRX/SNDN2DRV.IRX loaded, relocated
  and import-linked by tools/iop_disc_image.py; nothing else in the image.
- capture (when the reference save state exists): its IOP RAM, as before.
  The run is then repeated over the disc image, and the tool checks that the
  disc image equals the capture on every byte the capture run fetched or read
  before writing it, and that both give the same 20 records.
The header's capture digest names the reference state: sha256 of its IOP RAM
when it is present, otherwise REFERENCE_IOP_SHA256, the same value committed
(docs/DISC_ONLY.md "disc-spu2").

The public register map is https://ps2dev.github.io/ps2sdk/spu2regs_8h.html .
The PSX-SPX equations supply the normalized tap names; the original mode-four
register writes independently agree with the documented Studio Large scaling.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import zlib

ROOT = Path(__file__).resolve().parents[1]
DECOMP = ROOT.parent / "extermination-decomp"
MAGIC = b"EMRV"
VERSION = 1
HEADER_SIZE = 96
RECORD_SIZE = 124
# sha256 of the IOP RAM of the reference save state
# s87/route/00_panel_no_battery (a digest naming that state, not its bytes):
# the header's capture digest when the export runs from the disc alone.
# Library copy: blank. Pin the sha256 of your own reference capture's IOP RAM here.
REFERENCE_IOP_SHA256 = None
# Stack residue (docs/DISC_ONLY.md "disc-spu2"). For the echo and delay modes
# (7, 8) LIBSD's effect setter (export 23) reads the delay and feedback words
# of the attribute block the driver passes it, and on this path the driver
# never writes them: their value is whatever the stack held. In the
# interpreter the block sits at this address below the interpreter's stack
# top (test_iop_stream_reference.IOP_STACK), and the reference capture holds
# these two words there. They are pinned so the disc path reproduces the
# capture path's records exactly; they say nothing about what the PS2's
# driver thread stack holds, so rows 7, 8, 17 and 18 carry this assumption.
STACK_RESIDUE_ADDRESS = 0x1FEFB4
# Library copy: blank. Pin the two words your reference capture holds there
# (the first project's were one zero word and one small non-zero word).
STACK_RESIDUE = None
# A second, unrelated pair of load addresses (LIBSD above the driver, other
# low halves, so every HI16 carry differs): the records must not change.
ALTERNATE_BASES = {"LIBSD": 0x1A0000, "SNDN2DRV": 0x100010}
# The load bases the reference save state shows (run-time allocations, numbers only;
# the first project's). The capture checks compare at these addresses.
CAPTURE_BASES = {"LIBSD": 0x51C30, "SNDN2DRV": 0x56330}


def private_assets(path, root=ROOT):
    """Reject links and traversal for every destination before any write."""
    destination = Path(os.path.abspath(path))
    base = Path(os.path.abspath(root)) / "assets"
    if not destination.is_relative_to(base):
        raise ValueError("output must be inside this worktree's private assets")
    for candidate in (destination, *destination.parents):
        if candidate.is_symlink():
            raise ValueError("refusing a symlink in the private asset destination")
    if not destination.resolve().is_relative_to(base.resolve()):
        raise ValueError("resolved output escaped private assets")
    return destination


def destinations(path, root=ROOT):
    output = private_assets(path, root)
    metadata = private_assets(output.with_suffix(".json"), root)
    if output == metadata:
        raise ValueError("binary and metadata destinations must be different")
    return output, metadata


def signed(value):
    return value - 65536 if value & 32768 else value


def params(registers, core):
    """Normalize public SPU2 register addresses into EmSpu2ReverbParams order."""
    a, p = 0x2E0 + core * 0x400, 0x760 + core * 40
    half = lambda off: struct.unpack_from("<H", registers, off)[0]
    address = lambda off: (half(a + off) << 16) | half(a + off + 2)
    addresses = [
        address(4), address(8),                      # APF delays
        address(0xC), address(0x10),                 # SAME destinations
        address(0x24), address(0x28),                # SAME sources
        address(0x2C), address(0x30),                # DIFF destinations
        address(0x44), address(0x48),                # DIFF sources, PSX L/R order
        *[address(x) for x in (0x14, 0x1C, 0x34, 0x3C)],  # left COMBs
        *[address(x) for x in (0x18, 0x20, 0x38, 0x40)],  # right COMBs
        address(0x4C), address(0x54),                # left APFs
        address(0x50), address(0x58),                # right APFs
    ]
    coefficients = [signed(half(p + x)) for x in
                    (0x24, 0x26, 0x14, 0x1E, 0x16, 0x18, 0x1A, 0x1C, 0x20, 0x22)]
    assert len(addresses) == 22 and len(coefficients) == 10
    return addresses, coefficients


def original_init():
    """Read the C definition, not its label; retain only configuration calls."""
    path = DECOMP / "src/func_001FB210.c"
    text = path.read_text().split("void func_001FB210(void) {", 1)[1]
    commands = []
    names = {"001197F8": 0x14, "00119810": 0x15, "00119828": 0x16}
    for match in re.finditer(r"func_(001197F8|00119810|00119828)\(([^)]*)\);", text):
        values = [int(x.strip(), 0) for x in match[2].split(",")]
        commands.append([names[match[1]], *values, *([0] * (3 - len(values)))])
    assert len(commands) == 6, "initial effect configuration changed; inspect its definition"
    ends, modes, returns = {}, {}, {}
    for cmd, core, a, b in commands:
        assert core in (0, 1)
        if cmd == 0x14:
            ends[core] = a
        elif cmd == 0x15:
            modes[core] = a
        else:
            returns[core] = [a, b]
    assert set(ends) == set(modes) == set(returns) == {0, 1}
    return commands, ends, modes, returns


def mmio_cpu(oracle):
    cpu = oracle.cpu(([0] * 48, [0] * 48, 1))
    registers, written = bytearray(0x800), set()
    load, save = cpu.load, cpu.save

    def read(address, n, track=True):
        if is_mmio(address):
            off = address & 0x7FF
            assert off + n <= 0x800
            return int.from_bytes(registers[off:off + n], "little")
        return load(address, n, track)

    def write(address, value, n, track=True):
        if is_mmio(address):
            off = address & 0x7FF
            assert off + n <= 0x800
            registers[off:off + n] = (value & ((1 << (8 * n)) - 1)).to_bytes(n, "little")
            written.update(range(off, off + n))
        else:
            save(address, value, n, track)

    cpu.load, cpu.save = read, write
    # Run the original libsd set-param/set-address imports. The effect setter
    # is already unhooked by DriverOracle. The clear-work-area DMA helper is
    # stubbed: it changes RAM contents, not the effect coefficients.
    for offset in (0x314C, 0x3164):
        cpu.hooks.pop(oracle.base + offset)
    cpu.hooks[oracle.base + 0x3174] = lambda c: c.r.__setitem__(2, 0)
    return cpu, registers, written


def is_mmio(address):
    return (address & 0x1FFFF800) == 0x1F900000


def execute(oracle, commands, footprint=None):
    cpu, registers, written = mmio_cpu(oracle)
    if footprint is not None:
        footprint.begin()
        footprint.attach(cpu, is_mmio)
    for command in commands:
        cpu.write(oracle.base + 0x34B0, struct.pack("<4I", *command))
        cpu.call(oracle.base + 0x634, (oracle.base + 0x34B0, 16, 0))
    return bytes(registers), written


def capture_iop(path):
    if path.suffix != ".p2s":
        return path.read_bytes()
    script = ("from pathlib import Path\n"
              "import sys\n"
              "from tools.parse_pcsx2_state import extract_zstd_entry\n"
              "sys.stdout.buffer.write(extract_zstd_entry(Path(sys.argv[1]), 'iopMemory.bin'))\n")
    # Captured bytes stay in this process, never in the tool's text output.
    return subprocess.run([str(DECOMP / ".venv/bin/python"), "-c", script, str(path)],
                          cwd=DECOMP, check=True, capture_output=True).stdout


def records(oracle, footprint=None):
    """The 20 effect records and their JSON rows, from one IOP RAM source."""
    commands, ends, modes, returns = original_init()
    initial_regs, initial_written = execute(oracle, commands, footprint)
    rows, binary = [], bytearray()
    for core in range(2):
        for mode in range(10):
            regs, written = execute(oracle, [
                [0x14, core, ends[core], 0], [0x15, core, mode, 0],
                [0x16, core, *returns[core]]], footprint)
            a = 0x2E0 + 0x400 * core
            start = (int.from_bytes(regs[a:a+2], "little") << 16
                     | int.from_bytes(regs[a+2:a+4], "little"))
            end = ends[core] // 2  # 0x14 argument is an inclusive byte endpoint.
            addresses, coefficients = params(regs, core)
            assert 0 <= start <= end < 0x100000
            assert all(0 <= x < 0x100000 for x in addresses)
            # Every coefficient/tap must come from an original libsd write.
            required = set(range(a + 4, a + 0x5C))
            required.update(range(0x774 + core * 40, 0x788 + core * 40))
            assert required <= written, "effect configuration had unwritten fields"
            binary.extend(struct.pack("<4I22i10h", core, mode, start, end,
                                      *addresses, *coefficients))
            rows.append({"core": core, "mode": mode, "start": start, "end": end,
                         "addresses": addresses, "coefficients": coefficients,
                         "written_registers": {f"{x:03x}": int.from_bytes(regs[x:x+2], "little")
                                               for x in sorted(written) if x % 2 == 0}})
    initial = {f"{x:03x}": int.from_bytes(initial_regs[x:x+2], "little")
               for x in sorted(initial_written) if x % 2 == 0}
    return bytes(binary), rows, initial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iso", type=Path, default=DECOMP / "Extermination-rebuilt.iso")
    parser.add_argument("--iop", type=Path, default=DECOMP / (
        "build/startup-reference/fork-states/beats/s87/route/00_panel_no_battery/state.p2s"),
        help="capture whose IOP RAM is checked against the disc image (optional)")
    parser.add_argument("--disc", action="store_true",
                        help="ignore the capture even when it exists (the disc-only path)")
    parser.add_argument("--out", type=Path, default=ROOT / "assets/spu2/effects.emrv")
    args = parser.parse_args()
    output, metadata_output = destinations(args.out)
    spec = importlib.util.spec_from_file_location("spu2_effect_oracle",
                                                 ROOT / "tools/test_iop_stream_reference.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "iop"))
    import iop_disc_image
    assert STACK_RESIDUE is not None, "pin STACK_RESIDUE from your reference capture first"
    _, irx = module.iso_file(args.iso, "/IRX/SNDN2DRV.IRX")
    _, libsd = module.iso_file(args.iso, "/IRX/LIBSD.IRX")
    assert STACK_RESIDUE_ADDRESS + 0x4C == module.IOP_STACK, "interpreter stack moved"

    def disc_image(bases=None):
        bases = bases or CAPTURE_BASES
        image = iop_disc_image.build_image([(libsd, "LIBSD", bases["LIBSD"]),
                                            (irx, "SNDN2DRV", bases["SNDN2DRV"])])
        struct.pack_into("<2I", image.ram, STACK_RESIDUE_ADDRESS, *STACK_RESIDUE)
        return image

    image = disc_image()
    residue = set(range(STACK_RESIDUE_ADDRESS, STACK_RESIDUE_ADDRESS + 8))
    disc_footprint = iop_disc_image.Footprint()
    disc_binary, rows, initial = records(module.DriverOracle(irx, bytes(image.ram)), disc_footprint)
    outside = {x for x in disc_footprint.bytes()
               if not any(base <= x < base + m.memsz for m, base in image.modules.values())}
    stubs = {address + i for _, _, address in image.unresolved for i in range(8)}
    assert outside == residue, "the effect path read IOP RAM outside LIBSD, SNDN2DRV and the residue"
    assert not (disc_footprint.fetched & stubs), "the effect path reached an unlinked import"
    moved = records(module.DriverOracle(irx, bytes(disc_image(ALTERNATE_BASES).ram)))
    assert moved == (disc_binary, rows, initial), "effect records depend on the module load addresses"
    if args.disc or not args.iop.exists():
        print(f"No capture used ({'--disc' if args.disc else 'missing: ' + str(args.iop)}): "
              "IOP image built from the disc; capture checks skipped")
        assert REFERENCE_IOP_SHA256 is not None, "pin REFERENCE_IOP_SHA256 (a digest, not the capture)"
        capture_digest = REFERENCE_IOP_SHA256
        method = "original SNDN2DRV dispatcher and LIBSD, loaded from the disc"
    else:
        iop = capture_iop(args.iop.resolve())
        capture_footprint = iop_disc_image.Footprint()
        binary, capture_rows, capture_initial = records(module.DriverOracle(irx, iop), capture_footprint)
        static = image.static_differences(iop)
        assert not any(differ for differ, _ in static.values()), "disc image code differs from the capture"
        print("Capture check: .text and .rodata equal the capture outside the import/export tables "
              f"({', '.join(f'{k}: {n} relocated words' for k, (_, n) in sorted(static.items()))})")
        assert all(image.ram[a:a + 8] == iop[a:a + 8] for _, _, a in image.linked), \
            "a linked import stub differs from the capture"
        print(f"Capture check: all {len(image.linked)} linked LIBSD import stubs equal the capture")
        differing = capture_footprint.differences(image.ram, iop)
        assert not differing, f"disc image differs from the capture at {len(differing)} footprint bytes"
        assert (binary, capture_rows, capture_initial) == (disc_binary, rows, initial), \
            "disc image and capture give different effect records"
        counts = capture_footprint.summary(image)
        print("Capture check: the disc image equals the capture on every byte the run takes "
              f"({', '.join(f'{k} {v}' for k, v in sorted(counts.items()))}); records identical")
        capture_digest = hashlib.sha256(iop).digest()
        method = "original SNDN2DRV dispatcher and captured resident LIBSD"
    commands, ends, modes, returns = original_init()
    digest = hashlib.sha256(irx).digest()
    header = struct.pack("<4s7I", MAGIC, VERSION, HEADER_SIZE, RECORD_SIZE, 20,
                         modes[0], modes[1], 0) + digest + capture_digest
    assert len(header) == HEADER_SIZE
    binary = bytearray(header) + disc_binary
    assert len(binary) == HEADER_SIZE + 20 * RECORD_SIZE
    struct.pack_into("<I", binary, 28, zlib.crc32(binary[HEADER_SIZE:]))
    # Recheck both names immediately before writing, after the oracle ran.
    output, metadata_output = destinations(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(binary)
    metadata = {
        "schema": "EMRV1", "driver_sha256": digest.hex(), "iop_sha256": capture_digest.hex(),
        "asset_sha256": hashlib.sha256(binary).hexdigest(),
        "method": method,
        "register_map": "https://ps2dev.github.io/ps2sdk/spu2regs_8h.html",
        "source_init": "Extermination/src/func_001FB210.c",
        "initial_modes": [modes[0], modes[1]], "initial_return_volumes": [returns[0], returns[1]],
        "initial_written_registers": initial,
        "unknown": ["core master initialization", "MMIX initialization", "dynamic sequence mode changes"],
        "notes": ["Offsets are normalized 16-bit sample positions.",
                  "The work-area clear DMA is stubbed; no delay RAM is exported.",
                  "The raw page contains only registers written by the original calls."],
        "rows": rows,
    }
    metadata_output.write_text(json.dumps(metadata, indent=2) + "\n")
    print(f"Exported {len(rows)} effect configurations ({len(binary)} bytes) to {output}")
    print(f"Driver SHA256: {digest.hex()}")
    print(f"Asset SHA256: {metadata['asset_sha256']}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        # Do not expose oracle exception payloads that may contain instruction
        # words or original register contents.
        sys.exit(f"SPU2 effect export failed ({type(error).__name__}); no source data printed")
