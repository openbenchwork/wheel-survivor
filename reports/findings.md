# Wheel Survivor findings — v0.1.0

Snapshot date: **2026-12-27**  
Host: HP EliteDesk, Ubuntu, x86-64 Intel Core Ultra 5 235T, Python 3.12.13  
Installers: **uv 0.11.32** (`uv pip sync`) and **pip 26.3.1** (seeded venvs via
`uv venv --seed --python 3.12`, `UV_EXCLUDE_NEWER=2026-12-27`)  
Real-wheel fixtures: PyJWT 2.15.1 / 1.7.1, legacy `jwt` 1.4.0, cryptography
51.0.1, cffi 2.1.1, pycparser 3.12, opencv-python / opencv-python-headless
5.1.0.95, numpy 2.5.5 (URL + SHA-256 pinned in `real_wheels.py`)  
No model weights, GPUs, paid APIs, or secrets were used. No upstream issues or
PRs were filed; all reports are for human review.

## 1. Verdict against the proposal

The proposal for Wheel Survivor asked for **upgrade-path equivalence**: compare
an environment incrementally synchronized from lock A to lock B against a
fresh installation of B, including surviving file contents and generated
scripts. Its success criterion is three distinct reproducible transition
failures with minimized upstream-ready fixtures; its kill criterion asks
whether current installers preserve equivalence across 100 collision-bearing
transitions.

