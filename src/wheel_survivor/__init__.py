"""wheel-survivor: upgrade-path equivalence for Python wheel ownership."""

from .snapshot import diff_snapshots, snapshot_venv

__version__ = "0.1.0"

__all__ = ["__version__", "diff_snapshots", "snapshot_venv"]
