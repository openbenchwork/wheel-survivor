# AGENTS.md — wheel-survivor

## Project

Upgrade-path equivalence tests for Python wheel ownership. Compares a fresh
lock B installation against an incremental lock A → lock B transition on real
`uv` and `pip` virtualenvs at the same path; snapshots files, modes, symlinks
and directories; runs curated synthetic + pinned real-wheel fixtures and a
resumable collision-bearing matrix.

Public repo: `openbenchwork/wheel-survivor` (Apache-2.0).

## Rules

- Work only in this repo; do not touch sibling projects or workspace-level
  docs. No paid APIs, real models, model weights, GPUs, or secrets. Runtime
  artifacts and downloaded real wheels live under ignored `.runtime/`.
- Keep the oracle real: fresh B and incremental A → B must run actual `uv 0.11.32`
  and pip 26.3.1 in real seeded virtualenvs created with `uv venv --seed
  --python 3.12`. Do not replace installer execution with expected-outcome
  mocks outside fake unit tests.
- Keep the **same venv path** for fresh and incremental snapshots (remove and
  recreate between phases), so shebangs and generated scripts remain directly
  comparable. Exclude `__pycache__`/`*.pyc` only; compare all other files,
  modes, symlinks and directories byte-for-byte. Text previews may replace the
  venv root with `<VENV>` for display only; raw hashes stay authoritative.
- Sanitize reports: replace runtime/real-wheelhouse/venv paths and absolute
  `uv` binary paths in command records; never leak `/home/...` or secrets into
  checked-in reports.
- Installer conventions are pinned in code/docs:
  - uv: `uv pip sync` with `--no-index --find-links --link-mode copy`;
  - pip: uninstall lock-A names absent from lock-B, then `pip install -r
    lockB.txt` with `--no-index --no-cache-dir --no-compile`; seed pip stays
    in both pip snapshots.
  - `UV_EXCLUDE_NEWER=2026-12-27T00:00:00Z` anchors seeded pip (26.3.1); do
    not silently change pinned versions or environment flags without
    regenerating reports and retesting.
- Harness errors (command failures, missing wheels, hash mismatch, missing
  installer) are never findings; they fail criteria. Command success with
  snapshot differences is `transition_failure`; identical snapshots are
  `equivalent`.
- Keep failure kinds honest. All four declared kinds are **known_report**
  reproductions of public issues; do not claim undocumented novelty or
  maintainer confirmation. Prior-art statuses/refs live in `kinds.py` and
  `reports/failure-kinds.json`. No automatic upstream issue/PR filing.
- Curated fixture expectations: 14 fixtures (11 synthetic + 3 real), 7 clean
  fixtures, 7 failure fixtures, 12 expected failure pairs. Representative
  suffix checks for the four kinds (ws-104/uv data, ws-102/uv script, ws-105/pip
  U+2028, ws-106/pip phantom) must stay green. Do not weaken criteria in
  `analysis.py` or hide unexpected/missing failures.
- Real wheels are pinned by URL + SHA-256 in `real_wheels.py`. Small tier is
  ~5 MB (PyJWT/jwt/crypto); OpenCV/numpy tier is ~145 MB and optional in CI.
  `fetch_real_wheels.py` verifies hashes; the runner re-verifies cached files.
  Never commit `.whl` files or `.runtime/`.
- Matrix generator must remain deterministic, unique per scenario, and assert
  every scenario is collision-bearing. Checkpoint writes are atomic after each
  transition; resume validates scenarios/installers and skips processed rows.
  Kill criterion: evaluated at ≥100 collision-bearing completed transitions;
  triggered only if zero transition failures and zero harness errors.
- Regenerate checked-in reports with `experiments/run_suite.py`; do not
  hand-edit generated JSON/CSV/summary tables. Narrative `reports/findings.md`
  must stay consistent with generated numbers.