| Proposal item | Requirement | Result |
|---|---|---|
| Upgrade-path equivalence harness | fresh B vs incremental A→B, files/scripts | 14 curated fixtures × 2 installers = **28 transitions**; canonical venv snapshots at the same path compare files, contents/modes, symlinks and directories; **0 harness errors** |
| Three distinct reproducible transition failures | ≥3 | **4 distinct failure kinds verified**: co-owned data file deletion, co-owned generated script deletion, pip U+2028 RECORD split, pip phantom RECORD row deletion. **12/12 expected failure pairs observed**, 0 unexpected |
| Minimized upstream-ready fixtures | yes | 6 tiny synthetic failure fixtures (2–4 deterministic wheels each) + `wheel-survivor materialize <id>` writes wheels/locks/README with direct commands; real PyJWT fixture pinned by URL/SHA-256 |
| Kill criterion: installers preserve equivalence across 100 collision-bearing transitions | if all preserved, kill project | **Not triggered.** 60 synthetic collision-bearing scenarios × 2 installers = **120 transitions completed**, with **102 transition failures**, 18 equivalent, 0 harness errors |
| Undocumented/novel bug claim | not required by proposal | **Not claimed.** All four failure kinds reproduce public prior-art reports (pip #4625/#4670/#14482/#13873, uv #15357/#17645, PyJWT #938) |

Curated criteria in `reports/results.json`: `criteria.success = true` and
`proposal.success = true`; `proposal.kill_criterion_100_collision_transitions`
shows evaluated=true, triggered=false. No maintainer has confirmed these
fixtures; none were filed upstream.

## 2. Curated snapshot summary

| Metric | Value |
|---|---:|
| Curated fixtures | 14 (11 synthetic + 3 real-wheel) |
| Clean/control fixtures | 7 (5 synthetic + PyJWT upgrade + OpenCV variant switch) |
| Declared failure fixtures | 7 |
| Curated transitions (uv + pip) | 28 |
| Equivalent transitions | 16 |
| Transition failures | 12 |
| Expected failure pairs observed | 12 / 12 |
| Missing expected / unexpected failures | 0 / 0 |
| Declared failure kinds verified | 4 / 4 |
| Harness errors | 0 |
| Total installer wall time | ~27 s |

| Installer | Pinned / detected | Equivalent | Transition failures | Harness errors |
|---|---|---|---|---:|---:|
| `uv` | 0.11.32 | 9 | 5 | 0 |
| `pip` | 26.3.1 | 7 | 7 | 0 |

`pip` incremental transition convention: uninstall distribution names in
`lockA` not in `lockB`, then `pip install -r lockB.txt` with
`--no-index --find-links <wheelhouse> --no-cache-dir --no-compile`; upgrades
of shared names are uninstalled by pip automatically. `uv` uses
`uv pip sync lockB.txt` after `uv pip sync lockA.txt` with `--link-mode copy`.
Fresh and incremental snapshots use the same venv path.

## 3. Failure kind 1 — co-owned data file deleted on uninstall

**Status: `known_report`.** Representative synthetic fixture:
`ws-104-coowned-data-removal` (2 wheels, both lock A owners removed/kept):

- `owner==1.0`: `owner/__init__.py`, `shared/file.txt`
- `other==1.0`: `other/__init__.py`, `shared/file.txt`
- Lock A: `owner==1.0`, `other==1.0`; Lock B: `other==1.0`.

Fresh B installs `other` only and has `site-packages/shared/file.txt` with
`other`'s copy. Incremental A→B spends lock A where both distributions claim
the path, then transitions to B. Both uv and pip uninstalled `owner` using its
RECORD and deleted `shared/file.txt` even though `other` remains installed and
its RECORD still lists the path. Result: only-fresh
`lib/python3.12/site-packages/shared/file.txt` (and `shared/` directory diff)
for both `uv` and `pip`; the surviving owner's RECORD now references a missing
file.

`ws-101-coowned-data-upgrade` shows the upgrade variant: alpha 1.0 and beta
1.0 share `shared/data.txt`; beta stays 1.0 while alpha upgrades to 2.0 without
that path. Both installers lose `shared/data.txt`.

**Real-world reproduction — `real-201-pyjwt-legacy-jwt-remove`:**
PyJWT 2.15.1 and legacy `jwt` 1.4.0 both ship `jwt/__init__.py`,
`jwt/exceptions.py`, `jwt/py.typed`, and `jwt/utils.py`. Lock A contains
PyJWT 2.15.1, jwt 1.4.0, cryptography 51.0.1, cffi 2.1.1, pycparser 3.12; lock
B keeps PyJWT and crypto dependencies but removes legacy `jwt`. Both uv and pip
lose exactly those four shared `jwt` files (`only_fresh`, count 4), leaving
PyJWT's metadata claiming files that are gone. This is the PyJWT/jwt namespace
scenario referenced in public reports.

**Prior art:** pip #4625 (open since 2017; its example is PyJWT vs jwt),
PyJWT #938, uv #15357 (conflicting files/modules warning), uv #17645 (typer /
typer-slim shared files removed on sync), uv #20907 (closed duplicate; file
collisions and unrepaired sync). Not a new undocumented bug.

## 4. Failure kind 2 — co-owned generated script deleted

**Status: `known_report`.** Two synthetic variants:

- `ws-102-shared-console-script-upgrade`: `scripter==1.0` and
  `scripter2==1.0` both declare console script `tool`; lock B upgrades
  `scripter` to 2.0 without the entry point while `scripter2==1.0` remains.
  Fresh B has `bin/tool` (generated from `scripter2`); incremental uv and pip
  lose `bin/tool`.
- `ws-103-shared-data-script-removal`: `dataa==1.0` and `datab==1.0` both ship
  `*.data/scripts/shared-tool`; lock B removes `dataa` only. Fresh B has
  `bin/shared-tool`; incremental uv and pip lose it.

Both installers record the script destination in the removed distribution's
RECORD (console entry point or `.data/scripts` mapping) and delete that path on
uninstall, even though another installed distribution provides the same
launcher. The snapshot comparison explicitly includes generated scripts and
their contents/modes; consequences are missing launchers while the surviving
distribution's RECORD lists them.

**Prior art:** pip #4670 (open; uninstall removes same-named scripts, including
system scripts), #5784 (entry-point removal with custom script dir), #9110
(console_scripts not updated on reinstall); uv #15357 tracks conflicting
installed paths/modules more generally. Prior art reproduction, not an
undocumented claim.

