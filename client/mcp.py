"""Minimal MCP client for the QtMcpEmbedded probe (streamable HTTP, JSON-RPC over POST /mcp).
usage: python mcp.py list
       python mcp.py call <tool> ['<json-args>']
Env: QT_MCP_URL (default http://127.0.0.1:9142/mcp)
"""
import json, sys, os, io, urllib.request, urllib.error
from pathlib import Path
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

URL = os.environ.get("QT_MCP_URL", "http://127.0.0.1:9142/mcp")  # scripts/qtmcp.py overrides per --port
SESSION_FILE = os.path.join(os.environ.get("QT_MCP_CACHE", os.path.join(os.path.expanduser("~"), ".cache", "qtmcp-probe")), "mcp_session.txt")
os.makedirs(os.path.dirname(SESSION_FILE), exist_ok=True)
PROTO_FILE = SESSION_FILE + ".proto"


def post(body, session=None):
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json, text/event-stream")
    pv = open(PROTO_FILE).read().strip() if os.path.exists(PROTO_FILE) else ""
    if pv:
        req.add_header("mcp-protocol-version", pv)
    if session:
        req.add_header("mcp-session-id", session)
    try:
        r = urllib.request.urlopen(req, timeout=120)
    except urllib.error.HTTPError as e:
        r = e
    with r:
        sid = r.headers.get("mcp-session-id")
        raw = r.read().decode("utf-8", "replace")
        ctype = r.headers.get("Content-Type", "")
        status = r.status
    data = None
    if "text/event-stream" in ctype:
        for line in raw.splitlines():
            if line.startswith("data:"):
                data = json.loads(line[5:].strip()); break
    elif raw.strip():
        try:
            data = json.loads(raw)
        except Exception:
            data = {"__raw__": raw[:500], "__status__": status}
    if status >= 400 and data is None:
        raise RuntimeError(f"HTTP {status}: {raw[:200]}")
    return sid, data


def session():
    if os.path.exists(SESSION_FILE):
        return open(SESSION_FILE).read().strip()
    sid, d = post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                   "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                              "clientInfo": {"name": "pi-mcp", "version": "0"}}})
    if sid:
        open(SESSION_FILE, "w").write(sid)
        open(PROTO_FILE, "w").write((d or {}).get("result", {}).get("protocolVersion", ""))
    try:
        post({"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
    except Exception:
        pass
    return sid


def rpc(method, params=None, _id=2):
    body = {"jsonrpc": "2.0", "id": _id, "method": method}
    if params is not None:
        body["params"] = params
    sid = session()
    _, data = post(body, sid)
    if isinstance(data, dict) and "Missing or invalid Mcp-Session-Id" in json.dumps(data.get("error", "")):
        # the app was restarted under us: the cached session id is dead, initialise again
        Path(SESSION_FILE).unlink(missing_ok=True)
        _, data = post(body, session())
    return data


def call(tool, args=None):
    d = rpc("tools/call", {"name": tool, "arguments": args or {}}, _id=abs(hash(tool)) % 10000)
    if d is None:
        return None
    if "error" in d:
        return {"__error__": d["error"]}
    res = d.get("result", {})
    out = []
    for c in res.get("content", []):
        if c.get("type") == "text":
            t = c["text"]
            try:
                t = json.loads(t)
            except Exception:
                pass
            out.append(t)
    r = out[0] if len(out) == 1 else out
    if res.get("isError"):
        return {"__tool_error__": r}
    return r


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "list":
        d = rpc("tools/list")
        for t in d["result"]["tools"]:
            print("-", t["name"], "—", (t.get("description") or "")[:110])
    elif cmd == "call":
        args = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}
        print(json.dumps(call(sys.argv[2], args), ensure_ascii=False, indent=1))
