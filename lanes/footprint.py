"""A lane's footprint, from tree-sitter-rust on before/after versions of each changed file.

  changes : definitions this lane deleted, renamed, moved or re-signatured
            {key: (kind, to, file)}   key is `name` or `Owner::name` for methods/variants
  adds    : references this lane newly writes  {text: file}   bare names and `a::b` paths

Precision rule: a changed definition collides with a new reference only when the
reference can mean that definition: the same qualified path, or a bare name that is
defined exactly once in the repo (so `new`, `len`, `None` never match).
"""
from __future__ import annotations

import difflib
import json
import subprocess
from collections import Counter
from pathlib import Path

import tree_sitter_rust
from tree_sitter import Language, Parser

RUST = Language(tree_sitter_rust.language())
PARSER = Parser(RUST)

DEF_KINDS = {
    "function_item": "fn", "function_signature_item": "fn", "struct_item": "struct",
    "enum_item": "enum", "trait_item": "trait", "type_item": "type", "const_item": "const",
    "static_item": "static", "union_item": "union", "macro_definition": "macro",
    "enum_variant": "variant", "mod_item": "mod",
}
REF_NODES = {"identifier", "type_identifier", "field_identifier"}
PATH_NODES = {"scoped_identifier", "scoped_type_identifier"}


def _owner(node) -> str | None:
    p = node.parent
    while p is not None:
        if p.type == "impl_item":
            t = p.child_by_field_name("type")
            if t is not None:
                g = t.child_by_field_name("type") if t.type == "generic_type" else t
                return (g or t).text.decode().split("::")[-1]
        if p.type == "enum_item":
            return p.child_by_field_name("name").text.decode()
        if p.type == "trait_item":
            return p.child_by_field_name("name").text.decode()
        if p.type in ("function_item", "mod_item", "source_file"):
            return None
        p = p.parent
    return None


def _sig(node, src: bytes) -> str:
    body = node.child_by_field_name("body")
    # Adding a named field or an enum variant does not break existing users, so the
    # signature stops at `{`. A tuple struct's `(A, B)` stays: its constructor changes.
    keep_body = body is not None and body.type == "ordered_field_declaration_list"
    end = body.start_byte if body is not None and not keep_body else node.end_byte
    return " ".join(src[node.start_byte:end].decode("utf-8", "ignore").split())


def module_of(path: str) -> str:
    parts = path.removesuffix(".rs").split("/")
    return parts[-2] if parts[-1] in ("mod", "lib", "main") and len(parts) > 1 else parts[-1]


def defs(src: bytes, module: str = "") -> dict[str, tuple[str, str]]:
    """key -> (kind, signature). key is `module::name` or `Owner::name`."""
    out: dict[str, tuple[str, str]] = {}
    stack = [PARSER.parse(src).root_node]
    while stack:
        n = stack.pop()
        kind = DEF_KINDS.get(n.type)
        if kind:
            name = n.child_by_field_name("name")
            if name is not None:
                owner = _owner(n)
                nm = name.text.decode()
                key = f"{owner}::{nm}" if owner else (f"{module}::{nm}" if module else nm)
                if not (kind == "mod" and n.child_by_field_name("body") is None and key in out):
                    out[key] = (kind, _sig(n, src) if kind != "mod" else "mod " + key)
        stack.extend(n.children)
    return out


def refs(src: bytes) -> Counter:
    c: Counter = Counter()
    stack = [PARSER.parse(src).root_node]
    while stack:
        n = stack.pop()
        if n.type in PATH_NODES:
            parts = "".join(n.text.decode().split()).split("::")
            for i in range(len(parts) - 1):  # every `A::b` suffix pair
                c[f"{parts[i]}::{parts[i + 1]}"] += 1
        if n.type in REF_NODES:
            p = n.parent
            if not (p is not None and DEF_KINDS.get(p.type) and p.child_by_field_name("name") == n):
                c[n.text.decode()] += 1
        stack.extend(n.children)
    return c


def _git(repo: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", repo, *args], capture_output=True)


def _show(repo: str, rev: str, path: str) -> bytes:
    r = _git(repo, "show", f"{rev}:{path}")
    return r.stdout if r.returncode == 0 else b""


def changed_rs(repo: str, a: str, b: str) -> list[str]:
    out = _git(repo, "diff", "--name-only", a, b, "--", "*.rs").stdout.decode()
    return [p for p in out.splitlines() if p]


def name_index(repo: str, rev: str, cache_dir: Path) -> Counter:
    """How many times each bare name is defined in the repo at `rev` (cached). Modules count
    twice, so a bare name never means a module."""
    sha = _git(repo, "rev-parse", rev).stdout.decode().strip()
    f = cache_dir / f"names-{sha[:12]}.json"
    if f.exists():
        return Counter(json.loads(f.read_text()))
    files = _git(repo, "ls-tree", "-r", "--name-only", sha).stdout.decode().splitlines()
    c: Counter = Counter()
    for p in files:
        if p.endswith(".rs"):
            for key, (kind, _sig) in defs(_show(repo, sha, p)).items():
                # A module is reached through a path (`filter::apply`), never as a bare name:
                # counting it twice keeps a bare `filter` (an iterator's `.filter()`) off it.
                c[key.split("::")[-1]] += 2 if kind == "mod" else 1
    cache_dir.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(c))
    return c