## 5. Failure kind 3 — pip RECORD split on U+2028

**Status: `known_report`; pip only.** Fixture `ws-105-pip-record-u2028-upgrade`:

- `weird==1.0`: `weird/__init__.py`, `pkg/a<U+2028>b.txt` (a real file name
  containing LINE SEPARATOR U+2028 in the wheel and RECORD)
- `weird==2.0`: `weird/__init__.py` (file removed)
- `victim==1.0`: `victim/__init__.py`, `b.txt` at site-packages root
- Lock A: `weird==1.0`, `victim==1.0`; Lock B: `weird==2.0`, `victim==1.0`.

Fresh B has `site-packages/b.txt` and no `pkg/a<U+2028>b.txt`. uv 0.11.32
upgrades weird and preserves equivalence. pip 26.3.1 reads RECORD with
`text.splitlines()`, which splits U+2028 even though CSV does not treat it as a
record separator; on uninstalling weird 1.0 it interprets the single row as two
paths (`pkg/a` and `b.txt`). It:

- **deletes `victim`'s `site-packages/b.txt`** (`only_fresh`), and
- **leaves `site-packages/pkg/a<U+2028>b.txt` behind** (`only_incremental`),
  plus an empty `pkg/` directory difference.

`victim` remains installed with a RECORD entry for the missing file. This is an
exact upgrade-transition reproduction of pip #14482 (open, reported
2026-12-04, "pip uninstall can remove a file the wheel never installed (RECORD
split on U+2028)"). Uv is unaffected on this fixture.

## 6. Failure kind 4 — pip phantom RECORD entry

**Status: `known_report`; pip only.** Fixture `ws-106-pip-phantom-record-upgrade`:

- `victim10==1.0`: `victim10/__init__.py`, `victim_file.txt`
- `phantom==1.0`: `phantom/__init__.py`, with an extra RECORD row
  `victim_file.txt,,` for a path that is **not** a member of the wheel archive
- `phantom==2.0`: `phantom/__init__.py` only (no phantom row)
- Lock A: `victim10==1.0`, `phantom==1.0`; Lock B: `victim10==1.0`,
  `phantom==2.0`.

Fresh B has `site-packages/victim_file.txt` from victim10. uv 0.11.32 ignores
the phantom RECORD row and preserves equivalence. pip 26.3.1 preserves the row
in phantom 1.0's installed RECORD; when upgrading phantom to 2.0, pip
uninstalls 1.0 and deletes `victim_file.txt` listed in that RECORD. Result:
only-fresh `lib/python3.12/site-packages/victim_file.txt`; victim10 remains
installed with a broken RECORD.

**Prior art:** pip #13873 (open, 2026-03-27; "Phantom RECORD entries survive
install and can delete arbitrary files on uninstall"), duplicate/closed #14050
(RECORD path traversal). Our fixture is deliberately confined to a victim file
inside the same virtualenv; no file outside the venv is targeted, and no
exploit packaging is involved.

## 7. Controls and real-wheel equivalence

All seven clean fixtures matched file-for-file for both installers:

- `ws-001-benign-upgrade`: benign 1.0 → 2.0 with old file removed, changed
  file, new file, and changed console script target.
- `ws-002-benign-replace-package`: oldpkg replaced by newpkg (including a
  generated script).
- `ws-003-benign-data-script-update`: `.data/scripts/dtool` content change.
- `ws-004-benign-handoff-shared-file`: lock A has leave 1.0 supplying
  `shared/swap.txt` and join 1.0 without it; lock B removes leave and upgrades
  join to 2.0 supplying `shared/swap.txt`. Both installers uninstall old owner
  before installing the new owner and match fresh B.
