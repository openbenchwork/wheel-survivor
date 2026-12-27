from __future__ import annotations

import json

import pytest

from wheel_survivor.fixtures import (
    REAL_MODES,
    collision_summary,
    curated_fixtures,
    fixture_by_id,
    select_fixtures,
    validate_curated_fixtures,
)
from wheel_survivor.kinds import failure_kinds
from wheel_survivor.matrix import MATRIX_TEMPLATES, matrix_fixtures
from wheel_survivor.real_wheels import REAL_WHEELS, wheels_for_tier


def test_curated_fixture_manifest_and_validation():
    validate_curated_fixtures()
    fixtures = curated_fixtures()
    assert len(fixtures) == 14
    assert sum(1 for item in fixtures if item.is_real) == 3
    assert sum(1 for item in fixtures if "control" in item.tags) == 7
    assert sum(1 for item in fixtures if "failure" in item.tags) == 7
    ids = [item.id for item in fixtures]
    assert len(set(ids)) == len(ids)
    assert fixture_by_id("ws-104-coowned-data-removal") is not None
    assert fixture_by_id("missing") is None
    payload = fixture_by_id("ws-104-coowned-data-removal").to_dict()
    assert payload["id"] == "ws-104-coowned-data-removal"
    assert payload["kind"] == "synthetic"
    assert payload["expected_failures"] == [
        {"installer": "uv", "kind": "coowned-data-file-deleted"},
        {"installer": "pip", "kind": "coowned-data-file-deleted"},
    ]
    assert payload["lock_a"] == [
        {"name": "owner", "version": "1.0"},
        {"name": "other", "version": "1.0"},
    ]
    assert len(payload["wheels"]) == 2
    assert payload["collisions"]
    json.dumps(payload)


def test_fixture_expected_kinds_exist_and_cover_all_kinds():
    fixtures = curated_fixtures()
    kinds = {kind.id for kind in failure_kinds()}
    expected = {
        kind_id
        for fixture in fixtures
        for _installer, kind_id in fixture.expected_failures
    }
    assert expected == kinds
    for fixture in fixtures:
        for installer, kind_id in fixture.expected_failures:
            assert installer in ("uv", "pip")
            assert kind_id in kinds
        if "control" in fixture.tags:
            assert not fixture.expected_failures


def test_real_fixture_wheels_and_locks_are_declared():
    small_names = {wheel.filename for wheel in wheels_for_tier("small")}
    opencv_names = {wheel.filename for wheel in wheels_for_tier("opencv")}
    assert small_names and opencv_names
    assert len(REAL_WHEELS) == 9
    for wheel in REAL_WHEELS:
        assert wheel.url.startswith("https://files.pythonhosted.org/")
        assert len(wheel.sha256) == 64
        assert wheel.size > 0
    real = [item for item in curated_fixtures() if item.is_real]
    known = {wheel.filename for wheel in REAL_WHEELS}
    for fixture in real:
        assert set(fixture.real_wheels) <= known
        assert fixture.real_tier in ("small", "opencv")
        if fixture.real_tier == "small":
            assert set(fixture.real_wheels) <= small_names
        else:
            assert set(fixture.real_wheels) <= opencv_names


def test_select_fixtures_modes(tmp_path):
    assert REAL_MODES == ("auto", "none", "small", "all")
    with pytest.raises(ValueError):
        select_fixtures(real_mode="bogus")
    none, skipped = select_fixtures(real_mode="none")
    assert len(none) == 11
    assert all(not item.is_real for item in none)
    assert skipped == []

    small, skipped = select_fixtures(real_mode="small")
    assert len(small) == 13
    assert sum(1 for item in small if item.is_real) == 2
    assert skipped == []

    all_fixtures, skipped = select_fixtures(real_mode="all")
    assert len(all_fixtures) == 14
    assert skipped == []

    auto_missing, skipped = select_fixtures(real_mode="auto", real_wheelhouse=tmp_path)
    assert len(auto_missing) == 11
    assert {item["fixture_id"] for item in skipped} == {
        "real-201-pyjwt-legacy-jwt-remove",
        "real-202-pyjwt-upgrade",
        "real-203-opencv-variant-switch",
    }

    # Presence of one real wheel path is not enough; all required wheels needed.
    small_wheel = wheels_for_tier("small")[0]
    (tmp_path / small_wheel.filename).write_bytes(b"placeholder")
    auto_partial, skipped = select_fixtures(
        real_mode="auto", real_wheelhouse=tmp_path
    )
    assert len(auto_partial) == 11
    assert len(skipped) == 3


def test_collision_summary_for_synthetic_and_real_fixtures():
    ws101 = fixture_by_id("ws-101-coowned-data-upgrade")
    collisions = collision_summary(ws101)
    assert len(collisions) == 1
    assert collisions[0]["lock"] == "lock_a"
    assert collisions[0]["path"] == "shared/data.txt"
    assert sorted(collisions[0]["owners"]) == ["alpha==1.0", "beta==1.0"]
    assert ws101.to_dict()["collisions"] == collisions

    ws102 = fixture_by_id("ws-102-shared-console-script-upgrade")
    assert any(item["path"] == "bin/tool" for item in collision_summary(ws102))
    ws005 = fixture_by_id("ws-005-benign-remove-all-shared-owners")
    assert collision_summary(ws005)
    assert collision_summary(fixture_by_id("real-203-opencv-variant-switch")) == []


def test_matrix_fixtures_are_deterministic_collision_bearing_and_cover_templates():
    first = matrix_fixtures(10)
    second = matrix_fixtures(10)
    assert [item.to_dict(include_wheels=False) for item in first] == [
        item.to_dict(include_wheels=False) for item in second
    ]
    assert len(first) == 10
    assert [tag for item in first for tag in item.tags if tag in MATRIX_TEMPLATES] == list(
        MATRIX_TEMPLATES
    )
    for fixture in first:
        assert collision_summary(fixture), fixture.id
        assert "matrix" in fixture.tags
        assert not fixture.expected_failures
    large = matrix_fixtures(60)
    assert len(large) == 60
    assert len({item.id for item in large}) == 60
    assert all(collision_summary(item) for item in large)
    assert len(matrix_fixtures(0)) == 0
    with pytest.raises(ValueError):
        matrix_fixtures(-1)
