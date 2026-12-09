### Lanes: 21 open PRs on `relatedb/relate`

18 change Rust code, so 153 pairs could merge in either order. File locking would hold 37 of them; Lanes holds 10.

| PRs | Definition | Why main would break |
|---|---|---|
| [#695](https://github.com/relatedb/relate/pull/695) × [#1307](https://github.com/relatedb/relate/pull/1307) | `SelectionMask::as_mut_slice` | #1307 deletes it; #695 starts using it |
| [#1307](https://github.com/relatedb/relate/pull/1307) × [#1375](https://github.com/relatedb/relate/pull/1375) | `common::kinds` | #1375 renames it to `rows::kinds`; #1307 starts using it |
| [#1307](https://github.com/relatedb/relate/pull/1307) × [#1375](https://github.com/relatedb/relate/pull/1375) | `common::floats` | #1375 renames it to `values::floats`; #1307 starts using it |
| [#1307](https://github.com/relatedb/relate/pull/1307) × [#1512](https://github.com/relatedb/relate/pull/1512) | `export::GraphExport` | #1512 changes its signature; #1307 starts using it |
| [#1307](https://github.com/relatedb/relate/pull/1307) × [#1349](https://github.com/relatedb/relate/pull/1349) | `candidates::served` | #1307 and #1349 both change it |
| [#1307](https://github.com/relatedb/relate/pull/1307) × [#1470](https://github.com/relatedb/relate/pull/1470) | `SnapshotCodecKind::ALL` | #1307 and #1470 both change it |
| [#1349](https://github.com/relatedb/relate/pull/1349) × [#1375](https://github.com/relatedb/relate/pull/1375) | `common::first_column_strings` | #1375 renames it to `rows::first_column_strings`; #1349 starts using it |
| [#1349](https://github.com/relatedb/relate/pull/1349) × [#1375](https://github.com/relatedb/relate/pull/1375) | `common::first_column_ints` | #1375 renames it to `rows::first_column_ints`; #1349 starts using it |
| [#1375](https://github.com/relatedb/relate/pull/1375) × [#1385](https://github.com/relatedb/relate/pull/1385) | `common::wire_arg` | #1375 changes it; #1385 starts using it |
| [#1375](https://github.com/relatedb/relate/pull/1375) × [#1385](https://github.com/relatedb/relate/pull/1385) | `common::open_with_engine` | #1375 changes it; #1385 starts using it |
| [#1375](https://github.com/relatedb/relate/pull/1375) × [#1385](https://github.com/relatedb/relate/pull/1385) | `common::rows` | #1375 changes it; #1385 starts using it |
| [#1375](https://github.com/relatedb/relate/pull/1375) × [#1501](https://github.com/relatedb/relate/pull/1501) | `common::connection` | #1375 changes it; #1501 starts using it |
| [#1375](https://github.com/relatedb/relate/pull/1375) × [#1508](https://github.com/relatedb/relate/pull/1508) | `common::declined_answer` | #1375 changes it; #1508 starts using it |
| [#1470](https://github.com/relatedb/relate/pull/1470) × [#1512](https://github.com/relatedb/relate/pull/1512) | `export::GraphExport` | #1512 changes its signature; #1470 starts using it |

<sub>main at `e68503b851`, checked in 116.7 s with Relate (`rules/collisions.cypher`).</sub>
