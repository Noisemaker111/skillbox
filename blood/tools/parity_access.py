import base64, hashlib, json, re, subprocess, sys

ADMIN = "skillbox-admin-token-0123456789abcdef"
READER = "r8n5TZnm63tIf_3DSdgUaSD1hlrgIKHuFlzvbZSzgk4"
WRITER = "VwAKrub9YeI0h3PKV9pckNYGvAlH6rByhHukPJ7EU5s"
BUN, BLOOD = 4791, 4792
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
DATE = re.compile(r"20\d\d-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)")

def req(port, path, token=ADMIN, method="GET", body=None):
    cmd = ["curl", "-s", "-w", "\n%{http_code}", "-X", method, "http://127.0.0.1:%d%s" % (port, path)]
    if token: cmd += ["-H", f"Authorization: Bearer {token}"]
    if body is not None: cmd += ["-H", "Content-Type: application/json", "--data-binary", body if isinstance(body, str) else json.dumps(body)]
    out = subprocess.check_output(cmd).decode()
    raw, code = out.rsplit("\n", 1)
    try: return int(code), json.loads(raw)
    except Exception: return int(code), raw

def norm(x):
    if isinstance(x, dict): return {k: norm(v) for k, v in x.items() if k not in ("createdAt", "updatedAt", "lastSeen", "reviewedAt")}
    if isinstance(x, list): return [norm(i) for i in x]
    if isinstance(x, str): return UUID.sub("<uuid>", DATE.sub("<date>", x))
    return x

errors = 0
def verify(name, ca, a, cb, b, compare=True):
    global errors
    ok = ca == cb and (not compare or not isinstance(a, (dict, list)) or norm(a) == norm(b))
    if not ok:
        errors += 1
        print("FAIL", name, ca, cb)
        if isinstance(a, dict) and isinstance(b, dict):
            for k in sorted(set(norm(a)) | set(norm(b))):
                if norm(a).get(k) != norm(b).get(k):
                    print("  key", k, "bun=", json.dumps(norm(a).get(k))[:350], "blood=", json.dumps(norm(b).get(k))[:350])
        else:
            print("  bun:", json.dumps(norm(a))[:450])
            print("  blood:", json.dumps(norm(b))[:450])
    return ok

def both(name, path, token=ADMIN, method="GET", body=None, compare=True):
    ca, a = req(BUN, path, token, method, body)
    cb, b = req(BLOOD, path, token, method, body)
    verify(name, ca, a, cb, b, compare)
    return (a, b)

# profiles
both("profiles list", "/api/profiles")
both("profiles forbidden reader", "/api/profiles", token=READER)
body = {"name": "QA team", "allSkills": False, "skillIds": ["commit-message", "pr-review", "commit-message"], "permissions": {"create": False, "update": False, "delete": False, "propose": True}, "defaultHarness": "cursor"}
(pa, pb) = both("profile create", "/api/profiles", method="POST", body=body)
both("profile create duplicate", "/api/profiles", method="POST", body=body)
profiles = both("profiles list after create", "/api/profiles")
# find ids in each server
pid_bun = [p for p in profiles[0] if p["name"] == "QA team"][0]["id"]
pid_blood = [p for p in profiles[1] if p["name"] == "QA team"][0]["id"]
vers_bun = [p for p in profiles[0] if p["name"] == "QA team"][0]["version"]
vers_blood = [p for p in profiles[1] if p["name"] == "QA team"][0]["version"]
upd = {"name": "QA team renamed", "allSkills": True, "skillIds": [], "permissions": {"create": True, "update": False, "delete": False, "propose": True}, "defaultHarness": None}
ub = dict(upd, version=vers_bun); ul = dict(upd, version=vers_blood)
ca, a = req(BUN, f"/api/profiles/{pid_bun}", method="PUT", body=ub)
cb, b = req(BLOOD, f"/api/profiles/{pid_blood}", method="PUT", body=ul)
verify("profile update", ca, a, cb, b)
ca, a = req(BUN, f"/api/profiles/{pid_bun}", method="PUT", body=dict(upd, version=vers_bun))
cb, b = req(BLOOD, f"/api/profiles/{pid_blood}", method="PUT", body=dict(upd, version=vers_blood))
verify("profile update stale", ca, a, cb, b)

