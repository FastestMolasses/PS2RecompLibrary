#!/usr/bin/env python3
# Origin: extermination-port/tools/spu2_stage_route.py @ 61ae64aa
# Status: needs-config
# Adapt: the effect asset check (2576 bytes, magic EMRV, two mode words at offset 20) is the port's own export_spu2_effects.py format: change it to your effects asset. Pairs with spu2_stage_bridge.c (spu2_stage_route_voice / spu2_stage_mix), spu2_stage_compare.py and spu2_observer_controls.py. Untested on a second game; not run here (needs a private capture).
"""Conditional offline core routing/reverb over a completed voice-stage report.

No measured reverb RAM/FIR state exists in this capture. The required explicit
--zero-history-experiment flag permits a zero-history model, never a fidelity
pass. Both dry/master and game-reverb variants are written privately. Core0
feeds Core1 using the public SPU2 Overview MMIX diagram. Memory-input PCM and
final output-block controls are not captured and remain explicit limitations.
"""
from __future__ import annotations

import argparse
import ctypes as C
import json
from pathlib import Path
import struct
import wave

from spu2_stage_compare import (compile_bridge, digest, integer, private_destination,
                                wav_info, write_pcm)


class MixState(C.Structure):
    _fields_ = [("dry", (C.c_uint32 * 2) * 2), ("wet", (C.c_uint32 * 2) * 2),
                ("mmix", C.c_uint16 * 2), ("attributes", C.c_uint16 * 2),
                ("master", (C.c_uint16 * 2) * 2),
                ("avol", (C.c_int16 * 2) * 2), ("bvol", (C.c_int16 * 2) * 2),
                ("evol", (C.c_int16 * 2) * 2),
                ("mode", C.c_uint32 * 2), ("start", C.c_uint32 * 2),
                ("end", C.c_uint32 * 2)]


class Change(C.Structure):
    _fields_ = [("frame", C.c_uint64), ("core", C.c_uint32), ("field", C.c_uint32),
                ("value", C.c_int32), ("reserved", C.c_uint32)]


def raw_word(value):
    if type(value) is not int or not 0 <= value <= 0xffff:
        raise ValueError("missing or invalid measured register word")
    return value


def signed_word(value):
    value = raw_word(value)
    return value - 0x10000 if value & 0x8000 else value


def normalize_controls(controls, effects, frames):
    if controls.get("schema") != "spu2-observer-core-controls-v1" or controls["rate"] != 48000:
        raise ValueError("invalid core-control schema/rate")
    if controls["output_frames"] != [frames, frames] or controls["unmapped"]:
        raise ValueError("core-control clock differs or has unmapped events")
    initial = controls["initial_state"]
    if initial.get("schema") != "spu2-normalized-initial-state-v1":
        raise ValueError("core state is not normalized original evidence")
    effect_data = effects.read_bytes()
    if len(effect_data) != 2576 or effect_data[:4] != b"EMRV":
        raise ValueError("invalid effect asset")
    modes = struct.unpack_from("<II", effect_data, 20)
    state = MixState()
    seen = set()
    for item in initial["cores"]:
        core = integer(item["core"], "core")
        if core > 1 or core in seen:
            raise ValueError("invalid/duplicate core")
        seen.add(core)
        for field, target in (("mmix", state.mmix), ("attributes", state.attributes)):
            target[core] = raw_word(item[field])
        for fields, target in ((("dry_left", "dry_right"), state.dry),
                               (("wet_left", "wet_right"), state.wet)):
            for side, name in enumerate(fields):
                value = integer(item[name], name)
                if value > 0xffffff:
                    raise ValueError("mask exceeds 24 voices")
                target[core][side] = value
        for field, target, decode in (("master", state.master, raw_word),
                                     ("input_a", state.avol, signed_word),
                                     ("input_b", state.bvol, signed_word),
                                     ("effect_return", state.evol, signed_word)):
            if len(item[field]) != 2:
                raise ValueError("stereo field must have two words")
            for side in range(2):
                target[core][side] = decode(item[field][side])
        # Unsupported pitch modulation/noise would invalidate voice PCM.
        if item["pmon"] not in (None, 0) or item["non"] not in (None, 0):
            raise ValueError("PMON/noise requires an independent source renderer")
        state.mode[core] = modes[core]
        state.start[core] = integer(item["effect_start"], "effect start")
        state.end[core] = integer(item["effect_end"], "effect end")
    if seen != {0, 1}:
        raise ValueError("both cores are required")
    field_ids = {"wet_left": 0, "wet_right": 1,
                 "effect_return_left": 2, "effect_return_right": 3}
    changes = []
    for item in controls["changes"]:
        frame = integer(item["output_frame"], "output frame")
        if frame >= frames or item["core"] not in (0, 1):
            raise ValueError("core event outside output timeline/core")
        if not item.get("origin"):
            raise ValueError("core event needs provenance")
        field = field_ids[item["field"]]
        value = signed_word(item["value"]) if field >= 2 else integer(item["value"], "wet mask")
        if field < 2 and value > 0xffffff:
            raise ValueError("wet mask exceeds 24 voices")
        changes.append(Change(frame, item["core"], field, value, 0))
    if any(a.frame > b.frame for a, b in zip(changes, changes[1:])):
        raise ValueError("core events not chronological")
    return state, (Change * len(changes))(*changes)


def read_pcm(path):
    meta = wav_info(path)
    with wave.open(str(path), "rb") as stream:
        data = stream.readframes(meta["frames"])
    if len(data) != meta["frames"] * 4:
        raise ValueError("truncated voice PCM")
    return meta, data


