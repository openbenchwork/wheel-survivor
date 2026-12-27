# Methodology

## Question and oracle

Wheel Survivor asks: **for a lockfile transition A → B, does an incrementally
synchronized Python environment equal a fresh installation of B?**

For each fixture and installer, the oracle is a pair of canonical snapshots of
real virtualenvs:

- **fresh**: seeded venv → install lock B → snapshot.
- **incremental**: seeded venv → install lock A → transition to lock B → snapshot.

Both snapshots are taken at the **same virtualenv path** (the venv is removed
and recreated between fresh and incremental phases). This avoids false
differences from shebangs or absolute paths that embed the venv location while
still comparing raw file bytes. No library is used as a model of installer
behavior; real `uv` and `pip` execute every transition.

Snapshot environment (2026-12-27):

| Component | Pinned version / source |
|---|---|
| Python | 3.12.13 |
| uv | 0.11.32 (`uv venv`, `uv pip sync`) |
| pip | 26.3.1 (seeded inside virtualenvs, `python -m pip`) |
| PyJWT / jwt | 2.15.1, 1.7.1 / 1.4.0 (URL + SHA-256 in `real_wheels.py`) |
| cryptography / cffi / pycparser | 51.0.1 / 2.1.1 / 3.12 |
| OpenCV | opencv-python 5.1.0.95, opencv-python-headless 5.1.0.95, numpy 2.5.5 |

No models, GPUs, paid APIs, or secrets are involved. Installer operations run
offline against local wheelhouses (`--no-index --find-links`). Network is used
only to seed virtualenvs (`pip` selected by `uv venv --seed`) and to download
optional real wheels via `experiments/fetch_real_wheels.py`.

## Virtualenv and command conventions

Both installers receive a freshly seeded venv from:

```text
uv venv --seed --python 3.12 <venv>
```

Command environment (isolated from user pip config and caches):

- `UV_CACHE_DIR=<runtime>/uv-cache`
- `UV_EXCLUDE_NEWER=2026-12-27T00:00:00Z` (anchors seed package resolution to
  the snapshot date; pip 26.3.1 in this snapshot)
- `PIP_DISABLE_PIP_VERSION_CHECK=1`
- `PIP_CONFIG_FILE=/dev/null`
- `PYTHONNOUSERSITE=1`
- `PYTHONDONTWRITEBYTECODE=1`

### uv transition

- **Fresh B:** seeded venv → `uv pip sync lockB.txt --no-index --find-links
  <wheelhouse> --link-mode copy --python <venv>/bin/python`.
- **Incremental A → B:** seeded venv → same command with `lockA.txt` → same
  command with `lockB.txt`.

`--link-mode copy` makes installation file-copy based rather than depending on
hardlink/ref-link behavior in `.runtime`; wheel contents and install semantics
are otherwise uv's. `uv pip sync` removes packages not in the target lock and
replaces changed versions.

### pip transition

pip has no declarative environment-sync subcommand. Its transition convention
is defined explicitly here:

- **Fresh B:** seeded venv → `python -m pip install
  --disable-pip-version-check --no-input --no-index --find-links <wheelhouse>
  --no-cache-dir --no-compile -r lockB.txt`.
- **Incremental A → B:** seeded venv → install `lockA.txt` with the same
  command → identify distribution names present in lock A but absent from lock
  B (sorted) → `python -m pip uninstall -y --disable-pip-version-check
  --no-input <removed names>` (skipped if none) → install `lockB.txt` with the
  same command. Upgrades of distributions present in both locks are handled by
  `pip install -r` automatically uninstalling the old version.

Seed pip/setuptools remain in both pip fresh and incremental snapshots because
pip install does not remove them; uv sync removes seed packages absent from its
lock in both uv snapshots. The convention is applied consistently per
installer and recorded in the output commands.

### Harness errors vs transition failures

- Non-zero command exit codes (missing wheel, resolver/command failure,
  timeout, missing installer, asset/hash failure) produce status
  `harness_error`. They are never counted as findings and fail criteria.
- If all commands succeed but snapshots differ, status is `transition_failure`.
- If snapshots are identical (zero differences in every category), status is
  `equivalent`.

## Canonical virtualenv snapshot

`snapshot_venv(venv)` walks the venv without following symlinks:

