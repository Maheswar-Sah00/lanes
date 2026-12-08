"""The README's numbers must match what `lanes bench` just computed and what lanes.rl holds.

Run after `python lanes/cli.py bench`. CI runs it on every push, so the numbers in the
README cannot drift from the code that produces them.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import relate  # noqa: E402

bench = json.loads((ROOT / ".lanes" / "bench.json").read_text())["report"]
readme = (ROOT / "README.md").read_text(encoding="utf-8")
con = relate.connect(str(ROOT / "lanes.rl"), read_only=True)
stored = dict(con.execute("MATCH (r:Replay) RETURN r.prs AS prs, r.pairs AS pairs, r.lanes_interrupts AS lanes, "
                          "r.file_lock_interrupts AS file_lock, r.real_breaks_caught AS caught").fetchall()[0])
breaks = con.execute("MATCH (a:PR)-[:IN]->(x:Break)<-[:IN]-(b:PR), (x)-[:FIXED_BY]->(f:PR) WHERE a.number < b.number "
                     "RETURN a.number AS a, b.number AS b, f.number AS fix ORDER BY a").fetchall()
con.close()

pairs = bench["concurrent_pairs"]
expect = {
    "PRs replayed": (bench["prs_replayed"], f"{bench['prs_replayed']:,} merged pull requests"),
    "concurrent pairs": (pairs, f"{pairs:,} pairs"),
    "file-lock interrupts": (bench["file_lock_interrupts"],
                             f"{bench['file_lock_interrupts']:,} ({bench['file_lock_interrupts'] / pairs:.1%})"),
    "Lanes interrupts": (bench["lanes_interrupts"],
                         f"{bench['lanes_interrupts']:,} ({bench['lanes_interrupts'] / pairs:.1%})"),
    "real breaks caught": (bench["real_breaks_caught"], bench["real_breaks_caught"].replace("/", " of ")),
}
stored_of = {"PRs replayed": stored["prs"], "concurrent pairs": stored["pairs"],
             "file-lock interrupts": stored["file_lock"], "Lanes interrupts": stored["lanes"],
             "real breaks caught": f"{stored['caught']}/3"}

ok = True
print("| Number | bench | lanes.rl | README says |")
print("|---|---|---|---|")
for name, (value, text) in expect.items():
    in_readme = text in readme
    same = str(stored_of[name]) == str(value)
    ok &= in_readme and same
    print(f"| {name} | {value} | {stored_of[name]} | {'yes' if in_readme else 'NO: ' + text + ' missing'} |")

real = {(r["a"], r["b"], r["fix"]) for r in map(dict, breaks)}
want = {(132, 150, 155), (1095, 1100, 1140), (1030, 1095, 1179)}
print("\nbreaks in lanes.rl:", sorted(real), "OK" if real == want else f"EXPECTED {sorted(want)}")
for a, b, fix in want:
    ok &= all(f"/pull/{n})" in readme for n in (a, b, fix)) or not print(f"README does not link #{a}, #{b}, #{fix}")
ok &= real == want and not bench["missed"]
print("\nCHECK 7:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
