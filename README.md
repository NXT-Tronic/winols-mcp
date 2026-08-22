# winols-mcp

An MCP (Model Context Protocol) server that lets an MCP client control a running [WinOLS](https://www.evc.de/en/product/winols.asp) instance — the standard hex/map editor for Bosch-family ECU calibration data — through WinOLS's own official "External Control" Lua automation plugin.

81 tools, covering essentially the full documented surface of that plugin: project lifecycle, checksum search/apply/verify, raw calibration-data read/write, byte-pattern search, map management, cross-version import, vehicle-data properties, QuickFixes, and version/window context.

> **Status: built directly from EVC's official plugin manual, not yet run against a live WinOLS instance.** This is a reference implementation, not a validated one. [`SETUP.md`](SETUP.md) has a staged rollout checklist — read-only tools first, on a disposable test project, before anything that writes data — and every tool description in [`server/tool_specs.py`](server/tool_specs.py) that carries real risk says so explicitly.
>
> This is an independent, unofficial project. It is not affiliated with, endorsed by, or supported by EVC electronic, the maker of WinOLS.

## Why a bridge is needed at all

WinOLS has no documented socket, COM, or RPC interface a separate process can call into. The only programmatic control surface is its "External Control" Lua plugin — and WinOLS is the Lua *host*, not the reverse: a script runs *inside* WinOLS and drives it, in the plugin manual's own words, "a bit like a macro recorder which replays keystrokes." There's no way for an external process to call a function inside a running WinOLS instance directly.

EVC's manual documents its own answer to this (section 1.8, "Samples and server usage"): a Lua script can run *permanently* inside WinOLS from program start, and "react via 'ticket' files to requests from outside, perhaps from a webserver." This project implements exactly that pattern — the requester is an MCP server instead of a webserver, but the mechanism is the vendor's own documented one, not a workaround.

## Architecture

```
 MCP client
        │  MCP over stdio
        ▼
 server/winols_mcp_server.py            <- ordinary Python process, OUTSIDE WinOLS
        │  writes a small JSON "ticket" file
        ▼
 WINOLS_BRIDGE_DIR/tickets/*.ticket.json
        │  polled via WinOLS's own Sleep(ms, "*.ticket.json") primitive
        ▼
 lua/winols_mcp_bridge.lua               <- runs INSIDE WinOLS, the only thing that
        │  calls the real WinOLS API                touches WinOLS's actual API
        ▼
 WinOLS itself (project state, hexdump, checksums, export, ...)
        │  writes a JSON response file
        ▼
 WINOLS_BRIDGE_DIR/responses/resp-*.json  <- polled by the Python server, returned to the client
```

Nothing here needs WinOLS to run headless — the bridge script is a normal Lua script inside a normal WinOLS session. A human can watch it work in real time, which is worth doing for the first several tool calls (see [`SETUP.md`](SETUP.md)).

## Files

```
winols-mcp/
  README.md               <- this file
  SETUP.md                <- install/run/staged-rollout instructions
  LICENSE
  server/
    winols_mcp_server.py  <- the MCP server (Python) — talks MCP over stdio, tickets over files
    tool_specs.py           <- single source of truth: every tool's signature/risk/enum data
    requirements.txt
  lua/
    winols_mcp_bridge.lua <- runs INSIDE WinOLS; the only thing that actually calls WinOLS's API
```

## The ticket protocol

One JSON file per request, one JSON file per response, exchanged through two directories both sides agree on (`WINOLS_BRIDGE_DIR/tickets` and `.../responses` — see `SETUP.md` step 1).

**Request** — `tickets/req-<uuid>.ticket.json`:
```json
{"id": "3f2a...", "func": "projectGetAt", "args": [32768, {"__const": "eLoHi"}, 4]}
```

**Response** — `responses/resp-<uuid>.json`:
```json
{"id": "3f2a...", "ok": true, "result": [4096, 4200, 4300, 4096]}
```

**Constant resolution** — a `{"__const": "eByte"}` argument is resolved via WinOLS's own `_G["eByte"]` at call time (values are never hardcoded in this codebase — the manual doesn't publish them, and WinOLS's own global table is the only reliable source); `{"__constor": ["eA", "eB"]}` is resolved per-name then OR'd together with WinOLS's own `binaryor()`.

## Documentation depth — written for a model reading it cold

Every one of the 81 tools carries three fields beyond its one-line description:

- **`returns`** — exactly what comes back, including WinOLS's own error/sentinel conventions (e.g. `eEmptyvalue` = -99999 signaling failure rather than a real 0) that would otherwise be easy to misread.
- **`notes`** — operational guidance a human calibrator picks up from experience but a model calling cold wouldn't: what to check before/after, common mistakes, and — where EVC's manual itself flags a function's behavior as uncertain or risky — that warning quoted verbatim.
- **`see_also`** — the tools that typically precede or follow this one in a real workflow, so a model can discover the right sequence without reading all 81 descriptions.

`tool_specs.SERVER_INSTRUCTIONS` is a catalog-wide primer (safety model, standard pre-export checklist, typical workflow shapes) surfaced once via the MCP `initialize` response's `instructions` field, so that context isn't repeated in every tool description.

## Safety model

Several tools write raw calibration bytes (`winols_project_set_at`, `winols_project_replace_bytes`) or make irreversible structural changes (`winols_delete_project_version`, `winols_project_del_map`, `winols_project_del_folder`, `winols_project_set_rights_owner`). Three independent layers, none a substitute for the others:

1. **A local refusal gate.** Every high-risk tool requires an explicit `confirm: true` argument, checked in Python *before* a ticket is ever written — a refused call never reaches WinOLS.
2. **A Lua-side allowlist.** The bridge script running inside WinOLS will only ever call the ~78 named, vetted functions in `tool_specs.REQUIRED_LUA_FUNCTIONS` — a malformed or unexpected ticket can't reach anything else.
3. **WinOLS's own safety net, unchanged.** This bridge doesn't replace WinOLS's version tree, its original-file-never-edited convention, or its compare/checksum tools — `winols_project_count_different_bytes` and `winols_project_stat_checksums` exist in the catalog specifically so an automated session can run the same pre-export checklist a human calibrator would, every time.

None of this substitutes for a human reviewing what an automated session actually did before a file is written back to real hardware.

## Full tool catalog

Grouped by each tool's `category` in `tool_specs.py`. `M` = mutating; risk shown for mutating tools only.

### Meta (2)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_ping` | | | Health check + version numbers; call first in any session |
| `winols_bridge_shutdown` | M | medium | Stops the Lua loop cleanly (not WinOLS itself) |

### Session (6)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_quit` | M | **high** | Terminates WinOLS |
| `winols_save_all` | M | medium | Saves every open project |
| `winols_close_all` | M | **high** | Closes every open project, unsaved changes lost |
| `winols_set_client` | M | low | Switch current client/customer folder |
| `winols_get_client` | | | Read current client name/path |
| `winols_new_project` | M | medium | Creates + activates a new empty project |

### Diagnostics (3)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_log` | M | low | Write to the WinOLS logfile |
| `winols_get_last_error` | | | Last Windows error code/name |
| `winols_get_version` | | | WinOLS/plugin version component |

### Filesystem (2)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_read_directory` | | | List files/folders by pattern |
| `winols_create_directory` | M | low | Create a directory |

### Project search (2)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_find_projects` | | | Search by vehicle/ECU fields |
| `winols_find_projects2` | | | Richer search, arbitrary returned columns |

### Project lifecycle (7)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_duplicate_project` | M | low | Copy a project file under a new name |
| `winols_get_project_versions` | | | List a file's versions without opening it |
| `winols_open_project_version` | M | medium | Open+activate a specific version |
| `winols_delete_project_version` | M | **high** | Permanently deletes a version |
| `winols_open_and_export` | M | medium | Open version → export → close, in one call |
| `winols_project_close` | M | medium | Close the active project (optionally delete the file — needs confirm) |
| `winols_project_save` | M | medium | Save the active project, optionally as a new version |

### Project properties (4)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_project_get_property` | | | Read vehicle/ECU/engine/checksum metadata |
| `winols_project_set_property` | M | medium | Write project metadata |
| `winols_project_search_vehicle_data` | M | low | Trigger property auto-detection |
| `winols_project_clone_vehicle_data` | M | medium | Copy metadata from similar projects |

### Import / export (3)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_project_export` | M | medium | Export active version, incl. flashing-tool-native formats |
| `winols_project_export_maps` | M | low | Export maps as .csv/.json |
| `winols_project_import` | M | medium | Import a file (DAMOS/A2L/script/binary/...) as a new version |

### Delivery (1)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_project_mail` | M | **high** | Sends a real email via the machine's mail client |

### Checksums (10)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_reactivate_checksums` | M | low | Re-enable auto-disabled checksum plugins |
| `winols_project_search_checksums` | M | low | Trigger checksum search |
| `winols_project_apply_checksums` | M | medium | Recalculate + write all pending checksums |
| `winols_project_add_checksum` | M | medium | Add a manual additive checksum block |
| `winols_project_stat_checksums` | | | Checksum health check — run before every export |
| `winols_project_get_checksum_name` | | | Detected checksum plugin's name/number/version |
| `winols_project_get_checksum_option_status` | | | Read a checksum plugin checkbox option |
| `winols_project_get_checksum_option_text` | | | Read a checksum plugin option's label |
| `winols_project_get_checksum_option_type` | | | Checkbox / text / search-again |
| `winols_project_set_checksum_option_status` | M | medium | Toggle a checksum plugin option |

### Elements (4)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_project_get_element_offset` | | | First-byte offset of the current element |
| `winols_project_get_element` | | | Which element is selected |
| `winols_project_set_element` | M | medium | Select element — changes address context for later calls |
| `winols_project_set_element_ranges` | M | medium | Redefine element address ranges (advanced/rare) |

### Annotation (3)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_project_add_comment_at` | M | low | Non-destructive annotation over an address range |
| `winols_project_get_comment_at` | | | Read a comment |
| `winols_project_del_comment_at` | M | low | Remove a comment |

### Raw data (3) — highest-consequence tools in the catalog
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_project_get_at` | | | Read raw value(s) at an address, explicit datatype |
| `winols_project_set_at` | M | **high** | **Writes calibration data.** Always read-then-verify. |
| `winols_project_set_org` | M | low | Safety/undo: reset bytes to original |

### Search / replace (2)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_project_find_bytes` | | | Axis-pattern / byte-sequence search |
| `winols_project_replace_bytes` | M | **high** | Search-and-replace bytes/values |

### Cross-version (6)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_project_find_similar_projects` | | deprecated | Use the SQL variant instead |
| `winols_project_find_similar_projects_sql` | | | Find similar/candidate same-family software versions |
| `winols_project_import_from_ols` | M | medium | Copy hexdump/maps from another project as a new version |
| `winols_project_import_changes` | M | **high** | Automatic offset-guessing import — manual calls this "susceptible to risk" unattended |
| `winols_project_auto_update` | M | medium | Trigger AutoUpdate |
| `winols_project_auto_import` | M | medium | Trigger AutoImport |

### Maps (7)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_project_find_map` | | | Look up a map by name/ID |
| `winols_project_add_map` | M | medium | Add a blank map |
| `winols_project_del_map` | M | **high** | Delete maps by address or name pattern |
| `winols_project_import_csv_json` | M | medium | Import map definitions from csv/json |
| `winols_project_import_map_pack` | M | medium | Import a .kp map pack |
| `winols_project_del_duplicate_maps` | M | **high** | Delete duplicates, no GUI confirmation |
| `winols_project_del_folder` | M | **high** | Delete a map folder and everything in it |

### Addressing (2)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_project_addr_cpu_to_raw` | | | CPU-format address → raw ("all elements") address |
| `winols_project_addr_raw_to_cpu` | | | Inverse conversion |

### Rights (2)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_project_set_right` | M | medium | Change one project export/access right |
| `winols_project_set_rights_owner` | M | **high** | Can be a one-way lockout per the manual's own warning |

### QuickFixes (3)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_project_get_quick_fix_state` | | | Read a named QuickFix's state |
| `winols_project_set_quick_fix_state` | M | **high** | Apply/revert a QuickFix |
| `winols_project_get_quick_fixes` | | | List available QuickFixes |

### Version context (2)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_version_get_property` | | | Name/comment/state/CVN/checksum/... of the active version |
| `winols_version_set_property` | M | medium | Write a version property |

### Window context (4)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_window_get_active` | | | Session-scoped id of the active window |
| `winols_window_set_active` | M | medium | Activate a window (changes context) |
| `winols_window_get_map_properties` | | | Read a map's name/scaling/axis fields |
| `winols_window_set_map_properties` | M | medium | Set a map's name/scaling/axis fields |

### Network (1)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_http_request` | M | **high** | WinOLS issues an outbound HTTP call — can exfiltrate local files, treat accordingly |

### Misc (1)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_start_url` | M | low | Open a browser window on the WinOLS machine |

### Validation (1)
| Tool | M | Risk | Description |
|---|---|---|---|
| `winols_project_count_different_bytes` | | | Scriptable compare-tool — run before every export |

**81 tools total** (78 real WinOLS API functions + `winols_ping` (internally reuses `GetVersion`) + 2 bridge-internal pseudo-operations, `winols_bridge_shutdown` and `winols_http_request`). Deliberately excluded: blocking UI dialogs, bridge-internal primitives (`Sleep`, `MessagePump`), `requirex` (arbitrary Lua file execution), and pure utilities with no WinOLS-state dependency — see the top of `lua/winols_mcp_bridge.lua` for the itemized list and reasoning.

## Prerequisites

- Licensed WinOLS **≥ v1.219**, plus the **"External Control" plugin** licensed separately (product code `OLS530`) — not included in the base WinOLS license.
- Python **3.10+** and the official MCP SDK (`pip install -r server/requirements.txt`).

Full setup, a matching-paths checklist, and the staged rollout: [`SETUP.md`](SETUP.md).

## Extending or re-verifying this

`server/tool_specs.py` is the single source of truth for every tool's signature, default values, and risk tier — the Python schema generation and (by hand, cross-checked) the Lua allowlist in `lua/winols_mcp_bridge.lua` both derive from it. If EVC updates the plugin manual, or real usage confirms/corrects one of the arity assumptions flagged in that file's comments, update `tool_specs.py` first and propagate from there. A cross-check that both allowlists name exactly the same functions:

```python
import re, sys; sys.path.insert(0, "server")
import tool_specs as ts
lua = open("lua/winols_mcp_bridge.lua", encoding="utf-8").read()
body = lua[lua.index("local ALLOWED_FUNCTIONS = {"):lua.index("}", lua.index("local ALLOWED_FUNCTIONS = {"))]
lua_names = set(re.findall(r"(\w+)\s*=\s*true", body))
assert lua_names == set(ts.REQUIRED_LUA_FUNCTIONS), (lua_names ^ set(ts.REQUIRED_LUA_FUNCTIONS))
print("OK — allowlists match:", len(lua_names), "functions")
```

## License

MIT — see [`LICENSE`](LICENSE).
