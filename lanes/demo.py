"""`lanes demo`: Relate's real RouteSink incident, played through the gate. No agent, no API key.

On 10 Nov 2026 two PRs to relatedb/relate merged 7 minutes apart. #150 moved the route sink
to gpm/sink.rs and renamed `RouteSink` to `MatchedSink`; #132 added code in route.rs that takes
`&mut RouteSink`. Git merged both cleanly and main stopped compiling (fixed in #155).

This demo uses the two real commits. First without Lanes: each PR on its own branch, merged
by git. Then with Lanes: each PR's files written by a lane with Claude Code's exact hook
payloads, through one shared Relate graph.

  lanes demo           you decide on the dashboard
  lanes demo --auto    decisions are made for you after a short pause
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lanes import cli, sim  # noqa: E402

BASE = "48da6dec2c"                       # main just before #132 and #150
PR_150, PR_132 = "a873c3db", "08422a50"   # the real squash commits on main
ROUTE = "relate/relate-executor/src/exec/gpm/shortest_route/route.rs"
REPO_URL = "https://github.com/relatedb/relate"
IDENT = ["-c", "user.name=lanes-demo", "-c", "user.email=demo@lanes.invalid"]


def say(text: str, pause: float = 0.6) -> None:
    print(text, flush=True)
    time.sleep(pause)


def git(*args: str, check: bool = True) -> str:
    r = subprocess.run(["git", *args], capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit(r.stderr)
    return r.stdout + r.stderr


def ensure_repo() -> Path:
    repo = ROOT / "demo" / "relate"
    if not (repo / ".git").exists():
        say(f"Cloning {REPO_URL} (about 45 MB, once)...")
        repo.parent.mkdir(exist_ok=True)
        git("clone", "--quiet", REPO_URL, str(repo))
    return repo


def prepare_branches(repo: Path) -> None:
    """demo-150 and demo-132: each real PR cherry-picked onto the base, as two agents' branches."""
    scratch = ROOT / "demo" / "scratch"
    git("-C", str(repo), "worktree", "remove", "--force", str(scratch), check=False)
    for b, sha in (("demo-150", PR_150), ("demo-132", PR_132)):
        git("-C", str(repo), "branch", "-D", b, check=False)
        git("-C", str(repo), "worktree", "add", "--quiet", "-b", b, str(scratch), BASE)
        git(*IDENT, "-C", str(scratch), "cherry-pick", sha)
        git("-C", str(repo), "worktree", "remove", "--force", str(scratch))


def without_lanes(repo: Path) -> None:
    """Merge the two real PR branches with git: clean, and main no longer compiles."""
    scratch = ROOT / "demo" / "scratch"
    git("-C", str(repo), "branch", "-D", "demo-merged", check=False)
    git("-C", str(repo), "worktree", "add", "--quiet", "-b", "demo-merged", str(scratch), "demo-150")
    out = git(*IDENT, "-C", str(scratch), "merge", "--no-edit", "demo-132", check=False)
    clean = "CONFLICT" not in out and "Automatic merge failed" not in out
    say(f"  git merges the #150 branch and the #132 branch: {'clean, no conflicts' if clean else 'conflict'}")
    hits = git("-C", str(scratch), "grep", "-n", "-w", "RouteSink", "--", "*.rs", check=False).strip().splitlines()
    defined = any(("struct RouteSink" in h or "type RouteSink" in h) for h in hits)
    if hits and not defined:
        for h in hits[:2]:
            path, line, code = h.split(":", 2)
            say(f"    {path.rsplit('/', 1)[-1]}:{line}   {code.strip()}", 0.3)
        say("  RouteSink no longer exists anywhere, so main fails: error[E0412] cannot find type `RouteSink`.")
        say("  On 10 Nov this is the line PR #155 had to fix.", 1.0)
    git("-C", str(repo), "worktree", "remove", "--force", str(scratch), check=False)


