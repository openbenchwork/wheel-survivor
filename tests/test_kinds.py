from __future__ import annotations

from wheel_survivor.fixtures import curated_fixtures
from wheel_survivor.kinds import (
    KNOWN_REPORT,
    RELATED_PRIOR_ART,
    STATUSES,
    failure_kinds,
    kind_by_id,
)


def test_failure_kinds_manifest_counts_and_metadata():
    kinds = failure_kinds()
    assert len(kinds) == 4
    assert len({kind.id for kind in kinds}) == 4
    assert [kind.id for kind in kinds] == [
        "coowned-data-file-deleted",
        "coowned-generated-script-deleted",
        "pip-record-line-separator-split",
        "pip-phantom-record-entry",
    ]
    assert {kind.status for kind in kinds} <= set(STATUSES)
    for kind in kinds:
        assert kind.title and kind.description and kind.notes
        assert kind.references
        assert all(ref.startswith("https://") for ref in kind.references)
        assert kind.representative_installer in ("uv", "pip")
        assert set(kind.affected_installers) <= {"uv", "pip"}
        assert kind.expected_only_fresh_suffixes or kind.expected_only_incremental_suffixes
        assert kind_by_id(kind.id) == kind
    assert kind_by_id("missing") is None


def test_failure_kind_representatives_and_affected_installers_align_with_fixtures():
    fixtures = {item.id: item for item in curated_fixtures()}
    for kind in failure_kinds():
        fixture = fixtures[kind.representative_fixture]
        assert not fixture.is_real
        assert "failure" in fixture.tags
        assert len(fixture.wheels) <= 4
        assert fixture.expected_failure_for(kind.representative_installer) == kind.id
        for installer in kind.affected_installers:
            pairs = [
                item
                for item in curated_fixtures()
                if item.expected_failure_for(installer) == kind.id
            ]
            assert pairs, (kind.id, installer)


def test_known_prior_art_references_present():
    kinds = {kind.id: kind for kind in failure_kinds()}
    assert kinds["coowned-data-file-deleted"].status == KNOWN_REPORT
    assert any("pypa/pip/issues/4625" in ref for ref in kinds["coowned-data-file-deleted"].references)
    assert any("astral-sh/uv/issues/17645" in ref for ref in kinds["coowned-data-file-deleted"].references)
    assert any("pypa/pip/issues/4670" in ref for ref in kinds["coowned-generated-script-deleted"].references)
    assert any("pypa/pip/issues/14482" in ref for ref in kinds["pip-record-line-separator-split"].references)
    assert any("pypa/pip/issues/13873" in ref for ref in kinds["pip-phantom-record-entry"].references)
    assert RELATED_PRIOR_ART in STATUSES
