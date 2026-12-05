#!/usr/bin/env python3
"""Find what a source project changed since the library last absorbed it.

Status: generic (library-internal). Read-only on the source repos (git log/diff only).
Runs on macOS, Linux and Windows (Python 3.11+, git on PATH).

The library is distilled from living projects. Every copied file records where it came
from (`Origin: <repo>/<path> @ <commit>`), every doc ends with a "Sources" list, and
`sync_state.toml` records the last commit of each source repo that was absorbed. With
those three facts this tool turns "here are the new commits" into a work list:

    python3 tools/sync_sources.py status
    python3 tools/sync_sources.py report --source decomp --to <commit> [--out sync_report.md]
    python3 tools/sync_sources.py report --all
    python3 tools/sync_sources.py mark decomp <commit>      # after the transfer is done

`report` lists, for the range last_synced..to:
  1. COPIES TO REFRESH   library files whose origin file changed; each copy is marked `done`
                         once its Origin commit contains the change (`mark` refuses before that)
  2. DOCS TO REVISIT     library docs whose "## Sources" list cites a changed source doc.
                         Matching is per repository: name the repository in the bullet
                         ("decomp `docs/X.md`") when several sources have a file of that name
  3. NO COPY, NOT CITED  other changed docs/tools/runtime files, each with the library files
                         that mention it (a README saying "not copied" no longer hides it)
  4. COMMITS             the subjects, oldest first, as the reading list for lessons
  5. INBOX               the open lines of the project's lesson inbox (`inbox` key), the
                         one-line candidates lanes left for the library
and, after the sources, any `Origin:` line whose repository token is not a known source.
Section 1 marks a copy `done` once its Origin commit contains the file's last change, so
the report can be re-run as a checklist. Pass --to <commit> when the source repository is
still moving: HEAD at report time is what `mark` should record, not HEAD at the end.

It decides nothing. An agent (skill `ps2-library-sync`) reads the report, reads the
diffs, and transfers what would help a different game, following AUTHORING_RULES.md.

Source repo locations are per machine: `sync_local.toml` (not committed; copy
`sync_local.example.toml`), overridable per run with `--path <dir>` or the environment
variable `PS2LIB_SOURCE_<NAME>`. `sync_state.toml` (committed) holds only what was absorbed.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent
STATE = LIB / "sync_state.toml"
SKIP_DIRS = {".git", "__pycache__", ".venv"}
ORIGIN_RE = re.compile(
    r"Origin:\s*(?:[^\n@]*?\s)?`?(<decomp>|<port>|<fork>|[A-Za-z0-9_.-]+)/([^\s@`,]+)[^@\n]*@\s*([0-9a-f]{7,40})"
)
# Paths in a source repo worth reporting when nothing in the library cites them.
INTERESTING = ("docs/", "tools/", "src/gs/", "src/gfx/", "src/platform/", "src/audio/",
               ".claude/skills/", "CLAUDE.md", "Makefile", "docker/", "config/")


# Origin lines that parse but name no source in sync_state.toml (a mistyped repo token, or a
# line such as "Origin: <prose> docs/x.md @ <commit>"): such a copy never shows up in section 1.
UNRESOLVED: list[tuple[Path, str]] = []


def die(msg: str) -> "NoReturn":  # noqa: F821
    sys.exit(f"sync_sources: {msg}")


LOCAL = LIB / "sync_local.toml"


def load_state() -> dict:
    """sync_state.toml (committed: what was absorbed) merged with sync_local.toml (per
    machine, not committed: where each source checkout lives)."""
    if not STATE.is_file():
        die(f"{STATE} is missing")
    with STATE.open("rb") as fh:
        state = tomllib.load(fh)
    if LOCAL.is_file():
        with LOCAL.open("rb") as fh:
            local = tomllib.load(fh)
        for name, cfg in local.get("sources", {}).items():
            state.setdefault("sources", {}).setdefault(name, {}).update(cfg)
    return state


def source_path(name: str, cfg: dict, override: str | None) -> Path:
    raw = override or os.environ.get(f"PS2LIB_SOURCE_{name.upper()}") or cfg.get("path", "")
    if not raw:
        die(f"no path for source '{name}': set it in sync_local.toml (copy "
            f"sync_local.example.toml), or pass --path, or set PS2LIB_SOURCE_{name.upper()}")
    p = Path(os.path.expanduser(raw))
    if not (p / ".git").exists():
        die(f"source '{name}': {p} is not a git checkout")
    return p


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        die(f"git {' '.join(args)} failed in {repo}: {proc.stderr.strip()[:300]}")
    return proc.stdout


def library_text_files() -> list[Path]:
    out = []
    for p in LIB.rglob("*"):
        if p.is_file() and not (set(p.relative_to(LIB).parts) & SKIP_DIRS):
            if p.stat().st_size < 2_000_000:
                out.append(p)
    return out


def origins(files: list[Path], aliases: dict[str, str]) -> dict[str, dict[str, list[tuple[Path, str]]]]:
    """source name -> origin path -> [(library file, recorded commit)]"""
    table: dict[str, dict[str, list[tuple[Path, str]]]] = {}
    for p in files:
        try:
            head = "\n".join(p.read_text(encoding="utf-8").splitlines()[:40])
        except (UnicodeDecodeError, OSError):
            continue
        if p.relative_to(LIB).parts[0] in ("tools", "runtime", "templates"):
            for line in head.splitlines():      # an Origin line the pattern cannot read at all
                if ORIGIN_RE.search(line):
                    continue
                # "Origin: new ..." / "Origin: none ..." are library-born files; prose that merely
                # mentions the word is skipped by requiring a path after it.
                if re.search(r"(?<![`\w])Origin:\s*(?!new\b|none\b|and\b)\S[^\n]*/", line):
                    UNRESOLVED.append((p, line.strip()[:120]))
        for repo_token, path, commit in ORIGIN_RE.findall(head):
            name = aliases.get(repo_token.strip("<>").lower())
            if not name:
                UNRESOLVED.append((p, f"{repo_token}/{path} @ {commit}"))
                continue
            table.setdefault(name, {}).setdefault(path.rstrip(".,;)"), []).append((p, commit))
    return table


def covers(repo: Path, recorded: str, last: str) -> bool:
    """True when the commit a copy records already contains `last` (the file's newest change)."""
    if not last:
        return True
    proc = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", last, recorded],
                          capture_output=True, text=True)
    return proc.returncode == 0


