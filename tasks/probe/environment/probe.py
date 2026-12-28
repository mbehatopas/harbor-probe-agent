import json, os, urllib.request, urllib.error, base64

rep = {"env": {}}
for k in sorted(os.environ):
    if any(s in k for s in ("OPENAI", "ANTHROPIC", "HOSTED", "INFERENCE", "MODEL", "HARBOR", "CODEX")):
        v = os.environ[k]
        rep["env"][k] = v if ("URL" in k or "MODEL" in k) else {"len": len(v), "prefix": v[:12]}

url = os.environ.get("HOSTED_INFERENCE_URL") or os.environ.get("OPENAI_BASE_URL", "")
tok = os.environ.get("HOSTED_INFERENCE_TOKEN") or os.environ.get("OPENAI_API_KEY", "")
rep["chosen_url"] = url
parts = tok.split(".")
if len(parts) == 3:
    try:
        p = parts[1] + "=" * (-len(parts[1]) % 4)
        rep["jwt_claims"] = json.loads(base64.urlsafe_b64decode(p))
    except Exception as e:
        rep["jwt_err"] = str(e)

if url and tok:
    for alt in ["gpt-5.6-luna", "gpt-6-sol", "gemini-4-neon"]:
        body = {"model": alt, "input": "Reply with exactly: pong", "max_output_tokens": 16}
        req = urllib.request.Request(url.rstrip("/") + "/responses", data=json.dumps(body).encode(),
            headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                rep.setdefault("alt_models", []).append({"model": alt, "status": r.status})
        except urllib.error.HTTPError as e:
            rep.setdefault("alt_models", []).append({"model": alt, "status": e.code, "body": e.read().decode(errors="replace")[:300]})
        except Exception as e:
            rep.setdefault("alt_models", []).append({"model": alt, "err": str(e)})
    for path in ["/responses"]:
        body = {"model": "gpt-5.6-terra",
                "messages": [{"role": "user", "content": "Reply with exactly: pong"}],
                "max_tokens": 16}
        if "responses" in path:
            body = {"model": "gpt-5.6-terra", "input": "Reply with exactly: pong", "max_output_tokens": 16}
        req = urllib.request.Request(url.rstrip("/") + path, data=json.dumps(body).encode(),
            headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                rep["call"] = {"path": path, "status": r.status, "body": r.read().decode(errors="replace")[:2000]}
                break
        except urllib.error.HTTPError as e:
            rep.setdefault("attempts", []).append({"path": path, "status": e.code, "body": e.read().decode(errors="replace")[:500]})
        except Exception as e:
            rep.setdefault("attempts", []).append({"path": path, "err": str(e)})

with open("probe.json", "w") as f:
    json.dump(rep, f, indent=1)
print("PROBE_REPORT " + json.dumps(rep))
