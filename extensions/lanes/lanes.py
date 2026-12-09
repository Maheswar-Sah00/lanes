#!/usr/bin/env python3
"""lanes — a Relate extension (MCP stdio client).

Scaffolded by `relate extension init lanes`. The package is
`extension.json` (the manifest the host parses — mount name, MCP revision,
flag table, commit policy) plus this executable (the file the host spawns);
`README.md` is the quickstart and is not part of the install.

Glue: the transport contract lives in docs/api/extensions/spec.md, "The Transport contract". The transport and
the minimal client below are generated inline — no published client
dependency to install or manage: re-scaffold with `relate extension init`
or copy that section when the contract changes.

Edit `walk()`; everything above it is the generated glue. Standard library
only: python3 is the whole runtime.
"""

from __future__ import annotations

import json
import sys
from typing import Any

# The MCP revision this package speaks — the manifest's `protocol` and the
# handshake's `protocolVersion`. A host that answers another revision fails
# the handshake instead of downgrading.
PROTOCOL_VERSION = "2025-06-18"
NAME = "lanes"
VERSION = "0.1.0"


def read_envelope() -> dict[str, Any]:
    """The host's request envelope: the manifest's resolved flag values, one
    JSON line on stdin, written before the session starts."""
    line = sys.stdin.readline()
    if not line:
        raise SystemExit("mcp: the host wrote no request envelope")
    return json.loads(line)


class Client:
    """The minimal MCP client: one JSON-RPC line per message, ids echoed.

    The host is the MCP server — it alone owns the store — so every call
    below is a `tools/call` on its five-tool table. The handshake publishes
    the mount's caps and the store's capacity; both stay on the client after
    `start()` so a walk can size its work against them.
    """

    def __init__(self) -> None:
        self._next_id = 0
        self.caps: dict[str, Any] = {}
        self.capacity: dict[str, Any] = {}

    def _send(self, message: dict[str, Any]) -> None:
        sys.stdout.write(json.dumps(message, separators=(",", ":")) + "\n")
        sys.stdout.flush()

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._next_id += 1
        request_id = self._next_id
        self._send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        while True:
            line = sys.stdin.readline()
            if not line:
                raise SystemExit(f"mcp: the host closed the session before answering {method}")
            message = json.loads(line)
            if message.get("id") != request_id:
                continue  # a notification, or an answer nobody asked for
            if "error" in message:
                raise SystemExit(f"mcp: {method} refused: {json.dumps(message['error'])}")
            return message.get("result", {})

    def start(self) -> dict[str, Any]:
        """Read the envelope, run the initialize handshake, confirm it."""
        envelope = read_envelope()
        result = self.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": NAME, "version": VERSION},
            },
        )
        answered = result.get("protocolVersion")
        if answered != PROTOCOL_VERSION:
            raise SystemExit(f"mcp: the host speaks {answered!r}, not {PROTOCOL_VERSION!r}")
        self.caps = result.get("caps", {})
        self.capacity = result.get("capacity", {})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return envelope

    def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """One `tools/call`; returns the tool's JSON result."""
        result = self.request("tools/call", {"name": tool, "arguments": arguments})
        for block in result.get("content", []):
            if block.get("type") == "text":
                return json.loads(block["text"])
        raise SystemExit(f"mcp: '{tool}' answered no text content")


# The gate. Identical to rules/collisions.cypher (checks/c8_extension.py compares them).
COLLISIONS = """CALL {
  MATCH (o:Lane)-[c:CHANGES]->(d:Def)
  WHERE (o.status = 'active' OR o.name IN $stale) AND o.name <> $lane AND d.key IN $uses
  RETURN o.name AS other, o.status AS status, d.key AS key, 'uses-changed' AS kind, c.kind AS change, c.to AS to, c.file AS file
  UNION
  MATCH (o:Lane)-[u:USES]->(d:Def)
  WHERE (o.status = 'active' OR o.name IN $stale) AND o.name <> $lane AND d.key IN $changes
  RETURN o.name AS other, o.status AS status, d.key AS key, 'changes-used' AS kind, null AS change, null AS to, u.file AS file
  UNION
  MATCH (o:Lane)-[c:CHANGES]->(d:Def)
  WHERE (o.status = 'active' OR o.name IN $stale) AND o.name <> $lane AND d.key IN $changes
  RETURN o.name AS other, o.status AS status, d.key AS key, 'both-change' AS kind, c.kind AS change, c.to AS to, c.file AS file
}
RETURN other, status, key, kind, change, to, file"""