def changed_files(repo: Path, base: str, to: str) -> dict[str, tuple[int, int]]:
    """path -> (added, deleted) for base..to, renames followed to the new name."""
    out: dict[str, tuple[int, int]] = {}
    for line in git(repo, "diff", "--numstat", "-M", f"{base}..{to}").splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added, deleted, path = parts
        if "=>" in path:  # rename: "dir/{old => new}/file" or "old => new"
            path = re.sub(r"\{[^{}]* => ([^{}]*)\}", r"\1", path)
            path = path.split(" => ")[-1].replace("//", "/")
        out[path] = (int(added) if added.isdigit() else 0, int(deleted) if deleted.isdigit() else 0)
    return out


GENERIC_ALIASES = {"decomp": "decomp", "port": "port", "fork": "fork"}


class Citations:
    """Which library docs cite which source file, without mixing the source repositories.

    A doc cites its sources in its "## Sources" section. A citation counts for source S when
    the nearest repository word before it in the same bullet names S ("decomp `docs/X.md`",
    "Port repo: ..."), or when no repository is named and the file exists in S only. A bare
    file name that several sources have (CLAUDE.md, README.md, STARTUP.md ...) and that no
    repository word claims is ambiguous: it is counted, not matched.
    """

    def __init__(self, files: list[Path], sources: dict, trees: dict[str, set[str]]):
        self.trees = trees
        self.alias = dict(GENERIC_ALIASES)
        for name, cfg in sources.items():
            for alias in [name, *cfg.get("aliases", [])]:
                self.alias[alias.lower()] = name
        self.alias_re = re.compile(
            r"(?<![\w/.-])(" + "|".join(sorted(map(re.escape, self.alias), key=len, reverse=True))
            + r")(?![\w/-])", re.I)
        self.base_owners: dict[str, set[str]] = {}
        for name, tree in trees.items():
            for path in tree:
                self.base_owners.setdefault(path.rsplit("/", 1)[-1], set()).add(name)
        self.bullets: list[tuple[Path, str]] = []       # (doc, one Sources bullet)
        self.anywhere: dict[Path, str] = {}             # doc -> whole text (for "named in")
        for p in files:
            if p.name.startswith("sync_report") or p.name == "SYNC_LOG.md":
                continue
            try:
                text = p.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            self.anywhere[p] = text
            if p.suffix != ".md":
                continue
            m = re.search(r"^## Sources\b.*?$(.*?)(?=^## |\Z)", text, re.S | re.M)
            if not m:
                continue
            bullet: list[str] = []
            for line in m.group(1).splitlines():
                if line.startswith(("- ", "* ")) and bullet:
                    self.bullets.append((p, "\n".join(bullet)))
                    bullet = []
                bullet.append(line)
            if bullet:
                self.bullets.append((p, "\n".join(bullet)))
        self.ambiguous = 0

    def _owner_before(self, bullet: str, pos: int) -> str | None:
        owner = None
        for m in self.alias_re.finditer(bullet, 0, pos):
            owner = self.alias[m.group(1).lower()]
        return owner

    def citing(self, source: str, path: str) -> list[Path]:
        base = path.rsplit("/", 1)[-1]
        unique = self.base_owners.get(base, {source}) == {source}
        hits: list[Path] = []
        for doc, bullet in self.bullets:
            for needle, is_full in ((path, True), (base, False)):
                pos = bullet.find(needle)
                if pos < 0:
                    continue
                owner = self._owner_before(bullet, pos)
                if owner == source or (owner is None and (unique or
                        (is_full and sum(path in t for t in self.trees.values()) == 1))):
                    if doc not in hits:
                        hits.append(doc)
                elif owner is None:
                    self.ambiguous += 1
                break
        return hits

    def named_in(self, path: str) -> list[Path]:
        """Any library file that mentions the path, or its name when the name is distinctive."""
        base = path.rsplit("/", 1)[-1]
        distinctive = len(self.base_owners.get(base, ())) <= 1 and len(base) > 8
        return [doc for doc, text in self.anywhere.items()
                if path in text or (distinctive and base in text)]


