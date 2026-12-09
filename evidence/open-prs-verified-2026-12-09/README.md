# Relate's open pull requests, compiled, 9 Dec 2026

`lanes prs --verify` runs the gate over every open pull request on relatedb/relate, then asks the
compiler about each pair it holds. The full table is [`report.md`](report.md); the raw result,
with every error per variant, is [`result.json`](result.json).

| | |
|---|---|
| main | `96fb527f4b4f7a91c5d71817edd91e2647802811` |
| Open PRs / that change Rust / pairs | 18 / 16 / 120 |
| Pairs file locking would hold | 34 |
| Pairs Lanes holds | 11 |
| **Fail `cargo check` together, pass apart** | **2** |
| Stop at a git conflict (not silent) | 5 |
| Inconclusive (a PR is too stale against main to compile alone) | 4 |
| Compile cleanly together (a false hold) | 0 |

## How a pair is compiled

The PRs are behind main, so their heads rarely merge with each other for reasons unrelated to the
pair. Each pair is instead checked three times on today's main, with `cargo check --tests --keep-going`
(Rust 1.99.1, Relate's pinned toolchain):

| Variant | Tree |
|---|---|
| A | main + PR a's files in the region of the crate the collision lives in (`src/` or `tests/`) |
| B | main + PR b's files in that region |
| AB | main + both (a file both edit is merged three-way, as git would) |

An error in AB that is in neither A nor B, and that names the definition Lanes held on, is caused by
the pair. Errors a stale PR has alone are subtracted.

## The two breaks

**[#1349](https://github.com/relatedb/relate/pull/1349) × [#1375](https://github.com/relatedb/relate/pull/1375).** #1375 splits `tests/common/mod.rs` into modules with no re-export; #1349 adds a test importing the helpers from `common`. A: 0 errors. B: 11 errors (stale elsewhere). AB adds:

```
relate/relate/tests/integration/rel8_2704_negated_label_index_seek.rs: error[E0432]: unresolved imports
  `common::connection`, `common::count`, `common::first_column_ints`, `common::first_column_strings`, ...
```

**[#1375](https://github.com/relatedb/relate/pull/1375) × [#1501](https://github.com/relatedb/relate/pull/1501).** The same split; #1501 adds a test importing `common::connection`. AB adds:

```
relate/relate/tests/integration/profile_folded_metrics.rs: error[E0432]: unresolved import `common::connection`
```

Whichever of each pair merges second, git merges cleanly and that test binary stops compiling.
Neither is a prediction about anyone's process: the authors may already plan to rebase.

## What happened next (same day)

The #1375 × #1501 hold came true on Relate's main within hours:

| Time (UTC, 9 Dec) | Event |
|---|---|
| 08:30 | This evidence is committed ([`88a3680`](https://github.com/Maheswar-Sah00/lanes/commit/88a3680)): the pair fails `cargo check` together on `common::connection` |
| 09:31 | [#1501](https://github.com/relatedb/relate/pull/1501) merges ([`0d0a4e7`](https://github.com/relatedb/relate/commit/0d0a4e7d69)) |
| 10:00 | The evidence is pushed to GitHub (the [open-prs run](https://github.com/Maheswar-Sah00/lanes/actions/workflows/open-prs.yml) it triggered starts at 10:00:15) |
| 11:10 | [#1375](https://github.com/relatedb/relate/pull/1375) merges ([`e8af435`](https://github.com/relatedb/relate/commit/e8af435302)), after a rebase that changes exactly the line the compiler named, in `relate/relate/tests/integration/profile_folded_metrics.rs` |

```diff
- use common::connection;
+ use common::fixtures::connection;
```

Main did not break: #1375's author found the error while rebasing and fixed it by hand before merging.
That is the step Lanes moves earlier, to the moment the import or the move is first written.

## Run it yourself

```bash
python lanes/cli.py prs --verify --json > result.json        # needs cargo; or:
python lanes/verify.py --from-json result.json --cargo "docker exec -w /src rust cargo"
```

The daily [open-prs workflow](../../.github/workflows/open-prs.yml) runs the same with `verify: true`.
This run took about 70 minutes on a 12-core machine in Docker, most of it the first build.
