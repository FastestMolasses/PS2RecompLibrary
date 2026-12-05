# m2c_support: our glue for m2c

Use this when you want m2c's first-pass C to compile under the game's compiler with no
project headers. Method, measured yield and what to fix in m2c output:
[knowledge/compilers/m2c.md](../../../knowledge/compilers/m2c.md).

m2c itself is NOT here (third-party, GPL-3.0, `matt-kempster/m2c`). Clone it into the
project (untracked) at the commit in `PINNED_COMMIT.txt` (the one the Extermination
project used) and run it as a separate program.

| File | Purpose | Status | Inputs | Adapt |
|---|---|---|---|---|
| `PINNED_COMMIT.txt` | the m2c commit that produced every measurement quoted in this library | reference | | re-pin deliberately |
| `prelude_base.h` | our half of the prelude: EE type widths, the PERMUTER guard for 128-bit types, `NULL`, `memcpy` | generic | | add nothing game-specific |
| `make_prelude.py` | writes `prelude.h` = `prelude_base.h` + the macro block of YOUR checkout's `m2c_macros.h` | generic | m2c checkout path, `-o` | |

`prelude.h` is generated, local and ignored: it contains text from m2c, so it is not
kept in this library and should not be committed with matched sources.

The Extermination project's `tools/m2c/exterm_prelude.h` was `prelude_base.h` with
m2c's macro block pasted in by hand; it held no game-specific struct or extern, and
that is deliberate (see the header comment). `tools/m2c/m2c_macros.h` in that checkout
is m2c's own file. Whether the checkout's copy differs from upstream's is unverified.

## How these fit together

```
python3 tools/match/m2c_support/make_prelude.py tools/m2c        # once
python3 tools/match/baseline.py <funcs>      # m2c -> m2c_clean -> prelude + body -> compile -> objdiff
python3 tools/match/trim_prelude.py src/<func>.c                 # after a prelude-based match
```