- `ws-005-benign-remove-all-shared-owners`: alpha/beta 1.0 both supply
  `shared/both-gone.txt`; both upgrade to 2.0 without it. Neither fresh nor
  incremental should contain the file, and both are equivalent.
- `real-202-pyjwt-upgrade`: PyJWT 1.7.1 → 2.15.1 (removed `contrib`/compat
  files, added new modules, changed shared files) is equivalent for uv and pip.
- `real-203-opencv-variant-switch`: opencv-python 5.1.0.95 + numpy 2.5.5 →
  opencv-python-headless 5.1.0.95 + numpy 2.5.5 (~1,500 files) is equivalent
  for both installers: uninstall old variant then install headless matches a
  fresh headless install (note: installing both variants simultaneously is a
  collision case, not this control).

These controls show the harness does not report benign upgrades/replacements
as failures and that real installer transitions can be compared cleanly.

## 8. Collision-bearing matrix and kill criterion

`reports/matrix.json` contains **60 synthetic collision-bearing scenarios**
(10 templates × 6 variants), each run with uv and pip → **120 transition
tests**. Every scenario is asserted collision-bearing by destination-overlap
analysis in lock A. All 120 completed with **0 harness errors**:

- **18 equivalent** (15.0%), **102 transition failures** (85.0%).
- `uv`: 12 equivalent, 48 failures; `pip`: 6 equivalent, 54 failures.
- Template outcomes:

| Template | Equivalent | Transition failures | Harness errors |
|---|---:|---:|---:|
| `remove-all-data-owners` | 12 | 0 | 0 |
| `replace-shared-owners-with-new-package` | 6 (all uv) | 6 (all pip) | 0 |
| `remove-data-owner` | 0 | 12 | 0 |
| `upgrade-drops-data` | 0 | 12 | 0 |
| `remove-console-script-owner` | 0 | 12 | 0 |
| `upgrade-drops-console-script` | 0 | 12 | 0 |
| `remove-data-script-owner` | 0 | 12 | 0 |
| `upgrade-drops-one-of-two-files` | 0 | 12 | 0 |
| `remove-data-and-script-owner` | 0 | 12 | 0 |
| `remove-data-owner-with-extras` | 0 | 12 | 0 |

The kill criterion ("current installers preserve equivalence across 100
collision-bearing transitions") is **evaluated** (120 ≥ 100 collision-bearing
transitions completed) and **not triggered**: installers did not preserve
equivalence. In `replace-shared-owners-with-new-package`, uv uninstalls old
owners before installing the new owner and is equivalent; pip installs the new
package/upgrade sequence such that the shared file is lost (this specific
ordering sensitivity is worth noting for maintainers). The matrix is a
synthetic stress test, not a frequency estimate over real packages.

## 9. Prior art, novelty, and honesty

