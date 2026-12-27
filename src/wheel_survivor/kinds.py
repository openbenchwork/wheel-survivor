"""Declared transition-failure kinds and their prior-art statuses."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

KNOWN_REPORT = "known_report"
RELATED_PRIOR_ART = "related_prior_art"
STATUSES = (KNOWN_REPORT, RELATED_PRIOR_ART)

STATUS_DESCRIPTIONS = {
    KNOWN_REPORT: "A public issue or PR already describes the observed failure mechanism.",
    RELATED_PRIOR_ART: "Related public reports cover the surrounding mechanism, but not this exact fixture/installer.",
}

PIP_4625 = "https://github.com/pypa/pip/issues/4625"
PIP_4670 = "https://github.com/pypa/pip/issues/4670"
PIP_5784 = "https://github.com/pypa/pip/issues/5784"
PIP_9110 = "https://github.com/pypa/pip/issues/9110"
PIP_13873 = "https://github.com/pypa/pip/issues/13873"
PIP_14050 = "https://github.com/pypa/pip/issues/14050"
PIP_14482 = "https://github.com/pypa/pip/issues/14482"
UV_15357 = "https://github.com/astral-sh/uv/issues/15357"
UV_17645 = "https://github.com/astral-sh/uv/issues/17645"
UV_20907 = "https://github.com/astral-sh/uv/issues/20907"
PYJWT_938 = "https://github.com/jpadilla/pyjwt/issues/938"
WHEELPATHS = "https://pypi.org/project/wheelpaths/"
UV_PACKSIZE = "https://pypi.org/project/uv-packsize/"


@dataclass(frozen=True)
class FailureKind:
    id: str
    title: str
    description: str
    affected_installers: tuple[str, ...]
    status: str
    references: tuple[str, ...]
    notes: str
    representative_fixture: str
    representative_installer: str
    expected_only_fresh_suffixes: tuple[str, ...] = ()
    expected_only_incremental_suffixes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(f"{self.id}: invalid status {self.status!r}")
        if not self.references:
            raise ValueError(f"{self.id}: references are required")
        if not self.expected_only_fresh_suffixes and not self.expected_only_incremental_suffixes:
            raise ValueError(f"{self.id}: expected diff suffix checks are required")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "affected_installers": list(self.affected_installers),
            "status": self.status,
            "references": list(self.references),
            "notes": self.notes,
            "representative_fixture": self.representative_fixture,
            "representative_installer": self.representative_installer,
            "expected_only_fresh_suffixes": list(self.expected_only_fresh_suffixes),
            "expected_only_incremental_suffixes": list(
                self.expected_only_incremental_suffixes
            ),
        }


def failure_kinds() -> list[FailureKind]:
    return [
        FailureKind(
            id="coowned-data-file-deleted",
            title="Uninstall deletes a data file still owned by another installed distribution",
            description=(
                "Two distributions claim the same installed data path. When one "
                "distribution is removed or upgraded without that file, its RECORD "
                "uninstall deletes the path even though the other distribution "
                "remains installed and still lists the path in its RECORD. A fresh "
                "environment with the final lock keeps the surviving owner's copy."
            ),
            affected_installers=("uv", "pip"),
            status=KNOWN_REPORT,
            references=(PIP_4625, UV_15357, UV_17645, UV_20907, PYJWT_938, WHEELPATHS),
            notes=(
                "Prior art is explicit: pip #4625 (open since 2017) documents "
                "overwritten/conflicting files (using jwt vs PyJWT as its example), "
                "uv #15357 tracks conflicting-file/module warnings, and uv #17645 "
                "shows conflicting-file deletion corrupting an environment on sync. "
                "Our synthetic ws-104 is a minimal owner-removal reproducer; "
                "real-201 reproduces it with PyJWT 2.15.1 and legacy jwt 1.4.0. "
                "No new-undocumented claim is made."
            ),
            representative_fixture="ws-104-coowned-data-removal",
            representative_installer="uv",
            expected_only_fresh_suffixes=("site-packages/shared/file.txt",),
        ),
        FailureKind(
            id="coowned-generated-script-deleted",
            title="Uninstall deletes a generated console/data script still owned by another distribution",
            description=(
                "Two installed distributions provide the same script path (console "
                "script entry point or wheel .data/scripts file). Removing or "
                "upgrading one distribution away from that script deletes the "
                "surviving distribution's generated launcher too, while a fresh "
                "install of the final lock still contains it."
            ),
            affected_installers=("uv", "pip"),
            status=KNOWN_REPORT,
            references=(PIP_4670, PIP_5784, PIP_9110, UV_15357),
            notes=(
                "pip #4670 (open) documents uninstall removing same-named scripts, "
                "and #5784/#9110 cover entry-point removal lifecycle issues; "
                "uv #15357 tracks conflicting installed paths more generally. "
                "ws-102 (console_scripts) and ws-103 (.data/scripts) isolate the "
                "script form of the co-owned deletion. Prior art, not a new "
                "undocumented claim."
            ),
            representative_fixture="ws-102-shared-console-script-upgrade",
            representative_installer="uv",
            expected_only_fresh_suffixes=("bin/tool",),
        ),
        FailureKind(
            id="pip-record-line-separator-split",
            title="pip splits a wheel RECORD row on U+2028, deleting an unrelated path and leaving its own file behind",
            description=(
                "A wheel contains a file whose path includes U+2028 (LINE "
                "SEPARATOR). pip reads RECORD with text.splitlines(), splitting "
                "the row into two entries. On upgrade uninstall, pip deletes the "
                "unrelated second path (owned by another distribution) and fails "
                "to delete the original U+2028 file. Fresh install has the victim "
                "file; incremental environment does not and keeps the stale file."
            ),
            affected_installers=("pip",),
            status=KNOWN_REPORT,
            references=(PIP_14482,),
            notes=(
                "Exact reproduction of pip #14482 (open, reported 2026-12-04), "
                "framed as an upgrade transition: weird 1.0 -> 2.0 drops the "
                "U+2028 path while victim 1.0 keeps b.txt. uv 0.11.32 preserves "
                "equivalence on ws-105."
            ),
            representative_fixture="ws-105-pip-record-u2028-upgrade",
            representative_installer="pip",
            expected_only_fresh_suffixes=("site-packages/b.txt",),
            expected_only_incremental_suffixes=("pkg/a\u2028b.txt",),
        ),
        FailureKind(
            id="pip-phantom-record-entry",
            title="pip preserves a RECORD-only phantom row and deletes another package's file on uninstall",
            description=(
                "A wheel ships a RECORD row for a path that is not in the wheel "
                "archive. pip preserves that row in the installed RECORD. When "
                "the distribution is upgraded away from that RECORD row, pip "
                "uninstalls the path from RECORD, deleting a file installed by "
                "another distribution. Fresh install keeps the victim file."
            ),
            affected_installers=("pip",),
            status=KNOWN_REPORT,
            references=(PIP_13873, PIP_14050),
            notes=(
                "Reproduces pip #13873 (open, 2026-03-27; duplicate #14050) in a "
                "venv-contained victim-file form: phantom 1.0 -> 2.0 uninstall "
                "deletes victim_file.txt owned by victim10 1.0. uv 0.11.32 "
                "preserves equivalence on ws-106. No path outside the virtualenv "
                "is targeted."
            ),
            representative_fixture="ws-106-pip-phantom-record-upgrade",
            representative_installer="pip",
            expected_only_fresh_suffixes=("site-packages/victim_file.txt",),
        ),
    ]


def kind_by_id(kind_id: str) -> FailureKind | None:
    return next((item for item in failure_kinds() if item.id == kind_id), None)
