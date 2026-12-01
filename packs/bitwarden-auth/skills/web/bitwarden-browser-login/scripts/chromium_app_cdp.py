#!/usr/bin/env python3
"""Drive a Chromium/Electron desktop app over CDP (account signup inside an app).

Prereqs: the app started as
  <App>.app/Contents/MacOS/<App> --remote-debugging-port=9333     (macOS)
  <app-binary> --remote-debugging-port=9333                         (Linux)
and `websocket-client` importable by the python3 that runs this file (pip install websocket-client).

Usage:
  python3 chromium_app_cdp.py list [--port 9333]
  python3 chromium_app_cdp.py eval '<js>'          [--match SUBSTR] [--port 9333]
  python3 chromium_app_cdp.py eval-file /tmp/s.js  [--match SUBSTR] [--port 9333]
  python3 chromium_app_cdp.py type '<selector>' '<text>' [--match SUBSTR] [--port 9333]
  python3 chromium_app_cdp.py type '<selector>' --from-env NAME [--match SUBSTR] [--port 9333]

`type --from-env NAME` types the value of environment variable NAME, so a secret or code can come
from `bwx run --env NAME=<item>[:field] -- python3 chromium_app_cdp.py type ...` without ever being
on the command line. `type` reports only whether the field took the text, never the text.

--match filters page targets by URL or title substring (e.g. 'onboarding', 'main.html').
Prefer eval-file for any snippet containing quotes: shell quoting mangles inline JS.
Handshake 403 ("Rejected ... from the http://127.0.0.1:<port> origin") is handled by
suppress_origin=True below; the other fix is --remote-allow-origins=* on the app.
"""
import json
import os
import sys
import time
import urllib.request

import websocket


def arg(flag, default=None):
    return sys.argv[sys.argv.index(flag) + 1] if flag in sys.argv else default


PORT = int(arg("--port", 9333))


def targets():
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list", timeout=10) as r:
        return json.load(r)


def pick(match):
    pages = [t for t in targets() if t.get("type") == "page"]
    if match:
        pages = [t for t in pages
                 if match in (t.get("url") or "") or match in (t.get("title") or "")]
    return pages[0] if pages else None


def session(match):
    t = pick(match)
    if not t:
        print("no page target matches; available:")
        for x in targets():
            print(" ", x.get("type"), "|", x.get("title"), "|", (x.get("url") or "")[:100])
        raise SystemExit(2)
    ws = websocket.create_connection(t["webSocketDebuggerUrl"], timeout=30,
                                     suppress_origin=True)
    state = {"id": 0, "ws": ws}

    def send(method, params=None):
        state["id"] += 1
        ws.send(json.dumps({"id": state["id"], "method": method, "params": params or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("id") == state["id"]:
                return msg

    return ws, send


def evaluate(send, expr):
    res = send("Runtime.evaluate", {
        "expression": expr, "awaitPromise": True, "returnByValue": True, "userGesture": True})
    result = res.get("result", {})
    if "exceptionDetails" in result:
        return {"error": result["exceptionDetails"].get("text"),
                "detail": str(result["exceptionDetails"])[:400]}
    return result.get("result", {}).get("value", result)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "list":
        for t in targets():
            print(t.get("type"), "|", t.get("title"), "|", (t.get("url") or "")[:110])
        return

    match = arg("--match")
    ws, send = session(match)
    try:
        if cmd == "eval":
            print(json.dumps(evaluate(send, sys.argv[2]), indent=2, ensure_ascii=False))
        elif cmd == "eval-file":
            print(json.dumps(evaluate(send, open(sys.argv[2]).read()), indent=2, ensure_ascii=False))
        elif cmd == "type":
            sel = sys.argv[2]
            text = os.environ.get(arg("--from-env"), "") if "--from-env" in sys.argv else sys.argv[3]
            if not text:
                raise SystemExit("nothing to type: --from-env names an empty or unset variable")
            send("Runtime.evaluate", {"expression": f"document.querySelector({json.dumps(sel)}).focus()",
                                      "userGesture": True})
            send("Input.insertText", {"text": text})
            time.sleep(0.4)
            val = evaluate(send, f"document.querySelector({json.dumps(sel)}).value")
            print(json.dumps({"filled": val == text, "length": len(val) if isinstance(val, str) else None}))
        else:
            print("unknown command", cmd)
    finally:
        ws.close()


main()
