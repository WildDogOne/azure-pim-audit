"""Test setup.

The entrypoints import config from the gitignored `creds.py`, so a fresh clone
has no importable creds module. Fall back to a stub built from the key names in
creds.py.example, which keeps `pytest tests/` runnable without secrets. A real
creds.py, if present, is used unchanged.
"""

import sys
import types
from pathlib import Path

try:
    import creds  # noqa: F401
except ImportError:
    example = Path(__file__).resolve().parents[1] / "creds.py.example"
    keys = [
        line.split("=")[0].strip()
        for line in example.read_text().splitlines()
        if "=" in line and line[:1] not in ("#", " ", "\t")
    ]
    values = {key: [] if "exclusions" in key else "" for key in keys}
    sys.modules["creds"] = types.SimpleNamespace(**values)
