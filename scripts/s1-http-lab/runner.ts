import { randomUUID } from "node:crypto";
import { setTimeout as delay } from "node:timers/promises";
import { cases, importJsonl, type CandidateCase } from "./cases.ts";
import { LabClient, LabError, startPolicy, type RunOptions } from "./client.ts";
import { normalizeUsage, summarizeUsage, usageAggregateLabel, type TokenUsage, type UsageSummary } from "./usage.ts";

type JsonObject = Record<string, any>;
export interface CaseResult {
  case_id: string; title: string; target: string; owner_history: string[]; peer_history: string[];
  intent: CandidateCase["intent"]; expected_criteria: string[];
  status: string; draft: string | null; actual_source: string | null; fallback: string | null;
  author_rating: "可直接用" | "轻改" | "重写" | "拒绝" | "未生成" | null; author_notes: string | null;
  elapsed_ms: number; usage: TokenUsage | null; cost: unknown | null; actual_dispatch: "unknown";
  selected_material: JsonObject | null; approved_preview: JsonObject | null; endpoint_result: JsonObject | null;
  operation: JsonObject | null; error: string | null;
}
export interface LabReport {
  A_group: "synthetic"; run_mode: string; synthetic_only: true; scenario: string; generated_at: string;
  endpoint: { origin: string | null; model: string | null }; started_requests: number;
  max_requests: number; budget_usd: number | null; budget_enforced: false;
  usage_summary: UsageSummary; usage_notice: string; gateway_prompt_notice: string; cost_notice: string; voice_settings: { field: string; option: string }[]; voice_notice: string; prepare_only_reason: string | null; rows: CaseResult[]; errors: string[];
}
const api = "/v1/lab";
function requireValue(condition: unknown, code: string): asserts condition { if (!condition) throw new LabError(code); }
function safeOrigin(value: unknown): string | null {
  if (typeof value !== "string") return null;
  try { return new URL(value).origin; } catch { return null; }
}
function safeError(error: unknown): string { return error instanceof LabError ? error.message : "UNEXPECTED_RUNNER_ERROR"; }
async function settled(client: LabClient, id: string, options: RunOptions): Promise<JsonObject> {
  const deadline = Date.now() + (options.settleTimeoutMs ?? 180_000);
  for (;;) {
    const operation = await client.request<JsonObject>(`${api}/draft/operations/${id}`);
    requireValue(operation.operation_id === id && typeof operation.physical_running === "boolean", "OPERATION_ID_OR_STATUS_MISMATCH");
    if (!operation.physical_running) return operation;
    if (Date.now() >= deadline) throw new LabError("PHYSICAL_SETTLE_TIMEOUT_STOPPED");
    await delay(options.pollMs ?? 50);
  }
}
async function importCase(client: LabClient, item: CandidateCase, options: RunOptions): Promise<string> {
  const prepared = await client.request<JsonObject>(`${api}/imports/prepare`, { text: importJsonl(item), source: "soul-import-v1", namespace_id: null, legacy_choice: "reject" });
  const { operation_id: id, preview_id, namespace_id } = prepared.operation;
  requireValue(typeof id === "string" && typeof preview_id === "string" && typeof namespace_id === "string", "IMPORT_PREVIEW_MALFORMED");
  let view = await client.request<JsonObject>(`/v1/imports/${id}/confirm`, { preview_id });
  const deadline = Date.now() + (options.settleTimeoutMs ?? 180_000);
  while (view.state === "running" || view.state === "reserved") {
    if (Date.now() >= deadline) throw new LabError("IMPORT_SETTLE_TIMEOUT_STOPPED");
    await delay(options.pollMs ?? 50);
    view = await client.request<JsonObject>(`/v1/imports/${id}`);
  }
  requireValue(view.operation_id === id && view.namespace_id === namespace_id, "IMPORT_CONFIRM_ID_MISMATCH");
  requireValue(view.state === "committed", "IMPORT_DID_NOT_COMMIT");
  return namespace_id;
}
async function selectCase(client: LabClient, item: CandidateCase, namespace_id: string): Promise<JsonObject> {
  const list = await client.request<JsonObject>(`${api}/library/items`, { namespace_id, limit: 50 });
  requireValue(list.next_after_event_id === null, "SYNTHETIC_FIXTURE_UNEXPECTED_PAGINATION");
  let target: JsonObject | null = null;
  for (const row of list.items) {
    requireValue(row.namespace_id === namespace_id, "LIBRARY_SOURCE_MISMATCH");
    const detail = await client.request<JsonObject>(`${api}/library/item`, { namespace_id, event_id: row.event_id });
    requireValue(detail.item.event_id === row.event_id && detail.item.namespace_id === namespace_id, "LIBRARY_ITEM_MISMATCH");
    if (detail.body === item.target) target = detail.item;
  }
  requireValue(target !== null && target.venue === "direct" && target.direction === "incoming", "SYNTHETIC_TARGET_NOT_ELIGIBLE");
  const search = await client.request<JsonObject>(`${api}/library/search`, { text: item.target, namespace_id, since: "2026-10-26T00:00:00Z", until: "2026-10-26T23:59:59Z", limit: 20 });
  requireValue(search.hits.some((hit: JsonObject) => hit.item.event_id === target!.event_id && hit.item.namespace_id === namespace_id), "TARGET_NOT_FOUND_BY_SEARCH");
  const conversation = { namespace_id, conversation_ref: target.conversation_ref };
  const conversations = await client.request<JsonObject>(`${api}/conversations`, { namespace_id, limit: 50 });
  requireValue(conversations.conversations.some((row: JsonObject) => row.conversation.conversation_ref === conversation.conversation_ref && row.conversation.namespace_id === namespace_id), "TARGET_CONVERSATION_MISSING");
  const timeline = await client.request<JsonObject>(`${api}/conversations/timeline`, { conversation, limit: 50 });
  requireValue(timeline.messages.some((row: JsonObject) => row.event_id === target!.event_id), "TIMELINE_TARGET_MISSING");
  return client.request<JsonObject>(`${api}/draft/selection`, { conversation, target_event_id: target.event_id, preceding: 9 });
}

