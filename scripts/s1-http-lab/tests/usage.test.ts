import assert from "node:assert/strict";
import { test } from "node:test";
import { normalizeUsage, summarizeUsage } from "../usage.ts";

test("reported usage保留全量prompt与cached子集，不从prompt扣网关4200", () => {
  assert.deepEqual(normalizeUsage({ prompt_tokens: 4500, completion_tokens: 20, cached_tokens: 4200 }), { prompt_tokens: 4500, completion_tokens: 20, cached_tokens: 4200 });
  const summary = summarizeUsage([{ usage: { prompt_tokens: 4500, completion_tokens: 20, cached_tokens: 4200 }, approved_preview: { approval_submitted: true } }]);
  assert.deepEqual(summary.total_tokens, { reported_sum: 4520, known_requests: 1, unknown_requests: 0, coverage: "complete" });
  assert.equal(summary.prompt_tokens.reported_sum, 4500);
  assert.equal(summary.cached_tokens.reported_sum, 4200);
});

test("部分用量只报告已知部分，缺失字段和失败请求不补零", () => {
  const summary = summarizeUsage([
    { usage: { prompt_tokens: 4500, completion_tokens: 20, cached_tokens: 4200 }, approved_preview: { approval_submitted: true } },
    { usage: null, approved_preview: { approval_submitted: true } },
    { usage: { prompt_tokens: 100, completion_tokens: null, cached_tokens: 0 }, approved_preview: { approval_submitted: true } },
    { usage: null, approved_preview: { approval_submitted: false } },
  ]);
  assert.equal(summary.requests_considered, 3);
  assert.deepEqual(summary.prompt_tokens, { reported_sum: 4600, known_requests: 2, unknown_requests: 1, coverage: "partial" });
  assert.deepEqual(summary.completion_tokens, { reported_sum: 20, known_requests: 1, unknown_requests: 2, coverage: "partial" });
  assert.deepEqual(summary.cached_tokens, { reported_sum: 4200, known_requests: 2, unknown_requests: 1, coverage: "partial" });
  assert.deepEqual(summary.total_tokens, { reported_sum: 4520, known_requests: 1, unknown_requests: 2, coverage: "partial" });
});

test("全缺失为unknown，真实reported零仍是已知零，未start不算请求", () => {
  assert.deepEqual(summarizeUsage([{ usage: null, approved_preview: { approval_submitted: true } }]).prompt_tokens,
    { reported_sum: null, known_requests: 0, unknown_requests: 1, coverage: "unknown" });
  assert.deepEqual(summarizeUsage([{ usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 }, approved_preview: { approval_submitted: true } }]).total_tokens,
    { reported_sum: 0, known_requests: 1, unknown_requests: 0, coverage: "complete" });
  assert.deepEqual(summarizeUsage([{ usage: null, approved_preview: null }]).total_tokens,
    { reported_sum: null, known_requests: 0, unknown_requests: 0, coverage: "no_requests" });
});

test("缺少字段及无效计数保留unknown，不使草稿冒充测量", () => {
  assert.equal(normalizeUsage(null), null);
  assert.equal(normalizeUsage({}), null);
  assert.deepEqual(normalizeUsage({ prompt_tokens: 10 }), { prompt_tokens: 10, completion_tokens: null, cached_tokens: null });
  assert.deepEqual(normalizeUsage({ prompt_tokens: -1, completion_tokens: 1.5, cached_tokens: 0 }), { prompt_tokens: null, completion_tokens: null, cached_tokens: 0 });
  assert.deepEqual(normalizeUsage({ prompt_tokens: 2, completion_tokens: 1, cached_tokens: 3 }), { prompt_tokens: 2, completion_tokens: 1, cached_tokens: null });
  assert.equal(normalizeUsage({ prompt_tokens: Number.MAX_SAFE_INTEGER + 1 }), null);
});

test("聚合超过JS安全整数时用十进制字符串保留精确和", () => {
  const row = { usage: { prompt_tokens: Number.MAX_SAFE_INTEGER, completion_tokens: Number.MAX_SAFE_INTEGER, cached_tokens: 0 }, approved_preview: { approval_submitted: true } };
  assert.equal(summarizeUsage([row]).total_tokens.reported_sum, "18014398509481982");
});
