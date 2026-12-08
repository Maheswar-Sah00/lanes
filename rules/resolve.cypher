// What a reference in new code can mean: the exact qualified key, or a bare
// name that is defined exactly once in the repo. `new`, `len` and `None` never match.
// Two indexed lookups (Def.key is unique, Def.name is indexed) instead of one OR scan.
UNWIND $refs AS r
CALL {
  WITH r
  MATCH (d:Def {key: r})
  RETURN d.key AS key
  UNION
  WITH r
  MATCH (d:Def {name: r})
  WHERE d.unique
  RETURN d.key AS key
}
RETURN DISTINCT key
