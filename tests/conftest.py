"""Make locally-targeted deps (.local-deps on D:) importable when present.

CI installs Pillow/imageio-ffmpeg from pyproject normally; this only matters
for local runs where packages were pip-installed with --target to avoid C:.
"""

import sys
import tempfile
from pathlib import Path

# Keep pytest temp files on the repo drive (D:), not the nearly-full C:.
_PYTEST_TMP = Path(__file__).resolve().parent.parent / ".tmp-workspace" / "pytest-tmp"
_PYTEST_TMP.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(_PYTEST_TMP)

_CANDIDATES = [
    Path(__file__).resolve().parent.parent / ".local-deps",
    Path(r"D:\opencode-deps\pkg"),  # local dev deps installed off C: (see docs/SETUP.md)
]
for _candidate in _CANDIDATES:
    if _candidate.is_dir() and str(_candidate) not in sys.path:
        sys.path.insert(0, str(_candidate))
