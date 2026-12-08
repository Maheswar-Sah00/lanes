"""lanes: a shared Relate graph for parallel coding agents.

  lanes up                       start relate serve (HTTP+MCP+Bolt) and the Lanes daemon
  lanes init REPO BASE LANE...   index REPO at BASE into Relate, make one git worktree per lane,
                                 and wire each worktree's Claude Code hooks + Relate MCP
  lanes land LANE                the lane merged: release its claims and wake whoever waits on it
  lanes status                   lanes, claims, holds, as Relate sees them
  lanes bench                    replay Relate's real PR history (offline, deterministic)
  lanes export                   write that replay into lanes.rl, a Relate file anyone can query
  lanes demo                     play the RouteSink incident through the gate, no agent or API key
  lanes down                     stop both processes
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

STATE = ROOT / ".lanes"
RELATE = ROOT / "bin" / ("relate.exe" if os.name == "nt" else "relate")
PY = Path(sys.executable)
HTTP, MCP, BOLT, DAEMON = 7491, 7492, 7687, 7493


def _alive(port: int) -> bool:
    import socket
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
        return True
    except OSError:
        return False


def _spawn(args: list[str], logname: str) -> None:
    flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    with open(STATE / logname, "ab") as f:
        subprocess.Popen(args, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         cwd=ROOT, creationflags=flags, start_new_session=os.name != "nt")


def up() -> None:
    STATE.mkdir(exist_ok=True)
    if not _alive(HTTP):
        _spawn([str(RELATE), "serve", "--database", str(STATE / "store"), "--http", str(HTTP),
                "--mcp", str(MCP), "--bolt", str(BOLT)], "serve.log")
        for _ in range(50):
            if _alive(HTTP):
                break
            time.sleep(0.2)
    if not _alive(DAEMON):
        _spawn([str(PY), str(ROOT / "lanes" / "daemon.py")], "daemon.log")
        for _ in range(50):
            if _alive(DAEMON):
                break
            time.sleep(0.2)
    print(f"relate serve  http://127.0.0.1:{HTTP}  mcp http://127.0.0.1:{MCP}  bolt bolt://127.0.0.1:{BOLT}")
    print(f"dashboard     http://127.0.0.1:{DAEMON}")
    print(f"store         {STATE / 'store'}  (open it in Neo4j Browser: bolt://127.0.0.1:{BOLT}, "
          f"user relate, password in .lanes/store.auth-token)")


def down() -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/IM", RELATE.name, "/F"], capture_output=True)
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*lanes*daemon.py*' } "
                        "| ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"], capture_output=True)
    else:
        subprocess.run(["pkill", "-f", "relate serve"])
        subprocess.run(["pkill", "-f", "lanes/daemon.py"])
    print("stopped")


def init(repo: str, base: str, lanes: list[str], main: str = "main") -> None:
    from lanes import graph
    from lanes.footprint import index_defs
    repo_p = Path(repo).resolve()
    sha = subprocess.run(["git", "-C", str(repo_p), "rev-parse", base], capture_output=True, text=True, check=True).stdout.strip()
    graph.ensure_schema()
    if subprocess.run(["git", "-C", str(repo_p), "rev-parse", "--verify", "--quiet", main], capture_output=True).returncode:
        subprocess.run(["git", "-C", str(repo_p), "branch", main, sha], check=True)
    t = time.time()
    cached = ROOT / "data" / f"relate-defs-{sha[:10]}.json.gz"
    if cached.exists():
        import gzip
        rows = json.loads(gzip.open(cached, "rt").read())
    else:
        rows = index_defs(str(repo_p), sha)
    graph.load_index(rows)
    print(f"indexed {len(rows)} definitions at {sha[:10]} into Relate in {time.time() - t:.0f}s")
    (STATE / "config.json").write_text(json.dumps({"repo": str(repo_p), "base": sha, "lanes": lanes, "main": main}, indent=1))
    token = (STATE / "store.auth-token").read_text().strip()
    user_pass = token if ":" in token else f"relate:{token}"
    import base64
    basic = base64.b64encode(user_pass.encode()).decode()
    hook = f'"{PY.as_posix()}" "{(ROOT / "lanes" / "hook.py").as_posix()}"'
    for lane in lanes:
        wt = repo_p.parent / lane
        if not wt.exists():
            subprocess.run(["git", "-C", str(repo_p), "worktree", "add", "-B", lane, str(wt), sha], check=True)
        (wt / ".claude").mkdir(exist_ok=True)
        (wt / ".claude" / "settings.json").write_text(json.dumps({
            "hooks": {
                "PreToolUse": [{"matcher": "Edit|Write|MultiEdit",
                                "hooks": [{"type": "command", "command": f"{hook} pre", "timeout": 600}]}],
                "PostToolUse": [{"matcher": "Edit|Write|MultiEdit|Bash",
                                 "hooks": [{"type": "command", "command": f"{hook} post", "timeout": 60}]}],
            },
            "enableAllProjectMcpServers": True,
        }, indent=1))
        (wt / ".mcp.json").write_text(json.dumps({"mcpServers": {"lanes": {
            "type": "http", "url": f"http://127.0.0.1:{MCP}/mcp",
            "headers": {"Authorization": f"Basic {basic}"}}}}, indent=1))
        exclude = Path(subprocess.run(["git", "-C", str(wt), "rev-parse", "--git-path", "info/exclude"],
                                      capture_output=True, text=True).stdout.strip())
        if not exclude.is_absolute():
            exclude = wt / exclude
        exclude.parent.mkdir(parents=True, exist_ok=True)
        text = exclude.read_text() if exclude.exists() else ""
        if ".mcp.json" not in text:
            exclude.write_text(text + "\n.claude/\n.mcp.json\n")
        graph.upsert_lane(lane, sha)
        print(f"lane {lane}: {wt}")


def land(lane: str) -> None:
    from lanes import graph
    from lanes.daemon import landing_problem
    cfg = json.loads((STATE / "config.json").read_text())
    problem = landing_problem(lane, cfg)
    if problem:
        raise SystemExit(f"not landed: {problem}")
    sha = subprocess.run(["git", "-C", cfg["repo"], "rev-parse", cfg.get("main", "main")],
                         capture_output=True, text=True).stdout.strip()
    graph.land(lane, sha)
    print(f"{lane} landed: claims released, waiting lanes notified")


def status() -> None:
    from lanes import graph
    print(json.dumps(graph.state(), indent=1))


def main() -> None:
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd = a[0]
    if cmd == "up":
        up()
    elif cmd == "down":
        down()
    elif cmd == "init":
        init(a[1], a[2], a[3:] or ["lane-a", "lane-b"])
    elif cmd == "land":
        land(a[1])
    elif cmd == "status":
        status()
    elif cmd == "export":
        from lanes import export
        export.main()
    elif cmd == "demo":
        from lanes import demo
        demo.main()
    elif cmd == "bench":
        from lanes import bench
        bench.main()
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
