export interface TokenUsage {
  prompt_tokens: number | null;
  completion_tokens: number | null;
  cached_tokens: number | null;
}
export interface UsageAggregate {
  reported_sum: number | string | null;
  known_requests: number;
  unknown_requests: number;
  coverage: "no_requests" | "unknown" | "partial" | "complete";
}
export interface UsageSummary {
  requests_considered: number;
  prompt_tokens: UsageAggregate;
  completion_tokens: UsageAggregate;
  cached_tokens: UsageAggregate;
  total_tokens: UsageAggregate;
}
interface UsageRow {
  usage: TokenUsage | null;
  approved_preview: { approval_submitted?: boolean } | null;
}
function tokenCount(value: unknown): number | null {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? value : null;
}
export function normalizeUsage(value: unknown): TokenUsage | null {
  if (value === null || typeof value !== "object" || Array.isArray(value)) return null;
  const fields = value as Record<string, unknown>;
  const prompt_tokens = tokenCount(fields.prompt_tokens);
  const completion_tokens = tokenCount(fields.completion_tokens);
  const cached = tokenCount(fields.cached_tokens);
  const cached_tokens = prompt_tokens !== null && cached !== null && cached > prompt_tokens ? null : cached;
  return prompt_tokens === null && completion_tokens === null && cached_tokens === null ? null : { prompt_tokens, completion_tokens, cached_tokens };
}
function aggregate(values: (number | bigint | null)[]): UsageAggregate {
  const known = values.filter((value): value is number | bigint => value !== null);
  const total = known.reduce<bigint>((sum, value) => sum + BigInt(value), 0n);
  return { reported_sum: known.length === 0 ? null : total <= BigInt(Number.MAX_SAFE_INTEGER) ? Number(total) : total.toString(),
    known_requests: known.length, unknown_requests: values.length - known.length,
    coverage: values.length === 0 ? "no_requests" : known.length === 0 ? "unknown" : known.length === values.length ? "complete" : "partial" };
}
export function summarizeUsage(rows: UsageRow[]): UsageSummary {
  // Count every attempted start, including failed/cancelled calls whose usage is
  // unavailable. Preparations that were never started are not billable evidence.
  const started = rows.filter((row) => row.approved_preview?.approval_submitted === true);
  const usages = started.map((row) => normalizeUsage(row.usage));
  return { requests_considered: started.length,
    prompt_tokens: aggregate(usages.map((usage) => usage?.prompt_tokens ?? null)),
    completion_tokens: aggregate(usages.map((usage) => usage?.completion_tokens ?? null)),
    cached_tokens: aggregate(usages.map((usage) => usage?.cached_tokens ?? null)),
    // Cache is already included in prompt_tokens; total never adds it again.
    total_tokens: aggregate(usages.map((usage) => usage?.prompt_tokens != null && usage.completion_tokens !== null
      ? BigInt(usage.prompt_tokens) + BigInt(usage.completion_tokens) : null)) };
}
export function usageAggregateLabel(value: UsageAggregate): string {
  if (value.coverage === "no_requests") return "未start请求；无用量报告";
  if (value.reported_sum === null) return `unknown（${value.unknown_requests}次请求未提供）`;
  return `${value.reported_sum}${value.coverage === "partial" ? "（仅已知部分和）" : "（完整reported和）"}；已知${value.known_requests}次，unknown ${value.unknown_requests}次`;
}
