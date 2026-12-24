import base64, hashlib, json, re, subprocess, sys

ADMIN = "skillbox-admin-token-0123456789abcdef"
WRITER = "VwAKrub9YeI0h3PKV9pckNYGvAlH6rByhHukPJ7EU5s"
BUN, BLOOD = 4791, 4792
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)

def rpc(port, body, token=WRITER, headers=None):
    cmd = ["curl", "-s", "-w", "\n%{http_code}", "-X", "POST", "-H", f"Authorization: Bearer {token}",
           "-H", "Content-Type: application/json", "-H", "Accept: application/json, text/event-stream",
           "--data-binary", json.dumps(body), f"http://127.0.0.1:{port}/mcp"]
    if headers:
        for k, v in headers.items(): cmd += ["-H", f"{k}: {v}"]
    out = subprocess.check_output(cmd).decode()
    raw, code = out.rsplit("\n", 1)
    try: return int(code), json.loads(raw)
    except Exception: return int(code), raw

def norm(x):
    if isinstance(x, dict):
        out = {k: norm(v) for k, v in x.items()}
        if set(out) == {"type", "text"} and out.get("type") == "text" and isinstance(out.get("text"), str):
            try:
                k = out["text"].strip()
                if k.startswith("{") or k.startswith("["):
                    out["text"] = json.dumps(norm(json.loads(k)), sort_keys=True)
            except Exception:
                pass
        return out
    if isinstance(x, list): return [norm(i) for i in x]
    if isinstance(x, str):
        x = UUID.sub("<uuid>", x)
        x = re.sub(r"Restore [0-9a-f]{8}", "Restore <rev8>", x)
        x = re.sub(r"20\d\d-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d(?::?\d\d)?)", "<date>", x)
    return x

errors = 0
def verify(name, ca, a, cb, b):
    global errors
    ok = ca == cb and norm(a) == norm(b)
    if not ok:
        errors += 1
        print("FAIL", name, ca, cb)
        print(" bun  :", json.dumps(norm(a))[:800])
        print(" blood:", json.dumps(norm(b))[:800])
    else:
        print("SAME", name)

def both_rpc(name, body, token=WRITER, headers=None):
    ca, a = rpc(BUN, body, token, headers)
    cb, b = rpc(BLOOD, body, token, headers)
    verify(name, ca, a, cb, b)
    return a, b

def call(pid, name, args, token=WRITER):
    return {"jsonrpc": "2.0", "id": pid, "method": "tools/call", "params": {"name": name, "arguments": args}}

a, b = both_rpc("initialize", {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "parity-cli", "version": "1.0"}}})
both_rpc("initialized notification", {"jsonrpc": "2.0", "method": "notifications/initialized"})
a, b = both_rpc("tools/list writer", {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
na = [t["name"] for t in a["result"]["tools"]] if isinstance(a, dict) and "result" in a else a
nb = [t["name"] for t in b["result"]["tools"]] if isinstance(b, dict) and "result" in b else b
if na != nb:
    errors += 1
    print("FAIL tool names", na, nb)
both_rpc("tools/list admin", {"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}}, token=ADMIN)
both_rpc("search_skills", call(4, "search_skills", {"query": "review", "limit": 3}))
both_rpc("search_skills browse", call(5, "search_skills", {"limit": 5}))
both_rpc("search_skills bundle", call(6, "search_skills", {"kind": "bundle"}))
both_rpc("load_skill", call(7, "load_skill", {"id": "commit-message"}))
both_rpc("load_skill bundle", call(8, "load_skill", {"id": "workflow-pack"}))
sk = None
ca, a = rpc(BUN, call(9, "load_skill", {"id": "commit-message"}))
rev = None
try:
    payload = json.loads(a["result"]["content"][0]["text"])
    rev = payload["revision"]
except Exception:
    pass
if rev:
    both_rpc("read_skill_file", call(10, "read_skill_file", {"id": "commit-message", "revision": rev, "path": "SKILL.md"}))
    both_rpc("report_skill_use", call(11, "report_skill_use", {"id": "commit-message", "revision": rev, "outcome": "applied"}))
bundle = None
ca, a = rpc(BUN, call(12, "load_skill", {"id": "commit-message"}))
try:
    bundle = json.loads(a["result"]["content"][0]["text"])
except Exception:
    pass
def mk_files(rev):
    fs = []
    for f in bundle["files"]:
        if f["path"] == "SKILL.md":
            txt = subprocess.check_output(["curl", "-s", "-H", f"Authorization: Bearer {WRITER}", f"http://127.0.0.1:{BUN}/api/skills/commit-message/file?revision={rev}&path=SKILL.md"]).decode()
            data = json.loads(txt)["text"] + "\n## MCP note\n"
            bts = data.encode()
            fs.append({"path": "SKILL.md", "content": base64.b64encode(bts).decode(), "sha256": hashlib.sha256(bts).hexdigest(), "size": len(bts), "executable": False})
        else:
            fs.append({k: f[k] for k in ("path", "content", "sha256", "size", "executable") if k in f})
    return fs
if rev and bundle:
    a, b = both_rpc("upsert_skill create", {"jsonrpc": "2.0", "id": 13, "method": "tools/call", "params": {"name": "upsert_skill", "arguments": {"id": "mcp-skill", "expectedRevision": None, "files": [{"path": "SKILL.md", "content": base64.b64encode(b"---\nname: mcp-skill\ntitle: MCP skill\ndescription: Skill created over MCP\ntags: [mcp]\n---\n\n# MCP skill\n").decode(), "sha256": hashlib.sha256(b"---\nname: mcp-skill\ntitle: MCP skill\ndescription: Skill created over MCP\ntags: [mcp]\n---\n\n# MCP skill\n").hexdigest(), "size": len(b"---\nname: mcp-skill\ntitle: MCP skill\ndescription: Skill created over MCP\ntags: [mcp]\n---\n\n# MCP skill\n"), "executable": False}], "message": "MCP create"}}})
    # propose update on commit-message
    both_rpc("propose_skill_update", {"jsonrpc": "2.0", "id": 14, "method": "tools/call", "params": {"name": "propose_skill_update", "arguments": {"id": "commit-message", "expectedRevision": rev, "message": "MCP proposal", "files": mk_files(rev)}}})
    both_rpc("list_skill_proposals", call(15, "list_skill_proposals", {}))
msk = req(BUN, "/api/skills/mcp-skill") if False else None
ca, a = rpc(BUN, call(16, "archive_skill", {"id": "mcp-skill", "expectedRevision": "x"}), token=ADMIN)
ca2, a2 = rpc(BLOOD, call(16, "archive_skill", {"id": "mcp-skill", "expectedRevision": "x"}), token=ADMIN)
verify("archive_skill bad rev error shape", ca, {"isError": a.get("result", {}).get("isError")} if isinstance(a, dict) else a, ca2, {"isError": a2.get("result", {}).get("isError")} if isinstance(a2, dict) else a2)
print("DONE errors=", errors)
sys.exit(1 if errors else 0)


