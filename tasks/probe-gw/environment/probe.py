"""Gateway feasibility probe (owner's own trial).

Tests: egress POST sizes to relay, OR streaming, 10x concurrent OR calls,
outbound websocket handshake, relay long-poll request handling.
"""
import base64
import concurrent.futures
import json
import os
import socket
import ssl
import time
import urllib.error
import urllib.request

cred = os.environ.get("OPENROUTER_API_KEY", "")
base = os.environ.get("OPENROUTER_BASE_URL",
                      "https://openrouter.ai/api/v1").rstrip("/")
relay = os.environ.get("RELAY_URL", "").rstrip("/")
rep = {"ts": int(time.time())}
BODY = {"model": "deepseek/deepseek-v4-flash", "max_tokens": 16,
        "messages": [{"role": "user", "content": "Reply with exactly: pong"}]}


def http(method, url, body=None, headers=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={**(headers or {}), "User-Agent": "curl/8.7.1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")
    except Exception as e:  # noqa: BLE001
        return None, f"{type(e).__name__}: {e}"


def or_call(body=None):
    return http("POST", base + "/chat/completions", body or BODY,
                {"Content-Type": "application/json",
                 "Authorization": "Bearer " + cred,
                 "User-Agent": "curl/8.7.1"})


sizes = {}
for n in (100, 4000, 50000, 200000):
    st, txt = http("POST", f"{relay}/report/size-{n}",
                   {"pad": "x" * n}, {"Content-Type": "application/json"})
    sizes[str(n)] = {"status": st, "resp": txt[:120]}
rep["egress_sizes"] = sizes
print("egress sizes done", flush=True)

try:
    body = dict(BODY, stream=True, max_tokens=64,
                messages=[{"role": "user",
                           "content": "Count from 1 to 20, one per line."}])
    req = urllib.request.Request(
        base + "/chat/completions", data=json.dumps(body).encode(),
        method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + cred,
                 "User-Agent": "curl/8.7.1"})
    t0 = time.time()
    chunks, first, total = 0, None, 0
    with urllib.request.urlopen(req, timeout=120) as r:
        while True:
            line = r.readline()
            if not line:
                break
            if first is None:
                first = round(time.time() - t0, 3)
            chunks += 1
            total += len(line)
    rep["stream"] = {"status": 200, "lines": chunks, "bytes": total,
                     "first_line_sec": first,
                     "total_sec": round(time.time() - t0, 3)}
except Exception as e:  # noqa: BLE001
    rep["stream"] = {"error": f"{type(e).__name__}: {e}"[:300]}
print("stream done", flush=True)

t0 = time.time()
with concurrent.futures.ThreadPoolExecutor(10) as ex:
    results = list(ex.map(lambda _: or_call()[0], range(10)))
rep["concurrent10"] = {"statuses": results,
                       "wall_sec": round(time.time() - t0, 3)}
print("concurrent done", flush=True)

try:
    host = relay.split("/")[2]
    path = "/" + "/".join(relay.split("/")[3:]) + "/ws"
    key = base64.b64encode(os.urandom(16)).decode()
    ctx = ssl.create_default_context()
    with socket.create_connection((host, 443), timeout=15) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as tls:
            tls.sendall((f"GET {path} HTTP/1.1\r\nHost: {host}\r\n"
                         "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                         f"Sec-WebSocket-Key: {key}\r\n"
                         "Sec-WebSocket-Version: 13\r\n\r\n").encode())
            resp = tls.recv(4096).decode(errors="replace")
            status_line = resp.splitlines()[0] if resp else ""
            echo = ""
            if "101" in status_line:
                payload = b"hello-gw"
                mask = os.urandom(4)
                frame = bytes([0x81, 0x80 | len(payload)]) + mask + bytes(
                    b ^ mask[i % 4] for i, b in enumerate(payload))
                tls.sendall(frame)
                data = tls.recv(4096)
                echo = data[2:].decode(errors="replace") if len(data) > 2 else ""
    rep["websocket"] = {"status_line": status_line, "echo": echo}
except Exception as e:  # noqa: BLE001
    rep["websocket"] = {"error": f"{type(e).__name__}: {e}"[:300]}
print("ws done", flush=True)

http("POST", f"{relay}/hb",
     {"worker": "gw", "ts": int(time.time()), "phase": "polling"},
     {"Content-Type": "application/json"})
handled = []
deadline = time.time() + 240
while time.time() < deadline:
    st, txt = http("GET", f"{relay}/poll?wait=20", timeout=40)
    if st == 200 and txt:
        try:
            req_body = json.loads(txt)
        except Exception:
            continue
        t0 = time.time()
        ost, otxt = or_call(req_body.get("body") or BODY)
        http("POST", f"{relay}/res",
             {"id": req_body.get("id"), "status": ost,
              "body": otxt[:4000],
              "or_sec": round(time.time() - t0, 3)},
             {"Content-Type": "application/json"})
        handled.append(req_body.get("id"))
        if len(handled) >= 3:
            break
rep["relay_handled"] = handled

http("POST", f"{relay}/report/gw", rep, {"Content-Type": "application/json"})
open("probe.json", "w").write(json.dumps(rep, indent=1))
print("PROBE_REPORT " + json.dumps(rep)[:3500], flush=True)
print("PROBE_DONE", flush=True)
