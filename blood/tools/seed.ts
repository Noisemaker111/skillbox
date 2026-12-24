// Seeds a Skillbox server with a realistic library for parity and benchmark runs.
// Usage: bun tools/seed.ts [baseUrl] [adminToken]
const base = process.argv[2] ?? "http://127.0.0.1:4791";
const admin = process.argv[3] ?? "skillbox-admin-token-0123456789abcdef";

const headers: Record<string, string> = {
  authorization: `Bearer ${admin}`,
  "content-type": "application/json",
};

async function api(method: string, path: string, body?: unknown, expected = 200) {
  const res = await fetch(base + path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await res.text();
  if (res.status !== expected) {
    throw new Error(`${method} ${path} -> ${res.status} (expected ${expected}): ${text.slice(0, 300)}`);
  }
  return text ? JSON.parse(text) : null;
}

function sha256(bytes: Uint8Array) {
  return new Bun.CryptoHasher("sha256").update(bytes).digest("hex");
}

function makeFile(path: string, content: string, executable = false) {
  const bytes = new TextEncoder().encode(content);
  return {
    path,
    content: Buffer.from(bytes).toString("base64"),
    sha256: sha256(bytes),
    size: bytes.length,
    executable,
  };
}

function skillSource(id: string, title: string, description: string, body: string, extra = "") {
  return `---\nname: ${id}\ntitle: ${title}\ndescription: ${description}\ntags: [workflow, review, automation]\n${extra}---\n\n${body}`;
}

const topics = [
  ["commit-message", "Write commit messages", "Draft concise conventional commit messages from a staged diff and repository style", "commit git diff message"],
  ["pr-review", "Review pull requests", "Review a pull request for correctness, regressions, tests and risky shortcuts", "pull request review code quality"],
  ["sql-migration", "Plan SQL migrations", "Plan safe Postgres migrations with lock time, backfills and rollback steps", "postgres sql schema migration database"],
  ["incident-triage", "Triage incidents", "Walk through production incident triage from signals to mitigation and follow-up", "oncall outage alert production incident"],
  ["release-notes", "Write release notes", "Turn merged changes into customer-facing release notes grouped by impact", "changelog release notes writing"],
  ["api-design", "Design HTTP APIs", "Design consistent REST endpoints, status codes, pagination and error envelopes", "rest http api design endpoints"],
  ["react-review", "Review React components", "Audit React components for state bugs, memoization traps and accessibility", "react component hooks frontend ui"],
  ["rust-lifetimes", "Fix Rust lifetimes", "Diagnose borrow checker errors and propose the smallest ownership fix", "rust borrow checker compiler"],
  ["performance-audit", "Audit page performance", "Find render blocking work, layout shifts and oversized bundles in a web page", "performance web vitals lighthouse bundle"],
  ["test-plan", "Write a focused test plan", "Turn a feature description into a small set of high value tests and edge cases", "testing qa edge cases regression"],
  ["docker-hardening", "Harden container images", "Reduce container attack surface with distroless bases, non-root users and read-only mounts", "docker container security image"],
  ["env-config", "Manage environment config", "Document and validate environment configuration without leaking secrets", "env config secrets deployment"],
  ["webhook-retry", "Design webhook retries", "Design idempotent webhook delivery with retries, signatures and dead letter queues", "webhook retry idempotency integration"],
  ["onboarding-doc", "Write an onboarding guide", "Create a concise onboarding guide that gets a new engineer shipping in a day", "docs onboarding guide team"],
  ["email-copy", "Write transactional emails", "Draft short, clear transactional email copy with a single call to action", "email copywriting notification"],
  ["llm-evals", "Design LLM evaluations", "Build a small eval set with rubrics, calibration samples and regression thresholds", "llm ai eval rubric testing"],
  ["chrome-extension", "Build Chrome extensions", "Review a Manifest V3 extension for permissions, content script cost and messaging", "chrome extension manifest browser"],
  ["pricing-page", "Review pricing pages", "Review pricing page structure, plan comparison clarity and conversion copy", "pricing landing page marketing"],
  ["sqlite-tuning", "Tune SQLite", "Tune SQLite pragmas, indexes and query plans for embedded workloads", "sqlite database query index"],
  ["go-concurrency", "Debug Go concurrency", "Diagnose goroutine leaks, channel deadlocks and races in Go services", "go golang goroutine concurrency race"],
];

const extraBodies: Record<string, string> = {
  "commit-message": "## Steps\n\n1. Read `git diff --staged` and `git log -5 --oneline`.\n2. Identify the user-visible change in one sentence.\n3. Use imperative mood, lowercase summary, no trailing period.\n4. Explain *why* in the body when the change is not obvious.\n\n## Tools\n\nCall `search_skills` before acting and read referenced files on demand.\n",
  "pr-review": "## Checklist\n\n- Does the change do what the title says?\n- Are error paths handled without silent fallbacks?\n- Do tests exercise real behaviour instead of snapshots?\n- Is the diff scoped to one concern?\n\nReport findings ordered by severity with file and line anchors.\n",
};

for (const [id, title, description, keywords] of topics) {
  const body = `# ${title}\n\n${extraBodies[id] ?? `## When to use\n\nUse this skill when the task involves ${keywords.replaceAll(" ", ", ")}.\n\n## Process\n\n1. Read the current repository conventions and relevant files before editing.\n2. State the smallest plan that solves the task.\n3. Make the change and verify it with the project's real checks.\n4. Report what changed, what was verified and what remains.\n\n## Notes\n\n- Prefer plain names and readable structure.\n- Never skip verification when a check fails for unrelated reasons; fix the root cause first.\n`}`;
  const files = [makeFile("SKILL.md", skillSource(id, title, description, body))];
  if (id === "pr-review") {
    files.push(
      makeFile("references/checklist.md", "# Review checklist\n\n- Correctness\n- Regressions\n- Tests\n- Rollback plan\n"),
      makeFile("scripts/summarize.sh", "#!/bin/sh\ngit diff --stat\n", true),
    );
  }
  await api("PUT", `/api/skills/${id}`, {
    expectedRevision: null,
    files,
    message: "Initial import",
  });
}

// A bundle node plus a few more skills.
await api("PUT", "/api/skills/workflow-pack", {
  expectedRevision: null,
  files: [
    makeFile(
      "SKILL.md",
      skillSource("workflow-pack", "Workflow pack", "Bundle of everyday engineering review and release workflows", "# Workflow pack\n\nLoad the relevant members from this bundle.\n", "kind: bundle\nmembers:\n  - pr-review\n  - commit-message\n  - release-notes\n"),
    ),
  ],
  message: "Create bundle",
});

for (let i = 1; i <= 12; i++) {
  const id = `team-runbook-${i}`;
  const body = `# Team runbook ${i}\n\n## Overview\n\nOperational runbook number ${i} covering deployment, rollback and monitoring for service group ${i}.\n\n## Procedure\n\n1. Check dashboards and recent deploys.\n2. Confirm the failing version and roll back if needed.\n3. Record the incident timeline and follow up with owners.\n\n## Escalation\n\nPage the primary on-call engineer if error budgets burn faster than expected.\n`;
  await api("PUT", `/api/skills/${id}`, {
    expectedRevision: null,
    files: [makeFile("SKILL.md", skillSource(id, `Team runbook ${i}`, `Operational runbook ${i} for deployment rollback and monitoring`, body))],
    message: "Runbook import",
  });
}

// Access profiles and clients, mirroring the UI flows.
const profiles = await api("GET", "/api/profiles");
if (!Array.isArray(profiles) || profiles.length === 0) {
  const readerProfile = await api("POST", "/api/profiles", {
    name: "Docs readers",
    allSkills: false,
    skillIds: ["commit-message", "pr-review", "workflow-pack", "sql-migration"],
    permissions: { create: false, update: false, delete: false, propose: false },
    defaultHarness: null,
  });
  const writerProfile = await api("POST", "/api/profiles", {
    name: "Tool writers",
    allSkills: true,
    skillIds: [],
    permissions: { create: true, update: true, delete: false, propose: true },
    defaultHarness: "claude-code",
  });
  const reader = await api("POST", "/api/clients", { name: "docs-agent", profileId: readerProfile.id });
  const writer = await api("POST", "/api/clients", { name: "tool-writer", profileId: writerProfile.id });
  await api("PATCH", `/api/skills/pr-review/integrations`, {
    integrations: ["github", "linear"],
    expectedRevision: (await api("GET", "/api/skills/pr-review")).revision,
  });
  await Bun.write(
    new URL("./seed-out.json", import.meta.url),
    JSON.stringify({ reader, writer, readerProfileId: readerProfile.id, writerProfileId: writerProfile.id }, null, 2),
  );
  console.log("seeded profiles and clients");
}

const skills = await api("GET", "/api/skills?limit=500");
console.log(`seed complete: ${skills.items.length} entries`);
