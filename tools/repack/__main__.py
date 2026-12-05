# Origin: <decomp>/tools/repack/__main__.py @ 61be81f3
# Status: reference
# Adapt: CLI of the Extermination repacker; proof-* and texture-upgrade commands name modules that were not copied
"""Native Python CLI; generated material stays in this checkout's build/repack."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import archive, iso

def output_path(value: Path) -> Path:
    return archive.safe_output(value)


def iso_summary(result: dict, destination: Path) -> dict:
    return {"image_path": str(destination), **{
        key: value for key, value in result.items() if key != "files"
    }}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("inventory", help="list and classify every ISO file")
    p.add_argument("--iso", type=Path, required=True)
    p.add_argument("--out", type=Path, help="optional JSON receipt under build/repack")
    p = commands.add_parser("unpack", help="unpack DATA.DAT and INDEX.IDX")
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--index", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p = commands.add_parser("pack", help="rebuild DATA.DAT and INDEX.IDX")
    p.add_argument("--tree", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p = commands.add_parser("unpack-iso", help="unpack ISO files and exact layout")
    p.add_argument("--iso", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p = commands.add_parser("pack-iso", help="rebuild a lossless ISO tree")
    p.add_argument("--tree", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--data", type=Path)
    p.add_argument("--index", type=Path)
    p = commands.add_parser("unpack-disc", help="unpack ISO and editable archive together")
    p.add_argument("--iso", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p = commands.add_parser("pack-disc", help="build archive, then ISO, from an unpacked disc")
    p.add_argument("--tree", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True, help="output directory")
    p = commands.add_parser("build-disc", help="compile boot and overlays, rebuild assets, and pack a disc")
    p.add_argument("--tree", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True, help="output directory including isolated build workspace")
    p.add_argument("--toolchain-root", type=Path, help="checkout containing the local compiler tools")
    p.add_argument("--require-original", action="store_true", help="fail unless the whole image matches the unpacked reference")
    p.add_argument("--resume", action="store_true", help="resume a failed overlay link after validating its existing fresh build")
    p.add_argument("--stream-bundle", type=Path, action="append", default=[], help="verified stream-pack bundle; repeat for music and voice")
    p = commands.add_parser("make-modpack", help="make a base-dependent pack from an edited loose tree")
    p.add_argument("--iso", type=Path, required=True, help="user-owned original disc")
    p.add_argument("--tree", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True, help="distribution .emmod under build/repack")
    p.add_argument("--authored", action="append", default=[], help="FULL-content target created wholly from scratch; archive/... or iso/...; repeat")
    p.add_argument("--stream-bundle", type=Path, action="append", default=[])
    for name in ("verify-modpack", "apply-modpack"):
        p = commands.add_parser(name, help="verify original identity, content policy and pack conflicts" if name.startswith("verify") else "apply packs to the user's original ISO through a fresh source build")
        p.add_argument("--iso", type=Path, required=True)
        p.add_argument("--pack", type=Path, action="append", required=True, help="repeat to combine independent packs")
        if name == "apply-modpack":
            p.add_argument("--out", type=Path, required=True)
            p.add_argument("--toolchain-root", type=Path)
    p = commands.add_parser("texture-upgrade-views", help="export the audited title-menu views and an upgrade spec")
    p.add_argument("--tree", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p = commands.add_parser("texture-upgrade", help="rewrite the closed title-menu texture profile and build instructions")
    p.add_argument("--tree", type=Path, required=True)
    p.add_argument("--spec", type=Path, required=True)
    p.add_argument("--quantize", choices=("exact", "median-cut"), default="exact")
    p = commands.add_parser("add-entry", help="append a resident archive entry into unused INDEX table space")
    p.add_argument("--tree", type=Path, required=True)
    p.add_argument("--region", required=True)
    p.add_argument("--id", type=lambda value: int(value, 0), required=True)
    p.add_argument("--input", type=Path, required=True)
    p = commands.add_parser("texture-unpack", help="decode texture uploads to reversible PNGs")
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--preset", help="a name from [tool.repack.texture_presets]")
    p.add_argument("--tex0", type=lambda value: int(value, 0), action="append")
    p = commands.add_parser("texture-pack", help="encode edited PNGs into their native upload template")
    p.add_argument("--tree", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--quantize", choices=("exact", "nearest"), default="exact")
    p.add_argument("--resize-uploads", action="store_true", help="allow bounded physical upload-canvas resizing; logical TEX0 dimensions remain fixed")
    p = commands.add_parser("audio-unpack", help="decode native sample banks or mono clips to PCM16 WAV")
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--kind", choices=("auto", "sshd", "raw", "vag"), default="auto")
    p.add_argument("--rate", type=int, default=48000)
    p = commands.add_parser("audio-pack", help="preserve unchanged ADPCM and encode edited WAV samples")
    p.add_argument("--tree", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p = commands.add_parser("table-unpack", help="decode a native message table to editable JSON")
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--kind", choices=("auto", "bank", "outer"), default="auto")
    p = commands.add_parser("table-pack", help="relocate translated strings and style anchors in native tables")
    p.add_argument("--tree", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p = commands.add_parser("stream-unpack", help="decode selected native music/voice cues to PCM16 WAV")
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--elf", type=Path, required=True, help="original matching boot ELF supplying cue tables")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--kind", choices=("auto", "music", "voice"), default="auto")
    p.add_argument("--cue", type=int, action="append", help="cue ID to export; repeat or omit for all")
    p = commands.add_parser("stream-pack", help="encode edited cues and emit a verified build-disc bundle")
    p.add_argument("--tree", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p = commands.add_parser("model-unpack", help="export understood native packets to same-topology glTF")
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--kind", choices=("auto", "skinned", "static"), default="auto")
    p = commands.add_parser("model-pack", help="import same-topology glTF edits into native packets")
    p.add_argument("--tree", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p = commands.add_parser("proof-title", help="cold-boot a disc hidden in private cardless PCSX2 and capture its title")
    p.add_argument("--texture-tree", type=Path, help="also verify the upgraded title compositor and sampler table in live RAM")
    p.add_argument("--iso", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p = commands.add_parser("proof-gameplay", help="cold New Game capture and native player/stream observations")
    p.add_argument("--iso", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--model", type=Path, help="expected edited player resource chunk28/f00_id3b.bin")
    p.add_argument("--frames", type=int, default=400)
    p.add_argument("--status-model", action="store_true", help="capture the full player model in STATUS, then return to field control")
    p.add_argument("--voice-route", action="store_true", help="continue the controller route to the first voiced dialogue")
    args = parser.parse_args(argv)
    try:
        if args.command == "inventory":
            result = iso.inventory(args.iso)
            report = json.dumps(result, indent=2) + "\n"
            if args.out:
                dest = output_path(args.out)
                if dest == args.iso.resolve() or (dest.exists() and dest.samefile(args.iso)):
                    raise ValueError("inventory output aliases the source ISO")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(report)
                print(f"Inventory written to {dest}")
            else:
                print(report, end="")
        elif args.command == "unpack":
            archive.unpack_archive(args.data, args.index, output_path(args.out))
            print(f"Archive unpacked to {args.out}")
        elif args.command == "pack":
            out = output_path(args.out)
            out.mkdir(parents=True, exist_ok=True)
            result = archive.pack_archive(args.tree, out / "DATA.DAT", out / "INDEX.IDX")
            print(json.dumps(result, indent=2))
        elif args.command == "unpack-iso":
            iso.unpack(args.iso, output_path(args.out))
            print(f"ISO unpacked to {args.out}")
        elif args.command == "pack-iso":
            overrides = {}
            if args.data:
                overrides["DATA/DATA.DAT"] = args.data
            if args.index:
                overrides["DATA/INDEX.IDX"] = args.index
            result = iso.pack(args.tree, output_path(args.out), overrides=overrides)
            print(json.dumps(iso_summary(result, args.out), indent=2))
        elif args.command == "unpack-disc":
            out = output_path(args.out)
            # Both unpackers reject existing populated destinations, so an edited
            # tree cannot silently be replaced by another extraction.
            if out.exists() and any(out.iterdir()):
                raise ValueError("unpack-disc destination must be empty")
            iso.unpack(args.iso, out / "iso")
            files = out / "iso" / "files" / "DATA"
            archive.unpack_archive(files / "DATA.DAT", files / "INDEX.IDX", out / "archive")
            print(f"Disc unpacked to {out}; edit {out / 'archive'}")
        elif args.command == "pack-disc":
            out = output_path(args.out)
            tree = args.tree.resolve()
            if any((tree / name).exists() or (tree / name).is_symlink()
                   for name in ("stream-edits.json", "texture-upgrades.json")):
                raise ValueError("tree contains boot-edit instructions; use build-disc to compile and apply them")
            if out == tree or out.is_relative_to(tree) or tree.is_relative_to(out):
                raise ValueError("pack-disc output directory must be separate from its input tree")
            out.mkdir(parents=True, exist_ok=True)
            packed = archive.pack_archive(tree / "archive", out / "DATA.DAT", out / "INDEX.IDX")
            disc = iso.pack(tree / "iso", out / "Extermination.iso", overrides={
                "DATA/DATA.DAT": out / "DATA.DAT", "DATA/INDEX.IDX": out / "INDEX.IDX",
            })
            print(json.dumps({"archive": packed, "iso": iso_summary(disc, out / "Extermination.iso")}, indent=2))
        elif args.command == "proof-title":
            from . import proof
            print(json.dumps(proof.capture_title(args.iso, args.out, texture_tree=args.texture_tree), indent=2))
        elif args.command == "proof-gameplay":
            from . import proof
            print(json.dumps(proof.capture_gameplay(args.iso, args.out, model=args.model, frames=args.frames,
                                                   voice_route=args.voice_route, status_model=args.status_model), indent=2))
        elif args.command == "add-entry":
            print(json.dumps(archive.add_entry(args.tree, args.region, args.id, args.input), indent=2))
        elif args.command in ("make-modpack", "verify-modpack", "apply-modpack"):
            from . import modpack
            if args.command == "make-modpack":
                result = modpack.make_modpack(args.iso, args.tree, args.out, authored=args.authored,
                                              stream_bundles=args.stream_bundle)
            elif args.command == "verify-modpack":
                result = modpack.verify_modpack(args.iso, args.pack)
            else:
                options = {"progress": lambda message: print(message, file=sys.stderr, flush=True)}
                if args.toolchain_root:
                    options["toolchain_root"] = args.toolchain_root
                result = modpack.apply_modpack(args.iso, args.pack, args.out, **options)
            print(json.dumps(result, indent=2))
        elif args.command in ("texture-upgrade-views", "texture-upgrade"):
            from . import texture_upgrade
            result = (texture_upgrade.export_views(args.tree, args.out) if args.command.endswith("-views")
                      else texture_upgrade.upgrade_tree(args.tree, args.spec, quantize=args.quantize))
            print(json.dumps(result, indent=2))
        elif args.command.startswith("texture-"):
            from . import textures
            if args.command == "texture-unpack":
                result = textures.unpack(args.input, args.out, tex0=args.tex0, preset=args.preset)
            else:
                result = textures.pack(args.tree, args.out, quantize=args.quantize, resize_uploads=args.resize_uploads)
            print(json.dumps(result, indent=2))
        elif args.command.startswith("audio-"):
            from . import audio
            if args.command == "audio-unpack":
                result = audio.unpack_audio(args.input, args.out, kind=args.kind, rate=args.rate)
            else:
                result = audio.pack_audio(args.tree, args.out)
            print(json.dumps(result, indent=2))
        elif args.command.startswith("table-"):
            from . import tables
            if args.command == "table-unpack":
                result = tables.unpack_table(args.input, args.out, kind=args.kind)
            else:
                result = tables.pack_table(args.tree, args.out)
            print(json.dumps(result, indent=2))
        elif args.command.startswith("stream-"):
            from . import streams
            if args.command == "stream-unpack":
                result = streams.unpack_stream(args.input, args.elf, args.out, kind=args.kind, cues=args.cue)
            else:
                result = streams.pack_stream(args.tree, args.out)
            # Detailed cue rows belong in the local sidecar, not terminal output.
            print(json.dumps({k: v for k, v in result.items() if k not in ("rows", "exports")}, indent=2))
        elif args.command.startswith("model-"):
            from . import models
            if args.command == "model-unpack":
                result = models.unpack_model(args.input, args.out, kind=args.kind)
            else:
                result = models.pack_model(args.tree, args.out)
            print(json.dumps({k: v for k, v in result.items() if k not in ("layout", "gltf")}, indent=2))
        elif args.command == "build-disc":
            from .build_disc import build_disc
            out, tree = output_path(args.out), args.tree.resolve()
            if out == tree or out.is_relative_to(tree) or tree.is_relative_to(out):
                raise ValueError("build-disc output must be separate from its input tree")
            options = {"progress": lambda message: print(message, file=sys.stderr, flush=True)}
            if args.toolchain_root:
                options["toolchain_root"] = args.toolchain_root
            if args.resume:
                options["resume"] = True
            receipt = build_disc(tree, out, stream_bundles=args.stream_bundle, **options)
            print(json.dumps(receipt, indent=2))
            if args.require_original and not receipt["iso"]["unchanged"]:
                raise ValueError(f"source-built disc differs from the reference; see {out / 'build-disc.json'}")
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        parser.exit(1, f"repack: {exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
