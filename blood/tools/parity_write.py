import base64, hashlib, json, re, subprocess, sys

ADMIN = "skillbox-admin-token-0123456789abcdef"
READER = "r8n5TZnm63tIf_3DSdgUaSD1hlrgIKHuFlzvbZSzgk4"
WRITER = "VwAKrub9YeI0h3PKV9pckNYGvAlH6rByhHukPJ7EU5s"
BUN = 4791
BLOOD = 4792
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
DATE = re.compile(r"20\d\d-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)")
REV8 = re.compile(r"Restore [0-9a-f]{8}")

def req(port, path, token=ADMIN, method="GET", body=None):
    cmd = ["curl", "-s", "-w", "\n%{http_code}", "-X", method,
           "http://127.0.0.1:%d%s" % (port, path)]
    if token:
        cmd += ["-H", f"Authorization: Bearer {token}"]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "--data-binary", body if isinstance(body, str) else json.dumps(body)]
    out = subprocess.check_output(cmd).decode()
    raw, code = out.rsplit("\n", 1)
    try:
        return int(code), json.loads(raw)
    except Exception:
        return int(code), raw

def mkfile(path, text, executable=False):
    b = text.encode()
    return {"path": path, "content": base64.b64encode(b).decode(), "sha256": hashlib.sha256(b).hexdigest(), "size": len(b), "executable": executable}

def skill_md(sid, title, desc, body, extra=""):
    return f"---\nname: {sid}\ntitle: {title}\ndescription: {desc}\ntags: [parity, test]\n{extra}---\n\n{body}"

def norm(x):
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items() if k not in ("createdAt", "updatedAt", "lastAgentReadAt", "lastUsedAt")}
    if isinstance(x, list):
        return [norm(i) for i in x]
    if isinstance(x, str):
        x = REV8.sub("Restore <rev8>", x)
        x = DATE.sub("<date>", x)
        x = UUID.sub("<uuid>", x)
    return x

errors = 0
def check(name, cond, detail=""):
    global errors
    if not cond:
        errors += 1
        print("FAIL", name, detail[:900])

def diff_detail(a, b):
    a, b = norm(a), norm(b)
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            if a.get(k) != b.get(k):
                out.append(f"key {k}: bun={json.dumps(a.get(k))[:250]} blood={json.dumps(b.get(k))[:250]}")
        return "\n ".join(out)
    return f"bun={json.dumps(a)[:400]}\n blood={json.dumps(b)[:400]}"

def verify(name, ca, a, cb, b, compare=True, checksum=False):
    ok = ca == cb
    if compare and isinstance(a, (dict, list)) and isinstance(b, (dict, list)):
        ok = ok and norm(a) == norm(b)
    if checksum and isinstance(a, dict) and isinstance(b, dict):
        ok = ok and a.get("checksum") == b.get("checksum")
    check(name, ok, f"status {ca}/{cb}\n " + diff_detail(a, b))
    return ok

def both(name, path, token=ADMIN, method="GET", body=None, compare=True, checksum=False):
    ca, a = req(BUN, path, token, method, body)
    cb, b = req(BLOOD, path, token, method, body)
    verify(name, ca, a, cb, b, compare, checksum)
    return (ca, a), (cb, b)

def both_bodies(name, path, token=ADMIN, method="PUT", bun_body=None, blood_body=None, compare=True, checksum=False):
    ca, a = req(BUN, path, token, method, bun_body)
    cb, b = req(BLOOD, path, token, method, blood_body if blood_body is not None else bun_body)
    verify(name, ca, a, cb, b, compare, checksum)
    return (ca, a), (cb, b)

# 1. Publish new skill
files = [
    mkfile("SKILL.md", skill_md("parity-one", "Parity one", "Skill created for parity checks", "# Parity one\n\nUse this skill for parity.\n")),
    mkfile("references/guide.md", "# Guide\n\nSee [other](skill://da8340f9-3b77-4305-b7c4-5df1dd6b5819).\n"),
    mkfile("scripts/run.sh", "#!/bin/sh\necho hi\n", True),
]
body = {"expectedRevision": None, "files": files, "message": "Create parity skill"}
(ca, a), (cb, b) = both("publish create", "/api/skills/parity-one", method="PUT", body=body, checksum=True)
rev_bun, rev_blood = a.get("revision"), b.get("revision")
both("load created", "/api/skills/parity-one")
both("history created", "/api/skills/parity-one/history")
both("bundle created", "/api/skills/parity-one/bundle")
both("list after create", "/api/skills?limit=500")
both("publish duplicate conflict", "/api/skills/parity-one", method="PUT", body=body)

# 2. Wrong expectedRevision
both("publish wrong rev", "/api/skills/parity-one", method="PUT",
     body={"expectedRevision": "00000000-0000-0000-0000-000000000000", "files": files})

