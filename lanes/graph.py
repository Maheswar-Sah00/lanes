"""Everything Lanes knows lives in one Relate graph. These are its only queries.

  (:Lane {name, base, status})            one agent's worktree; status active|landed
  (:Def {key, name, kind, file, unique})  a definition in the repo (module- or owner-qualified key)
  (:Lane)-[:CHANGES {kind, to, file}]->(:Def)   renamed / deleted / re-signatured in this lane
  (:Lane)-[:USES {file}]->(:Def)                newly referenced in this lane
  (:Claim {key, lane})                    unique per key: Relate settles two lanes racing to change one Def
  (:Hold {id, lane, other, key, kind, reason, status})   an edit waiting for a person
  (:Lane)-[:WAITS_FOR {hold}]->(:Lane)    a held lane waits for another; a cycle is a deadlock
"""
from __future__ import annotations

import time
import uuid

from pathlib import Path

from lanes import db

RULES = Path(__file__).resolve().parent.parent / "rules"


def rule(name: str) -> str:
    """The gate's queries live in rules/*.cypher, so judges can read and run them as is."""
    return (RULES / f"{name}.cypher").read_text()

SCHEMA = [
    "CREATE CONSTRAINT lane_name IF NOT EXISTS FOR (l:Lane) REQUIRE l.name IS UNIQUE",
    "CREATE CONSTRAINT def_key IF NOT EXISTS FOR (d:Def) REQUIRE d.key IS UNIQUE",
    "CREATE CONSTRAINT claim_key IF NOT EXISTS FOR (c:Claim) REQUIRE c.key IS UNIQUE",
    "CREATE CONSTRAINT hold_id IF NOT EXISTS FOR (h:Hold) REQUIRE h.id IS UNIQUE",
    "CREATE INDEX def_name IF NOT EXISTS FOR (d:Def) ON (d.name)",
]


def ensure_schema() -> None:
    for s in SCHEMA:
        try:
            db.run(s)
        except db.QueryError as e:
            if "already" not in str(e).lower():
                raise


def load_index(defs: list[dict], batch: int = 2000) -> None:
    """defs: [{key, name, kind, file, unique}] at the base commit."""
    for i in range(0, len(defs), batch):
        db.run(
            "UNWIND $rows AS r MERGE (d:Def {key: r.key}) "
            "SET d.name = r.name, d.kind = r.kind, d.file = r.file, d.unique = r.unique",
            rows=defs[i:i + batch],
        )


def upsert_lane(name: str, base: str) -> None:
    db.run("MERGE (l:Lane {name:$n}) SET l.base=$b, l.status='active', l.since=timestamp()", n=name, b=base)


def record_file(lane: str, path: str, changes: dict, uses: list[str]) -> None:
    """Replace this lane's footprint for one file, atomically (one transaction)."""
    for attempt in range(5):
        try:
            with db.Tx() as tx:
                tx.run("MATCH (:Lane {name:$l})-[r:CHANGES|USES {file:$f}]->() DELETE r", l=lane, f=path)
                if changes:
                    tx.run(
                        "MATCH (l:Lane {name:$l}) UNWIND $rows AS r "
                        "MERGE (d:Def {key:r.key}) ON CREATE SET d.name=r.name, d.file=$f, d.unique=true "
                        "CREATE (l)-[:CHANGES {kind:r.kind, to:r.to, file:$f, at:timestamp()}]->(d)",
                        l=lane, f=path,
                        rows=[{"key": k, "name": k.split("::")[-1], "kind": v[0], "to": v[1]} for k, v in changes.items()],
                    )
                if uses:
                    tx.run(
                        "MATCH (l:Lane {name:$l}) UNWIND $keys AS k MATCH (d:Def {key:k}) "
                        "CREATE (l)-[:USES {file:$f, at:timestamp()}]->(d)",
                        l=lane, f=path, keys=uses,
                    )
                tx.commit()
            return
        except db.Conflict:
            time.sleep(0.05 * (attempt + 1))
    raise RuntimeError("could not record footprint after 5 conflicts")


def record_lane(lane: str, changes: dict, uses: dict[str, str]) -> None:
    """Replace this lane's whole footprint in one transaction.
    changes: {key: (kind, to, file)}; uses: {def_key: file}."""
    for attempt in range(5):
        try:
            with db.Tx() as tx:
                tx.run("MATCH (:Lane {name:$l})-[r:CHANGES|USES]->() DELETE r", l=lane)
                if changes:
                    tx.run(
                        "MATCH (l:Lane {name:$l}) UNWIND $rows AS r "
                        "MERGE (d:Def {key:r.key}) ON CREATE SET d.name=r.name, d.file=r.file, d.unique=true "
                        "CREATE (l)-[:CHANGES {kind:r.kind, to:r.to, file:r.file, at:timestamp()}]->(d)",
                        l=lane, rows=[{"key": k, "name": k.split("::")[-1], "kind": v[0], "to": v[1], "file": v[2]}
                                      for k, v in changes.items()],
                    )
                if uses:
                    tx.run(
                        "MATCH (l:Lane {name:$l}) UNWIND $rows AS r MATCH (d:Def {key:r.key}) "
                        "CREATE (l)-[:USES {file:r.file, at:timestamp()}]->(d)",
                        l=lane, rows=[{"key": k, "file": f} for k, f in uses.items()],
                    )
                tx.commit()
            return
        except db.Conflict:
            time.sleep(0.05 * (attempt + 1))
    raise RuntimeError("could not record footprint after 5 conflicts")


