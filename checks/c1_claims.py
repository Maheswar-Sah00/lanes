"""Go/no-go 1: two lanes race to claim the same symbol; Relate lets exactly one win."""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lanes import db  # noqa: E402

db.run("MATCH (c:Claim) DETACH DELETE c")
try:
    db.run("CREATE CONSTRAINT claim_key IF NOT EXISTS FOR (c:Claim) REQUIRE c.key IS UNIQUE")
except db.QueryError as e:
    print("constraint:", e)

# A. Two explicit transactions interleaved: both read "free", both write, one commit must fail.
a, b = db.Tx().__enter__(), db.Tx().__enter__()
for tx, lane in ((a, "lane-a"), (b, "lane-b")):
    free = tx.run("OPTIONAL MATCH (c:Claim {key:$k}) RETURN c IS NULL AS free", k="def:RouteSink")
    print(lane, "sees free =", free[0]["free"])
    tx.run("CREATE (:Claim {key:$k, lane:$l, at:timestamp()})", k="def:RouteSink", l=lane)
results = {}
for tx, lane in ((a, "lane-a"), (b, "lane-b")):
    try:
        tx.commit()
        results[lane] = "committed"
    except (db.Conflict, db.QueryError) as e:
        results[lane] = f"REFUSED: {e}"
    finally:
        tx.__exit__(None, None, None)
print(results)
owner = db.run("MATCH (c:Claim {key:$k}) RETURN c.lane AS lane", k="def:RouteSink")
print("owner:", owner)
ok_a = list(results.values()).count("committed") == 1 and len(owner) == 1

# B. 12 parallel single-statement claims on a fresh key: exactly one winner.
key = "def:MatchedSink"
out = []

def claim(i):
    t = time.perf_counter()
    try:
        r = db.run("MERGE (c:Claim {key:$k}) ON CREATE SET c.lane=$l RETURN c.lane AS lane", k=key, l=f"lane-{i}")
        out.append((i, r[0]["lane"], time.perf_counter() - t))
    except Exception as e:
        out.append((i, f"ERR {e}", time.perf_counter() - t))

ts = [threading.Thread(target=claim, args=(i,)) for i in range(12)]
[t.start() for t in ts]
[t.join() for t in ts]
# Each caller either reads the one owner back, or is refused by Relate with a write-write
# conflict (statements that overlap exactly, which happens on Linux). Never two owners.
owners = {o[1] for o in out if not o[1].startswith("ERR")}
refused = [o[1] for o in out if o[1].startswith("ERR")]
print(f"parallel: owner(s) {owners}, {len(refused)} refused with a write-write conflict, "
      f"max latency {max(o[2] for o in out):.3f}s")
ok_b = (len(owners) == 1 and all("write-write conflict" in r for r in refused)
        and db.run("MATCH (c:Claim {key:$k}) RETURN count(c) AS n", k=key)[0]["n"] == 1)

print("CHECK 1:", "PASS" if ok_a and ok_b else "FAIL")
