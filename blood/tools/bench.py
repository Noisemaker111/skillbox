#!/usr/bin/env python3
"""Apples-to-apples local benchmark: Bun skillbox vs Blood skillbox server.

Runs on the same host, same cwd/static build, same seeded schema/data (two identical
database copies), same HTTP/MCP workload, alternating paired rounds. The load generator is
Bun (tools/loadgen.mjs) so the client is not the bottleneck. Measures latency,
throughput, server CPU time, peak PSS/RSS from /proc, process startup, and verifies that
both servers return semantically identical JSON for every endpoint in the workload.
"""
import hashlib, http.client, json, os, pathlib, subprocess, sys, threading, time

ADMIN = "skillbox-admin-token-0123456789abcdef"
BUN = 4791
BLOOD = 4792
ROOT = "/srv/t3/skillbox-ref"
BUN_BIN = "/srv/t3/.local/share/mise/installs/bun/1.4.5/bin/bun"
BLOOD_BIN = ROOT + "/skillbox-server-release"
TOOLS = os.path.dirname(os.path.abspath(__file__))
WORKLOAD = [
    ("GET", "/api/skills?limit=500", None),
    ("GET", "/api/skills?query=review", None),
    ("GET", "/api/skills/pr-review", None),
    ("GET", "/api/skills/pr-review/file?revision={rev}&path=SKILL.md", None),
    ("GET", "/api/skills/pr-review/bundle?revision={rev}", None),
    ("GET", "/api/skills/workflow-pack", None),
    ("POST", "/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "load_skill", "arguments": {"id": "commit-message"}}})),
    ("GET", "/api/skills?query=workflow&limit=20", None),
]

def rss_kb(pid):
    try:
        for line in open(f"/proc/{pid}/status"):
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    except Exception:
        pass
    return 0

def hwm_kb(pid):
    try:
        for line in open(f"/proc/{pid}/status"):
            if line.startswith("VmHWM:"):
                return int(line.split()[1])
    except Exception:
        pass
    return 0

def pss_kb(pid):
    try:
        for line in open(f"/proc/{pid}/smaps_rollup"):
            if line.startswith("Pss:"):
                return int(line.split()[1])
    except Exception:
        pass
    return rss_kb(pid)

def cpu_ticks(pid):
    try:
        parts = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
        return int(parts[11]) + int(parts[12])  # utime + stime (all threads), clock ticks
    except Exception:
        return 0

def find_pids():
    out = subprocess.check_output(["pgrep", "-af", "."]).decode()
    bun_pid = blood_pid = None
    for line in out.splitlines():
        pid, _, cmd = line.partition(" ")
        if cmd == "bun src/server/index.ts" and bun_pid is None:
            bun_pid = int(pid)
        if "./skillbox-server-release" in cmd and "pgrep" not in cmd and blood_pid is None:
            blood_pid = int(pid)
    return bun_pid, blood_pid

def get_rev(port):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("GET", "/api/skills/pr-review", headers={"Authorization": f"Bearer {ADMIN}"})
    r = conn.getresponse(); data = json.loads(r.read()); conn.close()
    return data["revision"]

def raw_request(port, method, path, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Authorization": f"Bearer {ADMIN}"}
    if body is not None:
        headers["Content-Type"] = "application/json"
        headers["Accept"] = "application/json, text/event-stream"
    conn.request(method, path, body=body, headers=headers)
    r = conn.getresponse(); data = r.read(); conn.close()
    return r.status, data

def normalized_json(body):
    return json.loads(body)

def verify_workload_parity(rev):
    mismatches = []
    same_exact_bytes = 0
    total = len(WORKLOAD)
    for i, (method, path_t, body) in enumerate(WORKLOAD):
        path = path_t.format(rev=rev)
        ca, ba = raw_request(BUN, method, path, body)
        cb, bb = raw_request(BLOOD, method, path, body)
        eq = ca == cb
        if eq:
            try:
                ja, jb = normalized_json(ba), normalized_json(bb)
                if method == "POST" and isinstance(ja, dict) and isinstance(jb, dict) and "result" in ja and "result" in jb:
                    ta = ja["result"]["content"][0].get("text")
                    tb = jb["result"]["content"][0].get("text")
                    if isinstance(ta, str) and isinstance(tb, str):
                        ja = {**ja, "result": {**ja["result"], "content": [{"type": "text", "text": json.loads(ta)}]}}
                        jb = {**jb, "result": {**jb["result"], "content": [{"type": "text", "text": json.loads(tb)}]}}
                eq = ja == jb
            except Exception as e:
                eq = False
        if ba == bb:
            same_exact_bytes += 1
        if not eq:
            mismatches.append({"index": i, "method": method, "path": path_t, "status": [ca, cb]})
    return {
        "endpoints": total,
        "semantic_json_equal": total - len(mismatches),
        "exact_bytes_equal": same_exact_bytes,
        "mismatches": mismatches,
    }

def server_snapshot(pid):
    return {"pid": pid, "rss_kb": rss_kb(pid), "pss_kb": pss_kb(pid), "hwm_kb": hwm_kb(pid), "cpu_ticks": cpu_ticks(pid)}

def run_loadgen(port, requests, workers, rev):
    out = subprocess.check_output([BUN_BIN, os.path.join(TOOLS, "loadgen.mjs"), str(port), str(requests), str(workers), rev, ADMIN])
    return json.loads(out.decode().strip().splitlines()[-1])

def measure_round(label, port, pid, requests, workers, rev):
    sampler_stop = threading.Event()
    peak = {"pss": 0, "rss": 0}
    def sample():
        while not sampler_stop.is_set():
            peak["pss"] = max(peak["pss"], pss_kb(pid))
            peak["rss"] = max(peak["rss"], rss_kb(pid))
            time.sleep(0.02)
    th = threading.Thread(target=sample, daemon=True)
    th.start()
    load_before = list(os.getloadavg())
    before = server_snapshot(pid)
    stats = run_loadgen(port, requests, workers, rev)
    after = server_snapshot(pid)
    load_after = list(os.getloadavg())
    sampler_stop.set(); th.join()
    cpu_s = (after["cpu_ticks"] - before["cpu_ticks"]) / os.sysconf("SC_CLK_TCK")
    ok = stats["ok"]
    return {
        "label": label, "requests": requests, "workers": workers,
        "wall_s": stats["wall_s"], "ok": ok, "errors": stats["errors"],
        "rps": stats["rps"], "p50_ms": stats["p50_ms"], "p95_ms": stats["p95_ms"], "p99_ms": stats["p99_ms"],
        "avg_ms": stats["avg_ms"], "bytes": stats["bytes"],
        "server_cpu_s": round(cpu_s, 2),
        "server_cpu_ms_per_req": round(cpu_s * 1000 / ok, 3) if ok else 0,
        "peak_pss_kb": peak["pss"], "peak_rss_kb": peak["rss"],
        "end_rss_kb": after["rss_kb"], "end_pss_kb": after["pss_kb"], "end_hwm_kb": after["hwm_kb"],
        "loadavg_before": [round(x, 2) for x in load_before],
        "loadavg_after": [round(x, 2) for x in load_after],
    }

def wait_health(port, proc, timeout=20):
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < timeout:
        if proc.poll() is not None:
            return None
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.5)
            conn.request("GET", "/healthz")
            r = conn.getresponse(); r.read(); conn.close()
            if r.status == 200:
                return (time.perf_counter() - t0) * 1000
        except Exception:
            time.sleep(0.01)
    return None

def startup_samples(samples=5):
    results = {"bun_ms": [], "blood_ms": []}
    env_base = dict(os.environ)
    for i in range(samples):
        order = [("bun", 4891), ("blood", 4892)] if i % 2 == 0 else [("blood", 4892), ("bun", 4891)]
        for who, port in order:
            env = dict(env_base)
            env.update({
                "DATABASE_URL": "postgres://skillbox:skillbox@127.0.0.1:55432/skillbox_ref" if who == "bun" else "postgres://skillbox:skillbox@127.0.0.1:55432/skillbox_blood?sslmode=disable",
                "SKILLBOX_ADMIN_TOKEN": "skillbox-admin-token-0123456789abcdef",
                "SKILLBOX_ORIGIN": "http://127.0.0.1:4791",
                "HOST": "127.0.0.1", "PORT": str(port),
            })
            cmd = [BUN_BIN, "src/server/index.ts"] if who == "bun" else [BLOOD_BIN]
            proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            ms = wait_health(port, proc, timeout=20)
            try: os.killpg(proc.pid, 15)
            except Exception: pass
            try: proc.wait(timeout=5)
            except Exception:
                try: os.killpg(proc.pid, 9)
                except Exception: pass
            results["bun_ms" if who == "bun" else "blood_ms"].append(round(ms, 1) if ms is not None else None)
    return results

def disk_kb(path):
    if os.path.isfile(path): return round(os.path.getsize(path) / 1024, 1)
    total = 0
    for dp, _, fs in os.walk(path):
        for f in fs:
            try: total += os.path.getsize(os.path.join(dp, f))
            except Exception: pass
    return round(total / 1024, 1)

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def tree_hash(root):
    h = hashlib.sha256()
    for dp, dns, fs in os.walk(root):
        dns.sort()
        for f in sorted(fs):
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, root).replace("\\", "/")
            h.update(rel.encode()); h.update(b"\0")
            try: h.update(hashlib.sha256(open(p, "rb").read()).digest())
            except Exception: pass
    return h.hexdigest()

