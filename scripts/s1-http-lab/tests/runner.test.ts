import assert from "node:assert/strict";
import { test } from "node:test";
import { cases, importJsonl } from "../cases.ts";
import { LabClient, startPolicy } from "../client.ts";

test("20合成候选包含独立目标和验收条件，不提供模型参考答案", () => {
  assert.equal(cases.length, 20);
  assert.equal(new Set(cases.map((item) => item.id)).size, 20);
  assert.equal(new Set(cases.map((item) => item.target)).size, 20);
  for (const item of cases) {
    const lines = importJsonl(item).trim().split("\n").map((line) => JSON.parse(line));
    assert.equal(lines[0].format, "soul-import-v1");
    assert.equal(lines.at(-1).text, item.target);
    assert.equal(lines.at(-1).sender_scope, "third_party");
    assert.ok(lines.some((line) => line.sender_scope === "self"));
    assert.ok(item.expectedCriteria.length >= 2);
    assert.ok(Buffer.byteLength(JSON.stringify({ text: importJsonl(item) })) < 64 * 1024);
    assert.ok(!importJsonl(item).includes(item.expectedCriteria[0]));
  }
});

test("客户端仅接受字面loopback origin且不接受凭据或重定向路径", () => {
  for (const endpoint of ["https://example.com", "http://localhost:9000", "http://127.0.0.1.evil:9000", "http://user:pass@127.0.0.1:9000", "http://127.0.0.1:9000/path", "http://127.0.0.1:9000?x=1", "http://127.0.0.2:9000"]) {
    assert.throws(() => new LabClient({ endpoint, token: "synthetic-token" }));
  }
  assert.doesNotThrow(() => new LabClient({ endpoint: "http://127.0.0.1:9000", token: "synthetic-token" }));
});

test("real缺明确模式、单次原文批准、预算或未知费用确认均不得start", () => {
  const base = { real: true, approveSyntheticT3: true, maxRequests: 20, budgetUsd: 1, acceptUnknownCost: true, prepareOnly: false };
  assert.equal(startPolicy("real", base).allowStart, true);
  assert.throws(() => startPolicy("real", { ...base, real: false }));
  assert.equal(startPolicy("real", { ...base, approveSyntheticT3: false }).allowStart, false);
  assert.equal(startPolicy("real", { ...base, budgetUsd: null }).allowStart, false);
  assert.equal(startPolicy("real", { ...base, acceptUnknownCost: false }).allowStart, false);
  assert.equal(startPolicy("real", { ...base, prepareOnly: true }).allowStart, false);
  assert.throws(() => startPolicy("fake", { ...base, real: false, maxRequests: 21 }));
});

import { createServer } from "node:http";
import { randomUUID } from "node:crypto";
import { runSuite, reportMarkdown } from "../runner.ts";