def resolve(refs: list[str]) -> list[str]:
    """Reference texts -> Def keys they can mean: an exact qualified key, or a bare name defined once."""
    if not refs:
        return []
    rows = db.run(rule("resolve"), refs=refs)
    return [r["key"] for r in rows]


def conflicts_for(lane: str, use_keys: list[str], change_keys: list[str], stale: list[str] = ()) -> list[dict]:
    """Both directions: I use what you changed; I change what you use (or also change).
    `stale`: landed lanes whose commits this lane does not contain yet."""
    return db.run(rule("collisions"), lane=lane, uses=use_keys, changes=change_keys, stale=list(stale))


def claim(lane: str, keys: list[str]) -> dict[str, str]:
    """Claim the definitions this edit changes. Returns {key: owner} for keys another lane owns.
    Each claim is its own explicit transaction, so two lanes racing for one key cannot both win."""
    lost = {}
    for k in keys:
        owner = db.run("MATCH (c:Claim {key:$k}) RETURN c.lane AS lane", k=k)
        if owner:
            if owner[0]["lane"] != lane:
                lost[k] = owner[0]["lane"]
            continue
        try:
            with db.Tx() as tx:
                tx.run("CREATE (:Claim {key:$k, lane:$l, at:timestamp()})", k=k, l=lane)
                tx.commit()
        except (db.Conflict, db.QueryError) as e:
            o = db.run("MATCH (c:Claim {key:$k}) RETURN c.lane AS lane", k=k)
            lost[k] = o[0]["lane"] if o else f"(race: {e})"
    return lost


def open_hold(lane: str, other: str, key: str, kind: str, reason: str) -> str:
    hid = uuid.uuid4().hex[:8]
    db.run(
        "MATCH (a:Lane {name:$lane}), (b:Lane {name:$other}) "
        "CREATE (h:Hold {id:$id, lane:$lane, other:$other, key:$key, kind:$kind, reason:$reason, status:'waiting', at:timestamp()}) "
        "CREATE (a)-[:WAITS_FOR {hold:$id}]->(b)",
        id=hid, lane=lane, other=other, key=key, kind=kind, reason=reason,
    )
    return hid


def deadlock(lane: str) -> list[str] | None:
    """A cycle of WAITS_FOR through this lane: every lane in it is waiting on the next."""
    rows = db.run(rule("deadlock"), lane=lane)
    return rows[0]["cycle"] if rows else None


def mark_deadlock(hid: str, cycle: list[str]) -> None:
    db.run("MATCH (h:Hold {id:$id}) SET h.status='deadlock', h.cycle=$c, h.decided=timestamp()", id=hid, c=cycle)
    db.run("MATCH ()-[w:WAITS_FOR {hold:$id}]->() DELETE w", id=hid)


def hold_status(hid: str) -> str:
    r = db.run("MATCH (h:Hold {id:$id}) RETURN h.status AS s", id=hid)
    return r[0]["s"] if r else "gone"


def decide(hid: str, status: str) -> None:
    db.run("MATCH (h:Hold {id:$id}) SET h.status=$s, h.decided=timestamp()", id=hid, s=status)
    if status not in ("waiting", "wait"):
        db.run("MATCH ()-[w:WAITS_FOR {hold:$id}]->() DELETE w", id=hid)


def land(lane: str, sha: str = "") -> None:
    """The lane merged at commit `sha`. Its changes stay in the graph: a lane whose branch does
    not contain `sha` yet still conflicts with them until it rebases. Claims and holds are released."""
    db.run("MATCH (l:Lane {name:$l}) SET l.status='landed', l.landed=timestamp(), l.landed_sha=$s", l=lane, s=sha)
    db.run("MATCH (c:Claim {lane:$l}) DELETE c", l=lane)
    db.run("MATCH (h:Hold {other:$l}) WHERE h.status IN ['waiting', 'wait'] SET h.status='landed', h.decided=timestamp()", l=lane)
    db.run("MATCH ()-[w:WAITS_FOR]->(:Lane {name:$l}) DELETE w", l=lane)


def lane_exists(lane: str) -> bool:
    return bool(db.run("MATCH (l:Lane {name:$l}) RETURN l.name AS n", l=lane))


def landed_lanes() -> list[dict]:
    return db.run("MATCH (l:Lane {status:'landed'}) RETURN l.name AS name, l.landed_sha AS sha")


def state() -> dict:
    lanes = db.run("MATCH (l:Lane) RETURN l.name AS name, l.status AS status, l.base AS base ORDER BY name")
    edges = db.run(
        "MATCH (l:Lane)-[r:CHANGES|USES]->(d:Def) "
        "RETURN l.name AS lane, type(r) AS rel, d.key AS key, r.kind AS kind, r.to AS to, r.file AS file"
    )
    holds = db.run(
        "MATCH (h:Hold) RETURN h.id AS id, h.lane AS lane, h.other AS other, h.key AS key, h.kind AS kind, "
        "h.reason AS reason, h.status AS status, h.at AS at, h.cycle AS cycle ORDER BY h.at DESC LIMIT 20"
    )
    waits = db.run("MATCH (a:Lane)-[w:WAITS_FOR]->(b:Lane) RETURN a.name AS a, b.name AS b, w.hold AS hold")
    claims = db.run("MATCH (c:Claim) RETURN c.key AS key, c.lane AS lane")
    ndefs = db.run("MATCH (d:Def) RETURN count(d) AS n")[0]["n"]
    return {"lanes": lanes, "edges": edges, "holds": holds, "waits": waits, "claims": claims, "defs": ndefs}