- **Files**: relative POSIX path → `{size, sha256, mode, text}`. `text` is a
  UTF-8 preview for files ≤4000 bytes with no NUL in the first 512 bytes;
  display previews replace the venv root path with `<VENV>` so generated
  shebang paths do not leak machine paths into reports. Raw bytes determine
  `sha256` and modes include executable bits.
- **Symlinks**: relative path → target string (`os.readlink`). Symlinked
  directories are recorded and not traversed.
- **Directories**: all directories below the venv root.
- **Excluded**: directories named `__pycache__` and files ending in `.pyc`.
  Bytecode cache bytes depend on interpreter/install timestamps and are not
  ownership artifacts; excluding them avoids false differences in seeded pip
  packages. Source, scripts, `.pth`, metadata, RECORD, and extension modules
  are all included.
- **Digest**: SHA-256 over sorted file/link/directory lines with modes and
  content hashes.

`diff_snapshots(fresh, incremental)` reports:

- `only_fresh`: files present only in fresh B (typically files incremental
  lost);
- `only_incremental`: files present only in incremental (e.g., stale files
  left behind by broken uninstall);
- `changed`: same path, different content hash or mode, with both previews;
- symlink differences (`links_only_fresh`, `links_only_incremental`,
  `links_changed`);
- directory differences (`dirs_only_fresh`, `dirs_only_incremental`).

`counts` counts every category; `is_equivalent` is true only when all counts
are zero. Reports store counts, paths, and content details for curated runs;
matrix rows store compact paths/counts.

## Deterministic synthetic wheels

`src/wheel_survivor/wheels.py` builds wheels without third-party build tools:

- Filename `{normalized-name}-{version}-py3-none-any.whl` (PEP 503-style
  lowercase underscore normalization).
- Zip archive with sorted members, fixed 1980-01-01 timestamps, deflate
  compression, deterministic modes → repeated builds are byte-identical.
- `.dist-info/METADATA` (`Metadata-Version: 2.1`, Name, Version), `WHEEL`
  (`Wheel-Version: 1.0`, `Root-Is-Purelib: true`, `Tag: py3-none-any`), and
  optional `entry_points.txt` with `[console_scripts]`.
- `RECORD` is CSV (`lineterminator="\n"`) with rows `path,sha256=<urlsafe
  unpadded base64>,<size>` plus the RECORD self-row with empty hash/size.
  `record_extra_rows` appends raw single-line rows for malformed/phantom
  RECORD fixtures (e.g. `victim_file.txt,,`); a file path may contain U+2028
  to exercise pip's RECORD line splitting.
- Destination analysis for collision detection maps wheel files to installed
  paths: `.data/scripts/<name>` → `bin/<name>`, `.data/purelib/<path>` →
  `<path>`, console entry points → `bin/<name>`, other files → wheel path.
  A synthetic fixture is collision-bearing when two distributions in the same
  lock claim a destination path.

Locks are plain `name==version` lines preserving order. Paths are validated to
prevent traversal/duplicate entries; wheel specs reject invalid names/entry
points/multi-line extras.

## Curated corpus

14 fixtures are checked in (`src/wheel_survivor/fixtures.py`, exported to
`reports/corpus.json`):

- **5 synthetic controls**: benign upgrade (`ws-001`), package replacement
  (`ws-002`), `.data/scripts` update (`ws-003`), shared-file handoff (`ws-004`),
  removing all owners of a shared file (`ws-005`).
- **6 synthetic failure fixtures**:
  - `ws-101-coowned-data-upgrade`: alpha 1.0/2.0 drops `shared/data.txt` while
    beta 1.0 remains; expected failure on uv + pip.
  - `ws-102-shared-console-script-upgrade`: scripter 1.0/2.0 drops console
    script `tool` while scripter2 1.0 remains; expected failure on uv + pip.
  - `ws-103-shared-data-script-removal`: remove dataa 1.0 while datab 1.0 keeps
    `.data/scripts/shared-tool`; expected failure on uv + pip.
  - `ws-104-coowned-data-removal`: minimal owner removal for
    `shared/file.txt`; representative for `coowned-data-file-deleted`.
  - `ws-105-pip-record-u2028-upgrade`: weird 1.0/2.0 drops
    `pkg/a<U+2028>b.txt` while victim 1.0 keeps `b.txt`; expected failure on
    pip only; uv expected equivalent.
  - `ws-106-pip-phantom-record-upgrade`: phantom 1.0 has a RECORD-only row
    `victim_file.txt,,`, upgraded to 2.0 without it while victim10 1.0 owns
    `victim_file.txt`; expected failure on pip only; uv expected equivalent.
