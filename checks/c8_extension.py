"""Check 8: the gate runs as a Relate extension, `relate run lanes`, with no Lanes code.

1. The Cypher inside extensions/lanes/lanes.py is the text of rules/collisions.cypher and
   rules/deadlock.cypher (comments aside), so the extension and the daemon decide alike.
2. `relate extension check` passes on the package.
3. On a store holding the real #132/#150 footprints (lane-b renames sink::RouteSink, lane-a
   starts using it) plus an unrelated lane-c, `relate run lanes` holds exactly that pair, and
   on a WAITS_FOR cycle it names the deadlock.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import relate  # noqa: E402

RELATE = str(ROOT / "bin" / ("relate.exe" if os.name == "nt" else "relate"))
PKG = ROOT / "extensions" / "lanes"


def body(name: str) -> str:
    return "\n".join(x for x in (ROOT / "rules" / f"{name}.cypher").read_text().splitlines()
                     if not x.startswith("//")).strip()


def embedded(name: str) -> str:
    m = re.search(name + r' = """(.*?)"""', (PKG / "lanes.py").read_text(), re.S)
    return m.group(1).strip() if m else ""


def package() -> str:
    """The package to install. Windows cannot spawn a .py file, so there it gets a .cmd shim that
    runs this repo's lanes.py (install copies only the manifest and the executable)."""
    if os.name != "nt":
        return str(PKG)
    d = Path(tempfile.mkdtemp()) / "lanes"
    shutil.copytree(PKG, d)
    (d / "lanes.cmd").write_text(f'@"{sys.executable}" "{PKG / "lanes.py"}" %*\r\n')
    m = (d / "extension.json").read_text().replace('"lanes.py"', '"lanes.cmd"')
    (d / "extension.json").write_text(m)
    return str(d)


def main() -> int:
    ok = True
    for name, const in (("collisions", "COLLISIONS"), ("deadlock", "DEADLOCK")):
        same = embedded(const) == body(name)
        ok &= same
        print(f"  extension {const} == rules/{name}.cypher: {same}")

    pkg = package()
    chk = subprocess.run([RELATE, "extension", "check", pkg], capture_output=True, text=True)
    print("  relate extension check:", "ok" if chk.returncode == 0 else chk.stdout + chk.stderr)
    ok &= chk.returncode == 0
    inst = subprocess.run([RELATE, "extension", "install", "lanes", "--from", pkg, "--force"],
                          capture_output=True, text=True)
    ok &= inst.returncode == 0
    if inst.returncode:
        print(inst.stdout, inst.stderr)

    store = Path(tempfile.mkdtemp()) / "gate"
    con = relate.connect(str(store))
    for q in (
        "CREATE (:Def {key:'sink::RouteSink', name:'RouteSink', unique:true}), (:Def {key:'plan::Planner', name:'Planner', unique:true})",
        "CREATE (:Lane {name:'lane-a', status:'active'}), (:Lane {name:'lane-b', status:'active'}), (:Lane {name:'lane-c', status:'active'})",
        "MATCH (a:Lane {name:'lane-a'}), (d:Def {key:'sink::RouteSink'}) CREATE (a)-[:USES {file:'relate/relate-executor/src/route.rs'}]->(d)",
        "MATCH (b:Lane {name:'lane-b'}), (d:Def {key:'sink::RouteSink'}) CREATE (b)-[:CHANGES {kind:'rename', to:'sink::MatchedSink', file:'relate/relate-executor/src/sink.rs'}]->(d)",
        "MATCH (c:Lane {name:'lane-c'}), (d:Def {key:'plan::Planner'}) CREATE (c)-[:CHANGES {kind:'change', file:'plan.rs'}]->(d)",
    ):
        con.execute(q, {})
    con.commit()
    con.close()

    run = subprocess.run([RELATE, "run", "lanes", "-d", str(store), "--record"], capture_output=True, text=True)
    out = run.stdout + run.stderr
    print("  " + out.strip().replace("\n", "\n  "))
    held = "3 active lanes, 3 pairs, 1 would break each other" in out and \
        "sink::RouteSink: lane-b renamed it to sink::MatchedSink; lane-a uses it" in out
    ok &= held
    rows = relate.connect(str(store), read_only=True).execute(
        "MATCH (a:Lane)-[c:COLLIDES]->(b:Lane) RETURN a.name AS a, b.name AS b, c.key AS k", {}).data()
    recorded = rows == [{"a": "lane-a", "b": "lane-b", "k": "sink::RouteSink"}]
    print(f"  COLLIDES written back into the store: {rows}")
    ok &= recorded

    con = relate.connect(str(store))
    con.execute("MATCH (a:Lane {name:'lane-a'}), (b:Lane {name:'lane-b'}) "
                "CREATE (a)-[:WAITS_FOR {hold:'h1'}]->(b), (b)-[:WAITS_FOR {hold:'h2'}]->(a)", {})
    con.commit()
    con.close()
    run = subprocess.run([RELATE, "run", "lanes", "-d", str(store)], capture_output=True, text=True)
    dead = "deadlock  lane-a -> lane-b -> lane-a" in run.stdout + run.stderr
    print(f"  deadlock named: {dead}")
    ok &= dead

    print("CHECK 8:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
