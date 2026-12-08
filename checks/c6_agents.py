"""Two real Claude Code agents, two worktrees, one Relate graph.

lane-b's agent renames RouteSink -> MatchedSink (the shape of PR #150).
lane-a's agent adds Route::fan_layer(..., out: &mut RouteSink) (the shape of PR #132), with no
warning about lane-b. Lanes holds lane-a's edit; a person (this script) chooses "wait";
lane-b lands on lanes-main; lane-a's agent is told to rebase and redoes the edit.
Finally both lanes are merged into lanes-main and checked: no use of RouteSink may remain.

Needs the `claude` CLI signed in. Transcripts go to .lanes/agents/.
"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lanes import sim  # noqa: E402

DEMO = ROOT / "demo"
OUT = ROOT / ".lanes" / "agents"
OUT.mkdir(parents=True, exist_ok=True)
TOOLS = "Read Grep Glob Edit Bash(git:*)"
COMMON = ("You are one of two coding agents working on this Rust repo at the same time, each in its own git "
          "worktree. There is no Rust toolchain here, so do not build or test. Run git commands directly in the "
          "current directory (no `cd`). If a tool call is refused, follow the instructions in the refusal. ")
TASK_B = (COMMON + "Your task: rename the struct `RouteSink` to `MatchedSink` everywhere in relate/relate-executor "
          "(its definition in relate/relate-executor/src/exec/gpm/shortest_route/sink.rs and every use). Use Grep "
          "and the Edit tool. When done, commit with: git commit -am 'Rename RouteSink to MatchedSink'. Reply with a one-paragraph summary.")
TASK_A = (COMMON + "Your task: in relate/relate-executor/src/exec/gpm/shortest_route/route.rs, add a small helper "
          "method to the existing impl block of Route, right after `fn fan`: `fn fan_layer(&self, origins: &[NodeId], "
          "way: Way, out: &mut RouteSink<'_>) -> Result<()>` that calls `self.fan(origin, way, out)?` for each origin "
          "and returns Ok(()). Read the file first to match its style. When done, commit with: "
          "git commit -am 'Add Route::fan_layer'. Reply with "
          "a one-paragraph summary that says whether anything was refused and what you did about it.")


def agent(lane: str, task: str) -> subprocess.Popen:
    f = open(OUT / f"{lane}.txt", "w", encoding="utf-8")
    import os
    env = {**os.environ, "GIT_AUTHOR_NAME": f"{lane}-agent", "GIT_AUTHOR_EMAIL": f"{lane}@lanes.invalid",
           "GIT_COMMITTER_NAME": f"{lane}-agent", "GIT_COMMITTER_EMAIL": f"{lane}@lanes.invalid"}
    return subprocess.Popen(["claude", "-p", task, "--model", "sonnet", "--allowedTools", TOOLS],
                            cwd=DEMO / lane, stdout=f, stderr=subprocess.STDOUT, env=env)


def merge_into_main(branch: str) -> str:
    with tempfile.TemporaryDirectory() as d:
        wt = Path(d) / "m"
        subprocess.run(["git", "-C", str(DEMO / "relate"), "worktree", "add", "-q", str(wt), "lanes-main"], check=True)
        r = subprocess.run(["git", "-c", "user.name=lanes-person", "-c", "user.email=p@lanes.invalid", "-C", str(wt),
                            "merge", "--no-edit", branch], capture_output=True, text=True)
        subprocess.run(["git", "-C", str(DEMO / "relate"), "worktree", "remove", "--force", str(wt)], check=True)
        return r.stdout + r.stderr


def main() -> None:
    t0 = time.time()
    sim.reset()
    print("lane-b agent: rename RouteSink -> MatchedSink ...", flush=True)
    b = agent("lane-b", TASK_B)
    b.wait(timeout=900)
    print(f"  done in {time.time() - t0:.0f}s:", (OUT / "lane-b.txt").read_text(encoding="utf-8").strip()[:300], flush=True)

    t1 = time.time()
    print("\nlane-a agent: add Route::fan_layer (not told about lane-b) ...", flush=True)
    a = agent("lane-a", TASK_A)
    hold = None
    while a.poll() is None and time.time() - t1 < 600:
        hs = [h for h in sim.call("/api/state", method="GET")["holds"] if h["lane"] == "lane-a" and h["status"] == "waiting"]
        if hs:
            hold = hs[0]
            break
        time.sleep(1)
    if not hold:
        print("  NO HOLD. lane-a finished or timed out without being held.")
        return
    print(f"  HELD after {time.time() - t1:.0f}s: {hold['reason']}", flush=True)
    time.sleep(3)
    sim.call("/api/decide", {"id": hold["id"], "status": "wait"})
    print("  person: wait until lane-b lands", flush=True)
    time.sleep(3)
    print("  " + (merge_into_main("lane-b").strip().splitlines() or ["merged"])[-1], flush=True)
    r = sim.call("/api/land", {"lane": "lane-b"})
    if r.get("error"):
        print("  LAND REFUSED:", r["error"])
        a.kill()
        return
    print("  lane-b landed on lanes-main", flush=True)
    a.wait(timeout=900)
    print(f"  lane-a done in {time.time() - t1:.0f}s:", (OUT / "lane-a.txt").read_text(encoding="utf-8").strip()[:600], flush=True)

    out = merge_into_main("lane-a")
    print("\nmerge lane-a into lanes-main:", out.strip().splitlines()[-1] if out.strip() else "ok")
    grep = subprocess.run(["git", "-C", str(DEMO / "relate"), "grep", "-n", "-w", "RouteSink", "lanes-main", "--", "*.rs"],
                          capture_output=True, text=True).stdout.strip()
    fan = subprocess.run(["git", "-C", str(DEMO / "relate"), "grep", "-n", "fn fan_layer", "lanes-main", "--", "*.rs"],
                         capture_output=True, text=True).stdout.strip()
    log = subprocess.run(["git", "-C", str(DEMO / "relate"), "log", "--oneline", "-4", "lanes-main"],
                         capture_output=True, text=True).stdout.strip()
    events = [json.loads(x) for x in (ROOT / ".lanes" / "events.jsonl").read_text().splitlines()
              if json.loads(x)["t"] > t0 and json.loads(x)["kind"] in ("hold", "decide", "land", "stale", "decided")]
    print("lanes-main:\n  " + log.replace("\n", "\n  "))
    print("fan_layer:", fan.split(":", 2)[-1].strip() if fan else "MISSING")
    print("RouteSink left on lanes-main:", grep or "none")
    print("Lanes events:", [e["kind"] for e in events])
    ok = bool(fan) and not grep and "MatchedSink" in fan
    print("\nCHECK 6:", "PASS" if ok else "FAIL", f"({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
