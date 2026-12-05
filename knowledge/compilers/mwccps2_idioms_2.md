# mwccps2 matching idioms — catalogue, part 2 (registers, floats, constants)

Use this when the instruction stream of a mwccps2 function already matches and what is
left is *which register* holds a value, the order of float operands, a float store that
is or is not read back, or the place where a constant is materialised. Index and
conventions: [mwccps2_idioms.md](mwccps2_idioms.md). The model behind these levers:
[mwccps2_scheduler_model.md](mwccps2_scheduler_model.md).

All entries are *compiler behaviour (mwcc 2.3.3 build 000906, `-O4,p`)* measured by
compile-and-objdiff unless the `Ver` note says `91` (2.3 build 991202). Snippets are
made-up. "Ext." = Extermination example with the objdiff score before -> after.

## R — integer register colouring

Read the target first: write down which value sits in which saved register *per loop /
per block*, and which register each loop really advances. A sweep over declaration
orders cannot find a match while the *set* of variables is wrong (R3, R8, R9).

| ID | Lever | Symptom (target vs ours) | Source shape | Evidence / notes |
|---|---|---|---|---|
| R1 | Parameters vs local copies | Saved registers of parameters reversed | Raw parameters live across a call are coloured top-down in declaration order (first parameter -> highest saved register); a parameter copied into a surviving local is coloured bottom-up with the locals. Locals get saved registers in declaration order and a parameter that stays live is coloured after them. To put a parameter in s0/s1: `int *m = (int *)param;` declared first (an identity *cast* is needed; a plain `m = param` is coalesced away) | 91 and 233. Ext.: four DMA-list functions matched this way |
| R2 | Bare parameters | Target mapping is already a0->highest .. aN->lowest with a body-local in s0 | Use the parameters directly; copying them to locals *inverts* two registers (the copies are propagated and re-rank the ranges) | 91. Counter-case to R1: use copies only when the target deviates from the top-down mapping |
| R3 | First-web rule | One loop has its counter and walking pointers in rotated saved registers while a sibling loop is right | A local with several separate live ranges is split per range. The first range in the function is coloured before the compiler's own loop temporaries and takes the lowest free saved register; every later range is coloured after them and takes the highest. Give the variable an earlier use, or split a variable whose first range should stay low. The variable that sits in a *different* register in each loop is the reused one; the one that keeps a low register is new | Ext.: an overlay effect function (asm-only -> 100) and a boot function 99.89 -> 100. Moving the loop body or condition changed nothing; only which variable had an earlier range did |
| R4 | Split or share loop locals | Saved-register "rotation" starts at the second loop or second switch case | Two loops written with one set of locals are coloured together. Give every later loop its own locals (`row2, i2, y2`), *then* order the declarations (before the split, declaration order moved one register at most). The reverse exists: the target shares one register between a staging pointer and two other pointers -> reuse ONE local | Ext.: 98.12 -> 100 (114 rows never classified before) |
| R5 | Separate or shared counter | Counter, bound and cursor of a second loop coloured differently | A second loop that reuses the first loop's `i` colours differently from one with a fresh `k` declared after the cursor. Decide from the target (R3) | Ext.: dispatcher lane |
| R6 | Pointer built in two statements | Address chain (load, add, add) should stay in an argument register and leave the low scratch registers to the statement in between | `p = G; p += off; flip = 1 - cnt; f(p + 0x40, x, flip);`. `f(G + off + 0x40, ...)`, `p = G + off;` and `p = G + off; p += 0x40;` are all folded into the call and coloured earlier | Ext.: 93.62 -> 100; an old note said "pointer locals tried" but only one-statement forms |
| R7 | Pointer assigned right before each use | Each address needs its own register in order, values reuse the low ones | `c0 = (u128 *)A; *c0 = *s0; c1 = (u128 *)B; *c1 = *s1;`. Initialised declarations, direct casts, one reused pointer and "all pointers first" colour differently | Ext.: two functions 99.6 -> 100 |
| R8 | A "compiler pointer" may be a variable | A stack-array address sits in a saved register, copied for one loop and stepped by another; ours builds the same instructions with the pointer in the highest saved register | Declare it: `float *pv;` before the counter that should take the higher register, set before the first loop, step it in the second (`D[9 + i] = *pv; pv++;`) | Ext.: matched at once. A saved-register swap between a counter and a strength-reduced pointer means the pointer is the programmer's |
| R9 | A temporary that should be a local | A sweep stalls with two variables swapped | The original keeps a call result that is passed on as an argument in a saved register: name it (`sx = to_int(v); f(1, sx, y);`). Reusing an old variable for it was worse | Ext.: 99.85 plateau -> 100 after adding the local |
| R10 | Interference by an early assignment | A parameter sits in a higher saved register than expected | Two values that never overlap share a register. Assign the other local earlier (`rec = pkt;` right after the allocation call, `rec += 0x40;` later) so it interferes with the parameter; the copy itself is still emitted late | Ext.: one VU0-class function |
| R11 | Reverse leaf temporaries | Two caller-saved registers swapped in a leaf | Reverse the declaration order of the two temporaries (`char *rest; char *p;`); cached reads declared in reverse order | Ext.: 97.61 -> 100, 99.43 -> 99.84 |
| R12 | Scope and position of a block local | Scratch register of an int local off by one | A block-local pointer declared at function scope ahead of the int local is coloured before it | Ext.: 26 rows |
| R13 | Mechanical declaration sweep | Register-only residual after the opcode stream matches | Compile every permutation of the locals (720 for six: about 4 minutes; 18 of 720 matched in one case), or hill-climb "move one declaration" (about 170..380 compiles per round in one container run). Split initialisers from declarations so the sweep also moves initialised locals. When a climb stalls a few rows short, fix the variable set (R3, R8, R9); do not add rounds. A last swap can need the full permutation of the 5..6 declarations involved | Ext.: 99.10 -> 99.85 in three rounds, then R9; 97.77 -> 99.85 in four rounds then 720 orders. "5040 orders tried" failed where the C walked a second pointer the original does not have |
| R14 | Type of a latch local | Saved-register order wrong with the right declaration order | A latch local typed `int`, not `unsigned char` | Ext.: one function |
| R15 | Dead / fake parameter pinning | A temporary must sit in a specific argument register | Park the value in a dead parameter variable (`self = RESERVE;`) or declare never-passed trailing parameters. Works when the variable's only definition is an address materialisation or a constant; **fails** for values assigned from memory loads (the assignment starts a new range that is coloured by the compiler's own pool order). A device: prefer an honest shape (real arity P1, real arrays B35) and comment it if kept | 91 |
| R16 | Compare result in a general register | Set-less-than result is in a named register in the target, in the assembler temporary in ours (or the reverse) | (a) the boolean is also stored: `c = v < N; p->flag = c; if (c) ...`; (b) assign the compare back into the compared variable after copying the value out: `r = t; t = t < 5; if (!t) r -= 5;` (the first definition of `t` must be a real op, not a copy); (c) the assignment in the loop condition, `while (cond = i < N)`; (d) strict respell B28 (`x > N` instead of `x >= N+1` puts the result in the assembler temporary); (e) permuter-found forms `while ((i < N) & 0xFFFFu)` and the reversed compare `if (K < v)` | 91 for a..c, 233 for d. A pure branch on an unstored compare with a plain fresh local still folds to the assembler temporary |
| R17 | Write-pointer local | Two argument registers swapped around a group of stores | `char **w = (char **)(q + 0x14);` used for the stores | Found by the permuter at score 10, objdiff 100: always objdiff permuter output |
| R18 | Compare with the switch value | A compare inside `case 2:` uses the switch value's register in the target | `self[6] != self[5]`, not `self[6] != 2`; also fixed the scratch registers of the whole dispatch chain | Ext.: overlay function |
| R19 | Chained assignment | A temporary is folded away / an address is constant-folded at every use | `*dst = t = *src;` keeps `t` a real variable (its own register). `G2 = m = G1;` keeps the address of G1 in a register for the following `m + 0x18` load; `m = G1; G2 = m;` lets the compiler fold every use to G1+off | Ext.: dispatcher lane and Fable wave 1 |
| R20 | One variable per use | Pointer dropped and addressed through `self`, or wrong argument register | A separate variable for the second attachment / state pointer (`c2`, `p2`) | Ext.: two overlay functions |
| R21 | Boolean assignment | 15-row scheduling cluster around a flag | `flag = (a == b);` not `flag = 1; if (a != b) flag = 0;` | Ext.: one dispatcher |
| R22 | Do not cache a volatile pointer for one store | Pointer in v1 instead of v0, loaded below an unrelated store | `G = 1; REG[8] = 4;` instead of `q = REG; G = 1; q[8] = 4;` | Ext.: one dispatcher |
| R23 | Index spelling | Address temporary and compared byte swapped | `(p + K)[j]` vs `p[K + j]` | Ext.: two functions |
| R24 | Bit test through a byte table | Three registers swapped | `T[i] & (1U << n)` (table first, unsigned shift); `(1 << n) & T[i]` swaps them | Ext.: 99.67 -> 99.95 and one match |

