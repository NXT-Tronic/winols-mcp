--[[
winols_mcp_bridge.lua — the WinOLS-side half of the MCP bridge.

Implements exactly the "server usage" pattern documented in EVC's official manual
(LuaManualEn.pdf, section 1.8): "the script isn't simply applied to the current project.
Instead the script is running permanently since program start and reacts via 'ticket' files
to requests from outside, perhaps from a webserver." Here, the "webserver" is
../server/winols_mcp_server.py — an MCP server the AI client talks to over stdio.

HOW TO START THIS SCRIPT (per the manual's "Starting LUA" section — 3 options):
  1. Launch WinOLS with this file's full path as a parameter (requires WinOLS not already
     running), OR
  2. Drag-and-drop this .lua file onto the WinOLS frame window, OR
  3. Drag-and-drop it onto an open WinOLS project window (also sets that project as the
     script's default context — usually not what you want for a server-mode bridge; prefer
     option 1 or 2 so the bridge starts with no project pre-selected).

CONFIGURE TICKETS_DIR / RESPONSES_DIR BELOW to match WINOLS_BRIDGE_DIR in the Python server's
environment (default: C:\WinOLS-MCP-Bridge\tickets and \responses).

>>> WRITTEN DIRECTLY FROM THE OFFICIAL MANUAL, NOT TESTED AGAINST A LIVE WINOLS INSTANCE. <<<
>>> Read ../SETUP.md's staged rollout checklist before trusting this with real files.      <<<

SECURITY MODEL: a ticket's "func" field is only ever dispatched if it appears literally in
ALLOWED_FUNCTIONS (mirrors server/tool_specs.REQUIRED_LUA_FUNCTIONS exactly) or in
PSEUDO_FUNCTIONS below. Every other name is refused with an error response — this bridge
can NEVER be made to call an arbitrary Lua global, `requirex` a file, or otherwise execute
code beyond the ~80 vetted WinOLS API functions this catalog was built from.
--]]

local TICKETS_DIR   = "C:\\WinOLS-MCP-Bridge\\tickets"
local RESPONSES_DIR = "C:\\WinOLS-MCP-Bridge\\responses"
local POLL_MS        = 300   -- how long Sleep() waits for a new *.ticket.json before looping again
local LOOP_LOG_EVERY  = 200   -- log a heartbeat every N idle loop iterations (roughly POLL_MS*this ms)

-- ===========================================================================================
-- Allowlist — the ONLY real WinOLS globals this bridge will ever call. Keep this in exact
-- sync with server/tool_specs.REQUIRED_LUA_FUNCTIONS; there's no clever way to derive one
-- from the other across the Lua/Python boundary, so both are maintained by hand and the
-- SETUP.md checklist tells you to diff them after any edit to either.
-- ===========================================================================================
local ALLOWED_FUNCTIONS = {
  -- global functions (manual 2.2)
  Log=true, Quit=true, SaveAll=true, CloseAll=true, SetClient=true, GetClient=true,
  NewProject=true, GetVersion=true, FindProjects=true, FindProjects2=true,
  DuplicateProject=true, GetProjectVersions=true, OpenProjectVersion=true,
  DeleteProjectVersion=true, OpenAndExport=true, ReactivateChecksums=true, StartUrl=true,
  ReadDirectory=true, CreateDirectory=true, GetLastError=true,

  -- context: project (manual 2.4)
  projectGetProperty=true, projectSetProperty=true, projectClose=true, projectSave=true,
  projectExport=true, projectExportMaps=true, projectImport=true, projectMail=true,
  projectSearchChecksums=true, projectApplyChecksums=true, projectAddChecksum=true,
  projectStatChecksums=true, projectGetChecksumName=true, projectGetChecksumOptionStatus=true,
  projectGetChecksumOptionText=true, projectGetChecksumOptionType=true,
  projectSetChecksumOptionStatus=true, projectGetElementOffset=true, projectGetElement=true,
  projectSetElement=true, projectSetElementRanges=true, projectAddCommentAt=true,
  projectGetCommentAt=true, projectDelCommentAt=true, projectGetAt=true, projectSetAt=true,
  projectSetOrg=true, projectFindBytes=true, projectReplaceBytes=true,
  projectFindSimilarProjects=true, projectFindSimilarProjectsSql=true,
  projectImportFromOls=true, projectFindMap=true, projectAddMap=true, projectDelMap=true,
  projectImportCsvJson=true, projectImportMapPack=true, projectDelDuplicateMaps=true,
  projectCountDifferentBytes=true, projectDelFolder=true, projectSetRight=true,
  projectSetRightsOwner=true, projectImportChanges=true, projectAutoUpdate=true,
  projectAutoImport=true, projectSearchVehicleData=true, projectCloneVehicleData=true,
  projectGetQuickFixState=true, projectSetQuickFixState=true, projectGetQuickFixes=true,
  projectAddrCpuToRaw=true, projectAddrRawToCpu=true,

  -- context: version (manual 2.5)
  versionGetProperty=true, versionSetProperty=true,

  -- context: window (manual 2.6)
  windowGetActive=true, windowSetActive=true, windowGetMapProperties=true,
  windowSetMapProperties=true,
}

