"""Claims under contention: N lanes race to claim the same definition, T times.

  check-then-write : read "is it claimed?", then CREATE in a separate statement (what a
                     JSON file, a lock directory or a naive key-value store gives you)
  Relate           : the same read + CREATE inside one explicit transaction, with a
                     uniqueness constraint on Claim.key; Relate refuses the loser's commit

A "double claim" is a race where more than one lane believed it won.
"""
import sys
import threading
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lanes import db  # noqa: E402

LANES, TRIALS = 8, 100
GAP = float(sys.argv[1]) / 1000 if len(sys.argv) > 1 else 0.002  # seconds between check and write


def race(claim_fn) -> int:
    winners = []
    barrier = threading.Barrier(LANES)
    key = uuid.uuid4().hex

    def run(i):
        barrier.wait()
        if claim_fn(key, f"lane-{i}"):
            winners.append(i)

    ts = [threading.Thread(target=run, args=(i,)) for i in range(LANES)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return len(winners)


def naive(key, lane) -> bool:
    if db.run("MATCH (c:NaiveClaim {key:$k}) RETURN c.lane AS lane", k=key):
        return False
    time.sleep(GAP)  # the gap between "check" and "write" that every real process has
    db.run("CREATE (:NaiveClaim {key:$k, lane:$l})", k=key, l=lane)
    return True


def relate_tx(key, lane) -> bool:
    try:
        with db.Tx() as tx:
            if tx.run("MATCH (c:BenchClaim {key:$k}) RETURN c.lane AS lane", k=key):
                return False
            time.sleep(GAP)
            tx.run("CREATE (:BenchClaim {key:$k, lane:$l})", k=key, l=lane)
            tx.commit()
        return True
    except (db.Conflict, db.QueryError):
        return False


def main() -> None:
    try:
        db.run("CREATE CONSTRAINT bench_claim IF NOT EXISTS FOR (c:BenchClaim) REQUIRE c.key IS UNIQUE")
    except db.QueryError:
        pass
    rows = []
    for name, fn in (("check-then-write", naive), ("Relate transaction", relate_tx)):
        doubles = lost = 0
        for _ in range(TRIALS):
            w = race(fn)
            doubles += w > 1
            lost += w == 0
        rows.append((name, doubles, lost))
    db.run("MATCH (c) WHERE c:NaiveClaim OR c:BenchClaim DELETE c")
    print(f"{LANES} lanes racing for one definition, {TRIALS} races each, "
          f"{GAP * 1000:g} ms between check and write\n")
    print("| Claim method | Races with a double claim | Races nobody won |")
    print("|---|---|---|")
    for name, d, l in rows:
        print(f"| {name} | {d} of {TRIALS} | {l} |")
    ok = rows[1][1] == 0 and rows[1][2] == 0
    print("\nCHECK 2:", "PASS" if ok else "FAIL")


if __name__ == "__main__":
    main()
