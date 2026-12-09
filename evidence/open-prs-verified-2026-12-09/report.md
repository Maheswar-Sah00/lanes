### Lanes: 18 open PRs on `relatedb/relate`

16 change Rust code, so 120 pairs could merge in either order. File locking would hold 34 of them; Lanes holds 11.

| PRs | Definition | Why main would break |
|---|---|---|
| [#695](https://github.com/relatedb/relate/pull/695) × [#1307](https://github.com/relatedb/relate/pull/1307) | `SelectionMask::as_mut_slice` | #1307 deletes it; #695 starts using it |
| [#1307](https://github.com/relatedb/relate/pull/1307) × [#1375](https://github.com/relatedb/relate/pull/1375) | `common::kinds` | #1375 renames it to `rows::kinds`; #1307 starts using it |
| [#1307](https://github.com/relatedb/relate/pull/1307) × [#1375](https://github.com/relatedb/relate/pull/1375) | `common::floats` | #1375 renames it to `values::floats`; #1307 starts using it |
| [#1307](https://github.com/relatedb/relate/pull/1307) × [#1512](https://github.com/relatedb/relate/pull/1512) | `export::GraphExport` | #1512 changes its signature; #1307 starts using it |
| [#1307](https://github.com/relatedb/relate/pull/1307) × [#1514](https://github.com/relatedb/relate/pull/1514) | `morsel_agg_zero_hop_grouped::ZeroHopOperand` | #1307 changes it; #1514 starts using it |
| [#1307](https://github.com/relatedb/relate/pull/1307) × [#1349](https://github.com/relatedb/relate/pull/1349) | `candidates::served` | #1307 and #1349 both change it |
| [#1307](https://github.com/relatedb/relate/pull/1307) × [#1470](https://github.com/relatedb/relate/pull/1470) | `SnapshotCodecKind::ALL` | #1307 and #1470 both change it |
| [#1349](https://github.com/relatedb/relate/pull/1349) × [#1375](https://github.com/relatedb/relate/pull/1375) | `common::first_column_strings` | #1375 renames it to `rows::first_column_strings`; #1349 starts using it |
| [#1349](https://github.com/relatedb/relate/pull/1349) × [#1375](https://github.com/relatedb/relate/pull/1375) | `common::first_column_ints` | #1375 renames it to `rows::first_column_ints`; #1349 starts using it |
| [#1375](https://github.com/relatedb/relate/pull/1375) × [#1385](https://github.com/relatedb/relate/pull/1385) | `common::wire_arg` | #1375 changes it; #1385 starts using it |
| [#1375](https://github.com/relatedb/relate/pull/1375) × [#1385](https://github.com/relatedb/relate/pull/1385) | `common::open_with_engine` | #1375 changes it; #1385 starts using it |
| [#1375](https://github.com/relatedb/relate/pull/1375) × [#1385](https://github.com/relatedb/relate/pull/1385) | `common::rows` | #1375 changes it; #1385 starts using it |
| [#1375](https://github.com/relatedb/relate/pull/1375) × [#1501](https://github.com/relatedb/relate/pull/1501) | `common::connection` | #1375 changes it; #1501 starts using it |
| [#1470](https://github.com/relatedb/relate/pull/1470) × [#1512](https://github.com/relatedb/relate/pull/1512) | `export::GraphExport` | #1512 changes its signature; #1470 starts using it |
| [#1514](https://github.com/relatedb/relate/pull/1514) × [#1515](https://github.com/relatedb/relate/pull/1515) | `shortcut_common::count_value` | #1515 renames it to `catalog::count_value`; #1514 starts using it |

#### What the compiler says

2 of 11 held pairs fail `cargo check` together and pass apart; 0 compile, 5 stop at a git conflict, 4 inconclusive.

| PRs | cargo check on main + both | First error only the pair causes |
|---|---|---|
| [#695](https://github.com/relatedb/relate/pull/695) × [#1307](https://github.com/relatedb/relate/pull/1307) | **inconclusive** | 40 errors with one PR alone (stale against main), so a clean result proves nothing |
| [#1307](https://github.com/relatedb/relate/pull/1307) × [#1349](https://github.com/relatedb/relate/pull/1349) | **conflict** | git conflict in `morsel_pipeline.rs`, `mod.rs` |
| [#1307](https://github.com/relatedb/relate/pull/1307) × [#1375](https://github.com/relatedb/relate/pull/1375) | **inconclusive** | a library does not build on main with these files, so the tests were not compiled |
| [#1307](https://github.com/relatedb/relate/pull/1307) × [#1470](https://github.com/relatedb/relate/pull/1470) | **conflict** | git conflict in `kind.rs`, `mod.rs`, `open.rs`, `snapshot.rs` |
| [#1307](https://github.com/relatedb/relate/pull/1307) × [#1512](https://github.com/relatedb/relate/pull/1512) | **inconclusive** | 11 errors with one PR alone (stale against main), so a clean result proves nothing |
| [#1307](https://github.com/relatedb/relate/pull/1307) × [#1514](https://github.com/relatedb/relate/pull/1514) | **conflict** | git conflict in `morsel_agg_types.rs`, `morsel_agg_zero_hop_grouped.rs` |
| [#1349](https://github.com/relatedb/relate/pull/1349) × [#1375](https://github.com/relatedb/relate/pull/1375) | **breaks** | `rel8_2704_negated_label_index_seek.rs`: error[E0432]: unresolved imports `common::connection`, `common::count`, `common::first_column_ints`, … |
| [#1375](https://github.com/relatedb/relate/pull/1375) × [#1385](https://github.com/relatedb/relate/pull/1385) | **conflict** | git conflict in `mod.rs` |
| [#1375](https://github.com/relatedb/relate/pull/1375) × [#1501](https://github.com/relatedb/relate/pull/1501) | **breaks** | `profile_folded_metrics.rs`: error[E0432]: unresolved import `common::connection` |
| [#1470](https://github.com/relatedb/relate/pull/1470) × [#1512](https://github.com/relatedb/relate/pull/1512) | **inconclusive** | 6 errors with one PR alone (stale against main), so a clean result proves nothing |
| [#1514](https://github.com/relatedb/relate/pull/1514) × [#1515](https://github.com/relatedb/relate/pull/1515) | **conflict** | git conflict in `morsel_agg_zero_hop.rs` |

<sub>main at `96fb527f4b`, checked in 55.7 s with Relate (`rules/collisions.cypher`).</sub>
