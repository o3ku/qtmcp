"""Reference flow: KJZ-MCS MonitorClient — login, pick satellite, read the page tree.

Run after `scripts/qtmcp.py run --exe <MonitorClient.exe>`:
    python examples/login_monitorclient.py            (uses QT_MCP_URL / default 127.0.0.1:9142)
Prints the page tree text on success. Adjust objectNames for other apps — discover them with
`qt_snapshot` on the login window (`qt_list_windows` → ref).
"""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "client"))
import mcp  # noqa: E402

PASSWORD = os.environ.get("MC_PASSWORD", "super")
SATELLITE = os.environ.get("MC_SATELLITE", "TGTH0001")


def find(**q):
    r = mcp.call("qt_find_widget", q) or {}
    return (r.get("widgets") or [None])[0]


def wait_widget(object_name, timeout=20.0):
    """Poll qt_find_widget instead of sleeping a fixed time (action tools only post events)."""
    end = time.time() + timeout
    while time.time() < end:
        w = find(object_name=object_name)
        if w:
            return w
        time.sleep(0.3)
    raise SystemExit(f"widget {object_name!r} never appeared")


def windows(timeout=15.0):
    """The port opens before the first window exists — poll until one does."""
    end = time.time() + timeout
    last = None
    while time.time() < end:
        r = mcp.call("qt_list_windows")
        last = r
        win = (r or {}).get("windows") if isinstance(r, dict) else None
        if win:
            return win
        time.sleep(0.3)
    raise SystemExit(f"no top-level window appeared; last qt_list_windows = {last!r}")


def main():
    win = windows()
    print("windows:", [(w["class"], w["ref"]) for w in win])
    if any(w["class"] == "MonitorMainWindow" for w in win) and not any(w["class"] == "SignInDialog" for w in win):
        print("already logged in"); return tree()

    pw = wait_widget("passwordLe")
    mcp.call("qt_type_text", {"ref": pw["ref"], "text": PASSWORD})
    time.sleep(0.4)  # let the button's enabled state update
    mcp.call("qt_click", {"ref": wait_widget("btnLogin")["ref"]})

    table = wait_widget("SatelliteSelect_tableView_")
    mcp.call("qt_click", {"ref": table["ref"], "item_text": SATELLITE})
    time.sleep(0.4)
    mcp.call("qt_click", {"ref": wait_widget("btnSelect")["ref"]})
    wait_widget("MonitorMainWindow")
    time.sleep(2)  # page tree is fetched after the main window shows
    tree()


def tree():
    t = find(class_name="QTreeView")
    if not t:
        raise SystemExit("no QTreeView visible")
    r = mcp.call("qt_get_text", {"ref": t["ref"]}) or {}
    print("page tree:\n" + (r.get("text") or "").replace("\n", " | "))


if __name__ == "__main__":
    main()
