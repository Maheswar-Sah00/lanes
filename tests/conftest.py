"""Shared fixtures. Unit tests need only `pip install -r requirements.txt`; tests marked `live`
need the Relate binary in bin/ and the Lanes stack (`python lanes/cli.py up`), and run with
`pytest -m live` (CI runs them after the end-to-end demo)."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def pytest_configure(config):
    config.addinivalue_line("markers", "live: needs relate serve and the Lanes daemon running")


@pytest.fixture
def store(tmp_path):
    """A fresh embedded Relate store (single .rl file) with Lanes' schema."""
    import relate
    from lanes.graph import SCHEMA
    con = relate.connect(str(tmp_path / "t.rl"))
    for s in SCHEMA:
        con.execute(s)

    def run(q, **p):
        return con.execute(q, p).data()
    yield run
    con.close()
