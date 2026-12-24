# Skillbox Blood server

A drop-in native rewrite of the Skillbox server in [Blood](https://github.com/anomalyco/blood).
Same Postgres schema and startup migrations, same HTTP/MCP wire contract, same static UI and CLI
assets, same env vars. The React/Vite UI is unchanged and still built with `bun run build`.

## Run

```bash
# from the repo root: build the unchanged React/Vite UI into dist/
bun install && bun run build

# build the Blood server (binary lands in blood/)
cd blood && blood build --release -o skillbox-server && cd ..

# run from the repo root so dist/, bootstrap/ and cli/ resolve
DATABASE_URL='postgres://skillbox:...@127.0.0.1:5432/skillbox?sslmode=disable' \
SKILLBOX_ADMIN_TOKEN='...' SKILLBOX_ORIGIN='http://127.0.0.1:4791' PORT=4791 \
./blood/skillbox-server
```

- Startup validates `SKILLBOX_ADMIN_TOKEN` (>= 32 chars), runs the full Drizzle-equivalent
  migration/backfill (blank databases and legacy databases, including encrypted/client/profile
  migration and harness backfill), then serves.
- `SKILLBOX_ADMIN_TOKEN_FILE` and `DATABASE_URL_FILE` are supported with the same conflict/read
  rules as the Bun server.
- Static files are read relative to the working directory (`bootstrap/`, `cli/`, `dist/`), or from
  `SKILLBOX_ROOT` when set.
- `SKILLBOX_WORKERS` (default `8`) sets the number of SO_REUSEPORT reactor shards. Each shard owns
  one persistent Postgres connection (matching the Bun server's `max: 8` pool), shared chat/vault
  state is in a process-wide shareable service, and the login rate limit is global across shards.
  `HOST` accepts IPv4 addresses (default `127.0.0.1`; `0.0.0.0` for every interface).

## Ported surface

Everything the Bun server exposes is implemented; no endpoint returns `501`.

- Auth: login/logout, sessions, admin bearer, client bearer, origin checks, global rate limit.
- Library reads: search/browse with grants, compatibility filter and metrics; skill load, bundle,
  file, history, references; `GET /api/skills/:id/manifest`, `GET /api/skill-compatibility`.
- Library writes: publish/update, disable/enable, integrations, icon, restore, archive, bundles,
  proposals and review, events, file validation, SHA-256 checksums, SKILL.md frontmatter
  parsing/emission, advisory-locked transactions.
- Recommendations: `POST /api/skill-recommendations` and MCP `recommend_skills`, including the
  deterministic search fallback contract (`not_configured`, `rate_limited`, `busy`,
  `catalog_limit`, `timeout`, `authentication_failed`, `invalid_response`, `configuration_changed`,
  `catalog_changed`) and outbound Vercel AI Gateway / TypeSafe AI / OpenRouter Jev evaluation.
- AI gateway settings: `GET/PUT /api/settings/ai-gateway` with AES-256-GCM sealed
  `workspace_settings` rows (byte-compatible with the Bun server's `secret-storage.ts`, verified
  both directions) and provider key separation.
- Executor: `GET/PUT /api/settings/executor`, connect/callback/disconnect/integrations, sealed
  endpoint/token/OAuth state, protected-resource + authorization-server discovery, dynamic client
  registration, PKCE authorization code exchange, token refresh, and Streamable HTTP MCP
  `execute` inventory aggregation.
- GitHub import: `POST /api/imports/github/preview|publish` with public GitHub URL parsing,
  commit-pinned resolution, recursive tree validation, excluded paths, Git blob SHA-1 checks,
  LFS rejection, embedded-secret blocking, strict package audit, 30s deadline, active/rate import
  limits, and source provenance stored on revisions/restores.
- MCP: legacy protocol versions (`2025-03-26`, `2025-06-18`, `2025-11-25`) and the modern
  `2026-07-28` Skills extension (private manifests, `skills/list`, `skills/get`,
  `resources/list`, `resources/templates/list`, `resources/read`, `server/discover`, header/body
  validation and envelope errors). Tools match the Bun schemas and permissions; `recommend_skills`
  is implemented.
- Static: `/bootstrap/SKILL.md`, `/cli/*.mjs`, `/assets/*`, `/favicon.svg`, SPA fallback; health:
  `GET /healthz`.

## Parity verification

All scripts run on the Linux dev box from the repo checkout/cached worktree against two identical
copies of the seeded database, with Bun on `4791` and Blood on `4792`. Reset both with the seeded
SQL and restart both servers before each suite (`/tmp/reset-skillbox.sh` in the dev setup).

```bash
python3 tools/parity_read.py     # 18/18 GET endpoints same
python3 tools/parity_write.py    # publish/update/disable/icon/restore/archive/bundles/validation: 0 diffs
python3 tools/parity_access.py   # profiles/clients/proposals/events: 0 diffs
python3 tools/parity_mcp.py      # legacy MCP initialize/tools/list/tools/call: 15/15 same
python3 tools/parity_static.py   # static files + SPA fallback: 0 diffs
python3 tools/parity_mcp2.py     # manifests, compatibility, resources, modern Skills MCP, recommendations: 45/45 same
python3 tools/parity_ops.py      # AI gateway settings, executor settings/OAuth failure paths, sealed rows: 37/37 same
python3 tools/parity_boot.py     # startup secret errors + legacy DB migration/backfill: 10/10 same
python3 tools/parity_github.py   # live GitHub preview/publish/restore parity (needs public GitHub API quota)
python3 tools/bench.py 1200 16 tools/bench-results.json
```

`tools/seed.ts` creates the seeded library used in parity/benchmark runs (33 entries, profiles,
clients, proposals flow). `tools/bench-results.json` is the raw result from the saved run
(`1200` requests/round, `16` concurrent connections, 3 alternating A/B rounds, Bun 1.4.5, Blood
0.0.19, Postgres 16.15; host load average recorded per round in the file).

## Measured on the dev box (same host, same DB schema/data, same dist assets, alternating rounds)

`tools/bench-results.json` — 1200 requests per round, 16 concurrent clients, 3 paired alternating
rounds, warm steady-state after equal warmup; fresh-process startup measured separately with 5
alternating samples. Workload parity: **8/8 endpoints return semantically identical JSON** for
both servers (1/8 byte-identical; the rest differ only in JSON key order/whitespace). Host load
average during timed rounds was 7.55–8.96 on 8 cores (shared dev box); both servers saw the same
background load in paired rounds. Chart: `tools/bench.png` (spec `tools/bench-chart.json`,
verified by `bench-chart render`). Visual explainer: `tools/bench-infographic.html`
(architecture diagram, how the bench ran, and what is / is not apples-to-apples).
Post-ready card: `tools/bench-post.png` (source `tools/bench-post.html`, 2400×1350).

| | Bun server | Blood server |
|---|---:|---:|
| Binary/runtime on disk | Bun 102.4 MiB + `node_modules` 196.6 MiB | 3.28 MiB single binary |
| Fresh process start to `/healthz` | 405 ms avg (387–418) | **53 ms avg (48–62)** |
| Idle RSS / PSS | 111.8 MiB / 109.4 MiB | **7.36 MiB / 5.79 MiB** |
| Peak RSS / PSS under load | 165.6 MiB / 153.9 MiB | **7.89 MiB / 6.32 MiB** |
| Server CPU per request | 3.09 ms | **0.32 ms** |
| Throughput (16 concurrent clients) | 257.2 req/s | **662.3 req/s** |
| Latency p50 / p95 / p99 | 59.0 / 95.4 / 115.5 ms | **18.8 / 65.0 / 90.3 ms** |

Static `dist/` assets are identical for both (~881 KiB). Blood uses ~9.6× less server CPU,
~24× less peak PSS, ~2.6× higher throughput and ~7.6× faster fresh-process startup while serving
the same seeded library and workload. The earlier single-reactor Blood build lost at 16
connections; the 8-shard build fixes that by overlapping Postgres waits across shards.

## Known differences / caveats

- JSON responses are semantically identical but not byte-identical: Blood emits some fields in a
  different key order/whitespace than Bun (1/8 workload responses byte-identical; 8/8 parsed
  JSON equal). Content-Length/bandwidth differs by <1% and is not claimed as a win.
- Validation failures return the same status and `error` string as Bun, but do not reproduce Zod's
  per-field `issues` array.
- Blood's `std.crypto`/TLS are flagged pre-alpha and unaudited upstream. This server uses SHA-256
  for token/file hashing, AES-256-GCM for sealed settings (verified compatible with Bun both
  ways), and outbound HTTPS for the optional GitHub import, AI gateway recommendations, and
  Executor OAuth/MCP integrations. Keep inbound TLS at the existing reverse proxy; treat
  production reliance on the outbound TLS path with the same upstream caveat.
- The Executor live OAuth/MCP flow is implemented (discovery, DCR, PKCE, refresh, Streamable
  HTTP) but local parity tests exercise settings, sealing, disconnect, and failure paths rather
  than a live third-party Executor account.
- `tools/parity_github.py` needs public GitHub API quota; preview/publish-new parity was verified
  live before the hourly unauthenticated API limit, and publish-update/restore are also covered by
  the write parity suite.
