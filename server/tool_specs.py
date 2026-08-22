"""
tool_specs.py — single source of truth for every MCP tool exposed by the WinOLS bridge.

Every entry here corresponds 1:1 (or, for the composite HTTP tool, many:1) to a function
documented in EVC's official "Manual External Control for WinOLS" (LuaManualEn.pdf, as of
04.05.2026). Signatures, defaults, and const-enum lists were transcribed directly from that
manual — see README.md for the citation and for the
explicit list of Lua functions deliberately EXCLUDED from this catalog (blocking UI dialogs,
bridge-internal primitives, and anything that would let a ticket execute arbitrary Lua).

This file is intentionally just data (no logic) so winols_mcp_server.py can build MCP Tool
objects and the outbound ticket JSON generically from it, and so the Lua-side allowlist in
lua/winols_mcp_bridge.lua can be cross-checked against exactly the same function-name list.

A number of tool descriptions below reference paths like "01-fundamentals/..." or
"03-reverse-address-workflow/...". These point into a private, unpublished ECU-calibration
knowledge base this project was extracted from — they won't resolve to a file in this repo.
They're kept because the surrounding sentence is self-explanatory without following them; treat
them as provenance/context notes, not broken links to fix.

DOCUMENTATION PHILOSOPHY — every ToolSpec below is written for an AI model reading it cold,
not a human skimming a reference table. That means every tool has, wherever it's genuinely
informative rather than filler:
  - `returns`   — what actually comes back, including error/sentinel values (e.g. WinOLS's
                  -1/-99999-style "this means failure, not zero" conventions), so a caller can
                  branch on the result correctly without guessing.
  - `notes`     — operational guidance a human calibrator would know but a model calling this
                  cold wouldn't: what to check before/after, common mistakes, and (where the
                  manual itself flags a behavior as uncertain/risky) that warning verbatim.
  - `see_also`  — the other tool names that typically precede or follow this one in a real
                  workflow, so a model can discover the right sequence without having to read
                  every tool description looking for connections.
See SERVER_INSTRUCTIONS at the bottom of this file for the global, catalog-wide primer (safety
model, standard pre-export checklist, category map) that individual tools deliberately don't
each repeat.

Param "kind" values, and how the server marshals each one into the ticket JSON sent to WinOLS:
  "number"       -> passed through as a JSON number
  "string"       -> passed through as a JSON string
  "boolean"      -> passed through as a JSON boolean
  "hexint"       -> caller may pass an int or a "0x..."/hex string; server normalizes to int
  "const"        -> caller passes the symbolic name (e.g. "eByte"); server wraps it as
                     {"__const": "eByte"} so the Lua bridge resolves it via _G["eByte"] at
                     call time (values aren't hardcoded here — the manual doesn't publish
                     them, and WinOLS's own global table is the only reliable source)
  "const_flags"  -> caller passes a list of symbolic names meant to be OR'd into ONE Lua
                     argument slot; server wraps as {"__constor": [...]}, and the Lua bridge
                     combines them with binaryor() before use, exactly like the manual's own
                     examples (e.g. binaryor(eBdmToGoProgramEprom, eBdmToGoProgramEEprom)).
                     Use for a documented bitmask-style parameter (ExportFlags, BdmToGoFlags,
                     the various *Flags params).
  "const_variadic" -> caller passes a list of symbolic names meant to be spread as N SEPARATE
                     trailing positional Lua arguments (e.g. FindProjects2's idDesiredColumn1,
                     idDesiredColumn2, ...) — NOT combined into one value. Only ever used for
                     a param that is genuinely the last one in its function's signature.
  "array"        -> generic JSON array passthrough (e.g. ignoreRanges)
  "raw"          -> passed through unmodified (used for the rare parameter whose shape
                     doesn't fit the above, e.g. version_name/version_index unions —
                     those are handled explicitly in server.py rather than generically)

risk / mutating / requires_confirm drive the safety gate in winols_mcp_server.py:
  - read-only tools (mutating=False) never require confirm.
  - mutating tools with risk in {"medium"} are allowed without confirm by default but are
    labeled clearly in their MCP description.
  - risk == "high" (or requires_confirm=True explicitly) tools are REFUSED locally by the
    Python server unless the call includes confirm=true — the ticket is never even written.
    This is a safety rail independent of whatever permission system the MCP client itself
    layers on top; see README.md#safety-model.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, List, Optional


@dataclass
class Param:
    name: str
    kind: str  # see module docstring
    required: bool = True
    default: Any = None
    description: str = ""
    enum: Optional[List[str]] = None  # documented symbolic values, for kind="const"/"const_flags"/"const_variadic"


@dataclass
class ToolSpec:
    name: str                 # MCP tool name (winols_<snake_case>)
    lua_func: str              # exact WinOLS Lua global function name the bridge will call
    category: str
    description: str
    params: List[Param] = field(default_factory=list)
    mutating: bool = False
    risk: str = "low"          # "low" | "medium" | "high"
    requires_confirm: bool = False
    default_timeout_s: float = 15.0
    returns: str = ""          # what comes back, including error/sentinel values — always filled
    notes: str = ""            # operational guidance: gotchas, sequencing, manual warnings quoted verbatim
    see_also: List[str] = field(default_factory=list)  # related tool names, rendered into the MCP description
    deprecated_in_favor_of: Optional[str] = None
    min_winols: Optional[str] = None  # minimum WinOLS version the manual states for this function


# ---------------------------------------------------------------------------------------
# Shared enum lists (transcribed verbatim from the manual so every tool referencing them
# stays consistent; see the manual page each block cites)
# ---------------------------------------------------------------------------------------

DATATYPE_ENUM = [
    "eByte", "eLoHi", "eHiLo", "eLoHiLoHi", "eHiLoHiLo",
    "eFloatLoHi", "eFloatHiLo", "eDoubleLoHi", "eDoubleHiLo",
    "eBitLoHi", "eBitHiLo",
]  # manual pp.27-29 (projectGetAt / projectSetAt / projectFindBytes / projectReplaceBytes)

SET_MODE_ENUM = ["eSetAbsolute", "eSetRelative", "eSetPercent"]  # manual p.28

ELEMENT_ENUM = [
    "eElementNone", "eElementHeader", "eElementProcessor",
    "eElementEprom", "eElementEprom2", "eElementEEprom", "eElementConfiguration",
]  # manual p.26

PROJECT_STATUS_ENUM = ["ePrjDeveloping", "ePrjFinished", "ePrjMaster"]  # manual p.15

# The full projectGetProperty / projectSetProperty id list, manual pp.19-20.
# projectSetProperty additionally forbids: ePrjPropEcuSoftwaresize, ePrjPropEcuChecksum,
# ePrjFileCreatedOn, ePrjFileModifiedOn (read-only-for-write) — noted in that tool's description.
PROJECT_PROPERTY_ENUM = [
    "ePrjPropVehicleType", "ePrjPropVehicleProducer", "ePrjPropVehicleChassis", "ePrjVehicleBuild",
    "ePrjPropVehicleModel", "ePrjVehicleCharacteristic", "ePrjPropVehicleModelyear", "ePrjPropVehicleVIN",
    "ePrjPropEcuProducer", "ePrjPropEcuBuild", "ePrjPropEcuProdNr", "ePrjPropEcuStgNr",
    "ePrjPropEcuSoftwareversion", "ePrjPropEcuSoftwareversionVersion", "ePrjPropEcuChecksum",
    "ePrjPropEcuSoftwaresize", "ePrjPropEcuUse",
    "ePrjPropEngineName", "ePrjPropEngineType", "ePrjPropEngineOutputPS", "ePrjPropEngineOutputKW",
    "ePrjPropEngineTransmission", "ePrjPropEngineEmissionStd", "ePrjPropEngineTorque",
    "ePrjPropEngineDisplacement",
    "ePrjPropCommunicationsReadhardware", "ePrjPropProjectType", "ePrjProjectStatus",
    "ePrjFileCreatedBy", "ePrjFileModifiedBy", "ePrjFileCreatedOn", "ePrjFileModifiedOn", "ePrjComment",
    "ePrjPropNoreadTag", "ePrjPropSpiTag", "ePrjPropBdmTag", "ePrjPropUserTag", "ePrjPropUserTagText",
    "ePrjPropResellerCredits", "ePrjPropResellerProjectType", "ePrjPropResellerProjectDetails",
    "ePrjUserdef1", "ePrjUserdef2", "ePrjUserdef3", "ePrjUserdef4", "ePrjUserdef5",
    "ePrjImportFilename", "ePrjImportPath", "ePrjFilename",  # read-only
    # WinOLS >= 5.62.01, for Original (iOrgVer=1) only:
    "ePrjPropChecksum8Bit", "ePrjPropChecksum8BitCpu", "ePrjPropChecksum8BitEpr",
    "ePrjPropChecksumMD5", "ePrjPropChecksumMD5Cpu", "ePrjPropChecksumMD5Epr",
    "ePrjPropChecksumSHA1", "ePrjPropChecksumSHA256",
]

EXPORT_FILETYPE_ENUM = [
    "eFiletypeBinary", "eFiletypeWinOLS", "eFiletypeWinOLSAll", "eFiletypeIntelHex",
    "eFiletypeMotorolaHex", "eFiletypeBdmToGo", "eFiletypeWinOLSX", "eFiletypeWinOLSAllX",
    "eFiletypeCMDSlave", "eFiletypeVBF", "eFiletypeODX", "eFiletypeCFF", "eFiletypeCRE",
    "eFiletypeBFlashSlave", "eFiletypeSMRF", "eFiletypeAutotunerSlave",
    "eFiletypeAutoflasherSlave", "eFiletypeMagicmotorsportSlave",
]  # manual p.21 — several require the matching plugin to be licensed

IMPORT_FILETYPE_ENUM = [
    "eFiletypeAuto", "eFiletypeBinary", "eFiletypeWinOLS", "eFiletypeIntelHex", "eFiletypeMotorolaHex",
    "eFiletypeEDX", "eFiletypeBdmToGo", "eFiletypeWinOLSX", "eFiletypeVBF", "eFiletypeFLS",
    "eFiletypeODX", "eFiletypeCFF", "eFiletypeCRE", "eFiletypeBFlashSlave", "eFiletypeSMRF",
    "eFiletypeAutotunerSlave", "eFiletypeAutoflasherSlave", "eFiletypeMagicmotorsportSlave", "eFiletypeIni",
]  # manual p.22

EXPORT_FLAGS_ENUM = ["eExportRemoveChecksums", "eExportActiveElementOnly"]  # manual p.21
BDMTOGO_FLAGS_ENUM = [
    "eBdmToGoProgramEprom", "eBdmToGoProgramEprom2", "eBdmToGoProgramEEprom",
    "eBdmToGoProgramProcessor", "eBdmToGoNoReimport",
]  # manual p.21
IMPORT_OPTIONS_ENUM = ["eOptionCmdCutFF", "eOptionCmdIgnore", "eOptionWinOLSSkriptTestOnly"]  # manual p.22

IMPORT_FROM_OLS_FLAGS_ENUM = [
    "eImportSkipEEprom", "eImportOnlyDataArea", "eImportSkipMaps",
    "eImportMapsRelative", "eImportMapsPercent", "eImportSkipInsideMaps", "eImportSkipOutsideMaps",
    "eImportOnlyChanged", "eImportUseElementInformation", "eImportDontUseElementInformation",
]  # manual pp.30-31 — first 3 (Relative/Percent + the "SkipInside/Outside") groups are mutually exclusive per doc

IMPORT_CHANGES_FLAGS_ENUM = [
    "eICImportMapStructure", "eICImportMapContents", "eICImportDataAreas", "eICOnlyChangedMaps",
    "eICCompareById", "eICCompareByName", "eICAllowReturn4", "eICRemoveDuplicates",
]  # manual p.34
IMPORT_CHANGES_TRANSFERMODE_ENUM = [
    "eICTMAbsolute", "eICTMRelative", "eICTMPercent", "eICTMAllFromOrg", "eICTMAllFromVer",
]  # manual p.34

CLONE_VEHICLE_FLAGS_ENUM = [
    "eClonePropCompareSoftware", "eClonePropCompareSoftwareVersion", "eClonePropCompareEngineDescription",
    "eClonePropCompareECUProd", "eClonePropVehicle", "eClonePropUserdef", "eClonePropECU",
    "eClonePropEngine", "eClonePropAcceptDissent", "eClonePropSimpleMajority", "eClonePropAllowOverwrite",
]  # manual pp.35-36

RIGHT_ID_ENUM = [
    "ePRExportBinary", "ePRExportOLS", "ePRExportBdm", "ePRExportKp", "ePRExportClipboard", "ePRExportOther",
    "ePRWriteEprom", "ePRWriteBdm", "ePROtherTransMapContent", "ePROtherTransMapProp",
    "ePRAccessHexdump", "ePRAccessMaps", "ePRAccessMapList",
]  # manual p.32

CHECKSUM_NAME_INFO_ENUM = ["eChecksumName", "eChecksumNumber", "eChecksumVersion"]  # manual p.24
CHECKSUM_OPTION_TYPE_ENUM = ["eCOTNone", "eCOTCheckbox", "eCOTText", "eCOTCheckboxSearchAgain"]  # manual p.25

VERSION_PROPERTY_ENUM = [
    "eVerPropName", "eVerPropComment", "eVerPropCreatedOn", "eVerPropChangedOn", "eVerPropChecksum",
    "eVerPropCVN", "eVerPropOutput", "eVerPropTorque", "eVerPropState", "eVerPropCredits",
]  # manual p.37
VERSION_STATE_ENUM = [
    "eVerStatNone", "eVerStatExperiment", "eVerStatToDo", "eVerStatDev", "eVerStatTestable",
    "eVerStatErrors", "eVerStatFinished", "eVerStatMaster",
    "eVerAutoExport", "eVerAutoImport", "eVerAutoUpdate", "eVerAutoUpdateAndExport",
]  # manual p.37, possible return values of eVerPropState specifically

WINOLS_VERSIONID_ENUM = ["eWinOLSMajor", "eWinOLSMinor", "ePluginMajor", "ePluginMinor"]  # manual p.14


def _p(*args, **kwargs) -> Param:
    return Param(*args, **kwargs)


TOOLS: List[ToolSpec] = [

    # =====================================================================================
    # META — not in the Lua manual; small conveniences built on top of the bridge itself.
    # =====================================================================================
    ToolSpec(
        name="winols_ping",
        lua_func="GetVersion",
        category="meta",
        description=(
            "Round-trip health check: confirms the Lua bridge script is running inside WinOLS "
            "and responsive, and returns WinOLS + External Control plugin version numbers. "
            "Call this first before trusting any other tool in a new session."
        ),
        params=[],
        returns="{winols_major, winols_minor, plugin_major, plugin_minor, round_trip_ms_total} "
                "— all four version numbers as integers, plus the total round-trip time in "
                "milliseconds across the 4 underlying calls this makes.",
        notes="Doesn't touch project state — safe to call at any time, including while other "
              "tools are mid-flight, purely to check the bridge is still alive. If this times "
              "out, nothing else in the catalog will work either; see SETUP.md's "
              "troubleshooting section before trying anything else.",
        default_timeout_s=8.0,
    ),
    ToolSpec(
        name="winols_bridge_shutdown",
        lua_func="__bridge_shutdown__",  # handled specially, not a real WinOLS Lua function
        category="meta",
        description=(
            "Signals the persistent Lua bridge loop inside WinOLS to stop cleanly after "
            "finishing any ticket already in flight. Does NOT close WinOLS itself or any "
            "open project — use winols_save_all / winols_close_all / winols_quit for that. "
            "Use this instead of killing the WinOLS process when you want to stop the bridge."
        ),
        params=[_p("confirm", "boolean", required=True,
                    description="Must be true. Stops the bridge; no further tool calls will work "
                                 "until the Lua script is restarted inside WinOLS.")],
        mutating=True, risk="medium", requires_confirm=True,
        returns="a short confirmation string (this is the LAST successful response — every "
                "subsequent tool call will time out until the Lua script is restarted).",
        notes="Save and close whatever you're working on FIRST — this stops the bridge, it "
              "doesn't save anything for you.",
        see_also=["winols_save_all", "winols_close_all"],
    ),

    # =====================================================================================
    # GLOBAL FUNCTIONS (manual section 2.2) — session, project-list, filesystem, diagnostics
    # =====================================================================================
    ToolSpec(
        name="winols_log", lua_func="Log", category="diagnostics",
        description="Writes a string into the WinOLS logfile (and the service console, if used). "
                    "Use this to leave an audit trail of what an agent-driven session did.",
        params=[_p("text", "string", description="Text to log.")],
        mutating=True, risk="low",
        returns="none (fire-and-forget).",
        notes="Cheap and side-effect-free beyond the logfile — use it liberally to narrate a "
              "long automated sequence (what was read, what's about to be written, why) so a "
              "human reviewing the WinOLS logfile afterward can reconstruct what an agent did "
              "without re-deriving it from the version tree alone.",
    ),
    ToolSpec(
        name="winols_get_last_error", lua_func="GetLastError", category="diagnostics",
        description="Returns the last Windows error code (or, if as_string=true, a decoded name "
                    "like '0x2=ERROR_FILE_NOT_FOUND'). Note: WinOLS's own automatic correction "
                    "strategies mean a prior tool failure doesn't always leave a matching error here.",
        params=[_p("as_string", "boolean", required=False, default=False,
                    description="Return a decoded error name instead of a raw number.")],
        returns="Windows error code (number), or a decoded name string like "
                "'0x2=ERROR_FILE_NOT_FOUND' if as_string=true.",
        notes="Call this immediately after an unexpected failure to get more context, but treat "
              "it as a hint, not ground truth — it doesn't reliably explain every WinOLS-level "
              "failure (a checksum mismatch or a business-logic refusal from projectSetRight, "
              "for instance, may not leave a matching Windows error here at all).",
    ),
    ToolSpec(
        name="winols_quit", lua_func="Quit", category="session",
        description="Terminates WinOLS entirely. All unsaved changes are LOST unless winols_save_all "
                    "was called first. All currently open projects will be restored on next WinOLS "
                    "start unless winols_close_all was called first — call both before this in an "
                    "automated shutdown.",
        params=[_p("confirm", "boolean", required=True, description="Must be true.")],
        mutating=True, risk="high", requires_confirm=True,
        returns="none — the WinOLS process exits, and with it the bridge itself (this is a "
                "harder stop than winols_bridge_shutdown; nothing survives to respond).",
        notes="This is the single most disruptive tool in the catalog for anyone else using the "
              "same WinOLS instance — confirm nothing else needs this session before calling it. "
              "Prefer winols_bridge_shutdown if you only want to stop agent access, not the "
              "whole application.",
        see_also=["winols_save_all", "winols_close_all", "winols_bridge_shutdown"],
    ),
    ToolSpec(
        name="winols_save_all", lua_func="SaveAll", category="session",
        description="Saves all changes in every open WinOLS project. If an original file has "
                    "unsaved hexdump changes, a new version named 'CreatedByLua' is created; if a "
                    "version already has unsaved changes, that same version is overwritten.",
        params=[], mutating=True, risk="medium",
        returns="none.",
        notes="Saves EVERY open project, not just the active one — if a human has other projects "
              "open in the same WinOLS instance with unsaved work-in-progress, this will save "
              "(and, for a dirty original, version) their changes too, which may not be what "
              "they wanted yet. Prefer winols_project_save (scoped to the active project only, "
              "with an explicit version name) in an agent-driven session unless you specifically "
              "want to flush everything.",
        see_also=["winols_project_save", "winols_close_all"],
    ),
    ToolSpec(
        name="winols_close_all", lua_func="CloseAll", category="session",
        description="Closes every open WinOLS project. Unsaved changes are LOST — call "
                    "winols_save_all first if they should be kept.",
        params=[_p("confirm", "boolean", required=True, description="Must be true.")],
        mutating=True, risk="high", requires_confirm=True,
        returns="none.",
        notes="Affects every open project in the WinOLS instance, not just ones this bridge "
              "session opened — if a human has other work open, it's lost too unless already "
              "saved.",
        see_also=["winols_save_all", "winols_project_close"],
    ),
    ToolSpec(
        name="winols_set_client", lua_func="SetClient", category="session",
        description="Changes the current client (customer folder context). Affects subsequent "
                    "winols_new_project / winols_find_projects* calls, not already-open projects. "
                    "If you pass a reseller name instead of a regular client, you MUST set the "
                    "client back to a regular local client before the next project is created.",
        params=[_p("client_name", "string", description="Client (or reseller) name.")],
        mutating=True, risk="low",
        returns="true on success.",
        notes="If you switch to a reseller name to browse its project list (e.g. via "
              "winols_project_find_similar_projects_sql), switch back to a regular client with "
              "another call to this tool before creating any new project — the manual is "
              "explicit that failing to do so is a real footgun.",
        see_also=["winols_get_client", "winols_new_project"],
    ),
    ToolSpec(
        name="winols_get_client", lua_func="GetClient", category="session",
        description="Returns the currently active client name (or its folder path if return_path=true).",
        params=[_p("return_path", "boolean", required=False, default=False,
                    description="Return the client's folder path (no trailing backslash) instead of its name.")],
        returns="client name (string), or its folder path (string, no trailing backslash) if "
                "return_path=true.",
        see_also=["winols_set_client"],
    ),
    ToolSpec(
        name="winols_new_project", lua_func="NewProject", category="session",
        description="Creates a new, empty WinOLS project and makes it the active project/window — "
                    "every subsequent project-context tool call will target it until you open or "
                    "activate something else.",
        params=[], mutating=True, risk="medium",
        returns="none — the new empty project becomes the active context for later calls.",
        notes="The project is empty until you import something into it — this alone doesn't give "
              "you calibration data to work with.",
        see_also=["winols_project_import", "winols_window_get_active"],
    ),
    ToolSpec(
        name="winols_get_version", lua_func="GetVersion", category="diagnostics",
        description="Returns a WinOLS or External Control plugin version number component. "
                    "Use to gate behavior that needs a minimum version.",
        params=[_p("version_id", "const", enum=WINOLS_VERSIONID_ENUM,
                    description="Which version component to read.")],
        returns="version number component (integer) — e.g. the major or minor version of "
                "WinOLS itself, or of the External Control plugin.",
        notes="Several tools in this catalog declare a min_winols requirement (check each "
              "tool's description) — read the relevant component here and compare before "
              "relying on one of those tools if you're unsure the install is new enough. For a "
              "quick all-four-at-once check, use winols_ping instead.",
        see_also=["winols_ping"],
    ),
    ToolSpec(
        name="winols_find_projects", lua_func="FindProjects", category="project-search",
        description="Searches the current client's project database by vehicle/ECU fields. Pass "
                    "an empty string or 0 for any criterion you want ignored.",
        params=[
            _p("producer", "string", required=False, default=""),
            _p("chassis", "string", required=False, default=""),
            _p("model", "string", required=False, default=""),
            _p("md5_cpu", "string", required=False, default=""),
            _p("md5_eprom", "string", required=False, default=""),
            _p("project_status", "const", required=False, default=0, enum=PROJECT_STATUS_ENUM,
               description="Omit to ignore this criterion (sent as the literal 0 'any' sentinel, "
                            "not a const, per the manual's recommendation to prefer 0 over '' here)."),
            _p("software_version", "string", required=False, default=""),
        ],
        returns="array of matching project filenames (strings). Empty array if nothing matches.",
        notes="Prefer winols_find_projects2 for anything beyond a simple field match — it adds a "
              "general full-text search and lets you choose exactly which columns come back, "
              "instead of just filenames.",
        see_also=["winols_find_projects2", "winols_open_project_version"],
    ),
    ToolSpec(
        name="winols_find_projects2", lua_func="FindProjects2", category="project-search",
        description="Richer project search: a general full-column search string plus up to two "
                    "specific column=value conditions, returning any number of desired columns "
                    "per match. Prefer this over winols_find_projects for anything beyond a "
                    "simple vehicle/ECU field match.",
        params=[
            _p("max_results", "number"),
            _p("general_search", "string", required=False, default="",
               description="Searches all columns; supports the same tricks as WinOLS's own search "
                            "box (e.g. leading '-' to exclude a term)."),
            _p("search_column_1", "const", required=False, default=0, enum=PROJECT_PROPERTY_ENUM,
               description="0 (the default) skips this search condition."),
            _p("search_column_1_value", "string", required=False, default=""),
            _p("search_column_2", "const", required=False, default=0, enum=PROJECT_PROPERTY_ENUM,
               description="0 (the default) skips this search condition."),
            _p("search_column_2_value", "string", required=False, default=""),
            _p("desired_columns", "const_variadic", required=False, default=[], enum=PROJECT_PROPERTY_ENUM,
               description="Which columns to return per match, e.g. ['ePrjFilename', 'ePrjPropVehicleProducer']."),
        ],
        returns="flat array: len(desired_columns) values per match, in the same order as "
                "desired_columns, concatenated match after match. If desired_columns has 2 "
                "entries and there are 3 matches, expect a 6-element array — reshape it "
                "yourself into groups of len(desired_columns).",
        notes="Always include 'ePrjFilename' in desired_columns if you intend to open one of the "
              "matches afterward — nothing else in the result uniquely identifies which file to "
              "pass to winols_open_project_version.",
        see_also=["winols_open_project_version", "winols_project_find_similar_projects_sql"],
    ),
    ToolSpec(
        name="winols_duplicate_project", lua_func="DuplicateProject", category="project-lifecycle",
        description="Creates a binary copy of the given .ols file under a new auto-generated name "
                    "in the current client folder. Does not touch the source file.",
        params=[_p("filename", "string", description="Existing .ols filename to duplicate.")],
        mutating=True, risk="low",
        returns="new file's path+filename (string).",
        notes="Does not open the new file — this is a filesystem-level copy. Follow with "
              "winols_open_project_version if you need to work on it right away. Good for "
              "creating a disposable throwaway copy before trying a risky edit for the first "
              "time (see SETUP.md's staged rollout checklist).",
        see_also=["winols_open_project_version"],
    ),
    ToolSpec(
        name="winols_get_project_versions", lua_func="GetProjectVersions", category="project-lifecycle",
        description="Lists every version's name and description for a given .ols file (without "
                    "opening it), or — if version_properties is given — those properties instead.",
        params=[
            _p("filename", "string"),
            _p("version_properties", "const_variadic", required=False, default=[], enum=VERSION_PROPERTY_ENUM,
               description="If given, return these properties per version instead of name+description."),
        ],
        returns="flat array: alternating (name, description) pairs by default — index 1 is "
                "version 1's name, index 2 its description, index 3 version 2's name, etc. If "
                "version_properties is given, one entry per requested property per version "
                "instead (same flattening pattern as winols_find_projects2).",
        notes="Cheaper than opening the file just to see what versions exist — use this first "
              "when deciding which version_name/version_index to pass to "
              "winols_open_project_version.",
        see_also=["winols_open_project_version"],
    ),
    ToolSpec(
        name="winols_open_project_version", lua_func="OpenProjectVersion", category="project-lifecycle",
        description="Opens the given project in the desired version and makes it active. The "
                    "project must later be closed with winols_project_close or winols_close_all.",
        params=[
            _p("filename", "string"),
            _p("version_name", "string", required=False, default=None,
               description="Version name (if not unique, the smallest-index match is used). "
                            "Give this OR version_index, not both."),
            _p("version_index", "number", required=False, default=None,
               description="0 = original, 1 = first version, etc. Give this OR version_name."),
        ],
        mutating=True, risk="medium",
        returns="true on success (false if the file/version couldn't be opened).",
        notes="Exactly one of version_name / version_index must be given. Not sure what versions "
              "exist? Call winols_get_project_versions first. Once opened, the project stays "
              "open and active until you call winols_project_close or winols_close_all — don't "
              "forget to close it when done, especially in a loop over many files.",
        see_also=["winols_get_project_versions", "winols_project_close", "winols_open_and_export"],
    ),
    ToolSpec(
        name="winols_delete_project_version", lua_func="DeleteProjectVersion", category="project-lifecycle",
        description="Permanently deletes a version from a project file (the project does not need "
                    "to be open). A version currently open cannot be deleted. Deleting shifts every "
                    "later version's index down by one — if deleting several by index, go highest "
                    "index first.",
        params=[
            _p("filename", "string"),
            _p("version_name", "string", required=False, default=None),
            _p("version_index", "number", required=False, default=None),
            _p("confirm", "boolean", required=True, description="Must be true."),
        ],
        mutating=True, risk="high", requires_confirm=True,
        returns="true on success (false if the version is currently open, or doesn't exist).",
        notes="Exactly one of version_name / version_index must be given. Irreversible — there "
              "is no winols_project_set_org equivalent for a deleted version. If deleting "
              "multiple versions by index in one sequence of calls, delete from the HIGHEST "
              "index down, since each deletion shifts every later index down by one.",
        see_also=["winols_get_project_versions"],
    ),
    ToolSpec(
        name="winols_open_and_export", lua_func="OpenAndExport", category="project-lifecycle",
        description="Convenience combo of open-version + export + close in one call. Parameters "
                    "match winols_open_project_version + winols_project_export.",
        params=[
            _p("filename", "string"),
            _p("version_name", "string", required=False, default=None),
            _p("version_index", "number", required=False, default=None),
            _p("export_filename", "string"),
            _p("export_type", "const", enum=EXPORT_FILETYPE_ENUM),
            _p("zipped_filename", "string", required=False, default=""),
        ],
        mutating=True, risk="medium",
        returns="true on success.",
        notes="Exactly one of version_name / version_index must be given. Equivalent to "
              "winols_open_project_version + winols_project_export + winols_project_close in "
              "one atomic round-trip — prefer this over the three separate calls when you "
              "already know the export is correct and don't need to inspect or edit the "
              "project in between. If you DO want to run the checksum/compare checklist first, "
              "use the three separate tools instead so you can inspect between steps.",
        see_also=["winols_open_project_version", "winols_project_export"],
    ),
    ToolSpec(
        name="winols_reactivate_checksums", lua_func="ReactivateChecksums", category="checksums",
        description="Re-enables checksum plugins that WinOLS auto-disabled after one threw an "
                    "exception during search/calculation. Call this after any project where a "
                    "checksum error occurred, before relying on checksum tools again.",
        params=[], mutating=True, risk="low",
        returns="none.",
        notes="Call this if winols_project_search_checksums or winols_project_apply_checksums "
              "starts behaving as though no checksum plugin is installed after previously "
              "working — that's the symptom of an auto-disabled plugin, and this is the fix.",
        see_also=["winols_project_search_checksums", "winols_project_apply_checksums"],
    ),
    ToolSpec(
        name="winols_start_url", lua_func="StartUrl", category="misc",
        description="Opens a browser window on the WinOLS machine at the given URL. Rarely useful "
                    "for an agent-driven workflow; included for completeness.",
        params=[_p("url", "string")],
        mutating=True, risk="low",
        returns="none.",
        notes="This opens a real, visible browser window on whatever machine WinOLS is running "
              "on — there's no way to read the resulting page's content back through this call. "
              "For fetching data programmatically, use winols_http_request instead.",
        see_also=["winols_http_request"],
    ),
    ToolSpec(
        name="winols_read_directory", lua_func="ReadDirectory", category="filesystem",
        description="Lists files or folders on the WinOLS machine matching a path+wildcard "
                    "pattern (e.g. 'C:\\\\damos\\\\*.dam'). Read-only, no project needs to be open.",
        params=[_p("pattern", "string")],
        returns="array of matching file/folder names (strings, names only — not full paths).",
        notes="Useful for locating DAMOS/.dam, A2L, .kp map pack, or .winolsskript files on disk "
              "before passing one to winols_project_import — confirm a file actually exists at "
              "the expected path rather than guessing.",
        see_also=["winols_project_import"],
    ),
    ToolSpec(
        name="winols_create_directory", lua_func="CreateDirectory", category="filesystem",
        description="Creates a directory (and returns whether it was newly created vs. already existed).",
        params=[_p("path", "string")],
        mutating=True, risk="low",
        returns="0 = error, 1 = created, 2 = already existed.",
        notes="Idempotent — calling it on a directory that already exists returns 2, not an "
              "error, so it's safe to call unconditionally before writing an output file there.",
    ),

    # =====================================================================================
    # CONTEXT: PROJECT (manual section 2.4) — the bulk of real calibration work
    # =====================================================================================
    ToolSpec(
        name="winols_project_get_property", lua_func="projectGetProperty", category="project-properties",
        description="Reads one project property (vehicle/ECU/engine metadata, file info, checksums "
                    "of the stored data, user-defined fields, ...). Current values only — does not "
                    "scan the hexdump.",
        params=[
            _p("property_id", "const", enum=PROJECT_PROPERTY_ENUM),
            _p("original_version", "boolean", required=False, default=False,
               description="If true, read from the Original rather than the active version "
                            "(required for the WinOLS>=5.62.01 checksum-of-data properties)."),
        ],
        returns="string for most properties (numeric-looking properties still come back as a "
                "string — convert if you need to compare numerically, as the manual's own "
                "example does for ePrjProjectStatus).",
        notes="Requires an active project. Call once per property you need — there's no bulk "
              "'get all properties' variant in this catalog beyond winols_project_export_maps "
              "(which covers maps, not project metadata).",
        see_also=["winols_project_set_property", "winols_project_search_vehicle_data"],
    ),
    ToolSpec(
        name="winols_project_set_property", lua_func="projectSetProperty", category="project-properties",
        description="Writes one project property to a new value. Not supported for: "
                    "ePrjPropEcuSoftwaresize, ePrjPropEcuChecksum, ePrjFileCreatedOn, ePrjFileModifiedOn.",
        params=[
            _p("property_id", "const", enum=PROJECT_PROPERTY_ENUM),
            _p("new_value", "string"),
        ],
        mutating=True, risk="medium",
        returns="true on success (false for one of the unsupported-for-write properties listed "
                "above, or if no project is active).",
        notes="Read the current value with winols_project_get_property first if you want to log "
              "what changed, or if you're not sure the property is meant to hold what you're "
              "about to write.",
        see_also=["winols_project_get_property"],
    ),
    ToolSpec(
        name="winols_project_close", lua_func="projectClose", category="project-lifecycle",
        description="Closes the active WinOLS project and every window belonging to it. Unsaved "
                    "changes are lost. If delete_file=true, the project file is ALSO deleted from disk.",
        params=[
            _p("delete_file", "boolean", required=False, default=False,
               description="DANGER: also deletes the .ols file from disk."),
            _p("confirm", "boolean", required=False, default=False,
               description="Required (must be true) only when delete_file=true."),
        ],
        mutating=True, risk="medium",
        returns="true on success.",
        notes="Server enforces confirm=true whenever delete_file=true, independent of the risk "
              "tier above (that gate covers the whole tool; this is a narrower, tool-specific "
              "one). Call winols_project_save first if unsaved changes should survive.",
        see_also=["winols_project_save", "winols_close_all"],
    ),
    ToolSpec(
        name="winols_project_save", lua_func="projectSave", category="project-lifecycle",
        description="Saves the active project. If create_new_version=true, forces a new version "
                    "(recommended for agent-driven edits, so nothing overwrites a version a human "
                    "was working on) named version_name with version_description.",
        params=[
            _p("create_new_version", "boolean", required=False, default=True,
               description="Recommended: keep true so agent edits always land in their own version."),
            _p("version_name", "string", required=False, default="CreatedByLua"),
            _p("version_description", "string", required=False, default=""),
        ],
        mutating=True, risk="medium",
        returns="true if there were changes to save (false if nothing was dirty — not an error).",
        notes="Give version_name/version_description something meaningful (e.g. what edit this "
              "represents) rather than leaving the 'CreatedByLua' default — it's the label a "
              "human will see later in the version tree when trying to understand what an "
              "agent-driven session actually did.",
        see_also=["winols_project_close", "winols_project_export"],
    ),
    ToolSpec(
        name="winols_project_export", lua_func="projectExport", category="import-export",
        description="Exports the active project's active version as a file. type controls the "
                    "output format, including several flashing-tool-native 'slave' formats (VBF, "
                    "ODX, CFF, CRE, Autotuner/CMD/BFlash/Magicmotorsport-slave) that require the "
                    "matching plugin to be licensed. Binary/IntelHex/MotorolaHex always export the "
                    "currently selected element only.",
        params=[
            _p("filename", "string",
               description="May contain %ENV_VAR% placeholders and [ImportFilename|default]/"
                            "[ImportPath|default] tokens (see manual p.22)."),
            _p("type", "const", enum=EXPORT_FILETYPE_ENUM),
            _p("zipped_filename", "string", required=False, default="",
               description="If given, move the export into this zip archive; prefix with '+' to "
                            "add to an existing zip instead of overwriting."),
            _p("bdmtogo_flags", "const_flags", required=False, default=[], enum=BDMTOGO_FLAGS_ENUM,
               description="Only relevant when type=eFiletypeBdmToGo."),
            _p("olsx_customer_number", "number", required=False, default=0),
            _p("olsx_password", "string", required=False, default=""),
            _p("export_flags", "const_flags", required=False, default=[], enum=EXPORT_FLAGS_ENUM),
        ],
        mutating=True, risk="medium",
        returns="true on success (false if the file couldn't be written, or the chosen type "
                "needs a plugin that isn't licensed on this install).",
        notes="Always run winols_project_stat_checksums and winols_project_count_different_bytes "
              "before export and review the result — this mirrors the pre-export checklist in "
              "01-fundamentals/05-checksum-security-signing.md. This is the last step of a "
              "calibration workflow, not a step to chain automatically after a risky tool like "
              "winols_project_import_changes without a human or a validated automated check "
              "reviewing the diff first.",
        see_also=["winols_project_stat_checksums", "winols_project_count_different_bytes",
                  "winols_project_apply_checksums"],
    ),
    ToolSpec(
        name="winols_project_export_maps", lua_func="projectExportMaps", category="import-export",
        description="Exports the current project's maps as a .csv or .json file (format chosen by "
                    "the filename's extension).",
        params=[_p("filename", "string", description="Must end in .csv or .json.")],
        mutating=True, risk="low",
        returns="true on success.",
        notes="For reading map definitions back out programmatically (auditing, diffing against "
              "another project's map list, or handing a full map inventory to something outside "
              "WinOLS) — not itself part of the write-to-ECU path.",
    ),
    ToolSpec(
        name="winols_project_import", lua_func="projectImport", category="import-export",
        description="Imports a file (DAMOS, A2L via plugin, WinOLS-script, map pack, binary, etc.) "
                    "as a new version of the current project. Use type=eFiletypeAuto (default) to "
                    "auto-detect. Pass options='eOptionWinOLSSkriptTestOnly' to DRY-RUN a "
                    ".winolsskript file — checks whether it would apply without actually applying it.",
        params=[
            _p("filename", "string", description="Prefer an absolute path."),
            _p("type", "const", required=False, default="eFiletypeAuto", enum=IMPORT_FILETYPE_ENUM),
            _p("offset", "number", required=False, default=0,
               description="Only meaningful for version imports, not the original."),
            _p("olsx_password", "string", required=False, default=""),
            _p("options", "const", required=False, default=None, enum=IMPORT_OPTIONS_ENUM,
               description="A single value (not combined): eOptionCmdCutFF/eOptionCmdIgnore answer "
                            "the CMD-file-import confirmation, eOptionWinOLSSkriptTestOnly dry-runs "
                            "a .winolsskript import instead of applying it."),
        ],
        mutating=True, risk="medium",
        returns="true on success (or, when options=eOptionWinOLSSkriptTestOnly, true if the "
                "script WOULD apply cleanly — it is NOT actually applied in that case).",
        notes="Always creates a NEW version — never overwrites the original or an existing "
              "version. Confirm what actually landed with winols_project_get_at or "
              "winols_project_count_different_bytes afterward rather than assuming success from "
              "the return value alone matches your expectation of WHAT changed.",
        see_also=["winols_project_import_map_pack", "winols_project_import_from_ols",
                  "winols_project_count_different_bytes"],
    ),
    ToolSpec(
        name="winols_project_mail", lua_func="projectMail", category="delivery",
        description="Sends a real email (optionally with a file attached) via the machine's default "
                    "MAPI mail application. This has an external, human-visible side effect.",
        params=[
            _p("to", "string"), _p("subject", "string"), _p("message", "string"),
            _p("filename", "string", required=False, default=""),
            _p("confirm", "boolean", required=True, description="Must be true."),
        ],
        mutating=True, risk="high", requires_confirm=True,
        returns="true on success.",
        notes="Uses whatever mail client is configured as the machine's default MAPI handler — "
              "if none is configured, this will fail (or hang waiting on a client-side prompt) "
              "rather than silently doing nothing. Confirm a mail client is actually set up "
              "before relying on this in an unattended flow.",
    ),

    # --- checksums --------------------------------------------------------------------
    ToolSpec(
        name="winols_project_search_checksums", lua_func="projectSearchChecksums", category="checksums",
        description="Runs WinOLS's checksum search on the current project (often happens "
                    "automatically on import, depending on configuration). Returning true only "
                    "means the search ran, not that a checksum was found — check with "
                    "winols_project_stat_checksums.",
        params=[], mutating=True, risk="low",
        returns="true if the search could run (e.g. false if no project is open) — NOT whether "
                "a checksum was actually found. Check winols_project_stat_checksums for that.",
        notes="If WinOLS is configured with 'Search checksums (When importing)' enabled (a "
              "GUI/global setting, not something this bridge can toggle — see "
              "SETUP.md), this usually already ran automatically right after import, "
              "and calling it again is a cheap no-op re-check rather than a required step.",
        see_also=["winols_project_stat_checksums", "winols_project_apply_checksums"],
    ),
    ToolSpec(
        name="winols_project_apply_checksums", lua_func="projectApplyChecksums", category="checksums",
        description="Recalculates and writes every checksum that isn't already up to date. This "
                    "is the direct equivalent of enabling checksum correction before export in the "
                    "WinOLS GUI (01-fundamentals/03-winols-fundamentals.md#checksum-correction).",
        params=[], mutating=True, risk="medium",
        returns="true if at least one checksum needed (and got) recalculation; false if nothing "
                "needed updating (already correct) OR if there's no project/no checksums at all "
                "— use winols_project_stat_checksums to tell those two apart.",
        notes="THIS is the 'automatic checksum correction' tool — the single call that "
              "recalculates and writes every pending checksum, matching the manual WinOLS GUI "
              "workflow of dragging the original+edited files together and enabling checksum "
              "correction before export. Call winols_project_stat_checksums right after to "
              "confirm every checksum actually resolved to 0 (fully correct), not just that "
              "this call ran without error.",
        see_also=["winols_project_search_checksums", "winols_project_stat_checksums",
                  "winols_project_export"],
    ),
    ToolSpec(
        name="winols_project_add_checksum", lua_func="projectAddChecksum", category="checksums",
        description="Adds a manual (additive/ADD-style) checksum block over an address range, "
                    "optionally auto-balancing the result into a target cell.",
        params=[
            _p("address_from", "hexint"), _p("address_to", "hexint"),
            _p("data_org", "const", enum=DATATYPE_ENUM),
            _p("correct_at", "hexint", required=False, default=-1, description="-1 = display only."),
            _p("auto_apply", "boolean", required=False, default=False),
            _p("correct_at_to", "hexint", required=False, default=-1,
               description="Balances over a full-byte range instead of a single cell."),
        ],
        mutating=True, risk="medium",
        returns="true on success.",
        notes="For a MANUALLY-defined checksum block WinOLS's own checksum plugin doesn't "
              "already know about — for the normal 'make every existing checksum correct before "
              "export' case, use winols_project_apply_checksums instead, not this. UNVERIFIED "
              "(see SETUP.md): the manual documents this function's behavior as "
              "depending on how many arguments are actually given (display-only vs. balancing "
              "vs. range-balancing), not just their values — validate against the WinOLS GUI "
              "before relying on it unattended.",
        see_also=["winols_project_apply_checksums"],
    ),
    ToolSpec(
        name="winols_project_stat_checksums", lua_func="projectStatChecksums", category="checksums",
        description="Reports checksum health: -1 = no checksums / no project, 0 = at least one "
                    "checksum present and ALL calculated correctly, >0 = that many checksums are "
                    "still broken. Treat any non-zero result as blocking export.",
        params=[],
        returns="-1 (no checksums found / no project open) | 0 (checksums present and ALL "
                "correct) | N > 0 (N checksums still broken/uncalculated).",
        notes="This is the verification half of the checksum workflow — call it after "
              "winols_project_apply_checksums, and again immediately before "
              "winols_project_export, treating anything other than 0 as a hard blocker on "
              "exporting.",
        see_also=["winols_project_apply_checksums", "winols_project_export"],
    ),
    ToolSpec(
        name="winols_project_get_checksum_name", lua_func="projectGetChecksumName", category="checksums",
        description="Returns the detected checksum plugin's display name, or (via chk_info) its "
                    "internal number or version instead. Empty string if none found.",
        params=[_p("chk_info", "const", required=False, default="eChecksumName", enum=CHECKSUM_NAME_INFO_ENUM)],
        returns="checksum plugin name/number/version as a string, depending on chk_info; empty "
                "string if no checksum plugin was detected for this project.",
    ),
    ToolSpec(
        name="winols_project_get_checksum_option_status", lua_func="projectGetChecksumOptionStatus",
        category="checksums",
        description="Reads a checksum plugin's checkbox-style option (e.g. an OLSxxx patch toggle) "
                    "by 0-based index or by a wildcard search string.",
        params=[_p("selector", "raw", description="Pass a NUMBER for 0-based index, or a STRING "
                                                    "with * wildcards for a name search, e.g. '*Patch*' "
                                                    "— WinOLS distinguishes by the JSON type sent, "
                                                    "not by content, so a numeric-looking string will "
                                                    "NOT be treated as an index.")],
        returns="0 or 1 (checkbox state, as a number).",
        notes="If you don't already know the option's index, use winols_project_get_checksum_option_text "
              "with a wildcard search first to find and confirm the right option before toggling "
              "it with winols_project_set_checksum_option_status.",
        see_also=["winols_project_get_checksum_option_text", "winols_project_set_checksum_option_status"],
    ),
    ToolSpec(
        name="winols_project_get_checksum_option_text", lua_func="projectGetChecksumOptionText",
        category="checksums",
        description="Reads the label text of a checksum plugin option, by 0-based index or wildcard search.",
        params=[_p("selector", "raw", description="Number = index, string = wildcard search.")],
        returns="label text (string) of the matched option.",
        see_also=["winols_project_get_checksum_option_status", "winols_project_get_checksum_option_type"],
    ),
    ToolSpec(
        name="winols_project_get_checksum_option_type", lua_func="projectGetChecksumOptionType",
        category="checksums",
        description="Reads the type of a checksum plugin option (checkbox / text / "
                    "checkbox-requiring-re-search), by 0-based index or wildcard search.",
        params=[_p("selector", "raw", description="Number = index, string = wildcard search.")],
        returns=" | ".join(CHECKSUM_OPTION_TYPE_ENUM),
        notes="Check this before calling winols_project_set_checksum_option_status on an "
              "unfamiliar option — eCOTText options aren't a checkbox and setting them to 0/1 "
              "won't behave the way that implies; eCOTCheckboxSearchAgain options need "
              "winols_project_search_checksums re-run afterward on WinOLS < 5.32.",
        see_also=["winols_project_set_checksum_option_status"],
    ),
    ToolSpec(
        name="winols_project_set_checksum_option_status", lua_func="projectSetChecksumOptionStatus",
        category="checksums",
        description="Sets a checksum plugin's checkbox-style option on/off, by 0-based index or "
                    "wildcard search. If the option type is eCOTCheckboxSearchAgain, re-run "
                    "winols_project_search_checksums afterward (WinOLS>=5.32 does this automatically).",
        params=[_p("selector", "raw", description="Number = index, string = wildcard search."),
                _p("new_value", "number", description="0 or 1.")],
        mutating=True, risk="medium",
        returns="true on success.",
        see_also=["winols_project_get_checksum_option_status", "winols_project_get_checksum_option_text"],
    ),

    # --- elements -----------------------------------------------------------------------
    ToolSpec(
        name="winols_project_get_element_offset", lua_func="projectGetElementOffset", category="elements",
        description="Returns the address offset marking the first byte of the currently selected "
                    "element (often 0; checksums or manual hexdump edits can change this).",
        params=[],
        returns="byte offset (number), usually 0.",
        see_also=["winols_project_get_element", "winols_project_set_element"],
    ),
    ToolSpec(
        name="winols_project_get_element", lua_func="projectGetElement", category="elements",
        description="Returns which element (Processor/Eprom/EEprom/Header/Configuration/...) is "
                    "currently selected. Every address-relative tool (winols_project_get_at, "
                    "winols_project_set_at, comments, byte search, ...) is relative to this element.",
        params=[], returns=" | ".join(ELEMENT_ENUM),
        notes="Call this before a batch of address-relative reads/writes if you're not certain "
              "which element is currently selected — every address in this catalog (comments, "
              "byte search, get_at/set_at) is relative to it, not to an absolute project offset.",
        see_also=["winols_project_set_element", "winols_project_get_at"],
    ),
    ToolSpec(
        name="winols_project_set_element", lua_func="projectSetElement", category="elements",
        description="Selects the visible element, which becomes the address-space context for "
                    "every subsequent address-relative tool call until changed again.",
        params=[_p("element_id", "const", enum=ELEMENT_ENUM)],
        mutating=True, risk="medium",
        returns="true on success.",
        notes="Changes context for later calls in the same session — confirm the intended "
              "element is selected (with winols_project_get_element) before any address-relative "
              "read/write, and remember it stays selected until you change it again, even across "
              "unrelated tool calls.",
        see_also=["winols_project_get_element", "winols_project_get_at"],
    ),
    ToolSpec(
        name="winols_project_set_element_ranges", lua_func="projectSetElementRanges", category="elements",
        description="Overwrites the configured address ranges for the project's elements. Advanced/rare.",
        params=[_p("range_string", "string",
                    description='Format "ELEMENTNAME:FROM-TO;ELEMENTNAME2:FROM-TO", decimal addresses.')],
        mutating=True, risk="medium",
        returns="true on success.",
        notes="Advanced and rare — changing element boundaries shifts what 'address 0' means for "
              "every other address-relative tool call against that element. Confirm with "
              "winols_project_get_element_offset afterward if you use this.",
    ),

    # --- comments -------------------------------------------------------------------------
    ToolSpec(
        name="winols_project_add_comment_at", lua_func="projectAddCommentAt", category="annotation",
        description="Adds a comment/annotation over an address range in the currently selected "
                    "element — non-destructive to actual data. Use this to record confirmed "
                    "findings during table identification, per "
                    "03-reverse-address-workflow/01-identifying-unknown-tables.md's "
                    "'write confirmed findings back' principle.",
        params=[
            _p("address_from", "hexint"), _p("address_to", "hexint"), _p("text", "string"),
            _p("frame_color", "number", required=False, default=-1),
            _p("back_color", "number", required=False, default=-1),
        ],
        mutating=True, risk="low",
        returns="true on success.",
        notes="Safe to use liberally — it never touches the actual calibration bytes, only "
              "annotation metadata. This is the right tool for leaving a durable note about what "
              "a table turned out to be, so the next session (human or agent) doesn't re-derive "
              "it from scratch.",
        see_also=["winols_project_get_comment_at", "winols_project_del_comment_at"],
    ),
    ToolSpec(
        name="winols_project_get_comment_at", lua_func="projectGetCommentAt", category="annotation",
        description="Returns the comment text at an address in the currently selected element, or "
                    "an empty string if none.",
        params=[_p("address", "hexint")],
        returns="comment text (string), or empty string if there's no comment at that address.",
        see_also=["winols_project_add_comment_at", "winols_project_del_comment_at"],
    ),
    ToolSpec(
        name="winols_project_del_comment_at", lua_func="projectDelCommentAt", category="annotation",
        description="Deletes the comment at an address, if any — non-destructive to actual data.",
        params=[_p("address", "hexint")],
        mutating=True, risk="low",
        returns="true on success.",
        see_also=["winols_project_get_comment_at", "winols_project_add_comment_at"],
    ),

    # --- raw read/write (the core, highest-risk primitives) -------------------------------
    ToolSpec(
        name="winols_project_get_at", lua_func="projectGetAt", category="raw-data",
        description="Reads the raw value(s) stored at an address in the currently selected element. "
                    "This is the core 'read a cell' primitive — solves the byte-order/word-size "
                    "problem discussed in 03-reverse-address-workflow/01-identifying-unknown-tables.md "
                    "by making the datatype explicit rather than assumed.",
        params=[
            _p("address", "hexint"),
            _p("datatype", "const", required=False, default="eByte", enum=DATATYPE_ENUM),
            _p("n_values", "number", required=False, default=1,
               description="Read this many consecutive values and return an array."),
        ],
        returns="number, or array if n_values > 1. eEmptyvalue (-99999) signals an error, not 0 "
                "— never treat a returned -99999 as a legitimate calibration value.",
        notes="Read-only and side-effect-free — safe to call freely while exploring an unfamiliar "
              "binary or double-checking a value. Call this BEFORE and AFTER any "
              "winols_project_set_at on the same address to log the before/after values, the "
              "same before/after discipline WinOLS's own compare view gives a human for free.",
        see_also=["winols_project_set_at", "winols_project_find_bytes", "winols_project_get_element"],
    ),
    ToolSpec(
        name="winols_project_set_at", lua_func="projectSetAt", category="raw-data",
        description="Writes raw value(s) at an address in the currently selected element. THIS IS "
                    "THE PRIMITIVE THAT ACTUALLY EDITS CALIBRATION DATA. Always read the current "
                    "value with winols_project_get_at first and log it, then verify the write with "
                    "another winols_project_get_at and (before export) winols_project_stat_checksums "
                    "+ winols_project_count_different_bytes — the same discipline WinOLS's own "
                    "compare tool enforces manually (01-fundamentals/03-winols-fundamentals.md).",
        params=[
            _p("address", "hexint"),
            _p("value", "raw", description="A single number, OR a hex-bytes string like "
                                             "'AF 46 C0 01' (use '??' for a byte to leave unchanged; "
                                             "for eByte datatype, decimal values can use an 'M' "
                                             "suffix per the manual)."),
            _p("datatype", "const", required=False, default="eByte", enum=DATATYPE_ENUM),
            _p("mode", "const", required=False, default="eSetAbsolute", enum=SET_MODE_ENUM),
            _p("confirm", "boolean", required=True, description="Must be true."),
        ],
        mutating=True, risk="high", requires_confirm=True,
        returns="true on success.",
        notes="Pass value=\"eEmptyvalue\" (as a const) to reset a cell back to its original value "
              "instead of setting a new one — that's the single-cell equivalent of "
              "winols_project_set_org. This is the single highest-consequence tool in the whole "
              "catalog: it is the ONLY one of the 81 tools that directly rewrites calibration "
              "bytes without going through a higher-level, more-guarded operation (import, "
              "checksum apply, etc.) — see SETUP.md's staged rollout checklist before "
              "using it on anything that matters.",
        see_also=["winols_project_get_at", "winols_project_set_org",
                  "winols_project_count_different_bytes", "winols_project_stat_checksums"],
    ),
    ToolSpec(
        name="winols_project_set_org", lua_func="projectSetOrg", category="raw-data",
        description="SAFETY / UNDO tool: resets bytes back to their original (as-imported) value — "
                    "the whole project if no address is given, a single address, or an address "
                    "range. This only ever moves data toward the original, never away from it.",
        params=[
            _p("address_start", "hexint", required=False, default=None),
            _p("address_end", "hexint", required=False, default=None,
               description="Give both address_start and address_end for a range, only "
                            "address_start for a single address, or neither for the whole project."),
        ],
        mutating=True, risk="low",
        returns="true on success.",
        notes="Use this to walk back one or more winols_project_set_at edits that turned out "
              "wrong, without having to remember or re-derive the original value yourself — it's "
              "the closest thing in this catalog to a real 'undo' for raw data edits. Marked "
              "low-risk deliberately: unlike every other data-mutating tool here, it can only "
              "ever move a value back toward what it originally was, never introduce a new, "
              "unreviewed value.",
        min_winols="5.38.05",
        see_also=["winols_project_set_at", "winols_project_get_at"],
    ),

    # --- byte search / replace -------------------------------------------------------------
    ToolSpec(
        name="winols_project_find_bytes", lua_func="projectFindBytes", category="search",
        description="Searches the currently selected element (original or a version) for a byte "
                    "sequence. This is the direct implementation of the axis-pattern-search "
                    "technique in 03-reverse-address-workflow/01-identifying-unknown-tables.md.",
        params=[
            _p("start_address", "hexint"),
            _p("end_address", "hexint", required=False, default=None,
               description="Optional; must not be 0 or 1 (those would be ambiguous with org_version)."),
            _p("org_version", "number", description="0 = original, 1 = active version."),
            _p("bytes_hex", "string",
               description="Hex bytes, space/comma/tab separated, '0x' prefix optional, '??' as a "
                            "wildcard byte, e.g. '4C 46 30 01 48 46 ?? 00'."),
            _p("datatype", "const", required=False, default="eByte", enum=DATATYPE_ENUM,
               description="WinOLS >= 5.15."),
            _p("find_all", "boolean", required=False, default=False,
               description="If true, return every occurrence (pass start_address=-1 internally); "
                            "if false, return only the next occurrence at/after start_address."),
        ],
        returns="address of next match (number, -1 if none found), or an array of ALL matching "
                "addresses if find_all=true.",
        notes="Read-only and side-effect-free — safe to call freely while exploring an unfamiliar "
              "binary. Once you've located a candidate address this way, confirm what it actually "
              "is (read its neighborhood with winols_project_get_at, or check "
              "winols_window_get_map_properties if it turns out to be a registered map) before "
              "treating it as a confirmed table — a byte-pattern match alone is a hypothesis, "
              "not a confirmation.",
        see_also=["winols_project_get_at", "winols_project_replace_bytes", "winols_window_get_map_properties"],
    ),
    ToolSpec(
        name="winols_project_replace_bytes", lua_func="projectReplaceBytes", category="search",
        description="Searches for a byte sequence and REPLACES matches with new bytes/values. "
                    "Same search syntax as winols_project_find_bytes (space/comma/tab separated, "
                    "'??' wildcard bytes preserved).",
        params=[
            _p("start_address", "hexint"), _p("end_address", "hexint"),
            _p("search_bytes_hex", "string"),
            _p("replace_value", "raw", description="A hex-bytes string (with '??' placeholders for "
                                                      "unmatched-position bytes to leave alone), or a "
                                                      "single number."),
            _p("search_org_version", "number", required=False, default=0),
            _p("limit_number_results", "number", required=False, default=1,
               description="0 or -1 typically means unlimited — confirm against your WinOLS version."),
            _p("datatype", "const", required=False, default="eByte", enum=DATATYPE_ENUM),
            _p("mode", "const", required=False, default="eSetAbsolute", enum=SET_MODE_ENUM),
            _p("confirm", "boolean", required=True, description="Must be true."),
        ],
        mutating=True, risk="high", requires_confirm=True,
        min_winols="5.27",
        returns="number of cells actually replaced.",
        notes="Prefer winols_project_set_at for a single known address — reach for this only when "
              "you specifically need to patch every occurrence of a byte pattern across a range "
              "in one call, and confirm with winols_project_find_bytes first exactly how many "
              "occurrences exist and where, so the returned replace-count is something you can "
              "sanity-check against an expectation rather than trust blindly.",
        see_also=["winols_project_find_bytes", "winols_project_set_at"],
    ),

    # --- similar projects / cross-version -----------------------------------------------
    ToolSpec(
        name="winols_project_find_similar_projects", lua_func="projectFindSimilarProjects",
        category="cross-version",
        description="DEPRECATED as of WinOLS 5.71.24 — use winols_project_find_similar_projects_sql "
                    "instead (faster, more modern; same parameters/return shape, results may differ "
                    "slightly). Kept for completeness / older installs.",
        params=[
            _p("min_percent", "number"), _p("max_results", "number"),
            _p("desired_columns", "const_variadic", required=False, default=[], enum=PROJECT_PROPERTY_ENUM),
        ],
        deprecated_in_favor_of="winols_project_find_similar_projects_sql",
        returns="flat array, same shape as winols_project_find_similar_projects_sql.",
        notes="Only use this if your WinOLS install predates 5.71.24 — otherwise call "
              "winols_project_find_similar_projects_sql instead, which is faster and actively "
              "maintained.",
        see_also=["winols_project_find_similar_projects_sql"],
    ),
    ToolSpec(
        name="winols_project_find_similar_projects_sql", lua_func="projectFindSimilarProjectsSql",
        category="cross-version",
        description="Finds projects in the current client folder similar to the active one, sorted "
                    "best-match-first — directly useful for automating cross-version address "
                    "porting (03-reverse-address-workflow/02-cross-version-porting.md): use it to "
                    "locate candidate same-family software versions before diffing them. Negative "
                    "min_percent activates data-area similarity matching instead of pure metadata "
                    "similarity (results marked with negative relevance too).",
        params=[
            _p("min_percent", "number",
               description="Negative value activates data-area similarity mode."),
            _p("max_results", "number"),
            _p("desired_columns", "const_variadic", required=False, default=[], enum=PROJECT_PROPERTY_ENUM),
            _p("allow_property_matches", "boolean", required=False, default=False,
               description="WinOLS >= 5.50: also return property-only matches (relevance 0)."),
            _p("triple_relevance", "boolean", required=False, default=False,
               description="WinOLS >= 5.52: return 3 relevance columns instead of 1."),
        ],
        returns="flat array, len(desired_columns) values per match (plus 1-3 leading relevance "
                "columns per match — 3 if triple_relevance=true, else 1); the active project is "
                "always excluded from results.",
        notes="allow_property_matches/triple_relevance are appended as extra flag consts mixed "
              "into the same trailing slot as desired_columns — position among them doesn't "
              "matter per the manual. Use a negative min_percent specifically when you're "
              "looking for same-family calibration-data-layout candidates for cross-version "
              "porting, not just similar vehicle metadata.",
        see_also=["winols_project_import_from_ols", "winols_project_import_changes"],
    ),
    ToolSpec(
        name="winols_project_import_from_ols", lua_func="projectImportFromOls", category="cross-version",
        description="Imports hexdump values and maps from another project (same size required) "
                    "into the current project as a new version. High-value for cross-version "
                    "porting and batch operations once an anchor mapping is confirmed "
                    "(03-reverse-address-workflow/02-cross-version-porting.md) — but note this "
                    "does NOT itself compute address offsets between versions; it's a straight copy.",
        params=[
            _p("source_filename", "string"),
            _p("source_version", "raw", required=False, default=0,
               description="Version index (0 = original) or version name string."),
            _p("flags", "const_flags", required=False, default=[], enum=IMPORT_FROM_OLS_FLAGS_ENUM),
        ],
        mutating=True, risk="medium",
        returns="a truthy number on success (per the manual, 'true if successful' — treat any "
                "non-zero/non-false result as success and 0/false as failure).",
        notes="This is a straight, unconditional copy at matching addresses between two "
              "same-size projects — it does not detect or correct for an address offset between "
              "different software versions the way winols_project_import_changes attempts to. "
              "Use it once you already know (from winols_project_find_similar_projects_sql or "
              "manual analysis) that the two files share the exact same layout.",
        see_also=["winols_project_find_similar_projects_sql", "winols_project_import_changes"],
    ),

    # --- maps -------------------------------------------------------------------------------
    ToolSpec(
        name="winols_project_find_map", lua_func="projectFindMap", category="maps",
        description="Looks up a map in the current project by name or map-ID.",
        params=[
            _p("criterion", "const", enum=["Name", "IdName"]),
            _p("value", "string"),
            _p("start_address", "hexint", required=False, default=0,
               description="0 to get the first match's start address (all-element address mode); "
                            "-1 to get an array of ALL start addresses."),
        ],
        returns="start address (number, in all-element/raw addressing — see "
                "winols_project_addr_raw_to_cpu if you need the CPU-format equivalent), -1 if "
                "not found, or an array of ALL matching start addresses if start_address=-1.",
        notes="Once you have the start address, read the map's metadata (name/scaling/axis) with "
              "winols_window_get_map_properties, or its raw values with winols_project_get_at.",
        see_also=["winols_window_get_map_properties", "winols_project_get_at"],
    ),
    ToolSpec(
        name="winols_project_add_map", lua_func="projectAddMap", category="maps",
        description="Adds a new (blank) map to the current project — configure it afterward with "
                    "winols_window_set_map_properties(last_new=true, ...).",
        params=[], mutating=True, risk="medium",
        returns="true on success.",
        notes="The new map has no name, address, scaling, or axis yet — it's a placeholder. "
              "Immediately follow with one or more winols_window_set_map_properties calls using "
              "last_new=true to actually configure it, before it's usable.",
        see_also=["winols_window_set_map_properties"],
    ),
    ToolSpec(
        name="winols_project_del_map", lua_func="projectDelMap", category="maps",
        description="Deletes every map starting at a given address, or matching a wildcard name pattern.",
        params=[
            _p("selector", "raw", description="A start address (hexint), or a string wildcard "
                                                "pattern like 'MyUnimportantMaps_*'."),
            _p("confirm", "boolean", required=True, description="Must be true."),
        ],
        mutating=True, risk="high", requires_confirm=True,
        returns="number of maps deleted.",
        notes="A wildcard-pattern selector can match more maps than expected — confirm with "
              "winols_project_find_map (or a broad winols_window_get_map_properties check) how "
              "many maps actually match the pattern before calling this, rather than discovering "
              "the count only from the return value after the fact. This only deletes the map "
              "DEFINITION/label, not the underlying calibration bytes.",
        see_also=["winols_project_find_map"],
    ),
    ToolSpec(
        name="winols_project_import_csv_json", lua_func="projectImportCsvJson", category="maps",
        description="Imports a .csv or .json file of map definitions into the current project.",
        params=[
            _p("filename", "string"),
            _p("match_modes", "string", required=False, default="id,address",
               description="Which criteria may be used to match existing maps, and preference order."),
        ],
        mutating=True, risk="medium", min_winols="WinOLS5",
        returns="true on success.",
        notes="The counterpart to winols_project_export_maps — use it to bring map definitions "
              "produced or edited outside WinOLS (a CSV built from another project's export, for "
              "instance) back into a project.",
        see_also=["winols_project_export_maps"],
    ),
    ToolSpec(
        name="winols_project_import_map_pack", lua_func="projectImportMapPack", category="maps",
        description="Imports a .kp map pack file (WinOLS's map-pack format — the DAMOS-equivalent "
                    "bundle) into the current project.",
        params=[
            _p("filename", "string"),
            _p("offset", "number", required=False, default=0),
            _p("prefix", "string", required=False, default=""),
            _p("skip_duplicates", "boolean", required=False, default=False),
            _p("ignore_axis", "boolean", required=False, default=False),
            _p("ignore_texts", "boolean", required=False, default=False),
        ],
        mutating=True, risk="medium",
        returns="true on success.",
        notes="This is the direct equivalent of importing a DAMOS/A2L-style map pack — see "
              "01-fundamentals/02-damos-a2l-xdf-file-formats.md for what a map pack/definition "
              "file actually encodes (names, addresses, scaling, axis references) and why an "
              "exact software-version match matters for the result to be meaningful.",
        see_also=["winols_project_find_map", "winols_window_get_map_properties"],
    ),
    ToolSpec(
        name="winols_project_del_duplicate_maps", lua_func="projectDelDuplicateMaps", category="maps",
        description="Deletes duplicate maps in the current project (like 'Project > Find duplicate "
                    "objects', but WITHOUT the GUI's usual per-item confirmation).",
        params=[
            _p("only_compare_addresses_and_sizes", "boolean"),
            _p("only_when_in_same_folder", "boolean"),
            _p("confirm", "boolean", required=True, description="Must be true."),
        ],
        mutating=True, risk="high", requires_confirm=True,
        returns="number of maps deleted, or -1 on error.",
        notes="Unlike the equivalent WinOLS GUI action, this does NOT prompt per-duplicate before "
              "deleting — it removes every match in one shot. Confirm what would be matched is "
              "actually what you want before calling this on a project you can't easily revert.",
    ),
    ToolSpec(
        name="winols_project_count_different_bytes", lua_func="projectCountDifferentBytes", category="validation",
        description="Compares the active version against the original across the WHOLE project "
                    "(ignores the currently selected element, includes checksum-driven changes even "
                    "if hidden). Despite the name, by default it counts IDENTICAL bytes for "
                    "backward-compatibility reasons — pass really_return_differences=true to get "
                    "the actually-different count. This is the scriptable form of WinOLS's compare "
                    "tool (01-fundamentals/03-winols-fundamentals.md#comparing-two-files) — run it "
                    "before every export.",
        params=[_p("really_return_differences", "boolean", required=False, default=True,
                    description="true (recommended) = return the count of DIFFERENT bytes.")],
        returns="a byte count (number) — identical bytes by default, or different bytes if "
                "really_return_differences=true (recommended: always pass true explicitly, since "
                "the default inverted meaning is easy to misread).",
        notes="This is the closest thing in the catalog to 'did exactly what I intended change, "
              "and nothing else' — call it after any edit sequence and sanity-check the returned "
              "count against how many bytes you actually expected to touch, before exporting.",
        see_also=["winols_project_export", "winols_project_stat_checksums"],
    ),

    # --- address conversion ---------------------------------------------------------------
    ToolSpec(
        name="winols_project_addr_cpu_to_raw", lua_func="projectAddrCpuToRaw", category="addressing",
        description="Converts an address from CPU format (as normally displayed in WinOLS) to "
                    "the raw address seen when 'all elements' is selected. Solves exactly the "
                    "PFLASH base-address-window problem in "
                    "01-fundamentals/01-ecu-architecture-overview.md#memory-layout-pflash-dflash-ram "
                    "(0x80000000 cached vs. 0xA0000000 non-cached).",
        params=[_p("address", "hexint")],
        returns="raw address (number), or 0xFFFFFFFF if the address cannot be converted.",
        notes="Some tools in this catalog (e.g. winols_project_import_changes's ignore_ranges) "
              "explicitly expect raw-format addresses rather than CPU-format ones — use this to "
              "convert before calling them if the address you have came from a CPU-format source "
              "(a DAMOS label, a human-readable note).",
        see_also=["winols_project_addr_raw_to_cpu"],
    ),
    ToolSpec(
        name="winols_project_addr_raw_to_cpu", lua_func="projectAddrRawToCpu", category="addressing",
        description="Inverse of winols_project_addr_cpu_to_raw: converts a raw ('all elements') "
                    "address to the CPU-format address WinOLS normally displays.",
        params=[_p("address", "hexint")],
        returns="CPU address (number), or 0xFFFFFFFF if the address cannot be converted.",
        notes="Use this to convert a raw address returned by winols_project_find_map "
              "(start_address is in all-element/raw addressing) into the CPU-format address a "
              "human calibrator would recognize.",
        see_also=["winols_project_addr_cpu_to_raw", "winols_project_find_map"],
    ),

    # --- folders / rights ---------------------------------------------------------------
    ToolSpec(
        name="winols_project_del_folder", lua_func="projectDelFolder", category="maps",
        description="Deletes a map folder and every map inside it. Irreversible.",
        params=[_p("folder_name", "string"), _p("confirm", "boolean", required=True, description="Must be true.")],
        mutating=True, risk="high", requires_confirm=True,
        returns="true on success.",
        notes="Deletes the map DEFINITIONS in the folder, not the underlying calibration bytes — "
              "but the definitions themselves are gone with no undo equivalent in this catalog.",
    ),
    ToolSpec(
        name="winols_project_set_right", lua_func="projectSetRight", category="rights",
        description="Changes a project export/access right. Fails and returns false if the "
                    "registered WinOLS user isn't allowed to change rights for this project.",
        params=[
            _p("right_id", "const", enum=RIGHT_ID_ENUM),
            _p("new_state", "boolean"),
        ],
        mutating=True, risk="medium", min_winols="4.69",
        returns="true on success, false if the registered WinOLS user isn't permitted to change "
                "rights for this project (not an exception — check the return value).",
        notes="right_id gates a specific capability (e.g. ePRWriteEprom, ePRExportKp) rather "
              "than acting as a general admin switch — pick the narrowest right that covers "
              "what you actually need to restrict or grant.",
        see_also=["winols_project_set_rights_owner"],
    ),
    ToolSpec(
        name="winols_project_set_rights_owner", lua_func="projectSetRightsOwner", category="rights",
        description="Changes who owns the project's rights. WARNING (from the manual): if the "
                    "given customer number doesn't match the registered WinOLS user and even one "
                    "right is not granted, ALL subsequent attempts to change rights or the rights "
                    "owner will fail — for both Lua and GUI use. This can be a one-way lockout.",
        params=[_p("evc_customer_number", "number"), _p("confirm", "boolean", required=True, description="Must be true.")],
        mutating=True, risk="high", requires_confirm=True,
        returns="true on success, false if the registered WinOLS user isn't permitted to change "
                "the rights owner.",
        notes="Re-read the manual's own warning quoted above before calling this — it's the one "
              "tool in the catalog that can permanently lock the CALLING WinOLS install (not "
              "just the project) out of managing rights on this project, with no tool in this "
              "catalog able to reverse it.",
    ),

    # --- automated re-import / change transfer -------------------------------------------
    ToolSpec(
        name="winols_project_import_changes", lua_func="projectImportChanges", category="cross-version",
        description=(
            "Executes 'Import changes: Automatic' — transfers maps/values from a source project "
            "into the current one, auto-determining the address offset. QUOTING THE MANUAL "
            "VERBATIM: 'The offset is determined automatically. The correctness/completeness of "
            "the imported data cannot be guaranteed. The use of this function in an automatic "
            "process without human control is therefore susceptible to risk.' Always follow with "
            "winols_project_count_different_bytes and winols_project_stat_checksums, and review "
            "before export — never chain this directly into an export."
        ),
        params=[
            _p("source_filename", "string"),
            _p("source_version", "raw", description="Version name string or version index number."),
            _p("flags", "const_flags", required=False,
               default=["eICImportMapStructure", "eICImportMapContents"], enum=IMPORT_CHANGES_FLAGS_ENUM),
            _p("transfer_mode", "const", required=False, default="eICTMAbsolute", enum=IMPORT_CHANGES_TRANSFERMODE_ENUM),
            _p("tolerance", "number", required=False, default=0),
            _p("ignore_ranges", "array", required=False, default=[],
               description="Even-length array of raw-format from/to address pairs to exclude "
                            "(see winols_project_addr_cpu_to_raw)."),
            _p("confirm", "boolean", required=True, description="Must be true."),
        ],
        mutating=True, risk="high", requires_confirm=True, min_winols="WinOLS5",
        returns="0=source not found/used, 1=not everything imported, 2=axes incomplete, "
                "3=everything imported, 4=everything imported with a single offset (needs eICAllowReturn4).",
        notes="The manual's own warning above is the single most important note in this whole "
              "catalog — treat a 3 or 4 return value as 'ran without error,' not as 'the result "
              "is correct.' Always inspect the actual diff with "
              "winols_project_count_different_bytes and confirm winols_project_stat_checksums is "
              "0 before ever exporting what this produced; never chain this tool directly into "
              "winols_project_export without that review in between.",
        see_also=["winols_project_count_different_bytes", "winols_project_stat_checksums",
                  "winols_project_find_similar_projects_sql"],
    ),
    ToolSpec(
        name="winols_project_auto_update", lua_func="projectAutoUpdate", category="cross-version",
        description="Triggers 'Project > Ex-&Import > AutoUpdate' for the project.",
        params=[_p("force", "boolean", required=False, default=False,
                    description="Update even if the source file's timestamp doesn't require it.")],
        mutating=True, risk="medium", min_winols="5.21 + FeatureUpdate",
        returns="true on success.",
        see_also=["winols_project_auto_import", "winols_project_import_changes"],
    ),
    ToolSpec(
        name="winols_project_auto_import", lua_func="projectAutoImport", category="cross-version",
        description="Triggers 'Project > Ex-&Import > AutoImport' for the project.",
        params=[_p("force", "boolean", required=False, default=False)],
        mutating=True, risk="medium", min_winols="5.21 + FeatureUpdate",
        returns="true on success.",
        see_also=["winols_project_auto_update", "winols_project_import_changes"],
    ),

    # --- vehicle data ---------------------------------------------------------------------
    ToolSpec(
        name="winols_project_search_vehicle_data", lua_func="projectSearchVehicleData", category="project-properties",
        description="Triggers WinOLS's search for project properties (vehicle/ECU identification).",
        params=[], mutating=True, risk="low",
        returns="true on success.",
        see_also=["winols_project_get_property"],
    ),
    ToolSpec(
        name="winols_project_clone_vehicle_data", lua_func="projectCloneVehicleData", category="project-properties",
        description="Copies project properties from similar existing projects into the current one "
                    "('Update projects > Clone'). Metadata only — does not touch calibration data.",
        params=[
            _p("client_name", "string", required=False, default=""),
            _p("flags", "const_flags", required=False, default=[], enum=CLONE_VEHICLE_FLAGS_ENUM,
               description="If given, must include ALL flags you want (no partial default merge)."),
            _p("empty_values", "string", required=False, default="",
               description="Semicolon-separated per-value overrides."),
        ],
        mutating=True, risk="medium",
        returns="true on success.",
        see_also=["winols_project_search_vehicle_data"],
    ),

    # --- quick fixes ------------------------------------------------------------------------
    ToolSpec(
        name="winols_project_get_quick_fix_state", lua_func="projectGetQuickFixState", category="quickfixes",
        description="Reads the on/off state of a named QuickFix (fuzzy name match). -1/'undef' = "
                    "contradictory state, -2/'unknown' = no QuickFix with that name.",
        params=[
            _p("name", "string"),
            _p("return_int", "boolean", required=False, default=True),
        ],
        min_winols="5.72",
        returns="1/0 (on/off, as a number) if return_int=true (default); a textual state string "
                "if false. -1 (or 'undef') means a contradictory current state; -2 (or "
                "'unknown') means no QuickFix matched that name at all.",
        notes="Not sure a QuickFix with that name exists on this project? Call "
              "winols_project_get_quick_fixes first to list what's actually available before "
              "assuming a -2/'unknown' result means you mistyped rather than that none applies.",
        see_also=["winols_project_get_quick_fixes", "winols_project_set_quick_fix_state"],
    ),
    ToolSpec(
        name="winols_project_set_quick_fix_state", lua_func="projectSetQuickFixState", category="quickfixes",
        description="Applies (or reverts) a named QuickFix — an automated suggested correction. "
                    "Treat this with the same caution as any other data-mutating tool: verify with "
                    "winols_project_count_different_bytes afterward. If passing the state as a "
                    "string it must match exactly; a boolean is matched fuzzily against common "
                    "textual designations.",
        params=[
            _p("name", "string"),
            _p("new_state", "raw", description="A boolean (true/false) or an exact status string."),
            _p("confirm", "boolean", required=True, description="Must be true."),
        ],
        mutating=True, risk="high", requires_confirm=True, min_winols="5.72",
        returns="1=success, -1=state not found, -2=no QuickFix with that name.",
        notes="A QuickFix is an automated correction whose exact effect this bridge cannot "
              "preview or describe generically — it depends entirely on what the specific "
              "QuickFix does on this specific project. Confirm with "
              "winols_project_count_different_bytes what actually changed immediately afterward, "
              "the same way you would for any other unfamiliar data-mutating call.",
        see_also=["winols_project_get_quick_fixes", "winols_project_count_different_bytes"],
    ),
    ToolSpec(
        name="winols_project_get_quick_fixes", lua_func="projectGetQuickFixes", category="quickfixes",
        description="Lists the names of every QuickFix available in the current project.",
        params=[], min_winols="5.72", returns="array of QuickFix names (strings).",
        see_also=["winols_project_get_quick_fix_state"],
    ),

    # =====================================================================================
    # CONTEXT: VERSION (manual section 2.5)
    # =====================================================================================
    ToolSpec(
        name="winols_version_get_property", lua_func="versionGetProperty", category="version",
        description="Reads a property of the active version (name, comment, timestamps, checksum, "
                    "CVN, declared output/torque, or its workflow state).",
        params=[_p("property_id", "const", enum=VERSION_PROPERTY_ENUM)],
        returns="string or number, depending on property_id (eVerPropState returns one of the "
                "state-tag consts listed below).",
        notes="eVerPropState returns one of: " + ", ".join(VERSION_STATE_ENUM) +
              " — note these ARE WinOLS's own native state tags, a richer alternative/complement "
              "to the filename-convention version tree in "
              "01-fundamentals/03-winols-fundamentals.md#version-tree--winolss-built-in-safety-net. "
              "Consider setting eVerPropState via winols_version_set_property to tag an "
              "agent-produced version's workflow status (e.g. eVerStatToDo pending human review) "
              "rather than relying on the version name alone.",
        see_also=["winols_version_set_property"],
    ),
    ToolSpec(
        name="winols_version_set_property", lua_func="versionSetProperty", category="version",
        description="Writes a property of the active version to a new value.",
        params=[_p("property_id", "const", enum=VERSION_PROPERTY_ENUM), _p("new_value", "raw")],
        mutating=True, risk="medium",
        returns="true on success.",
        see_also=["winols_version_get_property"],
    ),

    # =====================================================================================
    # CONTEXT: WINDOW (manual section 2.6)
    # =====================================================================================
    ToolSpec(
        name="winols_window_get_active", lua_func="windowGetActive", category="window",
        description="Returns a session-only identifier for the currently active WinOLS window "
                    "(map/hexdump view — not search/overview windows). Becomes invalid once the "
                    "window or WinOLS closes.",
        params=[],
        returns="window identifier (number), valid only for this session — don't persist it "
                "across a bridge restart.",
        see_also=["winols_window_set_active"],
    ),
    ToolSpec(
        name="winols_window_set_active", lua_func="windowSetActive", category="window",
        description="Activates (foregrounds) the given window; every subsequent window/project "
                    "context call targets it.",
        params=[_p("window_id", "number", description="Identifier previously returned by winols_window_get_active.")],
        mutating=True, risk="medium",
        returns="true on success.",
        notes="Only meaningful with multiple windows/projects open simultaneously — with a single "
              "project open, its window is already active by default and this is rarely needed.",
        see_also=["winols_window_get_active"],
    ),
    ToolSpec(
        name="winols_window_get_map_properties", lua_func="windowGetMapProperties", category="window",
        description="Reads a map property (same property names as the WinOLS-Script 'set_map_property' "
                    "command — see WinOLS's own help file for the full list, e.g. name/scaling/axis "
                    "fields). Defaults to the active map window; pass map_start_address or map_id to "
                    "target a specific map instead. Requires the project's 'Transfer map structure' right.",
        params=[
            _p("property_name", "string"),
            _p("map_start_address", "hexint", required=False, default=None),
            _p("map_id", "string", required=False, default=None),
            _p("n_skip", "number", required=False, default=0,
               description="If more than one map matches the address, skip this many before reading."),
        ],
        returns="property value (string).",
        notes="Give AT MOST ONE of map_start_address / map_id — if neither is given, this reads "
              "from the currently active map window instead. Locate a map's address first with "
              "winols_project_find_map if you don't already know it. Requires the project's "
              "'Transfer map structure' right (see winols_project_set_right) — if this fails "
              "unexpectedly, check that right is granted.",
        see_also=["winols_project_find_map", "winols_window_set_map_properties"],
    ),
    ToolSpec(
        name="winols_window_set_map_properties", lua_func="windowSetMapProperties", category="window",
        description="Sets a map property (same names as WinOLS-Script 'set_map_property'). Use "
                    "last_new=true right after winols_project_add_map to configure the map you just "
                    "created; otherwise target by map_start_address or map_id.",
        params=[
            _p("property_name", "string"),
            _p("value", "raw"),
            _p("last_new", "boolean", required=False, default=False,
               description="Target the most recent map created by this bridge session."),
            _p("map_start_address", "hexint", required=False, default=None),
            _p("map_id", "string", required=False, default=None),
            _p("n_skip", "number", required=False, default=0),
        ],
        mutating=True, risk="medium",
        returns="true on success.",
        notes="Give AT MOST ONE of last_new / map_start_address / map_id — if none is given, "
              "this targets the currently active map window instead. This is a metadata-only "
              "change (name, scaling, axis references) — it does not touch the map's underlying "
              "calibration bytes, which are edited via winols_project_get_at/winols_project_set_at.",
        see_also=["winols_project_add_map", "winols_window_get_map_properties"],
    ),

    # =====================================================================================
    # COMPOSITE — HTTP (manual 2.2.8-2.2.15), collapsed into one atomic call so a single
    # ticket/round-trip handles the whole Start -> AddHeader* -> AddParam* -> AddFile* ->
    # Execute -> Response* sequence instead of 8 separate stateful primitives.
    # =====================================================================================
    ToolSpec(
        name="winols_http_request", lua_func="__composite_http__", category="network",
        description=(
            "Makes WinOLS itself issue an outbound HTTP request (GET/POST/etc.), optionally "
            "attaching form parameters and LOCAL FILES from the WinOLS machine. SECURITY NOTE: "
            "this can transmit any file WinOLS can read to an arbitrary URL — treat it like a "
            "file-exfiltration-capable tool, not a harmless network call. Prefer WinOLS's own "
            "documented 'server usage' file-ticket pattern (which is what this whole bridge "
            "already implements) over this for routine automation."
        ),
        params=[
            _p("url", "string"),
            _p("verb", "string", required=False, default="GET"),
            _p("headers", "array", required=False, default=[],
               description="Array of [name, value] pairs."),
            _p("params", "array", required=False, default=[],
               description="Array of [name, value] pairs, form-encoded."),
            _p("files", "array", required=False, default=[],
               description="Array of [param_name, local_path_and_filename] pairs to attach."),
            _p("save_response_to_file", "string", required=False, default=None,
               description="If given, save the response body to this local path instead of "
                            "returning it inline."),
            _p("confirm", "boolean", required=True, description="Must be true."),
        ],
        mutating=True, risk="high", requires_confirm=True,
        returns="{status_code, status_text, body_or_saved_path} — status_code is the numeric "
                "HTTP status (200 on success), status_text is 'OK' or an error description, and "
                "body_or_saved_path is either the response body (string) or the path it was "
                "saved to, depending on whether save_response_to_file was given.",
        notes="This is included for completeness because the manual documents it as part of the "
              "same plugin, not because routine calibration automation needs it — this whole "
              "bridge already implements WinOLS's own documented ticket-file pattern for talking "
              "to something outside WinOLS; reach for this only for a genuine one-off outbound "
              "call, and always review what files/params are actually being sent before "
              "confirming.",
        default_timeout_s=30.0,
    ),
]

# Cross-check helper: the exact Lua global function names this catalog depends on (excluding
# the meta/composite pseudo-entries), used by tests / the SETUP checklist to confirm the Lua
# bridge's allowlist matches this file exactly.
REQUIRED_LUA_FUNCTIONS = sorted({
    t.lua_func for t in TOOLS
    if not t.lua_func.startswith("__")
})

TOOLS_BY_NAME = {t.name: t for t in TOOLS}


# ---------------------------------------------------------------------------------------
# Catalog-wide primer for the MCP client's model — surfaced once via the MCP `initialize`
# response's `instructions` field (see winols_mcp_server.py's main()), rather than repeated
# in every individual tool description. A model should read this once per session before its
# first mutating call.
# ---------------------------------------------------------------------------------------
SERVER_INSTRUCTIONS = """\
This server bridges you to a running WinOLS instance (ECU calibration hex/map editor) through \
WinOLS's own official "External Control" Lua automation plugin — not a general-purpose \
Windows-control interface. Every tool here maps to one specific, named WinOLS API function; \
nothing else on the machine is reachable through this server.

