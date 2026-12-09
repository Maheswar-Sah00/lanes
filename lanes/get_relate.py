"""Fetch the Relate 1.6.0 binary for this OS into bin/, and check it against the release's SHA256SUMS.

  python lanes/cli.py get-relate

`lanes up` and `lanes demo` run this themselves when bin/relate is missing, so a judge needs
only Python and git. The checksums are pinned here, copied from the v1.6.0 release's SHA256SUMS.
"""
from __future__ import annotations

import hashlib
import os
import platform
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = "1.6.0"
URL = f"https://github.com/relatedb/relate/releases/download/v{VERSION}/"
SHA256 = {
    "relate-linux-amd64": "b4c5e0884d93d4ecc4af15e4e618dc3750814c7861f021aa60dcf13b7ff90c93",
    "relate-linux-arm64": "166cdc73305e44ec147217394dba749cb5d70b38be22118ade14ad6459ca4193",
    "relate-darwin-amd64": "05503052e16476c746db4a63d755fb904e1cb8b174142854749a63a2eecf89fb",
    "relate-darwin-arm64": "95e71a754ec01b482e787b3e8ebc79eb2849683978412a7f03515dec5680f16b",
    "relate-windows-amd64.exe": "1c0d660395a977741d90779481a255c396a6bff8f0288136a1b9637e5bf41d19",
}


def asset() -> str:
    system = {"Linux": "linux", "Darwin": "darwin", "Windows": "windows"}.get(platform.system())
    arch = {"x86_64": "amd64", "AMD64": "amd64", "amd64": "amd64", "arm64": "arm64", "aarch64": "arm64"}.get(
        platform.machine())
    name = f"relate-{system}-{arch}" + (".exe" if system == "windows" else "")
    if name not in SHA256:
        raise SystemExit(f"no Relate {VERSION} binary for {platform.system()} {platform.machine()}; "
                         f"see https://github.com/relatedb/relate/releases/tag/v{VERSION}")
    return name


def target() -> Path:
    return ROOT / "bin" / ("relate.exe" if os.name == "nt" else "relate")


def ensure() -> Path:
    """The binary, downloading and verifying it first if it is not there."""
    out = target()
    if out.exists():
        return out
    name = asset()
    print(f"fetching Relate {VERSION} ({name}) into {out.parent} ...", flush=True)
    data = urllib.request.urlopen(URL + name, timeout=300).read()
    got = hashlib.sha256(data).hexdigest()
    if got != SHA256[name]:
        raise SystemExit(f"checksum mismatch for {name}: got {got}, expected {SHA256[name]}; nothing written")
    out.parent.mkdir(exist_ok=True)
    tmp = out.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.chmod(0o755)
    tmp.replace(out)
    print(f"ok: {out} (sha256 {got[:16]}...)")
    return out


if __name__ == "__main__":
    print(ensure())
    sys.exit(0)
