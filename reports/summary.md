# Wheel Survivor upgrade-path equivalence snapshot

Generated: 2026-12-27T09:32:06.956917+00:00  
Python: 3.12.13 · platform: Linux-7.0.0-48-generic-x86_64-with-glibc2.43  
CPU: Intel(R) Core(TM) Ultra 5 235T  
Installers: uv 0.11.32 (pinned 0.11.32), pip 26.3.1 (pinned 26.3.1)  
Venv creator: uv venv --seed --python 3.12

## Project criteria

| Criterion | Result |
|---|---|
| All installers available | true |
| Pinned installer versions | true (uv 0.11.32, pip 26.3.1) |
| All installers exercised | true |
| All requested fixtures executed | true (28/28 transitions) |
| Clean fixtures equivalent | true (7 fixtures, 14 transitions) |
| All expected failures observed | true (12/12) |
| No unexpected failures | true |
| All declared failure kinds verified | true (4/4) |
| At least 3 distinct failure kinds | true (4) |
| Zero harness errors | true |
| **Success** | **true** |

## Proposal status

| Proposal item | Met | Detail |
|---|---|---|
| Three distinct reproducible transition failures | true | 4 declared failure kinds verified by reproduced fresh-vs-incremental snapshots. |
| Minimized upstream-ready fixtures | true | Synthetic fixtures have tiny deterministic wheels and can be materialized with `wheel-survivor materialize <fixture-id>`. |

Kill criterion (100 collision-bearing transitions): evaluated=true, triggered=false — Not triggered: one or more transition failures were observed.

## Corpus and outcome summary

| Metric | Value |
|---|---:|
| Curated fixtures | 14 (11 synthetic, 3 real) |
| Controls / clean fixtures | 7 |
| Declared failure fixtures | 7 |
| Skipped real fixtures | 0 |
| Transition runs | 28 |
| Equivalent transitions | 16 |
| Transition failures | 12 |
| Harness errors | 0 |
| Failure kinds declared / verified | 4 / 4 |
| Expected failure pairs observed | 12 / 12 |
| Missing expected failures | 0 |
| Unexpected failures | 0 |
| Total installer duration | 26.421 s |

## Installer matrix

| Installer | Pinned | Detected | Equivalent | Transition failures | Harness errors |
|---|---|---|---:|---:|---:|
| `uv` | 0.11.32 | 0.11.32 | 9 | 5 | 0 |
| `pip` | 26.3.1 | 26.3.1 | 7 | 7 | 0 |

## Failure kinds

| Kind | Status | Affected installers | Verified | Observed transitions | Representative fixture / installer | Title |
|---|---|---|---:|---:|---|---|
| `coowned-data-file-deleted` | `known_report` | uv, pip | true | 6 | `ws-104-coowned-data-removal` [uv] | Uninstall deletes a data file still owned by another installed distribution |
| `coowned-generated-script-deleted` | `known_report` | uv, pip | true | 4 | `ws-102-shared-console-script-upgrade` [uv] | Uninstall deletes a generated console/data script still owned by another distribution |
| `pip-record-line-separator-split` | `known_report` | pip | true | 1 | `ws-105-pip-record-u2028-upgrade` [pip] | pip splits a wheel RECORD row on U+2028, deleting an unrelated path and leaving its own file behind |
| `pip-phantom-record-entry` | `known_report` | pip | true | 1 | `ws-106-pip-phantom-record-upgrade` [pip] | pip preserves a RECORD-only phantom row and deletes another package's file on uninstall |

## Fixture results

