# Judges: Lanes in three steps

Lanes gives parallel coding agents one shared Relate graph, and holds the edit that would break another agent's work before it is written. Each step stands on its own.

## 1. See it, nothing installed (30 seconds)

Open **https://maheswar-sah00.github.io/lanes/web/**

Relate runs in the page (WebAssembly). Pick one of the three real breaks in Relate's own history (#132 × #150, #1095 × #1100, #1030 × #1095). On the left, git merged both PRs cleanly and main stopped compiling. On the right, the gate's Cypher, run by Relate in your browser, holds the pair. "How it works" animates one held edit end to end. In "Break main yourself", click **Rename RouteSink**, then **Add fan_layer** (or type your own edits): tree-sitter parses each edit in your browser, and Relate runs `rules/resolve.cypher` and `rules/collisions.cypher` unchanged to hold it.

## 2. Check the evidence with stock Relate (1 minute)

`lanes.rl` is a single-file Relate store, committed. With only the `relate` CLI (no CLI yet? `python lanes/cli.py get-relate` puts it in `bin/`, then use `bin/relate`):

```bash
relate -d lanes.rl "MATCH (a:PR)-[:IN]->(x:Break)<-[:IN]-(b:PR), (x)-[:FIXED_BY]->(f:PR) WHERE a.number < b.number RETURN a.number, b.number, x.key, f.number"
relate -d lanes.rl "MATCH (r:Replay) RETURN r.prs, r.pairs, r.real_breaks_caught, r.lanes_interrupts, r.file_lock_interrupts"
```

You get the three breaks with the PRs that fixed them, and the replay's numbers: 980 merged PRs, 3 of 3 breaks caught, 128 pairs held (1.2%) against 1,104 (10.1%) for file locking.

## 3. Run it (2 minutes; Python 3.11+ and git)

```bash
git clone https://github.com/Maheswar-Sah00/lanes && cd lanes
python -m venv .venv && .venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip
.venv/bin/python lanes/cli.py demo --auto     # without Lanes: clean merge, broken main; with Lanes: lane-a held on RouteSink
.venv/bin/python -m pytest                    # unit tests, a few seconds
```

`demo` fetches the Relate 1.6.0 binary for your OS and checks its SHA-256, clones relatedb/relate once (about 45 MB), and needs no agent or API key. Drop `--auto` to decide on the dashboard yourself at http://127.0.0.1:7493.

## Where each claim is proved

| Claim | Proof |
|---|---|
| The three breaks are real and git merged them cleanly | CI's `compile` job: a real `cargo check` of each PR alone, then of git's merge ([verify workflow](https://github.com/Maheswar-Sah00/lanes/actions/workflows/verify.yml)) |
| Relate settles racing claims; check-then-write does not | `checks/c2_contention.py`: 0 of 100 double claims against 100 of 100 |
| Two real Claude Code agents, one held | [`evidence/two-agents-2026-12-09`](evidence/two-agents-2026-12-09) |
| It works on Relate's open pull requests today | [`evidence/open-prs-verified-2026-12-09`](evidence/open-prs-verified-2026-12-09): 11 pairs held, 2 proven by `cargo check` (fail together, pass apart), 0 false holds. One came true within hours: #1375 had to change the exact line the compiler named before it could merge after #1501 ([timeline](evidence/open-prs-verified-2026-12-09#what-happened-next-same-day)). Also the daily [open-prs workflow](https://github.com/Maheswar-Sah00/lanes/actions/workflows/open-prs.yml) |
| The gate is plain Cypher | [`rules/`](rules), run unchanged by the daemon, the tests and the Relate extension |
