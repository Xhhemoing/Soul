export interface TextEvent { event_id: string; occurred_at: string; text: string; speaker?: string }
export interface ReviewCandidate {
  id: string; target: TextEvent; context: (TextEvent & { role: "owner" | "peer" })[]; reference: TextEvent;
  reply_target_verified: false; source_continuity_verified: false; one_to_one_verified: false;
}
export interface ReviewBundle {
  group: "B"; synthetic: boolean; source_kind: "legacy_group"; candidate_count: number;
  exclusions: Record<"invalid_time" | "missing_body" | "unavailable_body" | "same_second" | "not_adjacent_owner" | "outside_window" | "reference_length" | "duplicate" | "limit", number>;
  redaction: { method: "soul_policy_identifiers"; known_name_count: number; known_account_count: number; unavailable_label_count: number; unknown_identifiers_may_remain: true; text_kind: "identifier_redacted_local_text" };
  notice: string; candidates: ReviewCandidate[];
}
export type SelectionMode = "target_only" | "context_target";
interface SelectionReceipt { group: "B"; selected_at: string; selections: { candidate_id: string; event_ids: string[]; mode: SelectionMode }[] }
interface ReviewerOptions { ttlMs?: number; receiptPath?: string; metadataPath?: string }
const MAX_BUNDLE = 4 * 1024 * 1024;
const MAX_TTL = 20 * 60 * 1000;
export class ReviewError extends Error { constructor(code: string) { super(code); this.name = "ReviewError"; } }
export function check(condition: unknown, code = "INVALID_BUNDLE"): asserts condition { if (!condition) throw new ReviewError(code); }
export function object(value: unknown): value is Record<string, any> { return value !== null && typeof value === "object" && !Array.isArray(value); }
function keys(value: unknown, allowed: string[]): asserts value is Record<string, any> {
  check(object(value) && Object.keys(value).length === allowed.length && allowed.every((key) => Object.hasOwn(value, key)));
}
function count(value: unknown): boolean { return typeof value === "number" && Number.isSafeInteger(value) && value >= 0; }
function event(value: unknown, context = false): asserts value is TextEvent & { role?: "owner" | "peer" } {
  keys(value, ["event_id", "occurred_at", "text", ...(context ? ["role"] : []), ...(object(value) && Object.hasOwn(value, "speaker") ? ["speaker"] : [])]);
  if (value.speaker !== undefined) check(typeof value.speaker === "string" && /^(我|群友 [1-9][0-9]{0,5}|群友（身份未核实）)$/.test(value.speaker));
  check(typeof value.event_id === "string" && /^[A-Za-z0-9_-]{1,128}$/.test(value.event_id));
  check(typeof value.occurred_at === "string" && Number.isFinite(Date.parse(value.occurred_at)) && typeof value.text === "string" && value.text.length > 0);
  if (context) check(value.role === "owner" || value.role === "peer");
}
function globalReferenceIds(candidates: unknown[]): Set<string> {
  const result = new Set<string>();
  for (const candidate of candidates) { check(object(candidate)); event(candidate.reference); result.add(candidate.reference.event_id); }
  return result;
}
export function validateBundle(value: unknown): asserts value is ReviewBundle {
  keys(value, ["group", "synthetic", "source_kind", "candidate_count", "exclusions", "redaction", "notice", "candidates"]);
  check(value.group === "B" && typeof value.synthetic === "boolean" && value.source_kind === "legacy_group" && typeof value.notice === "string");
  keys(value.exclusions, ["invalid_time", "missing_body", "unavailable_body", "same_second", "not_adjacent_owner", "outside_window", "reference_length", "duplicate", "limit"]);
  check(Object.values(value.exclusions).every(count));
  keys(value.redaction, ["method", "known_name_count", "known_account_count", "unavailable_label_count", "unknown_identifiers_may_remain", "text_kind"]);
  check(value.redaction.method === "soul_policy_identifiers" && value.redaction.text_kind === "identifier_redacted_local_text" && value.redaction.unknown_identifiers_may_remain === true);
  check([value.redaction.known_name_count, value.redaction.known_account_count, value.redaction.unavailable_label_count].every(count));
  check(Array.isArray(value.candidates) && value.candidates.length <= 20 && value.candidate_count === value.candidates.length);
  const referenceIds = globalReferenceIds(value.candidates);
  const seen = new Set<string>();
  for (const candidate of value.candidates) {
    keys(candidate, ["id", "target", "context", "reference", "reply_target_verified", "source_continuity_verified", "one_to_one_verified"]);
    check(typeof candidate.id === "string" && /^b-\d{2}$/.test(candidate.id) && !seen.has(candidate.id)); seen.add(candidate.id);
    event(candidate.target); event(candidate.reference);
    check(!referenceIds.has(candidate.target.event_id));
    check(candidate.reply_target_verified === false && candidate.source_continuity_verified === false && candidate.one_to_one_verified === false);
    check(Array.isArray(candidate.context) && candidate.context.length <= 6);
    const targetTime = Date.parse(candidate.target.occurred_at);
    check(Date.parse(candidate.reference.occurred_at) > targetTime && candidate.reference.event_id !== candidate.target.event_id);
    const ids = new Set([candidate.target.event_id, candidate.reference.event_id]);
    for (const entry of candidate.context) { event(entry, true); check(Date.parse(entry.occurred_at) <= targetTime && !ids.has(entry.event_id) && !referenceIds.has(entry.event_id)); ids.add(entry.event_id); }
  }
  check(Buffer.byteLength(JSON.stringify(value), "utf8") <= MAX_BUNDLE, "BUNDLE_TOO_LARGE");
}
export function projectCandidate(bundle: ReviewBundle, candidateId: string, mode: SelectionMode): { target: string; context?: { role: "owner" | "peer"; text: string }[] } {
  check(mode === "target_only" || mode === "context_target", "INVALID_MODE");
  check(Array.isArray(bundle.candidates));
  const referenceIds = globalReferenceIds(bundle.candidates);
  const candidate = bundle.candidates.find((entry) => entry.id === candidateId);
  check(candidate !== undefined && !referenceIds.has(candidate.target.event_id), "REFERENCE_OR_MISSING_TARGET");
  const target = anonymousSpeaker(candidate.target) + ": " + candidate.target.text;
  if (mode === "target_only") return { target };
  const targetTime = Date.parse(candidate.target.occurred_at);
  return { context: candidate.context.filter((entry) => Date.parse(entry.occurred_at) <= targetTime
    && !referenceIds.has(entry.event_id) && entry.event_id !== candidate.target.event_id && (entry.role === "owner" || entry.role === "peer"))
    .map((entry) => ({ role: entry.role, text: anonymousSpeaker(entry) + ": " + entry.text })), target };
}export async function readBundle(stream: AsyncIterable<Uint8Array | string>): Promise<ReviewBundle> {
  const chunks: Buffer[] = []; let length = 0;
  for await (const chunk of stream) { const bytes = Buffer.from(chunk); length += bytes.length; check(length <= MAX_BUNDLE, "BUNDLE_TOO_LARGE"); chunks.push(bytes); }
  let value: unknown;
  try { value = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(Buffer.concat(chunks))); }
  catch { throw new ReviewError("INVALID_BUNDLE_JSON"); }
  validateBundle(value); return value;
}


export function anonymousSpeaker(event: TextEvent): string {
  return typeof event.speaker === "string" && /^(我|群友 [1-9][0-9]{0,5}|群友（身份未核实）)$/.test(event.speaker) ? event.speaker : "群友（身份未核实）";
}
export function sourceIdentity(bundle: ReviewBundle, candidateId: string, mode: SelectionMode) {
  const candidate = bundle.candidates.find((row) => row.id === candidateId); check(candidate, "CANDIDATE_UNAVAILABLE");
  return { material_mode: mode, target_event_id: candidate.target.event_id, context_event_ids: mode === "context_target" ? candidate.context.map((row) => row.event_id) : [], reference_event_ids: bundle.candidates.map((row) => row.reference.event_id).sort() };
}