| Fixture | Tags | Expected | uv | pip | Diff |
|---|---|---|---|---|---|
| `ws-001-benign-upgrade` | control, upgrade | — | equivalent | equivalent | identical |
| `ws-002-benign-replace-package` | control, replace | — | equivalent | equivalent | identical |
| `ws-003-benign-data-script-update` | control, upgrade, script | — | equivalent | equivalent | identical |
| `ws-004-benign-handoff-shared-file` | control, collision, handoff | — | equivalent | equivalent | identical |
| `ws-005-benign-remove-all-shared-owners` | control, collision, upgrade | — | equivalent | equivalent | identical |
| `ws-101-coowned-data-upgrade` | failure, collision, data-file | uv:coowned-data-file-deleted, pip:coowned-data-file-deleted | transition_failure | transition_failure | uv: only fresh (1): `lib/python3.12/site-packages/shared/data.txt`; directory diffs: 1/0; pip: only fresh (1): `lib/python3.12/site-packages/shared/data.txt`; directory diffs: 1/0 |
| `ws-102-shared-console-script-upgrade` | failure, collision, script | uv:coowned-generated-script-deleted, pip:coowned-generated-script-deleted | transition_failure | transition_failure | uv: only fresh (1): `bin/tool`; pip: only fresh (1): `bin/tool` |
| `ws-103-shared-data-script-removal` | failure, collision, script, removal | uv:coowned-generated-script-deleted, pip:coowned-generated-script-deleted | transition_failure | transition_failure | uv: only fresh (1): `bin/shared-tool`; pip: only fresh (1): `bin/shared-tool` |
| `ws-104-coowned-data-removal` | failure, collision, data-file, minimal | uv:coowned-data-file-deleted, pip:coowned-data-file-deleted | transition_failure | transition_failure | uv: only fresh (1): `lib/python3.12/site-packages/shared/file.txt`; directory diffs: 1/0; pip: only fresh (1): `lib/python3.12/site-packages/shared/file.txt`; directory diffs: 1/0 |
| `ws-105-pip-record-u2028-upgrade` | failure, record-parsing, pip-only | pip:pip-record-line-separator-split | equivalent | transition_failure | pip: only fresh (1): `lib/python3.12/site-packages/b.txt`; only incremental (1): `lib/python3.12/site-packages/pkg/a\u2028b.txt`; directory diffs: 0/1 |
| `ws-106-pip-phantom-record-upgrade` | failure, record-parsing, pip-only | pip:pip-phantom-record-entry | equivalent | transition_failure | pip: only fresh (1): `lib/python3.12/site-packages/victim_file.txt` |
| `real-201-pyjwt-legacy-jwt-remove` | failure, real-wheel, collision, data-file | uv:coowned-data-file-deleted, pip:coowned-data-file-deleted | transition_failure | transition_failure | uv: only fresh (4): `lib/python3.12/site-packages/jwt/__init__.py`, `lib/python3.12/site-packages/jwt/exceptions.py`, `lib/python3.12/site-packages/jwt/py.typed`, `lib/python3.12/site-packages/jwt/utils.py`; pip: only fresh (4): `lib/python3.12/site-packages/jwt/__init__.py`, `lib/python3.12/site-packages/jwt/exceptions.py`, `lib/python3.12/site-packages/jwt/py.typed`, `lib/python3.12/site-packages/jwt/utils.py` |
| `real-202-pyjwt-upgrade` | control, real-wheel, upgrade | — | equivalent | equivalent | identical |
| `real-203-opencv-variant-switch` | control, real-wheel, collision, variant-switch | — | equivalent | equivalent | identical |

## Representative failure differences

### `coowned-data-file-deleted`

Two distributions claim the same installed data path. When one distribution is removed or upgraded without that file, its RECORD uninstall deletes the path even though the other distribution remains installed and still lists the path in its RECORD. A fresh environment with the final lock keeps the surviving owner's copy.

- Representative: `ws-104-coowned-data-removal` on `uv` (status=transition_failure)
- Diff: only fresh (1): `lib/python3.12/site-packages/shared/file.txt`; directory diffs: 1/0
- Prior-art status: `known_report`; references: https://github.com/pypa/pip/issues/4625, https://github.com/astral-sh/uv/issues/15357, https://github.com/astral-sh/uv/issues/17645, https://github.com/astral-sh/uv/issues/20907, https://github.com/jpadilla/pyjwt/issues/938, https://pypi.org/project/wheelpaths/
- Notes: Prior art is explicit: pip #4625 (open since 2017) documents overwritten/conflicting files (using jwt vs PyJWT as its example), uv #15357 tracks conflicting-file/module warnings, and uv #17645 shows conflicting-file deletion corrupting an environment on sync. Our synthetic ws-104 is a minimal owner-removal reproducer; real-201 reproduces it with PyJWT 2.15.1 and legacy jwt 1.4.0. No new-undocumented claim is made.

### `coowned-generated-script-deleted`

Two installed distributions provide the same script path (console script entry point or wheel .data/scripts file). Removing or upgrading one distribution away from that script deletes the surviving distribution's generated launcher too, while a fresh install of the final lock still contains it.

- Representative: `ws-102-shared-console-script-upgrade` on `uv` (status=transition_failure)
- Diff: only fresh (1): `bin/tool`
- Prior-art status: `known_report`; references: https://github.com/pypa/pip/issues/4670, https://github.com/pypa/pip/issues/5784, https://github.com/pypa/pip/issues/9110, https://github.com/astral-sh/uv/issues/15357
- Notes: pip #4670 (open) documents uninstall removing same-named scripts, and #5784/#9110 cover entry-point removal lifecycle issues; uv #15357 tracks conflicting installed paths more generally. ws-102 (console_scripts) and ws-103 (.data/scripts) isolate the script form of the co-owned deletion. Prior art, not a new undocumented claim.

### `pip-record-line-separator-split`

A wheel contains a file whose path includes U+2028 (LINE SEPARATOR). pip reads RECORD with text.splitlines(), splitting the row into two entries. On upgrade uninstall, pip deletes the unrelated second path (owned by another distribution) and fails to delete the original U+2028 file. Fresh install has the victim file; incremental environment does not and keeps the stale file.

