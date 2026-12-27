"""Pinned real-world wheels used by optional real-fixture transitions."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .versions import REAL_WHEELHOUSE_SUBPATH


@dataclass(frozen=True)
class RealWheel:
    filename: str
    url: str
    sha256: str
    size: int
    tier: str  # "small" or "opencv"

    def to_dict(self) -> dict[str, object]:
        return {
            "filename": self.filename,
            "url": self.url,
            "sha256": self.sha256,
            "size": self.size,
            "tier": self.tier,
        }


REAL_WHEELS: tuple[RealWheel, ...] = (
    RealWheel(
        filename="PyJWT-1.7.1-py2.py3-none-any.whl",
        url="https://files.pythonhosted.org/packages/87/8b/6a9f14b5f781697e51259d81657e6048fd31a113229cf346880bb7545565/PyJWT-1.7.1-py2.py3-none-any.whl",
        sha256="5c6eca3c2940464d106b99ba83b00c6add741c9becaec087fb7ccdefea71350e",
        size=18928,
        tier="small",
    ),
    RealWheel(
        filename="pyjwt-2.15.1-py3-none-any.whl",
        url="https://files.pythonhosted.org/packages/50/ca/44de4e75f8aadc457f0634be3b542815078ded46dca30efb960edeecad6e/pyjwt-2.15.1-py3-none-any.whl",
        sha256="42d59d631f7768a1028a64c7ff581a9bf7519804daf91fc5b6c56e30eec5e193",
        size=33860,
        tier="small",
    ),
    RealWheel(
        filename="jwt-1.4.0-py3-none-any.whl",
        url="https://files.pythonhosted.org/packages/b9/80/34e3fae850adb0b7b8b9b1cf02b2d975fcb68e0e8eb7d56d6b4fc23f7433/jwt-1.4.0-py3-none-any.whl",
        sha256="7560a7f1de4f90de94ac645ee0303ac60c95b9e08e058fb69f6c330f71d71b11",
        size=18248,
        tier="small",
    ),
    RealWheel(
        filename="cryptography-51.0.1-cp311-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
        url="https://files.pythonhosted.org/packages/58/f5/f32332f6ed7c4938c234a69c8a67bb6392fc9923374a7ebc05a405f96d4b/cryptography-51.0.1-cp311-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
        sha256="aed7bd2c5880af4e8dca50e56433c2f796a024fd6320f6eec904e228fccecae9",
        size=4884956,
        tier="small",
    ),
    RealWheel(
        filename="cffi-2.1.1-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
        url="https://files.pythonhosted.org/packages/b1/db/dceb9dd5b231e1da801793f8acc9f3c52a7e1afe40bb1aae37e02b0faad5/cffi-2.1.1-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
        sha256="c1453022f490d2459a11819d83ad1d586e9ff65a12ac3e705ffebd46d3685dcf",
        size=221822,
        tier="small",
    ),
    RealWheel(
        filename="pycparser-3.12-py3-none-any.whl",
        url="https://files.pythonhosted.org/packages/b6/ae/315bbeee126a769cbde43cf4908acb4b40408d8bf8bbf334dd7368d8dadf/pycparser-3.12-py3-none-any.whl",
        sha256="a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e",
        size=62600,
        tier="small",
    ),
    RealWheel(
        filename="opencv_python-5.1.0.95-cp37-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
        url="https://files.pythonhosted.org/packages/69/b5/d55ad2e38fafe028c21639fa750ddcfdee29eaa047c3638e2e71741a6cda/opencv_python-5.1.0.95-cp37-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
        sha256="63ad2b9e34c8ee4acde30fd93a162bc91f53480273f595667fedb5bb65ce6069",
        size=72328047,
        tier="opencv",
    ),
    RealWheel(
        filename="opencv_python_headless-5.1.0.95-cp37-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
        url="https://files.pythonhosted.org/packages/37/63/6f18cf6b25aca818c5432317f9c9db3ee87d9f03d576d1e5953910429be3/opencv_python_headless-5.1.0.95-cp37-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
        sha256="93cc83677f07791a9d3284bb6b9bbf7c2ffcca05aabcee239e68ca4abaf50aa1",
        size=57719058,
        tier="opencv",
    ),
    RealWheel(
        filename="numpy-2.5.5-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl",
        url="https://files.pythonhosted.org/packages/99/61/522b973ba38987b22a4a71beaed2ea6ac9fd4f687baaa2bc9a45100625e0/numpy-2.5.5-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl",
        sha256="704d819265e5d1064d932968e9ee85fff2103ccc78c05b878c06943ba27b8507",
        size=15822582,
        tier="opencv",
    ),
)

REAL_WHEELS_BY_FILENAME = {item.filename: item for item in REAL_WHEELS}


def real_wheelhouse(runtime_dir: Path) -> Path:
    return runtime_dir / REAL_WHEELHOUSE_SUBPATH


def wheels_for_tier(tier: str) -> list[RealWheel]:
    if tier not in ("small", "opencv"):
        raise ValueError(f"unknown real wheel tier: {tier}")
    return [wheel for wheel in REAL_WHEELS if wheel.tier == tier]


def missing_real_wheels(wheelhouse: Path, filenames: list[str] | tuple[str, ...]) -> list[str]:
    return [name for name in filenames if not (wheelhouse / name).is_file()]
