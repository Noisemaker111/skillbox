#!/usr/bin/env python3
"""Parity checks for MCP resources, modern Skills protocol, recommendations, and gateway settings."""
import json, re, subprocess, sys

ADMIN = "skillbox-admin-token-0123456789abcdef"
WRITER = "VwAKrub9YeI0h3PKV9pckNYGvAlH6rByhHukPJ7EU5s"
READER = "r8n5TZnm63tIf_3DSdgUaSD1hlrgIKHuFlzvbZSzgk4"
BUN, BLOOD = 4791, 4792
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)

def http_req(port, method, path, token=ADMIN, body=None, headers=None):
    cmd = ["curl", "-s", "-w", "\n%{http_code}", "-X", method, "-H", f"Authorization: Bearer {token}"]
    for k, v in (headers or {}).items():
        cmd += ["-H", f"{k}: {v}"]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "--data-binary", json.dumps(body)]
    cmd.append(f"http://127.0.0.1:{port}{path}")
    out = subprocess.check_output(cmd).decode()
    raw, code = out.rsplit("\n", 1)
    try: js = json.loads(raw)
    except Exception: js = raw
    return int(code), js

def mcp(port, body, token=ADMIN, headers=None):
    h = {"Accept": "application/json, text/event-stream"}
    if headers: h.update(headers)
    return http_req(port, "POST", "/mcp", token, body, h)

def norm(x):
    if isinstance(x, dict):
        if x.get("error") == "Invalid request":
            return {"error": "Invalid request", "issues": "<zod issues>"}
        out = {}
        for k, v in x.items():
            if k == "elapsedMs": out[k] = "<ms>"
            else: out[k] = norm(v)
        return out
    if isinstance(x, list): return [norm(i) for i in x]
    if isinstance(x, str):
        x = UUID.sub("<uuid>", x)
        try:
            if x.strip().startswith(("{", "[")): x = json.dumps(norm(json.loads(x)), sort_keys=True)
        except Exception: pass
        return x
    return x

errors = 0
def verify(name, ca, a, cb, b):
    global errors
    ok = ca == cb and norm(a) == norm(b)
    if not ok:
        errors += 1
        print("FAIL", name, ca, cb)
        print(" bun  :", json.dumps(norm(a))[:1200])
        print(" blood:", json.dumps(norm(b))[:1200])
    else:
        print("SAME", name)

def both(name, fn):
    ca, a = fn(BUN); cb, b = fn(BLOOD)
    verify(name, ca, a, cb, b)
    return a, b

# legacy MCP
def legacy(method, params=None, token=ADMIN, id=1, headers=None):
    return lambda port: mcp(port, {"jsonrpc":"2.0","id":id,"method":method,"params":params or {}}, token, headers)

for ver in ["2025-03-26", "2025-06-18", "2025-11-25"]:
    both("legacy init " + ver, legacy("initialize", {"protocolVersion": ver, "capabilities": {}, "clientInfo": {"name": "parity", "version": "1"}}))
both("legacy ping", legacy("ping", {}))
both("legacy unknown", legacy("no/such", {}))
a, b = both("legacy tools/list admin", legacy("tools/list", {}))
both("legacy resources/list p1", legacy("resources/list", {}))
ca, ra = legacy("resources/list", {})(BUN)
cb, rb = legacy("resources/list", {})(BLOOD)
cur = ra["result"].get("nextCursor") if isinstance(ra, dict) and "result" in ra else None
if cur:
    both("legacy resources/list p2", legacy("resources/list", {"cursor": cur}))
both("legacy resources/list bad cursor", legacy("resources/list", {"cursor": "bad"}))
uri = None
try: uri = ra["result"]["resources"][0]["uri"]
except Exception: pass
if uri:
    both("legacy resources/read SKILL", legacy("resources/read", {"uri": uri}))
    both("legacy resources/read bad", legacy("resources/read", {"uri": "skill://x"}))
