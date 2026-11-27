"""
R1: the Dockerfile installs only backend/requirements.txt, so every runtime
package in requirements/base.txt must also be in requirements.txt.
"""
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[3]


def _names(path):
    names = set()
    for line in path.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        names.add(re.split(r"[=<>!~\[ ;]", line, 1)[0].lower().replace("_", "-"))
    return names


def test_base_packages_are_in_requirements_txt():
    base = _names(BACKEND / "requirements" / "base.txt")
    main = _names(BACKEND / "requirements.txt")
    missing = sorted(base - main)
    assert not missing, f"in requirements/base.txt but not in requirements.txt: {missing}"
