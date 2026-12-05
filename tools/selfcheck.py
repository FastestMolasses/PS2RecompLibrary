#!/usr/bin/env python3
"""Self-check for the PS2 recomp library. Status: generic (library-internal).

Run from anywhere:  python3 tools/selfcheck.py [--quiet]

Checks, each reported as PASS/FAIL with the offending paths:
  links      every relative markdown link resolves to a file in the library
  python     every .py file compiles
  headers    every copied tool/runtime file carries Origin: and Status: lines
  readmes    every tool/runtime folder that holds files has a README.md
  forbidden  no disc-derived or third-party binary file types are present
  personal   no home-directory paths or e-mail addresses leaked into the text
  asm        no assembly listings (delegates to tools/agents/check_no_disassembly.py
             when present; otherwise a conservative built-in scan)
  index      INDEX.md's line counts and file lists match the tree (tools/build_index.py;
             `python3 tools/build_index.py --fix` rewrites the counts)
  paths      every library path written in backticks in the entry docs and the skills
             exists (START_HERE, USING, UPDATING, CLAUDE, AGENTS, README, every SKILL.md)

Exit status is 1 when any check fails. Run it before every commit to the library.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

TEXT_SUFFIXES = {
    ".md", ".py", ".c", ".h", ".m", ".mm", ".cpp", ".hpp", ".js", ".sh", ".toml",
    ".json", ".txt", ".yaml", ".yml", ".metal", ".hlsl", ".glsl", ".vert", ".frag",
    ".comp", ".inc", ".lcf", ".ld", ".lds", ".template", ".reference", ".swift",
    ".plist", ".cfg", ".ini", "",
}
FORBIDDEN_SUFFIXES = {
    ".iso", ".elf", ".bin", ".dat", ".irx", ".pss", ".p2s", ".ps2", ".o", ".obj",
    ".a", ".s", ".exe", ".dll", ".vag", ".wav", ".png", ".bmp", ".tga", ".mkv",
    ".mp4", ".xz", ".tgz", ".gz", ".zip", ".7z", ".dylib", ".so",
}
SKIP_DIRS = {".git", "__pycache__", ".venv"}

# Folders whose files are copies of project code and must carry provenance headers.
COPIED_ROOTS = ("tools", "runtime")
HEADER_EXEMPT_NAMES = {"README.md", "__init__.py", "MANIFEST.md"}
HEADER_EXEMPT_PATHS = {"tools/selfcheck.py", "tools/new_project.py",
                       "tools/install_skills.py", "tools/sync_sources.py", "tools/common/ps2project.py"}

# Docs an agent follows literally: a path they name in backticks must exist.
ENTRY_DOCS = ("START_HERE.md", "USING.md", "UPDATING.md", "CLAUDE.md", "AGENTS.md", "README.md",
              "PLATFORMS.md", "INDEX.md")
LIBRARY_ROOTS = ("knowledge/", "tools/", "runtime/", "templates/", "examples/", "tests/",
                 ".claude/skills/", ".github/")
# Paths with a library-looking prefix that live in a game project, not here.
PROJECT_ONLY = ("tools/bin", "tools/m2c", "tools/permuter", "tools/mwccps2", "tools/eegcc",
                "tools/my_", "tools/youtube_video", "tools/test_", "tools/export_", "tests/movie",
                "tools/decomp/tools")
# Root docs whose names only this library uses (CLAUDE.md, AGENTS.md and README.md also
# name a project's or the emulator fork's files, so a bare mention proves nothing).
ROOT_DOCS = {"INDEX.md", "START_HERE.md", "USING.md", "UPDATING.md", "PLATFORMS.md",
             "AUTHORING_RULES.md", "PROVENANCE.md", "SYNC_LOG.md"}
BACKTICK_RE = re.compile(r"`([^`\n]+)`")

LINK_RE = re.compile(r"(?<!\!)\[[^\]\n]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@(?!anthropic\.com)[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# A home directory on any of the three systems (macOS, Linux, Windows). Generic service
# accounts that carry no identity are not personal data.
HOME_RE = re.compile(r"(?:/Users/|/home/|[A-Za-z]:\\Users\\)(?!runner\b|user\b|me\b|you\b|name\b)[A-Za-z0-9_.-]+[/\\]")
# A line that is mostly "mnemonic operand, operand" in MIPS register syntax.
ASM_LINE_RE = re.compile(
    r"^\s*(?:/\*.*?\*/\s*)?(?:[0-9A-Fa-f]{6,8}:?\s+)?(?:[0-9A-Fa-f]{8}\s+)?"
    r"(?:addiu|addu|daddu|daddiu|lui|ori|andi|xori|sll|srl|sra|dsll|dsrl|lw|sw|lh|sh|lb|sb|"
    r"lbu|lhu|ld|sd|lq|sq|lwc1|swc1|jal|jalr|jr|beq|bne|beql|bnel|bgez|bltz|blez|bgtz|"
    r"mtc1|mfc1|slt|sltu|slti|sltiu|move|li|la|nop|qmfc2|qmtc2|ctc2|cfc2)\b\s+"
    r"\$?[a-z0-9]+\s*,\s*[-$%()\w]+",
)


def files() -> list[Path]:
    out = []
    for p in ROOT.rglob("*"):
        if p.is_file() and not (set(p.relative_to(ROOT).parts) & SKIP_DIRS):
            out.append(p)
    return sorted(out)


def read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return ""


def check_links(all_files: list[Path]) -> list[str]:
    bad = []
    for p in all_files:
        if p.suffix != ".md":
            continue
        text = read(p)
        # Fenced code blocks hold examples, not links.
        text = re.sub(r"```.*?```", "", text, flags=re.S)
        text = re.sub(r"`[^`\n]*`", "", text)
        for target in LINK_RE.findall(text):
            if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
                continue
            if target.startswith("<") or "{" in target:
                continue  # template placeholder
            path = target.split("#", 1)[0]
            if not path:
                continue
            resolved = (p.parent / path).resolve()
            if not resolved.exists():
                bad.append(f"{p.relative_to(ROOT)} -> {target}")
    return bad


def check_python(all_files: list[Path]) -> list[str]:
    bad = []
    for p in all_files:
        if p.suffix != ".py":
            continue
        try:
            # compile() in memory: writes no .pyc anywhere.
            compile(p.read_bytes(), str(p), "exec", dont_inherit=True)
        except (SyntaxError, ValueError) as exc:
            bad.append(f"{p.relative_to(ROOT)}: {str(exc)[:120]}")
    return bad


def check_headers(all_files: list[Path]) -> list[str]:
    bad = []
    for p in all_files:
        rel = p.relative_to(ROOT).as_posix()
        if not rel.startswith(COPIED_ROOTS):
            continue
        if p.name in HEADER_EXEMPT_NAMES or rel in HEADER_EXEMPT_PATHS:
            continue
        if p.suffix in {".md", ".json", ".txt", ".plist"}:
            continue
        head = "\n".join(read(p).splitlines()[:40])
        if "Status:" not in head or ("Origin:" not in head and "Status: generic" not in head):
            bad.append(rel)
    return bad


def check_readmes(all_files: list[Path]) -> list[str]:
    bad = []
    seen = set()
    for p in all_files:
        rel = p.relative_to(ROOT)
        if rel.parts[0] not in COPIED_ROOTS or len(rel.parts) < 3:
            continue
        top = ROOT / rel.parts[0] / rel.parts[1]
        if top in seen:
            continue
        seen.add(top)
        if not any((top / name).exists() for name in ("README.md",)) and not any(
            q.name.startswith("README") for q in (ROOT / rel.parts[0]).glob("README*")
        ):
            bad.append(top.relative_to(ROOT).as_posix())
    return bad


def check_forbidden(all_files: list[Path]) -> list[str]:
    return [p.relative_to(ROOT).as_posix() for p in all_files
            if p.suffix.lower() in FORBIDDEN_SUFFIXES]


def check_personal(all_files: list[Path]) -> list[str]:
    bad = []
    allowed_home: set[str] = set()   # no file may name a home directory
    for p in all_files:
        if p.suffix not in TEXT_SUFFIXES or p.name == "selfcheck.py":
            continue
        text = read(p)
        for m in EMAIL_RE.finditer(text):
            if m.group(0).endswith((".png", ".h", ".c", ".py")) or "example" in m.group(0):
                continue
            bad.append(f"{p.relative_to(ROOT)}: e-mail {m.group(0)}")
            break
        if p.name not in allowed_home and HOME_RE.search(text):
            bad.append(f"{p.relative_to(ROOT)}: home path {HOME_RE.search(text).group(0)}")
    return bad


def check_asm(all_files: list[Path]) -> list[str]:
    guard = ROOT / "tools" / "agents" / "check_no_disassembly.py"
    bad = []
    if guard.exists():
        proc = subprocess.run([sys.executable, str(guard), "--tree", str(ROOT)],
                              capture_output=True, text=True)
        if proc.returncode not in (0, 2):
            bad.extend(line for line in proc.stdout.splitlines()[:40] if line.strip())
        if proc.returncode == 2:
            guard = None  # the guard does not know --tree: fall through
    if not bad:
        for p in all_files:
            if p.suffix not in TEXT_SUFFIXES or p.name in {"selfcheck.py"}:
                continue
            run = 0
            for n, line in enumerate(read(p).splitlines(), 1):
                run = run + 1 if ASM_LINE_RE.match(line) else 0
                if run >= 3:
                    bad.append(f"{p.relative_to(ROOT)}:{n}: three consecutive instruction lines")
                    break
    return bad


def check_index(_all_files: list[Path]) -> list[str]:
    index = ROOT / "INDEX.md"
    if not index.is_file():
        return []
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import build_index
    finally:
        sys.path.pop(0)
    return build_index.problems(ROOT)[0]


def check_paths(all_files: list[Path]) -> list[str]:
    bad = []
    for p in all_files:
        rel = p.relative_to(ROOT).as_posix()
        if not (rel in ENTRY_DOCS or (rel.startswith(".claude/skills/") and p.name == "SKILL.md")
                or (rel.startswith("templates/skills/") and p.name == "SKILL.md")):
            continue
        for token in BACKTICK_RE.findall(read(p)):
            token = token.strip().rstrip(".,;:")
            words = token.split()
            if len(words) != 1:         # a command line: check each word that is a library path
                words = [w for w in words if w.startswith(LIBRARY_ROOTS)]
            for word in words:
                word = word.split("#", 1)[0].rstrip("/.,;:)")
                if not (word.startswith(LIBRARY_ROOTS) or word in ROOT_DOCS):
                    continue
                if any(ch in word for ch in "<>{}$|") or word.startswith(PROJECT_ONLY):
                    continue
                if rel.startswith("templates/") and not (ROOT / word).exists():
                    continue            # a template speaks about the project's own tree
                hit = any(ROOT.glob(word)) if "*" in word else (ROOT / word).exists()
                if not hit:
                    bad.append(f"{rel}: `{word}` does not exist in the library")
    return sorted(set(bad))


CHECKS = [
    ("links", check_links),
    ("python", check_python),
    ("headers", check_headers),
    ("readmes", check_readmes),
    ("forbidden", check_forbidden),
    ("personal", check_personal),
    ("asm", check_asm),
    ("index", check_index),
    ("paths", check_paths),
]


def main() -> int:
    quiet = "--quiet" in sys.argv
    only = [a for a in sys.argv[1:] if not a.startswith("--")]
    all_files = files()
    failed = 0
    for name, fn in CHECKS:
        if only and name not in only:
            continue
        problems = fn(all_files)
        status = "PASS" if not problems else f"FAIL ({len(problems)})"
        print(f"{name:10s} {status}")
        if problems:
            failed += 1
            shown = problems if not quiet else problems[:5]
            for item in shown:
                print(f"    {item}")
    print(f"{len(all_files)} files checked under {ROOT}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
