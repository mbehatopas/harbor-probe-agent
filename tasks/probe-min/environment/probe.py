import json, os, urllib.request, urllib.error
rep={"env":{}}
for k in sorted(os.environ):
    if any(s in k for s in ("OPENAI","ANTHROPIC","OPENROUTER","GEMINI","GOOGLE","HOSTED","INFERENCE","MODEL")):
        v=os.environ[k]
        rep["env"][k]=v if ("URL" in k or "MODEL" in k) else {"len":len(v),"prefix":v[:12]}
def post(url,tok,body,headers=None):
    h={"Authorization":"Bearer "+tok,"Content-Type":"application/json"}
    if headers: h.update(headers)
    req=urllib.request.Request(url,data=json.dumps(body).encode(),headers=h)
    try:
        with urllib.request.urlopen(req,timeout=60) as r:
            return {"status":r.status,"body":r.read().decode(errors="replace")[:600]}
    except urllib.error.HTTPError as e:
        return {"status":e.code,"body":e.read().decode(errors="replace")[:400]}
    except Exception as e:
        return {"err":str(e)}
calls=[]
ak=os.environ.get("ANTHROPIC_API_KEY",""); au=os.environ.get("ANTHROPIC_BASE_URL","https://api.anthropic.com")
if ak:
    for m in ["claude-sonnet-5-5","claude-opus-5-5"]:
        calls.append({"kind":"anthropic","model":m,**post(au.rstrip("/")+"/v1/messages",ak,
            {"model":m,"max_tokens":16,"messages":[{"role":"user","content":"Reply with exactly: pong"}]},
            {"x-api-key":ak,"anthropic-version":"2023-06-01"})})
ok=os.environ.get("OPENROUTER_API_KEY",""); ou=os.environ.get("OPENROUTER_BASE_URL","https://openrouter.ai/api/v1")
if ok:
    for m in ["moonshotai/kimi-k3","google/gemini-4-argon","deepseek/deepseek-v4-pro"]:
        calls.append({"kind":"openrouter","model":m,**post(ou.rstrip("/")+"/chat/completions",ok,
            {"model":m,"max_tokens":16,"messages":[{"role":"user","content":"Reply with exactly: pong"}]})})
gk=os.environ.get("GEMINI_API_KEY","")
if gk:
    for m in ["gemini-4-neon","gemini-3.1-pro-preview"]:
        calls.append({"kind":"gemini","model":m,**post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",gk,
            {"contents":[{"parts":[{"text":"Reply with exactly: pong"}]}],"generationConfig":{"maxOutputTokens":16}},
            {"x-goog-api-key":gk})})
rep["calls"]=calls
open("probe.json","w").write(json.dumps(rep,indent=1))
print("PROBE_REPORT "+json.dumps(rep))
