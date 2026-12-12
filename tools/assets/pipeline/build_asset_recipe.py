#!/usr/bin/env python3
"""build_asset_recipe.py - compose the ordered asset recipe that setup_assets.py runs.

Origin: extermination-recomp/tools/build_asset_recipe.py @ 61ae64aa
Status: needs-config (the composition rules that were Python constants in the first
        project now live in a committed JSON rules file; tests/test_build_asset_recipe.py
        runs it on a made-up project; untested on a second game)
Adapt:  write the rules file ([tool.build_asset_recipe] rules); keep the base recipe and
        the step map as the project's committed sources.

    python3 tools/build_asset_recipe.py          # write the recipe
    python3 tools/build_asset_recipe.py --check  # exit 1 if the committed recipe is out of date

The recipe is GENERATED, never edited by hand, from two committed sources:
  1. a base recipe proven on an empty checkout (for example the first level from an
     empty assets tree: startup, New Game, the first area), with its exact commands
     and the steps the step map lacks; it runs first, in its own order;
  2. the step map (asset_exporters.json: every export step's command and outputs,
     tools/assets/pipeline/README.md), in its order, changed by the rules file:
       producers     {step: [script, ...]}  scripts that write what a step copies, run
                     just before it (no arguments, cwd "port"); their step name is the
                     script's stem without "export_"
       extra_before  {step: [step objects]}  hand-run steps that must precede a step
       move_before   {step: other}           move a step (with its producers) before another
       move_after    {step: other}           move a step (with its producers and
                                             extra_before steps) just after another
       extra_outputs {step: [path, ...]}     outputs a step writes that the map does not list
       extra         [{"after": step|null, "steps": [step objects]}]
                     steps only ever run by hand (null: appended at the end)
       final         [step objects]  the last steps of the recipe, after everything else. A
                     step object may carry "collect_outputs": {"suffix": ".x", "exclude": [..]}:
                     its outputs then also list every earlier step's output ending in that
                     suffix (minus the excluded paths, with the "assets/" prefix removed for
                     the comparison), so a final step that folds all such files into one
                     store declares them without a hand-kept list (Extermination example:
                     the texture-store step that turns every world texture catalog into an
                     index over one store of distinct texels; port 61ae64aa)
A step of (2) whose outputs a step of (1) also writes is an error: one file, one writer.
A step name that appears twice is an error.

Why generated: in the first project the per-lane proofs each ran on a clone of the
installed assets and passed, yet the first run of the whole composed recipe on empty
checkouts found three ordering bugs and 18 files no step listed (hand-run movies,
shadow proxies, screens). The rules file is where those findings are written down
(knowledge/assets/disc_only_assets.md).

Configuration (ps2project.toml; paths relative to the config's folder):

    [tool.build_asset_recipe]
    base   = "tools/asset_recipe_base.json"     # {"steps": [{name, cwd, cmd, outputs}]}
    map    = "tools/asset_exporters.json"       # {"steps": {name: {cmd, outputs, cwd?}}}
    rules  = "tools/asset_recipe_rules.json"    # the composition rules above (optional)
    out    = "tools/asset_recipe.json"          # what setup_assets.py reads

Pure Python 3.11; runs anywhere.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "common"))
import ps2project  # noqa: E402


def producer_name(script: str) -> str:
    return Path(script).stem.removeprefix("export_")


def compose(base: list[dict], steps_map: dict, rules: dict, root: Path | None = None) -> list[dict]:
    producers = rules.get("producers", {})
    extra_before = rules.get("extra_before", {})
    move_before = rules.get("move_before", {})
    move_after = rules.get("move_after", {})
    extra_outputs = rules.get("extra_outputs", {})
    extra = rules.get("extra", [])
    final = rules.get("final", [])

    have = {s["name"] for s in base}
    base_outputs = {o for s in base for o in s.get("outputs", [])}
    rest = []
    for name, s in steps_map.items():
        if name in have:
            continue
        clash = base_outputs.intersection(s.get("outputs", []))
        if clash:
            raise SystemExit(f"{name} writes {sorted(clash)[0]}, which a base-recipe step also writes")
        rest.append({"name": name, "cwd": s.get("cwd", "port"), "cmd": s["cmd"], "outputs": list(s.get("outputs", []))})
    names = [s["name"] for s in rest]
    for step, before in move_before.items():
        if step not in names or before not in names:
            raise SystemExit(f"move_before: {step} or {before} is not a step")
        moved = rest.pop(names.index(step))
        names.remove(step)
        rest.insert(names.index(before), moved)
        names.insert(names.index(before), step)
    out = []
    for s in rest:
        for script in producers.get(s["name"], []):
            if root is not None and not (root / script).is_file():
                raise SystemExit(f"{script} (a producer of {s['name']}) is missing")
            pname = producer_name(script)
            if pname in names:
                raise SystemExit(f"producer {pname} is already a step")
            out.append({"name": pname, "cwd": "port", "cmd": ["python3", script], "outputs": []})
        out.extend(extra_before.get(s["name"], []))
        s["outputs"] = s["outputs"] + [o for o in extra_outputs.get(s["name"], []) if o not in s["outputs"]]
        out.append(s)
        for item in extra:
            if item.get("after") == s["name"]:
                out.extend(item["steps"])
    for item in extra:
        if item.get("after") is None:
            out.extend(item["steps"])
        elif item["after"] not in names:
            raise SystemExit(f"extra: anchor {item['after']} is not a step")
    for step, after in move_after.items():
        order = [s["name"] for s in out]
        if step not in order or after not in order:
            raise SystemExit(f"move_after: {step} or {after} is not a step")
        at = order.index(step)
        lead = {producer_name(x) for x in producers.get(step, [])}
        lead |= {s["name"] for s in extra_before.get(step, [])}
        start = at
        while start > 0 and out[start - 1]["name"] in lead:
            start -= 1
        block = out[start:at + 1]
        del out[start:at + 1]
        out[[s["name"] for s in out].index(after) + 1:0] = block
    steps = base + out
    for item in final:
        item = dict(item)
        collect = item.pop("collect_outputs", None)
        if collect:
            skip = set(collect.get("exclude", []))
            found = sorted({o for s in steps for o in s.get("outputs", [])
                            if o.endswith(collect["suffix"]) and o.removeprefix("assets/") not in skip})
            item["outputs"] = list(item.get("outputs", [])) + found
        steps.append(item)
    seen = set()
    for s in steps:
        if s["name"] in seen:
            raise SystemExit(f"step {s['name']} appears twice")
        seen.add(s["name"])
    return steps


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    cfg = ps2project.load()
    t = cfg.tool("build_asset_recipe")

    def at(key: str, default: str | None) -> Path | None:
        value = t.get(key, default)
        if not value:
            return None
        p = Path(os.path.expanduser(str(value)))
        return p if p.is_absolute() else cfg.root / p

    def read(path: Path | None, default):
        if path is None or not path.is_file():
            if default is None:
                raise SystemExit(f"{path} is missing")
            return default
        return json.loads(path.read_text(encoding="utf-8"))

    base = read(at("base", "tools/asset_recipe_base.json"), None)["steps"]
    steps_map = read(at("map", "tools/asset_exporters.json"), None)["steps"]
    rules = read(at("rules", "tools/asset_recipe_rules.json"), {})
    out = at("out", "tools/asset_recipe.json")
    doc = {"what": "Every export step, in order, from the disc alone: run by setup_assets.py. "
                   "Generated by build_asset_recipe.py from the base recipe, the step map and the "
                   "rules file; do not edit.",
           "steps": compose(base, steps_map, rules, cfg.root)}
    text = json.dumps(doc, indent=1) + "\n"
    if a.check:
        ok = out.is_file() and out.read_text(encoding="utf-8") == text
        print(f"{out.name}: " + ("up to date" if ok else "OUT OF DATE (run build_asset_recipe.py)"))
        return 0 if ok else 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out}: {len(doc['steps'])} steps")
    return 0


if __name__ == "__main__":
    sys.exit(main())
