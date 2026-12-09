"""Drive lanes with Claude Code's exact hook payloads, no agent or API key needed."""
import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
def base() -> str:
    """The lanes' base commit, read when needed: `lanes init` writes it after this module is imported."""
    cfg = ROOT / ".lanes" / "config.json"
    if not cfg.exists():
        raise RuntimeError("no .lanes/config.json: run `lanes init` (or `lanes demo`) first")
    return json.loads(cfg.read_text())["base"]
DEMO = ROOT / "demo"
SINK = "relate/relate-executor/src/exec/gpm/shortest_route/sink.rs"


def call(path, body=None, method="POST"):
    data = json.dumps(body or {}).encode()
    head = (f"{method} {path} HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(data) if method == 'POST' else 0}\r\nConnection: close\r\n\r\n").encode()
    with socket.create_connection(("127.0.0.1", 7493), timeout=600) as s:
        s.sendall(head + (data if method == "POST" else b""))
        raw = b""
        while chunk := s.recv(65536):
            raw += chunk
    return json.loads(raw.partition(b"\r\n\r\n")[2] or b"{}")


def edit(lane, rel, old, new, apply=True):
    f = DEMO / lane / rel
    ev = {"session_id": lane, "cwd": str(DEMO / lane), "hook_event_name": "PreToolUse", "tool_name": "Edit",
          "tool_input": {"file_path": str(f), "old_string": old, "new_string": new}}
    t = time.perf_counter()
    out = call("/hook/pre", ev)
    ms = (time.perf_counter() - t) * 1000
    decision = out.get("hookSpecificOutput", {}).get("permissionDecision", "allow")
    if decision == "allow" and apply:
        txt = f.read_text(encoding="utf-8")
        assert old in txt, f"old_string not in {rel}"
        f.write_text(txt.replace(old, new, 1), encoding="utf-8")
        call("/hook/post", {**ev, "hook_event_name": "PostToolUse"})
    return decision, out.get("hookSpecificOutput", {}).get("permissionDecisionReason", ""), ms


def reset():
    BASE = base()
    for lane in ("lane-a", "lane-b"):
        subprocess.run(["git", "-C", str(DEMO / lane), "reset", "-q", "--hard", BASE], check=True)
        subprocess.run(["git", "-C", str(DEMO / lane), "clean", "-fdq", "--", "relate"], check=True)
    subprocess.run(["git", "-C", str(DEMO / "relate"), "branch", "-f", "lanes-main", BASE], check=True)
    sys.path.insert(0, str(ROOT))
    from lanes import db
    db.run("MATCH (h:Hold) DETACH DELETE h")
    db.run("MATCH (c:Claim) DELETE c")
    db.run("MATCH (:Lane)-[r:CHANGES|USES|WAITS_FOR]->() DELETE r")
    db.run("MATCH (l:Lane) SET l.status='active', l.landed_sha=null")


def wait_hold(lane):
    for _ in range(100):
        holds = [h for h in call("/api/state", method="GET")["holds"] if h["lane"] == lane and h["status"] == "waiting"]
        if holds:
            return holds[0]
        time.sleep(0.1)
    raise SystemExit("no hold appeared")




def write(lane, rel, content: bytes):
    """A Claude Code Write of a whole file: PreToolUse, then the write, then PostToolUse."""
    f = DEMO / lane / rel
    ev = {"session_id": lane, "cwd": str(DEMO / lane), "hook_event_name": "PreToolUse", "tool_name": "Write",
          "tool_input": {"file_path": str(f), "content": content.decode("utf-8", "replace")}}
    t = time.perf_counter()
    out = call("/hook/pre", ev)
    ms = (time.perf_counter() - t) * 1000
    hso = out.get("hookSpecificOutput", {})
    decision = hso.get("permissionDecision", "allow")
    if decision == "allow":
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(content)
        call("/hook/post", {**ev, "hook_event_name": "PostToolUse"})
    return decision, hso.get("permissionDecisionReason", ""), ms


def remove(lane, rel):
    """A shell command that deletes a file (`git rm`), seen by the PostToolUse Bash hook."""
    f = DEMO / lane / rel
    if f.exists():
        f.unlink()
    call("/hook/post", {"session_id": lane, "cwd": str(DEMO / lane), "hook_event_name": "PostToolUse",
                        "tool_name": "Bash", "tool_input": {"command": f"git rm {rel}"}})


def land(lane, main="lanes-main"):
    """What a person does when a lane is done: commit it, merge it into main, then `lanes land`."""
    import tempfile
    ident = ["-c", "user.name=lanes-demo", "-c", "user.email=demo@lanes.invalid"]
    wt = DEMO / lane

    def git(*args, cwd, check=True):
        r = subprocess.run(["git", *ident, "-C", str(cwd), *args], capture_output=True, text=True)
        if check and r.returncode:
            raise RuntimeError(f"git {' '.join(args)} failed ({r.returncode}):\n{r.stdout}{r.stderr}")
        return r

    git("add", "-A", "relate", cwd=wt)
    if git("diff", "--cached", "--quiet", cwd=wt, check=False).returncode:
        git("commit", "-q", "-m", f"{lane}: work", cwd=wt)
    with tempfile.TemporaryDirectory() as d:
        m = Path(d) / "m"
        git("worktree", "add", "-q", str(m), main, cwd=DEMO / "relate")
        try:
            r = git("merge", "-q", "--no-edit", lane, cwd=m, check=False)
            if r.returncode:
                logs = {b: git("log", "--oneline", "-3", b, cwd=DEMO / "relate", check=False).stdout
                        for b in (main, lane)}
                mb = git("merge-base", main, lane, cwd=DEMO / "relate", check=False).stdout
                raise RuntimeError(f"git merge {lane} into {main} failed:\n{r.stdout}{r.stderr}\n"
                                   f"{main}:\n{logs[main]}{lane}:\n{logs[lane]}merge-base: {mb}")
        finally:
            git("worktree", "remove", "--force", str(m), cwd=DEMO / "relate", check=False)
    return call("/api/land", {"lane": lane})
