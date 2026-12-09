"""Claude Code hook. `hook.py pre` / `hook.py post` forwards the event to the Lanes daemon.

Stdlib socket + json only, so the process starts in ~0.3 s on Windows; the parser and
the graph client stay warm in the daemon. If the daemon is down the edit goes through
(fail open) and Claude Code shows a one-line warning, so a dead daemon never wedges an agent.
"""
import json
import os
import socket
import sys

PORT = int(os.environ.get("LANES_DAEMON_PORT", "7493"))


def forward(path: str, body: bytes, timeout: float) -> bytes:
    head = (f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n").encode()
    with socket.create_connection(("127.0.0.1", PORT), timeout=timeout) as s:
        s.sendall(head + body)
        chunks = []
        while True:
            b = s.recv(65536)
            if not b:
                break
            chunks.append(b)
    raw = b"".join(chunks)
    status = raw.split(b" ", 2)[1] if raw.startswith(b"HTTP/") else b"0"
    payload = raw.partition(b"\r\n\r\n")[2]
    if status != b"200":
        raise RuntimeError(payload[:200].decode(errors="ignore"))
    return payload


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "pre"
    # --plugin: installed for every project through the Claude Code plugin, so act only in
    # worktrees `lanes init` registered, and stay silent where no daemon runs.
    plugin = "--plugin" in sys.argv[2:]
    body = sys.stdin.buffer.read()
    try:
        out = forward(f"/hook/{mode}" + ("?registered=1" if plugin else ""), body,
                      timeout=590 if mode == "pre" else 30)
    except Exception as e:  # fail open, but say so
        if mode == "pre" and not plugin:
            print(json.dumps({"systemMessage": f"Lanes daemon unreachable ({e.__class__.__name__}); edit not checked."}))
        return
    if out.strip() and out.strip() != b"{}":
        sys.stdout.write(out.decode())


if __name__ == "__main__":
    main()