- Representative: `ws-105-pip-record-u2028-upgrade` on `pip` (status=transition_failure)
- Diff: only fresh (1): `lib/python3.12/site-packages/b.txt`; only incremental (1): `lib/python3.12/site-packages/pkg/a\u2028b.txt`; directory diffs: 0/1
- Prior-art status: `known_report`; references: https://github.com/pypa/pip/issues/14482
- Notes: Exact reproduction of pip #14482 (open, reported 2026-12-04), framed as an upgrade transition: weird 1.0 -> 2.0 drops the U+2028 path while victim 1.0 keeps b.txt. uv 0.11.32 preserves equivalence on ws-105.

### `pip-phantom-record-entry`

A wheel ships a RECORD row for a path that is not in the wheel archive. pip preserves that row in the installed RECORD. When the distribution is upgraded away from that RECORD row, pip uninstalls the path from RECORD, deleting a file installed by another distribution. Fresh install keeps the victim file.

- Representative: `ws-106-pip-phantom-record-upgrade` on `pip` (status=transition_failure)
- Diff: only fresh (1): `lib/python3.12/site-packages/victim_file.txt`
- Prior-art status: `known_report`; references: https://github.com/pypa/pip/issues/13873, https://github.com/pypa/pip/issues/14050
- Notes: Reproduces pip #13873 (open, 2026-03-27; duplicate #14050) in a venv-contained victim-file form: phantom 1.0 -> 2.0 uninstall deletes victim_file.txt owned by victim10 1.0. uv 0.11.32 preserves equivalence on ws-106. No path outside the virtualenv is targeted.

## Collision-bearing transition matrix

| Metric | Value |
|---|---:|
| Synthetic collision-bearing scenarios | 60 |
| Installers | uv, pip |
| Completed transitions | 120 / 120 |
| Collision-bearing transitions completed | 120 |
| Equivalent transitions | 18 |
| Transition failures | 102 |
| Harness errors | 0 |
| Kill criterion evaluated (>=100 collision-bearing) | true |
| Kill criterion triggered (all preserved equivalence) | false |
| Matrix criteria success | true |

| Installer | Equivalent | Transition failures | Harness errors |
|---|---:|---:|---:|
| `uv` | 12 | 48 | 0 |
| `pip` | 6 | 54 | 0 |

| Template | Equivalent | Transition failures | Harness errors |
|---|---:|---:|---:|
| `remove-all-data-owners` | 12 | 0 | 0 |
| `remove-console-script-owner` | 0 | 12 | 0 |
| `remove-data-and-script-owner` | 0 | 12 | 0 |
| `remove-data-owner` | 0 | 12 | 0 |
| `remove-data-owner-with-extras` | 0 | 12 | 0 |
| `remove-data-script-owner` | 0 | 12 | 0 |
| `replace-shared-owners-with-new-package` | 6 | 6 | 0 |
| `upgrade-drops-console-script` | 0 | 12 | 0 |
| `upgrade-drops-data` | 0 | 12 | 0 |
| `upgrade-drops-one-of-two-files` | 0 | 12 | 0 |

Kill criterion: Not triggered: one or more transition failures were observed.

## Honest notes and limitations

- All four curated failure kinds reproduce public prior-art reports: pip #4625/#4670 for shared file/script ownership, uv #15357/#17645 for shared file deletion, pip #14482 for the U+2028 RECORD split, and pip #13873/#14050 for phantom RECORD rows. No undocumented novelty is claimed.
- The two data/script collision kinds affect both uv and pip; the two RECORD-parsing kinds affect pip only on the pinned versions. Real PyJWT + legacy jwt reproduces the data-file collision; real PyJWT 1.7.1 -> 2.15.1 and OpenCV Python -> headless variant switches are clean controls.
- Snapshots compare files, modes, symlinks, directories and text previews after excluding `__pycache__`/`*.pyc` bytecode caches. Fresh and incremental snapshots use the exact same virtualenv path, so shebangs and installer-written paths are directly comparable.
- pip has no declarative sync command; its incremental transition is defined here as uninstall packages removed from the lock, then `pip install -r` the new lock with pinned packages. uv uses `uv pip sync`.
- All failures use synthetic wheels (and small PyJWT wheels) with no model weights, paid APIs, GPUs, or secrets. No upstream issues or PRs were filed automatically; artifacts are for human review.

## Evidence files

- [`corpus.json`](corpus.json) — fixture manifests, wheel contents/hashes, lock A/B pins, real-wheel URLs/SHA-256
- [`results.json`](results.json) — per-fixture/installer statuses, canonical diffs, sanitized commands, criteria, environment
- [`failure-kinds.json`](failure-kinds.json) — failure-kind manifest, prior-art references, verification and representative checks
- [`matrix.json`](matrix.json) — collision-bearing transition matrix and kill-criterion evaluation
- [`summary.csv`](summary.csv) — one row per fixture × installer transition
- [`findings.md`](findings.md) — narrative findings, prior art, minimized reproducers, limitations
