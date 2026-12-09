# Relate's open pull requests, 9 Dec 2026

`python lanes/cli.py prs` turns every open pull request on relatedb/relate into a lane and runs
the live gate's own [`rules/collisions.cypher`](../../rules/collisions.cypher) over them.

| | |
|---|---|
| main | `e68503b8517a8210e3489eaad72ad7592a66df8e` |
| Open PRs | 21 |
| PRs that change Rust | 18 |
| Pairs that could merge in either order | 153 |
| Pairs file locking would hold | 37 |
| **Pairs Lanes holds** | **10** |

The full report is [`report.md`](report.md) and the raw result is [`result.json`](result.json).

## One pair to check by hand: #1349 and #1375

[#1375](https://github.com/relatedb/relate/pull/1375) splits `relate/relate/tests/common/mod.rs` into the modules `rows`, `fixtures` and `values`. `mod.rs` keeps `pub mod rows;` and adds no `pub use` re-export, so `common::first_column_strings` and `common::first_column_ints` are now reachable only as `common::rows::…`.

[#1349](https://github.com/relatedb/relate/pull/1349) adds a new test file, `relate/relate/tests/integration/rel8_2704_negated_label_index_seek.rs`, which imports both helpers from their old place:

```rust
use common::{
    connection, count, first_column_ints, first_column_strings, params, run, run_with_params,
};
```

Lanes reports:

```
#1349 x #1375  common::first_column_strings: #1375 renames it to `rows::first_column_strings`; #1349 starts using it
#1349 x #1375  common::first_column_ints: #1375 renames it to `rows::first_column_ints`; #1349 starts using it
```

Whichever of the two merges second, that test binary stops compiling unless someone notices. This is the same shape as the real #1095 break, where `common::plan` became a module while #1100 and #1030 still called it.

**How sure this is.** Compiled since: later the same day, `lanes prs --verify` ran `cargo check` on this pair apart and together, and together it fails with `error[E0432]` on exactly these imports ([evidence/open-prs-verified-2026-12-09](../open-prs-verified-2026-12-09)). What follows is how it read before that. Both branches are behind main and conflict with it in other files, so each has to be rebased before it can merge. A real `cargo check` of the pair would mean resolving those conflicts for the authors, so we leave it there. The pair is not a prediction about anyone's process: the author may already plan to rebase one on top of the other.

To check it in five minutes:

```bash
git clone https://github.com/relatedb/relate && cd relate
git fetch origin 37ce7c726e2efbcb6565f28eff4908cd8c98021e c6b7a68f2b95945ca552f16444c4e291cd82f389
git show 37ce7c726e:relate/relate/tests/integration/rel8_2704_negated_label_index_seek.rs | sed -n 19,24p   # #1349's head
git show c6b7a68f2b:relate/relate/tests/common/mod.rs | grep -n "first_column\|pub use"                    # #1375's head: nothing
git show c6b7a68f2b:relate/relate/tests/common/rows.rs | grep -n "fn first_column"                          # moved here
```

## What changed in Lanes because of this run

The first run held 14 pairs. Six of them were noise: #1307 deletes a lab crate's `mod filter`, the only definition in the repo named `filter`, so every PR calling an iterator's `.filter()` matched it. A bare name now never resolves to a module, since modules are reached through paths. The replay of Relate's history went from 129 to 128 held pairs (the dropped pair is #5 × #6), still 1.2%, still 3 of 3 real breaks.
