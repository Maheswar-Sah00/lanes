# Lanes

[![verify](https://github.com/Maheswar-Sah00/lanes/actions/workflows/verify.yml/badge.svg)](https://github.com/Maheswar-Sah00/lanes/actions/workflows/verify.yml) [![open PRs](https://github.com/Maheswar-Sah00/lanes/actions/workflows/open-prs.yml/badge.svg)](https://github.com/Maheswar-Sah00/lanes/actions/workflows/open-prs.yml) ![Relate 1.6.0](https://img.shields.io/badge/Relate-1.6.0-000?labelColor=c9f04d) ![Claude Code plugin](https://img.shields.io/badge/Claude_Code-plugin-000) · **[Try the replay in your browser](https://maheswar-sah00.github.io/lanes/web/)**

Two coding agents, two branches, one clean git merge, and main no longer compiles. Lanes gives parallel agents one shared Relate graph and holds the edit that would break the other agent's work, before it is written.

![The Lanes dashboard: lane-a is held because it wants to use RouteSink, which lane-b renamed to MatchedSink](docs/dashboard-held.png)

### Judges: start here ([JUDGES.md](JUDGES.md) has the three steps on one page)

1. **No install, 30 seconds:** [the replay in your browser](https://maheswar-sah00.github.io/lanes/web/). Relate runs in the page (WebAssembly) and runs the gate's Cypher on the three real breaks in Relate's own history. In **Break main yourself**, edit two lanes and get held live: tree-sitter parses your edit in the browser and Relate runs `rules/collisions.cypher` unchanged.
2. **The evidence, stock Relate only:** `relate -d lanes.rl "MATCH (a:PR)-[:IN]->(x:Break)<-[:IN]-(b:PR), (x)-[:FIXED_BY]->(f:PR) WHERE a.number < b.number RETURN a.number, b.number, x.key, f.number"`
3. **The incident, without and with Lanes, 2 minutes:** `python lanes/cli.py demo --auto` (needs Python 3.11+ and git; it fetches the Relate binary itself and checks its SHA-256).
4. **Every number re-derived on a clean machine:** the [verify workflow](https://github.com/Maheswar-Sah00/lanes/actions/workflows/verify.yml) recomputes the replay, runs a real `cargo check`: each PR compiles alone, and git's clean merge of #150 and #132 fails on `RouteSink`. With Lanes the held agent rebased onto #150 *before* merging, so the slip in its rewrite (`MatchedSink<'_>`, which takes two lifetimes) fails on its own branch instead of on main, and the compiler's one-line fix, the same line #155 changed, makes it compile. It also runs the live checks on Relate 1.6.0's Linux binary.
5. **Relate's open pull requests today:** [evidence/open-prs-2026-12-09](evidence/open-prs-2026-12-09).

**Contents:** [Use case](#use-case) · [Results](#results) · [Architecture](#architecture) · [How it uses Relate](#how-it-uses-relate) · [Setup and run](#setup-and-run) · [How it decides](#how-it-decides) · [Repository layout](#repository-layout) · [Checks](#checks) · [Limits](#limits)

## Use case

On 10 Nov 2026, two pull requests to Relate itself merged seven minutes apart:
- [#150](https://github.com/relatedb/relate/pull/150) renamed `RouteSink` to `MatchedSink`.
- [#132](https://github.com/relatedb/relate/pull/132) added code in `route.rs` that takes `&mut RouteSink`.

They touched different lines, so git merged both without a conflict, and main stopped compiling until [#155](https://github.com/relatedb/relate/pull/155) fixed one line. The same thing happened twice more on 2 Dec: [#1095](https://github.com/relatedb/relate/pull/1095) turned `common::plan` from a function into a module while [#1100](https://github.com/relatedb/relate/pull/1100) and [#1030](https://github.com/relatedb/relate/pull/1030) still called it (fixed by [#1140](https://github.com/relatedb/relate/pull/1140) and [#1179](https://github.com/relatedb/relate/pull/1179)). By then main already had a merge-time compile check; it ran after the work was done.

This is what happens when several agents work on one repo at once. Each agent is right about its own branch; nobody knows what the other one is doing. Lanes puts that knowledge in one graph and checks every edit against it:

- **Lane-b renames `RouteSink`.** Lanes records it: lane-b `CHANGES` the definition.
- **Lane-a's agent starts writing `&mut RouteSink`.** Before the edit is written, Lanes finds that lane-b changed it, and holds the edit.
- **A person decides on the dashboard:** let it through, refuse, or wait until lane-b lands. On "wait", lane-a's agent pauses; when lane-b lands, it is told "`RouteSink` is now `MatchedSink`. Run `git rebase main`, then redo this edit."

The relationships that matter are between lanes and code: which lane **changed** which definition (renamed, deleted, or changed its signature), which lane **started using** which definition, which lane is **waiting for** which. A conflict is a short path in that graph: `(lane-a)-[:USES]->(RouteSink)<-[:CHANGES]-(lane-b)`. A deadlock is a cycle: `(lane-a)-[:WAITS_FOR]->(lane-b)-[:WAITS_FOR]->(lane-a)`.

### Results

Replay of Relate's own history: 980 merged pull requests that change Rust code, 10,971 pairs that were open at the same time (`lanes bench`, offline, deterministic).

| | Real breaks on main caught before the edit | Pairs interrupted |
|---|---|---|
| File locking (one lane per file) | not designed to catch them | 1,104 (10.1%) |
| **Lanes** | **3 of 3** | **128 (1.2%)** |

Lanes catches every real break and interrupts about 8 times less often than locking files.

**On Relate's open pull requests today** (`lanes prs`, 9 Dec): 21 open, 18 change Rust, 153 pairs. File locking would hold 37 of them; Lanes holds 10. One of them you can check by hand in five minutes: [#1375](https://github.com/relatedb/relate/pull/1375) moves `common::first_column_strings` into `common::rows` with no re-export, and [#1349](https://github.com/relatedb/relate/pull/1349) adds a test that imports it from `common` ([evidence](evidence/open-prs-2026-12-09)).

## Architecture

Lanes has one live path, which every agent edit goes through, and one offline path, which produced the evidence.

```mermaid
flowchart LR
  subgraph WT["One git worktree per agent"]
    A["Claude Code<br/>lane-a"]
    B["Claude Code<br/>lane-b"]
    O["Any other agent<br/>or a person"]
  end
  subgraph LD["Lanes daemon · lanes/daemon.py"]
    F["Footprint<br/>tree-sitter-rust<br/>lanes/footprint.py"]
    G["Gate<br/>rules/collisions.cypher<br/>rules/deadlock.cypher"]
  end
  R[("Relate<br/>relate serve<br/>.lanes/store")]
  H["Dashboard<br/>a person decides"]
  N[("Neo4j / Aura")]
  X["relate run lanes<br/>Relate extension"]

  A -- "PreToolUse / PostToolUse hook" --> F
  B -- "hook" --> F
  O -- "git pre-commit: lanes check" --> F
  F --> G
  G <-- "HTTP, Cypher, transactions" --> R
  G -- "hold" --> H
  H -- "wait · let through · refuse" --> G
  A -. "MCP: read_cypher, get_schema" .-> R
  X -. "MCP" .-> R
  R -- "lanes push → relate push" --> N

  classDef relate fill:#000,color:#fff,stroke:#c9f04d,stroke-width:2px
  classDef person fill:#c9f04d,color:#000,stroke:#000
  class R,N relate
  class H person
```

| Component | File | Job |
|---|---|---|
| Hook | [`lanes/hook.py`](lanes/hook.py), [`lanes/fast.py`](lanes/fast.py) | a stdlib script Claude Code runs before and after each edit; forwards the event to the daemon over a raw socket (about 0.3 s) |
| Pre-commit hook | `lanes check` in [`lanes/cli.py`](lanes/cli.py) | the same check for agents without hooks, and for people |
| Daemon | [`lanes/daemon.py`](lanes/daemon.py) | keeps the parser and the graph client warm; serves the dashboard and `/api/state` |
| Footprint | [`lanes/footprint.py`](lanes/footprint.py) | tree-sitter-rust, before vs after an edit: which definitions it renames, deletes or re-signatures, and which it starts using |
| Gate | [`rules/`](rules) | the Cypher the daemon runs, unchanged: a collision is a path, a deadlock is a cycle |
| Graph client | [`lanes/graph.py`](lanes/graph.py) | every read and write to `relate serve`, claims in explicit transactions |
| Dashboard | [`lanes/dashboard.html`](lanes/dashboard.html) | the lanes as tracks, the held edits, and the three buttons |
| Extension | [`extensions/lanes`](extensions/lanes) | the gate as a Relate extension: `relate run lanes` on any store |

### One held edit, step by step

```mermaid
sequenceDiagram
  autonumber
  participant B as Agent B (lane-b)
  participant A as Agent A (lane-a)
  participant D as Lanes daemon
  participant R as Relate
  participant P as Person (dashboard)
  B->>D: PostToolUse: route.rs renamed RouteSink
  D->>R: lane-b CHANGES RouteSink (rename, to MatchedSink)
  A->>D: PreToolUse: the edit adds a use of RouteSink
  D->>D: footprint: lane-a starts using RouteSink
  D->>R: collisions.cypher
  R-->>D: lane-b CHANGES RouteSink
  D->>R: deadlock.cypher, would WAITS_FOR close a cycle? No
  D->>P: hold card
  P->>D: Wait until lane-b lands
  B->>D: lanes land lane-b
  D-->>A: RouteSink is now MatchedSink. Run git rebase main, then redo this edit
```

### Graph model

```mermaid
flowchart LR
  LA(["Lane<br/>name, status, base"]) -- "CHANGES<br/>kind: rename, delete or change<br/>to, file" --> D(["Def<br/>key: module::Name"])
  LB(["Lane"]) -- "USES<br/>file" --> D
  LA -- "WAITS_FOR<br/>hold" --> LB
  C(["Claim<br/>key UNIQUE, lane"])
  HO(["Hold<br/>id, lane, other, key, status"])
```

`Lane.name`, `Def.key`, `Claim.key` and `Hold.id` carry uniqueness constraints. A `Claim` and a `Hold` name their lanes in properties. The uniqueness constraint on `Claim.key` is what makes Relate refuse the second of two racing claims.

### The offline path: the evidence

```mermaid
flowchart LR
  GH["relatedb/relate<br/>980 merged PRs"] --> BE["lanes bench"] --> RL[("lanes.rl<br/>single file, committed")]
  RL --> WX["lanes/web_export.py"] --> WEB["web/ · Relate WASM<br/>in the browser"]
  OP["open PRs today"] --> PR["lanes prs<br/>GitHub Action"] --> PRL[(".lanes/prs.rl")]
  classDef relate fill:#000,color:#fff,stroke:#c9f04d,stroke-width:2px
  class RL,PRL relate
```

## How it uses Relate

- **Mode: directory**, served by `relate serve`, for the live lane graph (`.lanes/store`). **Single file** for the replay (`lanes.rl`, committed).
- **Why directory + serve:** several agent processes write to the graph at the same moment, and a Relate store has one writer. `relate serve` is that writer: every agent's hook talks to it over HTTP, and each agent can query it over MCP. The directory store also lets the dashboard read while lanes write.
- **Why a single file for the replay:** it is the evidence. One 7 MB file you can open with the stock `relate` CLI, without running any Lanes code.
- **What the graph models:**
  - `(:Lane)` one agent's worktree; `(:Def)` a Rust definition (31,273 indexed at the base commit, module-qualified)
  - `(:Lane)-[:CHANGES {kind: rename|delete|change, to}]->(:Def)` and `(:Lane)-[:USES]->(:Def)`
  - `(:Claim {key})` with a uniqueness constraint: two lanes racing to change one definition cannot both win
  - `(:Hold)` an edit waiting for a person, and `(:Lane)-[:WAITS_FOR]->(:Lane)` for deadlock detection
  - in `lanes.rl`: `(:PR)`, `CHANGES`, `USES`, `OVERLAPS`, `COLLIDES`, and `(:Break)-[:FIXED_BY]->(:PR)` for the three real breaks

### Why this only works on Relate

- **Races are settled by Relate, not by us.** Two lanes claiming the same definition in explicit transactions: Relate commits one and refuses the other with `write-write conflict` (`checks/c1_claims.py`). Eight lanes racing for one definition, 100 times (`checks/c2_contention.py`):

  | Claim method | Races where two lanes both thought they won |
  |---|---|
  | Check, then write (a JSON file, a lock folder, a plain key-value store) | 100 of 100 |
  | Relate transaction with a uniqueness constraint | **0 of 100** |

  Same result with no pause between the check and the write, and with a 2 ms pause.
- **The gate is Cypher.** The exact queries the daemon runs are in [`rules/`](rules): [`collisions.cypher`](rules/collisions.cypher), [`deadlock.cypher`](rules/deadlock.cypher) (a variable-length `WAITS_FOR` path back to the lane), [`resolve.cypher`](rules/resolve.cypher).
- **Embedded and served at once.** The replay is written by the embedded Python binding into a single file; the live graph is a directory store behind `relate serve` with HTTP, MCP and Bolt on one process. No database server to install.
- **The gate is a Relate extension.** `relate extension install lanes --from extensions/lanes`, then `relate run lanes -d <store>` runs the same two rules over any store holding lanes, with no Lanes code and nothing to install: Relate hosts the store, and the extension asks it over MCP ([`extensions/lanes`](extensions/lanes), check 8).
- **From one laptop to the team's Neo4j.** `lanes push --to aura.env` hands the lane graph to `relate push`, which merges it into Neo4j or Aura on the same keys the gate uses (`Lane.name`, `Def.key`, one `COLLIDES` per definition), so a team can watch every repo's open pull requests in one place. `--dry-run` prints the exact statements without sending anything.
- **Agents can ask the graph themselves.** Each lane's `.mcp.json` points Claude Code at Relate's MCP surface (`read_cypher`, `get_schema`), so an agent can check "who changed what I am about to use?" before it starts.

## Setup and run

Prerequisites: Python 3.11+ and git. The Relate 1.6.0 binary for your OS (Linux, macOS, Windows; x64 or arm64) is fetched into `bin/` the first time you run `up` or `demo`, and checked against the checksums of the [v1.6.0 release](https://github.com/relatedb/relate/releases/tag/v1.6.0) (`python lanes/cli.py get-relate` does only that).

```bash
git clone https://github.com/Maheswar-Sah00/lanes && cd lanes
python -m venv .venv && .venv/bin/pip install -r requirements.txt   # Windows: .venv\Scripts\pip
```

### Verify in 60 seconds

| What | Command | What you see |
|---|---|---|
| The evidence, no Lanes code | `relate -d lanes.rl "MATCH (a:PR)-[:IN]->(x:Break)<-[:IN]-(b:PR), (x)-[:FIXED_BY]->(f:PR) WHERE a.number < b.number RETURN a.number, b.number, x.key, f.number"` | the three real breaks and the PRs that fixed them |
| The incident, without and with Lanes | `python lanes/cli.py demo --auto` | git merges #150 and #132 cleanly, leaving `route.rs:590` on a type that no longer exists; then the same two commits through Lanes: lane-a is held on exactly `route.rs` |
| The dashboard | `python lanes/cli.py demo` | the same, with you deciding on http://127.0.0.1:7493 |
| The replay numbers | `python lanes/cli.py bench` | 3 of 3 caught; 1.2% vs 10.1% interrupted |
| The replay in a browser, nothing installed | open https://maheswar-sah00.github.io/lanes/web/ (or `python -m http.server -d web` and open http://127.0.0.1:8000) | Relate running in the page (WebAssembly) runs the gate's Cypher on each real break and on the 125 other pairs Lanes would have held |

`lanes demo` clones relatedb/relate once (about 45 MB), starts `relate serve` and the Lanes daemon, and needs no agent or API key.

### Any agent, any pull request

| Who | How Lanes sees them | What stops a break |
|---|---|---|
| Claude Code | `PreToolUse` and `PostToolUse` hooks, written by `lanes init` | the edit is held before it is written |
| Any other agent or a person (Codex, Cursor, Aider, an editor) | a git `pre-commit` hook in every worktree, written by `lanes init` | `git commit` is refused, with the reason (`lanes check`) |
| Open pull requests | `lanes prs --repo OWNER/NAME`, or the GitHub Action below | a report of which pairs break main together, in a Relate file |

```yaml
# .github/workflows/lanes.yml in any Rust repo
on: { schedule: [{ cron: "0 6 * * *" }], workflow_dispatch: {} }
jobs:
  lanes:
    runs-on: ubuntu-latest
    steps:
      - uses: Maheswar-Sah00/lanes@main
```

### With real agents

```bash
python lanes/cli.py up                                   # relate serve (HTTP, MCP, Bolt) + Lanes daemon
python lanes/cli.py init path/to/repo main lane-a lane-b  # one git worktree per lane, hooks and MCP wired in
cd path/to/lane-a && claude                             # and in another terminal: cd path/to/lane-b && claude
python lanes/cli.py land lane-b                          # after lane-b's branch is merged
```

Or install the hooks and the skill once, as a Claude Code plugin, instead of per worktree (they act only in worktrees `lanes init` registered, and stay silent elsewhere):

```
/plugin marketplace add Maheswar-Sah00/lanes
/plugin install lanes@lanes
```

`init` writes each worktree's `.claude/settings.json` (a `PreToolUse` hook on edits, a `PostToolUse` hook on edits and shell commands), `.mcp.json` (Relate's MCP surface) and a `lanes` skill ([`lanes/skill.md`](lanes/skill.md)) that tells the agent how to ask the graph "who uses this?" before it renames something. All are excluded from git; one `pre-commit` hook covers every worktree.

## Where the data lives

- `lanes.rl`: the replay of Relate's history, a single-file Relate store, committed.
- `.lanes/store/`: the live lane graph, a directory store created by `lanes up`. Open it in Neo4j Browser at `bolt://127.0.0.1:7687` (user `relate`, password in `.lanes/store.auth-token`) or with `relate -d .lanes/store`.
- `web/replay.json`: the part of `lanes.rl` the browser replay loads into Relate's WebAssembly build (`python lanes/web_export.py` rewrites it).
- `data/relate-defs-48da6dec2c.json.gz`: Relate's 31,273 definitions at the demo's base commit, so `init` takes seconds.

## How it decides

1. **PreToolUse** (every `Edit`, `Write`, `MultiEdit` on a `.rs` file): tree-sitter-rust parses the file before and after the pending edit. New references are resolved to definitions in the graph (an exact path, or a bare name defined exactly once in the repo, so `new` and `len` never match). [`collisions.cypher`](rules/collisions.cypher) runs in both directions. If another lane is involved, the edit is held until a person decides; if holding it would close a `WAITS_FOR` cycle, it is refused at once as a deadlock.
2. **PostToolUse** (edits and shell commands): the lane's whole footprint against where it branched off main is recomputed and replaced in one transaction, so a rename that moves a type to another file reads as a rename.
3. **A lane lands:** its claims are released and waiting lanes are told to rebase. Its changes keep blocking any lane whose branch does not contain the landing commit yet.

The hook itself is a small stdlib script that forwards to the daemon, so it starts in about 0.3 s; checks take 80 to 850 ms on Relate's real files.

## Repository layout

```
lanes/                 the tool: cli, daemon, hook, footprint, graph client, dashboard, replay, prs
rules/                 the gate's Cypher, run as-is by the daemon and the extension
extensions/lanes/      the gate as a Relate extension (relate run lanes)
.claude-plugin/ hooks/ skills/   the Claude Code plugin: hooks and the lanes skill
action.yml             the GitHub Action (lanes prs on a repo's open pull requests)
tests/                 pytest: unit tests, and `-m live` for the end-to-end checks
checks/                the checks in the table below
lanes.rl               the replay of Relate's history, a single-file Relate store
web/                   the browser replay: Relate's WebAssembly build + replay.json
data/                  Relate's 31,273 definitions at the demo's base commit
evidence/              two real agents' transcripts; Relate's open PRs on 9 Dec
.github/workflows/     verify (replay, cargo check, live checks on Linux) and open-prs (daily)
```

## Checks

`python -m pytest` runs the unit tests in [`tests/`](tests) in a few seconds, with nothing running: footprints, the gate's Cypher from [`rules/`](rules) on an embedded Relate store, the committed evidence, and the pre-commit hook. `python -m pytest -m live` runs checks 1, 2, 5 and 8 below on the real `relate serve` and Lanes daemon. CI runs both on every push.

| Check | What it proves |
|---|---|
| `checks/c1_claims.py` | Relate refuses the second of two racing claims (`write-write conflict`) |
| `checks/c2_contention.py` | 8 lanes, 100 races: 0 double claims with Relate transactions, 100 without |
| `checks/c3_footprints.py` | each of the three real breaks yields exactly one collision, on the definition that broke |
| `checks/c5_live.py` | hold, wait then land then rebase, the reverse direction, deadlock, a lane that has not rebased onto a landed rename (refused at once), and a commit from an agent with no hook (refused by the pre-commit hook), through the real daemon |
| `checks/c8_extension.py` | the extension's Cypher is the text of `rules/`; `relate run lanes` holds the #132/#150 pair, writes `COLLIDES` back, and names a deadlock |
| `checks/c6_agents.py` | two real Claude Code agents (transcripts in [`evidence/two-agents-2026-12-09`](evidence/two-agents-2026-12-09)): lane-b renames `RouteSink`; lane-a, told nothing, is held before its first edit, waits, is told to rebase, rebases, and rewrites its method against `MatchedSink`. The merged result has no `RouteSink` left. 157 s end to end. CI's `cargo check` shows the rewrite still needs `MatchedSink<'_, '_>` (one line, the same as #155); the error is on lane-a's branch, not on main. |

## Related work

[Lanekeeper](https://dev.to/lanekeeper/run-multiple-ai-coding-agents-without-breaking-your-code-1ilo) also stops parallel agents from using a symbol another agent renamed, through a Claude Code hook, with a fixed set of rules per lane. Lanes differs in three ways: every lane's footprint lives in one shared graph, so a conflict is a Cypher path you can query, and a deadlock is a cycle; races between lanes are settled by Relate's transactions (check 2); and it is measured on a real project's history, against file locking, with the three real breaks as ground truth. [Midair](https://github.com/tharunkumar3691-source/midair), another entry here, models the same collision as a graph path for Python and asks the agent to call a check before it edits; Lanes enforces it with a hook the agent cannot skip, settles claims with Relate transactions, and replays a real project's history against a baseline. Tools that run agents in parallel worktrees (Conductor, Emdash, Superset) give each agent its own branch, but none of them checks one branch against another; Lanes adds that check to any of them through the worktree's hooks.

## Limits

- Rust only, one language, by design. References are matched by name and path, not by full type resolution, so a bare name defined in more than one place is never matched; that is what keeps interruptions at 1.2%, and it can miss a break through such a name.
- The real `cargo check` runs in CI on Linux (Rust is not installed on the machine Lanes was built on). It showed that the real agent's rewrite in check 6 still had a lifetime error: Lanes makes the agent rebase before it merges, so such an error is caught on its own branch; it does not write correct code for the agent.
- Developed and tested on Windows 11 with Python 3.12 and Relate 1.6.0.

## Built with

Relate 1.6.0 (`relate serve`, the Python binding `relate-db`), tree-sitter-rust, Claude Code hooks. Relate is Apache-2.0; the demo clones it rather than copying its code.

## License

[Apache-2.0](LICENSE), the same as Relate.
