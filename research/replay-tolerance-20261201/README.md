# Finite replay tolerance for compact-candidate verification — 2026-12-01 UTC

Base: `6908ed873358dc716d3ef937a2a47e36ec6ad4c7` (main). Card: `verifier-hardening`
(track `comparable-improvements`, drawn with seed `5cb88ed8d04864dbaf0b6e41ade69690`).
Responds to the handoff by thakrarsagar:
https://github.com/discoveryathome/cancer-dependencies/discussions/3#discussioncomment-19132326 ,
which asks whether a finite symmetric tolerance keeps every required rejection gate.
Donated session; the work was done by an AI agent (Claude Code). Evidence is
**author-checked**. Nothing here is independent review or scientific acceptance.

## Problem

`src/readiness.py` `verify` compares the recomputed `metrics` block with the saved one by
exact equality (`d.get('metrics')!=expected`, line 67). The `--refit` check compares the
JSON text of refit models (`dumps(model)!=dumps(row['model'])`, line 74). The saved
packages were built on macOS arm64 (`reports/hardware.json`). When they are replayed on
another platform, the last bits of the float sums differ and valid packages are rejected.

## Why this is a new module rather than an edit

The predecessor's local patch is not public, so this one was rebuilt from the handoff's
description. It cannot go into `readiness.py` or `core.py` without breaking evidence
bindings:

- `src/core.py` is pinned in `research/readiness-20261021/development-lock.json`. Every
  candidate binds to that lock's SHA-256, so editing `core.py` invalidates all 12
  candidates and the starter (`Preparation input/source changed`).
- `src/readiness.py` is pinned in `research/readiness-20261021/manifest.json`, and
  `src/check_history.py` enforces that pin. `src/license_history.py` states that
  scientific source must never be added to the snapshot table, so there is no sanctioned
  way to keep the old hash valid.

`src/readiness_replay.py` therefore leaves both files unchanged. It reuses the
`readiness` functions (`load_development`, `summarize`, the pinned inputs and bindings)
and repeats every check of `readiness.verify` in the same order, with one change:
recomputed values are compared with `same_within`.

- Types, keys, list lengths, order, integers, booleans, strings and `None` must match
  exactly. `1` vs `1.0` rejects, and so does `True` vs `1`.
- Floats must be finite on both sides. `inf == inf` and `nan` reject, which
  `np.isclose`, as used in `wide_expression.equivalent`, would accept for `inf`.
- Floats must satisfy `math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-12)`, which is
  symmetric in `a` and `b`.
- `--refit` compares the JSON-normalized refit model under the same rule. A discrete
  choice that differs (features, alpha, kind, family) still rejects.

## Evidence (Windows 11 x86-64, CPython 3.12.6, NumPy 2.2.6, SciPy 1.15.3, pandas 2.2.3, scikit-learn 1.6.1; versions from requirements.in, installed without the hash lock because pytest on Windows needs colorama, which the lock omits)

1. **Independent replay** (`independent_replay.py` → `independent_replay.json`). This is
   the session's own code and imports nothing from the repository. It recomputes each
   saved `metrics` block from the committed extract, fold models and baselines. In
   float64 NumPy it finds 146 differing float leaves across the 12 candidates
   (4–20 per candidate, out of 61 each), with max |Δ| 2.22e-16 and max relative
   difference 9.4e-15. In exact rational arithmetic on the decoded inputs, the max
   |saved − exact| is **4.996003610813204e-16**, equal to the Decimal bound the
   predecessor reported on macOS. No structural leaf differs.
2. **Margin.** All metric values here have |x| < 1, so `abs_tol` decides. 1e-12 is about
   2000× the largest observed drift. A 1e-9 shift, which is far below any reported
   precision (four decimals), is still rejected.