# 3. Update with a new file
files2 = files + [mkfile("references/two.md", "# Two\n")]
a = req(BUN, "/api/skills/parity-one", method="PUT", body={"expectedRevision": rev_bun, "files": files2, "message": "Add second reference"})
b = req(BLOOD, "/api/skills/parity-one", method="PUT", body={"expectedRevision": rev_blood, "files": files2, "message": "Add second reference"})
verify("publish update", a[0], a[1], b[0], b[1], checksum=True)
rev2_bun, rev2_blood = a[1].get("revision"), b[1].get("revision")
both("load updated", "/api/skills/parity-one")
ca, a = req(BUN, f"/api/skills/parity-one/file?revision={rev_bun}&path=references%2Fguide.md")
cb, b = req(BLOOD, f"/api/skills/parity-one/file?revision={rev_blood}&path=references%2Fguide.md")
verify("file read guide real", ca, a, cb, b)
ca, a = req(BUN, f"/api/skills/parity-one/file?revision={rev_bun}&path=scripts%2Frun.sh")
cb, b = req(BLOOD, f"/api/skills/parity-one/file?revision={rev_blood}&path=scripts%2Frun.sh")
verify("file read script real", ca, a, cb, b)

# 4. Disable / enable
def state_op(name, path, body_bun, body_blood, method="PATCH"):
    ca, a = req(BUN, path, method=method, body=body_bun)
    cb, b = req(BLOOD, path, method=method, body=body_blood)
    verify(name, ca, a, cb, b, checksum=True)
    return (a.get("revision"), b.get("revision"))

r_bun, r_blood = state_op("disable", "/api/skills/parity-one/status",
    {"disabled": True, "expectedRevision": rev2_bun}, {"disabled": True, "expectedRevision": rev2_blood})
both("load disabled", "/api/skills/parity-one")
both("list after disable hides", "/api/skills?query=parity-one")
r_bun, r_blood = state_op("enable", "/api/skills/parity-one/status",
    {"disabled": False, "expectedRevision": r_bun}, {"disabled": False, "expectedRevision": r_blood})
both("load enabled", "/api/skills/parity-one")

# 5. Integrations and icon
r_bun, r_blood = state_op("integrations", "/api/skills/parity-one/integrations",
    {"integrations": ["github", "linear"], "expectedRevision": r_bun},
    {"integrations": ["github", "linear"], "expectedRevision": r_blood})
both("load integrations", "/api/skills/parity-one")
r_bun, r_blood = state_op("icon emoji", "/api/skills/parity-one/icon",
    {"icon": {"kind": "emoji", "value": "🧪"}, "expectedRevision": r_bun},
    {"icon": {"kind": "emoji", "value": "🧪"}, "expectedRevision": r_blood})
both("load icon", "/api/skills/parity-one")
both_bodies("bad icon", "/api/skills/parity-one/icon", method="PATCH",
     bun_body={"icon": {"kind": "nonsense"}, "expectedRevision": r_bun},
     blood_body={"icon": {"kind": "nonsense"}, "expectedRevision": r_blood})

# 6. Restore to first revision
r_bun, r_blood = state_op("restore", "/api/skills/parity-one/restore",
    {"revision": rev_bun, "expectedRevision": r_bun},
    {"revision": rev_blood, "expectedRevision": r_blood}, method="POST")
both("load restored", "/api/skills/parity-one")
both("history restored", "/api/skills/parity-one/history")

# 7. Archive
r_bun, r_blood = state_op("archive", "/api/skills/parity-one",
    {"expectedRevision": r_bun}, {"expectedRevision": r_blood}, method="DELETE")
both("load archived", "/api/skills/parity-one")
both("list archived hidden", "/api/skills?query=parity-one")
both("list archived admin include", "/api/skills?query=parity-one&includeArchived=true")

# 8. Bundle
both("bundle create", "/api/bundles/parity-bundle", method="PUT",
     body={"title": "Parity bundle", "description": "Bundle of parity skills", "members": ["parity-one", "commit-message"], "expectedRevision": None})
both("load bundle", "/api/skills/parity-bundle")
both("load bundle member", "/api/skills/commit-message")

# 9. Permissions and validation
both("reader cannot publish", "/api/skills/reader-owned", token=READER, method="PUT",
     body={"expectedRevision": None, "files": [mkfile("SKILL.md", skill_md("reader-owned", "Reader", "Reader owned skill", "# x\n"))]})
both("writer can publish", "/api/skills/writer-owned", token=WRITER, method="PUT",
     body={"expectedRevision": None, "files": [mkfile("SKILL.md", skill_md("writer-owned", "Writer", "Writer owned skill", "# x\n"))]}, checksum=True)
both("invalid id", "/api/skills/Bad_ID", method="PUT", body={"expectedRevision": None, "files": files})
bad_files = [{"path": "SKILL.md", "content": files[0]["content"], "sha256": "0" * 64, "size": files[0]["size"], "executable": False}]
both("bad checksum", "/api/skills/parity-bad", method="PUT", body={"expectedRevision": None, "files": bad_files})
both("missing skill md", "/api/skills/parity-nomd", method="PUT", body={"expectedRevision": None, "files": [mkfile("README.md", "hi")]})
both("invalid frontmatter", "/api/skills/parity-fm", method="PUT", body={"expectedRevision": None, "files": [mkfile("SKILL.md", "no frontmatter")]})
both("frontmatter name mismatch", "/api/skills/parity-mismatch", method="PUT",
     body={"expectedRevision": None, "files": [mkfile("SKILL.md", skill_md("other-name", "T", "D", "B"))]})

print("DONE errors=", errors)
sys.exit(1 if errors else 0)

