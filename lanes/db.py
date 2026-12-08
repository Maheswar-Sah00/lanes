"""Thin client for one shared `relate serve` (HTTP Query API v2).

Every agent's hook talks to the same server, because a Relate store has one
writer: the server is the one process that owns the store.
"""
from __future__ import annotations

import base64
import os
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
URL = os.environ.get("LANES_URL", "http://127.0.0.1:7491")
TOKEN_FILE = Path(os.environ.get("LANES_TOKEN_FILE", ROOT / ".lanes" / "store.auth-token"))
BASE = f"{URL}/db/neo4j/query/v2"

_session = requests.Session()


class Conflict(Exception):
    """Relate refused a commit because another transaction wrote the same thing."""


class QueryError(Exception):
    pass


def _auth() -> str:
    raw = TOKEN_FILE.read_text().strip()
    if ":" not in raw:
        raw = f"relate:{raw}"
    return "Basic " + base64.b64encode(raw.encode()).decode()


def _post(path: str, body: dict | None = None) -> dict:
    r = _session.post(BASE + path, json=body or {}, headers={"Authorization": _auth()}, timeout=10)
    data = r.json() if r.content else {}
    if r.status_code >= 400 or data.get("errors"):
        errs = data.get("errors") or [data]
        msg = "; ".join(str(e.get("message", e)) for e in errs)
        if "conflict" in msg.lower():
            raise Conflict(msg)
        raise QueryError(f"HTTP {r.status_code}: {msg}")
    return data


def rows(data: dict) -> list[dict]:
    d = data.get("data") or {}
    fields = d.get("fields", [])
    return [dict(zip(fields, v)) for v in d.get("values", [])]


def run(statement: str, **params) -> list[dict]:
    """One auto-committed statement."""
    return rows(_post("", {"statement": statement, "parameters": params}))


class Tx:
    """Explicit transaction: Relate checks write-write conflicts at commit."""

    def __enter__(self) -> "Tx":
        data = _post("/tx")
        self.id = data["transaction"]["id"]
        self.done = False
        return self

    def run(self, statement: str, **params) -> list[dict]:
        return rows(_post(f"/tx/{self.id}", {"statement": statement, "parameters": params}))

    def commit(self) -> None:
        _post(f"/tx/{self.id}/commit")
        self.done = True

    def __exit__(self, exc_type, exc, tb) -> None:
        if not self.done:
            try:
                _session.delete(f"{BASE}/tx/{self.id}", headers={"Authorization": _auth()}, timeout=5)
            except Exception:
                pass