both("legacy tools/call recommend", legacy("tools/call", {"name": "recommend_skills", "arguments": {"task": "Review a pull request", "limit": 2}}, token=READER))
both("legacy tools/call recommend empty catalog", legacy("tools/call", {"name": "recommend_skills", "arguments": {"task": "Review"}}, token=READER))
both("legacy tools/call bad tool", legacy("tools/call", {"name": "nope", "arguments": {}}))

# modern
meta = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {"extensions": {"io.modelcontextprotocol/skills": {}}},
    "io.modelcontextprotocol/clientInfo": {"name": "native-fixture", "version": "1"},
}
def modern(method, params=None, token=ADMIN, m=meta, hdrs=None, id=1, include_meta=True):
    def run(port):
        p = dict(params or {})
        if include_meta: p["_meta"] = m
        h = {"Mcp-Method": method}
        if hdrs: h.update(hdrs)
        return mcp(port, {"jsonrpc":"2.0","id":id,"method":method,"params":p}, token, h)
    return run
both("modern server/discover", modern("server/discover", {}))
both("modern server/discover no clientInfo", modern("server/discover", {}, m={"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}}))
both("modern tools/list", modern("tools/list", {}))
both("modern resources/templates/list", modern("resources/templates/list", {}))
both("modern resources/list", modern("resources/list", {}))
ca, ra = modern("resources/list", {})(BUN)
mcur = ra["result"].get("nextCursor") if isinstance(ra, dict) and "result" in ra else None
if mcur:
    both("modern resources/list p2", modern("resources/list", {"cursor": mcur}))
both("modern resources/list bad cursor", modern("resources/list", {"cursor": "bad"}))
both("modern skills/list", modern("skills/list", {}))
ca, ra = modern("skills/list", {})(BUN)
scur = ra["result"].get("nextCursor") if isinstance(ra, dict) and "result" in ra else None
if scur:
    both("modern skills/list p2", modern("skills/list", {"cursor": scur}))
if uri:
    both("modern skills/get", modern("skills/get", {"uri": uri}))
    both("modern resources/read", modern("resources/read", {"uri": uri}, hdrs={"Mcp-Name": uri}),)
    both("modern resources/read bad", modern("resources/read", {"uri": "skill://x"}, hdrs={"Mcp-Name": "skill://x"}))
both("modern skills/get bad", modern("skills/get", {"uri": "skill://x"}))
both("modern tools/call recommend", modern("tools/call", {"name": "recommend_skills", "arguments": {"task": "Review a pull request", "limit": 2}}, token=READER, hdrs={"Mcp-Name": "recommend_skills"}))
both("modern tools/call bad tool", modern("tools/call", {"name": "nope", "arguments": {}}, token=WRITER, hdrs={"Mcp-Name": "nope"}))
both("modern bad version", modern("skills/list", {}, m={**meta, "io.modelcontextprotocol/protocolVersion": "1900-01-01"}))
both("modern malformed meta", modern("skills/list", {}, m={"io.modelcontextprotocol/protocolVersion": "2026-07-28"}))
both("modern unknown method", modern("no/such", {}))
both("modern ping", modern("ping", {}))
both("modern missing Mcp-Name", modern("tools/call", {"name": "load_skill", "arguments": {"id": "commit-message"}}, token=WRITER))

# HTTP holes
for path in ["/api/skills/pr-review/manifest", "/api/skills/workflow-pack/manifest", "/api/skills/nope/manifest", "/api/skill-compatibility", "/api/skill-compatibility?offset=25", "/api/settings/ai-gateway", "/api/settings/executor"]:
    both("GET " + path, lambda port, path=path: http_req(port, "GET", path))
both("POST recommend admin", lambda port: http_req(port, "POST", "/api/skill-recommendations", ADMIN, {"task": "Review a pull request"}))
both("POST recommend reader page", lambda port: http_req(port, "POST", "/api/skill-recommendations", READER, {"task": "Review a pull request", "limit": 1}))
both("POST recommend invalid", lambda port: http_req(port, "POST", "/api/skill-recommendations", ADMIN, {"task": " "}))
both("GET gateway non-admin", lambda port: http_req(port, "GET", "/api/settings/ai-gateway", READER))
print("DONE errors=", errors)
sys.exit(1 if errors else 0)
