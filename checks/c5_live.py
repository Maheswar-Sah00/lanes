"""Live flow through the daemon, with real files in real worktrees and Claude Code's exact hook payloads.

A. lane-b renames RouteSink -> MatchedSink (edit + PostToolUse records it in Relate)
B. lane-a adds `fn fan_layer(out: &mut RouteSink)` -> PreToolUse is HELD; a person picks "wait";
   lane-b lands -> lane-a is told to rebase and use MatchedSink
C. reverse: lane-a starts using `Route::new`... then lane-b tries to change it -> held -> person refuses
D. deadlock: each lane waits on the other -> refused at once with the cycle named
"""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lanes.sim import DEMO, SINK, call, edit, reset, wait_hold  # noqa: E402

ok = []
reset()

# A + B
d, r, ms = edit("lane-b", SINK, "pub(crate) struct RouteSink<", "pub(crate) struct MatchedSink<")
print(f"A lane-b renames RouteSink: {d} ({ms:.0f} ms)")
res = {}
t = threading.Thread(target=lambda: res.update(zip(("d", "r", "ms"), edit(
    "lane-a", SINK, "impl<'a> RouteSink<'a> {",
    "fn fan_layer(out: &mut RouteSink<'_>) -> usize { 0 }\n\nimpl<'a> RouteSink<'a> {"))))
t.start()
h = wait_hold("lane-a")
print(f"B lane-a HELD: {h['reason']}")
call("/api/decide", {"id": h["id"], "status": "wait"})
time.sleep(1)
assert t.is_alive(), "hook should still be holding"
call("/api/land", {"lane": "lane-b"})
t.join()
print(f"B after lane-b lands -> {res['d']}: {res['r']}")
ok.append(res["d"] == "deny" and "rebase" in res["r"] and "MatchedSink" in res["r"])

# C: reverse direction
reset()
d, r, ms = edit("lane-a", SINK, "impl<'a> RouteSink<'a> {",
                "fn probe(out: &mut RouteSink<'_>) -> usize { 0 }\n\nimpl<'a> RouteSink<'a> {")
print(f"\nC lane-a starts using RouteSink: {d} ({ms:.0f} ms)")
res = {}
t = threading.Thread(target=lambda: res.update(zip(("d", "r", "ms"), edit(
    "lane-b", SINK, "pub(crate) struct RouteSink<", "pub(crate) struct MatchedSink<"))))
t.start()
h = wait_hold("lane-b")
print(f"C lane-b HELD: {h['reason']}")
call("/api/decide", {"id": h["id"], "status": "refused"})
t.join()
print(f"C person refuses -> {res['d']}")
ok.append(res["d"] == "deny" and "changes" in h["reason"])

# D: deadlock. lane-a waits on lane-b (held, left waiting); then lane-b needs lane-a.
reset()
edit("lane-b", SINK, "pub(crate) struct RouteSink<", "pub(crate) struct MatchedSink<")
ROUTE = "relate/relate-executor/src/exec/gpm/shortest_route/route.rs"
edit("lane-a", ROUTE, "struct TrailWalk<'r, 'p, 'a> {", "struct TrailStep<'r, 'p, 'a> {")
held = threading.Thread(target=lambda: edit("lane-a", SINK, "impl<'a> RouteSink<'a> {",
                                            "fn f2(o: &mut RouteSink<'_>) {}\n\nimpl<'a> RouteSink<'a> {"), daemon=True)
held.start()
h1 = wait_hold("lane-a")
print("\nD lane-a renamed TrailWalk and is held waiting on lane-b")
d, r, ms = edit("lane-b", ROUTE, "impl<'a> Route<'a> {",
                "fn g(w: &TrailWalk<'_, '_, '_>) {}\n\nimpl<'a> Route<'a> {", apply=False)
print(f"D lane-b now needs lane-a's TrailWalk -> {d} ({ms:.0f} ms): {r}")
ok.append(d == "deny" and "deadlock" in r.lower())
call("/api/decide", {"id": h1["id"], "status": "refused"})
held.join(timeout=5)

reset()
print("\nCHECK 5:", "PASS" if all(ok) else f"FAIL {ok}")
