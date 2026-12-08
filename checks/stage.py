"""Stage a dashboard scene for screenshots. `stage.py held` leaves lane-a held on RouteSink."""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lanes.sim import SINK, edit, reset, wait_hold  # noqa: E402

reset()
edit("lane-b", SINK, "pub(crate) struct RouteSink<", "pub(crate) struct MatchedSink<")
edit("lane-a", "relate/relate-executor/src/exec/gpm/shortest_route/route.rs",
     "struct TrailWalk<'r, 'p, 'a> {", "struct TrailStep<'r, 'p, 'a> {")
t = threading.Thread(target=lambda: edit("lane-a", SINK, "impl<'a> RouteSink<'a> {",
                                         "fn fan_layer(out: &mut RouteSink<'_>) -> usize { 0 }\n\nimpl<'a> RouteSink<'a> {"),
                     daemon=True)
t.start()
wait_hold("lane-a")
print("staged: lane-a held", flush=True)
time.sleep(float(sys.argv[1]) if len(sys.argv) > 1 else 60)
