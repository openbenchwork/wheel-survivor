from __future__ import annotations

import json

import pytest

from wheel_survivor import cli


def test_cli_list_show_and_filters(capsys):
    assert cli.main(["list"]) == 0
    output = capsys.readouterr().out
    assert "14 curated fixture(s)" in output
    assert "ws-104-coowned-data-removal" in output
    assert "real-203-opencv-variant-switch" in output

    assert cli.main(["list", "--tag", "failure"]) == 0
    output = capsys.readouterr().out
    assert "7 curated fixture(s)" in output
    assert "ws-105-pip-record-u2028-upgrade" in output

    assert cli.main(["list", "--tag", "control", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload) == 7
    assert all("control" in item["tags"] for item in payload)

    assert cli.main(["show", "ws-104-coowned-data-removal"]) == 0
    output = capsys.readouterr().out
    assert "ws-104-coowned-data-removal" in output
    assert "owner==1.0" in output
    assert "coowned-data-file-deleted" in output
    assert "shared/file.txt" in output

    assert cli.main(["show", "ws-104-coowned-data-removal", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["id"] == "ws-104-coowned-data-removal"
    assert payload["lock_a"] == [
        {"name": "owner", "version": "1.0"},
        {"name": "other", "version": "1.0"},
    ]
    assert len(payload["wheels"]) == 2

    assert cli.main(["show", "missing-fixture"]) == 2
    assert "unknown fixture" in capsys.readouterr().err


def test_cli_version(capsys):
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["--version"])
    assert excinfo.value.code == 0
    assert "wheel-survivor 0.1.0" in capsys.readouterr().out


def test_cli_materialize_synthetic_fixture(tmp_path, capsys):
    target = tmp_path / "repro"
    assert (
        cli.main(
            [
                "materialize",
                "ws-104-coowned-data-removal",
                "--output-dir",
                str(target),
            ]
        )
        == 0
    )
    assert "materialized ws-104-coowned-data-removal" in capsys.readouterr().out
    assert (target / "lockA.txt").read_text() == "owner==1.0\nother==1.0\n"
    assert (target / "lockB.txt").read_text() == "other==1.0\n"
    wheels = sorted((target / "wheels").glob("*.whl"))
    assert [path.name for path in wheels] == [
        "other-1.0-py3-none-any.whl",
        "owner-1.0-py3-none-any.whl",
    ]
    readme = (target / "README.md").read_text()
    assert "ws-104-coowned-data-removal" in readme
    assert "uv pip sync" in readme
    assert "pip install" in readme
    assert "coowned-data-file-deleted" in readme
    assert "Reproduce with pip" in readme


def test_cli_materialize_errors(tmp_path, capsys):
    assert (
        cli.main(
            ["materialize", "real-201-pyjwt-legacy-jwt-remove", "--output-dir", str(tmp_path)]
        )
        == 2
    )
    assert "real-wheel fixtures" in capsys.readouterr().err
    assert (
        cli.main(["materialize", "nope", "--output-dir", str(tmp_path)]) == 2
    )
    assert "unknown fixture" in capsys.readouterr().err
