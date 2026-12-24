# Skillbox Blood server

A drop-in native rewrite of the Skillbox server in [Blood](https://github.com/anomalyco/blood).
Same Postgres schema, same HTTP/MCP wire contract, same static UI and CLI assets, same cwd layout.
The React/Vite UI is unchanged and still built with `bun run build`.

## Run

```bash
# from the repo root, with the existing Skillbox Postgres schema already migrated
blood build --release -o skillbox-server
DATABASE_URL='postgres://skillbox:...@127.0.0.1:5432/skillbox?sslmode=disable' \
SKILLBOX_ADMIN_TOKEN='...' SKILLBOX_ORIGIN='http://127.0.0.1:4791' PORT=4791 \
./skillbox-server
```

Environment variables are the same as the Bun server (`DATABASE_URL`, `SKILLBOX_ADMIN_TOKEN`,
`SKILLBOX_ORIGIN`, `SKILLBOX_ALLOWED_ORIGINS`, `HOST`, `PORT`). Static files are read relative to
the working directory (`bootstrap/`, `cli/`, `dist/`), or from `SKILLBOX_ROOT` when set.

The Blood binary keeps one persistent Postgres connection for the lifetime of the reactor, resets it
after an error/aborted transaction, and closes it via the layer's `defer` when the server stops.
Pooling is not implemented yet; the HTTP reactor is single-threaded, so under high concurrency the
Bun server overlaps database waits across requests while Blood serializes them (see benchmark).

## Ported surface

- Auth: `POST /api/login`, `POST /api/logout`, `GET /api/me`, admin bearer, client bearer, sessions,
  origin checks, rate limit.
- Library reads: `GET /api/skills` (search/browse, grants, compatibility filter, metrics),
  `GET /api/skills/:id` (load + bundle composition + references), `GET /api/skills/:id/bundle`,
  `GET /api/skills/:id/file`, `GET /api/skills/:id/history`,
  `GET /api/skill-references/:referenceId`.
- Library writes: `PUT /api/skills/:id`, `PATCH /api/skills/:id/status|icon|integrations`,
  `DELETE /api/skills/:id`, `POST /api/skills/:id/restore`, `PUT /api/bundles/:id` — including file
  validation, SHA-256 checksums, SKILL.md frontmatter parsing/emission, metrics, bundle graph cycle
  checks and advisory-locked transactions.
- Access: profiles, clients, proposals (create/list/detail/review), events.
- MCP: `POST /mcp` initialize, tools/list (permission-aware, identical JSON schemas),
  tools/call `search_skills`, `load_skill`, `read_skill_file`, `report_skill_use`, `upsert_skill`,
  `propose_skill_update`, `list_skill_proposals`, `archive_skill`; notifications and ping.
- Static: `/bootstrap/SKILL.md`, `/cli/*.mjs`, `/assets/*`, `/favicon.svg`, SPA fallback.
- Health: `GET /healthz`.

## Not yet ported (returns explicit 501 JSON)

- `GET /api/skills/:id/manifest`, `GET /api/skill-compatibility`
- `POST /api/skill-recommendations` (AI gateway)
- `POST /api/imports/github/preview|publish` (outbound GitHub HTTPS)
- `/api/settings/ai-gateway`, `/api/settings/executor`, `/api/executor/*` (outbound integrations)
- MCP `resources/list` is currently an empty list; `resources/read`, `skills/list`, `skills/get`
  are not implemented. `recommend_skills` is listed but returns a tool error.

These are the outbound-network / manifest subsystems; the Blood port does not call unaudited TLS or
pretend to implement them. Also note the server expects an existing migrated schema: it does not
run Drizzle migrations itself (run the Bun server once or port `migrate()` before using a fresh DB).

## Parity and benchmark tools

All scripts run on the Linux dev box from the repo checkout/cached worktree against two identical
copies of the seeded database, with Bun on `4791` and Blood on `4792`:

```bash
python3 tools/parity_read.py     # GET endpoints
python3 tools/parity_write.py    # publish/update/disable/icon/restore/archive/bundles/validation
python3 tools/parity_access.py   # profiles/clients/proposals/events
python3 tools/parity_mcp.py      # MCP initialize/tools/list/tools/call
python3 tools/parity_static.py   # static files + SPA fallback
python3 tools/bench.py 1200 16 tools/bench-results.json
```

`tools/seed.ts` creates the seeded library used in parity/benchmark runs (33 entries, profiles,
clients, proposals flow). `tools/bench-results.json` is the raw result from the saved run
(`1200` requests/round, `16` concurrent connections, 3 alternating A/B rounds, Bun 1.4.5, Blood
0.0.19, Postgres 16.15; host load average is recorded in the file). The load generator is
`tools/loadgen.mjs` (run with Bun) so the Python client is not the bottleneck.

### Measured on the dev box (same host, same DB schema/data, alternating rounds)

| | Bun server | Blood server |
|---|---:|---:|
| Binary/runtime on disk | Bun 102.4 MiB + `node_modules` 196.6 MiB | 2.63 MiB single binary |
| Process start to `/healthz` | 587 ms avg (533–641) | 23 ms avg (21–25) |
| Idle RSS / PSS | 104.7 MiB / 102.2 MiB | 4.16 MiB / 2.96 MiB |
| Peak RSS / PSS under load | 163.3 MiB / 148.4 MiB | 4.20 MiB / 2.99 MiB |
| Server CPU per request | 3.08 ms | 0.33 ms |
| Throughput (16 connections) | 196.5 req/s | 131.9 req/s |
| Latency p50 / p95 | 77.1 ms / 131.2 ms | 113.4 ms / 209.9 ms |

Static `dist/` assets are identical for both. Blood uses ~9× less server CPU and ~39× less peak
RSS here; throughput is lower under 16 concurrent connections because the reactor is
single-threaded and database waits are not overlapped across requests. The saved run's host load
average was recorded as ~20–28 on 8 cores (shared dev box); rounds alternated A/B so both servers
saw the same background load.

## Security note

Blood's `std.crypto`/TLS are flagged pre-alpha and unaudited. This server uses SHA-256 for token
hashing and file integrity checks (same as the Bun server) and plain Postgres TCP for local/private
networking; it does not terminate inbound TLS (keep the existing reverse proxy) and does not make
outbound HTTPS calls.