def _blank(sig: str, name: str) -> str:
    return sig.replace(name, "_")


def diff_files(files):
    """files: [(path, before_bytes, after_bytes)] -> (changes, adds, after_keys)."""
    before_all, after_all, rb, ra, where = {}, {}, Counter(), Counter(), {}
    for p, sb, sa in files:
        mod = module_of(p)
        for k, v in defs(sb, mod).items():
            before_all[k] = (*v, p)
        for k, v in defs(sa, mod).items():
            after_all[k] = (*v, p)
        r0, r1 = refs(sb), refs(sa)
        rb.update(r0)
        ra.update(r1)
        for n, k in r1.items():
            if k > r0.get(n, 0):
                where.setdefault(n, p)
    changes: dict[str, tuple[str, str | None, str]] = {}
    removed = [k for k in before_all if k not in after_all]
    added = [k for k in after_all if k not in before_all]
    for k in removed:
        kind, sig, path = before_all[k]
        short = k.split("::")[-1]
        best, score = None, 0.0
        owner = k.rsplit("::", 1)[0] if "::" in k else ""
        for m in added:
            # A rename keeps its owner (sink::RouteSink -> sink::MatchedSink) or its name
            # (RouteSink::offer -> MatchedSink::offer, a moved function); anything else is a delete.
            m_owner, m_short = (m.rsplit("::", 1) if "::" in m else ("", m))
            if after_all[m][0] == kind and (m_owner == owner or m_short == short):
                s_ = difflib.SequenceMatcher(None, _blank(sig, short), _blank(after_all[m][1], m.split("::")[-1])).ratio()
                if s_ > score:
                    best, score = m, s_
        changes[k] = ("rename", best, path) if score >= 0.6 else ("delete", None, path)
    for k in before_all.keys() & after_all.keys():
        (k0, s0, p0), (k1, s1, p1) = before_all[k], after_all[k]
        if k0 != k1 or s0 != s1:
            changes[k] = ("change", None, p0)
    adds = {n: where[n] for n in where if ra[n] > rb.get(n, 0)}
    return changes, adds, set(after_all)


def file_footprint(path: str, before: bytes, after: bytes):
    return diff_files([(path, before, after)])


def footprint(repo: str, a: str, b: str):
    files = [(p, _show(repo, a, p), _show(repo, b, p)) for p in changed_rs(repo, a, b)]
    changes, adds, _ = diff_files(files)
    return changes, adds


def _batch_reader(repo: str):
    """One `git cat-file --batch` process for many blobs."""
    proc = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def read(rev: str, path: str) -> bytes:
        proc.stdin.write(f"{rev}:{path}\n".encode())
        proc.stdin.flush()
        head = proc.stdout.readline().split()
        if len(head) < 3 or head[1] != b"blob":
            return b""
        data = proc.stdout.read(int(head[2]))
        proc.stdout.read(1)
        return data
    return read, proc


def index_defs(repo: str, rev: str) -> list[dict]:
    """Every definition at `rev`, module-qualified, with `unique` = its bare name is defined once
    and it is not a module."""
    sha = _git(repo, "rev-parse", rev).stdout.decode().strip()
    files = _git(repo, "ls-tree", "-r", "--name-only", sha).stdout.decode().splitlines()
    read, proc = _batch_reader(repo)
    rows, count = {}, Counter()
    for p in files:
        if p.endswith(".rs"):
            for key, (kind, _sig) in defs(read(sha, p), module_of(p)).items():
                rows.setdefault(key, {"key": key, "name": key.split("::")[-1], "kind": kind, "file": p})
                count[key.split("::")[-1]] += 1
    proc.stdin.close()
    proc.wait()
    for r in rows.values():
        r["unique"] = count[r["name"]] <= 1 and r["kind"] != "mod"
    return list(rows.values())


def collisions(fp_x, fp_y, index: Counter | None = None):
    """Changed definitions in one lane that the other lane newly references."""
    def hit(changes, adds):
        out = set()
        for key, (kind, to, path) in changes.items():
            short = key.split("::")[-1]
            unique = index is None or index.get(short, 0) <= 1
            if key in adds or (unique and short in adds):
                out.add((key, kind, to, path))
        return out
    (cx, ax), (cy, ay) = fp_x, fp_y
    return sorted(hit(cx, ay) | hit(cy, ax), key=str)
