"""`lanes bench`: replay every merged Relate PR as a lane and score the gate.

Two PRs are concurrent when their open intervals overlap (createdAt..mergedAt).
For each concurrent pair we ask what each gate would have done while both were live:

  file lock : interrupt if both touch a common .rs file
  Lanes     : interrupt if one changes a definition the other newly references

Ground truth: the three real breaks on main (#132x#150, #1095x#1100, #1095x#1030).
Deterministic, offline, no API key: inputs are git history plus research/prs.json.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lanes import footprint as fpm  # noqa: E402

REPO = str(ROOT / "demo" / "relate")
CACHE = ROOT / ".lanes" / "cache"
TRUTH = {(132, 150), (1095, 1100), (1030, 1095)}


class Blobs:
    """One `git cat-file --batch` process instead of a `git show` per file."""

    def __init__(self, repo: str):
        self.p = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def show(self, _repo: str, rev: str, path: str) -> bytes:
        self.p.stdin.write(f"{rev}:{path}\n".encode())
        self.p.stdin.flush()
        header = self.p.stdout.readline().split()
        if len(header) < 3 or header[1] != b"blob":
            return b""
        data = self.p.stdout.read(int(header[2]))
        self.p.stdout.read(1)
        return data


_blobs = None


def _fp(sha: str):
    global _blobs
    f = CACHE / f"fp-{sha[:12]}.json"
    if f.exists():
        return json.loads(f.read_text())
    if _blobs is None:
        _blobs = Blobs(REPO)
        fpm._show = _blobs.show
    changes, adds = fpm.footprint(REPO, f"{sha}~1", sha)
    files = fpm.changed_rs(REPO, f"{sha}~1", sha)
    out = {"changes": {k: list(v) for k, v in changes.items()}, "adds": adds, "files": files}
    f.write_text(json.dumps(out))
    return out


def commits_by_pr() -> dict[int, str]:
    log = subprocess.run(["git", "-C", REPO, "log", "--format=%H %s"], capture_output=True, text=True).stdout
    out = {}
    for line in log.splitlines():
        sha, subj = line.split(" ", 1)
        if subj.endswith(")") and "(#" in subj:
            try:
                out.setdefault(int(subj.rsplit("(#", 1)[1][:-1]), sha)
            except ValueError:
                pass
    return out


def main() -> None:
    t0 = time.time()
    CACHE.mkdir(parents=True, exist_ok=True)
    prs = json.loads((ROOT / "research" / "prs.json").read_text())
    by_pr = commits_by_pr()
    ts = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()  # noqa: E731
    work = [(p["number"], by_pr[p["number"]], ts(p["createdAt"]), ts(p["mergedAt"]))
            for p in prs if p.get("mergedAt") and p["number"] in by_pr]
    with ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as ex:
        fps = dict(zip([w[0] for w in work], ex.map(_fp, [w[1] for w in work], chunksize=8)))
    index = fpm.name_index(REPO, by_pr[1095] + "~1", CACHE)
    info = {n: (c, m, fps[n]) for n, _, c, m in work if fps[n]["files"]}
    keys = sorted(info)
    pairs = file_lock = lanes = 0
    flagged, caught = [], set()
    for i, a in enumerate(keys):
        ca, ma, fa = info[a]
        for b in keys[i + 1:]:
            cb, mb, fb = info[b]
            if not (ca < mb and cb < ma):
                continue
            pairs += 1
            if set(fa["files"]) & set(fb["files"]):
                file_lock += 1
            hits = fpm.collisions((fa["changes"], fa["adds"]), (fb["changes"], fb["adds"]), index)
            if hits:
                lanes += 1
                flagged.append((a, b, [h[0] for h in hits]))
                if (a, b) in TRUTH:
                    caught.add((a, b))
    report = {
        "prs_replayed": len(info), "concurrent_pairs": pairs,
        "file_lock_interrupts": file_lock, "lanes_interrupts": lanes,
        "real_breaks_caught": f"{len(caught)}/{len(TRUTH)}", "missed": sorted(TRUTH - caught),
        "seconds": round(time.time() - t0, 1),
    }
    (ROOT / ".lanes" / "bench.json").write_text(json.dumps({"report": report, "flagged": flagged}, indent=1))
    print(json.dumps(report, indent=1))
    print(f"file lock interrupts {file_lock / pairs:.1%} of pairs; Lanes {lanes / pairs:.1%}")


if __name__ == "__main__":
    main()
