# qtmcp — drive a running Qt app through MCP (development-time probe)

A [pi](https://github.com/earendil-works/pi) / Claude Code / Codex **skill** that lets an agent
operate a real Qt Widgets application — login, click by objectName, read `QTreeView` rows,
open context menus, trigger `QAction`s, read modal dialogs, set properties, invoke slots —
using [metorm/QtMcpEmbedded](https://github.com/metorm/QtMcpEmbedded) (Apache-2.0) as a
**Qt generic plugin**.

It fills the gaps of OS-level accessibility (UIA on Qt5 sees buttons and table cells but not
tree rows, and cannot open Qt context menus), and works for text-only models: everything is
object names, model text and properties, never screenshots.

**Nothing in the target project is modified.** The skill drops `qtmcp[d].dll` + `qtmcp.ini`
next to the target executable for the duration of an investigation and deletes them when done.

## Install as a pi skill

```
git clone https://github.com/o3ku/qtmcp.git ~/.agents/skills/qt-mcp-probe
```

(that is the only install step; the `SKILL.md` front matter is picked up automatically)

## Usage (what the agent does when you say "验收 / 真机 / 点一下 / 看看面板")

```
python scripts/qtmcp_setup.py --detect                                   # find Qt installs
python scripts/qtmcp_setup.py --qmake <qmake> --exe <App.exe>            # → matching DLL path (prebuilt or built)
python scripts/qtmcp.py install --exe <App.exe> --dll <dll>              # <exeDir>/plugins/generic/ + qtmcp.ini
python scripts/qtmcp.py run    --exe <App.exe>                           # launch with the probe active → 127.0.0.1:9142/mcp
python scripts/qtmcp.py list                                             # 21 qt_* tools
python scripts/qtmcp.py call qt_snapshot '{"ref":"w1"}'
python examples/login_monitorclient.py                                   # reference flow
python scripts/qtmcp.py remove --exe <App.exe>                           # MUST: delete dll + ini, verify clean
```

## Why the two-step DLL lookup

Qt validates a plugin's embedded **build key** (Qt version + compiler + arch + debug/release)
against the host's `QLibraryInfo::build()`. A plugin built with another Qt, another compiler,
or the other flavour is refused ("uses incompatible Qt library" / "cannot mix debug and release
libraries"). So:

1. same Qt as a published prebuilt → download from the
   [`prebuilt` release](https://github.com/o3ku/qtmcp/releases/tag/prebuilt)
   (`qtmcp-<version>-<spec>-<flavour>.zip`), cached under `prebuilt/`;
2. otherwise → the script clones the upstream and builds **only the `qtmcp` plugin target**
   with the qmake you point it at (`--qmake`), Debug or Release to match the target exe.

Publishing a new flavour: build it, zip the plugin file as `qtmcp-<version>-<spec>-<flavour>.zip`,
attach to the release.

## Contents

| path | purpose |
|---|---|
| `SKILL.md` | when/how to use, the 5-step procedure, pitfalls, cleanup rule |
| `scripts/qtmcp_setup.py` | find Qt → prebuilt / download / build the matching DLL |
| `scripts/qtmcp.py` | `install` / `status` / `run` / `call` / `list` / `remove` |
| `client/mcp.py` | minimal MCP client (streamable HTTP), importable |
| `examples/login_monitorclient.py` | reference multi-step flow |
| `prebuilt/` | local DLL cache, populated on demand (git-ignored) |

## License

Skill code: MIT. QtMcpEmbedded: Apache-2.0 (see `LICENSE-QtMcpEmbedded-APACHE-2.0.txt`).
