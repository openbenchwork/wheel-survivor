# wheel-survivor

[![CI](https://github.com/openbenchwork/wheel-survivor/actions/workflows/ci.yml/badge.svg)](https://github.com/openbenchwork/wheel-survivor/actions/workflows/ci.yml)

**Upgrade-path equivalence tests for Python wheel ownership across `uv` and `pip`.**

A valid dependency lock does not guarantee that an environment updated from
lock A to lock B matches a fresh install of lock B. Wheel uninstallers trust
each distribution's `RECORD`; when distributions share files, generated
scripts, or malformed/phantom `RECORD` rows, an incremental sync can delete
another package's file or leave stale state behind while leaving metadata
that looks valid.

Wheel Survivor compares, for each fixture and installer, two canonical
virtualenv snapshots at the exact same path:

1. **fresh** — create a seeded venv, install lock B.
2. **incremental** — create a seeded venv, install lock A, synchronize to
   lock B.

Files, file contents/modes, symlinks, and directories are compared byte-for-byte
(bytecode caches are intentionally ignored). Any difference is a reproducible
transition failure with a minimized fixture.

Everything is CPU-only and local: real `uv`, real `pip`, pinned real wheels
(PyJWT, legacy `jwt`, OpenCV variants), and deterministic synthetic wheels.
No model weights, GPUs, paid APIs, or secrets are involved.

## Snapshot — 2026-12-27

Pinned environment: Python 3.12.13, **uv 0.11.32**, **pip 26.3.1** (seeded
venvs created with `uv venv --seed --python 3.12 --exclude-newer 2026-12-27`),
Git absent by design. Real wheels pinned by URL + SHA-256 in
`src/wheel_survivor/real_wheels.py`:
PyJWT 2.15.1 / 1.7.1, legacy `jwt` 1.4.0, cryptography 51.0.1, cffi 2.1.1,
pycparser 3.12, opencv-python / opencv-python-headless 5.1.0.95, numpy 2.5.5.

### Curated suite: 14 fixtures × 2 installers = 28 transitions

| Metric | Result |
|---|---:|
| Curated fixtures | **14** (11 synthetic, 3 real-wheel) |
| Clean/control fixtures | **7** (5 synthetic + PyJWT upgrade + OpenCV variant switch) |
| Declared failure fixtures | **7** |
| Transition runs (`uv`, `pip`) | **28** |
| Equivalent transitions | **16** |
| Transition failures | **12** |
| Expected failure pairs observed | **12 / 12** |
| Missing expected / unexpected failures | **0 / 0** |
| Declared failure kinds verified | **4 / 4** |
| Harness errors | **0** |
| Curated criteria success | **true** |
| Proposal status | **met** (4 distinct failure kinds; minimized synthetic fixtures) |

`pip`'s incremental transition convention in this harness is: uninstall
packages present in lock A but absent from lock B, then `pip install -r
lockB.txt` with `--no-index --find-links <wheelhouse> --no-cache-dir
--no-compile`. `uv` uses `uv pip sync lockB.txt` after `uv pip sync lockA.txt`.
Both fresh and incremental snapshots use the same venv path so generated
shebangs and installer-written paths are directly comparable.

### Four distinct failure kinds (all pre-existing public reports)

No undocumented novelty is claimed. Each kind has a minimized synthetic
fixture and prior-art references in
[`reports/failure-kinds.json`](reports/failure-kinds.json).

| Kind | Affected installers | Synthetic reproducer | Observed diff | Real-world fixture |
|---|---|---|---|---|
| `coowned-data-file-deleted` | uv, pip | `ws-104-coowned-data-removal` (also upgrade variant `ws-101`) | fresh has `site-packages/shared/file.txt`; incremental lost it | `real-201-pyjwt-legacy-jwt-remove`: PyJWT 2.15.1 keeps 4 `jwt` files lost when legacy `jwt` 1.4.0 is removed (`jwt/__init__.py`, `exceptions.py`, `py.typed`, `utils.py`) |
| `coowned-generated-script-deleted` | uv, pip | `ws-102-shared-console-script-upgrade` (`bin/tool`); `ws-103-shared-data-script-removal` (`bin/shared-tool`) | fresh has the launcher; incremental lost it | — |
| `pip-record-line-separator-split` | pip only (uv equivalent) | `ws-105-pip-record-u2028-upgrade` | pip deletes victim `site-packages/b.txt` and leaves `site-packages/pkg/a<U+2028>b.txt`; fresh has `b.txt` only | — |
| `pip-phantom-record-entry` | pip only (uv equivalent) | `ws-106-pip-phantom-record-upgrade` | pip deletes victim `site-packages/victim_file.txt`; fresh has it | — |

Prior art: pip [#4625](https://github.com/pypa/pip/issues/4625) (file clashes,
PyJWT/jwt example), pip [#4670](https://github.com/pypa/pip/issues/4670)
(scripts removed on uninstall), pip [#5784](https://github.com/pypa/pip/issues/5784)
/ [#9110](https://github.com/pypa/pip/issues/9110) (entry-point lifecycle),
pip [#14482](https://github.com/pypa/pip/issues/14482) (RECORD split on
U+2028, open 2026-12-04), pip [#13873](https://github.com/pypa/pip/issues/13873)
/ [#14050](https://github.com/pypa/pip/issues/14050) (phantom RECORD entries),
uv [#15357](https://github.com/astral-sh/uv/issues/15357) (conflicting
modules/files warning), uv [#17645](https://github.com/astral-sh/uv/issues/17645)
(shared files lost on sync), uv [#20907](https://github.com/astral-sh/uv/issues/20907)
(closed duplicate), PyJWT [#938](https://github.com/jpadilla/pyjwt/issues/938)
(jwt namespace conflict). Also see [wheelpaths](https://pypi.org/project/wheelpaths/)
and [uv-packsize](https://pypi.org/project/uv-packsize/) as related inventory tools.

### Clean controls

- `ws-001-benign-upgrade`: single package upgrade (files + changed console script).
- `ws-002-benign-replace-package`: remove oldpkg, install newpkg.
- `ws-003-benign-data-script-update`: `.data/scripts` content update.
- `ws-004-benign-handoff-shared-file`: remove old shared-path owner while upgrading another package to supply that path.
- `ws-005-benign-remove-all-shared-owners`: upgrade removes every owner of a shared file.
- `real-202-pyjwt-upgrade`: real PyJWT 1.7.1 → 2.15.1.
- `real-203-opencv-variant-switch`: real opencv-python 5.1.0.95 → opencv-python-headless 5.1.0.95 (numpy 2.5.5 unchanged) — file-for-file identical for both installers.

### Collision-bearing transition matrix (kill criterion)

`experiments/run_suite.py` also runs a deterministic, resumable matrix of **60
synthetic collision-bearing scenarios × 2 installers = 120 transitions**,
built from 10 templates × 6 variants (shared data files, console scripts,
`.data/scripts`, multiple shared files, removal/upgrade/handoff patterns).

| Matrix metric | Result |
|---|---:|
| Collision-bearing scenarios | 60 |
| Completed transitions (`uv`, `pip`) | **120 / 120** |
| Collision-bearing transitions | 120 |
| Equivalent transitions | **18** |
| Transition failures | **102** |
| Harness errors | **0** |
| `uv` equivalent / failures | 12 / 48 |
| `pip` equivalent / failures | 6 / 54 |
| Kill criterion evaluated (≥100 collision-bearing transitions) | **true** |
| Kill criterion triggered (installers preserved equivalence across all) | **false** |

All templates except `remove-all-data-owners` (12/12 equivalent) and `uv` in
`replace-shared-owners-with-new-package` (6 equivalent, pip 6 failures) produce
transition failures on both installers. The proposal's kill condition
("current installers preserve equivalence across 100 collision-bearing
transitions") was **not triggered**: equivalence was not preserved. Matrix
criteria success is **true** (≥100 collision-bearing transitions completed,
zero harness errors, failures found).

## Quick start

Requires Python 3.11+, [`uv`](https://docs.astral.sh/uv/) (the harness runs
the pinned `uv` command), and network access for seeding venvs (pip) and for
optional real-wheel download. The project's pinned tool version is available
through the `installers` extra.

```bash
uv sync --extra dev --extra installers

# 1. Optional real wheels: small (PyJWT/jwt/crypto ~5 MB) or all (+OpenCV/numpy ~145 MB)
uv run python experiments/fetch_real_wheels.py          # small
uv run python experiments/fetch_real_wheels.py --all    # add OpenCV/numpy

# 2. Lint, gate freshness, and tests
uv run ruff check .
uv run python experiments/check_gate.py --check   # recompute gate from checked-in evidence
uv run pytest -q -m "not live"     # 33 offline tests (no installer execution)
uv run pytest -q -m live           # 4 live tests (uv + pip; OpenCV test skips if wheels absent)

# 3. Regenerate checked-in reports + 120-transition matrix (~2 minutes), then gate
uv run python experiments/run_suite.py --output-dir reports --real all --fresh-matrix
uv run python experiments/check_gate.py             # rewrites reports/gate.json

# Without real wheels / matrix:
uv run python experiments/run_suite.py --output-dir reports --real none --skip-matrix
```

`--real` modes: `auto` (include any real fixture whose wheel files exist;
skipped fixtures are listed), `none` (synthetic only), `small` (small real
fixtures; missing wheels become harness errors), `all` (all real fixtures).

### CLI

```bash
wheel-survivor installers [--json]
wheel-survivor list [--tag failure|control|real-wheel|...] [--json]
wheel-survivor show ws-105-pip-record-u2028-upgrade [--json]

wheel-survivor run --output-dir reports --real all [--quiet]
wheel-survivor matrix --scenarios 60 [--fresh] [--max-new 20] \
  --checkpoint .runtime/matrix-checkpoint.json --json-out reports/matrix.json
wheel-survivor materialize ws-104-coowned-data-removal --output-dir /tmp/ws-repro
```

`materialize` writes minimal deterministic wheels, `lockA.txt`, `lockB.txt`,
and `README.md` with direct `uv`/`pip` reproduction commands for an upstream
maintainer. `matrix` is checkpoint-resumable after every transition.

### Python API

```python
from wheel_survivor.analysis import run_curated
from wheel_survivor.reporting import export_reports
from wheel_survivor.matrix import run_matrix

suite = run_curated(real_mode="none")   # or "small"/"all"
assert suite["results"]["criteria"]["success"] is True
matrix = run_matrix(scenarios=60)
export_reports(suite, "reports", matrix=matrix)
```

## How a transition is judged

1. **Build fixture assets** from deterministic `WheelSpec`s (pure-Python tiny
   wheels with RECORD/hash correctness) or pinned real wheelhouse files
   (SHA-256 verified).
2. **Fresh B**: `uv venv --seed --python 3.12 <venv>` → installer installs
   lock B → snapshot.
3. **Incremental A→B at the same venv path**: fresh seeded venv → install
   lock A → transition to lock B → snapshot.
4. **Canonical snapshot**: every file path, mode, size, SHA-256 and text
   preview; symlink targets; directories. `__pycache__`/`*.pyc` bytecode
   caches are excluded. Text previews normalize the venv path (`<VENV>`) only
   for display; raw bytes are still compared.
5. **Diff**: paths only fresh, only incremental, changed content/mode, symlink
   or directory differences. `equivalent` iff counts are all zero;
   `transition_failure` otherwise; setup/command failures are `harness_error`
   (never counted as findings) and fail criteria.

Detailed protocol, snapshot normalization, installer conventions, matrix
checkpoint schema, and limitations: [`docs/methodology.md`](docs/methodology.md).

## Proposal status and honesty

The proposal's success criteria were **three distinct reproducible transition
failures with minimized upstream-ready fixtures**.

| Proposal item | Status | Detail |
|---|---|---|
| Three distinct reproducible transition failures | **met** | 4 failure kinds verified: co-owned data file deletion, co-owned generated script deletion, pip U+2028 RECORD split, pip phantom RECORD entry. 12 expected failure pairs reproduced (synthetic + real PyJWT); 0 unexpected; 0 harness errors |
| Minimized upstream-ready fixtures | **met for synthetic reproducers** | `ws-104`, `ws-102`, `ws-105`, `ws-106` are tiny synthetic wheels; `wheel-survivor materialize <id>` writes wheels/locks/README with exact uv/pip commands. Real PyJWT fixture is also pinned by URL/hash (small wheels need fetch) |
| Kill: installers preserve equivalence across 100 collision-bearing transitions | **not triggered (failures found)** | 120 collision-bearing transitions completed (60 synthetic scenarios × uv/pip): 18 equivalent, **102 transition failures**, 0 harness errors |
| Undocumented/novel bug claim | **not claimed** | All four failure kinds reproduce public reports (pip #4625/#4670/#14482/#13873, uv #15357/#17645, PyJWT #938). This is a transition-equivalence corpus and evidence harness, not a claim of new bugs |

No upstream issues or PRs were filed; artifacts are for human review.

## Gate (retroactive)

[`GATE.md`](GATE.md) fixes the retro-gate criteria under the workspace gate
protocol ("Note on earlier batches"), derived from the original proposal's
local measurable requirements; no external maintenance/adoption clauses are
used. [`experiments/check_gate.py`](experiments/check_gate.py) recomputes every
observation from the raw rows in `reports/results.json` / `reports/matrix.json`
and the fixture/kind definitions, cross-checks checked-in aggregates, runs
offline fixture materialization twice for determinism, and writes
[`reports/gate.json`](reports/gate.json) with criteria, kills, flags, evidence
SHA-256 hashes, and fail-closed handling. Missing, malformed, stale, or
tampered evidence fails the gate.

| Gate item | Threshold | Observed | Passed |
|---|---|---|---|
| `S1_distinct_failure_kinds` | ≥3 distinct verified kinds; all 4 declared kinds verified | 4/4 verified with representative diff suffix checks | true |
| `S2_minimized_materializable_fixtures` | all verified kinds minimized (≤4 synthetic wheels), 2 byte-identical offline materializations | 4/4 kinds materialized deterministically | true |
| `S3_curated_suite_integrity` | 14 fixtures (11 synthetic + 3 real) × uv 0.11.32 + pip 26.3.1 = 28 transitions; 7 clean controls equivalent; 12/12 expected failures; 0 missing/unexpected/harness errors/non-zero commands; consistent aggregates | 28/28 transitions, 16 equivalent, 12 failures, 0 errors, all consistent | true |
| `S4_collision_matrix_health` | complete 60-scenario × 2-installer = 120-transition matrix; ≥100 collision-bearing; all scenarios collision-bearing; 0 harness errors; ≥1 failure | 120/120 completed, 120 collision-bearing, 18 equivalent, 102 failures, 0 errors | true |
| `K1_preserve_equivalence_100_collision_transitions` | kill iff ≥100 collision-bearing transitions completed and all equivalent with 0 harness errors | 120 completed, 102 failures → evaluated, **not triggered** | false (triggered) |

Gate result: **passed** (`gate_passed = true`, `all_success_passed = true`,
`kill_triggered = false`). Run `uv run python experiments/check_gate.py --check`
to verify `reports/gate.json` freshness; CI runs the same check.

## Prior art

- [wheelpaths](https://pypi.org/project/wheelpaths/) predicts conflicting
  installation destinations, including identical shared files; this project
  tests what happens across actual lock transitions with real installers.
- [uv-packsize](https://pypi.org/project/uv-packsize/) inventories installed
  files and detects missing ones; our harness compares fresh vs incremental
  environments including generated scripts and stale files.
- [pip #4625](https://github.com/pypa/pip/issues/4625) (open since 2017)
  documents silent overwrite of conflicting files (its example uses `PyJWT`
  and `jwt`); our `real-201` reproduces the shared `jwt` file loss when one
  distribution is removed.
- [pip #4670](https://github.com/pypa/pip/issues/4670) (open) documents
  uninstall removing same-named scripts; #5784/#9110 cover entry-point
  lifecycle behavior; our console-script and `.data/scripts` fixtures isolate
  shared generated script loss.
- [pip #14482](https://github.com/pypa/pip/issues/14482) (open, 2026-12-04)
  documents `RECORD` splitting on U+2028; `ws-105` reproduces it as an upgrade
  transition with a stale leftover file plus victim deletion.
- [pip #13873](https://github.com/pypa/pip/issues/13873) (open, 2026-03-27;
  duplicate #14050) documents phantom `RECORD` entries deleting files on
  uninstall; `ws-106` reproduces it inside a venv.
- [uv #15357](https://github.com/astral-sh/uv/issues/15357) (open) tracks
  conflicting installed paths/modules; [uv #17645](https://github.com/astral-sh/uv/issues/17645)
  (open) shows shared files removed by `uv sync` when switching conflicting
  packages; [uv #20907](https://github.com/astral-sh/uv/issues/20907)
  (closed duplicate) reports file collisions surviving uninstall.
- [PyJWT #938](https://github.com/jpadilla/pyjwt/issues/938) documents the
  `jwt` namespace conflict between PyJWT and other packages.

## Scope and limitations

- **Only two installers on Linux/Python 3.12.13**: uv 0.11.32 (`uv pip sync`)
  and pip 26.3.1 (defined uninstall-removed + `pip install -r` sync rule).
  Results do not establish behavior of other versions, platforms, Python
  minor versions, or installers. Newer releases may fix some failures.
- **Synthetic wheels are deliberately pathological.** Overlapping paths,
  same-named console scripts, U+2028 paths and phantom RECORD rows are valid
  wheels under the format but unusual/packaging bugs in real projects. The
  matrix is a deterministic stress suite, not a frequency estimate over real
  PyPI traffic.
- **Snapshot exclusions**: bytecode caches (`__pycache__`, `*.pyc`) are
  ignored; otherwise files, modes, symlinks and directories are compared. The
  venv path is reused between fresh and incremental runs so shebangs match;
  snapshots are not compared across different directories or Python patch
  versions.
- **Venv creation**: both installers get seeded venvs created by
  `uv venv --seed --python 3.12`; pip's seed package version depends on the
  pinned snapshot date (`UV_EXCLUDE_NEWER=2026-12-27`). pip's fresh vs
  incremental runs both retain seed packages; uv sync removes seed pip when
  not in the lock. This asymmetry is consistent within each installer's flow
  and documented below.
- **Real wheels require network fetch**: small real fixtures (~5 MB) and
  OpenCV/numpy (~145 MB) are not checked in, only URLs and SHA-256 hashes.
  Live CI fetches small wheels; OpenCV test skips if large wheels are absent.
- **No upstream filing / no undocumented claim**: all four failure kinds
  reproduce public prior-art reports. Findings are for human review.
- **pip U+2028 and phantom RECORD fixtures** use synthetic malformed wheel
  metadata (not attacks against real users); the phantom fixture only targets
  a path inside the virtualenv.

## Reports and repository layout

```text
src/wheel_survivor/
  wheels.py        deterministic synthetic wheel builder, locks, RECORD helpers
  snapshot.py      canonical venv snapshot + fresh/incremental diff
  real_wheels.py   pinned real-wheel URL/SHA-256 manifest
  fixtures.py      14 curated fixtures (synthetic + real PyJWT/OpenCV)
  kinds.py         4 failure kinds, prior-art status/references/checks
  installers.py    uv pip sync and pip install/uninstall drivers
  runner.py        SuiteRunner, asset preparation, isolated transition eval
  analysis.py      kind verification, criteria, proposal status, run_curated
  matrix.py        deterministic 60-scenario collision matrix + checkpoint
  reporting.py     JSON/CSV/Markdown export
  cli.py           installers|list|show|run|matrix|materialize
experiments/
  fetch_real_wheels.py   download pinned real wheels (small or --all)
  run_suite.py            curated suite + optional matrix + reports
  run_matrix.py           standalone resumable matrix runner
  check_gate.py           recompute retro-gate → reports/gate.json; --check freshness
reports/
  corpus.json           14 fixture manifests, wheel contents/hashes, locks
  results.json          per-transition statuses, diffs, commands, criteria
  failure-kinds.json    4 kinds with prior-art refs, verification, checks
  matrix.json           120 transitions, summary, kill-criterion evaluation
  gate.json             recomputed gate criteria/kills/flags/evidence hashes
  summary.csv           one row per fixture × installer transition
  summary.md            generated criteria/tables/diffs/matrix/notes
  findings.md           narrative findings, prior art, minimized reproducers, limits
GATE.md                retro-gate criteria, thresholds, fail-closed rules
docs/methodology.md     protocol, synchronization conventions, checkpoint, limits
tests/                  33 offline + 4 live tests
```

## License

Apache-2.0. See [LICENSE](LICENSE).
