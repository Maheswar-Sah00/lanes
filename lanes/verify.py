"""`lanes prs --verify`: ask the compiler about every pair of open PRs the gate holds.

Open PRs are usually behind main, so their heads rarely merge with each other cleanly for reasons
that have nothing to do with the pair (each conflicts with main's drift). Instead of resolving
those conflicts for the authors, each pair gets a differential check on today's main:

  A   main + the files PR a changes in the crates the collision is in
  B   main + the files PR b changes in those crates
  AB  main + both

`cargo check --tests` runs on each. An error that appears in AB and in neither A nor B is caused
by the pair, and by nothing else: stale code in either branch breaks A or B too, and is
subtracted. So the verdict is one of

  breaks       AB has errors neither PR has alone: main breaks when the second one merges
  compiles     AB adds no error: the compiler does not see this pair (a false hold, or a
               conflict only tests or a person would catch)
  conflict     both PRs edit the same file and git stops the merge: not silent
  inconclusive cargo failed before it reached the code (build script, toolchain, timeout)

  python lanes/verify.py --from-json result.json --clone demo/relate [--cargo "cargo"] [--json]
"""
from __future__ import annotations

import argparse
import json
import re
import shlex
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ERR = re.compile(r"^(?P<file>[^\s:][^:]*\.rs):\d+:\d+: error(?:\[(?P<code>E\d+)\])?: (?P<msg>.*)$")


def _git(repo, *args, check=True) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                          check=check).stdout


def crate_of(clone: str, rev: str, path: str) -> tuple[str, str] | None:
    """(crate directory, package name) of the nearest Cargo.toml above path, at rev."""
    parts = path.split("/")[:-1]
    while parts:
        d = "/".join(parts)
        toml = subprocess.run(["git", "-C", clone, "show", f"{rev}:{d}/Cargo.toml"], capture_output=True,
                              text=True, encoding="utf-8")
        if toml.returncode == 0:
            pkg = tomllib.loads(toml.stdout).get("package", {}).get("name")
            if pkg:
                return d, pkg
        parts.pop()
    return None


def region(path: str, crate: str) -> str:
    """The part of a crate a file belongs to: its library (src), or its tests, benches or examples.
    Only that part of each PR is laid on main, so a PR's unrelated library edits, stale against
    today's main, cannot stop the test binaries the collision lives in from compiling."""
    rest = path[len(crate) + 1:].split("/")
    return f"{crate}/{rest[0]}" if len(rest) > 1 else crate


def pr_files(clone: str, base: str, head: str, dirs: list[str]) -> dict[str, str | None]:
    """path -> blob at head (None: deleted) for every file the PR changes under dirs."""
    out = _git(clone, "diff", "--name-status", "--no-renames", base, head, "--", *dirs)
    files = {}
    for line in out.splitlines():
        st, path = line.split("\t", 1)
        files[path] = None if st == "D" else f"{head}:{path}"
    return files


def apply(wt: Path, clone: str, main: str, sets: list[dict[str, str | None]]) -> list[str]:
    """Reset the worktree to main and lay the PRs' files on top. Returns files git can't merge."""
    _git(wt, "reset", "-q", "--hard", main)
    _git(wt, "clean", "-qfd")
    conflicts = []
    paths = {p for s in sets for p in s}
    for p in sorted(paths):
        vers = [s[p] for s in sets if p in s]
        dst = wt / p
        if len(vers) == 2 and vers[0] != vers[1]:
            if None in vers:  # one deletes, one edits
                conflicts.append(p)
                continue
            base = subprocess.run(["git", "-C", clone, "show", f"{main}:{p}"], capture_output=True).stdout
            tmp = wt.parent / "_merge"
            tmp.mkdir(exist_ok=True)
            for n, b in (("base", base), ("a", _blob(clone, vers[0])), ("b", _blob(clone, vers[1]))):
                (tmp / n).write_bytes(b)
            m = subprocess.run(["git", "merge-file", "-p", str(tmp / "a"), str(tmp / "base"), str(tmp / "b")],
                               capture_output=True)
            if m.returncode != 0:
                conflicts.append(p)
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(m.stdout)
        elif vers[0] is None:
            dst.unlink(missing_ok=True)
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(_blob(clone, vers[0]))
    return conflicts


