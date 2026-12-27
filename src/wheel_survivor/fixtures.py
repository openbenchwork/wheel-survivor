"""Curated upgrade-path fixtures (synthetic minimal wheels + pinned real wheels)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

from .real_wheels import REAL_WHEELS_BY_FILENAME, missing_real_wheels
from .wheels import (
    WheelSpec,
    make_wheel_spec,
    normalize_dist_name,
)

REAL_MODES = ("auto", "none", "small", "all")


@dataclass(frozen=True)
class Fixture:
    id: str
    title: str
    description: str
    tags: tuple[str, ...]
    lock_a: tuple[tuple[str, str], ...]
    lock_b: tuple[tuple[str, str], ...]
    wheels: tuple[WheelSpec, ...] = ()
    real_wheels: tuple[str, ...] = ()
    real_tier: str | None = None
    expected_failures: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not self.id or not self.lock_a or not self.lock_b:
            raise ValueError(f"fixture {self.id!r}: id and both locks are required")
        if self.wheels and self.real_wheels:
            raise ValueError(f"{self.id}: fixture cannot mix synthetic and real wheels")
        if self.real_wheels and self.real_tier not in ("small", "opencv"):
            raise ValueError(f"{self.id}: real fixture must declare real_tier")
        if not self.wheels and not self.real_wheels:
            raise ValueError(f"{self.id}: fixture requires wheels")
        known_installers = {item[0] for item in self.expected_failures}
        if not known_installers <= {"uv", "pip"}:
            raise ValueError(f"{self.id}: unknown installer in expected_failures")
        if len({item[0] for item in self.expected_failures}) != len(
            self.expected_failures
        ):
            raise ValueError(f"{self.id}: duplicate installer in expected_failures")
        for wheel in self.real_wheels:
            if wheel not in REAL_WHEELS_BY_FILENAME:
                raise ValueError(f"{self.id}: unknown real wheel {wheel}")

    @property
    def is_real(self) -> bool:
        return bool(self.real_wheels)

    def expected_failure_for(self, installer: str) -> str | None:
        for name, kind_id in self.expected_failures:
            if name == installer:
                return kind_id
        return None

    def expected_installers(self) -> dict[str, str]:
        return dict(self.expected_failures)

    def wheel_for(self, name: str, version: str) -> WheelSpec | None:
        key = normalize_dist_name(name)
        for spec in self.wheels:
            if normalize_dist_name(spec.name) == key and spec.version == version:
                return spec
        return None

    def to_dict(self, *, include_wheels: bool = True) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "tags": list(self.tags),
            "kind": "real" if self.is_real else "synthetic",
            "lock_a": [{"name": name, "version": version} for name, version in self.lock_a],
            "lock_b": [{"name": name, "version": version} for name, version in self.lock_b],
            "expected_failures": [
                {"installer": installer, "kind": kind_id}
                for installer, kind_id in self.expected_failures
            ],
            "real_tier": self.real_tier,
            "real_wheels": list(self.real_wheels),
            "collisions": collision_summary(self),
        }
        if include_wheels:
            payload["wheels"] = [spec.to_dict() for spec in self.wheels]
            payload["real_wheel_manifest"] = [
                REAL_WHEELS_BY_FILENAME[name].to_dict() for name in self.real_wheels
            ]
        return payload


def _spec(
    name: str,
    version: str,
    files: dict[str, str | bytes],
    *,
    entry_points: dict[str, str] | None = None,
    record_extra_rows: Sequence[str] | None = None,
) -> WheelSpec:
    return make_wheel_spec(
        name,
        version,
        files,
        entry_points=entry_points,
        record_extra_rows=record_extra_rows,
    )


def _pkg_init(name: str, marker: str) -> dict[str, str]:
    return {f"{name}/__init__.py": f"MARKER = {marker!r}\n"}


def _pins(items: Iterable[tuple[str, str]]) -> tuple[tuple[str, str], ...]:
    return tuple((name, version) for name, version in items)


def _synthetic_fixtures() -> list[Fixture]:
    fixtures: list[Fixture] = []

    # --------------------------------------------------------------- controls
    fixtures.append(
        Fixture(
            id="ws-001-benign-upgrade",
            title="Single-package upgrade replaces files and console script",
            description=(
                "Upgrade benign 1.0 -> 2.0 with removed/added/changed files and a "
                "changed console entry point."
            ),
            tags=("control", "upgrade"),
            lock_a=_pins([("benign", "1.0")]),
            lock_b=_pins([("benign", "2.0")]),
            wheels=(
                _spec(
                    "benign",
                    "1.0",
                    {
                        "benign/__init__.py": "VERSION = '1.0'\n",
                        "benign/old.txt": "old\n",
                        "benign/changed.txt": "one\n",
                    },
                    entry_points={"benign-cli": "benign:main"},
                ),
                _spec(
                    "benign",
                    "2.0",
                    {
                        "benign/__init__.py": "VERSION = '2.0'\n",
                        "benign/changed.txt": "two\n",
                        "benign/new.txt": "new\n",
                    },
                    entry_points={"benign-cli": "benign:main2"},
                ),
            ),
        )
    )
    fixtures.append(
        Fixture(
            id="ws-002-benign-replace-package",
            title="Replace one distribution with a differently named distribution",
            description="Lock A contains oldpkg; lock B replaces it with newpkg.",
            tags=("control", "replace"),
            lock_a=_pins([("oldpkg", "1.0")]),
            lock_b=_pins([("newpkg", "1.0")]),
            wheels=(
                _spec("oldpkg", "1.0", _pkg_init("oldpkg", "old")),
                _spec(
                    "newpkg",
                    "1.0",
                    _pkg_init("newpkg", "new"),
                    entry_points={"newpkg-cli": "newpkg:main"},
                ),
            ),
        )
    )
    fixtures.append(
        Fixture(
            id="ws-003-benign-data-script-update",
            title="Upgrade updates a .data/scripts file",
            description="datascript 1.0 -> 2.0 changes its wheel .data/scripts payload.",
            tags=("control", "upgrade", "script"),
            lock_a=_pins([("datascript", "1.0")]),
            lock_b=_pins([("datascript", "2.0")]),
            wheels=(
                _spec(
                    "datascript",
                    "1.0",
                    {
                        **_pkg_init("datascript", "one"),
                        "datascript-1.0.data/scripts/dtool": "#!/bin/sh\necho one\n",
                    },
                ),
                _spec(
                    "datascript",
                    "2.0",
                    {
                        **_pkg_init("datascript", "two"),
                        "datascript-2.0.data/scripts/dtool": "#!/bin/sh\necho two\n",
                    },
                ),
            ),
        )
    )
    fixtures.append(
        Fixture(
            id="ws-004-benign-handoff-shared-file",
            title="Remove old owner and upgrade another package to supply its path",
            description=(
                "leave 1.0 supplies shared/swap.txt; lock B removes leave and upgrades "
                "join 1.0 -> 2.0 so join 2.0 supplies shared/swap.txt."
            ),
            tags=("control", "collision", "handoff"),
            lock_a=_pins([("join", "1.0"), ("leave", "1.0")]),
            lock_b=_pins([("join", "2.0")]),
            wheels=(
                _spec("join", "1.0", _pkg_init("join", "join-1")),
                _spec(
                    "join",
                    "2.0",
                    {
                        **_pkg_init("join", "join-2"),
                        "shared/swap.txt": "join-new\n",
                    },
                ),
                _spec(
                    "leave",
                    "1.0",
                    {
                        **_pkg_init("leave", "leave-1"),
                        "shared/swap.txt": "leave-old\n",
                    },
                ),
            ),
        )
    )
    fixtures.append(
        Fixture(
            id="ws-005-benign-remove-all-shared-owners",
            title="Upgrade removes every owner of a shared path",
            description=(
                "alpha 1.0 and beta 1.0 both supply shared/both-gone.txt; alpha 2.0 "
                "and beta 2.0 both drop it, so neither fresh nor incremental needs it."
            ),
            tags=("control", "collision", "upgrade"),
            lock_a=_pins([("alpha", "1.0"), ("beta", "1.0")]),
            lock_b=_pins([("alpha", "2.0"), ("beta", "2.0")]),
            wheels=(
                _spec(
                    "alpha",
                    "1.0",
                    {**_pkg_init("alpha", "a1"), "shared/both-gone.txt": "alpha\n"},
                ),
                _spec("alpha", "2.0", _pkg_init("alpha", "a2")),
                _spec(
                    "beta",
                    "1.0",
                    {**_pkg_init("beta", "b1"), "shared/both-gone.txt": "beta\n"},
                ),
                _spec("beta", "2.0", _pkg_init("beta", "b2")),
            ),
        )
    )

    # -------------------------------------------------- declared transition failures
    fixtures.append(
        Fixture(
            id="ws-101-coowned-data-upgrade",
            title="Shared data file disappears when one owner upgrades and drops it",
            description=(
                "alpha 1.0 and beta 1.0 both ship shared/data.txt; beta stays 1.0 "
                "while alpha upgrades to 2.0 without shared/data.txt. Fresh B has "
                "beta's copy; incremental sync loses it."
            ),
            tags=("failure", "collision", "data-file"),
            lock_a=_pins([("alpha", "1.0"), ("beta", "1.0")]),
            lock_b=_pins([("alpha", "2.0"), ("beta", "1.0")]),
            wheels=(
                _spec(
                    "alpha",
                    "1.0",
                    {**_pkg_init("alpha", "a1"), "shared/data.txt": "alpha-v1\n"},
                ),
                _spec("alpha", "2.0", _pkg_init("alpha", "a2")),
                _spec(
                    "beta",
                    "1.0",
                    {**_pkg_init("beta", "b1"), "shared/data.txt": "beta-v1\n"},
                ),
            ),
            expected_failures=(
                ("uv", "coowned-data-file-deleted"),
                ("pip", "coowned-data-file-deleted"),
            ),
        )
    )
    fixtures.append(
        Fixture(
            id="ws-102-shared-console-script-upgrade",
            title="Shared console script disappears when one provider drops its entry point",
            description=(
                "scripter 1.0 and scripter2 1.0 both declare console script 'tool'; "
                "scripter upgrades to 2.0 without the entry point while scripter2 "
                "stays. Fresh B has bin/tool from scripter2; incremental sync loses it."
            ),
            tags=("failure", "collision", "script"),
            lock_a=_pins([("scripter", "1.0"), ("scripter2", "1.0")]),
            lock_b=_pins([("scripter", "2.0"), ("scripter2", "1.0")]),
            wheels=(
                _spec(
                    "scripter",
                    "1.0",
                    _pkg_init("scripter", "s1"),
                    entry_points={"tool": "scripter:main"},
                ),
                _spec("scripter", "2.0", _pkg_init("scripter", "s2")),
                _spec(
                    "scripter2",
                    "1.0",
                    _pkg_init("scripter2", "t1"),
                    entry_points={"tool": "scripter2:main"},
                ),
            ),
            expected_failures=(
                ("uv", "coowned-generated-script-deleted"),
                ("pip", "coowned-generated-script-deleted"),
            ),
        )
    )
    fixtures.append(
        Fixture(
            id="ws-103-shared-data-script-removal",
            title="Shared .data/scripts file disappears when one provider is removed",
            description=(
                "dataa 1.0 and datab 1.0 both ship .data/scripts/shared-tool; lock B "
                "removes dataa while datab remains."
            ),
            tags=("failure", "collision", "script", "removal"),
            lock_a=_pins([("dataa", "1.0"), ("datab", "1.0")]),
            lock_b=_pins([("datab", "1.0")]),
            wheels=(
                _spec(
                    "dataa",
                    "1.0",
                    {
                        **_pkg_init("dataa", "a"),
                        "dataa-1.0.data/scripts/shared-tool": "#!/bin/sh\necho a\n",
                    },
                ),
                _spec(
                    "datab",
                    "1.0",
                    {
                        **_pkg_init("datab", "b"),
                        "datab-1.0.data/scripts/shared-tool": "#!/bin/sh\necho b\n",
                    },
                ),
            ),
            expected_failures=(
                ("uv", "coowned-generated-script-deleted"),
                ("pip", "coowned-generated-script-deleted"),
            ),
        )
    )
    fixtures.append(
        Fixture(
            id="ws-104-coowned-data-removal",
            title="Minimal shared data file disappears when one owner is removed",
            description=(
                "owner 1.0 and other 1.0 both ship shared/file.txt; lock B removes "
                "owner and keeps other. This is the smallest data-file reproducer."
            ),
            tags=("failure", "collision", "data-file", "minimal"),
            lock_a=_pins([("owner", "1.0"), ("other", "1.0")]),
            lock_b=_pins([("other", "1.0")]),
            wheels=(
                _spec(
                    "owner",
                    "1.0",
                    {**_pkg_init("owner", "o"), "shared/file.txt": "owner\n"},
                ),
                _spec(
                    "other",
                    "1.0",
                    {**_pkg_init("other", "t"), "shared/file.txt": "other\n"},
                ),
            ),
            expected_failures=(
                ("uv", "coowned-data-file-deleted"),
                ("pip", "coowned-data-file-deleted"),
            ),
        )
    )
    fixtures.append(
        Fixture(
            id="ws-105-pip-record-u2028-upgrade",
            title="pip RECORD split on U+2028 deletes an unrelated file during upgrade",
            description=(
                "weird 1.0 contains pkg/a<U+2028>b.txt; victim 1.0 owns b.txt. Lock B "
                "upgrades weird to 2.0 without that file while victim stays. pip's "
                "uninstall splits the old RECORD row and deletes victim's b.txt."
            ),
            tags=("failure", "record-parsing", "pip-only"),
            lock_a=_pins([("weird", "1.0"), ("victim", "1.0")]),
            lock_b=_pins([("weird", "2.0"), ("victim", "1.0")]),
            wheels=(
                _spec(
                    "weird",
                    "1.0",
                    {
                        **_pkg_init("weird", "w1"),
                        "pkg/a\u2028b.txt": "weird-old\n",
                    },
                ),
                _spec("weird", "2.0", _pkg_init("weird", "w2")),
                _spec(
                    "victim",
                    "1.0",
                    {**_pkg_init("victim", "v"), "b.txt": "victim-top\n"},
                ),
            ),
            expected_failures=(("pip", "pip-record-line-separator-split"),),
        )
    )
    fixtures.append(
        Fixture(
            id="ws-106-pip-phantom-record-upgrade",
            title="pip phantom RECORD row deletes another package's file during upgrade",
            description=(
                "phantom 1.0 ships a RECORD-only row for victim_file.txt (not in the "
                "wheel archive); victim10 1.0 actually installs victim_file.txt. "
                "Upgrading phantom to 2.0 makes pip uninstall 1.0 and delete the "
                "victim's file."
            ),
            tags=("failure", "record-parsing", "pip-only"),
            lock_a=_pins([("victim10", "1.0"), ("phantom", "1.0")]),
            lock_b=_pins([("victim10", "1.0"), ("phantom", "2.0")]),
            wheels=(
                _spec(
                    "victim10",
                    "1.0",
                    {
                        **_pkg_init("victim10", "v"),
                        "victim_file.txt": "victim-data\n",
                    },
                ),
                _spec(
                    "phantom",
                    "1.0",
                    _pkg_init("phantom", "p1"),
                    record_extra_rows=("victim_file.txt,,",),
                ),
                _spec("phantom", "2.0", _pkg_init("phantom", "p2")),
            ),
            expected_failures=(("pip", "pip-phantom-record-entry"),),
        )
    )
    return fixtures


def _real_fixtures() -> list[Fixture]:
    small_pyjwt_legacy = (
        "pyjwt-2.15.1-py3-none-any.whl",
        "jwt-1.4.0-py3-none-any.whl",
        "cryptography-51.0.1-cp311-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
        "cffi-2.1.1-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
        "pycparser-3.12-py3-none-any.whl",
    )
    crypto_pins = (
        ("cryptography", "51.0.1"),
        ("cffi", "2.1.1"),
        ("pycparser", "3.12"),
    )
    opencv_pins = (("numpy", "2.5.5"),)
    return [
        Fixture(
            id="real-201-pyjwt-legacy-jwt-remove",
            title="Real PyJWT files disappear when legacy jwt distribution is removed",
            description=(
                "PyJWT 2.15.1 and legacy jwt 1.4.0 share jwt/__init__.py, "
                "jwt/exceptions.py, jwt/py.typed and jwt/utils.py. Lock B removes "
                "the legacy jwt distribution while keeping PyJWT and its crypto "
                "dependencies."
            ),
            tags=("failure", "real-wheel", "collision", "data-file"),
            lock_a=_pins([("PyJWT", "2.15.1"), ("jwt", "1.4.0"), *crypto_pins]),
            lock_b=_pins([("PyJWT", "2.15.1"), *crypto_pins]),
            real_wheels=small_pyjwt_legacy,
            real_tier="small",
            expected_failures=(
                ("uv", "coowned-data-file-deleted"),
                ("pip", "coowned-data-file-deleted"),
            ),
        ),
        Fixture(
            id="real-202-pyjwt-upgrade",
            title="Real PyJWT 1.7.1 -> 2.15.1 upgrade stays equivalent",
            description=(
                "Single-distribution real wheel upgrade with removed, changed and "
                "added jwt files; fresh 2.15.1 and upgraded 1.7.1 -> 2.15.1 match."
            ),
            tags=("control", "real-wheel", "upgrade"),
            lock_a=_pins([("PyJWT", "1.7.1")]),
            lock_b=_pins([("PyJWT", "2.15.1")]),
            real_wheels=(
                "PyJWT-1.7.1-py2.py3-none-any.whl",
                "pyjwt-2.15.1-py3-none-any.whl",
            ),
            real_tier="small",
        ),
        Fixture(
            id="real-203-opencv-variant-switch",
            title="Real OpenCV Python -> headless variant switch stays equivalent",
            description=(
                "opencv-python 5.1.0.95 + numpy 2.5.5 is replaced by "
                "opencv-python-headless 5.1.0.95 + the same numpy; fresh headless "
                "and incremental switch match file-for-file."
            ),
            tags=("control", "real-wheel", "collision", "variant-switch"),
            lock_a=_pins([("opencv-python", "5.1.0.95"), *opencv_pins]),
            lock_b=_pins([("opencv-python-headless", "5.1.0.95"), *opencv_pins]),
            real_wheels=(
                "opencv_python-5.1.0.95-cp37-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
                "opencv_python_headless-5.1.0.95-cp37-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
                "numpy-2.5.5-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl",
            ),
            real_tier="opencv",
        ),
    ]


_CURATED: tuple[Fixture, ...] | None = None


def curated_fixtures() -> tuple[Fixture, ...]:
    global _CURATED
    if _CURATED is None:
        fixtures = tuple(_synthetic_fixtures() + _real_fixtures())
        _CURATED = fixtures
    return _CURATED


def fixture_by_id(fixture_id: str) -> Fixture | None:
    return next((item for item in curated_fixtures() if item.id == fixture_id), None)


def select_fixtures(
    *,
    real_mode: str = "auto",
    real_wheelhouse: Path | str | None = None,
    fixtures: Sequence[Fixture] | None = None,
) -> tuple[list[Fixture], list[dict[str, Any]]]:
    """Select curated fixtures for a real-wheel mode.

    ``auto`` includes a real fixture only when all its wheel files exist in
    ``real_wheelhouse`` and reports skipped fixtures. Explicit ``small``/``all``
    include the requested tiers unconditionally (missing wheels become harness
    errors during evaluation). ``none`` excludes all real fixtures.
    """

    if real_mode not in REAL_MODES:
        raise ValueError(f"unknown real mode {real_mode!r}; expected one of {REAL_MODES}")
    source = list(fixtures) if fixtures is not None else list(curated_fixtures())
    wheelhouse = Path(real_wheelhouse) if real_wheelhouse is not None else None
    selected: list[Fixture] = []
    skipped: list[dict[str, Any]] = []
    for fixture in source:
        if not fixture.is_real:
            selected.append(fixture)
            continue
        if real_mode == "none":
            continue
        if real_mode in ("small", "all"):
            if real_mode == "small" and fixture.real_tier != "small":
                continue
            if real_mode == "all" or fixture.real_tier == "small":
                selected.append(fixture)
            continue
        # auto
        if wheelhouse is None:
            skipped.append(
                {"fixture_id": fixture.id, "reason": "no real wheelhouse configured"}
            )
            continue
        missing = missing_real_wheels(wheelhouse, fixture.real_wheels)
        if missing:
            skipped.append(
                {
                    "fixture_id": fixture.id,
                    "reason": "missing real wheels",
                    "missing": missing,
                }
            )
            continue
        selected.append(fixture)
    return selected, skipped


def collision_summary(fixture: Fixture) -> list[dict[str, Any]]:
    """Find duplicate installed destinations among synthetic wheels in each lock."""

    if fixture.is_real:
        return []
    collisions: list[dict[str, Any]] = []
    for lock_name, lock in (("lock_a", fixture.lock_a), ("lock_b", fixture.lock_b)):
        owners: dict[str, list[str]] = defaultdict(list)
        for name, version in lock:
            spec = fixture.wheel_for(name, version)
            if spec is None:
                continue
            for path in spec.destinations():
                owners[path].append(f"{name}=={version}")
        for path in sorted(owners):
            if len(owners[path]) > 1:
                collisions.append(
                    {"lock": lock_name, "path": path, "owners": owners[path]}
                )
    return collisions


def validate_curated_fixtures() -> None:
    fixtures = curated_fixtures()
    ids = [item.id for item in fixtures]
    if len(set(ids)) != len(ids):
        raise AssertionError("duplicate fixture ids")
    for fixture in fixtures:
        for lock in (fixture.lock_a, fixture.lock_b):
            for name, version in lock:
                if fixture.is_real:
                    continue
                if fixture.wheel_for(name, version) is None:
                    raise AssertionError(
                        f"{fixture.id}: no synthetic wheel for {name}=={version}"
                    )
        for installer, kind_id in fixture.expected_failures:
            if installer not in ("uv", "pip"):
                raise AssertionError(f"{fixture.id}: bad installer {installer}")
            if not kind_id:
                raise AssertionError(f"{fixture.id}: empty failure kind")
