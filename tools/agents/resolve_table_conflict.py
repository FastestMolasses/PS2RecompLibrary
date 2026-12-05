#!/usr/bin/env python3
"""Resolve a merge conflict in a Markdown table doc row by row.

Origin: <port>/tools/resolve_table_conflict.py @ aaa50ba1
Status: generic
Adapt:  nothing; pass the conflicted file. (The original defaulted to the
        project's finish-line doc; the path is now required.)

For registry docs where each lane edits only its own rows (a finish-line list,
a ledger): every conflicting row is taken from the side that changed it against
the merge base. Rows changed on both sides, hunks whose row ids differ, and
non-table conflict hunks are refused (resolve those by hand).

A row is a line that starts with "| <id> |", where <id> is one word (letters,
digits, underscore): give every row a stable first-column id.

    git merge --no-ff <lane>            # stops with a conflict in the table doc
    python3 tools/resolve_table_conflict.py docs/FINISH_LINE.md
    git add docs/FINISH_LINE.md && git commit

Run it from the repository root while the merge is in progress (it reads the
merge base's copy of the file from index stage 1).
"""
import re
import subprocess
import sys

ROW = re.compile(r'\| (\w+) \|')


def key(line):
    m = ROW.match(line)
    return m.group(1) if m else None


def main(path):
    base = subprocess.run(['git', 'show', f':1:{path}'], capture_output=True, text=True, check=True).stdout
    base_rows = {key(l): l for l in base.split('\n') if key(l)}
    lines = open(path).read().split('\n')
    out, i, taken = [], 0, []
    while i < len(lines):
        if not lines[i].startswith('<<<<<<< '):
            out.append(lines[i]); i += 1; continue
        j = lines.index('=======', i)
        k = next(n for n in range(j, len(lines)) if lines[n].startswith('>>>>>>> '))
        ours, theirs = lines[i + 1:j], lines[j + 1:k]
        if [key(x) for x in ours] != [key(x) for x in theirs] or None in [key(x) for x in ours]:
            sys.exit(f'{path}: hunk at line {i + 1} is not row-aligned; resolve by hand')
        for a, b in zip(ours, theirs):
            r = key(a); old = base_rows.get(r)
            if a != old and b != old and a != b:
                sys.exit(f'{path}: row {r} changed on both sides; resolve by hand')
            out.append(b if b != old else a)
            taken.append(f"{r}:{'theirs' if b != old else 'ours'}")
        i = k + 1
    open(path, 'w').write('\n'.join(out))
    print('resolved', ' '.join(taken))


if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] in ('-h', '--help'):
        sys.exit(__doc__)
    main(sys.argv[1])