def changed_files(repo: Path, branch: str) -> list[tuple[str, bytes | None]]:
    """The files a PR branch changed, with their new content (None = deleted)."""
    out = []
    for line in git("-C", str(repo), "diff", "--name-status", BASE, branch).splitlines():
        parts = line.split("\t")
        status, path = parts[0], parts[-1]
        if status.startswith("D"):
            out.append((path, None))
        else:
            r = subprocess.run(["git", "-C", str(repo), "show", f"{branch}:{path}"], capture_output=True)
            out.append((path, r.stdout))
    return out


def short(path: str) -> str:
    return "/".join(path.split("/")[-2:])


def main() -> None:
    auto = "--auto" in sys.argv
    say("\nLanes demo: Relate PR #132 and PR #150, the clean merge that broke main on 10 Nov 2026\n", 0.3)
    repo = ensure_repo()
    prepare_branches(repo)
    say("1. Without Lanes: the two real PRs on two branches, merged by git.")
    without_lanes(repo)

    say("\n2. With Lanes: the same two PRs, written by two lanes that share one Relate graph.")
    cli.up()
    cfg = ROOT / ".lanes" / "config.json"
    if not cfg.exists() or not json.loads(cfg.read_text()).get("base", "").startswith(BASE):
        cli.init(str(repo), BASE, ["lane-a", "lane-b"], main="lanes-main")
    sim.reset()
    url = f"http://127.0.0.1:{cli.DAEMON}/"
    say(f"   Dashboard: {url}")
    if "--no-browser" not in sys.argv:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    time.sleep(1.5)

    say("\n   lane-b, an agent doing #150, writes its files")
    for path, content in changed_files(repo, "demo-150"):
        if content is None:
            sim.remove("lane-b", path)
            say(f"     git rm {short(path)}", 0.2)
        else:
            d, _, ms = sim.write("lane-b", path, content)
            say(f"     write {short(path):<36} {d} ({ms:.0f} ms)", 0.2)

    say("\n   lane-a, an agent doing #132, writes its files")
    held = None
    for path, content in changed_files(repo, "demo-132"):
        if path != ROUTE:
            d, _, ms = sim.write("lane-a", path, content)
            say(f"     write {short(path):<36} {d} ({ms:.0f} ms)", 0.2)
            continue
        res: dict = {}
        t = threading.Thread(target=lambda p=path, c=content: res.update(zip(("d", "r", "ms"), sim.write("lane-a", p, c))))
        t.start()
        held = sim.wait_hold("lane-a")
        say(f"     write {short(path):<36} HELD before it is written", 0.3)
        say(f"     {held['reason']}", 0.4)
        if auto:
            time.sleep(2.5)
            sim.call("/api/decide", {"id": held["id"], "status": "wait"})
            say("     (auto) a person chose: wait until lane-b lands")
            time.sleep(2.5)
            sim.land("lane-b")
            say("     (auto) lane-b merged into lanes-main and landed")
        else:
            say("     Decide on the dashboard: Wait until lane-b lands, Let it through, or Refuse.")
            say("     (After Wait, run `python lanes/cli.py land lane-b` once lane-b is merged into lanes-main.)")
        t.join()
        say(f"\n   The agent in lane-a is told: {res['r']}", 0.4)
    if held is None:
        say("   No hold happened. Check that `lanes up` is running and the lanes were initialised.")

    say("\n3. All of Relate's history is in lanes.rl. Ask it which merges broke main:")
    say('   relate -d lanes.rl "MATCH (a:PR)-[:IN]->(x:Break)<-[:IN]-(b:PR), (x)-[:FIXED_BY]->(f:PR) '
        'WHERE a.number < b.number RETURN a.number, b.number, x.key, f.number"', 0)
    say("\nThe lanes are left as they are so you can inspect them; `lanes demo` resets them next time.")


if __name__ == "__main__":
    main()
