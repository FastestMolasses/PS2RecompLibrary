#!/usr/bin/env python3
"""Keep INDEX.md honest: line counts and file lists are generated, not remembered.

Status: generic (library-internal). Runs on macOS, Linux and Windows.

    python3 tools/build_index.py --check     # exit 1 when INDEX.md drifted from the tree
    python3 tools/build_index.py --fix       # rewrite the line counts in place
    python3 tools/build_index.py --tokens    # measured sizes for the table in USING.md

`tools/selfcheck.py` runs the same check (its `index` line), so a commit cannot leave
the index stale. What is checked:

  counts   every `| [name](path) | N | ...` row, and every "(N lines)" after a link,
           says the file's real line count
  docs     every markdown file under knowledge/ is linked from INDEX.md
  tools    every folder under tools/ that has a README is named in INDEX.md, and so is
           every top-level script in tools/
  skills   every skill under .claude/skills/ is named in INDEX.md

`--fix` corrects the counts. A missing row needs a human sentence ("Holds"), so it is
reported, not invented.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROW_RE = re.compile(r"^(\|\s*\[[^\]]+\]\(([^)#\s]+)\)\s*\|\s*)(\d+)(\s*\|)", re.M)
PROSE_RE = re.compile(r"(\]\(([^)#\s]+)\)\s*\()(\d+)( lines\))")


def line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def problems(root: Path = ROOT) -> tuple[list[str], str]:
    """(what is wrong, INDEX.md text with the counts corrected)."""
    index = root / "INDEX.md"
    text = index.read_text(encoding="utf-8")
    out: list[str] = []

    def fix(match: re.Match) -> str:
        target = root / match.group(2)
        if not target.is_file():
            return match.group(0)           # the links check reports a missing file
        real = line_count(target)
        if real != int(match.group(3)):
            out.append(f"INDEX.md: {match.group(2)} is {real} lines, the index says {match.group(3)}")
        return f"{match.group(1)}{real}{match.group(4)}"

    fixed = PROSE_RE.sub(fix, ROW_RE.sub(fix, text))
    linked = set(re.findall(r"\]\(([^)#\s]+)\)", text))
    for doc in sorted((root / "knowledge").rglob("*.md")):
        rel = doc.relative_to(root).as_posix()
        if rel not in linked:
            out.append(f"INDEX.md: {rel} is not listed (add a row saying what it holds)")
    tools = root / "tools"
    if tools.is_dir():
        for entry in sorted(tools.iterdir()):
            if entry.name.startswith((".", "__")):
                continue
            if entry.is_dir() and (entry / "README.md").is_file() and f"tools/{entry.name}" not in text:
                out.append(f"INDEX.md: tools/{entry.name} is not listed")
            if entry.is_file() and entry.suffix == ".py" and entry.name not in text:
                out.append(f"INDEX.md: tools/{entry.name} is not named")
    skills = root / ".claude" / "skills"
    if skills.is_dir():
        for entry in sorted(skills.iterdir()):
            if (entry / "SKILL.md").is_file() and f"`{entry.name}`" not in text:
                out.append(f"INDEX.md: skill {entry.name} is not named")
    return out, fixed


def tokens(root: Path = ROOT) -> str:
    """Sizes as characters / 4, the measure USING.md section 4 uses."""
    def size(path: Path) -> int:
        return len(path.read_text(encoding="utf-8", errors="replace")) // 4

    docs = sorted(size(p) for p in (root / "knowledge").rglob("*.md"))
    skills = sorted((root / ".claude" / "skills").glob("*/SKILL.md"))
    descriptions = 0
    bodies = []
    for skill in skills:
        text = skill.read_text(encoding="utf-8")
        head, _, body = text.partition("\n---\n")
        descriptions += len(head) // 4
        bodies.append(len(body) // 4)
    readmes = sorted(size(p) for p in (root / "tools").glob("*/README.md"))
    code = sum(size(p) for base in ("tools", "runtime") for p in (root / base).rglob("*")
               if p.is_file() and p.suffix in {".py", ".c", ".h", ".m", ".mm", ".js", ".sh", ".metal"})
    lines = [f"skills: {len(skills)}; descriptions together ~{descriptions}; bodies {min(bodies)} to {max(bodies)}",
             f"INDEX.md ~{size(root / 'INDEX.md')}; knowledge/00_principles.md ~{size(root / 'knowledge/00_principles.md')}",
             f"knowledge docs: {len(docs)}; median ~{docs[len(docs) // 2]}; largest ~{docs[-1]}; together ~{sum(docs)}",
             f"tool-folder READMEs: {readmes[0]} to {readmes[-1]}",
             f"tool and runtime code together ~{code}"]
    return "\n".join(lines)


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "--check"
    if mode == "--tokens":
        print(tokens())
        return 0
    if mode not in ("--check", "--fix"):
        sys.exit(__doc__.split("\n\n")[1])
    found, fixed = problems()
    if mode == "--fix":
        (ROOT / "INDEX.md").write_text(fixed, encoding="utf-8")
        found = [p for p in found if "lines, the index says" not in p]
        print("INDEX.md: line counts rewritten")
    for item in found:
        print(item)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
