#!/usr/bin/env python3
"""qt-mcp-probe setup: obtain a qtmcp Qt generic-plugin DLL that matches a target Qt build.

Qt validates a plugin's embedded build key (Qt major + compiler + arch + debug/release)
against the host's QLibraryInfo::build(), so the plugin MUST be built with the same Qt
toolchain and the same debug/release flavour as the target executable. This script:

  1. queries the Qt toolchain (qmake -query) the target was built with
  2. looks for a prebuilt DLL under prebuilt/<version>/<spec>/<debug|release>/ (or downloads
     it from QT_MCP_PREBUILT_URL if set)
  3. otherwise clones metorm/QtMcpEmbedded and builds only the plugin with that toolchain
  4. prints the absolute path of the resulting DLL on the last line

Usage:
  python qtmcp_setup.py --qmake <path/to/qmake> --debug|--release [--build-dir <dir>]
  python qtmcp_setup.py --qt-dir <Qt/5.15.2/msvc2019_64> --debug          # finds qmake inside
  python qtmcp_setup.py --detect                                        # prints what it can find, builds nothing

Cross-platform: Windows (qmake.exe, cmake generator Ninja), Linux/macOS (qmake).
"""
import argparse, json, os, re, shutil, subprocess, sys, urllib.request, zipfile, tarfile, io
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_DIR = HERE.parent
PREBUILT_DIR = SKILL_DIR / "prebuilt"
UPSTREAM = "https://github.com/metorm/QtMcpEmbedded"
# Prebuilt DLLs are attached to this skill's own GitHub releases, one zip per (qt, spec, flavour):
#   https://github.com/o3ku/qtmcp/releases/download/<tag>/qtmcp-<version>-<spec>-<flavour>.zip
# Override the base (self-hosted mirror, different tag) with QT_MCP_PREBUILT_URL.
RELEASE_BASE = "https://github.com/o3ku/qtmcp/releases/download"
RELEASE_TAG = os.environ.get("QT_MCP_PREBUILT_TAG", "prebuilt")
PREBUILT_URL = os.environ.get("QT_MCP_PREBUILT_URL", f"{RELEASE_BASE}/{RELEASE_TAG}")

# plugin file name per platform (Qt's LIBRARY_PREFIX/SUFFIX; Debug gets 'd' on Windows)
def plugin_names(flavour):
    if os.name == "nt":
        return [f"qtmcp{'d' if flavour == 'debug' else ''}.dll"]
    if sys.platform == "darwin":
        return ["libqtmcp.dylib", "libqtmcp_debug.dylib", "qtmcp.dylib"]
    return ["libqtmcp.so", "libqtmcp_debug.so"]


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        sys.stderr.write(f"$ {' '.join(str(c) for c in cmd)}\n{r.stdout}\n{r.stderr}\n")
        raise SystemExit(f"command failed: {cmd[0]}")
    return r.stdout.strip()


def qmake_query(qmake):
    keys = ["QT_VERSION", "QMAKE_XSPEC", "QT_INSTALL_PREFIX", "QT_INSTALL_PLUGINS", "QT_HOST_BINS", "QT_INSTALL_BINS"]
    out = {}
    for k in keys:
        try:
            out[k] = run([str(qmake), "-query", k])
        except SystemExit:
            out[k] = ""
    if out["QT_VERSION"] in ("", "**Unknown**"):
        raise SystemExit(f"{qmake} is not a qmake")
    return out


def find_qt_dirs():
    """Common install roots; returns list of qmake paths."""
    cands = []
    roots = []
    if os.name == "nt":
        roots += [Path("C:/Qt"), Path("D:/local/Qt5"), Path("D:/Qt")]
    else:
        roots += [Path.home() / "Qt", Path("/opt/Qt"), Path("/usr/lib/qt5"), Path("/usr/lib/x86_64-linux-gnu/qt5")]
    env = os.environ.get("QTDIR")
    if env:
        roots.insert(0, Path(env))
    exe = "qmake.exe" if os.name == "nt" else "qmake"
    for root in roots:
        if not root.exists():
            continue
        for pat in ["*/bin/" + exe, "bin/" + exe, "lib/qt5/bin/" + exe, "lib/x86_64-linux-gnu/qt5/bin/" + exe]:
            cands += [p for p in root.glob(pat) if "Tools" not in p.parts and "Examples" not in p.parts]
    # qmake on PATH
    w = shutil.which("qmake5") or shutil.which("qmake")
    if w:
        cands.insert(0, Path(w))
    seen, out = set(), []
    for c in cands:
        if c not in seen:
            seen.add(c); out.append(c)
    return out


def spec_token(q):
    """Normalise the toolchain identity used for the prebuilt folder name.
    e.g. win32-msvc + prefix containing msvc2019_64 -> 'msvc2019_64'; linux-g++ -> 'gcc_64'; macx-clang -> 'clang_64'."""
    ver, spec = q["QT_VERSION"], q.get("QMAKE_XSPEC", "")
    if os.name == "nt":
        m = re.search(r"(msvc20\d\d_\d+|mingw\d*|w64_mingw\d*)", q.get("QT_INSTALL_PREFIX", "").replace("\\", "/"), re.I)
        return m.group(1).lower() if m else spec.lower().replace("win32-", "")
    if sys.platform == "darwin":
        return "clang_64"
    return "gcc_64"


