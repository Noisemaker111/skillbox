#!/usr/bin/env python3
"""Apples-to-apples local benchmark: Bun skillbox vs Blood skillbox server.

Runs on the same host, same cwd/static build, same seeded schema/data (two identical
database copies), same HTTP workload, alternating paired rounds. The load generator is
Bun (tools/loadgen.mjs) so the client is not the bottleneck. Measures latency,
throughput, server CPU time and peak PSS/RSS from /proc.
"""
import http.client, json, os, pathlib, subprocess, sys, threading, time

ADMIN = "skillbox-admin-token-0123456789abcdef"
BUN = 4791
BLOOD = 4792
ROOT = "/srv/t3/skillbox-ref"
BUN_BIN = "/srv/t3/.local/share/mise/installs/bun/1.4.5/bin/bun"
BLOOD_BIN = ROOT + "/skillbox-server-release"
TOOLS = os.path.dirname(os.path.abspath(__file__))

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
        return int(parts[11]) + int(parts[12])  # utime + stime, clock ticks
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
    before = server_snapshot(pid)
    stats = run_loadgen(port, requests, workers, rev)
    after = server_snapshot(pid)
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

def startup_samples(samples=3):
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

if __name__ == "__main__":
    requests = int(sys.argv[1]) if len(sys.argv) > 1 else 1200
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else 16
    bun_pid, blood_pid = find_pids()
    if not bun_pid or not blood_pid:
        print("could not find server pids", bun_pid, blood_pid); sys.exit(2)
    rev = get_rev(BUN)
    assert rev == get_rev(BLOOD), "DB copies differ"
    run_loadgen(BUN, 48, 4, rev); run_loadgen(BLOOD, 48, 4, rev)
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
        "host": {"nproc": os.cpu_count(), "loadavg": os.getloadavg()},
        "requests_per_round": requests, "workers": workers,
        "idle": idle, "startup": startup_samples(3),
        "disk_kb": {
            "bun_runtime_binary": disk_kb(BUN_BIN),
            "skillbox_node_modules": disk_kb(ROOT + "/node_modules"),
            "blood_binary": disk_kb(BLOOD_BIN),
            "dist_static_both": disk_kb(ROOT + "/dist"),
        },
        "binaries": {
            "bun_version": subprocess.check_output([BUN_BIN, "--version"]).decode().strip(),
            "blood_binary_sha256": subprocess.check_output(["sha256sum", BLOOD_BIN]).decode().split()[0],
        },
        "rounds": rounds,
    }
    dest = sys.argv[3] if len(sys.argv) > 3 else "tools/bench-results.json"
    pathlib.Path(dest).write_text(json.dumps(out, indent=2))
    print("WROTE", dest)