def configure(lib):
    ptr = C.c_void_p
    lib.spu2_stage_route_voice.argtypes = [ptr, ptr, C.c_size_t, C.c_uint, C.c_uint,
                                         ptr, ptr, C.c_size_t]
    lib.spu2_stage_route_voice.restype = C.c_int
    lib.spu2_stage_mix.argtypes = [ptr, C.c_size_t, ptr, ptr, C.c_size_t,
                                  C.c_char_p, ptr, ptr]
    lib.spu2_stage_mix.restype = C.c_int


def render(stage_path, controls_path, effects, out):
    report = json.loads(stage_path.read_text())
    source_manifest_path = stage_path.parent / "input.json"
    if digest(source_manifest_path) != report["manifest_sha256"]:
        raise ValueError("source manifest differs from completed voice report")
    source_manifest = json.loads(source_manifest_path.read_text())
    frames = integer(report["mix_mapping"]["frames"], "frames", 1)
    controls = json.loads(controls_path.read_text())
    if controls["provenance"]["events_sha256"] != report["input_sha256"]["events"]:
        raise ValueError("core controls use a different observer timeline")
    initial, changes = normalize_controls(controls, effects, frames)
    lib, hashes = compile_bridge(out)
    configure(lib)
    buses = (C.c_int32 * (frames * 8))()
    ranges = {}
    for item in source_manifest["mix"]["ranges"]:
        ranges.setdefault(item["domain"], []).append(item)
    for domain_text, entry in report["domains"].items():
        domain = int(domain_text)
        for voice in entry["voices"]:
            meta, raw = read_pcm(Path(voice["output"]))
            if meta["frames"] != entry["frames"]:
                raise ValueError("voice frame count differs from domain")
            if meta["sha256"] != voice["sha256"]:
                raise ValueError("voice PCM differs from completed voice report")
            source = C.create_string_buffer(raw)
            mapped = (C.c_int16 * (frames * 2))()
            for item in ranges[domain]:
                start, target, count = (item[k] for k in ("source_frame", "output_frame", "count"))
                if min(start, target, count) < 0 or start + count > meta["frames"] or target + count > frames:
                    raise ValueError("voice mapping exceeds bounds")
                C.memmove(C.byref(mapped, target * 4), C.byref(source, start * 4), count * 4)
            if lib.spu2_stage_route_voice(buses, mapped, frames, voice["voice"] // 24,
                                          voice["voice"] % 24, C.byref(initial),
                                          changes, len(changes)):
                raise ValueError("invalid VMIX voice routing")
    master, reverb = [(C.c_int16 * (frames * 2))() for _ in range(2)]
    if lib.spu2_stage_mix(buses, frames, C.byref(initial), changes, len(changes),
                          str(effects).encode(), master, reverb):
        raise ValueError("invalid core chain, effect area or control timeline")
    outputs = {}
    for name, pcm in (("core_master", master), ("game_reverb_zero_history", reverb)):
        path = out / (name + ".wav")
        write_pcm(path, pcm, frames)
        outputs[name] = wav_info(path)
    from test_spu2_output_compare import compare_spans
    delta = compare_spans(Path(outputs["core_master"]["path"]),
                          Path(outputs["game_reverb_zero_history"]["path"]),
                          [{"reference_start": 0, "native_start": 0, "frames": frames}],
                          frames, frames)
    return {
        "schema": "spu2-routed-stage-report-v1", "outputs": outputs,
        "tool_sha256": digest(Path(__file__)),
        "reverb_increment": delta, "frames": frames,
        "provenance": {"voice_report": digest(stage_path), "controls": digest(controls_path),
                       "effects": digest(effects), "sources": hashes},
        "fidelity_pass": False,
        "history": "conditional zero RAM and reset FIR; not observed original state",
        "configuration_scenario": controls["initial_state"].get("source_scenario", "see initialization receipt"),
        "unknown_initial_fields": {
            str(c["core"]): [name for name, value in c.items()
                            if value is None or isinstance(value, list) and None in value]
            for c in controls["initial_state"]["cores"]},
        "initial_master_words_all_zero": all(value == 0 for core in initial.master for value in core),
        "limits": controls["limits"] + [
            "Core configuration values are original-instruction evidence, applied on native mapped clocks.",
            "Voice histories/lifetimes remain bounded by the native capture.",
            "Unknown initial PMON/NON is not recovered; this experiment retains native nonmodulated sources.",
            "Memory-input PCM is zero in this experiment; startup/movie producers are excluded.",
            "MMIX follows public SPU2 documentation; simultaneous core0-to-core1 timing is unmeasured.",
            "Wide bus summation and clipping points are model choices.",
            "Reverb FIR/phase is PS1-derived; initial RAM, cursor and FIR history are unmeasured.",
            "Final device output-block and ATTR mute behavior are not modeled.",
            "No per-voice original isolation or bit-exact SPU2 claim.",
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage-report", type=Path, required=True)
    p.add_argument("--controls", type=Path, required=True)
    p.add_argument("--effects", type=Path, required=True)
    p.add_argument("--zero-history-experiment", action="store_true", required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    try:
        out = private_destination(args.out)
        out.mkdir(parents=True, exist_ok=False)
        result = render(args.stage_report.resolve(), args.controls.resolve(), args.effects.resolve(), out)
        (out / "report.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
        delta = result["reverb_increment"]
        print(f"Conditional reverb increment: max={delta['max_abs']} RMS={delta['rms']:.9f}; not a fidelity PASS")
        return 0
    except (ValueError, KeyError, TypeError, OSError, wave.Error) as error:
        print("SPU2 routing diagnostic invalid: " + str(error))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
