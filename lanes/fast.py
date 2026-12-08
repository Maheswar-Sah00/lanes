"""Minimal HTTP client for the hook path: stdlib socket + json only, so a hook
process starts in ~0.3 s on Windows (requests/http.client add ~0.4-1 s of imports)."""
from __future__ import annotations

import base64
import json
import os
import socket
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOST, PORT = "127.0.0.1", int(os.environ.get("LANES_PORT", "7491"))
TOKEN_FILE = Path(os.environ.get("LANES_TOKEN_FILE", ROOT / ".lanes" / "store.auth-token"))


def _auth() -> str:
    raw = TOKEN_FILE.read_text().strip()
    if ":" not in raw:
        raw = f"relate:{raw}"
    return base64.b64encode(raw.encode()).decode()


def run(statement: str, **params) -> list[dict]:
    body = json.dumps({"statement": statement, "parameters": params}).encode()
    head = (
        f"POST /db/neo4j/query/v2 HTTP/1.1\r\nHost: {HOST}:{PORT}\r\n"
        f"Authorization: Basic {_auth()}\r\nContent-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n"
    ).encode()
    with socket.create_connection((HOST, PORT), timeout=5) as s:
        s.sendall(head + body)
        chunks = []
        while True:
            b = s.recv(65536)
            if not b:
                break
            chunks.append(b)
    raw = b"".join(chunks)
    header, _, payload = raw.partition(b"\r\n\r\n")
    if b"transfer-encoding: chunked" in header.lower():
        out, rest = b"", payload
        while rest:
            size_line, _, rest = rest.partition(b"\r\n")
            n = int(size_line.split(b";")[0], 16)
            if n == 0:
                break
            out, rest = out + rest[:n], rest[n + 2:]
        payload = out
    data = json.loads(payload or b"{}")
    if data.get("errors"):
        raise RuntimeError(data["errors"])
    d = data.get("data") or {}
    return [dict(zip(d.get("fields", []), v)) for v in d.get("values", [])]
