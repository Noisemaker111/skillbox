#!/usr/bin/env python3
"""Parity checks for AI gateway settings, Executor settings/OAuth errors, and validation."""
import json, re, subprocess, sys

ADMIN = "skillbox-admin-token-0123456789abcdef"
READER = "r8n5TZnm63tIf_3DSdgUaSD1hlrgIKHuFlzvbZSzgk4"
BUN, BLOOD = 4791, 4792
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)

def req(port, method, path, token=ADMIN, body=None):
    cmd = ["curl", "-s", "-w", "\n%{http_code}", "-X", method, "-H", f"Authorization: Bearer {token}", "-H", "Content-Type: application/json"]
    if body is not None:
        cmd += ["--data-binary", json.dumps(body)]
    cmd.append(f"http://127.0.0.1:{port}{path}")
    out = subprocess.check_output(cmd).decode()
    raw, code = out.rsplit("\n", 1)
    try: js = json.loads(raw)
    except Exception: js = raw
    return int(code), js

def norm(x):
    if isinstance(x, dict):
        if x.get("error") == "Invalid request": return {"error": "Invalid request", "issues": "<zod issues>"}
        return {k: norm(v) for k, v in x.items()}
    if isinstance(x, list): return [norm(i) for i in x]
    if isinstance(x, str): return UUID.sub("<uuid>", x)
    return x

errors = 0
def verify(name, ca, a, cb, b):
    global errors
    ok = ca == cb and norm(a) == norm(b)
    if not ok:
        errors += 1
        print("FAIL", name, ca, cb)
        print(" bun  :", json.dumps(norm(a))[:1000])
        print(" blood:", json.dumps(norm(b))[:1000])
    else:
        print("SAME", name)

def both(name, fn):
    ca, a = fn(BUN); cb, b = fn(BLOOD)
    verify(name, ca, a, cb, b)
    return a, b

# ---- AI gateway ----
both("gateway get default", lambda p: req(p, "GET", "/api/settings/ai-gateway"))
both("gateway get non-admin", lambda p: req(p, "GET", "/api/settings/ai-gateway", READER))
both("gateway put non-admin", lambda p: req(p, "PUT", "/api/settings/ai-gateway", READER, {"apiKey": "k"}))
both("gateway put whitespace key", lambda p: req(p, "PUT", "/api/settings/ai-gateway", body={"apiKey": " "}))
both("gateway put unknown provider", lambda p: req(p, "PUT", "/api/settings/ai-gateway", body={"provider": "unknown"}))
both("gateway put unknown key", lambda p: req(p, "PUT", "/api/settings/ai-gateway", body={"apiKey": "fixture-key-one", "extra": 1}))
both("gateway put empty", lambda p: req(p, "PUT", "/api/settings/ai-gateway", body={}))
both("gateway set vercel key", lambda p: req(p, "PUT", "/api/settings/ai-gateway", body={"apiKey": "fixture-key-one"}))
both("gateway get configured", lambda p: req(p, "GET", "/api/settings/ai-gateway"))
verify("gateway revision changed after set", req(BUN, "GET", "/api/settings/ai-gateway")[1]["revision"] != "unconfigured", True, req(BLOOD, "GET", "/api/settings/ai-gateway")[1]["revision"] != "unconfigured", True)
both("gateway switch provider", lambda p: req(p, "PUT", "/api/settings/ai-gateway", body={"provider": "typesafe"}))
both("gateway key per provider", lambda p: req(p, "PUT", "/api/settings/ai-gateway", body={"provider": "typesafe", "apiKey": "fixture-typesafe-key"}))
both("gateway get both keys", lambda p: req(p, "GET", "/api/settings/ai-gateway"))
both("gateway clear typesafe", lambda p: req(p, "PUT", "/api/settings/ai-gateway", body={"provider": "typesafe", "apiKey": None}))
both("gateway get cleared", lambda p: req(p, "GET", "/api/settings/ai-gateway"))
# Stored rows must not contain plaintext keys.
for db in ("skillbox_ref", "skillbox_blood"):
    raw = subprocess.check_output(["docker", "exec", "skillbox-pg", "psql", "-U", "skillbox", "-d", db, "-At", "-c", "SELECT value::text FROM workspace_settings WHERE id='ai_gateway'"]).decode()
    if "fixture-key-one" in raw or "fixture-typesafe-key" in raw:
        errors += 1; print("FAIL plaintext gateway key stored in", db)
    else:
        print("SAME encrypted gateway row", db)

# ---- Executor settings ----
both("executor get default", lambda p: req(p, "GET", "/api/settings/executor"))
both("executor non-admin", lambda p: req(p, "GET", "/api/settings/executor", READER))
both("executor put non-admin", lambda p: req(p, "PUT", "/api/settings/executor", READER, {"endpoint": "https://executor.example.com/mcp"}))
both("executor put http", lambda p: req(p, "PUT", "/api/settings/executor", body={"endpoint": "http://executor.example.com/mcp"}))
both("executor put userinfo", lambda p: req(p, "PUT", "/api/settings/executor", body={"endpoint": "https://user:pass@executor.example.com/mcp"}))
both("executor put query", lambda p: req(p, "PUT", "/api/settings/executor", body={"endpoint": "https://executor.example.com/mcp?x=1"}))
both("executor put invalid", lambda p: req(p, "PUT", "/api/settings/executor", body={"endpoint": "not a url"}))
both("executor put ok token", lambda p: req(p, "PUT", "/api/settings/executor", body={"endpoint": "https://executor.example.com/mcp", "bearer": "fixture-bearer-token"}))
both("executor get after token", lambda p: req(p, "GET", "/api/settings/executor"))
for db in ("skillbox_ref", "skillbox_blood"):
    raw = subprocess.check_output(["docker", "exec", "skillbox-pg", "psql", "-U", "skillbox", "-d", db, "-At", "-c", "SELECT value::text FROM workspace_settings WHERE id='executor'"]).decode()
    if "fixture-bearer-token" in raw:
        errors += 1; print("FAIL plaintext executor bearer stored in", db)
    else:
        print("SAME encrypted executor row", db)
both("executor change endpoint clears auth", lambda p: req(p, "PUT", "/api/settings/executor", body={"endpoint": "https://changed.example.com/mcp"}))
both("executor get changed", lambda p: req(p, "GET", "/api/settings/executor"))
both("executor disconnect", lambda p: req(p, "POST", "/api/executor/disconnect"))
both("executor get after disconnect", lambda p: req(p, "GET", "/api/settings/executor"))
both("executor connect without endpoint", lambda p: req(p, "POST", "/api/executor/connect"))
both("executor callback missing params", lambda p: req(p, "GET", "/api/executor/callback"))
both("executor integrations unauthenticated", lambda p: req(p, "GET", "/api/executor/integrations"))
both("executor set unreachable endpoint", lambda p: req(p, "PUT", "/api/settings/executor", body={"endpoint": "https://127.0.0.1:9/mcp"}))
both("executor connect unreachable", lambda p: req(p, "POST", "/api/executor/connect"))
print("DONE errors=", errors)
sys.exit(1 if errors else 0)
