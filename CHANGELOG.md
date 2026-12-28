# Changelog

## [0.1.0] - 2026-12-27

Initial public release.

### Added

- **Upgrade-path equivalence harness** (`src/wheel_survivor/snapshot.py`,
  `runner.py`, `installers.py`): compares a fresh install of lock B against an
  incremental transition lock A → lock B on the same virtualenv path. Canonical
  snapshots include files (size/SHA-256/mode/text preview), symlinks, and
  directories; bytecode caches (`__pycache__`, `*.pyc`) are excluded; text
  previews normalize the venv path for display. Commands are sanitized in
  reports (`<runtime>`, `<venv>`, `<real-wheelhouse>`, `uv`).
- **Installer drivers**:
  - uv 0.11.32: `uv venv --seed --python 3.12` + `uv pip sync` for fresh and
    incremental runs (`--no-index --find-links --link-mode copy`);
  - pip 26.3.1 (seeded venv): `pip install --no-index --no-cache-dir
    --no-compile -r` with incremental sync defined as uninstall names removed
    from the lock, then install lock B;
  - isolated environment (`UV_CACHE_DIR`, `UV_EXCLUDE_NEWER=2026-12-27`,
    `PIP_CONFIG_FILE=/dev/null`, `PIP_DISABLE_PIP_VERSION_CHECK=1`,
    `PYTHONNOUSERSITE=1`, `PYTHONDONTWRITEBYTECODE=1`).
- **Deterministic synthetic wheels** (`wheels.py`): pure-Python builder for
  `py3-none-any` wheels with fixed zip timestamps, METADATA/WHEEL/entry
  points, validated RECORD CSV hashes, `.data/scripts` and `.data/purelib`
  mapping, raw extra RECORD rows (phantom entries), U+2028 paths, and
  destination-overlap collision analysis. Locks are ordered `name==version`
  files.
- **14 curated fixtures** (`fixtures.py`):
  - 5 synthetic controls: benign upgrade, package replacement, `.data/scripts`
    update, shared-file handoff, remove-all-shared-owners;
  - 6 synthetic failure fixtures: `ws-101` co-owned data upgrade, `ws-102`
    shared console script upgrade, `ws-103` shared data-script removal,
    `ws-104` minimal co-owned data removal, `ws-105` pip U+2028 RECORD split
    upgrade, `ws-106` pip phantom RECORD row upgrade;
  - 3 real-wheel fixtures with pinned URL/SHA-256: PyJWT 2.15.1 + legacy jwt
    1.4.0 removal (failure, 4 shared `jwt` files), PyJWT 1.7.1 → 2.15.1
    upgrade (clean), opencv-python 5.1.0.95 → opencv-python-headless 5.1.0.95
    + numpy 2.5.5 (clean). Real-wheel tiers `small` (PyJWT/jwt/crypto ~5 MB)
    and `opencv` (~145 MB).
- **4 failure kinds** (`kinds.py`) with prior-art status/references and exact
  representative-diff checks, all classifying as `known_report` public-issue
  reproductions:
  - `coowned-data-file-deleted` (uv + pip; pip #4625, uv #15357/#17645/#20907,
    PyJWT #938, wheelpaths);
  - `coowned-generated-script-deleted` (uv + pip; pip #4670/#5784/#9110,
    uv #15357);
  - `pip-record-line-separator-split` (pip only; pip #14482);
  - `pip-phantom-record-entry` (pip only; pip #13873/#14050).
- **Verification and criteria** (`analysis.py`): expected failure pairs,
  missing/unexpected/undeclared detection, representative path-suffix checks,
  runtime/installer pin checks, proposal status, and full report payloads.
- **Collision-bearing matrix** (`matrix.py`): 60 deterministic synthetic
  scenarios from 10 templates × 6 variants (120 transitions across uv + pip),
  each asserted collision-bearing; atomic per-transition checkpoint/resume
  (`--checkpoint`, `--fresh`, `--max-new`), compact per-transition rows, and
  kill-criterion evaluation. Snapshot result: 18 equivalent, 102 transition
  failures, 0 harness errors; kill criterion evaluated true and not triggered.
- **Reporting** (`reporting.py`): `corpus.json`, `results.json`,
  `failure-kinds.json`, `matrix.json`, `summary.csv`, generated `summary.md`.
- **CLI** (`cli.py`): `installers`, `list`, `show`, `run`, `matrix`,
  `materialize` (writes minimal wheels/locks/README reproducer for synthetic
  fixtures).
- **Tooling** (`experiments/`): `fetch_real_wheels.py` (verified pinned URL +
  SHA-256 download; small or `--all`), `run_suite.py` (curated + matrix +
  reports), `run_matrix.py`.
- **Checked-in evidence** (`reports/`):
  - 14 fixtures, 28 curated transitions: 16 equivalent, 12 transition
    failures, 12/12 expected failure pairs observed, 0 unexpected, 4/4 failure
    kinds verified, 0 harness errors, criteria success true;
  - matrix: 60 collision-bearing scenarios, 120 transitions, 18 equivalent,
    102 failures, 0 harness errors, kill criterion not triggered, matrix
    criteria success true;
  - `findings.md` narrative and prior-art/limitations review.
- **Retroactive gate** (`GATE.md`, `experiments/check_gate.py`,
  `reports/gate.json`): recomputes local measurable proposal criteria from raw
  curated transition rows, matrix rows, and fixture/kind definitions (never
  hardcoded outcomes or stored `criteria.success`); cross-checks checked-in
  summary/criteria/proposal/corpus/failure-kind aggregates; runs offline
  fixture materialization twice for determinism; records criteria, kill,
  flags, evidence SHA-256 hashes, and fail-closed behavior. Result:
  `gate_passed = true` — S1 4/4 verified failure kinds (≥3 threshold), S2 4/4
  minimal fixtures materialized deterministically (≤4 wheels), S3 28/28
  curated transitions / 7 clean controls equivalent / 12/12 expected failures
  / 0 harness errors, S4 120/120 collision-bearing matrix transitions (≥100) /
  102 failures; kill criterion K1 evaluated true, not triggered.
- **Tests**: 37 tests (33 offline + 4 live) covering wheel construction/RECORD,
  snapshot/diff normalization, fixture/kind/matrix manifests, fake-runner
  verification/criteria/report export, matrix checkpoint/resume/kill logic,
  CLI list/show/materialize, gate freshness/tamper/missing fail-closed checks,
  live uv/pip small-real suite via CLI, live matrix resume, installer probe,
  and optional live OpenCV variant switch.
- **CI**: `unit` job (ruff + gate freshness `check_gate.py --check` + 33
  offline tests) and `live` job (installs `uv==0.11.32`, fetches small pinned
  real wheels, runs live tests, and runs a small-real suite smoke without
  matrix).

### Notes

- No paid APIs, model weights, GPUs, or secrets are used.
- All four failure kinds reproduce public prior-art reports; no undocumented
  novelty or maintainer confirmation is claimed. No upstream issues or PRs
  were filed.
- OpenCV and numpy are not checked in; `fetch_real_wheels.py --all` downloads
  ~145 MB for the optional real OpenCV control. CI live fetches only the ~5 MB
  small real wheels and skips the OpenCV live test if absent.
