"""`lanes prs`: run the Lanes gate over a repo's open pull requests, today.

Agents are one source of parallel branches; open pull requests are the other. Every open PR
becomes a lane in an embedded Relate store (a single .rl file), with its footprint against
main, and the same `rules/collisions.cypher` the live gate runs decides which PRs would break
each other when both merge, though git would merge them cleanly.

  python lanes/cli.py prs                         relatedb/relate, into .lanes/prs.rl
  python lanes/cli.py prs --repo OWNER/NAME --clone PATH [--base main] [--json] [--markdown]

The result is a Relate file you can open without Lanes:
  relate -d .lanes/prs.rl "MATCH (a:Lane)-[c:COLLIDES]->(b:Lane) RETURN a.name, b.name, c.key, c.kind"
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import relate  # noqa: E402

from lanes import footprint as fpm  # noqa: E402
from lanes.graph import SCHEMA, rule  # noqa: E402

CACHE = ROOT / ".lanes" / "cache"


def _git(repo: str, *args: str) -> str:
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=True).stdout.strip()


def open_prs(repo: str, base: str) -> list[dict]:
    out = subprocess.run(
        ["gh", "pr", "list", "-R", repo, "--state", "open", "--base", base, "--limit", "200",
         "--json", "number,title,author,headRefOid,isDraft,url,updatedAt"],
        capture_output=True, text=True, check=True).stdout
    return sorted(json.loads(out), key=lambda p: p["number"])


def fetch(clone: str, repo: str, base: str, prs: list[dict]) -> str:
    """Fetch main and every PR head into refs/lanes/*, in one git fetch."""
    url = f"https://github.com/{repo}"
    specs = [f"+refs/heads/{base}:refs/lanes/{base}"] + [f"+refs/pull/{p['number']}/head:refs/lanes/pr/{p['number']}"
                                                         for p in prs]
    subprocess.run(["git", "-C", clone, "fetch", "-q", "--no-tags", url, *specs], check=True)
    return _git(clone, "rev-parse", f"refs/lanes/{base}")


def index(clone: str, sha: str) -> list[dict]:
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"defs-{sha[:12]}.json"
    if f.exists():
        return json.loads(f.read_text())
    rows = fpm.index_defs(clone, sha)
    f.write_text(json.dumps(rows))
    return rows


def footprint(clone: str, mb: str, head: str):
    """A PR's footprint, cached by (merge base, head): an unchanged PR is never parsed twice."""
    f = CACHE / f"prfp-{mb[:12]}-{head[:12]}.json"
    if f.exists():
        d = json.loads(f.read_text())
        return d["changes"], d["adds"]
    changes, adds = fpm.footprint(clone, mb, head)
    f.write_text(json.dumps({"changes": changes, "adds": adds}))
    return changes, adds


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(prog="lanes prs")
    ap.add_argument("--repo", default="relatedb/relate")
    ap.add_argument("--clone", default=str(ROOT / "demo" / "relate"))
    ap.add_argument("--base", default="main")
    ap.add_argument("--out", default=str(ROOT / ".lanes" / "prs.rl"))
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    ap.add_argument("--markdown", action="store_true", help="print a Markdown report (for a PR comment or CI summary)")
    ap.add_argument("--from-json", help="render a result an earlier --json run wrote, without running again")
    ap.add_argument("--verify", action="store_true",
                    help="cargo check every held pair on main: apart, then together (lanes/verify.py)")
    ap.add_argument("--cargo", default="cargo", help="how to run cargo for --verify")
    ap.add_argument("--worktree", default=str(ROOT / ".lanes" / "verify-wt"), help="scratch worktree for --verify")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if a.from_json:
        result = json.loads(Path(a.from_json).read_text())
        print(markdown(result) if a.markdown else text(result))
        return result

    t0 = time.time()
    from lanes.bench import Blobs
    fpm._show = Blobs(a.clone).show  # one `git cat-file --batch` for every blob, not a `git show` each
    prs = open_prs(a.repo, a.base)
    main_sha = fetch(a.clone, a.repo, a.base, prs)
    defs = index(a.clone, main_sha)

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    con = relate.connect(str(out))

    def run(q: str, **p) -> list[dict]:
        return con.execute(q, p).data()

    for s in SCHEMA:
        run(s)
    for i in range(0, len(defs), 5000):
        run("UNWIND $rows AS r CREATE (:Def {key:r.key, name:r.name, kind:r.kind, file:r.file, unique:r.unique})",
            rows=defs[i:i + 5000])

    lanes, skipped = {}, []
    for p in prs:
        head = p["headRefOid"]
        try:
            mb = _git(a.clone, "merge-base", main_sha, head)
        except subprocess.CalledProcessError:
            skipped.append((p["number"], "no merge base"))
            continue
        t1 = time.time()
        changes, adds = footprint(a.clone, mb, head)
        print(f"  #{p['number']}: {len(changes)} changed, {len(adds)} new references ({time.time() - t1:.1f} s)",
              file=sys.stderr)
        if not changes and not adds:
            skipped.append((p["number"], "no Rust changes"))
            continue
        name = f"pr-{p['number']}"
        run("CREATE (:Lane {name:$n, status:'active', base:$b, head:$h, title:$t, author:$au, url:$u, draft:$d})",
            n=name, b=mb, h=head, t=p["title"], au=(p.get("author") or {}).get("login", ""), u=p["url"],
            d=p["isDraft"])
        run("MATCH (l:Lane {name:$n}) UNWIND $rows AS r "
            "MERGE (d:Def {key:r.key}) ON CREATE SET d.name=r.name, d.file=r.file, d.unique=true "
            "CREATE (l)-[:CHANGES {kind:r.kind, to:r.to, file:r.file}]->(d)",
            n=name, rows=[{"key": k, "name": k.split("::")[-1], "kind": v[0], "to": v[1], "file": v[2]}
                          for k, v in changes.items()])
        refs = sorted(adds)
        keys = [r["key"] for r in run(rule("resolve"), refs=refs)] if refs else []
        uses = {k: adds.get(k) or adds.get(k.split("::")[-1]) for k in keys if k not in changes}
        run("MATCH (l:Lane {name:$n}) UNWIND $rows AS r MATCH (d:Def {key:r.key}) "
            "CREATE (l)-[:USES {file:r.file}]->(d)", n=name, rows=[{"key": k, "file": f} for k, f in uses.items()])
        rs = {f for f in _git(a.clone, "diff", "--name-only", mb, head).split() if f.endswith(".rs")}
        lanes[name] = {"pr": p, "changes": changes, "uses": sorted(uses), "use_files": uses, "files": rs}

    # The live gate's own query, once per lane, against every other open PR.
    hits = []
    for name, l in lanes.items():
        for r in run(rule("collisions"), lane=name, uses=l["uses"], changes=sorted(l["changes"]), stale=[]):
            a_, b_ = sorted([name, r["other"]], key=lambda s: int(s[3:]))
            hits.append({"a": a_, "b": b_, "key": r["key"], "kind": r["kind"], "change": r["change"], "to": r["to"],
                         "user": name, "file": r["file"], "sites": _sites(lanes, name, r)})
    seen, pairs = set(), []
    for h in hits:
        k = (h["a"], h["b"], h["key"])
        if k not in seen:
            seen.add(k)
            pairs.append(h)
    run("UNWIND $rows AS r MATCH (a:Lane {name:r.a}), (b:Lane {name:r.b}) "
        "CREATE (a)-[:COLLIDES {key:r.key, kind:r.kind, change:r.change, to:r.to}]->(b)", rows=pairs)

    # The file-lock baseline: two PRs touching a common .rs file.
    files = {n: l["files"] for n, l in lanes.items()}
    names = sorted(lanes, key=lambda s: int(s[3:]))
    lock_pairs = sum(1 for i, x in enumerate(names) for y in names[i + 1:] if files[x] & files[y])
    n_pairs = len(names) * (len(names) - 1) // 2
    gate_pairs = len({(h["a"], h["b"]) for h in pairs})
    run("CREATE (:Run {repo:$r, main:$m, at:timestamp(), open_prs:$o, lanes:$l, pairs:$p, lanes_flagged:$g, "
        "file_lock_flagged:$f})", r=a.repo, m=main_sha, o=len(prs), l=len(lanes), p=n_pairs, g=gate_pairs,
        f=lock_pairs)
    con.commit()
    con.close()

    result = {"repo": a.repo, "main": main_sha, "open_prs": len(prs), "rust_prs": len(lanes), "pairs": n_pairs,
              "lanes_flagged_pairs": gate_pairs, "file_lock_flagged_pairs": lock_pairs, "collisions": pairs,
              "skipped": skipped, "store": str(out), "seconds": round(time.time() - t0, 1),
              "prs": {n: {"title": l["pr"]["title"], "url": l["pr"]["url"], "changes": len(l["changes"]),
                          "uses": len(l["uses"])} for n, l in lanes.items()}}
    if a.verify:
        import shlex
        from lanes import verify
        result["verified"] = verify.verify(result, a.clone, shlex.split(a.cargo), Path(a.worktree).resolve(),
                                           log=lambda s: print(s, file=sys.stderr, flush=True))
    if a.json:
        print(json.dumps(result, indent=2))
    elif a.markdown:
        print(markdown(result))
    else:
        print(text(result))
    return result


def _sites(lanes: dict, name: str, r: dict) -> list[str]:
    """The files that make the collision: where the definition changes and where it is used."""
    me, other, k = lanes[name], lanes[r["other"]], r["key"]
    out = [x["changes"][k][2] for x in (me, other) if k in x["changes"]]
    out += [x["use_files"][k] for x in (me, other) if x["use_files"].get(k)]
    return sorted({f for f in out if f})


def _why(h: dict) -> str:
    what = {"rename": f"renames it to `{h['to']}`", "delete": "deletes it", "change": "changes its signature"}
    user = h["user"]
    other = h["b"] if user == h["a"] else h["a"]
    if h["kind"] == "uses-changed":
        return f"#{other[3:]} {what.get(h['change'], 'changes it')}; #{user[3:]} starts using it"
    if h["kind"] == "changes-used":
        return f"#{user[3:]} changes it; #{other[3:]} starts using it"
    return f"#{h['a'][3:]} and #{h['b'][3:]} both change it"


def text(r: dict) -> str:
    lines = [f"{r['repo']} @ {r['main'][:10]}: {r['open_prs']} open PRs, {r['rust_prs']} change Rust, "
             f"{r['pairs']} pairs ({r['seconds']} s)",
             f"  file locking would hold {r['file_lock_flagged_pairs']} pairs; Lanes holds {r['lanes_flagged_pairs']}"]
    for h in r["collisions"]:
        lines.append(f"  #{h['a'][3:]} x #{h['b'][3:]}  {h['key']}: {_why(h)}")
    if "verified" in r:
        from lanes import verify
        lines.append("  cargo check: " + verify.summary(r["verified"]))
        lines += [f"    #{v['a'][3:]} x #{v['b'][3:]}: {v['verdict']}" for v in r["verified"]]
    lines.append(f"  store: {r['store']}")
    return "\n".join(lines)


def markdown(r: dict) -> str:
    out = [f"### Lanes: {r['open_prs']} open PRs on `{r['repo']}`",
           "",
           f"{r['rust_prs']} change Rust code, so {r['pairs']} pairs could merge in either order. "
           f"File locking would hold {r['file_lock_flagged_pairs']} of them; Lanes holds "
           f"{r['lanes_flagged_pairs']}.", ""]
    if r["collisions"]:
        out += ["| PRs | Definition | Why main would break |", "|---|---|---|"]
        for h in r["collisions"]:
            a, b = r["prs"][h["a"]], r["prs"][h["b"]]
            out.append(f"| [#{h['a'][3:]}]({a['url']}) × [#{h['b'][3:]}]({b['url']}) | `{h['key']}` | {_why(h)} |")
    else:
        out.append("No pair of open PRs breaks the other. Each can merge in any order.")
    if "verified" in r:
        from lanes import verify
        out += ["", verify.markdown(r["verified"], r["prs"])]
    out += ["", f"<sub>main at `{r['main'][:10]}`, checked in {r['seconds']} s with Relate "
                f"(`rules/collisions.cypher`).</sub>"]
    return "\n".join(out)


if __name__ == "__main__":
    main()
