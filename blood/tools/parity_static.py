import hashlib, os, subprocess, sys

BUN, BLOOD = 4791, 4792
errors = 0

def fetch(port, path):
    cmd = ["curl", "-s", "-D", "-", "-o", "/tmp/static-body-%d" % port, f"http://127.0.0.1:{port}{path}"]
    raw = subprocess.check_output(cmd)
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.decode(errors="replace").split("\r\n")
    status = int(lines[0].split()[1]) if lines and len(lines[0].split()) > 1 else 0
    headers = {}
    for l in lines[1:]:
        if ":" in l:
            k, v = l.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    with open("/tmp/static-body-%d" % port, "rb") as f:
        data = f.read()
    return status, headers, data

paths = ["/bootstrap/SKILL.md", "/cli/skillbox.mjs", "/cli/package.mjs", "/favicon.svg", "/", "/settings", "/some/spa/route"]
assets = sorted(os.listdir("/srv/t3/skillbox-ref/dist/assets"))[:40]
for a in assets:
    if a.endswith((".js", ".css", ".woff2", ".png", ".svg")):
        paths.append("/assets/" + a)
        if len(paths) > 14:
            break
paths.append("/assets/does-not-exist-123.js")

for p in paths:
    sa, ha, ba = fetch(BUN, p)
    sb, hb, bb = fetch(BLOOD, p)
    same = sa == sb and hashlib.sha256(ba).hexdigest() == hashlib.sha256(bb).hexdigest()
    ct_same = ha.get("content-type") == hb.get("content-type")
    print(("SAME " if same else "DIFF ") + p, f"{sa}/{sb}", "bytes", len(ba), len(bb), "ct", ha.get("content-type"), "|", hb.get("content-type"))
    if not same or (p != "/favicon.svg" and not ct_same):
        errors += 1
print("DONE errors=", errors)
sys.exit(1 if errors else 0)
