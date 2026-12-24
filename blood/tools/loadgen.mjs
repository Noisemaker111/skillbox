// HTTP load generator for skillbox benchmark. Usage:
//   bun loadgen.mjs PORT TOTAL CONCURRENCY REVISION [ADMIN_TOKEN]
const [port, totalArg, concurrencyArg, rev, tokenArg] = process.argv.slice(2);
const PORT = Number(port);
const TOTAL = Number(totalArg);
const CONCURRENCY = Number(concurrencyArg);
const TOKEN = tokenArg || "skillbox-admin-token-0123456789abcdef";
const BASE = `http://127.0.0.1:${PORT}`;
const mcpBody = JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name: "load_skill", arguments: { id: "commit-message" } } });
const workload = [
  { method: "GET", path: "/api/skills?limit=500" },
  { method: "GET", path: "/api/skills?query=review" },
  { method: "GET", path: "/api/skills/pr-review" },
  { method: "GET", path: `/api/skills/pr-review/file?revision=${rev}&path=SKILL.md` },
  { method: "GET", path: `/api/skills/pr-review/bundle?revision=${rev}` },
  { method: "GET", path: "/api/skills/workflow-pack" },
  { method: "POST", path: "/mcp", body: mcpBody, headers: { "Content-Type": "application/json", Accept: "application/json, text/event-stream" } },
  { method: "GET", path: "/api/skills?query=workflow&limit=20" },
];
const auth = { Authorization: `Bearer ${TOKEN}` };
let next = 0;
const latencies = [];
let errors = 0;
let bytes = 0;
let barrierCount = 0;
let release;
const barrier = new Promise((resolve) => { release = resolve; });

async function worker() {
  barrierCount += 1;
  if (barrierCount === CONCURRENCY) release();
  await barrier;
  const local = [];
  while (true) {
    const i = next++;
    if (i >= TOTAL) break;
    const req = workload[i % workload.length];
    const started = performance.now();
    try {
      const res = await fetch(BASE + req.path, {
        method: req.method,
        headers: { ...auth, ...(req.headers || {}) },
        body: req.body,
      });
      const buf = await res.arrayBuffer();
      if (res.status !== 200) errors += 1;
      else { bytes += buf.byteLength; local.push(performance.now() - started); }
    } catch {
      errors += 1;
    }
  }
  latencies.push(local);
}

const t0 = performance.now();
await Promise.all(Array.from({ length: CONCURRENCY }, () => worker()));
const wallMs = performance.now() - t0;
const all = latencies.flat().sort((a, b) => a - b);
const pct = (p) => all.length ? all[Math.min(all.length - 1, Math.round((p / 100) * (all.length - 1)))] : 0;
const avg = all.length ? all.reduce((a, b) => a + b, 0) / all.length : 0;
console.log(JSON.stringify({
  ok: all.length, errors, bytes,
  wall_s: +(wallMs / 1000).toFixed(3),
  rps: +(all.length / (wallMs / 1000)).toFixed(1),
  p50_ms: +pct(50).toFixed(2), p95_ms: +pct(95).toFixed(2), p99_ms: +pct(99).toFixed(2), avg_ms: +avg.toFixed(2),
}));