- Retro-gate criteria/thresholds are fixed in `GATE.md`. `experiments/check_gate.py`
  recomputes observations from raw rows/fixture definitions (never from stored
  `criteria.success`), writes `reports/gate.json` with criteria/kills/flags/evidence
  SHA-256 hashes, and fails closed on missing/malformed/tampered/stale evidence.
  After any evidence or hashed-source change, rerun `check_gate.py` and ensure
  `check_gate.py --check` stays green; CI runs gate freshness plus tests. Do not
  hand-edit `reports/gate.json` or weaken `GATE.md` thresholds.

## Pinned snapshot (2026-12-27)

- Python 3.12.13, uv 0.11.32, pip 26.3.1 (seeded with `UV_EXCLUDE_NEWER`),
  pytest 9.2.0, ruff 0.17.8.
- Curated: 14 fixtures (11 synthetic + 3 real), 28 transitions, 16 equivalent,
  12 transition failures, 12/12 expected pairs, 4/4 kinds verified, 0 harness
  errors, criteria success true, proposal success true.
- Matrix: 60 scenarios (10 templates × 6 variants), 120 transitions, 18
  equivalent, 102 failures, 0 harness errors; kill criterion evaluated true,
  triggered false; matrix criteria success true.
- Gate (`reports/gate.json`): passed; S1 4/4 verified kinds (≥3), S2 4/4
  minimal fixtures materialized deterministically, S3 28/28 transitions / 7
  clean / 12 expected / 0 errors, S4 120/120 collision-bearing matrix
  transitions (≥100) / 102 failures; K1 evaluated true, triggered false.
- Tests: 37 (33 offline + 4 live; OpenCV live test skips if large wheels not
  fetched).

## Commands

```bash
uv sync --extra dev --extra installers
uv run python experiments/fetch_real_wheels.py        # small (~5 MB)
uv run python experiments/fetch_real_wheels.py --all  # +OpenCV/numpy (~145 MB)
uv run ruff check .
uv run python experiments/check_gate.py --check       # gate freshness + pass
uv run pytest -q -m "not live"                        # 33 offline tests
uv run pytest -q -m live                              # live; OpenCV skips if absent
uv run python experiments/run_suite.py --output-dir reports --real all --fresh-matrix
uv run python experiments/run_suite.py --output-dir reports --real none --skip-matrix
uv run python experiments/check_gate.py               # rewrite reports/gate.json

uv run wheel-survivor installers [--json]
uv run wheel-survivor list [--tag ...] [--json]
uv run wheel-survivor show ws-104-coowned-data-removal [--json]
uv run wheel-survivor materialize ws-104-coowned-data-removal --output-dir /tmp/repro
uv run wheel-survivor matrix --scenarios 60 --checkpoint .runtime/matrix-checkpoint.json
```

## Layout

- `src/wheel_survivor/wheels.py` — synthetic wheel builder/locks/destinations
- `src/wheel_survivor/snapshot.py` — canonical venv snapshot and diff
- `src/wheel_survivor/real_wheels.py` — pinned URL/SHA-256 real-wheel manifest
- `src/wheel_survivor/fixtures.py` — 14 curated fixtures and selection
- `src/wheel_survivor/kinds.py` — 4 failure kinds, prior-art status/refs
- `src/wheel_survivor/installers.py` — uv/pip drivers and command runner
- `src/wheel_survivor/runner.py` — SuiteRunner, assets, transition evaluation
- `src/wheel_survivor/analysis.py` — verify/summarize/criteria/proposal, run_curated
- `src/wheel_survivor/matrix.py` — 60-scenario resumable transition matrix
- `src/wheel_survivor/reporting.py` — JSON/CSV/Markdown export
- `src/wheel_survivor/cli.py` — CLI
- `experiments/` — `fetch_real_wheels.py`, `run_suite.py`, `run_matrix.py`,
  `check_gate.py`
- `reports/` — `corpus.json`, `results.json`, `failure-kinds.json`,
  `matrix.json`, `gate.json`, `summary.csv`, `summary.md`, `findings.md`
- `GATE.md` — retro-gate criteria, thresholds, fail-closed rules
- `docs/methodology.md` — protocol, snapshot, conventions, matrix, limits
- `tests/` — 33 offline + 4 live tests
