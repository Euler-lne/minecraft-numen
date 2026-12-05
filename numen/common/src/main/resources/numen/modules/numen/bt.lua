-- Experimental task-level behavior trees over existing Lua skills; world actions keep the normal Numen execution path.
local M = {}

local function bad(message)
  raise("bad_argument", "behavior tree: " .. message)
end

local function integer(n, low, high)
  return type(n) == "number" and n == math.floor(n) and n >= low and n <= high
end

local function name(value)
  return type(value) == "string" and #value > 0 and #value <= 96
end

-- A bounded, canonical copy prevents callbacks from changing the plan while it runs.
local function copy(value, depth, seen)
  if depth > 20 then bad("data is too deep") end
  local kind = type(value)
  if kind == "nil" or kind == "boolean" then return value, tostring(value) end
  if kind == "number" then
    if value ~= value or value == math.huge or value == -math.huge then bad("non-finite number") end
    return value, string.format("%.17g", value)
  end
  if kind == "string" then
    if #value > 32768 then bad("string is too long") end
    return value, string.format("%q", value)
  end
  if kind ~= "table" or getmetatable(value) ~= nil then bad("plain data required") end
  if seen[value] then bad("cyclic data") end
  seen[value] = true
  local keys = {}
  for k in pairs(value) do
    if type(k) ~= "string" and not integer(k, 1, 128) then bad("invalid data key") end
    keys[#keys + 1] = k
    if #keys > 128 then bad("too many data fields") end
  end
  table.sort(keys, function(a, b)
    if type(a) ~= type(b) then return type(a) < type(b) end
    return a < b
  end)
  local out, pieces = {}, {"{"}
  for _, k in ipairs(keys) do
    local v, encoded = copy(value[k], depth + 1, seen)
    out[k] = v
    pieces[#pieces + 1] = string.format("[%q]=", tostring(k)) .. type(k) .. ":" .. encoded .. ";"
  end
  pieces[#pieces + 1] = "}"
  seen[value] = nil
  local encoded = table.concat(pieces)
  if #encoded > 32768 then bad("plan/data is too large") end
  return out, encoded
end

local function validate(plan, bindings)
  if type(plan) ~= "table" or not name(plan.id) or not integer(plan.revision, 1, 1000000000) then
    bad("plan needs id, positive revision and root")
  end
  if type(bindings) ~= "table" then bad("bindings required") end
  local skills, checks = bindings.skills or {}, bindings.checks or {}
  local nodes, count = {}, 0
  local function reference(group, key)
    if not name(key) or type(group[key]) ~= "function" then bad("unknown binding " .. tostring(key)) end
  end
  local function visit(node, depth)
    if depth > 16 or type(node) ~= "table" or not name(node.id) then bad("invalid node/depth") end
    if nodes[node.id] then bad("duplicate node id " .. node.id) end
    nodes[node.id] = node
    count = count + 1
    if count > 128 then bad("more than 128 nodes") end
    local allowed = {id = true, type = true}
    if node.type == "sequence" or node.type == "selector" then
      allowed.children = true
      if type(node.children) ~= "table" or #node.children == 0 then bad("empty composite") end
      local n = 0
      for k in pairs(node.children) do
        if not integer(k, 1, #node.children) then bad("children must be a dense array") end
        n = n + 1
      end
      if n ~= #node.children then bad("children must be a dense array") end
      for _, child in ipairs(node.children) do visit(child, depth + 1) end
    elseif node.type == "condition" then
      allowed.check, allowed.args = true, true
      reference(checks, node.check)
    elseif node.type == "action" then
      allowed.skill, allowed.args, allowed.before, allowed.after = true, true, true, true
      reference(skills, node.skill)
      if node.before ~= nil then reference(checks, node.before) end
      if node.after ~= nil then reference(checks, node.after) end
    elseif node.type ~= "checkpoint" then
      bad("unknown node type " .. tostring(node.type))
    end
    for k in pairs(node) do if not allowed[k] then bad("unknown node field " .. tostring(k)) end end
  end
  for k in pairs(plan) do if k ~= "id" and k ~= "revision" and k ~= "root" then bad("unknown plan field") end end
  visit(plan.root, 1)
  return nodes, skills, checks
end

---Run one bounded task-tree segment in the normal script worker. API leaves yield through Program, never the server tick.
---Sequence/selector remember completed actions within a segment. Conditions are structured read-only checks, not text classifiers.
---opts: board (scratch data), max_actions (1..64, default 8), journal (a previous return), resume_checkpoint (explicit acknowledgement).
---A journal is advisory progress, not authority or a restart guarantee. Resuming rechecks every completed action's after condition.
---Return status success/failure/needs_supervision, reason, node, journal and trace. No failed/uncertain action is retried here.
function M.run(plan, bindings, opts)
  opts = opts or {}
  if type(opts) ~= "table" then bad("options must be a table") end
  for k in pairs(opts) do
    if k ~= "board" and k ~= "max_actions" and k ~= "journal" and k ~= "resume_checkpoint" then
      bad("unknown option " .. tostring(k))
    end
  end
  local frozen, signature = copy(plan, 0, {})
  local nodes, skills, checks = validate(frozen, bindings)
  local limit = opts.max_actions
  if limit == nil then limit = 8 end
  if not integer(limit, 1, 64) then bad("max_actions must be 1..64") end
  local board = opts.board or {}
  local state = {signature = signature, done = {}, checkpoints = {}, selected = {}}
  if opts.journal then
    state = copy(opts.journal, 0, {})
    if state.signature ~= signature then bad("journal belongs to a different plan/revision") end
    if type(state.done) ~= "table" or type(state.checkpoints) ~= "table" or type(state.selected) ~= "table" then
      bad("invalid journal")
    end
  end
  local trace, used = {}, 0
  local function event(id, status, reason)
    trace[#trace + 1] = {node = id, status = status, reason = reason}
  end
  local function result(status, reason, id)
    return {status = status, reason = reason, node = id, journal = state, trace = trace, actions = used}
  end
  local function check(key, args, value)
    local answer = checks[key](copy(args or {}, 0, {}), board, value)
    if type(answer) ~= "boolean" then bad("check " .. key .. " must return boolean") end
    return answer
  end
  -- A stopped or restarted script cannot infer that an uncertain world action is safe to replay.
  if state.blocked then return result("needs_supervision", state.blocked.reason, state.blocked.node) end
  for id, index in pairs(state.selected) do
    local node = nodes[id]
    if not node or node.type ~= "selector" or not integer(index, 1, #node.children) then
      bad("invalid selected branch")
    end
  end
  for id, receipt in pairs(state.done) do
    local node = nodes[id]
    if not node or node.type ~= "action" or type(receipt) ~= "table" then bad("invalid completed action") end
    if not node.after or not check(node.after, node.args, receipt.value) then
      state.blocked = {node = id, reason = "resume_unconfirmed"}
      return result("needs_supervision", "resume_unconfirmed", id)
    end
  end
  local function step(node)
    if node.type == "sequence" or node.type == "selector" then
      if node.type == "selector" and state.selected[node.id] then
        local status, reason, id = step(node.children[state.selected[node.id]])
        if status == "failure" then return "needs_supervision", "branch_invalidated", id end
        return status, reason, id
      end
      for index, child in ipairs(node.children) do
        local status, reason, id = step(child)
        if status == "needs_supervision" then
          if node.type == "selector" then state.selected[node.id] = index end
          return status, reason, id
        end
        if node.type == "sequence" and status == "failure" then return status, reason, id end
        if node.type == "selector" and status == "success" then
          state.selected[node.id] = index
          return status, reason, id
        end
      end
      return node.type == "sequence" and "success" or "failure", "children_finished", node.id
    elseif node.type == "condition" then
      local status = check(node.check, node.args) and "success" or "failure"
      event(node.id, status, "condition")
      return status, "condition", node.id
    elseif node.type == "checkpoint" then
      if state.checkpoints[node.id] then return "success", "checkpoint_acknowledged", node.id end
      if state.paused == node.id and opts.resume_checkpoint == node.id then
        state.paused = nil
        state.checkpoints[node.id] = true
        event(node.id, "success", "checkpoint_acknowledged")
        return "success", "checkpoint_acknowledged", node.id
      end
      state.paused = node.id
      event(node.id, "needs_supervision", "checkpoint")
      return "needs_supervision", "checkpoint", node.id
    end
    if state.done[node.id] then
      event(node.id, "success", "confirmed_receipt")
      return "success", "confirmed_receipt", node.id
    end
    if used >= limit then
      event(node.id, "needs_supervision", "action_budget")
      return "needs_supervision", "action_budget", node.id
    end
    if node.before and not check(node.before, node.args) then
      event(node.id, "failure", "precondition")
      return "failure", "precondition", node.id
    end
    used = used + 1
    event(node.id, "running", "skill_started")
    local ok, value = pcall(skills[node.skill], copy(node.args or {}, 0, {}), board)
    if not ok then
      -- Do not silently try a different world action after a possibly partial failure.
      state.blocked = {node = node.id, reason = "action_error", detail = string.sub(tostring(value), 1, 4096)}
      event(node.id, "needs_supervision", "action_error")
      return "needs_supervision", "action_error", node.id
    end
    local safe = copy(value, 0, {})
    state.done[node.id] = {value = safe}
    if node.after and not check(node.after, node.args, value) then
      state.blocked = {node = node.id, reason = "postcondition"}
      event(node.id, "needs_supervision", "postcondition")
      return "needs_supervision", "postcondition", node.id
    end
    event(node.id, "success", "skill_finished")
    return "success", "skill_finished", node.id
  end
  local status, reason, id = step(frozen.root)
  return result(status, reason, id)
end

return M