Limits recorded: scratch-register pool order for short temporaries (the compiler prefers
free argument registers) has no general lever; see the "temporary / argument-register
colouring" class in [walls_and_overturned_walls.md](walls_and_overturned_walls.md). A value
that sits two argument registers higher than ours in a function that calls a
float-to-integer runtime helper is the version wall: skip on sight
([mwccps2_versions.md](mwccps2_versions.md)).

## F — float registers, operand order, store and reload

### F1..F10 colouring and operand order

| ID | Lever | Symptom | Source shape | Evidence / notes |
|---|---|---|---|---|
| F1 | Constant in a float local vs literal | Operands of a float compare / add in the other order | A float *literal* is moved to the first operand; a constant held in a `float` local stays where written (second): `float zero = 0.0f; if (x == zero)`, `float one = 1.0f; x + one`. Swapping the literal in the source does nothing. An int-staged constant (B31) is evaluated in place and gives (value, constant) with the sum in the constant's register | 91 and 233 |
| F2 | Once-used constant stays a literal | A spurious saved float register and a bigger frame | Use the local form only when the value really needs a register across something; for a constant consumed once use the literal | 91 |
| F3 | Odd / even companion | A converted or loaded float is in the even register (f0/f2) but the target has the odd one (f1/f3) | Chain the producer into a binop as its first, longer-lived operand: `float a = (float)(unsigned char)g; a = a + a; return a / 256.0f;`. Only one float constant may be live at a time (two co-hoist into f0/f1 and push the accumulator back to even) | 91, controlled experiments |
| F4 | Operand position | Two loads feeding a subtract/add/multiply in swapped registers | The left operand of the emitted binop colours to the odd companion, the right to the even: put the value that must be in f1 on the left (`fabsf(p->x - q->x)`) | 91 |
| F5 | Colouring rule (scratch float registers) | Loaded or copied value in a lower/higher register than its neighbours | 1. Expression temporaries (a load used once, a literal) are coloured before every float variable. 2. Float variables are coloured in declaration order, each taking the lowest register free over its live range. 3. A local assigned from a plain load and used once is propagated away (a temporary again); a local assigned from a `volatile` read is not, and its load stays where the statement is. So: read the value `volatile` into a local and place the declaration where its register should fall | Ext.: measured on one function, then three one-compile matches. Limit: compiler temporaries do not follow declaration order (naming them as plain locals changes nothing: they are propagated) |
| F6 | Whole expression as variables | Right instructions, every float register off (25 rows) | Read each input `volatile` into its own local, accumulate in place (`v *= t; b += v;`), then derive the declaration order from the target's live ranges with rule F5 (a conversion temporary is coloured first). `value += product` puts the sum in the value's register; `out = a + p * t` puts it in the product's | Ext.: 25 register-only rows -> 100 at the first derived order; a wrong order was 10..20 rows off |
| F7 | Later declaration, higher register | Two float colourings swapped | Reorder the declarations; for floats copied from the scratchpad the last-declared local gets the highest register | Ext.: Fable wave 1, batch 40 |
| F8 | One copied word higher than a neighbour | In `*dst = *src` a temporary must take a higher register than a nearby variable | Route that word through a `volatile`-read local declared after the neighbour | Ext.: one match |
| F9 | Load order with right registers | Two operand loads in the "wrong" order | Read both into locals first, in the original's load order, then use them: `hy = v[1]; hx = v[0]; out[0] = 0.5f * hx; out[1] = 0.5f * hy;` | Ext.: one function |
| F10 | Stage the right operand | Load colouring of `a - p[0]` swapped | `dx = p[0]; dx = a - dx;` | Found by the permuter |