export async function runSuite(client: LabClient, options: RunOptions, checkpoint?: (report: LabReport) => Promise<void>): Promise<LabReport> {
  const info = await client.request<JsonObject>(`${api}/info`);
  requireValue(info.synthetic_only === true, "DEDICATED_SYNTHETIC_HOST_REQUIRED");
  const policy = startPolicy(info.mode, options);
  const sources = await client.request<JsonObject>(`${api}/library/sources`);
  requireValue(Array.isArray(sources.sources) && sources.sources.length === 0, "FRESH_EMPTY_LAB_REQUIRED");
  await client.request(`${api}/profile`);
  await client.request(`${api}/memories`);
  const voiceSettings = [{ field: "register", option: "plain" }, { field: "directness", option: "balanced" },
    { field: "warmth", option: "even" }, { field: "emoji_use", option: "never" }];
  for (const setting of voiceSettings) await client.request(`${api}/profile/voice`, setting);
  const report: LabReport = { A_group: "synthetic", run_mode: info.mode, synthetic_only: true, scenario: options.scenario ?? "golden", generated_at: new Date().toISOString(),
    endpoint: { origin: safeOrigin(typeof info.endpoint === "string" ? info.endpoint : info.endpoint?.origin), model: typeof info.endpoint?.model === "string" ? info.endpoint.model : null },
    started_requests: 0, max_requests: options.maxRequests, budget_usd: options.budgetUsd, budget_enforced: false,
    usage_summary: summarizeUsage([]), usage_notice: "用量仅为端点reported字段，不证明账单准确或完整dispatch；prompt_tokens已含cache，total_tokens只加prompt与completion。缺失为unknown/null，部分和不代表全量。",
    gateway_prompt_notice: "网关存在约4.2k token隐藏前置提示（作者提供的网关说明，非本机完整可见请求；不从reported usage扣4200，不视为每次实测）。",
    voice_settings: voiceSettings, voice_notice: "合成中立语气设置，不代表作者真实风格。", cost_notice: "费用未知；当前没有明确计价source，usage已知也不能自动换算费用。美元预算不能技术强制，仅start请求数有硬上限。", prepare_only_reason: policy.reason, rows: [], errors: [] };
  const selected = options.scenario === "cancel" ? cases.slice(0, 1) : cases;
  for (const item of selected) {
    const began = Date.now();
    const row: CaseResult = { case_id: item.id, title: item.title, target: item.target, owner_history: item.ownerHistory, peer_history: item.peerHistory,
      intent: item.intent, expected_criteria: item.expectedCriteria, status: "not_generated", draft: null, actual_source: null, fallback: null,
      author_rating: null, author_notes: null, elapsed_ms: 0, usage: null, cost: null, actual_dispatch: "unknown", selected_material: null,
      approved_preview: null, endpoint_result: null, operation: null, error: null };
    report.rows.push(row);
    let activeId: string | null = null;
    let startAttempted = false;
    try {
      const namespace = await importCase(client, item, options);
      const selection = await selectCase(client, item, namespace);
      row.selected_material = { message_count: selection.message_count, total_chars: selection.total_chars, notice: "选材不等于实际外发请求" };
      const plan = await client.request<JsonObject>(`${api}/draft/conversation/prepare`, { selection_id: selection.selection_id, include_original: options.approveSyntheticT3, intent: item.intent });
      requireValue(typeof plan.body_preview === "string" && typeof plan.preparation_id === "string" && typeof plan.plan_hash === "string", "DRAFT_PLAN_MALFORMED");
      const planOrigin = safeOrigin(plan.origin);
      if (report.endpoint.origin !== null) requireValue(planOrigin === report.endpoint.origin, "PLAN_ORIGIN_MISMATCH");
      else report.endpoint.origin = planOrigin;
      if (report.endpoint.model !== null) requireValue(plan.model === report.endpoint.model, "PLAN_MODEL_MISMATCH");
      else report.endpoint.model = typeof plan.model === "string" ? plan.model : null;
      row.approved_preview = { summary: Array.from(plan.body_preview).slice(0, 180).join(""), characters: Array.from(plan.body_preview).length,
        carries_exempted_original: plan.carries_exempted_original, origin: safeOrigin(plan.origin), model: plan.model,
        approval_submitted: false, notice: "批准前body_preview摘要；不证明实际dispatch字节" };
      if (!policy.allowStart || report.started_requests >= options.maxRequests) {
        row.status = !policy.allowStart ? "prepared_only" : "request_limit_prepared_only";
      } else {
        activeId = randomUUID(); startAttempted = true;
        // Count before sending: an ambiguous transport failure must never retry.
        report.started_requests++;
        row.approved_preview.approval_submitted = true;
        row.operation = await client.request<JsonObject>(`${api}/draft/start`, { operation_id: activeId, approval: { preparation_id: plan.preparation_id, plan_hash: plan.plan_hash } });
        requireValue(row.operation.operation_id === activeId, "START_OPERATION_ID_MISMATCH");
        if (options.scenario === "cancel") await client.request(`${api}/draft/operations/${activeId}/cancel`, {});
        row.operation = await settled(client, activeId, options);
        activeId = null;
        if (options.scenario === "cancel") {
          requireValue(row.operation.state === "cancelled" && row.operation.result_available === false, "CANCEL_NOT_CONFIRMED");
          row.status = "cancelled";
        } else if (row.operation.result_available) {
          const result = await client.request<JsonObject>(`${api}/draft/operations/${row.operation.operation_id}/result`);
          requireValue(typeof result.draft?.text === "string" && result.draft.delivery === false, "DRAFT_RESULT_MALFORMED");
          row.status = "generated"; row.draft = result.draft.text; row.actual_source = result.draft.source;
          row.fallback = result.draft.degraded ?? (result.draft.source === "tone_template" ? "local_template" : null);
          row.usage = normalizeUsage(result.usage); row.cost = null;
          row.endpoint_result = { host_mode: info.mode, source: result.draft.source, degraded: result.draft.degraded ?? null, delivery: false,
            notice: info.mode === "fake" ? "fake端点工程结果，不是模型质量证据" : "端点返回与实际dispatch可观测性分开记录" };
        } else { throw new LabError("DRAFT_TERMINAL_WITHOUT_RESULT"); }
      }
      await client.request(`${api}/draft/discard`, {});
    } catch (error) {
      row.status = "failed"; row.error = safeError(error); report.errors.push(`${item.id}:${row.error}`);
      if (activeId !== null && startAttempted) {
        try { await client.request(`${api}/draft/operations/${activeId}/cancel`, {}); row.operation = await settled(client, activeId, options); }
        catch { report.errors.push("PHYSICAL_STATE_UNKNOWN_STOPPED_NO_FURTHER_START"); }
      }
      // Stop on any failure rather than running later cases on an uncertain host.
      row.elapsed_ms = Date.now() - began; report.usage_summary = summarizeUsage(report.rows); await checkpoint?.(report); break;
    }
    row.elapsed_ms = Date.now() - began; report.usage_summary = summarizeUsage(report.rows); await checkpoint?.(report);
  }
  return report;
}