-- Deliberately NOT in the allowlist, and why (see README.md
-- for the full explanation):
--   TextEntryDialog, MessageBox   — blocking modal dialogs; would hang this server loop
--                                    forever waiting for a human to click something nobody
--                                    is watching for.
--   Sleep, MessagePump            — bridge-internal machinery, used BY this loop itself below,
--                                    not something a remote ticket should be able to invoke.
--   requirex                      — loads and executes an arbitrary external Lua file. Never.
--   usestrict                     — script-authoring-time hygiene, meaningless at runtime.
--   fromhex, tohex, fromJSON, toJSON, binaryor, binaryxor, binaryand, timeGetTime,
--   RemoveNonFilenameCharacters   — pure utilities with no WinOLS-state dependency; the
--                                    Python side computes these itself, no round-trip needed.

-- ===========================================================================================
-- Pseudo-functions: operations the bridge implements itself rather than a single real WinOLS
-- global (multi-step Http* sequences, or bridge-loop control). Each takes the ticket's
-- already-resolved args array and returns a plain Lua value to serialize back as the result.
-- ===========================================================================================
local shouldStop = false

local PSEUDO_FUNCTIONS = {

  __bridge_shutdown__ = function(args)
    shouldStop = true
    return "shutdown signaled — bridge will stop after this ticket"
  end,

  __composite_http__ = function(args)
    -- args: {url, verb, headers={{name,value},...}, params={{name,value},...},
    --        files={{paramName,path},...}, saveResponseToFile_or_nil}
    local url, verb, headers, params, files, saveTo = args[1], args[2], args[3], args[4], args[5], args[6]
    verb = verb or "GET"
    headers = headers or {}
    params = params or {}
    files = files or {}

    local ok = HttpStart(url, verb)
    if not ok then error("HttpStart failed for "..tostring(url)) end
    for i = 1, #headers do
      HttpAddHeader(headers[i][1], headers[i][2])
    end
    for i = 1, #params do
      HttpAddParam(params[i][1], params[i][2])
    end
    for i = 1, #files do
      HttpAddFile(files[i][1], files[i][2])
    end
    local statusCode = HttpExecute()
    local statusText = HttpResponseError()
    local result = { status_code = statusCode, status_text = statusText }
    if saveTo and saveTo ~= "" then
      HttpResponseFile(saveTo)
      result.body_or_saved_path = saveTo
    else
      result.body_or_saved_path = HttpResponseString()
    end
    return result
  end,
}

-- ===========================================================================================
-- Const resolution: {"__const": "eByte"} -> the real WinOLS global _G["eByte"];
-- {"__constor": {"eA","eB"}} -> binaryor(_G["eA"], _G["eB"]).
-- ===========================================================================================
local function resolveOne(name)
  local v = _G[name]
  if v == nil then
    error("unknown WinOLS constant (not found in this WinOLS/plugin version): "..tostring(name))
  end
  return v
end

local function resolveArgs(rawArgs)
  local out = {}
  local n = #rawArgs
  for i = 1, n do
    local v = rawArgs[i]
    if type(v) == "table" and v.__const ~= nil then
      out[i] = resolveOne(v.__const)
    elseif type(v) == "table" and v.__constor ~= nil then
      local combined = nil
      for _, name in ipairs(v.__constor) do
        local resolved = resolveOne(name)
        combined = (combined == nil) and resolved or binaryor(combined, resolved)
      end
      out[i] = combined or 0
    else
      out[i] = v
    end
  end
  out.n = n
  return out
end

-- ===========================================================================================
-- Ticket processing
-- ===========================================================================================

local function readFile(path)
  local f = io.open(path, "rb")
  if not f then return nil end
  local content = f:read("*a")
  f:close()
  return content
end

local function writeFileAtomic(path, content)
  -- WinOLS/Lua has no atomic rename primitive documented, so this writes the response
  -- directly. The Python side reads response files by exact name only after a ticket is
  -- gone, and treats a JSON-decode failure as "not ready yet, keep polling" — a torn read
  -- is extremely unlikely at this file size but not structurally impossible; acceptable for
  -- a reference implementation, called out in SETUP.md.
  local f = io.open(path, "w")
  if not f then error("could not open response file for writing: "..path) end
  f:write(content)
  f:close()
