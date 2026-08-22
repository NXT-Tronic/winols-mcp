#!/usr/bin/env python3
"""
winols_mcp_server.py — MCP server bridging an MCP client (Claude) to a running WinOLS
instance, via WinOLS's official "External Control" Lua plugin's documented file-ticket
"server usage" pattern (EVC LuaManualEn.pdf, section 1.8).

    +-----------+   MCP over stdio   +--------------------+   ticket .json files   +------------------------+
    | MCP client|<------------------>|  THIS PROCESS       |<---------------------->| lua/winols_mcp_bridge   |
    | (Claude)  |                    |  (winols_mcp_server) |   in WINOLS_BRIDGE_DIR |  .lua, running INSIDE  |
    +-----------+                    +--------------------+                        |  WinOLS               |
                                                                                     +------------------------+

This process never talks to WinOLS directly — there is no socket/COM interface for that (see
README.md for why). It drops a small JSON ticket file into WINOLS_BRIDGE_DIR/tickets, then
polls WINOLS_BRIDGE_DIR/responses for the matching response. The Lua script running
persistently inside WinOLS is the only thing that actually calls WinOLS's API, and only for
the ~80 function names in tool_specs.REQUIRED_LUA_FUNCTIONS plus two internal
pseudo-operations (__bridge_shutdown__, __composite_http__) — see that file's allowlist.
Nothing else is reachable through this bridge, by design.

>>> THIS CODE WAS WRITTEN DIRECTLY FROM EVC'S OFFICIAL MANUAL AND HAS NOT BEEN TESTED <<<
>>> AGAINST A LIVE WINOLS INSTANCE. Read SETUP.md's staged rollout checklist before   <<<
>>> trusting any mutating tool — start with winols_ping and other read-only tools.    <<<

Setup: see ../SETUP.md. Architecture/safety model/full tool catalog: see README.md.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any, Optional

import mcp.server.stdio
import mcp.types as types
from mcp.server import Server
from mcp.server.models import InitializationOptions

from tool_specs import TOOLS, TOOLS_BY_NAME, ToolSpec, Param, SERVER_INSTRUCTIONS

# ---------------------------------------------------------------------------------------
# Configuration (env vars — MUST match the paths configured at the top of
# lua/winols_mcp_bridge.lua running inside WinOLS)
# ---------------------------------------------------------------------------------------

BRIDGE_DIR = Path(os.environ.get("WINOLS_BRIDGE_DIR", r"C:\WinOLS-MCP-Bridge"))
TICKETS_DIR = BRIDGE_DIR / "tickets"
RESPONSES_DIR = BRIDGE_DIR / "responses"
POLL_INTERVAL_S = float(os.environ.get("WINOLS_POLL_INTERVAL_S", "0.15"))
STALE_FILE_MAX_AGE_S = float(os.environ.get("WINOLS_STALE_FILE_MAX_AGE_S", "600"))

TICKETS_DIR.mkdir(parents=True, exist_ok=True)
RESPONSES_DIR.mkdir(parents=True, exist_ok=True)


class ToolCallError(Exception):
    """Raised for problems caught locally — a refused/malformed call, a bridge timeout, or
    an error the Lua bridge itself reported. Always surfaced to the MCP client as plain text,
    never as an uncaught exception that would kill the server process."""


# ---------------------------------------------------------------------------------------
# Value marshalling: MCP tool-call JSON args -> the ticket's positional Lua "args" list
# ---------------------------------------------------------------------------------------

def _to_hexint(value: Any, param_name: str) -> int:
    if isinstance(value, bool):
        raise ToolCallError(f"{param_name}: expected a number or hex string, got a boolean")
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        s = value.strip()
        try:
            if s.lower().startswith("0x"):
                return int(s, 16)
            return int(s, 10)
        except ValueError:
            try:
                return int(s, 16)  # allow a bare hex string with no 0x prefix
            except ValueError:
                raise ToolCallError(f"{param_name}: could not parse '{value}' as a number")
    raise ToolCallError(f"{param_name}: expected a number or hex string, got {type(value).__name__}")


def _marshal_const(value: Any) -> Any:
    """A const param accepts either a symbolic name (string, resolved via WinOLS's own Lua
    globals at call time) or a literal passthrough value (e.g. the numeric 0 'ignore'
    sentinel some params document as an alternative to a real const)."""
    if value is None:
        # A "const" param's spec default must never be None if anything can follow it in a
        # tool's positional order (a force-filled None would surface as a JSON null sitting
        # in the middle of the Lua call's argument list — a real bug caught once already in
        # this file's own test harness; see FindProjects2's search_column_1/2 default fix).
        # Every "const" param's default in tool_specs.py should be either a valid symbolic
        # name or a documented literal sentinel (commonly 0) instead — this is a defensive
        # backstop, not a code path that's expected to be reachable.
        raise ToolCallError(
            "internal error: a 'const' parameter resolved to None — this indicates a "
            "tool_specs.py default that should be a literal sentinel value instead of None"
        )
    if isinstance(value, str):
        return {"__const": value}
    return value


def _marshal_const_flags(values: Any) -> Optional[dict]:
    """OR-combined single-slot flags param (ExportFlags, BdmToGoFlags, ...)."""
    if not values:
        return None  # signals "omit this argument slot" to the generic trim logic
    return {"__constor": list(values)}


def _marshal_value(kind: str, value: Any, param_name: str) -> Any:
    if kind == "hexint":
        return _to_hexint(value, param_name)
    if kind == "const":
        return _marshal_const(value)
    if kind == "const_flags":
        result = _marshal_const_flags(value)
        return result if result is not None else 0  # mid-list gap: 0 is every flags param's own default
    # "number", "string", "boolean", "array", "raw" all pass straight through — JSON's own
    # type system already carries what the Lua bridge needs to pick the right overload.
    # "const_variadic" is NOT handled here — it expands to zero-or-many list entries and is
    # only ever the trailing param, so build_positional_args handles it inline.
    return value


def build_positional_args(spec: ToolSpec, call_args: dict) -> list:
    """
    Generic marshaller for every tool EXCEPT the handful with a genuinely arity-sensitive or
    slot-union Lua signature (those go through SPECIAL_BUILDERS below and never reach this).

    Rule: walk params in declared order, then trim a purely-TRAILING run of not-explicitly-
    provided optional params (mirroring Lua's own "omitted = use my own default" semantics)
    rather than ever sending a value the caller didn't actually choose. A not-provided param
    that has a later, explicitly-provided param after it is filled with its spec default,
    since Lua requires every earlier position once a later one is given.

    "confirm" params are always dropped here — they're a Python-side safety gate only and
    are never part of the actual WinOLS call. "const_variadic" params expand to 0..N separate
    positional entries instead of contributing exactly one.
    """
    entries = []  # (Param, value, was_explicitly_provided)
    for p in spec.params:
        if p.name == "confirm":
            continue
        if p.name in call_args:
            entries.append((p, call_args[p.name], True))
        else:
            if p.required:
                raise ToolCallError(f"missing required argument: {p.name}")
            entries.append((p, p.default, False))

    last_provided = -1
    for i, (_, _, provided) in enumerate(entries):
        if provided:
            last_provided = i
    trimmed = entries[: last_provided + 1]

    args: list = []
    for p, value, _provided in trimmed:
        if p.kind == "const_variadic":
            for name in (value or []):
                args.append(_marshal_const(name))
        else:
            args.append(_marshal_value(p.kind, value, p.name))
    return args


# --- dedicated builders for tools whose Lua signature is arity- or slot-sensitive --------

def _pick_version_ref(prefix: list, call_args: dict, tool_name: str) -> list:
    name = call_args.get("version_name")
    index = call_args.get("version_index")
    if (name is None) == (index is None):
        raise ToolCallError(
            f"{tool_name}: give exactly one of version_name or version_index, not both/neither"
        )
    return prefix + [name if name is not None else index]


def build_args_open_project_version(call_args: dict) -> list:
    if "filename" not in call_args:
        raise ToolCallError("missing required argument: filename")
    return _pick_version_ref([call_args["filename"]], call_args, "winols_open_project_version")


def build_args_delete_project_version(call_args: dict) -> list:
    if "filename" not in call_args:
        raise ToolCallError("missing required argument: filename")
    return _pick_version_ref([call_args["filename"]], call_args, "winols_delete_project_version")


def build_args_open_and_export(call_args: dict) -> list:
    for req in ("filename", "export_filename", "export_type"):
        if req not in call_args:
            raise ToolCallError(f"missing required argument: {req}")
    args = _pick_version_ref([call_args["filename"]], call_args, "winols_open_and_export")
    args += [
        call_args["export_filename"],
        _marshal_const(call_args["export_type"]),
        call_args.get("zipped_filename", ""),
    ]
    return args


def build_args_project_set_org(call_args: dict) -> list:
    start = call_args.get("address_start")
    end = call_args.get("address_end")
    if start is None and end is None:
        return []
    if start is not None and end is None:
        return [_to_hexint(start, "address_start")]
    if start is None and end is not None:
        raise ToolCallError("winols_project_set_org: address_end given without address_start")
    return [_to_hexint(start, "address_start"), _to_hexint(end, "address_end")]


def build_args_project_find_bytes(call_args: dict) -> list:
    for req in ("start_address", "org_version", "bytes_hex"):
        if req not in call_args:
            raise ToolCallError(f"missing required argument: {req}")
    start = _to_hexint(call_args["start_address"], "start_address")
    args = [start]
    end = call_args.get("end_address")
    if end is not None:
        end_i = _to_hexint(end, "end_address")
        if end_i in (0, 1):
            raise ToolCallError(
                "winols_project_find_bytes: end_address must not be 0 or 1 "
                "(ambiguous with org_version, per the manual)"
            )
        args.append(end_i)
    args += [
        call_args["org_version"],
        call_args["bytes_hex"],
        _marshal_const(call_args.get("datatype", "eByte")),
    ]
    return args


def build_args_find_similar_projects_sql(call_args: dict) -> list:
    for req in ("min_percent", "max_results"):
        if req not in call_args:
            raise ToolCallError(f"missing required argument: {req}")
    args = [call_args["min_percent"], call_args["max_results"]]
    for col in call_args.get("desired_columns") or []:
        args.append(_marshal_const(col))
    # Position among these trailing entries doesn't matter per the manual — appended last.
    if call_args.get("allow_property_matches"):
        args.append(_marshal_const("eFSPAllowPropertyMatches"))
    if call_args.get("triple_relevance"):
        args.append(_marshal_const("eFSPTrippleRelevance"))
    return args


def build_args_window_get_map_properties(call_args: dict) -> list:
    if "property_name" not in call_args:
        raise ToolCallError("missing required argument: property_name")
    map_id = call_args.get("map_id")
    map_start_address = call_args.get("map_start_address")
    n_skip = call_args.get("n_skip")
    if map_id is not None and map_start_address is not None:
        raise ToolCallError("winols_window_get_map_properties: give at most one of "
                             "map_start_address / map_id")
    args = [call_args["property_name"]]
    if map_id is not None:
        args.append(map_id)  # Syntax: (PropertyName, string MapId) — no n_skip in this form
        return args
    if map_start_address is not None:
        args.append(_to_hexint(map_start_address, "map_start_address"))
        if n_skip is not None:
            args.append(n_skip)
        return args
    return args  # Syntax: (PropertyName) — active map window


def build_args_window_set_map_properties(call_args: dict) -> list:
    for req in ("property_name", "value"):
        if req not in call_args:
            raise ToolCallError(f"missing required argument: {req}")
    args = [call_args["property_name"], call_args["value"]]
    map_id = call_args.get("map_id")
    map_start_address = call_args.get("map_start_address")
    last_new = call_args.get("last_new", False)
    n_skip = call_args.get("n_skip")
    given = [x for x in (map_id, map_start_address) if x is not None]
    if len(given) > 1 or (given and last_new):
        raise ToolCallError("winols_window_set_map_properties: give at most one of "
                             "last_new / map_start_address / map_id")
    if map_id is not None:
        args.append(map_id)
        return args
    if map_start_address is not None:
        args.append(_to_hexint(map_start_address, "map_start_address"))
        if n_skip is not None:
            args.append(n_skip)
        return args
    if last_new:
        args.append(True)
        return args
    return args  # Syntax: (PropertyName, Value) — active map window


SPECIAL_BUILDERS = {
    "winols_open_project_version": build_args_open_project_version,
    "winols_delete_project_version": build_args_delete_project_version,
    "winols_open_and_export": build_args_open_and_export,
    "winols_project_set_org": build_args_project_set_org,
    "winols_project_find_bytes": build_args_project_find_bytes,
    "winols_project_find_similar_projects_sql": build_args_find_similar_projects_sql,
    "winols_window_get_map_properties": build_args_window_get_map_properties,
    "winols_window_set_map_properties": build_args_window_set_map_properties,
}

# Tool names dispatched entirely outside the normal spec.lua_func path (see dispatch()).
CUSTOM_DISPATCH = {"winols_ping", "winols_bridge_shutdown", "winols_http_request"}


# ---------------------------------------------------------------------------------------
# Ticket I/O
# ---------------------------------------------------------------------------------------

def _atomic_write_json(path: Path, obj: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)  # atomic rename on the same volume, on Windows too


async def call_bridge(func_name: str, args: list, timeout_s: float) -> dict:
    """Writes a ticket, polls for the matching response, returns its parsed JSON body.
    Raises ToolCallError on timeout or if the bridge itself reported an error."""
    ticket_id = uuid.uuid4().hex
    ticket_path = TICKETS_DIR / f"req-{ticket_id}.ticket.json"
    response_path = RESPONSES_DIR / f"resp-{ticket_id}.json"

    _atomic_write_json(ticket_path, {"id": ticket_id, "func": func_name, "args": args})

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if response_path.exists():
            try:
                body = json.loads(response_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                await asyncio.sleep(POLL_INTERVAL_S)
                continue
            try:
                response_path.unlink()
            except OSError:
                pass
            if not body.get("ok", False):
                raise ToolCallError(f"WinOLS bridge error calling {func_name}: {body.get('error')}")
            return body
        await asyncio.sleep(POLL_INTERVAL_S)

    try:
        ticket_path.unlink(missing_ok=True)
    except OSError:
        pass
    raise ToolCallError(
        f"timed out after {timeout_s}s waiting for a response to {func_name}. Is the Lua "
        f"bridge script (lua/winols_mcp_bridge.lua) actually running inside WinOLS, and is "
        f"WINOLS_BRIDGE_DIR the same path on both sides? Try winols_ping to check."
    )


# ---------------------------------------------------------------------------------------
# MCP tool schema generation
# ---------------------------------------------------------------------------------------

def _param_json_schema(p: Param) -> dict:
    if p.kind == "hexint":
        schema: dict = {"description": p.description + " (integer, or a hex string like \"0x8000000\")"}
    elif p.kind == "number":
        schema = {"type": "number", "description": p.description}
    elif p.kind == "boolean":
        schema = {"type": "boolean", "description": p.description}
    elif p.kind == "string":
        schema = {"type": "string", "description": p.description}
    elif p.kind == "const":
        schema = {"description": p.description}
        if p.enum:
            schema["description"] += " Symbolic values: " + ", ".join(p.enum) + "."
    elif p.kind in ("const_flags", "const_variadic"):
        schema = {"type": "array", "items": {"type": "string"}, "description": p.description}
        if p.enum:
            schema["description"] += " Symbolic values: " + ", ".join(p.enum) + "."
    elif p.kind == "array":
        schema = {"type": "array", "description": p.description}
    else:  # "raw" — deliberately unconstrained; the underlying Lua overload is type-driven
        schema = {"description": p.description or "Type depends on the WinOLS overload used."}
    if not p.required and p.default is not None:
        schema["default"] = p.default
    return schema


def build_tool(spec: ToolSpec) -> types.Tool:
    properties: dict = {}
    required: list = []
    for p in spec.params:
        properties[p.name] = _param_json_schema(p)
        if p.required:
            required.append(p.name)
    if spec.requires_confirm and "confirm" not in properties:
        properties["confirm"] = {"type": "boolean",
                                  "description": "Must be true — this tool is high-risk/mutating."}
        required.append("confirm")
    properties["_timeout_s"] = {
        "type": "number",
        "description": f"Override the default timeout ({spec.default_timeout_s}s) for this call.",
    }

    lines = [spec.description]
    if spec.mutating:
        lines.append(f"[MUTATING · risk={spec.risk}]")
    if spec.deprecated_in_favor_of:
        lines.append(f"[DEPRECATED — prefer {spec.deprecated_in_favor_of}]")
    if spec.min_winols:
        lines.append(f"[requires WinOLS >= {spec.min_winols}]")
    if spec.returns:
        lines.append(f"Returns: {spec.returns}")
    if spec.notes:
        lines.append(spec.notes)
    if spec.see_also:
        lines.append("See also: " + ", ".join(spec.see_also) + ".")

    return types.Tool(
        name=spec.name,
        description="\n".join(lines),
        inputSchema={
            "type": "object",
            "properties": properties,
            "required": required,
        },
    )


# ---------------------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------------------

async def _do_ping(timeout_s: float) -> dict:
    start = time.monotonic()
    out: dict = {}
    for vid, key in [("eWinOLSMajor", "winols_major"), ("eWinOLSMinor", "winols_minor"),
                      ("ePluginMajor", "plugin_major"), ("ePluginMinor", "plugin_minor")]:
        body = await call_bridge("GetVersion", [{"__const": vid}], timeout_s)
        out[key] = body.get("result")
    out["round_trip_ms_total"] = round((time.monotonic() - start) * 1000, 1)
    return out


async def _do_http_request(arguments: dict, timeout_s: float) -> dict:
    if "url" not in arguments:
        raise ToolCallError("missing required argument: url")
    args = [
        arguments["url"],
        arguments.get("verb", "GET"),
        arguments.get("headers", []),
        arguments.get("params", []),
        arguments.get("files", []),
        arguments.get("save_response_to_file"),
    ]
    body = await call_bridge("__composite_http__", args, timeout_s)
    return body.get("result", body)


async def dispatch(name: str, spec: ToolSpec, arguments: dict, timeout_s: float) -> Any:
    if name == "winols_ping":
        return await _do_ping(timeout_s)
    if name == "winols_bridge_shutdown":
        body = await call_bridge("__bridge_shutdown__", [], timeout_s)
        return body.get("result", "shutdown signaled")
    if name == "winols_http_request":
        return await _do_http_request(arguments, timeout_s)

    builder = SPECIAL_BUILDERS.get(name)
    args = builder(arguments) if builder else build_positional_args(spec, arguments)
    body = await call_bridge(spec.lua_func, args, timeout_s)
    return body.get("result")


# ---------------------------------------------------------------------------------------
# MCP server wiring
# ---------------------------------------------------------------------------------------

server: Server = Server("winols-mcp-bridge")


@server.list_tools()
async def list_tools() -> list[types.Tool]:
    return [build_tool(s) for s in TOOLS]


@server.call_tool()
async def call_tool(name: str, arguments: dict | None) -> list[types.TextContent]:
    arguments = dict(arguments or {})
    spec = TOOLS_BY_NAME.get(name)
    if spec is None:
        return [types.TextContent(type="text", text=f"Unknown tool: {name}")]

    try:
        # --- safety gate: never even build/send a ticket for a refused high-risk call ---
        if spec.requires_confirm or spec.risk == "high":
            if not arguments.get("confirm"):
                return [types.TextContent(
                    type="text",
                    text=(f"REFUSED: {name} is risk={spec.risk} and requires confirm=true. "
                          f"Re-call with confirm=true once this is verified as the intended, "
                          f"reviewed action. No ticket was sent to WinOLS."),
                )]
        # winols_project_close's confirm is conditional on delete_file, not unconditional —
        # the generic gate above doesn't cover it (see tool_specs.py's note on this tool).
        if name == "winols_project_close" and arguments.get("delete_file") and not arguments.get("confirm"):
            return [types.TextContent(
                type="text",
                text=("REFUSED: winols_project_close with delete_file=true requires confirm=true "
                      "(this permanently deletes the .ols file from disk). No ticket was sent."),
            )]

        timeout_s = float(arguments.pop("_timeout_s", spec.default_timeout_s))
        result = await dispatch(name, spec, arguments, timeout_s)
        return [types.TextContent(type="text", text=json.dumps(result, indent=2, ensure_ascii=False))]

    except ToolCallError as e:
        return [types.TextContent(type="text", text=f"ERROR: {e}")]
    except Exception as e:  # never let one bad call kill the whole MCP session
        return [types.TextContent(type="text", text=f"UNEXPECTED ERROR in {name}: {e!r}")]


async def _stale_file_sweeper() -> None:
    """Best-effort cleanup of orphaned ticket/response files left behind by a crashed call
    or a bridge restart mid-flight — keeps WINOLS_BRIDGE_DIR from accumulating garbage over
    a long-running session."""
    while True:
        await asyncio.sleep(120)
        cutoff = time.time() - STALE_FILE_MAX_AGE_S
        for d in (TICKETS_DIR, RESPONSES_DIR):
            for f in d.glob("*.json"):
                try:
                    if f.stat().st_mtime < cutoff:
                        f.unlink()
                except OSError:
                    pass


async def main() -> None:
    sweeper = asyncio.create_task(_stale_file_sweeper())
    try:
        async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
            await server.run(
                read_stream,
                write_stream,
                InitializationOptions(
                    server_name="winols-mcp-bridge",
                    server_version="0.1.0",
                    capabilities=server.get_capabilities(
                        notification_options=None,
                        experimental_capabilities={},
                    ),
                    instructions=SERVER_INSTRUCTIONS,
                ),
            )
    finally:
        sweeper.cancel()


if __name__ == "__main__":
    # NOTE: the exact low-level Server bootstrap above (imports, get_capabilities signature,
    # and whether InitializationOptions accepts `instructions` at all) is written against the
    # `mcp` Python SDK's documented pattern at the time this was written, but that SDK's API
    # has changed across versions and this has not been run against a live install. If startup
    # fails with an import/attribute error (e.g. "unexpected keyword argument 'instructions'"),
    # check your installed `mcp` package version against
    # https://github.com/modelcontextprotocol/python-sdk and adjust this block — tool_specs.py
    # and everything above main() is independent of it. If `instructions` isn't supported by
    # your SDK version, drop that line; SERVER_INSTRUCTIONS is still available to paste into
    # the MCP client's own system-prompt/project-instructions if the client supports one.
    asyncio.run(main())
