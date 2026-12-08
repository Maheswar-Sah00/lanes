"""Write web/replay.json: the part of lanes.rl the browser replay needs.

Every pair of PRs the gate would have held, the three real breaks with their fixes, and
the CHANGES/USES edges behind each held pair. The page loads it into Relate running in
the browser (WebAssembly) and runs the gate's Cypher there.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import relate  # noqa: E402


def rows(con, q, **p):
    return [dict(r) for r in con.execute(q, p).fetchall()]


def main() -> None:
    con = relate.connect(str(ROOT / "lanes.rl"), read_only=True)
    collides = rows(con, "MATCH (a:PR)-[c:COLLIDES]->(b:PR) RETURN a.number AS a, b.number AS b, c.key AS key, c.real AS real")
    involved = sorted({c["a"] for c in collides} | {c["b"] for c in collides})
    keys = sorted({c["key"] for c in collides})
    prs = rows(con, "MATCH (p:PR) WHERE p.number IN $n RETURN p.number AS n, p.title AS title, p.created AS created, "
                    "p.merged AS merged ORDER BY n", n=involved)
    changes = rows(con, "MATCH (p:PR)-[c:CHANGES]->(d:Def) WHERE p.number IN $n AND d.key IN $k "
                        "RETURN p.number AS n, d.key AS key, c.kind AS kind, c.to AS to, c.file AS file", n=involved, k=keys)
    uses = rows(con, "MATCH (p:PR)-[u:USES]->(d:Def) WHERE p.number IN $n AND d.key IN $k "
                     "RETURN p.number AS n, d.key AS key, u.file AS file", n=involved, k=keys)
    breaks = rows(con, "MATCH (a:PR)-[:IN]->(x:Break)<-[:IN]-(b:PR), (x)-[:FIXED_BY]->(f:PR) WHERE a.number < b.number "
                       "RETURN a.number AS a, b.number AS b, x.key AS key, x.error AS error, f.number AS fix")
    stats = rows(con, "MATCH (r:Replay) RETURN r.prs AS prs, r.pairs AS pairs, r.lanes_interrupts AS lanes, "
                      "r.file_lock_interrupts AS file_lock, r.real_breaks AS breaks, r.real_breaks_caught AS caught")[0]
    con.close()
    out = ROOT / "web" / "replay.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"stats": stats, "prs": prs, "changes": changes, "uses": uses,
                               "collides": collides, "breaks": breaks}, separators=(",", ":")))
    print(f"wrote {out} ({out.stat().st_size / 1e3:.0f} KB): {len(prs)} PRs, {len(collides)} held pairs, "
          f"{len(changes)} changes, {len(uses)} uses, {len(breaks)} breaks")


if __name__ == "__main__":
    main(*sys.argv[1:])