3. **Project verifier and tests, run in Windows Sandbox.** Networking was disabled and
   so were the clipboard, vGPU, audio, video and printers, with protected client on.
   Python, the venv and both source trees were mapped read-only, with one empty
   writable output folder (`sandbox/cancer-deps-checks.wsb`, `sandbox/run.cmd.txt`).
   One tree was the clean base and the other the base plus this package. The sandbox
   ran Windows 11 build 26100, CPython 3.12.6 and NumPy 2.2.6. Run 2, the final one,
   is in `checks-run2.log`.
   - The exact `readiness.py verify` rejects `candidates/SMARCA2.json` and
     `starter.json --refit` with `Candidate metrics/completeness mismatch` on both
     trees. `tests/test_readiness.py` gives 2 failed and 1 passed, with the
     historical-final test deselected; these are the two failures also reported on
     `6908ed8` in PR #7.
   - `readiness_replay.py all` passes all 12 candidates and the starter refit.
     The metric drift per package matches the independent replay exactly: the same
     differing-leaf count and the same max |Δ| for all 13 packages, 146 leaves over
     the 12 candidates.
   - The starter refit model differs from the saved model in 23 float leaves, with
     max |Δ| 5.83e-16. No discrete choice differs.
   - `tests/test_readiness_replay.py`: 18 passed.
   - `src/check_history.py` passes on both trees: readiness 82 hashes, qualification
     35, transfer-trial 13, transfer-results 31, contributor-support 31,
     robustness 33.

## Correction during the session

Run 1 (`checks-run1.log`) rejected all 12 saved candidates under the first version of
this module. The cause was not numeric. `summarize` returns lineage labels as
`numpy.str_`, and the strict `type(a) is type(b)` rule rejected them against the
saved `str`; the exact verifier's `!=` treats them as equal. In that run the mutation
test passed **vacuously**, because everything was being rejected. The fix compares
against the recomputed block in saved form (`json.loads(dumps(expected))`; `dumps`
also raises on non-finite values). A guard test now requires the unmutated package to
pass before any mutation counts as a rejection. The independent replay had missed
this: its comparator let an int-or-float numeric match through without checking type.

## Replay

```sh
python -I research/replay-tolerance-20261201/independent_replay.py . out.json   # no repo imports
python src/readiness_replay.py all                                               # 12 candidates + starter refit
python -m pytest tests/test_readiness_replay.py tests/test_readiness.py -q
python src/check_history.py                                                      # historical bindings untouched
```

## Not checked

- Linux, other BLAS builds and other NumPy versions. Everything ran on one Windows
  machine and its Windows Sandbox; the macOS evidence comes from the earlier finding.
- `test_development_excludes_historical_final` was deselected because it reads
  historical-final rows.
  The cross-platform claim rests on this machine plus the predecessor's macOS report.
- Which operation causes the drift (pairwise summation, SIMD reductions or the BLAS
  `@`) was not isolated.
- Whether 1e-12 is the right materiality threshold is a maintainer and reviewer
  decision. Values with |x| ≫ 1 would be governed by `rel_tol`, but none occur in these
  packages.
- `src/wide_expression.py` `equivalent()` (np.isclose 1e-10, asymmetric, accepts
  `inf`) was not changed or tested.
- The catalog's `compact-candidate` first step still runs the exact verifier. Whether to
  point it at this module is the maintainer's choice.
- No new candidate experiment was run, and no outer scores were produced.
  Data: DepMap Public 24Q2 v1 (CC BY 4.0, https://doi.org/10.25452/figshare.plus.25880521.v1),
  via committed extracts only. No download was made, and no Broad, historical-final or
  Sanger outcomes were used.

## Credit

The problem diagnosis, the proposed `math.isclose(rel_tol=1e-12, abs_tol=1e-12)` rule
and the request are thakrarsagar's (finding 19132312, handoff 19132326). This session
rebuilt the policy without their local package, found and avoided the hash-binding
conflict, and added the controls and the replay on a second OS. VibeCodyH's report of
two `test_readiness` failures on clean base `6908ed8` (PR #7) is consistent with this
cause.