STATUS: this bridge was built directly from EVC's official manual and has NOT been validated \
against a live WinOLS instance yet. Treat every tool as unverified until confirmed against the \
WinOLS GUI — start with winols_ping and read-only tools, per SETUP.md's staged \
rollout checklist, before trusting any tool that writes data.

SAFETY MODEL: tools tagged [MUTATING ] change project state; those tagged risk=high additionally \
require an explicit confirm=true argument or the call is refused before anything is sent to \
WinOLS. That gate is a backstop, not a substitute for judgment — reviewing what a call will \
actually do, especially winols_project_set_at (the only tool that directly rewrites calibration \
bytes) and anything under the "cross-version" category (automatic offset-guessing import), \
remains on you.

STANDARD PRE-EXPORT CHECKLIST — run this before every winols_project_export /
winols_open_and_export, no exceptions:
  1. winols_project_apply_checksums   — recalculate anything pending
  2. winols_project_stat_checksums    — must return 0 (fully correct)
  3. winols_project_count_different_bytes(really_return_differences=true) — confirm the change
     count matches what you actually intended to edit, nothing more

TYPICAL WORKFLOW SHAPES:
  - Identify a project:  winols_find_projects / winols_find_projects2 -> winols_open_project_version
  - Read/inspect a table: winols_project_find_map or winols_project_find_bytes -> winols_project_get_at
                           -> winols_window_get_map_properties for its metadata
  - Edit a value:         winols_project_get_at (log before) -> winols_project_set_at (confirm=true)
                           -> winols_project_get_at (log after) -> pre-export checklist above
  - Cross-version port:   winols_project_find_similar_projects_sql -> (confirm anchors manually) ->
                           winols_project_import_from_ols or the higher-risk
                           winols_project_import_changes -> pre-export checklist, never skip it
  - Undo a bad edit:      winols_project_set_org (whole project, a range, or one address)
  - Finish a session:     winols_project_save -> winols_project_close (or winols_save_all ->
                           winols_close_all for everything at once)

CATEGORIES: meta, session, diagnostics, filesystem, project-search, project-lifecycle,
project-properties, import-export, delivery, checksums, elements, annotation, raw-data, search,
cross-version, maps, addressing, rights, quickfixes, version, window, network. See
README.md for the full catalog grouped by category with risk
tiers, and 04-tools-hardware/SETUP.md for setup and troubleshooting.

OUT OF SCOPE, ALWAYS: nothing in this repo's calibration-tuning scope extends to emissions-defeat \
systems (EGR/DPF/SCR/NOx-sensor tampering) — see 05-reference/03-scope-and-boundaries.md. This \
bridge is scope-neutral infrastructure exactly like the underlying WinOLS plugin; the boundary is \
enforced by what you choose to do with it, not by the tool surface itself.
"""
