// What a reference in new code can mean: the exact qualified key, or a bare
// name that is defined exactly once in the repo. `new`, `len` and `None` never match.
UNWIND $refs AS r
MATCH (d:Def)
WHERE d.key = r OR (d.name = r AND d.unique)
RETURN DISTINCT d.key AS key
