#!/usr/bin/env python3
"""Parity checks for live GitHub URL import preview/publish against the Bun server."""
import json, re, subprocess, sys

ADMIN = "skillbox-admin-token-0123456789abcdef"
READER = "r8n5TZnm63tIf_3DSdgUaSD1hlrgIKHuFlzvbZSzgk4"
BUN, BLOOD = 4791, 4792
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
DATE = re.compile(r"20\d\d-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d(?::?\d\d)?)")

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
    if isinstance(x, str):
        x = UUID.sub("<uuid>", x)
        x = DATE.sub("<date>", x)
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
    return ok

def both(name, fn):
    ca, a = fn(BUN); cb, b = fn(BLOOD)
    verify(name, ca, a, cb, b)
    return a, b

URL = "https://github.com/kitze/skillbox"
both("preview bad host", lambda p: req(p, "POST", "/api/imports/github/preview", body={"url": "https://example.com/x"}))
both("preview bad path", lambda p: req(p, "POST", "/api/imports/github/preview", body={"url": URL, "path": "nope"}))
both("preview non-admin", lambda p: req(p, "POST", "/api/imports/github/preview", READER, {"url": URL}))
both("preview unknown key", lambda p: req(p, "POST", "/api/imports/github/preview", body={"url": URL, "extra": 1}))

previews = {}
for port in (BUN, BLOOD):
    previews[port] = req(port, "POST", "/api/imports/github/preview", body={"url": URL})
verify("preview repo root", previews[BUN][0], previews[BUN][1], previews[BLOOD][0], previews[BLOOD][1])
src_url = previews[BUN][1]["source"]["url"]
skill_id = previews[BUN][1]["id"]
both("publish unpinned rejected", lambda p: req(p, "POST", "/api/imports/github/publish", body={"url": URL + "/tree/main/bootstrap", "id": skill_id, "expectedRevision": None}))
both("publish mismatched id", lambda p: req(p, "POST", "/api/imports/github/publish", body={"url": src_url, "id": "other", "expectedRevision": None}))
pubs = {}
for port in (BUN, BLOOD):
    pubs[port] = req(port, "POST", "/api/imports/github/publish", body={"url": src_url, "id": skill_id, "expectedRevision": None})
verify("publish new", pubs[BUN][0], pubs[BUN][1], pubs[BLOOD][0], pubs[BLOOD][1])
revs = {BUN: pubs[BUN][1]["revision"], BLOOD: pubs[BLOOD][1]["revision"]}
both("load imported", lambda p: req(p, "GET", f"/api/skills/{skill_id}"))
both("preview existing", lambda p: req(p, "POST", "/api/imports/github/preview", body={"url": URL}))
conf = {}; upd = {}; rest = {}
for port in (BUN, BLOOD):
    conf[port] = req(port, "POST", "/api/imports/github/publish", body={"url": src_url, "id": skill_id, "expectedRevision": None})
    upd[port] = req(port, "POST", "/api/imports/github/publish", body={"url": src_url, "id": skill_id, "expectedRevision": revs[port]})
verify("publish conflict", conf[BUN][0], conf[BUN][1], conf[BLOOD][0], conf[BLOOD][1])
verify("publish update", upd[BUN][0], upd[BUN][1], upd[BLOOD][0], upd[BLOOD][1])
for port in (BUN, BLOOD):
    c, cur = req(port, "GET", f"/api/skills/{skill_id}")
    rev_now = cur["revision"]
    rest[port] = req(port, "POST", f"/api/skills/{skill_id}/restore", body={"revision": revs[port], "expectedRevision": rev_now})
verify("restore imported revision", rest[BUN][0], rest[BUN][1], rest[BLOOD][0], rest[BLOOD][1])
both("load after restore", lambda p: req(p, "GET", f"/api/skills/{skill_id}"))
both("history after restore", lambda p: req(p, "GET", f"/api/skills/{skill_id}/history"))
print("DONE errors=", errors)
sys.exit(1 if errors else 0)
