"""Go/no-go 3: tree-sitter footprints of Relate's real PRs flag each real break."""
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lanes.footprint import collisions, footprint, name_index  # noqa: E402

REPO = str(Path(__file__).resolve().parent.parent / "demo" / "relate")
PAIRS = [  # (pr x, pr y, fix pr) as merged on main
    ("08422a50", "a873c3db", "940fe7a0", "#132 x #150 -> #155"),
    ("0d963cd9", "59845e33", "def1df84", "#1095 x #1100 -> #1140"),
    ("0d963cd9", "10b04c27", "2fcfe9a1", "#1095 x #1030 -> #1179"),
]

INDEX = name_index(REPO, "0d963cd9~1", Path(REPO).parent.parent / ".lanes" / "cache")
print("indexed", len(INDEX), "names")
caught = 0
for x, y, fix, label in PAIRS:
    t = time.perf_counter()
    fx, fy = footprint(REPO, f"{x}~1", x), footprint(REPO, f"{y}~1", y)
    hits = collisions(fx, fy, INDEX)
    ms = (time.perf_counter() - t) * 1000
    fix_files = subprocess.run(["git", "-C", REPO, "diff", "--stat", f"{fix}~1", fix],
                               capture_output=True, text=True).stdout.strip().splitlines()[:-1]
    print(f"\n{label}  ({ms:.0f} ms)")
    print(f"  x: {len(fx[0])} changed defs, {len(fx[1])} new refs | y: {len(fy[0])} changed defs, {len(fy[1])} new refs")
    for h in hits:
        print("  COLLISION:", h)
    print("  fix touched:", "; ".join(f.strip() for f in fix_files))
    caught += bool(hits)

print(f"\nCHECK 3: {caught}/3 pairs flagged")
