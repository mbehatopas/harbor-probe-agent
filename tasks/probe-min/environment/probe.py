"""Minimum-config survival probe (owner's own trial)."""
import json
import os
import time
import urllib.error
import urllib.request

cred = os.environ.get("OPENROUTER_API_KEY", "")
base = os.environ.get("OPENROUTER_BASE_URL",
                      "https://openrouter.ai/api/v1").rstrip("/")
relay = os.environ.get("RELAY_URL", "").rstrip("/")
rep = {"ts": int(time.time())}
try:
    rep["meminfo"] = {l.split(":")[0]: l.split(":")[1].strip()
                      for l in open("/proc/meminfo").readlines()[:3]}
    rep["cpu_count"] = os.cpu_count()
    rep["loadavg"] = os.getloadavg()
except Exception as e:  # noqa: BLE001
    rep["sysinfo_err"] = str(e)

t0 = time.time()
req = urllib.request.Request(
    base + "/chat/completions",
    data=json.dumps({"model": "deepseek/deepseek-v4-flash", "max_tokens": 8,
                     "messages": [{"role": "user",
                                   "content": "Reply with exactly: pong"}]}
                    ).encode(),
    method="POST",
    headers={"Content-Type": "application/json",
             "Authorization": "Bearer " + cred,
             "User-Agent": "curl/8.7.1"})
try:
    with urllib.request.urlopen(req, timeout=120) as r:
        rep["or_status"] = r.status
        rep["or_body"] = r.read().decode(errors="replace")[:300]
except urllib.error.HTTPError as e:
    rep["or_status"] = e.code
    rep["or_body"] = e.read().decode(errors="replace")[:300]
except Exception as e:  # noqa: BLE001
    rep["or_status"] = None
    rep["or_body"] = f"{type(e).__name__}: {e}"[:300]
rep["or_sec"] = round(time.time() - t0, 3)

if relay:
    try:
        req = urllib.request.Request(
            f"{relay}/report/min", data=json.dumps(rep).encode(),
            method="POST", headers={"Content-Type": "application/json", "User-Agent": "curl/8.7.1"})
        with urllib.request.urlopen(req, timeout=30) as r:
            rep["report_status"] = r.status
    except Exception as e:  # noqa: BLE001
        rep["report_status"] = f"{type(e).__name__}: {e}"

open("probe.json", "w").write(json.dumps(rep, indent=1))
print("PROBE_REPORT " + json.dumps(rep)[:2000], flush=True)
print("PROBE_DONE", flush=True)