def detect_flavour_of_exe(exe: Path):
    """Best effort: a Debug Qt exe imports Qt5Cored.dll (Windows). On other platforms we can't tell -> ask."""
    if os.name == "nt" and exe.exists():
        data = exe.read_bytes()
        if b"Qt5Cored.dll" in data or b"Qt6Cored.dll" in data:
            return "debug"
        if b"Qt5Core.dll" in data or b"Qt6Core.dll" in data:
            return "release"
    return None


def prebuilt_path(version, spec, flavour):
    d = PREBUILT_DIR / version / spec / flavour
    for n in plugin_names(flavour):
        if (d / n).exists():
            return d / n
    return None


def download_prebuilt(version, spec, flavour):
    if not PREBUILT_URL:
        return None
    url = f"{PREBUILT_URL.rstrip('/')}/qtmcp-{version}-{spec}-{flavour}.zip"
    try:
        with urllib.request.urlopen(url, timeout=120) as r:
            blob = r.read()
    except Exception as e:
        sys.stderr.write(f"prebuilt download failed: {e}\n")
        return None
    d = PREBUILT_DIR / version / spec / flavour
    d.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for n in plugin_names(flavour):
            for member in z.namelist():
                if Path(member).name == n:
                    (d / n).write_bytes(z.read(member))
                    return d / n
    return None


def build(qmake, flavour, build_dir: Path, ref="HEAD"):
    src = build_dir / "src"
    if not (src / "CMakeLists.txt").exists():
        build_dir.mkdir(parents=True, exist_ok=True)
        run(["git", "clone", "--depth", "1", UPSTREAM, str(src)] + ([] if ref == "HEAD" else ["-b", ref]))
    b = build_dir / f"build-{flavour}"
    cfg = ["cmake", "-S", str(src), "-B", str(b), "-G", "Ninja",
           f"-DCMAKE_PREFIX_PATH={Path(qmake).parent.parent.as_posix()}",
           "-DQTMCP_BUILD_EXAMPLES=OFF", "-DQTMCP_BUILD_PLUGIN=ON",
           f"-DCMAKE_BUILD_TYPE={'Debug' if flavour == 'debug' else 'Release'}"]
    if shutil.which("ninja") is None:
        cfg[4:6] = []  # let cmake pick a generator; the DLL path below is generator-agnostic
    run(cfg)
    run(["cmake", "--build", str(b), "--config", "Debug" if flavour == "debug" else "Release", "--target", "qtmcp", "--parallel", "8"])
    for n in plugin_names(flavour):
        hits = [p for p in b.rglob(n) if p.is_file()]
        if hits:
            return hits[0]
    raise SystemExit("plugin built but not found under " + str(b))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qmake"), ap.add_argument("--qt-dir"), ap.add_argument("--exe")
    ap.add_argument("--debug", action="store_true"), ap.add_argument("--release", action="store_true")
    ap.add_argument("--build-dir"), ap.add_argument("--detect", action="store_true")
    ap.add_argument("--ref", default="HEAD", help="tag/branch/commit of metorm/QtMcpEmbedded to build")
    a = ap.parse_args()

    if a.detect:
        print(json.dumps({"qmake_candidates": [str(p) for p in find_qt_dirs()]}, indent=1))
        return

    qmake = None
    if a.qmake:
        qmake = Path(a.qmake)
    elif a.qt_dir:
        exe = "qmake.exe" if os.name == "nt" else "qmake"
        hits = list(Path(a.qt_dir).glob("bin/" + exe)) or list(Path(a.qt_dir).glob("*/bin/" + exe))
        qmake = hits[0] if hits else None
    else:
        cands = find_qt_dirs()
        if len(cands) == 1:
            qmake = cands[0]
        elif cands:
            raise SystemExit("several Qt installations found, pass --qmake:\n  " + "\n  ".join(map(str, cands)))
    if not qmake or not Path(qmake).exists():
        raise SystemExit("qmake not found; pass --qmake <path> (e.g. C:/Qt/5.15.2/msvc2019_64/bin/qmake.exe)")

    flavour = "debug" if a.debug else "release" if a.release else None
    if flavour is None and a.exe:
        flavour = detect_flavour_of_exe(Path(a.exe)) or None
    if flavour is None:
        raise SystemExit("pass --debug or --release (the plugin's build type must match the target exe)")

    q = qmake_query(qmake)
    version, spec = q["QT_VERSION"], spec_token(q)
    print(f"[qtmcp] Qt {version}  spec={spec}  flavour={flavour}  qmake={qmake}", file=sys.stderr)

    dll = prebuilt_path(version, spec, flavour)
    src = "prebuilt-cache"
    if dll is None:
        dll = download_prebuilt(version, spec, flavour); src = "download"
    if dll is None:
        bd = Path(a.build_dir) if a.build_dir else (Path.home() / ".cache" / "qtmcp-probe" / f"{version}-{spec}")
        dll = build(qmake, flavour, bd, a.ref); src = "built"
    print(f"[qtmcp] {src}: {dll}", file=sys.stderr)
    print(str(dll))  # last line = machine-readable result


if __name__ == "__main__":
    main()
