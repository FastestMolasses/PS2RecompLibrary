# tests: the library's own checks

Run from the library root. Nothing here needs a disc, a period compiler or an emulator,
and nothing is written inside the library.

```bash
python3 -m unittest discover -s tests -p "test_*.py"
```
```bash
python3 tests/scaffold_smoke.py
```

| File | Covers |
|---|---|
| `test_new_project.py` | `tools/new_project.py`: what it writes, placeholders filled, refusals, `--force`, `--library-access` merging existing settings, no personal path in a scaffolded file |
| `test_install_skills.py` | `tools/install_skills.py`: link or copy, refresh, remove, a foreign skill of the same name is kept |
| `test_sync_sources.py` | `tools/sync_sources.py` on throwaway git repositories: the five report sections, per-repository citation matching, the `mark` guard and `--force`, unreadable `Origin:` lines, a machine with nothing configured |
| `test_selfcheck.py` | every check of `tools/selfcheck.py` catches the violation it exists for (links, syntax, headers, READMEs, forbidden types, home paths on three systems, listings, index drift, dead paths) |
| `test_ps2project.py` | `tools/common/ps2project.py`: finding the config, blank values, `boot_elf` default, error messages that name the key, the emulator profile |
| `test_pin_target.py` | `tools/common/pin_target.py` on a synthetic ELF and a synthetic ISO9660 image built in the test |
| `test_doctor.py` | `tools/doctor.py`: runs on any machine, names blank keys and docs, cites only docs that exist |
| `test_build_index.py` | `tools/build_index.py`: counts, missing docs, `--fix` |
| `test_adopt_regenerated.py` | `tools/emulator/adopt_regenerated.py` on synthetic stored-entry states: `report` changes nothing, `apply` needs `--yes`, a proven pair replaces the old file under every name (SPU2 host-pointer bytes allowed), a pair differing in IOP memory is left |
| `test_iop_disc_image.py` | `tools/iop/iop_disc_image.py` on two synthetic IRX modules: every relocation kind at five bases, the HI16 carry case, linking by export slot, unresolved imports, overlap refusal, `static_differences`, the read-before-write footprint |
| `test_asset_setup.py` | `tools/assets/pipeline/setup_assets.py` on a synthetic ISO9660 image and a made-up two-repository recipe (preparation, the run, a refused ELF, a missing required file, `--from` after a failure, `--list`); `build_asset_recipe.py`'s composition rules, one file one writer, duplicate names |
| `test_openlog.py` | `tools/testing/openlog/openlog.py`: the log-to-list step everywhere, the macOS system-program refusal; on macOS with a C compiler a live interposed run of this Python (skipped elsewhere) |
| `scaffold_smoke.py` | scaffolds a decomp and a port project into a temp folder, runs every bundled unit test that needs no compiler, disc or emulator inside them, and installs, copies and removes the skills (`--list` prints the commands) |
| `_util.py` | helpers: import a tool by path, run one as a user would, git in a throwaway repository |

CI (`.github/workflows/ci.yml`) runs `tools/selfcheck.py`, the unit tests, the smoke and
`tools/sync_sources.py status` on Ubuntu, macOS and Windows with Python 3.11 and the
current stable. `PLATFORMS.md` records what that proves and what it cannot.

Adding a bundled test to the smoke: one line in `BUNDLED` in `scaffold_smoke.py`
(`"cc"` when it needs a host C compiler, `"posix"` when it cannot run on Windows, with
the reason in `PLATFORMS.md`).