async function fakeLab(mode: "fake" | "real" = "fake", faults: { startFails?: boolean; terminalFails?: boolean; existingSources?: boolean; usages?: unknown[]; rawCost?: unknown; fallback?: boolean } = {}) {
  const requests: { path: string; body: any }[] = [];
  let current: any[] = [];
  let namespace = "";
  let operation: any;
  let imports = 0;
  let importOperation: any;
  let cancelPolls = 0;
  let resultIndex = 0;
  const server = createServer(async (req, res) => {
    let raw = "";
    for await (const chunk of req) raw += chunk;
    const body = raw ? JSON.parse(raw) : undefined;
    const path = req.url!;
    requests.push({ path, body });
    assert.equal(req.headers.authorization, "Bearer synthetic-token");
    if (["/v1/lab/library/items", "/v1/lab/library/search", "/v1/lab/conversations", "/v1/lab/conversations/timeline"].includes(path)
      && (!Number.isInteger(body?.limit) || body.limit < 1 || body.limit > 50)) { res.writeHead(409); res.end(); return; }
    let value: any;
    if (path === "/v1/lab/info") value = { mode, synthetic_only: true, endpoint: "http://127.0.0.1:9999", usage: null, cost: null };
    else if (path === "/v1/lab/library/sources") value = { sources: imports || faults.existingSources ? [{ namespace_id: namespace }] : [] };
    else if (["/v1/lab/profile", "/v1/lab/memories", "/v1/lab/profile/voice"].includes(path)) value = {};
    else if (path === "/v1/lab/imports/prepare") {
      assert.equal(body.source, "soul-import-v1");
      namespace = randomUUID();
      current = body.text.trim().split("\n").slice(1).map((line: string) => ({ ...JSON.parse(line), event_id: randomUUID() }));
      importOperation = { operation_id: randomUUID(), preview_id: randomUUID(), namespace_id: namespace, state: "reserved" }; value = { operation: importOperation };
    } else if (path.startsWith("/v1/imports/")) { imports++; value = { ...importOperation, state: "committed" }; }
    else if (path === "/v1/lab/library/items") value = { items: current.map((line) => ({ namespace_id: namespace, event_id: line.event_id, conversation_ref: "opaque-conversation", venue: "direct", direction: line.sender_scope === "self" ? "outgoing" : "incoming" })), next_after_event_id: null };
    else if (path === "/v1/lab/library/item") { const line = current.find((line) => line.event_id === body.event_id); value = { item: { namespace_id: namespace, event_id: line.event_id, conversation_ref: "opaque-conversation", venue: "direct", direction: line.sender_scope === "self" ? "outgoing" : "incoming" }, body: line.text }; }
    else if (path === "/v1/lab/library/search") value = { hits: [{ item: { event_id: current.at(-1).event_id, namespace_id: namespace } }] };
    else if (path === "/v1/lab/conversations") value = { conversations: [{ conversation: { namespace_id: namespace, conversation_ref: "opaque-conversation" } }] };
    else if (path === "/v1/lab/conversations/timeline") value = { messages: current.map((line) => ({ event_id: line.event_id })) };
    else if (path === "/v1/lab/draft/selection") {
      if (!Number.isInteger(body.preceding) || body.preceding < 0 || body.preceding > 9) { res.writeHead(400); res.end(); return; }
      value = { selection_id: randomUUID(), message_count: current.length, total_chars: 100 };
    }
    else if (path === "/v1/lab/draft/conversation/prepare") value = { preparation_id: randomUUID(), plan_hash: "synthetic-plan", origin: "http://127.0.0.1:9999", model: "synthetic-fake", body_preview: "合成选材摘要", carries_exempted_original: body.include_original };
    else if (path === "/v1/lab/draft/start") { operation = { operation_id: body.operation_id, state: "running", physical_running: true, result_available: false }; if (faults.startFails) { res.writeHead(500); res.end(); return; } value = operation; }
    else if (path.endsWith("/cancel")) { operation.state = "cancelled"; value = operation; }
    else if (path.endsWith("/result")) { assert.equal(operation.physical_running, false); assert.equal(operation.state, "completed"); value = { draft: { text: "合成端点草稿", source: faults.fallback ? "tone_template" : "user_endpoint", degraded: faults.fallback ? "reply_empty" : null, delivery: false }, usage: faults.usages?.[resultIndex++] ?? null, cost: faults.rawCost ?? null }; }
    else if (path.includes("/draft/operations/")) {
      if (operation.state === "cancelled" && cancelPolls++ < 2) value = operation;
      else { operation.physical_running = false; if (operation.state === "running") { operation.state = faults.terminalFails ? "failed" : "completed"; operation.result_available = !faults.terminalFails; if (faults.terminalFails) operation.reason_code = "ENDPOINT_REQUEST_FAILED"; } value = operation; }
    } else if (path === "/v1/lab/draft/discard") { assert.equal(operation?.physical_running ?? false, false); value = true; }
    else { res.writeHead(404); res.end(); return; }
    res.writeHead(200, { "content-type": "application/json" }); res.end(JSON.stringify(value));
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address() as { port: number };
  return { endpoint: `http://127.0.0.1:${address.port}`, client: new LabClient({ endpoint: `http://127.0.0.1:${address.port}`, token: "synthetic-token" }), requests,
    close: () => new Promise<void>((resolve, reject) => server.close((error) => error ? reject(error) : resolve())) };
}
const fakeOptions = { real: false, approveSyntheticT3: true, maxRequests: 20, budgetUsd: null, acceptUnknownCost: false, prepareOnly: false, pollMs: 1, settleTimeoutMs: 2000 };

test("fake HTTP完整跑20例，记录实际来源和未知费用，评分保持待作者", async () => {
  const lab = await fakeLab();
  try {
    const report = await runSuite(lab.client, fakeOptions);
    assert.equal(report.rows.length, 20);
    assert.equal(report.started_requests, 20);
    assert.ok(report.rows.every((row) => row.status === "generated" && row.actual_source === "user_endpoint" && row.author_rating === null));
    assert.ok(report.rows.every((row) => row.usage === null && row.cost === null && row.actual_dispatch === "unknown"));
    assert.equal(report.run_mode, "fake");
    assert.deepEqual(report.endpoint, { origin: "http://127.0.0.1:9999", model: "synthetic-fake" });
    assert.deepEqual(lab.requests.filter((request) => request.path === "/v1/lab/profile/voice").map((request) => request.body), [
      {field:"register",option:"plain"}, {field:"directness",option:"balanced"}, {field:"warmth",option:"even"}, {field:"emoji_use",option:"never"},
    ]);
    assert.ok(lab.requests.findIndex((request) => request.path === "/v1/lab/profile/voice") < lab.requests.findIndex((request) => request.path === "/v1/lab/draft/conversation/prepare"));
    assert.ok(reportMarkdown(report).includes("费用未知"));
    assert.ok(!JSON.stringify(report).includes("synthetic-token"));
    assert.equal(lab.requests.filter((request) => request.path === "/v1/lab/draft/start").length, 20);
    assert.ok(lab.requests.filter((request) => request.path.endsWith("/prepare") && request.path.includes("draft")).every((request) => request.body.include_original === true && !JSON.stringify(request.body).includes("expectedCriteria")));
  } finally { await lab.close(); }
});

test("硬请求上限停止start，其余仍prepare；real未知成本默认只prepare", async () => {
  for (const mode of ["fake", "real"] as const) {
    const lab = await fakeLab(mode);
    try {
      const report = await runSuite(lab.client, { ...fakeOptions, real: mode === "real", maxRequests: 2 });
      assert.equal(report.started_requests, mode === "fake" ? 2 : 0);
      assert.equal(report.rows.length, 20);
      assert.equal(lab.requests.filter((request) => request.path === "/v1/lab/draft/start").length, report.started_requests);
    } finally { await lab.close(); }
  }
});

test("取消必须等待physical settle，之后才discard且不读取结果", async () => {
  const lab = await fakeLab();
  try {
    const report = await runSuite(lab.client, { ...fakeOptions, scenario: "cancel" });
    assert.equal(report.rows[0].status, "cancelled");
    assert.equal(report.rows[0].operation?.physical_running, false);
    assert.equal(report.started_requests, 1);
    assert.ok(!lab.requests.some((request) => request.path.endsWith("/result")));
    assert.ok(lab.requests.filter((request) => request.path.includes("/draft/operations/") && !request.path.endsWith("/cancel")).length >= 3);
  } finally { await lab.close(); }
});

test("重定向拒绝，bearer不会被带到Location请求", async () => {
  let calls = 0;
  const server = createServer((_req, res) => { calls++; res.writeHead(302, { location: "/v1/lab/redirected" }); res.end(); });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    const client = new LabClient({ endpoint: `http://127.0.0.1:${(server.address() as { port: number }).port}`, token: "synthetic-token" });
    await assert.rejects(client.request("/v1/lab/info"), /LAB_TRANSPORT_FAILED_NO_RETRY/);
    assert.equal(calls, 1);
  } finally { await new Promise<void>((resolve) => server.close(() => resolve())); }
});

test("start回应失败不重试、不跑后续例，保留失败且尝试取消结算", async () => {
  const lab = await fakeLab("fake", { startFails: true });
  try {
    const report = await runSuite(lab.client, fakeOptions);
    assert.equal(report.started_requests, 1);
    assert.equal(report.rows.length, 1);
    assert.equal(report.rows[0].status, "failed");
    assert.equal(report.rows[0].error, "LAB_HTTP_500");
    assert.equal(report.rows[0].draft, null);
    assert.equal(report.rows[0].author_rating, null);
    assert.equal(lab.requests.filter((request) => request.path === "/v1/lab/draft/start").length, 1);
    assert.ok(lab.requests.some((request) => request.path.endsWith("/cancel")));
    assert.equal(report.rows[0].operation?.physical_running, false);
  } finally { await lab.close(); }
});

test("非空资料库在导入前拒绝，避免扩展到已有资料", async () => {
  const lab = await fakeLab("fake", { existingSources: true });
  try {
    await assert.rejects(runSuite(lab.client, fakeOptions), /FRESH_EMPTY_LAB_REQUIRED/);
    assert.ok(!lab.requests.some((request) => request.path.endsWith("/prepare") || request.path.endsWith("/start")));
  } finally { await lab.close(); }
});

import { main, parseCli } from "../cli.ts";
test("CLI拒绝超过20次、缺少显式credentials和重复危险参数", () => {
  assert.throws(() => parseCli(["--output", "E:/Lab/new", "--max-requests", "21"]));
  assert.throws(() => parseCli(["--output", "E:/Lab/new"]));
  assert.throws(() => parseCli(["--output", "E:/Lab/new", "--real", "--real"]));
  const options = parseCli(["--credentials", "E:/Lab/root/credentials.json", "--output", "E:/Lab/new", "--real", "--budget-usd", "1", "--approve-synthetic-t3", "--max-requests", "20"]);
  assert.equal(options.options.acceptUnknownCost, false);
  assert.equal(startPolicy("real", options.options).allowStart, false);
});



test("端点工作终态failed保留operation并停止，不能继续收费或报成功", async () => {
  const lab = await fakeLab("fake", { terminalFails: true });
  try {
    const report = await runSuite(lab.client, fakeOptions);
    assert.equal(report.started_requests, 1);
    assert.equal(report.rows.length, 1);
    assert.equal(report.rows[0].status, "failed");
    assert.equal(report.rows[0].operation?.state, "failed");
    assert.equal(report.rows[0].operation?.physical_running, false);
    assert.equal(report.rows[0].operation?.reason_code, "ENDPOINT_REQUEST_FAILED");
    assert.ok(report.errors.length > 0);
    assert.equal(lab.requests.filter((request) => request.path === "/v1/lab/draft/start").length, 1);
    assert.ok(!lab.requests.some((request) => request.path.endsWith("/result")));
  } finally { await lab.close(); }
});

import { mkdtemp, readFile, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
test("CLI对端点终态failed返回非零并保留仅一次start的报告", async () => {
  const lab = await fakeLab("fake", { terminalFails: true });
  const directory = await mkdtemp(join(tmpdir(), "soul-lab-terminal-"));
  const credentials = join(directory, "credentials.json");
  const output = join(directory, "report");
  try {
    await writeFile(credentials, JSON.stringify({ endpoint: lab.endpoint, token: "synthetic-token" }), { encoding: "utf8" });
    const exitCode = await main(["--credentials", credentials, "--output", output, "--approve-synthetic-t3", "--max-requests", "20"]);
    assert.equal(exitCode, 1);
    const report = JSON.parse(await readFile(join(output, "report.json"), { encoding: "utf8" }));
    assert.equal(report.started_requests, 1);
    assert.ok(report.errors.length > 0);
    assert.equal(report.rows[0].operation.state, "failed");
  } finally { await lab.close(); }
});

test("A组逐例与聚合展示reported usage，缺项保持unknown且不把用量当费用", async () => {
  const lab = await fakeLab("fake", { usages: [
    { prompt_tokens: 4500, completion_tokens: 20, cached_tokens: 4200 },
    { prompt_tokens: 100, completion_tokens: null, cached_tokens: 0 }, null,
  ], rawCost: 0.5, fallback: true });
  try {
    const report = await runSuite(lab.client, { ...fakeOptions, maxRequests: 3 });
    assert.equal(report.A_group, "synthetic");
    assert.equal(report.run_mode, "fake");
    assert.deepEqual(report.rows[0].usage, { prompt_tokens: 4500, completion_tokens: 20, cached_tokens: 4200 });
    assert.equal(report.rows[0].actual_source, "tone_template");
    assert.equal(report.rows[0].fallback, "reply_empty");
    assert.equal(report.rows[2].usage, null);
    assert.ok(report.rows.every((row) => row.cost === null));
    assert.equal(report.usage_summary.requests_considered, 3);
    assert.deepEqual(report.usage_summary.prompt_tokens, { reported_sum: 4600, known_requests: 2, unknown_requests: 1, coverage: "partial" });
    assert.deepEqual(report.usage_summary.total_tokens, { reported_sum: 4520, known_requests: 1, unknown_requests: 2, coverage: "partial" });
    assert.match(report.gateway_prompt_notice, /作者提供的网关说明/);
    assert.match(report.gateway_prompt_notice, /非本机完整可见请求/);
    assert.match(report.gateway_prompt_notice, /不从reported usage扣4200/);
    const markdown = reportMarkdown(report);
    assert.match(markdown, /A组.*合成/);
    assert.match(markdown, /prompt_tokens.*4500/);
    assert.match(markdown, /completion_tokens.*20/);
    assert.match(markdown, /cached_tokens.*4200/);
    assert.match(markdown, /4520（仅已知部分和）/);
    assert.match(markdown, /实际dispatch unknown/);
    assert.match(markdown, /费用未知/);
  } finally { await lab.close(); }
});