| Work | What it already establishes | Wheel Survivor's relationship |
|---|---|---|
| [wheelpaths](https://pypi.org/project/wheelpaths/) | Predicts conflicting wheel destinations, including identical shared files | Harness tests actual lock-transition outcomes with real installers and snapshots, not just predicted destinations |
| [uv-packsize](https://pypi.org/project/uv-packsize/) | Inventories installed files and detects missing ones | Our snapshot comparison includes fresh-vs-incremental diffs, generated scripts, stale files, symlinks and directories |
| [pip #4625](https://github.com/pypa/pip/issues/4625) | Silent file overwrites/clashes (PyJWT vs jwt example) | `real-201` and `ws-101`/`ws-104` reproduce shared-file deletion on transitions |
| [pip #4670](https://github.com/pypa/pip/issues/4670), [#5784](https://github.com/pypa/pip/issues/5784), [#9110](https://github.com/pypa/pip/issues/9110) | Uninstall removes same-named scripts; entry-point lifecycle issues | `ws-102` (console script) and `ws-103` (`.data/scripts`) isolate shared generated-script deletion |
| [pip #14482](https://github.com/pypa/pip/issues/14482) | RECORD split on U+2028 can remove a file not in wheel | `ws-105` reproduces as upgrade transition with stale leftover + victim deletion; uv unaffected |
| [pip #13873](https://github.com/pypa/pip/issues/13873) / [#14050](https://github.com/pypa/pip/issues/14050) | Phantom RECORD entries survive and delete arbitrary files on uninstall | `ws-106` reproduces within a venv; uv unaffected |
| [uv #15357](https://github.com/astral-sh/uv/issues/15357), [#17645](https://github.com/astral-sh/uv/issues/17645), [#20907](https://github.com/astral-sh/uv/issues/20907) | Conflicting file/module warnings; shared files removed on sync; collision leftovers | Both uv collision failure kinds reproduce these; uv is clean on the two pip RECORD fixtures |
| [PyJWT #938](https://github.com/jpadilla/pyjwt/issues/938) | `jwt` namespace conflict with other packages | Real PyJWT + legacy jwt fixture reproduces missing shared `jwt` files after removing legacy jwt |

**Novelty assessment:** low-to-medium. All four failure mechanisms are
already reported publicly; this project contributes (a) an upgrade-path
equivalence harness that snapshots real venvs, (b) minimized deterministic
fixtures with a generic `materialize` command, (c) real PyJWT/jwt and OpenCV
controls, and (d) a resumable collision-bearing matrix that quantifies how
often transition failures occur on synthetic collisions. It does not claim
new bugs or undocumented findings.

**What this snapshot does not establish:**

- Behavior on other installer versions, Python versions, OSes, filesystems, or
  real-world package mixes.
- That pip's uninstall-then-install convention is the only possible sync
  semantics; pip-tools/PDM/uv project sync/other tools were not tested.
- Frequency of collisions in the real PyPI ecosystem; synthetic matrix
  scenarios intentionally overlap paths/scripts.
- Security impact of malformed RECORD rows: the phantom fixture only targets a
  venv-internal victim file; no outside-venv path traversal or exploit was
  attempted.
- Maintainer confirmation or upstream fixes; no upstream issue/PR was filed.

## 10. Minimized fixtures and reproduction

Synthetic fixtures are tiny deterministic wheels built in memory by
`WheelSpec`. To materialize one with locks and direct uv/pip instructions:

```bash
wheel-survivor materialize ws-104-coowned-data-removal --output-dir /tmp/ws-104
wheel-survivor show ws-104-coowned-data-removal
```

| Kind | Minimal fixture | Wheels | Fresh-only diff | Incremental-only diff |
|---|---|---|---:|---|
| co-owned data file | `ws-104-coowned-data-removal` | 2 | `site-packages/shared/file.txt` (uv + pip) | — |
| co-owned console script | `ws-102-shared-console-script-upgrade` | 3 | `bin/tool` (uv + pip) | — |
| co-owned data script | `ws-103-shared-data-script-removal` | 2 | `bin/shared-tool` (uv + pip) | — |
| pip U+2028 RECORD split | `ws-105-pip-record-u2028-upgrade` | 3 | `site-packages/b.txt` (pip) | `site-packages/pkg/a<U+2028>b.txt` (pip) |
| pip phantom RECORD | `ws-106-pip-phantom-record-upgrade` | 3 | `site-packages/victim_file.txt` (pip) | — |

Real-wheel fixtures need `experiments/fetch_real_wheels.py` (small) or `--all`:

```bash
uv sync --extra dev --extra installers
uv run python experiments/fetch_real_wheels.py --all
uv run python experiments/run_suite.py --output-dir reports --real all --fresh-matrix
```

Full evidence: [`corpus.json`](corpus.json),
[`results.json`](results.json),
[`failure-kinds.json`](failure-kinds.json),
[`matrix.json`](matrix.json), [`summary.csv`](summary.csv),
[`summary.md`](summary.md), [`../docs/methodology.md`](../docs/methodology.md).