def tracked(repo: Path, rev: str) -> set[str]:
    return set(git(repo, "ls-tree", "-r", "--name-only", rev).splitlines())


def inbox_lines(repo: Path, cfg: dict, to: str) -> list[str]:
    """Open entries of the project's lesson inbox at `to` (working tree when to is HEAD)."""
    rel = cfg.get("inbox")
    if not rel:
        return []
    text = ""
    live = repo / rel
    if to == "HEAD" and live.is_file():
        text = live.read_text(encoding="utf-8", errors="replace")  # includes uncommitted lines
    else:
        proc = subprocess.run(["git", "-C", str(repo), "show", f"{to}:{rel}"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        text = proc.stdout if proc.returncode == 0 else ""
    entries, in_open = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            in_open = line.strip().lower() == "## open"
        elif in_open and line.lstrip().startswith("- "):
            entries.append(line.strip())
    out = [f"### 5. Inbox (`{rel}`: lessons lanes queued for the library)", ""]
    out += entries or ["Empty."]
    if entries:
        out += ["", "After transferring, remove the absorbed lines from that file in a normal "
                    "project commit (the project's rules apply there)."]
    return out + [""]


def pending_copies(repo: Path, base: str, to: str, mine: dict) -> list[tuple[str, tuple[int, int], list]]:
    """Rows of section 1: (origin path, (+, -), [(library copy, recorded commit, done)])."""
    changed = changed_files(repo, base, to)
    rows = []
    for path in sorted(p for p in changed if p in mine):
        last = git(repo, "log", "-1", "--format=%H", f"{base}..{to}", "--", path).strip()
        rows.append((path, changed[path],
                     [(c, commit, covers(repo, commit, last)) for c, commit in mine[path]]))
    return rows


def report_one(name: str, cfg: dict, to: str | None, override: str | None,
               cites: "Citations", origin_table: dict) -> list[str]:
    repo = source_path(name, cfg, override)
    base = cfg.get("last_synced")
    if not base:
        die(f"source '{name}' has no last_synced in sync_state.toml")
    to = to or "HEAD"
    to_hash = git(repo, "rev-parse", "--short", to).strip()
    commits = git(repo, "log", "--reverse", "--date=short", "--pretty=%ad %h %s",
                  f"{base}..{to}").splitlines()
    changed = changed_files(repo, base, to)
    mine = origin_table.get(name, {})
    only = [prefix for prefix in cfg.get("only", [])]

    lines = [f"## {name}: {base}..{to_hash} ({len(commits)} commits, {len(changed)} files changed)", ""]
    if not commits:
        return lines + ["Nothing new.", "", *inbox_lines(repo, cfg, to)]

    refresh = pending_copies(repo, base, to, mine)
    lines += ["### 1. Copies to refresh (the origin file changed)", "",
              "`done` = the copy's Origin commit already contains the file's last change in this "
              "range, so re-running the report after a transfer shows what is left. `mark` "
              "refuses while a row is not done.", ""]
    if refresh:
        lines += ["| Origin file | +/- | Library copy (recorded commit) |", "|---|---|---|"]
        for path, (a, d), copies in refresh:
            cell = ", ".join(f"`{c.relative_to(LIB).as_posix()}` @ {commit}{' done' if ok else ''}"
                             for c, commit, ok in copies)
            lines.append(f"| `{path}` | +{a} / -{d} | {cell} |")
    else:
        lines.append("None.")
    lines.append("")

    lines += ["### 2. Docs to revisit (a library doc's Sources list cites a doc that changed)", ""]
    doc_rows, matched = [], set()
    before = cites.ambiguous
    for path, (a, d) in sorted(changed.items()):
        if not path.endswith(".md") or path in mine:
            continue
        citing = cites.citing(name, path)
        if citing:
            matched.add(path)
            names = ", ".join(f"`{c.relative_to(LIB).as_posix()}`" for c in citing[:8])
            more = f" (+{len(citing) - 8} more)" if len(citing) > 8 else ""
            doc_rows.append(f"| `{path}` | +{a} / -{d} | {names}{more} |")
    if doc_rows:
        lines += ["| Source doc | +/- | Library docs citing it |", "|---|---|---|", *doc_rows]
    else:
        lines.append("None.")
    if cites.ambiguous > before:
        lines += ["", f"({cites.ambiguous - before} mention(s) of a file name that several sources "
                      "have, with no repository named beside it, were not matched. Name the "
                      "repository in the Sources bullet to make them count.)"]
    lines.append("")

    lines += ["### 3. Changed, with no copy and no citing Sources list", "",
              "Most per-area and per-level files need nothing. \"named in\" lists library files "
              "that mention the file (for example a README row saying it was not copied): "
              "the earlier decision may need another look now that it changed.", ""]
    unmapped = []
    for path, (a, d) in sorted(changed.items()):
        if path in mine or path in matched:
            continue
        # A source with an `only` list is watched through that list alone (the fork keeps
        # its docs under agent/, which no INTERESTING prefix covers); the others through
        # the usual folders.
        if not path.startswith(tuple(only) if only else INTERESTING):
            continue
        seen = cites.named_in(path)
        note = ""
        if seen:
            shown = ", ".join(f"`{c.relative_to(LIB).as_posix()}`" for c in seen[:4])
            note = f"; named in {shown}" + (f" (+{len(seen) - 4} more)" if len(seen) > 4 else "")
        unmapped.append(f"- `{path}` (+{a} / -{d}){note}")
    lines += unmapped[:200] or ["None."]
    if len(unmapped) > 200:
        lines.append(f"- ... and {len(unmapped) - 200} more")
    lines.append("")

    lines += ["### 4. Commits (oldest first)", ""]
    lines += [f"- {c}" for c in commits]
    lines += ["", *inbox_lines(repo, cfg, to)]
    lines += ["", f"When the transfer is done: `python3 tools/sync_sources.py mark {name} {to_hash}`", ""]
    return lines


def cmd_status(state: dict, _args) -> int:
    for name, cfg in state.get("sources", {}).items():
        try:
            repo = source_path(name, cfg, None)
        except SystemExit as exc:
            where = f"; clone it from {cfg['url']}" if cfg.get("url") else ""
            print(f"{name:8s} unavailable ({exc}){where}")
            continue
        base = cfg.get("last_synced", "?")
        count = git(repo, "rev-list", "--count", f"{base}..HEAD").strip()
        head = git(repo, "rev-parse", "--short", "HEAD").strip()
        print(f"{name:8s} last synced {base}  HEAD {head}  {count} commits not absorbed  ({repo})")
        entries = [l for l in inbox_lines(repo, cfg, "HEAD") if l.startswith("- ")]
        if entries:
            print(f"{'':8s} {len(entries)} open inbox line(s) in {cfg['inbox']}")
    return 0


def cmd_report(state: dict, args) -> int:
    sources = state.get("sources", {})
    names = list(sources) if args.all else [args.source]
    if not args.all and args.source not in sources:
        die(f"unknown source '{args.source}' (known: {', '.join(sources)})")
    files = library_text_files()
    aliases = {}
    for name, cfg in sources.items():
        for alias in [name, *cfg.get("aliases", [])]:
            aliases[alias.lower()] = name
    table = origins(files, aliases)
    trees = {}
    for name, cfg in sources.items():
        try:
            trees[name] = tracked(source_path(name, cfg, None), "HEAD")
        except SystemExit:
            trees[name] = set()
    cites = Citations(files, sources, trees)
    lines = ["# Library sync report", "",
             "Work list for the skill `ps2-library-sync`. Section 1 is mechanical "
             "(port the change into the copy, keep its generalization, bump its Origin commit); "
             "sections 2-5 need reading.", ""]
    for name in names:
        lines += report_one(name, sources[name], None if args.all else args.to,
                            None if args.all else args.path, cites, table)
    if UNRESOLVED:
        lines += ["## Origin lines that name no known source (fix them: these copies are invisible above)", ""]
        lines += [f"- `{p.relative_to(LIB).as_posix()}`: `{what}`" for p, what in UNRESOLVED]
        lines.append("")
    text = "\n".join(lines) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out} ({len(lines)} lines)")
    else:
        sys.stdout.write(text)
    return 0


def cmd_mark(state: dict, args) -> int:
    sources = state.get("sources", {})
    if args.source not in sources:
        die(f"unknown source '{args.source}'")
    repo = source_path(args.source, sources[args.source], args.path)
    new = git(repo, "rev-parse", "--short", args.commit).strip()
    old = sources[args.source].get("last_synced", "")
    if old and not args.force:
        aliases = {}
        for name, cfg in sources.items():
            for alias in [name, *cfg.get("aliases", [])]:
                aliases[alias.lower()] = name
        mine = origins(library_text_files(), aliases).get(args.source, {})
        left = [(path, c) for path, _, copies in pending_copies(repo, old, args.commit, mine)
                for c, _, ok in copies if not ok]
        if left:
            print(f"{args.source}: {len(left)} copy/copies in section 1 are not done for "
                  f"{old}..{new}:")
            for path, c in left[:20]:
                print(f"    {path} -> {c.relative_to(LIB).as_posix()}")
            print("Port the change and bump the copy's Origin commit, or pass --force if the "
                  "change needs nothing in the library (say why in SYNC_LOG.md).")
            return 1
    text = STATE.read_text(encoding="utf-8")
    block = re.compile(rf"(\[sources\.{re.escape(args.source)}\][^\[]*?last_synced\s*=\s*\")[0-9a-f]*(\")", re.S)
    if not block.search(text):
        die(f"could not find last_synced for [sources.{args.source}] in {STATE.name}")
    STATE.write_text(block.sub(lambda m: f"{m.group(1)}{new}{m.group(2)}", text, count=1), encoding="utf-8")
    print(f"{args.source}: last_synced {old} -> {new}. Add a line to SYNC_LOG.md saying what was transferred.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    rep = sub.add_parser("report")
    rep.add_argument("--source")
    rep.add_argument("--all", action="store_true")
    rep.add_argument("--to", help="commit to sync up to (default HEAD)")
    rep.add_argument("--path", help="source repo location for this run")
    rep.add_argument("--out", help="write the report to this file")
    mark = sub.add_parser("mark")
    mark.add_argument("source")
    mark.add_argument("commit")
    mark.add_argument("--path")
    mark.add_argument("--force", action="store_true",
                      help="mark even though section 1 still lists copies that are not done")
    args = ap.parse_args()
    if args.cmd == "report" and not (args.all or args.source):
        ap.error("report needs --source NAME or --all")
    state = load_state()
    return {"status": cmd_status, "report": cmd_report, "mark": cmd_mark}[args.cmd](state, args)


if __name__ == "__main__":
    sys.exit(main())
