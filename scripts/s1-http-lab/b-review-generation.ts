import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { normalizeUsage } from "./usage.ts";
import { check, object, projectCandidate, ReviewError, type ReviewBundle, type SelectionMode } from "./b-review-model.ts";
export interface SourceIdentity { material_mode: SelectionMode; target_event_id: string; context_event_ids: string[]; reference_event_ids: string[] }
export type FreshnessCheck = (candidateId: string, projection: ReturnType<typeof projectCandidate>, identity: SourceIdentity) => Promise<boolean>;
interface PrivateHost { request(path: string, body?: unknown): Promise<any>; clear?(): void }
export async function generationHost(path: string): Promise<PrivateHost> {
  let credentials: any;
  try { credentials = JSON.parse(await readFile(path, "utf8")); } catch { throw new ReviewError("GENERATION_CREDENTIALS_UNAVAILABLE"); }
  check(typeof credentials.endpoint === "string" && /^http:\/\/127\.0\.0\.1:[1-9]\d*\/?$/.test(credentials.endpoint), "INVALID_GENERATION_ORIGIN");
  check(typeof credentials.token === "string" && /^[\x21-\x7e]+$/.test(credentials.token), "INVALID_GENERATION_CREDENTIALS");
  const endpoint = new URL(credentials.endpoint).origin; let token = credentials.token;
  return { clear() { token = ""; }, async request(path, body) {
    check(/^\/v1\/review\/(?:info|draft\/(?:prepare|start|discard|operations\/[0-9a-f-]{36}(?:\/result|\/cancel)?))$/.test(path), "GENERATION_ROUTE_REJECTED");
    const encoded = body === undefined ? undefined : JSON.stringify(body);
    check(encoded === undefined || Buffer.byteLength(encoded) <= 64 * 1024, "GENERATION_MATERIAL_TOO_LARGE");
    let response: Response;
    try { response = await fetch(endpoint + path, { method: encoded === undefined ? "GET" : "POST", redirect: "error", headers: { Authorization: `Bearer ${token}`, ...(encoded === undefined ? {} : { "Content-Type": "application/json" }) }, body: encoded, signal: AbortSignal.timeout(15000) }); }
    catch { throw new ReviewError("GENERATION_TRANSPORT_UNKNOWN_NO_RETRY"); }
    if (!response.ok) {
      // An inbound host 401 is not evidence of an upstream 401. Only the
      // existing settled-result refusal carries that fixed core explanation.
      if (response.status === 409 && path.endsWith("/result")) {
        let refusal: any; try { refusal = await response.json(); } catch {}
        check(object(refusal) && Object.keys(refusal).length === 2 && typeof refusal.reason_code === "string" && refusal.reason_code.length > 0 && typeof refusal.explanation === "string" && refusal.explanation.length > 0, "GENERATION_FAILURE_DIAGNOSIS_UNKNOWN_NO_RETRY");
        if (refusal?.explanation === "the endpoint answered 401") throw new ReviewError("UPSTREAM_HTTP_401");
      }
      throw new ReviewError(`GENERATION_HTTP_${response.status}`);
    }
    try { return await response.json(); } catch { throw new ReviewError("GENERATION_INVALID_RESPONSE"); }
  } };
}
export interface ReviewIntent { kind: "accept" | "decline" | "defer" | "answer_only" | "custom"; note: string }
export function reviewIntent(value: unknown): ReviewIntent {
  if (value === undefined || value === null) return { kind: "answer_only", note: "" };
  check(object(value) && Object.keys(value).length === 2 && ["accept", "decline", "defer", "answer_only", "custom"].includes(value.kind) && typeof value.note === "string", "INVALID_REPLY_INTENT");
  const note = value.note.trim(); check(Array.from(note).length <= 60 && (value.kind !== "custom" || note.length > 0), "INVALID_REPLY_INTENT");
  return { kind: value.kind, note };
}
export function createGeneration(getBundle: () => ReviewBundle | null, host: PrivateHost | null, verifyFreshness?: FreshnessCheck, browseOnly = false, onFatal?: () => void) {
  const unavailableReason = browseOnly ? "仅浏览历史片段：未启用回复生成。" : "尚未生成：本机凭据未就绪";
  let revision = 0; let plan: any = null; let snapshot: any = null; let result: any = null; let phase = "idle"; let reason: string | null = host ? null : unavailableReason;
  let active: { id: string; revision: number; cancelled: boolean; view: any; conditions: any } | null = null; let busy = false; let hostMode: "fake" | "real" | null = null; let conditions: any = null;
  const resultCache = new Map<string, { snapshot: any; result: any }>();
  const ratings = new Map<string, Record<string, any>>();
  let fatal: string | null = null; let fatalNotified = false;
  const available = () => check(fatal === null, fatal ?? "UPSTREAM_HTTP_401");
  const latch = (error: unknown) => {
    if (error instanceof ReviewError && ["UPSTREAM_HTTP_401", "GENERATION_FAILURE_DIAGNOSIS_UNKNOWN_NO_RETRY"].includes(error.message)) {
      fatal = error.message; plan = null; snapshot = null; result = null; resultCache.clear();
    }
  };
  const capture = (id: string, mode: SelectionMode) => {
    const bundle = getBundle(); check(bundle !== null, "MATERIAL_RELEASED");
    const candidate = bundle.candidates.find((row) => row.id === id); check(candidate, "CANDIDATE_UNAVAILABLE");
    const projection = projectCandidate(bundle, id, mode);
    const identity: SourceIdentity = { material_mode: mode, target_event_id: candidate.target.event_id, context_event_ids: mode === "context_target" ? candidate.context.map((row) => row.event_id) : [], reference_event_ids: bundle.candidates.map((row) => row.reference.event_id).sort() };
    return { id, mode, projection, identity, material: JSON.stringify(projection), synthetic: bundle.synthetic };
  };
  const fresh = async (value: any, ticket: number) => {
    available();
    check(ticket === revision, "PREPARATION_INVALIDATED");
    check(JSON.stringify(capture(value.id, value.mode)) === JSON.stringify(value), "SOURCE_CHANGED");
    check(verifyFreshness ? await verifyFreshness(value.id, value.projection, value.identity) : value.synthetic === true, "SOURCE_FRESHNESS_UNAVAILABLE_OR_CHANGED");
    check(ticket === revision && JSON.stringify(capture(value.id, value.mode)) === JSON.stringify(value), "SOURCE_CHANGED");
  };
  // The core has a single pending preparation. Queue its discard/prepare
  // mutations so an older cleanup can never overtake a newer preparation.
  let coreTail: Promise<void> = Promise.resolve();
  const mutateCore = <T,>(work: () => Promise<T>): Promise<T> => {
    const pending = coreTail.then(work); coreTail = pending.then(() => undefined, () => undefined); return pending;
  };
  const discard = async (ticket?: number) => {
    if (host) await mutateCore(async () => { if (ticket !== undefined && ticket !== revision) return; try { await host.request("/v1/review/draft/discard", {}); } catch {} });
  };
  const state = () => ({ configured: host !== null, revision, phase: fatal ? "error" : phase, reason: fatal ?? reason, plan, operation: active?.view ?? null, result, ratings: [...ratings.values()] });
  const invalidate = async (preserveResult = false) => {
    if (fatal) return state();
    if (!preserveResult && result) resultCache.delete(result.candidate_id);
    const ticket = ++revision; plan = null; snapshot = null; result = null; reason = host ? null : unavailableReason; phase = active ? "settling" : "idle";
    const op = active;
    if (op) {
      op.cancelled = true;
      try { const view = await host!.request(`/v1/review/draft/operations/${op.id}/cancel`, {}); if (active === op) op.view = view; }
      catch { if (ticket === revision) reason = "取消已请求；物理运行状态尚未核实"; }
    } else await discard();
    return state();
  };  return {
    state, invalidate, failure: () => fatal,
    async activate(body: any) {
      available();
      check(typeof body?.candidate_id === "string", "CANDIDATE_UNAVAILABLE");
      const invalidating = invalidate(true), ticket = revision;
      await invalidating; available(); if (ticket !== revision || active) return state();
      const cached = resultCache.get(body.candidate_id);
      if (cached) try { await fresh(cached.snapshot, ticket); if (ticket === revision) { result = cached.result; phase = result.usable ? "generated" : "generation_incomplete"; reason = result.usable ? null : result.failure_notice; } }
      catch { if (ticket === revision) { resultCache.delete(body.candidate_id); result = null; phase = "error"; reason = "SOURCE_CHANGED_CACHED_RESULT_REVOKED"; } }
      return state();
    },    async prepare(body: any) {
      available();
      check(host, "GENERATION_CREDENTIALS_UNAVAILABLE"); check(!busy && !active, "GENERATION_STILL_SETTLING");
      check(object(body) && typeof body.candidate_id === "string" && (body.mode === "target_only" || body.mode === "context_target") && body.third_party_original_confirmed === true && body.identifiers_reviewed === true, "HUMAN_REVIEW_REQUIRED");
      const words = (value: unknown): string[] => { check(Array.isArray(value) && value.every((word) => typeof word === "string" && word.trim().length > 0 && Array.from(word.trim()).length <= 128), "INVALID_REDACTION_WORDS"); return value.map((word) => word.trim()); };
      const names = words(body.names_to_hide ?? []), accounts = words(body.accounts_to_hide ?? []); check(names.length + accounts.length <= 64, "INVALID_REDACTION_WORDS");
      const intent = reviewIntent(body.intent);
      const ticket = ++revision; plan = null; result = null; snapshot = null; phase = "preparing"; busy = true;
      try {
        const current = capture(body.candidate_id, body.mode); await fresh(current, ticket);
        const info = await host.request("/v1/review/info"); check(info.purpose === "author_review" && info.synthetic_only === false && (info.mode === "fake" || info.mode === "real"), "AUTHOR_REVIEW_HOST_REQUIRED"); hostMode = info.mode;
        await fresh(current, ticket);
        const next = await mutateCore(async () => {
          check(ticket === revision, "PREPARATION_INVALIDATED");
          return host.request("/v1/review/draft/prepare", { pasted: current.material, names_to_hide: names, accounts_to_hide: accounts, third_party_original_confirmed: true, identifiers_reviewed: true, intent });
        });
        await fresh(current, ticket);
        check(typeof next.body_preview === "string" && typeof next.preparation_id === "string" && typeof next.plan_hash === "string" && next.origin === info.endpoint?.origin && next.model === info.endpoint?.model, "PLAN_ENDPOINT_MISMATCH");
        plan = next; snapshot = current; conditions = { mode: body.mode, names_to_hide: names, accounts_to_hide: accounts, intent }; phase = "awaiting_approval"; reason = null; return state();
      } catch (error) { if (ticket === revision) { plan = null; snapshot = null; result = null; phase = "error"; reason = error instanceof ReviewError ? error.message : "PREPARE_FAILED"; } await discard(ticket); throw error; }
      finally { busy = false; }
    },
    async approve(body: any) {
      available();
      check(host && !busy && !active && plan && snapshot && body?.revision === revision, "APPROVAL_UNAVAILABLE_OR_ALREADY_USED");
      const ticket = revision, held = plan, current = snapshot; plan = null; phase = "starting"; busy = true;
      try { await fresh(current, ticket); active = { id: randomUUID(), revision: ticket, cancelled: false, conditions, view: { physical_running: true, state: "unknown", result_available: false } };
        active.view = await host.request("/v1/review/draft/start", { operation_id: active.id, approval: { preparation_id: held.preparation_id, plan_hash: held.plan_hash } });
        check(active.view.operation_id === active.id, "OPERATION_ID_MISMATCH"); phase = active.cancelled ? "settling" : "running"; return state();
      } catch (error) { reason = error instanceof ReviewError ? error.message : "START_UNKNOWN_NO_RETRY"; if (!active) { phase = "error"; snapshot = null; await discard(ticket); } throw error; }
      finally { busy = false; }
    },
    async poll() {
      if (!host || !active || busy) return state();
      const op = active; busy = true;
      try { op.view = await host.request(`/v1/review/draft/operations/${op.id}`); check(op.view.operation_id === op.id && typeof op.view.physical_running === "boolean", "OPERATION_ID_MISMATCH");
        if (op.view.physical_running) { phase = op.cancelled ? "settling" : "running"; return state(); }
        // The existing result route can retain a refusal after withdrawal,
        // while state remains cancelled/invalidated and no draft is available.
        // Inspect it before releasing active; ordinary withdrawal refusals
        // retain their original outcome, but an upstream 401 must latch.
        if (["failed", "cancelled", "invalidated"].includes(op.view.state)) {
          try { await host.request(`/v1/review/draft/operations/${op.id}/result`); throw new ReviewError("GENERATION_FAILURE_DIAGNOSIS_UNKNOWN_NO_RETRY"); }
          catch (error) {
            if (error instanceof ReviewError && error.message === "GENERATION_HTTP_409") { if (op.view.state === "failed") throw error; }
            else if (error instanceof ReviewError && error.message === "UPSTREAM_HTTP_401") throw error;
            else throw new ReviewError("GENERATION_FAILURE_DIAGNOSIS_UNKNOWN_NO_RETRY");
          }
        }
        if (!op.cancelled && op.revision === revision && op.view.result_available) {
          await fresh(snapshot, op.revision); const value = await host.request(`/v1/review/draft/operations/${op.id}/result`); await fresh(snapshot, op.revision);
          check(value.draft?.delivery === false && typeof value.draft.text === "string", "DRAFT_RESULT_INVALID");
          result = { generation_conditions: op.conditions, host_mode: hostMode, operation_id: op.id, material_mode: snapshot.mode, candidate_id: snapshot.id, text: value.draft.text, actual_source: value.draft.source, fallback: value.draft.degraded ?? null, usage: normalizeUsage(value.usage), cost: null, usable: value.draft.source === "user_endpoint" && value.draft.degraded == null && !value.draft.text.includes("BODY_SLOT") && !value.draft.text.includes("（这里写你要说的内容）"), failure_notice: "生成未完成：本地模板、端点降级或占位内容不能作为可用回复评分。" }; resultCache.set(snapshot.id, { snapshot, result }); phase = result.usable ? "generated" : "generation_incomplete"; reason = result.usable ? null : result.failure_notice;
        } else { result = null; phase = op.cancelled ? "cancelled" : "error"; reason = op.cancelled ? "已取消且物理运行已结算" : op.view.reason_code ?? "GENERATION_WITHOUT_RESULT"; }
        active = null; snapshot = null; await discard(op.revision); return state();
      } catch (error) {
        latch(error);
        if (active === op && !op.view.physical_running) active = null;
        if (op.revision === revision) { result = null; plan = null; if (!active) snapshot = null; reason = error instanceof ReviewError ? error.message : "RESULT_UNAVAILABLE"; phase = active ? "settling" : "error"; }
        if (!active) await discard(op.revision); throw error;
      }
      finally { busy = false; if (fatal && !fatalNotified) { fatalNotified = true; onFatal?.(); } }
    },
    rate(body: any) {
      const candidate = getBundle()?.candidates.find((row) => row.id === body?.candidate_id);
      check(candidate && ["可直接用", "轻改", "重写", "拒绝", "未生成"].includes(body?.rating), "INVALID_RATING");
      const observed = result?.candidate_id === candidate.id ? result : null;
      const draft = observed?.usable === true ? observed : null;
      check(body.rating === "未生成" ? !draft : !!draft, "GENERATE_BEFORE_QUALITY_RATING");
      ratings.set(candidate.id, { candidate_id: candidate.id, event_id: candidate.target.event_id, rating: body.rating, rated_at: new Date().toISOString(), generated: !!draft,
        actual_source: observed?.actual_source ?? null, fallback: observed?.fallback ?? null, operation_id: observed?.operation_id ?? null,
        host_mode: observed?.host_mode ?? null, material_mode: observed?.material_mode ?? null, usage: observed?.usage ?? null,
        quality_eligible: !!draft && draft.host_mode === "real" && draft.actual_source === "user_endpoint" && draft.fallback === null });
      return state();
    },    async shutdown() { await invalidate(); const until = Date.now() + 180000; while (active && Date.now() < until) { try { await this.poll(); } catch {} if (active) await new Promise((resolve) => setTimeout(resolve, 50)); } check(!active, "GENERATION_SETTLEMENT_UNKNOWN"); resultCache.clear(); ratings.clear(); conditions = null; host?.clear?.(); },
  };
}