def blood_sources_hash():
    import glob
    src_dir = os.path.dirname(TOOLS)
    h = hashlib.sha256()
    for p in sorted(glob.glob(os.path.join(src_dir, "*.blood"))):
        h.update(os.path.basename(p).encode()); h.update(b"\0")
        h.update(hashlib.sha256(open(p, "rb").read()).digest())
    return h.hexdigest()

def host_info():
    def read(p, d=""):
        try: return open(p).read().strip()
        except Exception: return d
    return {
        "nproc": os.cpu_count(),
        "loadavg": [round(x, 2) for x in os.getloadavg()],
        "cpu": next((l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name")), "unknown"),
        "ram_kb": int(next(l.split()[1] for l in open("/proc/meminfo") if l.startswith("MemTotal"))),
        "kernel": os.uname().release,
    }

if __name__ == "__main__":
    requests = int(sys.argv[1]) if len(sys.argv) > 1 else 1200
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else 16
    dest = sys.argv[3] if len(sys.argv) > 3 else "tools/bench-results.json"
    bun_pid, blood_pid = find_pids()
    if not bun_pid or not blood_pid:
        print("could not find server pids", bun_pid, blood_pid); sys.exit(2)
    rev = get_rev(BUN)
    assert rev == get_rev(BLOOD), "DB copies differ"
    # Warm both servers and open their connections, then verify workload output parity.
    run_loadgen(BUN, 48, 4, rev); run_loadgen(BLOOD, 48, 4, rev)
    parity = verify_workload_parity(rev)
    if parity["mismatches"]:
        print("WORKLOAD PARITY MISMATCH", parity); sys.exit(2)
    # More warmup after parity requests so JIT/buffers are equally warm.
    run_loadgen(BUN, 96, 8, rev); run_loadgen(BLOOD, 96, 8, rev)
    idle = {"bun": server_snapshot(bun_pid), "blood": server_snapshot(blood_pid)}
    rounds = []
    for r in range(3):
        order = [("bun", BUN, bun_pid), ("blood", BLOOD, blood_pid)] if r % 2 == 0 else [("blood", BLOOD, blood_pid), ("bun", BUN, bun_pid)]
        for label, port, pid in order:
            res = measure_round(label, port, pid, requests, workers, rev)
            res["round"] = r + 1
            rounds.append(res)
            print(json.dumps(res))
            time.sleep(0.4)
    out = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "host": host_info(),
        "requests_per_round": requests, "workers": workers,
        "methodology": {
            "pairedAlternatingRounds": 3,
            "warmup": {"before_parity": "48 requests x 4 workers each", "after_parity": "96 requests x 8 workers each"},
            "workloadParity": parity,
            "cacheState": "warm: both servers run against identical seeded Postgres copies and repeat the same mixed HTTP/MCP workload; fresh-process startup is measured separately",
            "coldStartMeasured": True,
        },
        "idle": idle, "startup": startup_samples(5),
        "disk_kb": {
            "bun_runtime_binary": disk_kb(BUN_BIN),
            "skillbox_node_modules": disk_kb(ROOT + "/node_modules"),
            "blood_binary": disk_kb(BLOOD_BIN),
            "dist_static_both": disk_kb(ROOT + "/dist"),
        },
        "binaries": {
            "bun_version": subprocess.check_output([BUN_BIN, "--version"]).decode().strip(),
            "blood_binary_sha256": sha256_file(BLOOD_BIN),
        },
        "inputs": {
            "reference_commit": subprocess.check_output(["git", "-C", ROOT, "rev-parse", "HEAD"]).decode().strip(),
            "reference_server_tree_sha256": tree_hash(ROOT + "/src/server"),
            "reference_tree_sha256": tree_hash(ROOT + "/src"),
            "blood_sources_sha256": blood_sources_hash(),
            "seed_sql_sha256": sha256_file("/tmp/skillbox-seed.sql"),
            "dist_tree_sha256": tree_hash(ROOT + "/dist"),
        },
        "command": "python3 tools/bench.py %d %d tools/bench-results.json" % (requests, workers),
        "rounds": rounds,
    }
    pathlib.Path(dest).write_text(json.dumps(out, indent=2))
    print("WROTE", dest)
