---
name: behavior_planning
description: Experimental bounded task-level behavior trees using existing Lua skills, structured conditions and explicit model supervision checkpoints. Read when a multi-step task needs reusable branching or checked continuation; a short existing Lua module is still preferable for simple work.
---

# Task-level behavior planning (experimental)

Use `numen.bt.run(plan, bindings, opts)` inside the ordinary `lua` tool. This is a Lua composition module,
not a second brain, a new body driver or a replacement for native danger reflexes. All world actions still
call the ordinary APIs and go through the ordinary execution, stop, event and permission paths. Sharing
approval is unchanged. A tree or its progress journal never grants a visitor authority.

Natural-language intent and task changes are your decisions. Checks here operate on structured world data;
do not classify players' sentences with keywords. Existing modules already execute locally: do not replace
an efficient `numen.work.mine(cluster)` with a tree merely to claim fewer model calls.

## Plan and bindings

A plan is plain data `{id='task', revision=1, root=...}`. Every node has a unique `id`.
Supported types:

- `sequence`: `children`, run in order, stop on failure or supervision.
- `selector`: `children`, choose the first successful branch; only a condition/precondition failure permits
  trying another branch. An action error or unconfirmed effect always returns to supervision.
- `condition`: `check`, optional `args`; a named read-only check returns a boolean.
- `action`: `skill`, optional `args`, `before` and `after` check names. The skill callback calls existing
  APIs/modules and returns plain serializable data (or nil). Do not return handles with metatables.
- `checkpoint`: explicitly hand control back to the model before proceeding.

`bindings={skills={...},checks={...}}` contains Lua functions. Skills receive `(args, board)`; checks receive
`(args, board, result)` and must read actual structured state when confirming world effects. Checks being
read-only is a programming contract, not a Lua security boundary; permissions remain enforced by Java.
`opts.board` is scratch data, not durable memory. Do not fabricate success by setting a boolean in this
board: query the world/inventory through normal APIs.

For example, after obtaining `destination` from a scan or the player:

```lua
local p = {id='arrive_at_destination', revision=1, root={id='root',type='sequence',children={
  {id='walk',type='action',skill='walk',after='arrived'},
  {id='review',type='checkpoint'}
}}}
local bindings = {
  skills={walk=function() numen.move.walk(destination) end},
  checks={arrived=function()
    local pos = numen.status.self().pos
    local dx, dz = pos.x-destination.x, pos.z-destination.z
    return dx*dx+dz*dz <= 4
  end}
}
return numen.bt.run(p, bindings, {max_actions=4})
```

This example checks horizontal arrival within two blocks; a task needing a particular height or dimension
must also check those facts. The module validates all node types, references and bounds before any leaf
starts. No arbitrary string evaluation or parallel body control is added.

## Supervision and progress

Return the result of `run` to the agent. Read `status`, `reason`, `node`, `trace` and `journal`.
`max_actions` is 1..64 (default 8). The next action after that budget returns `needs_supervision`;
an explicit checkpoint does so even below the budget. These are logical action boundaries, not wall-clock
deadlines. A single long-running skill remains subject to Numen's existing script limits and urgent events;
this module cannot insert supervision into the middle of an opaque skill. Split such a skill if needed.

After supervising, pass the returned journal to a later run of the same plan and bindings. To cross an
explicit checkpoint, also pass `resume_checkpoint='review'`. Completed actions are skipped only if their
after checks still confirm the world. Changed plan content/revision rejects the old journal. Changed world,
missing confirmation, action error or failed postcondition requires inspection and a revised plan; there
is no automatic retry of a possibly partial world action.

Journals are advisory, not signed execution receipts or authorization. Native API receipts remain the
source of truth. The module does not automatically persist its in-memory tree on an urgent interrupt or a
server restart. Use the existing memory/goal facilities to record confirmed progress and inspect the world
before replanning. Do not resume by blindly replaying a side effect. Changing skill/check implementations
requires a new plan revision too: a data signature does not hash the callback code.

Save reusable code deliberately with `numen.module.save`; temporary programs are not automatically learned.
This skill is experimental. It does not guarantee lower model latency, better task success or novel research.
