"""`lanes export`: write the replay of Relate's PR history into one Relate file, lanes.rl.

Judges can open it with the stock Relate CLI, no Lanes code needed:

  relate -d lanes.rl "MATCH (a:PR)-[:IN]->(x:Break)<-[:IN]-(b:PR), (x)-[:FIXED_BY]->(f:PR)
                       WHERE a.number < b.number RETURN a.number, b.number, x.key, f.number"

  (:PR {number, title, created, merged})
  (:Def {key, name})                         definitions some PR changed
  (:PR)-[:CHANGES {kind, to, file}]->(:Def)
  (:PR)-[:USES {file}]->(:Def)               only references to definitions some PR changed
  (:PR)-[:OVERLAPS]->(:PR)                   both open at once (lower number -> higher)
  (:PR)-[:COLLIDES {key, real}]->(:PR)       what the Lanes gate would have held
  (:PR)-[:IN]->(:Break {key, error})-[:FIXED_BY]->(:PR)   the real breaks on main and their fixes
  (:Replay {...})                            the headline numbers
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import relate  # noqa: E402

from lanes import bench  # noqa: E402
from lanes import footprint as fpm  # noqa: E402

BREAKS = {  # the two PRs, the PR that repaired main, the definition, what main hit
    (132, 150): (155, "sink::RouteSink", "RouteSink renamed to MatchedSink while #132 added a use of it"),
    (1095, 1100): (1140, "common::plan", "common::plan became a module while #1100 called common::plan(...)"),
    (1030, 1095): (1179, "common::plan", "common::plan became a module while #1030 called common::plan(...)"),
}


def main(out: str = "lanes.rl") -> None:
    report = json.loads((ROOT / ".lanes" / "bench.json").read_text())
    prs = {p["number"]: p for p in json.loads((ROOT / "research" / "prs.json").read_text()) if p.get("mergedAt")}
    by_pr = bench.commits_by_pr()
    subjects = dict(line.split(" ", 1) for line in subprocess.run(
        ["git", "-C", bench.REPO, "log", "--format=%H %s"], capture_output=True, text=True).stdout.splitlines())
    fps = {}
    for n, sha in by_pr.items():
        f = bench.CACHE / f"fp-{sha[:12]}.json"
        if n in prs and f.exists():
            fp = json.loads(f.read_text())
            if fp["files"]:
                fps[n] = fp
    index = fpm.name_index(bench.REPO, by_pr[1095] + "~1", bench.CACHE)

    changed = {k for fp in fps.values() for k in fp["changes"]}
    out_p = ROOT / out
    if out_p.exists():
        out_p.unlink()
    con = relate.connect(str(out_p))
    run = lambda q, **p: con.execute(q, p)  # noqa: E731
    ts = lambda s: int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())  # noqa: E731

    for q in ("CREATE CONSTRAINT pr_number IF NOT EXISTS FOR (p:PR) REQUIRE p.number IS UNIQUE",
              "CREATE CONSTRAINT def_key IF NOT EXISTS FOR (d:Def) REQUIRE d.key IS UNIQUE"):
        run(q)
    run("UNWIND $rows AS r CREATE (:PR {number:r.n, title:r.t, created:r.c, merged:r.m, sha:r.s})",
        rows=[{"n": n, "t": subjects.get(by_pr[n], ""), "c": ts(prs[n]["createdAt"]), "m": ts(prs[n]["mergedAt"]),
               "s": by_pr[n][:10]} for n in fps])
    run("UNWIND $keys AS k CREATE (:Def {key:k, name:last(split(k, '::'))})", keys=sorted(changed))

    ch, us = [], []
    by_short: dict[str, list[str]] = {}
    for k in changed:
        by_short.setdefault(k.split("::")[-1], []).append(k)
    for n, fp in fps.items():
        for k, (kind, to, path) in fp["changes"].items():
            ch.append({"n": n, "k": k, "kind": kind, "to": to, "f": path})
        for ref, path in fp["adds"].items():
            targets = [ref] if ref in changed else (by_short.get(ref, []) if index.get(ref, 0) <= 1 else [])
            us += [{"n": n, "k": t, "f": path} for t in targets if t not in fp["changes"]]
    for i in range(0, len(ch), 5000):
        run("UNWIND $rows AS r MATCH (p:PR {number:r.n}), (d:Def {key:r.k}) "
            "CREATE (p)-[:CHANGES {kind:r.kind, to:r.to, file:r.f}]->(d)", rows=ch[i:i + 5000])
    for i in range(0, len(us), 5000):
        run("UNWIND $rows AS r MATCH (p:PR {number:r.n}), (d:Def {key:r.k}) CREATE (p)-[:USES {file:r.f}]->(d)",
            rows=us[i:i + 5000])

    keys = sorted(fps)
    pairs = []
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if ts(prs[a]["createdAt"]) < ts(prs[b]["mergedAt"]) and ts(prs[b]["createdAt"]) < ts(prs[a]["mergedAt"]):
                pairs.append({"a": a, "b": b})
    for i in range(0, len(pairs), 5000):
        run("UNWIND $rows AS r MATCH (a:PR {number:r.a}), (b:PR {number:r.b}) CREATE (a)-[:OVERLAPS]->(b)",
            rows=pairs[i:i + 5000])
    col = [{"a": a, "b": b, "k": k, "real": (a, b) in bench.TRUTH} for a, b, hits in report["flagged"] for k in hits]
    run("UNWIND $rows AS r MATCH (a:PR {number:r.a}), (b:PR {number:r.b}) "
        "CREATE (a)-[:COLLIDES {key:r.k, real:r.real}]->(b)", rows=col)
    run("UNWIND $rows AS r MATCH (a:PR {number:r.a}), (b:PR {number:r.b}), (f:PR {number:r.f}) "
        "CREATE (a)-[:IN]->(x:Break {key:r.k, error:r.e})<-[:IN]-(b), (x)-[:FIXED_BY]->(f)",
        rows=[{"a": a, "b": b, "f": f, "k": k, "e": e} for (a, b), (f, k, e) in BREAKS.items()])
    r = report["report"]
    run("CREATE (:Replay {repo:'relatedb/relate', prs:$prs, pairs:$pairs, lanes_interrupts:$li, "
        "file_lock_interrupts:$fl, real_breaks:3, real_breaks_caught:$c})",
        prs=r["prs_replayed"], pairs=r["concurrent_pairs"], li=r["lanes_interrupts"],
        fl=r["file_lock_interrupts"], c=int(r["real_breaks_caught"].split("/")[0]))
    con.commit()
    con.close()
    print(f"wrote {out_p} ({out_p.stat().st_size / 1e6:.1f} MB): {len(fps)} PRs, {len(changed)} defs, "
          f"{len(ch)} CHANGES, {len(us)} USES, {len(pairs)} OVERLAPS, {len(col)} COLLIDES")


if __name__ == "__main__":
    main(*sys.argv[1:])
