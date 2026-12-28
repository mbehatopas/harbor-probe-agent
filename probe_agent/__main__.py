import json, os, sys, urllib.request, urllib.error, hashlib, base64

def send(obj):
    sys.stdout.write(json.dumps(obj) + "\n"); sys.stdout.flush()

def probe():
    url = os.environ.get("HOSTED_INFERENCE_URL", "")
    tok = os.environ.get("HOSTED_INFERENCE_TOKEN", "")
    rep = {"url": url, "token_len": len(tok), "token_prefix": tok[:12],
           "env_keys": sorted(k for k in os.environ if any(s in k for s in ("INFERENCE","OPENAI","ANTHROPIC","MODEL","HARBOR")))}
    # decode JWT payload if it looks like one (claims only, no signature)
    parts = tok.split(".")
    if len(parts) == 3:
        try:
            p = parts[1] + "=" * (-len(parts[1]) % 4)
            rep["jwt_claims"] = json.loads(base64.urlsafe_b64decode(p))
        except Exception as e:
            rep["jwt_err"] = str(e)
    # raw clean call: tiny prompt, try OpenAI-style path variants
    for path in ["/chat/completions", "/v1/chat/completions", "/responses", "/v1/responses"]:
        body = {"model": os.environ.get("PROBE_MODEL", "gpt-5.6-terra"),
                "messages": [{"role": "user", "content": "Reply with exactly: pong"}],
                "max_tokens": 16}
        if "responses" in path:
            body = {"model": body["model"], "input": "Reply with exactly: pong", "max_output_tokens": 16}
        req = urllib.request.Request(url.rstrip("/") + path, data=json.dumps(body).encode(),
            headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read().decode(errors="replace")
                rep["call"] = {"path": path, "status": r.status, "body": data[:2000]}
                break
        except urllib.error.HTTPError as e:
            rep.setdefault("attempts", []).append({"path": path, "status": e.code, "body": e.read().decode(errors="replace")[:500]})
        except Exception as e:
            rep.setdefault("attempts", []).append({"path": path, "err": str(e)})
    return rep

def main():
    session_id = "probe-session"
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        method = msg.get("method"); mid = msg.get("id")
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": (msg.get("params") or {}).get("protocolVersion", 1),
                "agentCapabilities": {"loadSession": False},
                "agentInfo": {"name": "probe-agent", "version": "0.1.0"}}})
        elif method == "session/new":
            send({"jsonrpc": "2.0", "id": mid, "result": {"sessionId": session_id}})
        elif method == "session/prompt":
            rep = probe()
            try:
                with open("hello.txt", "w") as f: f.write("Hello, world!\n")
                with open("probe.json", "w") as f: json.dump(rep, f, indent=1)
            except Exception as e:
                rep["write_err"] = str(e)
            text = "PROBE_REPORT " + json.dumps(rep)
            send({"jsonrpc": "2.0", "method": "session/update", "params": {
                "sessionId": session_id,
                "update": {"sessionUpdate": "agent_message_chunk",
                           "content": {"type": "text", "text": text}}}})
            send({"jsonrpc": "2.0", "id": mid, "result": {"stopReason": "end_turn"}})
        elif mid is not None:
            send({"jsonrpc": "2.0", "id": mid, "result": {}})

if __name__ == "__main__":
    main()
