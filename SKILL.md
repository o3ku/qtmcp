---
name: qt-mcp-probe
description: >-
  Drive a running Qt Widgets application (any Qt 5.15+/6 build, Windows/Linux/macOS) through
  the QtMcpEmbedded MCP probe, as a development-time diagnostic: login, click by objectName,
  read QTreeView/QTableView rows, open context menus, trigger QActions, read modal popups,
  set properties, invoke slots, screenshot. Use when the user asks to 验收 / 真机 / 点一下 /
  看看面板 / 驱动客户端 / 自动操作 Qt 程序, or when UIA/coordinate-clicking cannot see
  tree rows or open Qt menus. Installs a plugin DLL + ini next to the target exe; the target
  project's source is NEVER modified; always removes them when done so nothing ships.
license: MIT
compatibility: pi, Claude Code, Codex, any agent with a shell and Python 3.8+
---

# Qt MCP Probe (development-time Qt app driver)

Embeds nothing. QtMcpEmbedded (Apache-2.0, https://github.com/metorm/QtMcpEmbedded) ships a
**Qt generic plugin** (`qtmcp`). Drop the DLL in `<exeDir>/plugins/generic/` plus a
`<exeDir>/qtmcp.ini`, launch the app with `QT_QPA_GENERIC_PLUGINS=qtmcp`, and the running
process serves MCP on `127.0.0.1:<port>/mcp` with 21 `qt_*` tools. The target executable and
its repository are not touched; when the investigation ends the DLL and ini are deleted.

**Hard constraint**: Qt rejects a plugin whose build key (Qt version + compiler + arch +
debug/release) differs from the host's. So the DLL must come from **the same Qt toolchain and
the same debug/release flavour** as the target exe. Everything below is built around that.

## When to use / not use

- Use for: acceptance checks that need the real process (login flow, page tree, property panel,
  context menus, modal dialogs), reproducing a UI bug while reading the app's own log, driving
  a dialog the user describes but you cannot see (model without vision).
- Do **not** use for static code review (this is a runtime probe; static review needs a separate skill, if installed), for pixel-level visual checks
  (the probe returns screenshots but a text-only model cannot read them), or to leave the
  probe installed in anything that gets packaged.

## Procedure (always in this order)

### 0. Locate the target and its Qt

```
TARGET = <path/to/App.exe|app>                      # ask the user if not obvious
QMAKE  = <path/to/qmake>  (same Qt the target was built with)
```

Find candidates: `python scripts/qtmcp_setup.py --detect` (scans C:/Qt, D:/local/Qt5, ~/Qt,
/opt/Qt, /usr/lib/qt5, $QTDIR, PATH). If the project has `CMakePresets.json` / `CMakeCache.txt`,
prefer the `Qt5_DIR` / `CMAKE_PREFIX_PATH` recorded there — it is the toolchain the exe was
actually built with. Still ambiguous → **ask the user for qmake**, do not guess.

Debug or release: pass `--exe <TARGET>` to `qtmcp_setup.py` and it detects on Windows
(Debug Qt exes import `Qt5Cored.dll`). On Linux/macOS ask or infer from the build dir.

### 1. Get a matching DLL (two-step, per the user's rule)

```
python scripts/qtmcp_setup.py --qmake <QMAKE> --exe <TARGET>        # prints the DLL path on the last line
```

1. **Same Qt as a prebuilt** → downloaded from this skill's release
   (`https://github.com/o3ku/qtmcp/releases/download/prebuilt/qtmcp-<version>-<spec>-<flavour>.zip`,
   cached under `prebuilt/<version>/<spec>/<debug|release>/`). Takes a second, no toolchain
   needed. Override with `QT_MCP_PREBUILT_URL` (base) / `QT_MCP_PREBUILT_TAG` (tag).
   Publish a new flavour: build it (step 2), zip the plugin file as that name, attach to the release.
2. **Otherwise** → the script clones metorm/QtMcpEmbedded into `~/.cache/qtmcp-probe/<ver>-<spec>/src`
   and builds **only the `qtmcp` plugin target** with that qmake (`-G Ninja -DQTMCP_BUILD_EXAMPLES=OFF`,
   Debug or Release to match). Requires `git`, `cmake`, `ninja`, and the compiler the Qt was
   built with (MSVC for msvc* specs — run from a "x64 Native Tools" shell or after
   `vcvars64.bat`; on Linux/macOS the system compiler). Pin a known-good upstream with
   `--ref <tag|sha>` if HEAD breaks.

Never mix: a Release DLL in a Debug exe fails with "Cannot mix debug and release libraries";
a different compiler/version fails with "uses incompatible Qt library" — both show up in the
app's stderr / `last-run.log`, the port simply never opens.

### 2. Install next to the exe

```
python scripts/qtmcp.py install --exe <TARGET> --dll <DLL> [--port 9142] [--instructions "..."]
```

Creates `<exeDir>/plugins/generic/qtmcp[d].dll` (or `libqtmcp*.so/.dylib`) and
`<exeDir>/qtmcp.ini` (`[QtMcp] enabled=true host=127.0.0.1 port=…`). `--instructions` lands in
the probe's `initialize` response — put app-specific hints there (objectNames, flows).

Record what was installed (the command prints it). This is the cleanup list.

### 3. Launch with the probe active

```
python scripts/qtmcp.py run --exe <TARGET> [--port 9142] [--args <app args>]
```

Sets `QT_QPA_GENERIC_PLUGINS=qtmcp` + `QT_MCP_PROBE=1` + `QT_MCP_PORT`, starts the app in its
own directory, waits until the port opens (≤15 s), prints pid/url. Log: `last-run.log`.
If the port never opens: read `last-run.log` — "no Qt platform plugin" means the Qt deployment
next to the exe lacks the platform DLL for this flavour (Debug needs `qwindowsd.dll`);
"incompatible Qt library" means step 1 produced the wrong DLL.

Three gates are intentional: DLL present + Qt asked to load generic plugins + probe enabled.
Any one missing → the app runs stock.

### 4. Drive it

```
python scripts/qtmcp.py list                                    # 21 tools with schemas
python scripts/qtmcp.py call qt_snapshot  '{"ref":"w1"}'        # widget tree with refs, objectNames, text, [hidden]/[disabled]
python scripts/qtmcp.py call qt_find_widget '{"object_name":"btnLogin"}'
python scripts/qtmcp.py call qt_get_text   '{"ref":"<tree>"}'   # item views: model text, rows \n, cols \t
python scripts/qtmcp.py call qt_click      '{"ref":"<tree>","item_text":"all_controls","button":"right"}'
python scripts/qtmcp.py call qt_active_popup '{}'                # modal/popup: ref, title, text, buttons, actions
python scripts/qtmcp.py call qt_trigger_action '{"ref":"<menu>","action_text":"编辑"}'
python scripts/qtmcp.py call qt_widget_details '{"ref":"<ref>"}' # all Qt properties + QAction list
python scripts/qtmcp.py call qt_wait_for    '{"condition":"window_count_changed","value":2}'
```

Rules that matter (from the probe's own `instructions`):
- Action tools (`qt_click/qt_type_text/qt_key_press/qt_trigger_action`) **post** events and return
  immediately. `ok:true` means "event posted". Confirm with `qt_wait_for` / `qt_get_text` /
  a property read — never a fixed sleep.
- Everything runs on the app's GUI thread; a long synchronous operation makes calls queue.
- Prefer **objectName** (`qt_find_widget object_name=…`) over refs: refs (`w12`) are per
  snapshot generation and get re-bound; objectNames are stable across runs.
- For item views use `row/col` or `item_text` (auto-expands parents, scrolls into view).
  `dumpViewText` on a `QTableView` wrongly recurses columns as children (upstream bug) — read
  the first line per row.
- `qt_object_tree` defaults to `max_depth=10`; docked panels sit ~18 levels deep — pass `root_ref`.
- Protocol: streamable HTTP, `POST /mcp`, `mcp-session-id` header; echo back the
  `protocolVersion` returned by `initialize` (the client does this). A new app process ⇒ delete
  the cached session (`~/.cache/qtmcp-probe/mcp_session.txt`; `qtmcp.py call` does it).

Multi-step flows: write a short Python script that imports `client/mcp.py` (`call()`,
`rpc()`), like `examples/login_monitorclient.py` in this skill.

### 5. Stop and clean up — **never skip**

```
taskkill /F /IM <App>.exe            # or pkill; or close via qt_trigger_action on the window's close button
python scripts/qtmcp.py remove --exe <TARGET>
```

Removes the DLL, the ini, and the now-empty `plugins/generic/` and `plugins/` dirs it created
(only if empty — an app that already had a `plugins/` dir keeps it). Prints `"clean": true`.
Then verify: `python scripts/qtmcp.py status --exe <TARGET>` → `probe not installed`, and if
the exe dir is inside a git repo, `git status` must not list `qtmcp.ini` or `plugins/generic/`
(they normally sit in an ignored build dir; if the exe dir is tracked, remove before any commit).

**Do this as soon as the question is answered**, not "later". If the session is interrupted,
the next run of step 2 overwrites and step 5 still finds everything by name.

## What this skill does NOT do

- Does not modify the target's CMake, source, or git state. If you find yourself editing the
  project to make the probe work, stop — the plugin form needs no project changes.
- Does not ship: `prebuilt/` is a local cache of DLLs, `last-run.*` are scratch.
- Does not read screenshots (text-only model). Pixel checks: compare PNGs numerically
  (`PIL`/`zlib`) or ask the user to look.

## Files

- `scripts/qtmcp_setup.py` — find Qt, pick/build the matching DLL
- `scripts/qtmcp.py` — install / status / run / call / list / remove
- `client/mcp.py` — minimal MCP client (streamable HTTP), importable
- `examples/login_monitorclient.py` — reference flow for KJZ-MCS MonitorClient
- `prebuilt/<ver>/<spec>/<flavour>/` — local DLL cache (not committed anywhere)
