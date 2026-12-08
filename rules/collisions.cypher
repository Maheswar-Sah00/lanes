// The Lanes gate. An edit in lane $lane conflicts with another lane `o` when:
//   uses-changed : it starts using a definition `o` renamed, deleted or re-signatured
//   changes-used : it changes a definition `o` has just started using
//   both-change  : both lanes are changing the same definition
// `o` counts while it is active, and after it lands until $lane has rebased onto it
// ($stale lists the landed lanes whose commits $lane does not contain yet).
// $uses / $changes are the Def keys the pending edit adds and changes.
CALL {
  MATCH (o:Lane)-[c:CHANGES]->(d:Def)
  WHERE (o.status = 'active' OR o.name IN $stale) AND o.name <> $lane AND d.key IN $uses
  RETURN o.name AS other, o.status AS status, d.key AS key, 'uses-changed' AS kind, c.kind AS change, c.to AS to, c.file AS file
  UNION
  MATCH (o:Lane)-[u:USES]->(d:Def)
  WHERE (o.status = 'active' OR o.name IN $stale) AND o.name <> $lane AND d.key IN $changes
  RETURN o.name AS other, o.status AS status, d.key AS key, 'changes-used' AS kind, null AS change, null AS to, u.file AS file
  UNION
  MATCH (o:Lane)-[c:CHANGES]->(d:Def)
  WHERE (o.status = 'active' OR o.name IN $stale) AND o.name <> $lane AND d.key IN $changes
  RETURN o.name AS other, o.status AS status, d.key AS key, 'both-change' AS kind, c.kind AS change, c.to AS to, c.file AS file
}
RETURN other, status, key, kind, change, to, file