A value kept in a `volatile`-read local can be reused for a later plain read of the same
`base + n` address, even across a call (it grew two saved float registers in one case).
Spelling the volatile read `*(volatile float *)((int)base + n)` stops the reuse.

### F11..F13 the float store that is read back

About 40 functions of one game have a float move whose source and destination are the
same register right after a float store. It is the re-read of the stored location,
forwarded late (after register colouring).

| ID | Lever | Rule |
|---|---|---|
| F11 | Self-move | Emitted when (1) the location is read back by its own expression after the store (`x = x + y; t = k * x;`), not through the local that was stored; (2) the re-read is a statement of its own ahead of a call (inside the call's argument list it is forwarded early and the move is gone: `X = X + Y; t = pi * X / 180; f(a, t);`); (3) for a scratchpad word, the store *and* the other loads between it and the use are relocated externs. One literal-address access between the store and the re-read lets the store sink past the use and the move disappears. It also follows a compound assignment that re-reads the word (`D[0] = k; v[0] *= D[0]; v[1] *= D[0];`) and `G = 50.0f; G *= 50.0f;`. A local holding the stored value forwards it: no move. Ext.: 97.53 -> 99.65 from condition 3 alone |
| F12 | True reload | Where the original stores a word and loads it again from memory, spell the store and the load differently (store through the literal address, load through the extern, or the reverse): the compiler forwards only between accesses with the same spelling. `volatile` moves the loads instead. A 2-D distance block needed both kinds: `*(float *)0x70003A20 = dx; D_70003A28[0] = dz; t = D_70003A20[0] * D_70003A20[0] + D_70003A28[0] * D_70003A28[0]; d = sqrtf(t);` |
| F13 | One extern per word | One extern struct over several scratchpad words is not the same as one extern per word: with the struct, a read of another member between the store and the re-read forces a real reload. Use `extern float D_7000xxxx[];` per word when the original has the self-move |

### F14..F24 shapes

| ID | Lever | Symptom / use | Source shape | Notes |
|---|---|---|---|---|
| F14 | Float max with a likely branch and two stores | Branch-likely, a register copy, two stores | `r = (cur > lim) ? cur : lim; *dst = r;` on three block locals declared cur, lim, r. `(cur <= lim) ? lim : cur` and `!(cur <= lim) ? cur : lim` branch on the opposite sense (the negation is normalised); if/else with the copy inside loses the copy | One function |
| F15 | Ternary min spelling | True-likely branch with the move in its slot and a dead move after it | `x = (max > x) ? x : max;` with the stores written in each arm and compound `+=` updates; `a = (a < b) ? a : b` gives a false-likely branch; `if (a >= b) a = b` the plain other sense | Three functions; one "needs the original compiler" verdict was this spelling |
| F16 | Float test branch shape | Wrong branch polarity, an extra unconditional branch, or the return-0 set-up not in the slot | Write the body as the if-true arm with the positive condition and the early `return 0` as the fall-through: `if (x > K) { work(); return 1; } return 0;`. Duplicate `return 0` at each nesting level for a two-exit epilogue. For equality chains: `if (x != zero \|\| y != zero \|\| (flags & bit)) { body; return 1; } return 0;` | 91. `if (x <= K) return 0;` gives the other branch plus an extra jump |
| F17 | `>=` is the negated `<` | Boolean at a function's end lowered differently | `if (d >= 30.0f) return 0; return 1;` matches; `!(d < 30.0f)` does not. (Consequence for behaviour: a NaN takes the `>=` arm.) | Two functions; a "boolean lowering wall" was withdrawn |
| F18 | Divisor in a local | Order of constant set-up and divisor load | `float w = raw.w; x = 1.0f / w;` sets the constant up first; `1.0f / raw.w` loads first | One function |
| F19 | In-place chains | Wrong destination register of a product | `r = expr; r *= 142.0f;`, `z = z / 2.0f;`, `ys /= 16.0f;`, x and y in fresh locals while z is halved in place | Several functions |
| F20 | Sum into the constant's local | Constants set up in the "wrong" order with two products swapped | `float ax = -60.0f; ... ax += a; a = ax;` and the products in the original order. When several small choices interact, enumerate them (192 variants in one container run) | One function |
| F21 | Conversion in its own local | A converted value must stay in a saved float register across calls | Hoist `(float)n` into a local | 38.69 -> 95.22 |
| F22 | Multiply-accumulate | Target uses the multiply-to-accumulator / multiply-add pair | 2.3.3 emits it for `a * a + b * b`; earlier "no fused multiply" parks were colouring or loop-hoist residuals | Probe on one distance function |
| F23 | Float post-decrement against a zero local | Compare and decrement order | `if (t-- > zero)` style with `float zero` local | One function (spelling recorded, mechanism not isolated: **unverified**) |
| F24 | Runtime helpers | Values kept in registers across a conversion; or mwcc calls its own helper where the original calls a library routine | `(unsigned int)f` compiles to a call of the compiler's float-to-unsigned helper (link name `fptoui`); where the C calls that routine by address-name, try the cast. For double compares, plain `>=` makes mwcc call its own helpers: call the original's soft-float routines explicitly. The unsigned-16-to-float conversion appears as shift, mask, OR, convert, add | The first two arguments registers around these helper calls are a version wall (see versions doc) |

Open (no form found): a commutative operation whose operands are in the reverse of
evaluation order (`(b << 16) | (g << 8)` with the second shift computed first; `word +
15.0` with the constant set up first but as second operand). mwcc 2.3.3 emits operands in
evaluation order; about 430 compiles over two functions found nothing.

## K — constants and argument set-up order

Which form for which symptom (details in B24 / B31, part 1):

| Symptom in the target | Form |
|---|---|
| Zero in the 2nd float argument register before the 1st is set | `int zi = 0; float z = (float)zi;` passed as the later argument (B24) |
| A non-zero float argument set up before a neighbouring load / table address | `int k = 20; float v = (float)k;` in a float local (B31) |
| 1e-6 / 0.1 / 0.3 set up early | `1.0f / (float)e` with `int e = 1000000` / `10`; `3.0f / (float)t` |
| A (0.0, 0.0) pair with the second set first | `int n = 1; float z = 0.0f / (float)n; f(1, 0.0f, z);` |
| A (0.0, big) pair in swapped order | `int n = 1; ... 1000000.0f / (float)n` |
| Constant must be the *second* operand of an add / compare | constant in a float local (F1) or int-staged (K5) |

| ID | Lever | Symptom | Source shape | Notes |
|---|---|---|---|---|
| K1 | Constant argument as a statement | A constant argument is set up after another argument that should be in the call slot | `n = 0x20; f(p, 0, n);` (A12c) | 91 |
| K2 | Assignment read back | A constant is loaded after the expression it multiplies | `a = K * (g = expr, g);` loads K before `expr`, stores g, reloads g, multiplies; `g = expr; a = K * g;` loads K last (g an extern word) | Overlay function 92.05 -> 100 with K2 + B31 |
| K3 | Assignment in the argument list | Order of a field load and a volatile read among the arguments | `f(p, 0, m, (age = s->age), jit, 1.0f, eps, *(volatile float *)K);` loads the field first; a plain `s->age` argument loads the volatile word first; a statement before the call adds a move; the comma form `(age = s->age, age)` is worse | 99.96 -> 100, 18 compiles |
| K4 | Argument load order via locals | The second argument's load must come first | Put the first argument in a block local declared before the second: `float tgt = d->x; cur = e->y; f(tgt, cur);` | One function |
| K5 | Int-staged constant for operand order | `(constant, value)` where the target has `(value, constant)` in an add or an equality compare | `int k = 10; ... a4 + (float)k`; `vel == (float)k0` with `int k0 = 0` and `vel` a volatile-read local | Two matches |
| K6 | Compare constant reused by a store | The target reuses the dispatch compare's constant for a later store, or rematerialises it | The compiler treats a compare constant and a later store of the same constant as one value in every spelling tried (120 type/cast spellings, 6 control-flow forms). `p->done - 1 != 0` removes the sharing but changes the compare. Open residual | Recorded as a wall under 2.3.3 |
| K7 | Named zero / named constant | A zero or small constant must live in its own register | `float zero = 0.0f;` or an `int` local for the constant, declared where its register should fall | Batch 49 lever list |
| K8 | Stop constant folding | Two halves of a packet word computed instead of folded | An `unsigned` local for the count, `n + 1`, `(n << 16) \| tag` | One function |
| K9 | File-scope `static const float` | A bias constant is set up early | A file-scope `static const float` that folds emits no data but sets the constant up early. Constants that do **not** fold leave local `.rodata` that changes the link route: spell library constants as `#define` literals instead (see [../decomp/linker_and_layout.md](../decomp/linker_and_layout.md) for local-data pinning) | One match; two units mis-routed until their constants became macros |
| K10 | Constant order depends on the previous function | The same body alone scores about 80, after its real predecessor 100 | See T2 / T3 in part 3: compile after the real immediately preceding function | Four + two matches; a legitimacy caveat applies |

Related scheduling levers that involve constants: a random value computed between two
groups of stores schedules differently from one computed after them (C19); a staged
random belongs next to its use (C19); the last constant store before a call sinks into
the call slot (B16).

## Sources

- `docs/fanout/MATCHING_GUIDE.md` (lanes "Fable wave 1/2", "MATCH-A21", "MATCH-OVL2",
  "MATCH-3" .. "MATCH-9", queue batches 37..43) and its pre-truncation revision
  (`docs/fanout/MATCHING_IDIOMS.md` (the pre-truncation guide, restored in the source tree on 2026-12-05; until then only `git show 8cb142d0:docs/fanout/MATCHING_GUIDE.md`): "WALL-CLASS IDIOMS",
  "RESIDUAL-WALL IDIOMS", "FP-LOAD-COLORING IDIOM", rounds 4..8).
- `docs/PROGRESS.md` (wall datums of the idiom list: web-start, pool order,
  fake-parameter boundary, compare-into-fresh-register).
- `docs/FIRST_LEVEL_DECOMP.md` §4, §7, §9; `docs/LEVELS_DECOMP.md` §4;
  `docs/AREA16_OVERLAY.md`, `docs/AREA14_OVERLAY.md` matching notes.
- `docs/fanout/NEARMISS_CENSUS.md` (open residual classes).