- **3 real-wheel fixtures** (URLs/SHA-256 pinned in `real_wheels.py`, cached in
  `.runtime/real-wheelhouse` only when fetched):
  - `real-201-pyjwt-legacy-jwt-remove`: PyJWT 2.15.1 + legacy jwt 1.4.0 +
    cryptography/cffi/pycparser → same lock without legacy jwt; expected
    failure on uv + pip (four shared `jwt/*` files missing).
  - `real-202-pyjwt-upgrade`: PyJWT 1.7.1 → 2.15.1 clean control.
  - `real-203-opencv-variant-switch`: opencv-python 5.1.0.95 + numpy 2.5.5 →
    opencv-python-headless 5.1.0.95 + numpy 2.5.5 clean control.

Real-wheel modes: `none` (synthetic only), `auto` (include real fixture only
if every required wheel file exists; skipped entries listed), `small` (small
tier only), `all` (all real fixtures; missing files become asset/harness
errors).

## Failure kinds and verification

`kinds.py` declares four kinds; all are `known_report` reproductions of
public issues:

1. `coowned-data-file-deleted` — uv, pip. Representative `ws-104` uv; expected
   diff suffix `site-packages/shared/file.txt` only fresh. References pip
   #4625, uv #15357/#17645/#20907, PyJWT #938, wheelpaths.
2. `coowned-generated-script-deleted` — uv, pip. Representative `ws-102` uv;
   expected diff `bin/tool` only fresh. References pip #4670/#5784/#9110, uv
   #15357.
3. `pip-record-line-separator-split` — pip only. Representative `ws-105` pip;
   expected `site-packages/b.txt` only fresh and `pkg/a<U+2028>b.txt` only
   incremental. Reference pip #14482.
4. `pip-phantom-record-entry` — pip only. Representative `ws-106` pip; expected
   `site-packages/victim_file.txt` only fresh. References pip #13873/#14050.

Each fixture declares which `(installer, kind)` pairs are expected failures.
Verification (`verify_suite`):

- Each expected pair must produce `transition_failure`; otherwise it is
  listed in `expectations.missing`.
- Any `transition_failure` on a pair without an expected failure is
  `expectations.unexpected`.
- Every failure kind's representative fixture/installer must show the declared
  path suffixes in its diff (fresh-only and/or incremental-only) and have at
  least one observed transition failure.
- Expected failure kinds must exist in the declared manifest; command failures
  go to `harness_errors`.

Curated success criteria:

1. uv and pip available;
2. detected versions match pins (uv 0.11.32, pip 26.3.1);
3. both installers exercised;
4. all selected fixtures executed (`transitions == fixtures × installers`);
5. clean fixtures (no expected failures) all equivalent;
6. all expected failure pairs observed, none missing, no undeclared kind;
7. no unexpected failures;
8. all declared failure kinds verified;
9. at least three distinct failure kinds;
10. zero harness errors.

`proposal_status` checks the proposal's success statement separately:
three distinct failures + minimized synthetic upstream-ready fixtures (≤4
wheels, materializable); `success` is true when both hold. The proposal's kill
condition is evaluated by the matrix and copied into `results.proposal` by
`experiments/run_suite.py`.

## Collision-bearing matrix and kill criterion

`matrix.py` deterministically generates 60 synthetic fixtures from 10
templates × 6 variants:

`remove-data-owner`, `upgrade-drops-data`, `remove-console-script-owner`,
`upgrade-drops-console-script`, `remove-data-script-owner`,
`upgrade-drops-one-of-two-files`, `remove-data-and-script-owner`,
`remove-data-owner-with-extras`, `remove-all-data-owners`,
`replace-shared-owners-with-new-package`.

Each fixture has unique package/script paths (`m<index>...`) and is asserted
collision-bearing via destination overlap within lock A. Each scenario runs on
both uv and pip → 120 transitions, processed in scenario-major order
`(scenario, installer)`.

Checkpoint JSON (`--checkpoint`, default `.runtime/matrix-checkpoint.json`):

