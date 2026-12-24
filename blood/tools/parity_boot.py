#!/usr/bin/env python3
"""Parity checks for startup secret handling and migration of legacy databases."""
import http.client, json, os, signal, subprocess, sys, tempfile, time

ROOT = "/srv/t3/skillbox-ref"
BLOOD = "/srv/t3/.cache/blood-t3/blood-d8928428/skillbox-server"
BUN_BIN = "/srv/t3/.local/share/mise/installs/bun/1.4.5/bin/bun"
TOKEN = "skillbox-admin-token-0123456789abcdef"
errors = 0

def check(name, cond, detail=""):
    global errors
    if cond: print("SAME", name)
    else:
        errors += 1; print("FAIL", name, detail)

def run_start(cmd, env, timeout=8):
    e = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp")}
    e.update(env)
    p = subprocess.run(cmd, cwd=ROOT, env=e, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stderr or "") + (p.stdout or "")

def first_err(out):
    for line in out.splitlines():
        t = line.strip()
        for prefix in ("Error: ", "error: "):
            if t.startswith(prefix):
                return "Error: " + t[len(prefix):]
    return out.strip().splitlines()[0] if out.strip() else ""

def cmd_bun(): return [BUN_BIN, "src/server/index.ts"]
def cmd_blood(): return [BLOOD]

cases = [
    ("missing token", {"DATABASE_URL": "postgres://skillbox:skillbox@127.0.0.1:55432/skillbox_ref"}, "Error: Set SKILLBOX_ADMIN_TOKEN to at least 32 random characters"),
    ("short token", {"DATABASE_URL": "postgres://skillbox:skillbox@127.0.0.1:55432/skillbox_ref", "SKILLBOX_ADMIN_TOKEN": "short"}, "Error: Set SKILLBOX_ADMIN_TOKEN to at least 32 random characters"),
]
with tempfile.TemporaryDirectory() as td:
    tok = os.path.join(td, "tok"); open(tok, "w").write(TOKEN + "\n")
    dburl = os.path.join(td, "db"); open(dburl, "w").write("postgres://skillbox:skillbox@127.0.0.1:55432/skillbox_ref\n")
    cases += [
        ("both token sources", {"DATABASE_URL": "postgres://skillbox:skillbox@127.0.0.1:55432/skillbox_ref", "SKILLBOX_ADMIN_TOKEN": TOKEN, "SKILLBOX_ADMIN_TOKEN_FILE": tok}, "Error: Set either SKILLBOX_ADMIN_TOKEN or SKILLBOX_ADMIN_TOKEN_FILE, not both"),
        ("missing token file", {"DATABASE_URL": "postgres://skillbox:skillbox@127.0.0.1:55432/skillbox_ref", "SKILLBOX_ADMIN_TOKEN_FILE": os.path.join(td, "missing")}, "Error: Cannot read SKILLBOX_ADMIN_TOKEN_FILE"),
        ("both database sources", {"DATABASE_URL": "postgres://skillbox:skillbox@127.0.0.1:55432/skillbox_ref", "DATABASE_URL_FILE": dburl, "SKILLBOX_ADMIN_TOKEN": TOKEN}, "Error: Set either DATABASE_URL or DATABASE_URL_FILE, not both"),
        ("missing database file", {"DATABASE_URL_FILE": os.path.join(td, "missing"), "SKILLBOX_ADMIN_TOKEN": TOKEN}, "Error: Cannot read DATABASE_URL_FILE"),
    ]
    for name, env, want in cases:
        rb, ob = run_start(cmd_bun(), env)
        rl, ol = run_start(cmd_blood(), env)
        check("boot " + name, rb != 0 and rl != 0 and first_err(ob) == want and first_err(ol) == want, f"bun=({rb},{first_err(ob)}) blood=({rl},{first_err(ol)})")