function cell(value: unknown): string { return String(value ?? "待作者评分").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll("|", "&#124;").replaceAll("\n", "<br>"); }
export function reportMarkdown(report: LabReport): string {
  const summary = report.usage_summary;
  return [`# A组：20条合成样本HTTP演练（host模式：${report.run_mode}）`, "", "A_group=synthetic；20条合成黄金候选待作者评分，不代表作者真实风格。",
    report.run_mode === "fake" ? "本次使用fake host；其结果不构成真实模型或真实T3质量证据。" : "本次使用real模式host；素材仍为A组合成样本，实际请求与结果状态逐条记录，质量待作者评分。",
    `模式：${report.run_mode}；场景：${report.scenario}；start：${report.started_requests}/${report.max_requests}。`, report.cost_notice, report.voice_notice,
    `端点origin：${cell(report.endpoint.origin ?? "unknown")}；模型：${cell(report.endpoint.model ?? "unknown")}；声明预算USD：${report.budget_usd ?? "未知"}。`,
    report.gateway_prompt_notice, report.usage_notice, "",
    `用量聚合（${summary.requests_considered}次已尝试start；包含失败/取消的未知用量，不计仅prepare）：`,
    `prompt_tokens：${usageAggregateLabel(summary.prompt_tokens)}`, `completion_tokens：${usageAggregateLabel(summary.completion_tokens)}`,
    `cached_tokens（prompt子集，不重复相加）：${usageAggregateLabel(summary.cached_tokens)}`,
    `total_tokens（仅prompt+completion）：${usageAggregateLabel(summary.total_tokens)}`, "",
    "人工评分五档：可直接用 / 轻改 / 重写 / 拒绝 / 未生成；初始均为null，需作者亲自评分。", "",
    "| ID / 场景 | 目标原文 | 实际草稿 | 实际来源 / fallback | 状态 / 耗时ms | 人工评分 |", "|---|---|---|---|---|---|",
    ...report.rows.map((row) => `| ${cell(row.case_id)} ${cell(row.title)} | ${cell(row.target)} | ${cell(row.draft ?? "未生成")} | ${cell(row.actual_source ?? "未知")} / ${cell(row.fallback ?? "无或未知")} | ${cell(row.status)} / ${row.elapsed_ms} | ${cell(row.author_rating)} |`), "",
    ...report.rows.flatMap((row) => [`## ${row.case_id} ${row.title}`, `作者前文：${cell(row.owner_history.join("；"))}`, `对方前文：${cell(row.peer_history.join("；"))}`,
      `作者意图：${cell(row.intent.kind)} — ${cell(row.intent.note)}`, `判据（未发给模型）：${cell(row.expected_criteria.join("；"))}`,
      `批准前可见body_preview：${cell(row.approved_preview?.summary ?? "未到达")}；字符数：${row.approved_preview?.characters ?? "未知"}。`,
      "选材不等于实际请求；实际dispatch unknown，端点结果另见JSON。网关作者说明也不证明本机可见完整请求。",
      `端点reported用量：prompt_tokens ${row.usage?.prompt_tokens ?? "unknown"}；completion_tokens ${row.usage?.completion_tokens ?? "unknown"}；cached_tokens ${row.usage?.cached_tokens ?? "unknown"}（已含在prompt中）。`,
      "费用：unknown（无明确计价source）；缺失用量不填零。", `错误：${cell(row.error ?? "无")}。`, ""]),
    report.errors.length ? `执行错误：${report.errors.map(cell).join("；")}` : "执行错误：无。", ""].join("\n");
}
