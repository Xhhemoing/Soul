import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import { randomBytes, randomInt, timingSafeEqual } from "node:crypto";
import { access, writeFile } from "node:fs/promises";
import { isAbsolute, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { check, object, readBundle, validateBundle, ReviewError, type ReviewBundle } from "./b-review-model.ts";
import { createGeneration, generationHost, type FreshnessCheck } from "./b-review-generation.ts";
import { executableFreshness } from "./b-review-source.ts";
import { reviewPage } from "./b-review-page.ts";
export { projectCandidate, readBundle, type ReviewBundle, type ReviewCandidate } from "./b-review-model.ts";
export interface ReviewerOptions { ttlMs?: number; receiptPath?: string; metadataPath?: string; generationCredentialsPath?: string; verifyFreshness?: FreshnessCheck; browseOnly?: boolean }
async function newPath(path: string | undefined) {
  if (path === undefined) return; check(isAbsolute(path), "ABSOLUTE_OUTPUT_PATH_REQUIRED");
  try { await access(path); } catch (error) { if ((error as NodeJS.ErrnoException).code === "ENOENT") return; throw new ReviewError("OUTPUT_UNAVAILABLE"); } throw new ReviewError("OUTPUT_ALREADY_EXISTS");
}
function uniqueHeader(request: IncomingMessage, name: string): string | null {
  let result: string | null = null, count = 0;
  for (let i = 0; i < request.rawHeaders.length; i += 2) if (request.rawHeaders[i].toLowerCase() === name) { result = request.rawHeaders[i + 1]; count++; }
  return count === 1 ? result : null;
}
async function readRequest(request: IncomingMessage) {
  check(uniqueHeader(request, "content-type") === "application/json", "INVALID_REQUEST"); const chunks: Buffer[] = []; let size = 0;
  for await (const chunk of request) { size += chunk.length; check(size <= 16 * 1024, "REQUEST_TOO_LARGE"); chunks.push(chunk); }
  try { return JSON.parse(Buffer.concat(chunks).toString("utf8")); } catch { throw new ReviewError("INVALID_REQUEST"); }
}
export async function createReviewer(input: ReviewBundle | null, options: ReviewerOptions = {}) {
  validateBundle(input); check(!(options.browseOnly && options.generationCredentialsPath), "BROWSE_ONLY_CANNOT_CONFIGURE_GENERATION"); const ttlMs = options.ttlMs ?? 1200000; check(Number.isInteger(ttlMs) && ttlMs > 0 && ttlMs <= 1200000, "INVALID_TTL");
  await newPath(options.metadataPath); await newPath(options.receiptPath);
  if (options.metadataPath && options.receiptPath) check(resolve(options.metadataPath).toLowerCase() !== resolve(options.receiptPath).toLowerCase(), "OUTPUT_PATHS_MUST_DIFFER");
  if (options.generationCredentialsPath) check(isAbsolute(options.generationCredentialsPath), "ABSOLUTE_GENERATION_CREDENTIALS_REQUIRED");
  const metadataCounts = { candidate_count: input.candidate_count, synthetic: input.synthetic, source_kind: input.source_kind, exclusions: input.exclusions, redaction: input.redaction };
  let held: ReviewBundle | null = input; input = null; let capability = randomBytes(32).toString("base64url");
  const nonce = randomBytes(24).toString("base64url"), expiresAt = new Date(Date.now() + ttlMs).toISOString();
  const generation = createGeneration(() => held, options.generationCredentialsPath ? await generationHost(options.generationCredentialsPath) : null, options.verifyFreshness, options.browseOnly ?? false, () => { void close().catch(() => {}); });
  let stopped = false, origin = "", authority = ""; let timer: ReturnType<typeof setTimeout> | undefined;
  let resolveClosed!: () => void, rejectClosed!: (error: unknown) => void; const closed = new Promise<void>((resolve, reject) => { resolveClosed = resolve; rejectClosed = reject; });
  void closed.catch(() => {}); // A caller can attach its settlement handler after creation.
  const close = async () => {
    if (!stopped) { stopped = true; clearTimeout(timer); if (held) held.candidates.length = 0; held = null; capability = "";
      try {
      const scores = generation.state().ratings;
      if (options.receiptPath) try { await writeFile(options.receiptPath, JSON.stringify({ group: "B", recorded_at: new Date().toISOString(), ratings: scores }, null, 2) + "\n", { encoding: "utf8", flag: "wx", mode: 0o600 }); } catch {}
      server.close(); server.closeAllConnections(); await generation.shutdown(); resolveClosed();
      } catch (error) { rejectClosed(error); }
    }
    await closed;
  };
  const reply = (response: ServerResponse, status: number, body: unknown) => { response.writeHead(status, { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff" }); response.end(JSON.stringify(body)); };
  const server = createServer(async (request, response) => {
    try {
      if (uniqueHeader(request, "host") !== authority) { reply(response, 403, { code: "HOST_REJECTED" }); return; }
      const requestOrigin = uniqueHeader(request, "origin");
      if (request.method === "GET" && request.url === "/") { if (request.headers.origin !== undefined && requestOrigin !== origin) { reply(response, 403, { code: "ORIGIN_REJECTED" }); return; }
        response.writeHead(200, { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": `default-src 'none'; script-src 'nonce-${nonce}'; style-src 'nonce-${nonce}'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'` }); response.end(reviewPage(nonce, expiresAt, options.browseOnly ?? false)); return; }
      const routes = ["/api/bundle", "/api/close", "/api/rating", "/api/generation/status", "/api/generation/activate", "/api/generation/invalidate", "/api/generation/prepare", "/api/generation/approve"];
      if (request.method !== "POST" || !routes.includes(request.url ?? "")) { reply(response, 404, { code: "NOT_FOUND" }); return; }
      if (requestOrigin !== origin) { reply(response, 403, { code: "ORIGIN_REJECTED" }); return; }
      const wanted = Buffer.from(`Bearer ${capability}`), supplied = Buffer.from(uniqueHeader(request, "authorization") ?? "");
      if (!capability || supplied.length !== wanted.length || !timingSafeEqual(supplied, wanted)) { reply(response, 401, { code: "AUTH_REJECTED" }); return; }
      const body = await readRequest(request); check(object(body), "INVALID_REQUEST");
      // Inbound headers/body retain their 5s deadline. Only the authenticated
      // generation response may span bounded 15s source/host calls.
      if (request.url?.startsWith("/api/generation/")) request.socket.setTimeout(120000);
      if (request.url === "/api/close") { check(Object.keys(body).length === 0, "INVALID_REQUEST"); response.once("finish", () => { void close().catch(() => {}); }); reply(response, 200, { code: "CLOSED" }); return; }
      check(held !== null && !stopped, "MATERIAL_RELEASED");
      if (request.url === "/api/bundle") { check(Object.keys(body).length === 0, "INVALID_REQUEST"); reply(response, 200, held); return; }
      let value: unknown;
      switch (request.url) {
        case "/api/rating": value = generation.rate(body); break;
        case "/api/generation/activate": value = await generation.activate(body); break;
        case "/api/generation/status": value = await generation.poll(); break;
        case "/api/generation/invalidate": value = await generation.invalidate(); break;
        case "/api/generation/prepare": value = await generation.prepare(body); break;
        case "/api/generation/approve": value = await generation.approve(body); break;
      }
      if (!stopped) reply(response, 200, value);
    } catch (error) { if (!response.destroyed) reply(response, 409, { code: error instanceof ReviewError ? error.message : "REVIEWER_INTERNAL_ERROR" }); }
  });
  server.requestTimeout = 5000; server.headersTimeout = 5000; server.setTimeout(5000, (socket) => socket.destroy());
  server.on("clientError", (_error, socket) => socket.end("HTTP/1.1 400 Bad Request\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"));
  try {
    for (let attempt = 0; ; attempt++) { try { await new Promise<void>((resolve, reject) => { const fail = (error: Error) => reject(error); server.once("error", fail); server.listen(randomInt(49152, 65536), "127.0.0.1", () => { server.off("error", fail); resolve(); }); }); break; } catch (error) { if ((error as NodeJS.ErrnoException).code !== "EADDRINUSE" || attempt >= 7) throw new ReviewError("LOOPBACK_BIND_FAILED"); } }
    const port = (server.address() as { port: number }).port; authority = `127.0.0.1:${port}`; origin = `http://127.0.0.1:${port}`; const url = `${origin}/#${capability}`;
    if (options.metadataPath) await writeFile(options.metadataPath, JSON.stringify({ group: "B", url, expires_at: expiresAt, ...metadataCounts }, null, 2) + "\n", { encoding: "utf8", flag: "wx", mode: 0o600 });
    timer = setTimeout(() => { void close().catch(() => {}); }, ttlMs); return { origin, url, close, closed, failure: generation.failure };
  } catch (error) { await close(); throw error instanceof ReviewError ? error : new ReviewError("REVIEWER_START_FAILED"); }
}
export function reviewerCliOptions(args: string[]): ReviewerOptions {
  const values = new Map<string, string>(); const permitted = ["--metadata", "--receipt", "--generation-credentials", "--source-executable", "--source-root"]; let browseOnly = false;
  for (let i = 0; i < args.length; i++) { const name = args[i]; if (name === "--browse-only") { check(!browseOnly, "INVALID_ARGUMENTS"); browseOnly = true; continue; }
    const value = args[++i]; check(permitted.includes(name) && !values.has(name) && value && !value.startsWith("--"), "INVALID_ARGUMENTS"); values.set(name, value); }
  const metadataPath = values.get("--metadata"); check(metadataPath, "METADATA_PATH_REQUIRED");
  check(values.has("--source-executable") === values.has("--source-root"), "EXPLICIT_SOURCE_PAIR_REQUIRED");
  check(browseOnly ? !values.has("--generation-credentials") : values.has("--generation-credentials"), "GENERATION_CREDENTIALS_OR_EXPLICIT_BROWSE_ONLY_REQUIRED");
  return { metadataPath, receiptPath: values.get("--receipt"), generationCredentialsPath: values.get("--generation-credentials"), browseOnly,
    verifyFreshness: values.has("--source-executable") ? executableFreshness(values.get("--source-executable")!, values.get("--source-root")!) : undefined };
}
async function cli(args: string[]) {
  // Configuration is checked before consuming any source text from stdin.
  const options = reviewerCliOptions(args); const viewer = await createReviewer(await readBundle(process.stdin), options);
  process.stdout.write(options.browseOnly ? "B_BROWSE_ONLY_READY\n" : "B_REVIEWER_READY\n"); const stop = () => { void viewer.close().catch(() => {}); }; process.once("SIGINT", stop); process.once("SIGTERM", stop); await viewer.closed; process.removeListener("SIGINT", stop); process.removeListener("SIGTERM", stop); check(viewer.failure() === null, viewer.failure()!);
}if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) void cli(process.argv.slice(2)).catch((error) => { process.stderr.write(`${error instanceof ReviewError ? error.message : "B_REVIEWER_FAILED"}\n`); process.exitCode = 1; });
