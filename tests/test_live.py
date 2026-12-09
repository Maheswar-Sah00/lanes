"""End to end on the real `relate serve` and Lanes daemon: run with `pytest -m live`."""
import subprocess
import sys

import pytest

from conftest import ROOT

pytestmark = pytest.mark.live


@pytest.mark.parametrize("script, verdict", [
    ("c1_claims.py", "CHECK 1: PASS"),        # two racing claims: Relate commits one
    ("c2_contention.py", "CHECK 2: PASS"),    # 8 lanes x 100 races: 0 double claims
    ("c5_live.py", "CHECK 5: PASS"),          # hook -> daemon -> hold -> wait -> land -> rebase; deadlock; pre-commit
    ("c8_extension.py", "CHECK 8: PASS"),     # relate run lanes holds #132/#150
])
def test_check(script, verdict):
    r = subprocess.run([sys.executable, str(ROOT / "checks" / script)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", cwd=ROOT, timeout=900)
    assert verdict in r.stdout, r.stdout[-3000:] + r.stderr[-3000:]