def _blob(clone: str, spec: str) -> bytes:
    return subprocess.run(["git", "-C", clone, "show", spec], capture_output=True, check=True).stdout


def check(cargo: list[str], wt: Path, pkgs: list[str], timeout: int) -> tuple[set | None, str]:
    """cargo check --tests on the packages: the set of (file, code, message) errors, or None."""
    cmd = [*cargo, "check", "--tests", "--keep-going", "--message-format=short", *[x for p in pkgs for x in ("-p", p)]]
    try:
        p = subprocess.run(cmd, cwd=wt, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env={**__import__("os").environ, "CARGO_TERM_COLOR": "never"})
    except subprocess.TimeoutExpired:
        return None, "timeout"
    errs = set()
    for line in p.stderr.splitlines():
        m = ERR.match(line.strip())
        if m:
            errs.add((m["file"].replace("\\", "/"), m["code"] or "", m["msg"]))
    if p.returncode != 0 and not errs:
        return None, "\n".join(p.stderr.splitlines()[-8:])
    return errs, ""


def verify(result: dict, clone: str, cargo: list[str], wt: Path, timeout: int = 3600, only=None, log=print) -> list:
    main = result["main"]
    if not wt.exists():
        _git(clone, "worktree", "add", "-q", "--detach", str(wt), main)
    pairs: dict[tuple, list] = {}
    for h in result["collisions"]:
        pairs.setdefault((h["a"], h["b"]), []).append(h)
    out = []
    for (a, b), hs in sorted(pairs.items(), key=lambda kv: (int(kv[0][0][3:]), int(kv[0][1][3:]))):
        if only and f"{a[3:]}x{b[3:]}" not in only:
            continue
        t0 = time.time()
        sites = sorted({f for h in hs for f in (h.get("sites") or [h["file"]])})
        found = {f: c for f in sites if (c := crate_of(clone, main, f))}
        pkgs = sorted({c[1] for c in found.values()})
        dirs = sorted({region(f, c[0]) for f, c in found.items()})
        sets = []
        for pr in (a, b):
            head = _git(clone, "rev-parse", f"refs/lanes/pr/{pr[3:]}").strip()
            base = _git(clone, "merge-base", main, head).strip()
            sets.append(pr_files(clone, base, head, dirs))
        row = {"a": a, "b": b, "keys": sorted({h["key"] for h in hs}), "crates": pkgs, "regions": dirs,
               "files": {a: sorted(sets[0]), b: sorted(sets[1])}}
        errs = {}
        for name, s in (("A", [sets[0]]), ("B", [sets[1]]), ("AB", sets)):
            conflicts = apply(wt, clone, main, s)
            if conflicts:
                row.update(verdict="conflict", conflicts=conflicts)
                break
            e, why = check(cargo, wt, pkgs, timeout)
            log(f"  #{a[3:]} x #{b[3:]} {name}: {'?' if e is None else len(e)} errors ({time.time() - t0:.0f} s)")
            if e is None:
                row.update(verdict="inconclusive", why=f"{name}: {why}")
                break
            errs[name] = e
        if "verdict" not in row:
            new = sorted(errs["AB"] - errs["A"] - errs["B"])
            names = {h["key"].split("::")[-1] for h in hs}
            # An error in a library means nothing that depends on it (its tests) was compiled at all,
            # so "no new error" would only mean "not looked at".
            masked = sorted({f for e in errs.values() for f, _, _ in e if "/src/" in f}
                            ) if any("/tests/" in s for s in sites) else []
            named = [e for e in new if any(n in e[2] for n in names)]
            alone = errs["A"] | errs["B"]
            # "breaks" needs a new error that names the collision; "compiles" needs all three clean,
            # since an error in either PR alone can stop rustc before it reaches the collision.
            if named:
                verdict = "breaks"
            elif not new and not alone and not errs["AB"]:
                verdict = "compiles"
            else:
                verdict = "inconclusive"
                row["why"] = ("a library does not build on main with these files, so the tests were not compiled: "
                              + ", ".join(masked[:3])) if masked else (
                    f"{len(alone)} errors with one PR alone (stale against main), so a clean result proves nothing"
                    if not new else f"{len(new)} new errors, none naming the collision")
            row.update(verdict=verdict, variants={k: [list(x) for x in sorted(v)][:10] for k, v in errs.items()},
                       alone={"A": len(errs["A"]), "B": len(errs["B"])},
                       errors=[{"file": f, "code": c, "message": m, "names_key": any(n in m for n in names)}
                               for f, c, m in new][:20],
                       new_errors=len(new))
        row["seconds"] = round(time.time() - t0, 1)
        out.append(row)
        log(f"  #{a[3:]} x #{b[3:]}: {row['verdict']}")
    _git(wt, "reset", "-q", "--hard", main)
    return out


