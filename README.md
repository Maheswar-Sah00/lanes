<div align="center">

# Lanes

**Your AI agents each pass. Together they break the build. Lanes stops that before the code is written.**

[![verify](https://github.com/Maheswar-Sah00/lanes/actions/workflows/verify.yml/badge.svg)](https://github.com/Maheswar-Sah00/lanes/actions/workflows/verify.yml) [![open PRs](https://github.com/Maheswar-Sah00/lanes/actions/workflows/open-prs.yml/badge.svg)](https://github.com/Maheswar-Sah00/lanes/actions/workflows/open-prs.yml) ![Relate 1.6.0](https://img.shields.io/badge/Relate-1.6.0-000?labelColor=c9f04d) ![Claude Code plugin](https://img.shields.io/badge/Claude_Code-plugin-000) ![License](https://img.shields.io/badge/license-Apache--2.0-000)

**[Try it in your browser](https://maheswar-sah00.github.io/lanes/web/)** · [Judges: start here](JUDGES.md) · [How it works](#architecture) · [Evidence](evidence)

</div>

![The real Lanes dashboard: agent A's edit is paused because it uses RouteSink, which agent B has just renamed to MatchedSink. A person picks Wait, Let it through or Refuse.](docs/img/dashboard-held.png)

<sub>The real dashboard, during a run on two real pull requests from Relate's own history. Agent A's edit is paused before it's written.</sub>

## What is this?

A lot of developers now run several AI coding agents at the same time, each in its own copy of the project. That's what OpenAI and Anthropic recommend, and it works well: the agents never overwrite each other's files.

What it doesn't catch is this. Agent B renames something, say `RouteSink` becomes `MatchedSink`. Meanwhile agent A, working in its own copy, writes new code that still uses `RouteSink`. Both agents' tests pass. The edits are on different lines, so git merges both without complaint. Then the project stops building, and someone has to drop what they're doing and fix it.

Lanes keeps one shared [Relate](https://github.com/relatedb/relate) graph of what every agent is doing: what each one renamed, deleted or changed, and what each one has started using. Before an agent writes an edit, Lanes asks the graph one question: *did another agent just change something this edit uses?* If the answer is yes, the edit is paused before it's written. You see why, and you choose to wait for the other agent, let it through, or refuse it.

## Why we picked this problem

It isn't hypothetical. On 10 November, two pull requests to Relate itself merged seven minutes apart. [#150](https://github.com/relatedb/relate/pull/150) renamed `RouteSink` to `MatchedSink`, and [#132](https://github.com/relatedb/relate/pull/132) added code that still used `RouteSink`. Git saw no conflict, main stopped compiling, and it took a third pull request, [#155](https://github.com/relatedb/relate/pull/155), to fix it. The same thing happened twice more on 2 December.

The people who build these tools describe the same gap. Mergify: "Git sees no merge conflict and CI was happy on each PR individually, but main is broken anyway." Martin Fowler: "If my colleague changes the name of a function and I call that function in my newly added code, the version-control system can't help us." And Neo4j's own brief for this hackathon suggests representing work "in a shared graph so agents can divide work and respond to updates". Lanes is that shared graph, used at the one moment it can still prevent the damage: before the edit.

## Why it only works on Relate

- **One graph every agent can ask, fast.** A single `relate serve` process gives the agents' hooks HTTP, gives the agents themselves MCP, and gives Neo4j tools Bolt. There's no database server to install, and a live check of an edit takes about 15 to 60 ms on Linux and up to about 0.4 s on Windows in our CI runs.
- **Real transactions, so two agents can't both win.** When two agents claim the same thing at once, Relate commits one and refuses the other. We raced 8 agents 100 times: **0 double claims** with a Relate transaction, against **100 of 100** when the same claim is checked first and written after, without a transaction.
- **The rule is a graph question.** "Agent A uses something agent B changed" is one path in the graph, and two agents waiting on each other is a cycle. The whole rule is a short Cypher file, [`rules/collisions.cypher`](rules/collisions.cypher).
- **Proof anyone can open.** We replayed 980 real pull requests from Relate's history into one file, [`lanes.rl`](lanes.rl). You can check the three breaks, the 128 held pairs and the 10,971 pairs with the plain `relate` tool, without running any of our code. The same graph runs in your browser through Relate's WebAssembly build.

More detail: [How it uses Relate](#how-it-uses-relate) and [Why this only works on Relate](#why-this-only-works-on-relate).

## The numbers

Every number here is real, recomputed by CI on every push, and stored in Relate files you can query yourself.

| | |
|---|---|
| **Real breaks in Relate's history that Lanes catches before the edit** | **3 of 3** (#132 × #150, #1095 × #1100, #1030 × #1095) |
| How often it interrupts, across 980 merged pull requests | **1.2%** of pairs, against 10.1% if you lock whole files |
| Relate's open pull requests on 9 Dec | 11 pairs flagged; the compiler proved **2 break together and pass apart**, and none were proven false alarms. One was fixed by hand by its author the same day, on exactly the line we flagged |
| Two agents racing for the same claim, 100 times | **0** double claims with Relate, 100 without |
| Two real Claude Code agents, start to finish | agent A paused before its first edit, waited, caught up, and rewrote its code for `MatchedSink` in 157 seconds (the rewrite still needed a one-line lifetime fix to compile; see [Checks](#checks)) |
| Tests | 28 unit tests and 4 live tests, run on Linux, macOS and Windows |

## Judges: start here

[JUDGES.md](JUDGES.md) has the same steps on one page.

1. **Nothing to install, 30 seconds.** Open [the site](https://maheswar-sah00.github.io/lanes/web/). Relate runs inside the page. Watch the 20-second story, then go to **Break main yourself**, rename something in one lane, use it in the other, and see the edit get paused.
2. **Check our evidence with plain Relate.** Get the Relate binary with `python lanes/cli.py get-relate` (it lands in `bin/`), then this query lists the three real breaks and the pull requests that fixed them:
   `bin/relate -d lanes.rl "MATCH (a:PR)-[:IN]->(x:Break)<-[:IN]-(b:PR), (x)-[:FIXED_BY]->(f:PR) WHERE a.number < b.number RETURN a.number, b.number, x.key, f.number"`
3. **Watch the real incident without Lanes and then with it, in about 2 minutes.** Run `pip install -r requirements.txt`, then `python lanes/cli.py demo --auto`. It needs Python 3.11+ and git. It downloads the Relate binary itself, checks its SHA-256, and needs no API key. Leave out `--auto` to make the call yourself on the dashboard at http://127.0.0.1:7493.
4. **See every number recomputed on a clean machine** in the [verify workflow](https://github.com/Maheswar-Sah00/lanes/actions/workflows/verify.yml), including a real `cargo check` showing the clean git merge of #150 and #132 fails to compile.
5. **Relate's open pull requests, compiled:** [evidence/open-prs-verified-2026-12-09](evidence/open-prs-verified-2026-12-09).

## AI tools we used

- **To build Lanes:** Claude Code (Anthropic) helped write code, tests and docs. We designed, reviewed and ran everything ourselves.
- **Inside Lanes:** nothing calls a model. The check before each edit is plain Cypher run by Relate, so the decision is made by code, never by a prompt. The demos and the replay need no API key.
- **With real agents:** Lanes sits in front of Claude Code agents through hooks, and in front of any other agent or person through a git pre-commit hook. Those agents use your own account; Lanes never needs your key.

---

*Everything below is the technical detail: architecture, graph model, setup and limits.*

**Contents:** [Use case](#use-case) · [Screenshots](#screenshots) · [Results](#results) · [Architecture](#architecture) · [How it uses Relate](#how-it-uses-relate) · [Setup and run](#setup-and-run) · [How it decides](#how-it-decides) · [Repository layout](#repository-layout) · [Checks](#checks) · [Limits](#limits)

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

## Screenshots

Every screenshot is the real app: the dashboard during one run of `lanes demo` on Relate's real commits, and the live site.

| 1. Held before the edit | 2. A person chose Wait | 3. lane-b landed, lane-a told to rebase |
|---|---|---|
| ![Held](docs/img/dashboard-held.png) | ![Waiting](docs/img/dashboard-waiting.png) | ![Landed](docs/img/dashboard-landed.png) |
| The red signal is where the two lanes meet: lane-a wants `RouteSink`, lane-b renamed it. Each lane's other definitions are ticks, counted under its name. | The agent in lane-a is paused on this edit. The person can still let it through or refuse it. | lane-b's track curves into main. The agent in lane-a got: "`RouteSink` is now `MatchedSink`. Run `git rebase lanes-main` in this worktree, then redo this edit against the new code." |

| Break main yourself (the gate in your browser) | How it works (animated on the site) |
|---|---|
| ![The playground: both lanes edited, lane-a held, and the lane graph in Relate](docs/img/playground-held.png) | ![The animated architecture: two agents, the Lanes daemon, Relate, and the dashboard](docs/img/how-it-works.png) |
| tree-sitter (WebAssembly) parses each lane's edit; Relate (WebAssembly) runs `rules/collisions.cypher` unchanged and prints the lane graph. | The five steps of one held edit, played in a loop on the site. |

| The site, light | The site, dark |
|---|---|
| ![The Lanes site in the light theme](docs/img/site-light.png) | ![The Lanes site in the dark theme](docs/img/site-dark.png) |

## Results

### Replay of Relate's history

980 merged pull requests that change Rust code, 10,971 pairs that were open at the same time (`lanes bench`, offline, deterministic).

| | Real breaks on main caught before the edit | Pairs interrupted |
|---|---|---|
| File locking (one lane per file) | 3 of 3 here, because each pair also shared a file. It can't see a break across two different files | 1,104 (10.1%) |
| **Lanes** | **3 of 3** | **128 (1.2%)** |

Lanes catches every real break and interrupts about 8 times less often than locking files.

### Relate's open pull requests, compiled

`lanes prs --verify` (9 Dec, main `96fb527f4b`): 18 open PRs, 16 change Rust, 120 pairs. File locking would hold 34 of them; Lanes holds 11. Then each held pair is compiled on today's main three times, with `cargo check --tests --keep-going` on Relate's pinned Rust 1.99.1: PR A's files alone, PR B's alone, and both.

| Verdict | Pairs | What it means |
|---|---|---|
| **Breaks** | **2** | an error only the two together cause, naming the held definition |
| Git conflict | 5 | both PRs edit the same lines; git stops the merge, so the break is not silent |
| Inconclusive | 4 | one PR is too stale against main to compile alone, so a clean result would prove nothing |
| Compiles (a false hold) | 0 | |

The two breaks, both `error[E0432]` in a new test file:
- [#1375](https://github.com/relatedb/relate/pull/1375) moves the test helpers out of `common` with no re-export; [#1349](https://github.com/relatedb/relate/pull/1349) adds a test importing `common::first_column_strings` and `common::first_column_ints`.
- The same move breaks [#1501](https://github.com/relatedb/relate/pull/1501), which imports `common::connection`.

**It came true the same day.** #1501 merged at 09:31 UTC; before #1375 could merge at 11:10, it had to change exactly the line the compiler named, `use common::connection;` → `use common::fixtures::connection;` in `profile_folded_metrics.rs` ([timeline](evidence/open-prs-verified-2026-12-09#what-happened-next-same-day)). Main stayed green because the author fixed it by hand while rebasing; Lanes flags it when the import is first written.

Each PR passes alone; whichever merges second, git merges it cleanly and that test binary stops compiling. Full table and every error: [evidence/open-prs-verified-2026-12-09](evidence/open-prs-verified-2026-12-09). The [open-prs workflow](.github/workflows/open-prs.yml) repeats this every day.

## Architecture

### System design

Three paths share one gate: the **live path** every agent edit goes through, the **pull-request path** that checks a repo's open PRs every day, and the **evidence path** that replays history into a single Relate file and serves it to a browser.

```mermaid
%%{init: {'theme': 'neutral'}}%%
flowchart TB
  subgraph DEV["Developer machine"]
    direction TB
    subgraph WT["git worktrees, one per lane"]
      A["Claude Code · lane-a<br/>.claude/settings.json hooks<br/>.mcp.json · lanes skill"]
      B["Claude Code · lane-b"]
      O["Any agent or person<br/>Codex, Cursor, an editor"]
    end
    HK["hook.py + fast.py<br/>stdlib, raw socket<br/>starts in about 0.3 s"]
    PC["git pre-commit<br/>lanes check"]
    subgraph LD["Lanes daemon · lanes/daemon.py · :7493"]
      FP["Footprint<br/>tree-sitter-rust<br/>before vs after the edit"]
      RS["Resolve<br/>rules/resolve.cypher<br/>name or path to Def"]
      GT["Gate<br/>rules/collisions.cypher<br/>rules/deadlock.cypher"]
      HD["Holds<br/>wait · let through · refuse<br/>wake on land"]
      API["/api/state · /api/decide"]
    end
    subgraph RL["relate serve 1.6.0 · one process"]
      HTTP["HTTP Query API :7491"]
      MCP["MCP :7492<br/>read_cypher · get_schema"]
      BOLT["Bolt :7687"]
      ST[(".lanes/store<br/>directory store<br/>Lane · Def · Claim · Hold")]
    end
    DB["Dashboard<br/>lanes/dashboard.html<br/>a person decides"]
    EXT["relate run lanes<br/>Relate extension"]
  end

  subgraph CI["GitHub Actions"]
    VF["verify.yml<br/>replay · cargo check · live<br/>Linux, macOS, Windows"]
    OP["open-prs.yml, daily<br/>lanes prs --verify<br/>cargo check of held pairs"]
  end

  subgraph EV["Evidence, committed"]
    LRL[("lanes.rl<br/>980 PRs, 3 breaks<br/>single-file store")]
    PRL[("prs.rl, rebuilt by CI<br/>open PRs, COLLIDES<br/>(result.json committed)")]
  end

  subgraph WEB["Browser, GitHub Pages"]
    WS["web/index.html<br/>Relate WASM + tree-sitter WASM<br/>replay · playground · Cypher console"]
  end

  N[("Neo4j / Aura<br/>team-wide view")]
  GH["relatedb/relate<br/>history and open PRs"]

  A -- "PreToolUse / PostToolUse" --> HK
  B -- "PreToolUse / PostToolUse" --> HK
  O -- "git commit" --> PC
  HK --> FP
  PC --> FP
  FP --> RS --> GT --> HD
  RS <--> HTTP
  GT <-- "Cypher, explicit transactions" --> HTTP
  HD --> API <--> DB
  HTTP --- ST
  MCP --- ST
  BOLT --- ST
  A -. "who uses this?" .-> MCP
  EXT -. "MCP" .-> MCP
  ST -- "lanes push → relate push" --> N
  GH --> VF --> LRL --> WS
  GH --> OP --> PRL
  PRL -- "lanes push" --> N

  classDef relate fill:#000,color:#fff,stroke:#c9f04d,stroke-width:2px
  classDef person fill:#c9f04d,color:#000,stroke:#000
  class ST,LRL,PRL,N,HTTP,MCP,BOLT relate
  class DB person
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
| Open-PR gate | [`lanes/prs.py`](lanes/prs.py), [`action.yml`](action.yml) | every open PR becomes a lane in a single-file store; the same `collisions.cypher` decides |
| Compiler check | [`lanes/verify.py`](lanes/verify.py) | `cargo check` of each held pair on main: A, B, A+B |
| Extension | [`extensions/lanes`](extensions/lanes) | the gate as a Relate extension: `relate run lanes` on any store |
| Browser | [`web/index.html`](web/index.html) | Relate and tree-sitter as WebAssembly: the replay, the playground and a Cypher console |

### Ports and protocols

| Port | Process | Protocol | Used by |
|---|---|---|---|
| 7491 | `relate serve` | HTTP Query API v2 | the daemon's every read and write |
| 7492 | `relate serve` | MCP (streamable HTTP) | each agent (`.mcp.json`), the Relate extension |
| 7687 | `relate serve` | Bolt | Neo4j Browser, any Neo4j driver |
| 7493 | Lanes daemon | HTTP + raw socket | the hooks, the dashboard (`/api/state`, `/api/decide`) |

### One held edit, step by step

```mermaid
sequenceDiagram
  autonumber
  participant B as Agent B (lane-b)
  participant A as Agent A (lane-a)
  participant D as Lanes daemon
  participant R as Relate
  participant P as Person (dashboard)
  B->>D: PostToolUse: sink.rs renamed RouteSink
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

### The pull-request path

```mermaid
flowchart LR
  GH["gh pr list<br/>open PRs"] --> F["git fetch<br/>refs/pull/N/head"]
  F --> FP["footprint per PR<br/>merge base vs head"]
  FP --> S[("prs.rl<br/>Lane per PR")]
  S --> C["collisions.cypher<br/>per lane"]
  C --> H["11 held pairs"]
  H --> V["verify.py<br/>cargo check<br/>A · B · A+B"]
  V --> R["breaks · conflict<br/>inconclusive · compiles"]
  classDef relate fill:#000,color:#fff,stroke:#c9f04d,stroke-width:2px
  class S relate
```

### The evidence path

```mermaid
flowchart LR
  GH["relatedb/relate<br/>980 merged PRs"] --> BE["lanes bench"] --> RL[("lanes.rl<br/>single file, committed")]
  RL --> WX["lanes/web_export.py"] --> WEB["web/ · Relate WASM<br/>in the browser"]
  classDef relate fill:#000,color:#fff,stroke:#c9f04d,stroke-width:2px
  class RL relate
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
  | Check, then write, with no transaction (read the claim, sleep 2 ms, write it) | 100 of 100 |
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

The hook itself is a small stdlib script that forwards to the daemon over a socket, so there is no Python HTTP stack to load per edit. In CI, live checks take about 15 to 60 ms on Linux and 70 to 420 ms on Windows.

## Repository layout

```
lanes/                 the tool: cli, daemon, hook, footprint, graph client, dashboard, replay, prs, verify
rules/                 the gate's Cypher, run as-is by the daemon and the extension
extensions/lanes/      the gate as a Relate extension (relate run lanes)
.claude-plugin/ hooks/ skills/   the Claude Code plugin: hooks and the lanes skill
action.yml             the GitHub Action (lanes prs on a repo's open pull requests)
tests/                 pytest: unit tests, and `-m live` for the end-to-end checks
checks/                the checks in the table below
lanes.rl               the replay of Relate's history, a single-file Relate store
web/                   the browser replay: Relate's WebAssembly build + replay.json
data/                  Relate's 31,273 definitions at the demo's base commit
evidence/              two real agents' transcripts; Relate's open PRs on 9 Dec, scanned and compiled
docs/img/              the screenshots in this README, from the real app
.github/workflows/     verify (replay, cargo check, live checks on Linux, macOS, Windows) and open-prs (daily, compiled)
```

## Checks

`python -m pytest` runs the 28 unit tests in [`tests/`](tests) in seconds, with nothing running: footprints, the gate's Cypher from [`rules/`](rules) on an embedded Relate store, the committed evidence, the pre-commit hook, and the compiler check's file layering. `python -m pytest -m live` runs checks 1, 2, 5 and 8 below on the real `relate serve` and Lanes daemon. CI runs both on every push.

| Check | What it proves |
|---|---|
| `checks/c1_claims.py` | Relate refuses the second of two racing claims (`write-write conflict`) |
| `checks/c2_contention.py` | 8 lanes, 100 races: 0 double claims with Relate transactions, 100 without |
| `checks/c3_footprints.py` | each of the three real breaks yields exactly one collision, on the definition that broke |
| `checks/c5_live.py` | hold, wait then land then rebase, the reverse direction, deadlock, a lane that has not rebased onto a landed rename (refused at once), and a commit from an agent with no hook (refused by the pre-commit hook), through the real daemon |
| `checks/c8_extension.py` | the extension's Cypher is the text of `rules/`; `relate run lanes` holds the #132/#150 pair, writes `COLLIDES` back, and names a deadlock |
| `checks/c6_agents.py` | two real Claude Code agents (transcripts in [`evidence/two-agents-2026-12-09`](evidence/two-agents-2026-12-09)): lane-b renames `RouteSink`; lane-a, told nothing, is held before its first edit, waits, is told to rebase, rebases, and rewrites its method against `MatchedSink`. The merged result has no `RouteSink` left. 157 s end to end. CI's `cargo check` shows the rewrite still needs `MatchedSink<'_, '_>` (one line, the same as #155); the error is on lane-a's branch, not on main. |

## Related work

[Lanekeeper](https://dev.to/lanekeeper/run-multiple-ai-coding-agents-without-breaking-your-code-1ilo) also stops parallel agents from using a symbol another agent renamed, through a Claude Code hook, with a fixed set of rules per lane. Lanes differs in three ways: every lane's footprint lives in one shared graph, so a conflict is a Cypher path you can query, and a deadlock is a cycle; races between lanes are settled by Relate's transactions (check 2); and it is measured on a real project's history, against file locking, with the three real breaks as ground truth. [Midair](https://github.com/tharunkumar3691-source/midair), another entry here, models the same collision as a graph path for Python and asks the agent to call a check before it edits; Lanes enforces it with a hook on every Edit and Write call (plus a pre-commit hook as a backstop), settles claims with Relate transactions, and replays a real project's history against a baseline. Tools that run agents in parallel worktrees (Conductor, Emdash, Superset) give each agent its own branch, but none of them checks one branch against another; Lanes adds that check to any of them through the worktree's hooks.

## Limits

- Rust only, one language, by design. References are matched by name and path, not by full type resolution, so a bare name defined in more than one place is never matched; that is what keeps interruptions at 1.2%, and it can miss a break through such a name.
- `cargo check` runs in CI, and locally in a Rust 1.99.1 container (Rust is not installed on the machine Lanes was built on). It showed that the real agent's rewrite in check 6 still had a lifetime error: Lanes makes the agent rebase before it merges, so such an error is caught on its own branch; it does not write correct code for the agent.
- On open PRs, 4 of 11 held pairs could not be settled by the compiler because one PR does not compile alone against today's main; they are reported as inconclusive, not as breaks.
- Developed on Windows 11 with Python 3.12 and Relate 1.6.0; CI runs on Linux, macOS and Windows.

## Built with

Relate 1.6.0 (`relate serve`, the Python binding `relate-db`), tree-sitter-rust, Claude Code hooks. Relate is Apache-2.0; the demo clones it rather than copying its code.

## License

[Apache-2.0](LICENSE), the same as Relate.
