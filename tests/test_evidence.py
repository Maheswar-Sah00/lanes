"""The committed evidence: lanes.rl, the browser replay, the extension, the README's numbers."""
import json
import re

import relate

from conftest import ROOT


def rl():
    return relate.connect(str(ROOT / "lanes.rl"), read_only=True)


def test_lanes_rl_holds_the_three_real_breaks_and_their_fixes():
    con = rl()
    rows = con.execute("MATCH (a:PR)-[:IN]->(x:Break)<-[:IN]-(b:PR), (x)-[:FIXED_BY]->(f:PR) WHERE a.number < b.number "
                       "RETURN a.number AS a, b.number AS b, f.number AS fix ORDER BY a").data()
    con.close()
    assert [(r["a"], r["b"], r["fix"]) for r in rows] == [(132, 150, 155), (1030, 1095, 1179), (1095, 1100, 1140)]


def test_every_real_break_is_a_held_pair():
    con = rl()
    rows = con.execute("MATCH (a:PR)-[:IN]->(:Break)<-[:IN]-(b:PR) WHERE a.number < b.number "
                       "RETURN a.number AS a, b.number AS b, EXISTS { (a)-[:COLLIDES]-(b) } AS held").data()
    con.close()
    assert rows and all(r["held"] for r in rows)


def test_readme_numbers_match_lanes_rl():
    con = rl()
    r = con.execute("MATCH (r:Replay) RETURN r.prs AS prs, r.pairs AS pairs, r.lanes_interrupts AS lanes, "
                    "r.file_lock_interrupts AS lock").data()[0]
    con.close()
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"{r['prs']:,} merged pull requests" in readme
    assert f"{r['lanes']:,} ({r['lanes'] / r['pairs']:.1%})" in readme
    assert f"{r['lock']:,} ({r['lock'] / r['pairs']:.1%})" in readme


def test_browser_replay_matches_lanes_rl():
    data = json.loads((ROOT / "web" / "replay.json").read_text(encoding="utf-8"))
    assert {(b["a"], b["b"], b["fix"]) for b in data["breaks"]} == {(132, 150, 155), (1030, 1095, 1179), (1095, 1100, 1140)}
    assert data["stats"]["caught"] == data["stats"]["breaks"] == 3


def body(name):
    return "\n".join(x for x in (ROOT / "rules" / f"{name}.cypher").read_text().splitlines()
                     if not x.startswith("//")).strip()


def test_the_extension_runs_the_same_cypher_as_the_daemon():
    src = (ROOT / "extensions" / "lanes" / "lanes.py").read_text()
    for name in ("COLLISIONS", "DEADLOCK"):
        m = re.search(name + r' = """(.*?)"""', src, re.S)
        assert m and m.group(1).strip() == body(name.lower())