def summary(rows: list) -> str:
    n = {v: sum(r["verdict"] == v for r in rows) for v in ("breaks", "compiles", "conflict", "inconclusive")}
    return (f"{n['breaks']} of {len(rows)} held pairs fail `cargo check` together and pass apart; "
            f"{n['compiles']} compile, {n['conflict']} stop at a git conflict, {n['inconclusive']} inconclusive")


def markdown(rows: list, prs: dict) -> str:
    out = ["#### What the compiler says", "", summary(rows) + ".", "",
           "| PRs | cargo check on main + both | First error only the pair causes |", "|---|---|---|"]
    for r in rows:
        link = " × ".join(f"[#{p[3:]}]({prs[p]['url']})" for p in (r["a"], r["b"]))
        first = ""
        if r.get("errors"):
            e = next((e for e in r["errors"] if e["names_key"]), r["errors"][0])
            msg = e["message"] if len(e["message"]) < 120 else e["message"][:117].rsplit(",", 1)[0] + ", …"
            first = f"`{e['file'].split('/')[-1]}`: error{('[' + e['code'] + ']') if e['code'] else ''}: {msg}"
        elif r["verdict"] == "conflict":
            first = "git conflict in " + ", ".join(f"`{c.split('/')[-1]}`" for c in r["conflicts"])
        elif r.get("why"):
            first = r["why"].split(":")[0]
        first = first.replace("|", "\\|")
        out.append(f"| {link} | **{r['verdict']}** | {first} |")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lanes verify")
    ap.add_argument("--from-json", required=True, help="a `lanes prs --json` result")
    ap.add_argument("--clone", default=str(ROOT / "demo" / "relate"))
    ap.add_argument("--worktree", default=str(ROOT / ".lanes" / "verify-wt"))
    ap.add_argument("--cargo", default="cargo", help='how to run cargo, e.g. "docker exec -w /src rust cargo"')
    ap.add_argument("--timeout", type=int, default=3600)
    ap.add_argument("--only", nargs="*", help="pairs as AxB, e.g. 1349x1375")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--markdown", action="store_true")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if not shutil.which(shlex.split(a.cargo)[0]):
        sys.exit(f"lanes verify: {a.cargo!r} not found")
    result = json.loads(Path(a.from_json).read_text(encoding="utf-8"))
    rows = verify(result, a.clone, shlex.split(a.cargo), Path(a.worktree).resolve(), a.timeout, a.only,
                  log=lambda s: print(s, file=sys.stderr, flush=True))
    if a.json:
        print(json.dumps({"main": result["main"], "repo": result["repo"], "pairs": rows}, indent=2))
    elif a.markdown:
        print(markdown(rows, result["prs"]))
    else:
        print(summary(rows))
        for r in rows:
            print(f"  #{r['a'][3:]} x #{r['b'][3:]}: {r['verdict']}"
                  + (f" ({r['new_errors']} new errors)" if r.get("new_errors") else ""))
    return rows


if __name__ == "__main__":
    main()
