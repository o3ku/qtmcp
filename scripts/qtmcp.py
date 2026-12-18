#!/usr/bin/env python3
"""qt-mcp-probe install / remove: place (or remove) the qtmcp plugin DLL + qtmcp.ini next to a target Qt executable.

Layout it produces (Qt's default plugin search path is <exeDir>/plugins/<category>/):
    <exeDir>/plugins/generic/qtmcp[d].dll        (Windows)  | libqtmcp.so / .dylib (others)
    <exeDir>/qtmcp.ini                            [QtMcp] enabled=true host=127.0.0.1 port=9142

The ini alone is NOT enough: Qt only loads a generic plugin when asked, so the app must be
launched with QT_QPA_GENERIC_PLUGINS=qtmcp (or -plugin qtmcp). `qtmcp.py run` does that.

Usage:
  python qtmcp.py install  --exe <path/to/App.exe> --dll <path/to/qtmcp[d].dll> [--port 9142] [--instructions "..."]
  python qtmcp.py status   --exe <path/to/App.exe>
  python qtmcp.py run      --exe <path/to/App.exe> [--port 9142] [--args ...]     # launch with the env vars set
  python qtmcp.py remove   --exe <path/to/App.exe>                                 # deletes dll + ini, prints what was removed
  python qtmcp.py call     <tool> ['<json>']                                       # MCP call to 127.0.0.1:<port>/mcp
  python qtmcp.py list                                                            # list tools
"""
import argparse, json, os, shutil, subprocess, sys, time, socket
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "client"))
import mcp as mcp_client  # noqa: E402

PLUGIN_DIR = Path("plugins") / "generic"


def exe_dir(exe: Path) -> Path:
    exe = exe.resolve()
    if not exe.exists():
        raise SystemExit(f"executable not found: {exe}")
    return exe.parent


def plugin_file_names():
    if os.name == "nt":
        return ["qtmcpd.dll", "qtmcp.dll"]
    if sys.platform == "darwin":
        return ["libqtmcp.dylib", "libqtmcp_debug.dylib"]
    return ["libqtmcp.so", "libqtmcp_debug.so"]


def installed(exe: Path):
    d = exe_dir(exe)
    dlls = [p for n in plugin_file_names() for p in [d / PLUGIN_DIR / n] if p.exists()]
    ini = d / "qtmcp.ini"
    return dlls, (ini if ini.exists() else None)


def cmd_install(a):
    d = exe_dir(Path(a.exe))
    src = Path(a.dll).resolve()
    if not src.exists():
        raise SystemExit(f"dll not found: {src}")
    (d / PLUGIN_DIR).mkdir(parents=True, exist_ok=True)
    dst = d / PLUGIN_DIR / src.name
    shutil.copy2(src, dst)
    ini = d / "qtmcp.ini"
    ini.write_text(
        "[QtMcp]\n"
        "enabled=true\n"
        f"host={a.host}\n"
        f"port={a.port}\n"
        + (f"instructions={a.instructions}\n" if a.instructions else ""),
        encoding="utf-8")
    print(json.dumps({"installed": [str(dst), str(ini)],
                      "launch_with": f"QT_QPA_GENERIC_PLUGINS=qtmcp  {Path(a.exe).name}", "port": a.port}, ensure_ascii=False, indent=1))


def cmd_status(a):
    dlls, ini = installed(Path(a.exe))
    print(json.dumps({"exe_dir": str(exe_dir(Path(a.exe))), "plugin_dlls": [str(p) for p in dlls],
                      "ini": str(ini) if ini else None,
                      "note": "dll+ini present => probe active once launched with QT_QPA_GENERIC_PLUGINS=qtmcp" if dlls else "probe not installed"},
                     ensure_ascii=False, indent=1))


def cmd_remove(a):
    d = exe_dir(Path(a.exe))
    removed = []
    for n in plugin_file_names():
        p = d / PLUGIN_DIR / n
        if p.exists():
            p.unlink(); removed.append(str(p))
    ini = d / "qtmcp.ini"
    if ini.exists():
        ini.unlink(); removed.append(str(ini))
    g = d / PLUGIN_DIR
    try:
        if g.exists() and not any(g.iterdir()):
            g.rmdir(); removed.append(str(g) + "/")
        pl = d / "plugins"
        if pl.exists() and not any(pl.iterdir()):
            pl.rmdir(); removed.append(str(pl) + "/")
    except OSError:
        pass
    print(json.dumps({"removed": removed, "clean": not installed(Path(a.exe))[0]}, indent=1))


def cmd_run(a):
    exe = Path(a.exe).resolve()
    dlls, _ = installed(exe)
    if not dlls:
        raise SystemExit("probe not installed; run install first")
    env = dict(os.environ)
    env["QT_QPA_GENERIC_PLUGINS"] = "qtmcp"
    env["QT_MCP_PROBE"] = "1"
    env["QT_MCP_PORT"] = str(a.port)
    sf = Path(mcp_client.SESSION_FILE)          # new process => new MCP session; drop the cached id
    if sf.exists():
        sf.unlink()
    out = open(HERE.parent / "last-run.log", "w", encoding="utf-8")
    p = subprocess.Popen([str(exe)] + (a.args or []), cwd=str(exe.parent), env=env, stdout=out, stderr=subprocess.STDOUT)
    (HERE.parent / "last-run.pid").write_text(str(p.pid))
    for _ in range(30):
        time.sleep(0.5)
        s = socket.socket(); s.settimeout(0.3)
        try:
            s.connect(("127.0.0.1", a.port)); s.close()
            print(json.dumps({"pid": p.pid, "port": a.port, "mcp": f"http://127.0.0.1:{a.port}/mcp"}, indent=1))
            return
        except OSError:
            if p.poll() is not None:
                raise SystemExit(f"app exited early (code {p.returncode}); see {HERE.parent/'last-run.log'}")
    raise SystemExit("port did not open; is the DLL built against this app's Qt (same version/compiler/debug-release)? see last-run.log")


def _with_port(a):
    os.environ["QT_MCP_URL"] = f"http://127.0.0.1:{int(a.port)}/mcp"
    mcp_client.URL = os.environ["QT_MCP_URL"]
    sf = Path(mcp_client.SESSION_FILE)
    if sf.exists():
        sf.unlink()  # a new process => new session


def cmd_call(a):
    _with_port(a)
    args = json.loads(a.args) if a.args else {}
    print(json.dumps(mcp_client.call(a.tool, args), ensure_ascii=False, indent=1))


def cmd_list(a):
    _with_port(a)
    d = mcp_client.rpc("tools/list")
    for t in d["result"]["tools"]:
        print("-", t["name"], "—", (t.get("description") or "")[:100])


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in [("install", cmd_install), ("status", cmd_status), ("remove", cmd_remove), ("run", cmd_run)]:
        s = sub.add_parser(name); s.set_defaults(fn=fn)
        s.add_argument("--exe", required=True)
        if name == "install":
            s.add_argument("--dll", required=True); s.add_argument("--port", default="9142", type=int); s.add_argument("--host", default="127.0.0.1"); s.add_argument("--instructions", default="")
        if name in ("run",):
            s.add_argument("--port", default="9142", type=int); s.add_argument("--args", nargs=argparse.REMAINDER)
    for name, fn in [("call", cmd_call), ("list", cmd_list)]:
        s = sub.add_parser(name); s.set_defaults(fn=fn); s.add_argument("--port", default="9142", type=int)
        if name == "call":
            s.add_argument("tool"); s.add_argument("args", nargs="?")
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