- `{project, version, scenarios, installers, processed, complete, started_at,
  updated_at, rows}`;
- each compact row: `index, fixture_id, template, installer,
  collision_bearing, status, diff (compact paths/counts), diff_counts,
  commands_returncodes, harness_error, duration_s`;
- written via temp file + `os.replace` after each transition. Resume requires
  matching `scenarios` and `installers`; `--fresh` resets; `--max-new` bounds
  work per invocation.

Kill criterion logic:

- evaluated when `completed_transitions >= 100` and
  `collision_bearing_transitions >= 100`;
- `all_equivalent = (transition_failures == 0 and harness_errors == 0)`;
- `triggered = evaluated and all_equivalent`.

Snapshot matrix results: 60 scenarios, 120 completed collision-bearing
transitions, 18 equivalent, 102 transition failures, 0 harness errors → kill
criterion evaluated true, triggered false. Matrix criteria success requires
≥100 collision-bearing transitions, all scenarios collision-bearing, both
installers exercised, zero harness errors, and at least one transition failure
found.

## Reports and schemas

- `reports/corpus.json`: generated_at/project/version, summary counts, full
  fixture manifests (tags, synthetic wheel specs with file contents/hashes/
  destinations, real-wheel URL/SHA-256 entries, locks, expected failures,
  observed synthetic collisions), skipped real fixtures.
- `reports/results.json`: environment, settings, summary, criteria, proposal,
  all transitions with `fresh`/`incremental` snapshot summaries, full diff,
  sanitized commands (runtime/real-wheelhouse/venv/uv paths replaced by
  placeholders), harness errors, expectations (missing/unexpected/undeclared
  lists), fixture IDs and installers.
- `reports/failure-kinds.json`: status definitions, summary (declared/verified
  counts, verified IDs, expected/observed/missing/unexpected), kinds with
  metadata/references/observations/representative checks.
- `reports/matrix.json`: environment, settings, summary (by status/installer/
  template, kill criterion), criteria, rows, completed flag, timestamps.
- `reports/summary.csv`: one row per fixture × installer transition with
  status, expected kind, diff counts, path lists, harness error count, duration.
- `reports/summary.md`: generated human summary with criteria, proposal,
  failure kinds, fixture results, representative diffs, matrix, honesty notes.
- `reports/findings.md`: manually maintained narrative, prior art, minimized
  fixtures, limitations and reproduction commands.

## Reproducibility and limitations

Fresh checkout reproduction:

```bash
uv sync --extra dev --extra installers
uv run python experiments/fetch_real_wheels.py --all   # optional real wheels
uv run ruff check .
uv run pytest -q -m "not live"
uv run pytest -q -m live
uv run python experiments/run_suite.py --output-dir reports --real all --fresh-matrix
```

`fetch_real_wheels.py` verifies SHA-256 against `real_wheels.py`; the runner
re-verifies cached real wheel hashes before use. Matrix and curated runs take
a few seconds to a couple of minutes on the host; outputs are deterministic
except timestamps/durations.

Limitations:

- Frozen to uv 0.11.32, pip 26.3.1, Python 3.12.13, Linux x86-64 (glibc), host
  filesystem/clock; different versions/platforms may change behavior.
- pip has no native sync command; the uninstall-removed + install-lock
  convention may differ from pip-tools/pdm/other sync tools. Only uv and pip
  are tested.
- Synthetic failures intentionally use overlapping paths/scripts and malformed
  RECORD metadata; the matrix is a deterministic stress suite, not a
  real-world frequency estimate. Real fixtures cover PyJWT/jwt and OpenCV
  variant switching only.
- Bytecode caches and venv scaffolding outside files/dirs/symlinks are not
  compared. The same venv path is reused; behavior under relocated venvs,
  editable installs, source builds, global site-packages, `--user`, system
  installs, Windows/macOS, symlink/hardlink modes, concurrent installs, or
  network indexes is not covered.
- The phantom RECORD fixture targets a file inside the same venv and does not
  attempt path traversal outside it. The U+2028/phantom fixtures demonstrate
  metadata-parsing failures on synthetic wheels; they are not exploit tests.
- All four failure kinds reproduce public prior-art reports; no maintainer
  confirmation or upstream filing was attempted. No claim of undocumented
  novelty is made.