# clients
both("clients list", "/api/clients")
ca, a = req(BUN, "/api/clients", method="POST", body={"name": "qa-agent", "profileId": pid_bun})
cb, b = req(BLOOD, "/api/clients", method="POST", body={"name": "qa-agent", "profileId": pid_blood})
verify("client create", ca, a, cb, b, compare=False)
tok_bun, tok_blood = a.get("token"), b.get("token")
cid_bun, cid_blood = a.get("id"), b.get("id")
verify("client token shape", 200, {"n": len(tok_bun or "")}, 200, {"n": len(tok_blood or "")})
ca, a = req(BUN, "/api/me", token=tok_bun)
cb, b = req(BLOOD, "/api/me", token=tok_blood)
verify("client token me", ca, a, cb, b)
ca, a = req(BUN, "/api/clients", method="POST", body={"name": "QA-AGENT", "profileId": pid_bun})
cb, b = req(BLOOD, "/api/clients", method="POST", body={"name": "QA-AGENT", "profileId": pid_blood})
verify("client duplicate name", ca, a, cb, b)
# delete profile with clients -> conflict
ca, a = req(BUN, f"/api/profiles/{pid_bun}", method="DELETE")
cb, b = req(BLOOD, f"/api/profiles/{pid_blood}", method="DELETE")
verify("profile delete conflict", ca, a, cb, b)
# patch client: rename, then disable
ca, a = req(BUN, f"/api/clients/{cid_bun}", method="PATCH", body={"name": "qa-agent-2"})
cb, b = req(BLOOD, f"/api/clients/{cid_blood}", method="PATCH", body={"name": "qa-agent-2"})
verify("client rename", ca, a, cb, b)
both("clients list after rename", "/api/clients")
# names differ by uuid under norm? client ids are UUID normalized; compare client names/profileIds <uuid> yes
ca, a = req(BUN, f"/api/clients/{cid_bun}", method="PATCH", body={"active": False})
cb, b = req(BLOOD, f"/api/clients/{cid_blood}", method="PATCH", body={"active": False})
verify("client disable", ca, a, cb, b)
ca, a = req(BUN, "/api/me", token=tok_bun)
cb, b = req(BLOOD, "/api/me", token=tok_blood)
verify("disabled client rejected", ca, a, cb, b)

# proposals with writer
_, sk_bun = req(BUN, "/api/skills/commit-message", token=WRITER)
_, sk_blood = req(BLOOD, "/api/skills/commit-message", token=WRITER)
# simpler: fetch bundle for full files from each server
bun_b = req(BUN, "/api/skills/commit-message/bundle", token=WRITER)[1]
bl_b = req(BLOOD, "/api/skills/commit-message/bundle", token=WRITER)[1]
def propose_body(bundle, rev):
    fs = []
    for f in bundle["files"]:
        if f["path"] == "SKILL.md":
            text = base64.b64decode(f["content"]).decode() + "\n## Proposal\n\nAdd a proposal note.\n"
            bts = text.encode()
            fs.append({"path": "SKILL.md", "content": base64.b64encode(bts).decode(), "sha256": hashlib.sha256(bts).hexdigest(), "size": len(bts), "executable": False})
        else:
            fs.append(f)
    return {"files": fs, "expectedRevision": rev, "message": "Add proposal note"}
ca, a = req(BUN, "/api/skills/commit-message/proposals", token=WRITER, method="POST", body=propose_body(bun_b, sk_bun["revision"]))
cb, b = req(BLOOD, "/api/skills/commit-message/proposals", token=WRITER, method="POST", body=propose_body(bl_b, sk_blood["revision"]))
verify("proposal create", ca, a, cb, b, compare=False)
pid_bun, pid_blood = a.get("id"), b.get("id")
# reject: reader cannot propose
req(BUN, "/api/skills/commit-message", token=READER); req(BLOOD, "/api/skills/commit-message", token=READER)
both("reader list proposals", "/api/proposals", token=READER)
ca, a = req(BUN, "/api/proposals", token=WRITER)
cb, b = req(BLOOD, "/api/proposals", token=WRITER)
verify("writer proposals list", ca, a, cb, b)
ca, a = req(BUN, f"/api/proposals/{pid_bun}", token=WRITER)
cb, b = req(BLOOD, f"/api/proposals/{pid_blood}", token=WRITER)
verify("proposal detail", ca, a, cb, b)
# approve
ca, a = req(BUN, f"/api/proposals/{pid_bun}/review", method="POST", body={"decision": "approve"})
cb, b = req(BLOOD, f"/api/proposals/{pid_blood}/review", method="POST", body={"decision": "approve"})
verify("proposal approve", ca, a, cb, b, compare=False)
ca, a = req(BUN, "/api/skills/commit-message", token=WRITER)
cb, b = req(BLOOD, "/api/skills/commit-message", token=WRITER)
verify("skill after approve", ca, {"instr": a.get("instructions", "")[-40:]}, cb, {"instr": b.get("instructions", "")[-40:]})
ca, a = req(BUN, f"/api/proposals/{pid_bun}/review", method="POST", body={"decision": "reject"})
cb, b = req(BLOOD, f"/api/proposals/{pid_blood}/review", method="POST", body={"decision": "reject"})
verify("proposal review again", ca, a, cb, b)

# events summary
ca, a = req(BUN, "/api/events?limit=100"); cb, b = req(BLOOD, "/api/events?limit=100")
ca, a = req(BUN, "/api/events"); cb, b = req(BLOOD, "/api/events")
def evsum(x):
    if not isinstance(x, list): return x
    return {"n": len(x), "ops": sorted(e["operation"] for e in x), "clients": sorted(e["clientName"] for e in x)}
if norm(evsum(a)) != norm(evsum(b)):
    from collections import Counter
    print("EVENT COUNTS bun", len(a) if isinstance(a,list) else a, "blood", len(b) if isinstance(b,list) else b)
    if isinstance(a, list) and isinstance(b, list):
        print("  ops bun", Counter(e["operation"] for e in a))
        print("  ops blood", Counter(e["operation"] for e in b))
        print("  clients bun", Counter(e["clientName"] for e in a))
        print("  clients blood", Counter(e["clientName"] for e in b))
verify("events list summary", ca, evsum(a), cb, evsum(b))

print("DONE errors=", errors)
sys.exit(1 if errors else 0)




