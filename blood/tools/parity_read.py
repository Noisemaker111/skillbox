import json, subprocess, sys

ADMIN = "skillbox-admin-token-0123456789abcdef"
BUN = 4791
BLOOD = 4792

def req(port, path, token=ADMIN, method="GET", body=None, headers=None):
    cmd = ["curl", "-s", "-w", "\n%{http_code}", "-X", method,
           "-H", f"Authorization: Bearer {token}",
           "http://127.0.0.1:%d%s" % (port, path)]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "--data-binary", body]
    if headers:
        for k, v in headers.items():
            cmd += ["-H", f"{k}: {v}"]
    out = subprocess.check_output(cmd).decode()
    raw, code = out.rsplit("\n", 1)
    try:
        return int(code), json.loads(raw)
    except Exception:
        return int(code), raw

def norm(x):
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items() if k not in ("createdAt", "updatedAt", "lastAgentReadAt", "lastUsedAt")}
    if isinstance(x, list):
        return [norm(i) for i in x]
    return x

def compare(name, path, token=ADMIN, method="GET", body=None, headers=None):
    ca, a = req(BUN, path, token, method, body, headers)
    cb, b = req(BLOOD, path, token, method, body, headers)
    same = ca == cb and norm(a) == norm(b)
    print(("SAME " if same else "DIFF ") + f"{method} {path} ({ca} vs {cb})")
    if not same:
        if isinstance(a, dict) and isinstance(b, dict):
            for k in sorted(set(a) | set(b)):
                if norm(a.get(k)) != norm(b.get(k)):
                    print("  key", k, "bun=", json.dumps(a.get(k))[:400], "blood=", json.dumps(b.get(k))[:400])
        else:
            print("  bun  :", str(a)[:500])
            print("  blood:", str(b)[:500])
    return a, b

if __name__ == "__main__":
    _, sk = req(BUN, "/api/skills/pr-review")
    paths = [
        "/api/skills",
        "/api/skills?limit=500",
        "/api/skills?query=review",
        "/api/skills?limit=5&offset=3",
        "/api/skills?metrics=true&limit=3",
        "/api/skills?kind=bundle",
        "/api/skills?kind=skill&limit=2",
        "/api/skills/pr-review",
        "/api/skills/pr-review/bundle",
        "/api/skills/pr-review/history",
        "/api/skills/pr-review/file?revision=%s&path=SKILL.md" % sk["revision"],
        "/api/skills/pr-review/file?revision=%s&path=references/checklist.md" % sk["revision"],
        "/api/skills/pr-review/file?revision=%s&path=nope.md" % sk["revision"],
        "/api/skills/workflow-pack",
        "/api/skills/api-design/bundle",
        "/api/skill-references/da8340f9-3b77-4305-b7c4-5df1dd6b5819",
        "/api/skills/nope",
        "/api/skills/pr-review/history",
    ]
    for path in paths:
        compare("read", path)
