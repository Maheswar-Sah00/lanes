"""Lanes daemon: one process that keeps the parser and the graph client warm.

  POST /hook/pre   Claude Code PreToolUse event  -> allow | ask | deny (+ reason)
  POST /hook/post  Claude Code PostToolUse event -> records the lane's footprint in Relate
  GET  /           dashboard;  GET /api/state  graph state as JSON
  POST /api/decide {id, status: allowed|refused|wait}
  POST /api/land   {lane}

Decision rule (code decides, a person confirms):
  * no other active lane touches what this edit uses or changes  -> allow
  * a conflict                                                    -> hold for a person on the dashboard
      allowed  -> the edit goes through
      refused  -> the agent is told why and what to do instead
      wait     -> the edit stays held until the other lane lands, then the agent is told to rebase
  * the hold would close a WAITS_FOR cycle (deadlock)             -> refuse at once, naming the cycle
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lanes import graph  # noqa: E402
from lanes.footprint import diff_files, file_footprint  # noqa: E402

PORT = int(os.environ.get("LANES_DAEMON_PORT", "7493"))
HOLD_SECONDS = int(os.environ.get("LANES_HOLD_SECONDS", "540"))  # under Claude Code's 600 s hook timeout
CONFIG = ROOT / ".lanes" / "config.json"
LOG = ROOT / ".lanes" / "events.jsonl"
_lock = threading.Lock()


def config() -> dict:
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else {}


def log(kind: str, **kw) -> None:
    with _lock, LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "kind": kind, **kw}) + "\n")


def lane_of(cwd: str) -> tuple[str, Path]:
    """The worktree root containing cwd, and its lane name (the folder name)."""
    p = Path(cwd).resolve()
    for q in [p, *p.parents]:
        if (q / ".git").exists():
            return q.name, q
    return p.name, p


def rel(root: Path, file_path: str) -> str:
    try:
        return Path(file_path).resolve().relative_to(root).as_posix()
    except ValueError:
        return Path(file_path).as_posix()


def pending_after(tool: str, inp: dict, current: str) -> str:
    if tool == "Write":
        return inp.get("content", "")
    edits = inp.get("edits") if tool == "MultiEdit" else [inp]
    out = current
    for e in edits or []:
        old, new = e.get("old_string", ""), e.get("new_string", "")
        out = out.replace(old, new) if e.get("replace_all") else out.replace(old, new, 1)
    return out


def _git(root, *args) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)


def lane_base(root: Path, cfg: dict) -> str:
    """Where this lane branched off main: after a rebase that moves, so the lane
    does not inherit the changes of lanes that landed before it."""
    main = cfg.get("main")
    if main and _git(root, "rev-parse", "--verify", "--quiet", main).returncode == 0:
        mb = _git(root, "merge-base", "HEAD", main).stdout.strip()
        if mb:
            return mb
    return cfg.get("base", "HEAD")


def stale_lanes(root: Path) -> list[str]:
    """Landed lanes whose landing commit this worktree does not contain yet."""
    out = []
    for l in graph.landed_lanes():
        if not l["sha"] or _git(root, "merge-base", "--is-ancestor", l["sha"], "HEAD").returncode != 0:
            out.append(l["name"])
    return out


def landing_problem(lane: str, cfg: dict) -> str | None:
    """A lane may land only once its branch is in main and its worktree is clean."""
    repo, main = cfg.get("repo"), cfg.get("main", "main")
    if not repo:
        return None
    wt = Path(repo).parent / lane
    if wt.exists() and _git(wt, "status", "--porcelain", "--untracked-files=no").stdout.strip():
        return f"{lane} has uncommitted changes; commit them and merge {lane} into {main} first."
    if _git(repo, "merge-base", "--is-ancestor", lane, main).returncode != 0:
        return f"{lane} is not merged into {main} yet; merge it first, then land it."
    return None


def main_tip(cfg: dict) -> str:
    repo = cfg.get("repo")
    if not repo:
        return ""
    return _git(repo, "rev-parse", cfg.get("main", "main")).stdout.strip()


def base_text(root: Path, base: str, path: str) -> bytes:
    r = subprocess.run(["git", "-C", str(root), "show", f"{base}:{path}"], capture_output=True)
    return r.stdout if r.returncode == 0 else b""


def describe(c: dict, lane: str) -> str:
    k = c["key"]
    if c["kind"] == "uses-changed":
        what = f"renamed it to `{c['to']}`" if c["change"] == "rename" else (
            "deleted it" if c["change"] == "delete" else "changed its signature")
        return (f"This edit adds a use of `{k}`, but lane {c['other']} has {what} ({c['file']}). "
                f"Git would merge both branches cleanly and main would not compile.")
    if c["kind"] == "changes-used":
        return (f"This edit changes `{k}`, but lane {c['other']} has just started using it ({c['file']}). "
                f"Git would merge both branches cleanly and main would not compile.")
    return f"This edit changes `{k}`, which lane {c['other']} is also changing ({c['file']})."


def decision(kind: str, reason: str, context: str | None = None) -> dict:
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": kind,
                                  "permissionDecisionReason": reason}}
    if context:
        out["hookSpecificOutput"]["additionalContext"] = context
    return out


def pre(event: dict) -> dict:
    inp = event.get("tool_input", {})
    path = str(inp.get("file_path", ""))
    if not path.endswith(".rs"):
        return {}
    lane, root = lane_of(event.get("cwd", path))
    cfg = config()
    graph.upsert_lane(lane, cfg.get("base", ""))
    p = Path(path)
    current = p.read_text(encoding="utf-8", errors="ignore") if p.exists() else ""
    after = pending_after(event.get("tool_name", ""), inp, current)
    rp = rel(root, path)
    changes, adds, _ = file_footprint(rp, current.encode(), after.encode())
    use_keys = graph.resolve(sorted(adds))
    change_keys = sorted(changes)
    stale = stale_lanes(root)
    hits = graph.conflicts_for(lane, use_keys, change_keys, stale)
    lost = graph.claim(lane, change_keys) if change_keys else {}
    for k, owner in lost.items():
        if not any(h["key"] == k for h in hits):
            hits.append({"other": owner, "key": k, "kind": "both-change", "change": None, "to": None, "file": rp})
    log("pre", lane=lane, file=rp, uses=use_keys[:20], changes=change_keys, hits=len(hits))
    if not hits:
        return {}
    rank = {"rename": 0, "delete": 1, "change": 2}
    hits.sort(key=lambda h: (0 if h["kind"] == "uses-changed" else 1, rank.get(h.get("change"), 3), h["key"]))
    c = hits[0]
    main = cfg.get("main", "main")
    if c.get("status") == "landed":
        renames = [f"`{h['key'].split('::')[-1]}` is now `{h['to'].split('::')[-1]}`"
                   for h in hits if h.get("change") == "rename" and h.get("to") and h["other"] == c["other"]]
        to = f" {'; '.join(dict.fromkeys(renames))}." if renames else ""
        log("stale", lane=lane, other=c["other"], key=c["key"])
        return decision("deny", f"Lanes: lane {c['other']} already landed on {main} and changed "
                        f"`{c['key'].split('::')[-1]}`.{to} Run `git rebase {main}` in this worktree first, "
                        f"then redo this edit against the new code.")
    reason = "Lanes: " + describe(c, lane)
    more = [f"`{h['key'].split('::')[-1]}`" for h in hits[1:4] if h["key"] != c["key"]]
    if more:
        reason += f" It also touches {', '.join(more)}, which lane {c['other']} changed."
    hid = graph.open_hold(lane, c["other"], c["key"], c["kind"], reason)
    cycle = graph.deadlock(lane)
    if cycle:
        graph.mark_deadlock(hid, cycle)
        msg = (f"Lanes: deadlock. {' -> '.join(cycle)} are each waiting on the next. "
               f"{reason.removeprefix('Lanes: ')} Finish or revert your own change to the shared definition before continuing.")
        log("deadlock", lane=lane, cycle=cycle)
        return decision("deny", msg)
    log("hold", lane=lane, id=hid, other=c["other"], key=c["key"])
    deadline = time.time() + HOLD_SECONDS
    while time.time() < deadline:
        s = graph.hold_status(hid)
        if s == "allowed":
            log("decided", id=hid, status=s)
            return decision("allow", "Lanes: a person allowed this edit.")
        if s == "refused":
            log("decided", id=hid, status=s)
            return decision("deny", reason + " A person refused this edit. Leave this definition alone and "
                            "continue with the rest of your task.")
        if s == "landed":
            log("decided", id=hid, status=s)
            renames = [f"`{h['key'].split('::')[-1]}` is now `{h['to'].split('::')[-1]}`"
                       for h in hits if h.get("change") == "rename" and h.get("to")]
            to = f" {'; '.join(dict.fromkeys(renames))}." if renames else ""
            return decision(
                "deny",
                f"Lanes: lane {c['other']} has landed on {cfg.get('main', 'main')}.{to} Run `git rebase {cfg.get('main', 'main')}` in this worktree, "
                f"then redo this edit against the new code.",
            )
        time.sleep(0.5)
    graph.decide(hid, "timeout")
    return decision("ask", reason + " No one decided on the dashboard in time; approve here to go ahead anyway.")


def lane_files(root: Path, base: str) -> list[tuple[str, bytes, bytes]]:
    """Every .rs file this worktree has changed, added or deleted since the base commit."""
    def lines(*args):
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
        return [x for x in r.stdout.splitlines() if x.endswith(".rs")]
    paths = sorted(set(lines("diff", "--name-only", base)) | set(lines("ls-files", "--others", "--exclude-standard")))
    out = []
    for p in paths:
        f = root / p
        out.append((p, base_text(root, base, p), f.read_bytes() if f.exists() else b""))
    return out


def post(event: dict) -> dict:
    """After any edit or shell command, recompute the lane's whole footprint against the base.
    Whole-lane, so a rename that moves a type to another file (as #150 did) reads as a rename."""
    tool = event.get("tool_name", "")
    path = str(event.get("tool_input", {}).get("file_path", ""))
    if tool != "Bash" and not path.endswith(".rs"):
        return {}
    lane, root = lane_of(event.get("cwd", path))
    base = lane_base(root, config())
    changes, adds, _ = diff_files(lane_files(root, base))
    keys = graph.resolve(sorted(adds))
    uses = {}
    for k in keys:
        short = k.split("::")[-1]
        uses[k] = adds.get(k) or adds.get(short) or ""
    graph.upsert_lane(lane, base)
    graph.record_lane(lane, changes, uses)
    log("post", lane=lane, tool=tool, changes=sorted(changes), uses=sorted(uses)[:20])
    return {}


def check(event: dict) -> dict:
    """`lanes check` (a git pre-commit hook, or any agent that is not Claude Code): the lane's whole
    footprint against every other lane, through the same collisions rule. No hold is opened; the
    caller decides (the pre-commit hook refuses the commit)."""
    lane, root = lane_of(event.get("cwd", "."))
    if not graph.lane_exists(lane):
        return {"lane": lane, "lane_known": False, "hits": []}
    post({"tool_name": "Bash", "cwd": str(root)})
    cfg = config()
    base = lane_base(root, cfg)
    changes, adds, _ = diff_files(lane_files(root, base))
    hits = graph.conflicts_for(lane, graph.resolve(sorted(adds)), sorted(changes), stale_lanes(root))
    out = [{**h, "reason": describe(h, lane).replace("This edit", "This branch", 1)} for h in hits]
    log("check", lane=lane, hits=len(out))
    return {"lane": lane, "lane_known": True, "hits": out, "main": cfg.get("main", "main")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code: int, body, ctype="application/json") -> None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self) -> dict:
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        if self.path == "/api/state":
            return self._send(200, graph.state())
        if self.path in ("/", "/index.html"):
            return self._send(200, (ROOT / "lanes" / "dashboard.html").read_bytes(), "text/html; charset=utf-8")
        self._send(404, {"error": "not found"})

    def do_POST(self):
        try:
            body = self._json()
            path, _, query = self.path.partition("?")
            if path.startswith("/hook/") and "registered=1" in query:
                lane, _root = lane_of(body.get("cwd", "."))
                if not graph.lane_exists(lane):  # the plugin's hook, outside any lane
                    return self._send(200, {})
            if path == "/hook/pre":
                return self._send(200, pre(body))
            if path == "/hook/post":
                return self._send(200, post(body))
            if self.path == "/api/check":
                return self._send(200, check(body))
            if self.path == "/api/decide":
                graph.decide(body["id"], body["status"])
                log("decide", id=body["id"], status=body["status"])
                return self._send(200, {"ok": True})
            if self.path == "/api/land":
                problem = landing_problem(body["lane"], config())
                if problem:
                    log("land-refused", lane=body["lane"], reason=problem)
                    return self._send(409, {"error": problem})
                graph.land(body["lane"], body.get("sha") or main_tip(config()))
                log("land", lane=body["lane"])
                return self._send(200, {"ok": True})
            self._send(404, {"error": "not found"})
        except Exception as e:  # never wedge an agent: report and let the hook fail open
            log("error", path=self.path, error=repr(e))
            self._send(500, {"error": repr(e)})


def main() -> None:
    graph.ensure_schema()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"lanes daemon on http://127.0.0.1:{PORT}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
