"""Longevity probe (owner's own trial): heartbeat every 60s for 4h,
OR call at start and hourly. Reports uptime to relay."""
import json
import os
import time
import urllib.error
import urllib.request

cred = os.environ.get("OPENROUTER_API_KEY", "")
base = os.environ.get("OPENROUTER_BASE_URL",
                      "https://openrouter.ai/api/v1").rstrip("/")
relay = os.environ.get("RELAY_URL", "").rstrip("/")
start = time.time()
BODY = {"model": "deepseek/deepseek-v4-flash", "max_tokens": 8,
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


def or_status():
    st, _ = http("POST", base + "/chat/completions", BODY,
                 {"Content-Type": "application/json",
                  "Authorization": "Bearer " + cred,
                  "User-Agent": "curl/8.7.1"})
    return st


last_or = 0
beat = 0
while time.time() - start < 4 * 3600 - 120:
    uptime = int(time.time() - start)
    or_st = None
    if uptime - last_or >= 3600 or beat == 0:
        or_st = or_status()
        last_or = uptime
    st, _ = http("POST", f"{relay}/hb",
                 {"worker": "long", "ts": int(time.time()),
                  "uptime_sec": uptime, "beat": beat, "or_status": or_st},
                 {"Content-Type": "application/json"})
    print(f"beat {beat} uptime {uptime}s hb {st} or {or_st}", flush=True)
    beat += 1
    time.sleep(60)

rep = {"worker": "long", "uptime_sec": int(time.time() - start),
       "beats": beat, "finished": True}
http("POST", f"{relay}/report/long", rep, {"Content-Type": "application/json"})
open("probe.json", "w").write(json.dumps(rep))
print("PROBE_REPORT " + json.dumps(rep), flush=True)
print("PROBE_DONE", flush=True)