end

local function buildErrorResponse(id, message)
  return toJSON({ id = id, ok = false, result = nil, error = tostring(message) })
end

local function processTicketFile(fullPath)
  local content = readFile(fullPath)
  if content == nil or content == "" then
    os.remove(fullPath)
    return
  end

  local parseOk, ticketOrErr = pcall(fromJSON, content)
  if not parseOk then
    Log("winols_mcp_bridge: malformed ticket JSON in "..fullPath..": "..tostring(ticketOrErr))
    os.remove(fullPath)
    return
  end
  local ticket = ticketOrErr
  local id = ticket.id
  local funcName = ticket.func
  local rawArgs = ticket.args or {}

  if id == nil or funcName == nil then
    Log("winols_mcp_bridge: ticket missing id/func: "..fullPath)
    os.remove(fullPath)
    return
  end

  local responsePath = RESPONSES_DIR.."\\resp-"..id..".json"
  local responseJson

  local pseudo = PSEUDO_FUNCTIONS[funcName]
  if pseudo then
    local ok, resultOrErr = pcall(pseudo, rawArgs)
    if ok then
      responseJson = toJSON({ id = id, ok = true, result = resultOrErr })
    else
      responseJson = buildErrorResponse(id, resultOrErr)
    end

  elseif ALLOWED_FUNCTIONS[funcName] then
    local fn = _G[funcName]
    if type(fn) ~= "function" then
      responseJson = buildErrorResponse(
        id, "function not present in this WinOLS/plugin version: "..funcName)
    else
      local resolveOk, resolvedOrErr = pcall(resolveArgs, rawArgs)
      if not resolveOk then
        responseJson = buildErrorResponse(id, resolvedOrErr)
      else
        local resolved = resolvedOrErr
        local callResults = { pcall(fn, table.unpack(resolved, 1, resolved.n)) }
        local callOk = callResults[1]
        if callOk then
          local returnCount = #callResults - 1
          local result
          if returnCount <= 1 then
            result = callResults[2]
          else
            result = {}
            for i = 2, #callResults do result[i - 1] = callResults[i] end
          end
          responseJson = toJSON({ id = id, ok = true, result = result })
        else
          responseJson = buildErrorResponse(id, callResults[2])
        end
      end
    end

  else
    responseJson = buildErrorResponse(id, "function not in allowlist, refused: "..tostring(funcName))
  end

  local writeOk, writeErr = pcall(writeFileAtomic, responsePath, responseJson)
  if not writeOk then
    Log("winols_mcp_bridge: failed writing response for ticket "..id..": "..tostring(writeErr))
  end

  os.remove(fullPath)
end

-- ===========================================================================================
-- Main loop
-- ===========================================================================================

CreateDirectory(TICKETS_DIR)
CreateDirectory(RESPONSES_DIR)
Log("winols_mcp_bridge: starting. tickets="..TICKETS_DIR.." responses="..RESPONSES_DIR)

local idleLoops = 0
while not shouldStop do
  -- Blocks (while still pumping WinOLS's own message loop) until a *.ticket.json file
  -- appears or POLL_MS elapses — this is exactly Sleep()'s documented second-parameter
  -- behavior (manual 2.2.27), the sanctioned primitive for this whole pattern.
  Sleep(POLL_MS, TICKETS_DIR.."\\*.ticket.json")
  MessagePump()

  local files = ReadDirectory(TICKETS_DIR.."\\*.ticket.json")
  if files ~= nil and #files > 0 then
    idleLoops = 0
    -- process oldest-looking-name first; uuid-based names have no inherent order, but a
    -- plain ascending sort is a reasonable, deterministic tie-breaker.
    table.sort(files)
    for i = 1, #files do
      local ok, err = pcall(processTicketFile, TICKETS_DIR.."\\"..files[i])
      if not ok then
        Log("winols_mcp_bridge: unhandled error processing "..files[i]..": "..tostring(err))
      end
      MessagePump()
    end
  else
    idleLoops = idleLoops + 1
    if idleLoops % LOOP_LOG_EVERY == 0 then
      Log("winols_mcp_bridge: idle, waiting for tickets ("..idleLoops.." polls so far)")
    end
  end
end

Log("winols_mcp_bridge: shutdown signal received, exiting main loop.")
-- Deliberately does NOT call Quit() — per the manual, that terminates WinOLS itself, which
-- is a separate, explicit decision this bridge leaves to a human or to winols_quit.
