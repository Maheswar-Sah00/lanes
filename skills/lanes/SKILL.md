---
name: lanes
description: You share this repository with other coding agents, each in its own git worktree (a lane). Use this before you rename, delete or change the signature of a definition others may use, before you start using a definition that may be changing elsewhere, and whenever a Lanes hook holds or refuses an edit.
---

# Working in a lane

Your worktree is lane named after your worktree folder. Other agents work in the other lanes on the same repository at the same time. Every lane's footprint lives in one Relate graph, which you can query through the `lanes` MCP server: `read_cypher` with the query as `statement` and its values as `parameters` (for example `{"me": "<your worktree folder>", "name": "RouteSink"}`), and `get_schema`.

- `(:Lane {name, status})` is one agent's worktree; `status` is `active` or `landed`.
- `(:Lane)-[:CHANGES {kind, to, file}]->(:Def)` means that lane renamed (`to` is the new name), deleted or changed the signature of the definition.
- `(:Lane)-[:USES {file}]->(:Def)` means that lane has started using the definition.
- `(:Def {key, name, file})` is a definition in the repository; `key` looks like `sink::RouteSink` or `RouteSink::offer`.

## Before you rename, delete or change a shared definition

Ask who has started using it. Pass `me` as your worktree folder name and `name` as the bare name or the key:

```cypher
MATCH (l:Lane)-[u:USES]->(d:Def)
WHERE l.name <> $me AND l.status = 'active' AND (d.name = $name OR d.key = $name)
RETURN l.name AS lane, d.key AS definition, u.file AS file
```

If another lane uses it, prefer to keep the old name working (for example, add the new one and leave the old one in place), or do that part of the work last.

## Before you build on code that may be changing

See what the other lanes have changed:

```cypher
MATCH (l:Lane)-[c:CHANGES]->(d:Def)
WHERE l.name <> $me AND l.status = 'active'
RETURN l.name AS lane, d.key AS definition, c.kind AS change, c.to AS renamed_to, c.file AS file
ORDER BY lane, definition LIMIT 50
```

## When Lanes holds or refuses an edit

A held edit is waiting for a person to decide on the Lanes dashboard; do not try to get around it by writing the same change another way. The message says what to do:

- **refused**: leave that definition alone and carry on with the rest of your task.
- **"lane X has landed... Run `git rebase main`"**: commit your work, run the rebase, then redo the edit against the new code (the message names any rename, such as "`RouteSink` is now `MatchedSink`").
- **deadlock**: you and another lane are each waiting on the other. Finish or revert your own change to the shared definition first.

To see what you are waiting on:

```cypher
MATCH (h:Hold {lane: $me}) WHERE h.status IN ['waiting', 'wait']
RETURN h.other AS waiting_on, h.key AS definition, h.reason AS reason
```
