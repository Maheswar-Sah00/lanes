// The Lanes gate. An edit in lane $lane is held when, in another active lane:
//   uses-changed : it starts using a definition that lane renamed, deleted or re-signatured
//   changes-used : it changes a definition that lane has just started using
//   both-change  : both lanes are changing the same definition
// $uses / $changes are the Def keys the pending edit adds and changes.
CALL {
  MATCH (o:Lane {status:'active'})-[c:CHANGES]->(d:Def)
  WHERE o.name <> $lane AND d.key IN $uses
  RETURN o.name AS other, d.key AS key, 'uses-changed' AS kind, c.kind AS change, c.to AS to, c.file AS file
  UNION
  MATCH (o:Lane {status:'active'})-[u:USES]->(d:Def)
  WHERE o.name <> $lane AND d.key IN $changes
  RETURN o.name AS other, d.key AS key, 'changes-used' AS kind, null AS change, null AS to, u.file AS file
  UNION
  MATCH (o:Lane {status:'active'})-[c:CHANGES]->(d:Def)
  WHERE o.name <> $lane AND d.key IN $changes
  RETURN o.name AS other, d.key AS key, 'both-change' AS kind, c.kind AS change, c.to AS to, c.file AS file
}
RETURN other, key, kind, change, to, file