# A WAITS_FOR cycle through a lane. Identical to rules/deadlock.cypher.
DEADLOCK = """MATCH p = (l:Lane {name:$lane})-[:WAITS_FOR*1..8]->(l)
RETURN [n IN nodes(p) | n.name] AS cycle
LIMIT 1"""

LANES = """MATCH (l:Lane) WHERE l.status = 'active' AND (size($only) = 0 OR l.name IN $only)
OPTIONAL MATCH (l)-[:USES]->(u:Def)
WITH l, collect(DISTINCT u.key) AS uses
OPTIONAL MATCH (l)-[:CHANGES]->(c:Def)
RETURN l.name AS lane, uses, collect(DISTINCT c.key) AS changes
ORDER BY lane"""

RECORD = """UNWIND $rows AS r
MATCH (a:Lane {name: r.a}), (b:Lane {name: r.b})
MERGE (a)-[c:COLLIDES {key: r.key}]->(b)
SET c.kind = r.kind, c.change = r.change, c.to = r.to
RETURN count(c) AS recorded"""

WHAT = {"rename": "renamed it to {to}", "delete": "deleted it", "change": "changed its signature"}


def walk(client: Client, envelope: dict[str, Any]) -> None:
    only = envelope.get("lane") or []
    lanes = client.call("read_cypher", {"statement": LANES, "parameters": {"only": only}}).get("rows", [])
    pairs: dict[tuple[str, str, str], dict[str, Any]] = {}
    lines = []
    for l in lanes:
        rows = client.call("read_cypher", {"statement": COLLISIONS, "parameters": {
            "lane": l["lane"], "uses": l["uses"], "changes": l["changes"], "stale": []}}).get("rows", [])
        for r in rows:
            a, b = sorted([l["lane"], r["other"]])
            if (a, b, r["key"]) in pairs:
                continue
            pairs[(a, b, r["key"])] = {"a": a, "b": b, "key": r["key"], "kind": r["kind"],
                                      "change": r.get("change"), "to": r.get("to")}
            if r["kind"] == "uses-changed":
                why = f"{r['other']} {WHAT.get(r.get('change'), 'changed it').format(to=r.get('to'))}; {l['lane']} uses it"
            elif r["kind"] == "changes-used":
                why = f"{l['lane']} changes it; {r['other']} uses it"
            else:
                why = f"both {l['lane']} and {r['other']} change it"
            lines.append(f"  hold  {r['key']}: {why}")
    cycles = []
    for l in lanes:
        rows = client.call("read_cypher", {"statement": DEADLOCK, "parameters": {"lane": l["lane"]}}).get("rows", [])
        if rows and sorted(rows[0]["cycle"][:-1]) not in [sorted(c[:-1]) for c in cycles]:
            cycles.append(rows[0]["cycle"])
    recorded = 0
    if envelope.get("record") and pairs:
        out = client.call("write_cypher", {"statement": RECORD, "parameters": {"rows": list(pairs.values())}})
        recorded = len(pairs) if out is not None else 0
    held = len({(p["a"], p["b"]) for p in pairs.values()})
    n = len(lanes)
    text = [f"lanes: {n} active lanes, {n * (n - 1) // 2} pairs, {held} would break each other"]
    text += lines
    text += [f"  deadlock  {' -> '.join(c)}" for c in cycles]
    if recorded:
        text.append(f"  recorded {recorded} COLLIDES relationships")
    client.call("report_output", {"text": "\n".join(text), "starters": [
        "MATCH (a:Lane)-[c:COLLIDES]->(b:Lane) RETURN a.name, b.name, c.key, c.kind",
        "MATCH p = (:Lane)-[:USES]->(:Def)<-[:CHANGES]-(:Lane) RETURN p LIMIT 25",
    ]})


def main() -> None:
    client = Client()
    walk(client, client.start())


if __name__ == "__main__":
    main()
