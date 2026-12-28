# Gate — wheel-survivor v0.1.0

Retro-gate for the existing public package under the workspace gate protocol
(`proposals/GATE_PROTOCOL.md`, "Note on earlier batches").
The criteria below are the local, measurable parts of the original proposal
plus the project's pre-existing local checks. External maintenance, upstream
issue/PR filing or merging, maintainer acceptance, users, stars, downloads, and
third-party adoption are **not** part of any success or kill criterion and are
not claimed. Thresholds are fixed here before retagging `v0.1.0` to the gated
commit and are **not** weakened from the original proposal or checked-in
analysis criteria. Observations live only in `reports/gate.json` and are
recomputed from checked-in rows, matrix rows, and fixture/kind definitions.

## Success criteria

| ID | Criterion | Threshold | Source |
|---|---|---|---|
| `S1_distinct_failure_kinds` | Distinct reproducible transition failures verified by real fresh-vs-incremental snapshot diffs: each declared kind's representative fixture/installer transition is a non-equivalent `transition_failure` whose `only_fresh` / `only_incremental` paths end with that kind's declared suffixes, has at least one observed expected-failure transition, and has no undeclared expected kind. | `>= 3` distinct verified failure kinds **and** all declared failure kinds verified (4 declared in this snapshot) | Original proposal: three distinct reproducible transition failures; `analysis.py` declared-kind checks |
| `S2_minimized_materializable_fixtures` | Every verified failure kind has a non-real, `failure`-tagged representative fixture with 1–4 deterministic synthetic wheels; `wheel-survivor materialize <fixture-id>` succeeds offline **twice** and produces byte-identical output trees containing exactly the expected wheels, `lockA.txt`, `lockB.txt`, and a `README.md` with uv/pip reproduction commands. | `>= 3` verified kinds and 100% coverage of verified kinds (`max 4` wheels each, 2 identical materializations) | Original proposal: minimized upstream-ready fixtures; `proposal_status()` minimized check |
| `S3_curated_suite_integrity` | Curated suite executes all fixtures on both pinned real installers with healthy results, recomputed from `reports/results.json` transition rows against checked-in fixture definitions: 14 fixtures (11 synthetic, 3 real) × uv `0.11.32` + pip `26.3.1` = 28 completed transitions; 7 clean controls (14 transitions) all `equivalent`; all 12 expected failure pairs observed, 0 missing, 0 unexpected, 0 undeclared kinds; 0 harness errors; every recorded command has `returncode == 0`; status/diff rows are self-consistent; installers available with pinned detected versions; checked-in summary/criteria/corpus/failure-kind aggregates match recomputation. | exact: 14 fixtures / 11 synthetic / 3 real, 28/28 transitions, 7/7 clean fixtures equivalent (14 transitions), 12/12 expected failure pairs, 0 missing, 0 unexpected, 0 harness errors, 0 non-zero commands, pinned uv `0.11.32` + pip `26.3.1` | Proposal harness + `analysis.py` curation criteria, not weakened |
| `S4_collision_matrix_health` | Complete deterministic collision-bearing matrix recomputed from `reports/matrix.json` rows against generated matrix fixtures: every configured scenario is collision-bearing, all rows match generated fixture IDs/templates/installers/indexes, status/diff/command rows are valid, and the matrix reports real transition failures rather than only equivalence. | complete matrix (`60` scenarios × uv+pip = `120/120` transitions), `>= 100` collision-bearing transitions completed, 100% scenarios collision-bearing, both installers exercised, 0 harness errors, 0 non-zero commands, `>= 1` transition failure, checked-in matrix summary/criteria match recomputation | Proposal success/kill qualification; `matrix.py` criteria, not weakened |

## Kill criteria

| ID | Kill criterion | Trigger rule |
|---|---|---|
| `K1_preserve_equivalence_100_collision_transitions` | "Current installers preserve equivalence across 100 collision-bearing transitions." | Evaluated only when `>= 100` collision-bearing transitions completed from valid matrix rows. Triggered iff evaluated **and** `transition_failures == 0` **and** `harness_errors == 0` (all equivalent). If the matrix is missing, malformed, tampered, or fewer than 100 collision-bearing transitions are evaluable, the kill criterion is **not cleared**: the gate fails closed (`gate_passed = false`). |

## Evidence inputs (SHA-256 hashed into `reports/gate.json`)

- `GATE.md` (this file)
- `reports/results.json` (curated transition rows, environment)
- `reports/matrix.json` (collision-bearing matrix rows)
- `reports/failure-kinds.json` (declared kinds/verification claims, cross-checked)
- `reports/corpus.json` (fixture manifests, cross-checked)
- `reports/summary.csv`, `reports/summary.md` (generated snapshot companions)
- `src/wheel_survivor/fixtures.py`, `kinds.py`, `matrix.py`, `versions.py`
  (authoritative fixture/kind/matrix/pin definitions used for recomputation)

## Recomputation and fail-closed rules

Run `python experiments/check_gate.py` to recompute observations from the raw
transition/matrix rows and fixture/kind definitions (never from hardcoded
expected outcomes or trusted `criteria.success` booleans) and write
`reports/gate.json`. Run `python experiments/check_gate.py --check` for CI
freshness: it recomputes in memory, requires `reports/gate.json` to match the
recomputed criteria/kills/flags/hashes exactly, and requires `gate_passed` to
be true.

`reports/gate.json` contains:

- `criteria`: per-criterion `{id, description, threshold, observed, passed}`;
- `kills`: per-kill `{id, description, observed, triggered, evaluated}`;
- `flags`: evidence presence/parseability, row validity, checked-in aggregate
  consistency, materialization determinism, and kill evaluation status;
- `evidence_hashes`: SHA-256 of every evidence input above;
- `all_success_passed`, `kill_triggered`, `fail_closed`, `gate_passed`, and
  `failure_reasons`.

Fail-closed behavior: missing, unreadable, malformed, stale, or tampered
evidence; non-zero command return codes; harness errors; unpinned installers;
row/diff/command inconsistencies; mismatches between raw rows and checked-in
summary/criteria/proposal/corpus/failure-kind aggregates; non-deterministic
fixture materialization; an unevaluated kill criterion; or any failed success
criterion forces `gate_passed = false`, a non-zero exit status, and no
release/tag action. A kill trigger forces `gate_passed = false` as well.