# ---- legacy migration ----
def psql(db, sql):
    p = subprocess.run(["docker", "exec", "skillbox-pg", "psql", "-U", "skillbox", "-d", db, "-v", "ON_ERROR_STOP=1", "-At", "-c", sql], capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(p.stderr)
    return p.stdout.strip()

def recreate(db):
    psql("postgres", f'DROP DATABASE IF EXISTS {db}')
    psql("postgres", f'CREATE DATABASE {db}')

SCHEMA = """
CREATE TABLE skills (id text PRIMARY KEY,title text NOT NULL,description text NOT NULL,tags jsonb NOT NULL DEFAULT '[]',revision text NOT NULL,search_text text NOT NULL,updated_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE revisions (id text PRIMARY KEY,skill_id text NOT NULL REFERENCES skills(id),metadata jsonb NOT NULL,files jsonb NOT NULL,checksum text NOT NULL,message text NOT NULL,author text NOT NULL,created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE clients (id text PRIMARY KEY,name text NOT NULL,token_hash text NOT NULL UNIQUE,role text NOT NULL DEFAULT 'reader',all_skills boolean NOT NULL DEFAULT false,skill_ids jsonb NOT NULL DEFAULT '[]',active boolean NOT NULL DEFAULT true,created_at timestamptz NOT NULL DEFAULT now());
"""
FILES = json.dumps([{"path": "SKILL.md", "content": "LS0tCm5hbWU6IGRlbW8KZGVzY3JpcHRpb246IERlbW8KLS0tCg==", "sha256": "0" * 64, "size": 27, "executable": False}])
META = json.dumps({"frontmatter": {"name": "demo", "description": "Demo", "compatibility": "Works with Cursor"}})

def seed_legacy(db):
    for stmt in SCHEMA.strip().split(";\n"):
        if stmt.strip(): psql(db, stmt)
    psql(db, f"INSERT INTO skills(id,title,description,revision,search_text) VALUES ('demo','Demo','Demo skill','r1','demo')")
    psql(db, f"INSERT INTO revisions(id,skill_id,metadata,files,checksum,message,author) VALUES ('r1','demo',$${META}$$::jsonb,$${FILES}$$::jsonb,'c','init','admin')")
    psql(db, "INSERT INTO clients(id,name,token_hash,role,all_skills,skill_ids,created_at) VALUES ('c1','Reader A','h1','reader',false,'[\"b\",\"a\"]','2025-01-01'),('c2','Writer A','h2','writer',false,'[\"a\",\"b\"]','2025-01-02'),('c3','All reader','h3','reader',true,'[]','2025-01-03'),('c4','All writer','h4','writer',true,'[]','2025-01-04'),('c5','Empty reader','h5','reader',false,'[]','2025-01-05')")

recreate("legacy_bun"); recreate("legacy_blood")
seed_legacy("legacy_bun"); seed_legacy("legacy_blood")

bun_script = 'const { migrate } = await import("/srv/t3/skillbox-ref/src/server/db.ts"); await migrate(); process.exit(0);'
env = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp"), "DATABASE_URL": "postgres://skillbox:skillbox@127.0.0.1:55432/legacy_bun"}
p = subprocess.run([BUN_BIN, "-e", bun_script], cwd=ROOT, env=env, capture_output=True, text=True)
if p.returncode != 0:
    print("Bun migrate failed", p.stderr[:500]); sys.exit(2)

benv = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp"), "DATABASE_URL": "postgres://skillbox:skillbox@127.0.0.1:55432/legacy_blood?sslmode=disable", "SKILLBOX_ADMIN_TOKEN": TOKEN, "HOST": "127.0.0.1", "PORT": "4797", "SKILLBOX_WORKERS": "1"}
proc = subprocess.Popen(cmd_blood(), cwd=ROOT, env=benv, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)
try:
    r = subprocess.run(["curl", "-sf", "--retry", "100", "--retry-connrefused", "--retry-delay", "0", "-m", "20", "http://127.0.0.1:4797/healthz"], capture_output=True)
    ok = r.returncode == 0
except Exception:
    ok = False
try: os.killpg(proc.pid, 9)
except Exception: pass
try: proc.wait(timeout=5)
except Exception: pass
if not ok:
    print("Blood migrate server failed", proc.stderr.read().decode()[:500] if proc.stderr else ""); sys.exit(2)

def snapshot(db):
    profiles = psql(db, "SELECT id||'|'||name||'|'||all_skills||'|'||skill_ids::text||'|'||permissions::text FROM profiles ORDER BY id")
    clients = psql(db, "SELECT id||'|'||coalesce(profile_id,'NULL') FROM clients ORDER BY id")
    skills = psql(db, "SELECT id||'|'||compatibility||'|'||harness_policy::text||'|'||(package_metrics IS NOT NULL)::text FROM skills ORDER BY id")
    settings = psql(db, "SELECT id||'|'||value::text FROM workspace_settings WHERE id='harness_policy_backfill'")
    return {"profiles": profiles, "clients": clients, "skills": skills, "settings": settings}

sb, sl = snapshot("legacy_bun"), snapshot("legacy_blood")
for k in sb:
    check("legacy migrate " + k, sb[k] == sl[k], f"\n bun  ={sb[k]}\n blood={sl[k]}")
print("DONE errors=", errors)
sys.exit(1 if errors else 0)
