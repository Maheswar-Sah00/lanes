// A held lane waits for another. If following WAITS_FOR from $lane comes back to
// $lane, every lane on that path is waiting on the next one: a deadlock.
MATCH p = (l:Lane {name:$lane})-[:WAITS_FOR*1..8]->(l)
RETURN [n IN nodes(p) | n.name] AS cycle
LIMIT 1
