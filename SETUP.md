# Setup

Read this fully before starting WinOLS with the bridge script. See [`README.md`](README.md) for the architecture/safety model this setup implements, and the header comments in [`server/winols_mcp_server.py`](server/winols_mcp_server.py) and [`lua/winols_mcp_bridge.lua`](lua/winols_mcp_bridge.lua) for the same warning repeated where you're actually editing: **this was built from EVC's manual, not tested against a live WinOLS install.** The staged rollout at the bottom of this file exists specifically to catch mistakes before they touch a real calibration file.

## Prerequisites

- Licensed WinOLS **≥ v1.219** (the plugin manual's stated minimum for External Control at all).
- The **"External Control" plugin** licensed separately — product code `OLS530`, NOT included in the base WinOLS license or in the checksum module. See [EVC's product page](https://www.evc.de/en/product/ols/lua.asp).
- Several tools in the catalog declare a higher per-function minimum version (e.g. `projectSetOrg` needs 5.38.05, QuickFix tools need 5.72) — check `tool_specs.TOOLS[i].min_winols` for anything you plan to rely on, against `winols_get_version`'s actual output on your install.
- Python **3.10+** and the official MCP SDK: `pip install -r server/requirements.txt`.
- Confirm access to the `io` library from Lua is NOT disabled on your install — the manual notes `[Note: Access to the io library is disabled for solutions]`, which applies to packaged/sold third-party "solutions," not a direct External Control license used as documented here. If your specific license has `io` disabled, the file-ticket bridge as written won't work — see the note at the bottom of this file for the HTTP-based fallback.

## 1. Configure matching paths

Both halves of the bridge need to agree on one directory. Pick one (default used throughout):

```
C:\WinOLS-MCP-Bridge\
  tickets\      <- requests, written by the Python server, consumed by the Lua script
  responses\    <- results, written by the Lua script, consumed by the Python server
```

- **Lua side**: edit `TICKETS_DIR` / `RESPONSES_DIR` at the top of [`lua/winols_mcp_bridge.lua`](lua/winols_mcp_bridge.lua) if you're not using the default.
- **Python side**: set the `WINOLS_BRIDGE_DIR` environment variable (defaults to `C:\WinOLS-MCP-Bridge` if unset) wherever you launch/register the MCP server.

Both directories are created automatically by each side on startup if missing.

## 2. Start the Lua bridge inside WinOLS

Per the plugin manual's "Starting LUA" section, pick one:

- **Recommended**: with WinOLS **not already running**, launch it with the script's full path as a command-line parameter, e.g.:
  ```
  "C:\Program Files\EVC electronic\WinOLS\winols.exe" "C:\path\to\winols-mcp\lua\winols_mcp_bridge.lua"
  ```
- Or drag-and-drop `winols_mcp_bridge.lua` onto the empty WinOLS frame window (no project open) once WinOLS is already running.
- Avoid dropping it onto an already-open project window — that sets the script's default context to that project, which isn't what you want for a server-mode bridge meant to serve many projects over its lifetime.

Check the WinOLS logfile for `winols_mcp_bridge: starting.` — that confirms the loop is up.

## 3. Register the MCP server

Point your MCP client at `server/winols_mcp_server.py`, running with Python and the `WINOLS_BRIDGE_DIR` env var set to match step 1 if you changed the default. Example MCP config (exact key names depend on your client):

```json
{
  "mcpServers": {
    "winols": {
      "command": "python",
      "args": ["C:\\path\\to\\winols-mcp\\server\\winols_mcp_server.py"],
      "env": { "WINOLS_BRIDGE_DIR": "C:\\WinOLS-MCP-Bridge" }
    }
  }
}
```

If `winols_mcp_server.py` fails to start with an import/attribute error around the `Server`/`stdio_server`/`get_capabilities`/`InitializationOptions` calls at the bottom of the file, your installed `mcp` package version has a different low-level bootstrap API than what this was written against — check https://github.com/modelcontextprotocol/python-sdk for your version's pattern and adjust just that block; everything above `main()` is independent of it.

## 4. Staged rollout — do this before trusting the bridge with anything real

This order exists because several of the trickier marshalling decisions in `server/winols_mcp_server.py` (documented in comments there) were made from reading the manual's text, not from observing real WinOLS behavior. Validate cheap, safe operations first.

1. **`winols_ping`** — confirms the whole chain (MCP client → Python server → ticket file → Lua bridge → WinOLS API → response file → back) works at all, with zero project state involved. If this fails, work the "ticket never answered" troubleshooting below before going any further.
2. **Read-only tools against a throwaway/test project** — `winols_project_get_property`, `winols_project_get_at`, `winols_read_directory`, `winols_find_projects`, `winols_project_count_different_bytes`, `winols_project_stat_checksums`. Compare results against what the WinOLS GUI itself shows for the same project — this is your ground truth for whether address/context/const-resolution assumptions are actually correct on your install.
3. **Low-risk mutating tools on a disposable project** — `winols_project_add_comment_at` / `winols_project_del_comment_at` (non-destructive to data), `winols_new_project`, `winols_duplicate_project`. Confirm in the GUI that exactly the intended change happened.
4. **`winols_project_set_at` on a disposable, already-backed-up project only** — read the target cell first with `winols_project_get_at`, write it, read it back, and visually confirm in WinOLS before ever pointing this at a file that matters. This is the single highest-consequence tool in the catalog.
5. **The genuinely arity-sensitive tools flagged in code comments** — `winols_project_set_org` (0/1/2-argument WinOLS overload), `winols_project_find_bytes` (end_address optionality), `winols_project_add_checksum` (behavior is documented as depending on argument *count*, not just value) — verify each against the GUI's own behavior for the same operation before relying on them unattended.
6. **Only then**: export/write-back tools, checksum application, cross-version import tools — and always with `winols_project_count_different_bytes` + `winols_project_stat_checksums` run immediately before export. This is the same discipline a manual WinOLS workflow already requires: recalculate checksums, compare against the original, only then export.

## Troubleshooting

- **`winols_ping` times out** — confirm the Lua script is actually running (check the WinOLS logfile for the startup message and periodic idle heartbeats), confirm `WINOLS_BRIDGE_DIR`/`TICKETS_DIR`/`RESPONSES_DIR` genuinely match on both sides (a trailing backslash mismatch is the most likely culprit), and confirm the Python process actually has write access to that directory.
- **A tool call returns `function not in allowlist, refused`** — the ticket's `func` name doesn't match `ALLOWED_FUNCTIONS` in the Lua script exactly (case-sensitive). If you've edited `tool_specs.py`, re-check `REQUIRED_LUA_FUNCTIONS` against the Lua allowlist by hand — nothing keeps them in sync automatically (see the cross-check snippet in `README.md`).
- **`unknown WinOLS constant`** — the symbolic name sent doesn't exist as a global in your WinOLS/plugin version; cross-check the exact spelling against the manual and your version's actual feature set (const names tied to a `min_winols` requirement won't exist on an older install).
- **A tool call hangs until timeout, no error** — most likely the Lua bridge crashed the whole main loop despite the `pcall` wrapping (check the WinOLS logfile for the last message before it went quiet), or WinOLS itself is blocked on an unrelated modal dialog — `MessagePump()` keeps the app responsive but can't dismiss a dialog for you.

## If `io` access is disabled on your license

The file-ticket mechanism in `lua/winols_mcp_bridge.lua` needs `io.open`/`os.remove`. If your specific External Control license has these disabled (see the manual's note on "solutions"), this bridge as written cannot read/write ticket or response files, and would need to be redesigned around the `Http*` functions instead (the Lua script polling an HTTP endpoint the Python server exposes, rather than the reverse) — a materially different architecture not implemented here. Confirm `io` access with EVC/your reseller before investing time in the setup above.
