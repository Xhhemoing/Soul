export interface RunOptions {
  real: boolean;
  approveSyntheticT3: boolean;
  maxRequests: number;
  budgetUsd: number | null;
  acceptUnknownCost: boolean;
  prepareOnly: boolean;
  scenario?: "golden" | "cancel";
  pollMs?: number;
  settleTimeoutMs?: number;
}
export class LabError extends Error {
  constructor(code: string) { super(code); this.name = "LabError"; }
}
export function startPolicy(mode: string, options: RunOptions): { allowStart: boolean; reason: string | null } {
  if (!Number.isInteger(options.maxRequests) || options.maxRequests < 1 || options.maxRequests > 20) throw new LabError("MAX_REQUESTS_MUST_BE_1_TO_20");
  if (options.budgetUsd !== null && (!Number.isFinite(options.budgetUsd) || options.budgetUsd <= 0)) throw new LabError("INVALID_BUDGET");
  if (!((mode === "real" && options.real) || (mode === "fake" && !options.real))) throw new LabError("HOST_MODE_NOT_EXPLICITLY_SELECTED");
  const reason = options.prepareOnly ? "explicit_prepare_only" : !options.approveSyntheticT3 ? "synthetic_t3_not_approved"
    : mode === "real" && options.budgetUsd === null ? "budget_unknown"
    : mode === "real" && !options.acceptUnknownCost ? "unknown_cost_not_accepted" : null;
  return { allowStart: reason === null, reason };
}

// This client only reaches the dedicated local transport. It has no external
// model endpoint or API-key handling, and refuses redirects to other origins.
export class LabClient {
  #endpoint: string;
  #token: string;
  #timeoutMs: number;
  constructor(credentials: { endpoint: string; token: string }, timeoutMs = 15_000) {
    if (!/^http:\/\/127\.0\.0\.1:[1-9]\d*\/?$/.test(credentials.endpoint)) throw new LabError("LOOPBACK_ORIGIN_REQUIRED");
    const url = new URL(credentials.endpoint);
    if (url.port === "" || Number(url.port) > 65535) throw new LabError("INVALID_LOOPBACK_PORT");
    if (typeof credentials.token !== "string" || !/^[\x21-\x7e]+$/.test(credentials.token)) throw new LabError("INVALID_LAB_TOKEN");
    this.#endpoint = url.origin; this.#token = credentials.token; this.#timeoutMs = timeoutMs;
  }
  async request<T = Record<string, unknown>>(path: string, body?: unknown): Promise<T> {
    if (!(path.startsWith("/v1/lab/") || /^\/v1\/imports\/[0-9a-f-]{36}(?:\/confirm)?$/.test(path)) || /[?#]/.test(path)) throw new LabError("LAB_ROUTE_REQUIRED");
    const encoded = body === undefined ? undefined : JSON.stringify(body);
    if (encoded !== undefined && Buffer.byteLength(encoded, "utf8") > 64 * 1024) throw new LabError("REQUEST_TOO_LARGE");
    let response: Response;
    try {
      response = await fetch(this.#endpoint + path, { method: body === undefined ? "GET" : "POST", redirect: "error",
        headers: { Authorization: `Bearer ${this.#token}`, ...(encoded === undefined ? {} : { "Content-Type": "application/json" }) },
        body: encoded, signal: AbortSignal.timeout(this.#timeoutMs) });
    } catch { throw new LabError("LAB_TRANSPORT_FAILED_NO_RETRY"); }
    if (!response.ok) throw new LabError(`LAB_HTTP_${response.status}`);
    try { return await response.json() as T; } catch { throw new LabError("LAB_RESPONSE_NOT_JSON"); }
  }
}
