import { spawn, type ChildProcess } from "node:child_process";
import { access, writeFile } from "node:fs/promises";
import { isAbsolute, join } from "node:path";
import { pathToFileURL } from "node:url";
import { setTimeout as delay } from "node:timers/promises";
import { createReviewer, type ReviewerOptions } from "./b-group-review.ts";
import { check, readBundle, ReviewError } from "./b-review-model.ts";
import { executableFreshness } from "./b-review-source.ts";
import { generationHost } from "./b-review-generation.ts";
export interface StartOptions {
  mode: "fake" | "real" | "browse-only"; sourceExecutable: string; sourceRoot?: string; synthetic: boolean;
  hostExecutable?: string; hostRoot?: string; metadataPath: string; receiptPath?: string;
  origin?: string; model?: string; keyEnv?: string; timeoutSecs: number;
}
export function parseStartArgs(args: string[]): StartOptions {
  const flags = new Set(["--fake", "--real", "--browse-only", "--synthetic"]);
  const fields = new Set(["--host-executable", "--host-root", "--source-executable", "--source-root", "--metadata", "--receipt", "--origin", "--model", "--key-env", "--timeout-secs"]);
  const values = new Map<string, string | true>();
  for (let i = 0; i < args.length; i++) { const key = args[i]; check(!values.has(key) && (flags.has(key) || fields.has(key)), "INVALID_START_ARGUMENTS");
    if (flags.has(key)) values.set(key, true); else { const value = args[++i]; check(value && !value.startsWith("--"), "START_VALUE_REQUIRED"); values.set(key, value); } }
  const modes = ["fake", "real", "browse-only"].filter((mode) => values.has("--" + mode)); check(modes.length === 1, "EXPLICIT_START_MODE_REQUIRED");
  const value = (key: string) => values.get(key) as string | undefined;
  const mode = modes[0] as StartOptions["mode"], synthetic = values.has("--synthetic");
  const sourceExecutable = value("--source-executable"), sourceRoot = value("--source-root"), metadataPath = value("--metadata"), hostExecutable = value("--host-executable"), hostRoot = value("--host-root");
  check(sourceExecutable && isAbsolute(sourceExecutable) && metadataPath && isAbsolute(metadataPath), "EXPLICIT_ABSOLUTE_PATHS_REQUIRED");
  check(synthetic ? !sourceRoot : !!sourceRoot && isAbsolute(sourceRoot), "EXPLICIT_SOURCE_MODE_REQUIRED");
  const receiptPath = value("--receipt"); check(!receiptPath || isAbsolute(receiptPath), "EXPLICIT_ABSOLUTE_PATHS_REQUIRED");
  const origin = value("--origin"), model = value("--model"), keyEnv = value("--key-env"), timeoutSecs = Number(value("--timeout-secs") ?? 120);
  check(Number.isInteger(timeoutSecs) && timeoutSecs >= 1 && timeoutSecs <= 600, "INVALID_HOST_TIMEOUT");
  if (mode === "browse-only") check(!hostExecutable && !hostRoot && !origin && !model && !keyEnv && !values.has("--timeout-secs"), "BROWSE_ONLY_CANNOT_CONFIGURE_GENERATION");
  else { check(hostExecutable && isAbsolute(hostExecutable) && hostRoot && isAbsolute(hostRoot), "GENERATION_HOST_REQUIRED");
    if (mode === "real") { check(origin && model?.trim() && keyEnv && /^[A-Za-z_][A-Za-z0-9_]*$/.test(keyEnv), "EXPLICIT_REAL_ENDPOINT_MODEL_KEY_ENV_REQUIRED");
      let url: URL; try { url = new URL(origin); } catch { throw new ReviewError("INVALID_REAL_ORIGIN"); }
      check(["http:", "https:"].includes(url.protocol) && !url.username && !url.password && !url.search && !url.hash, "INVALID_REAL_ORIGIN");
    } else check(!origin && !model && !keyEnv && !values.has("--timeout-secs"), "FAKE_MODE_CANNOT_CONFIGURE_REAL_ENDPOINT"); }
  return { mode, synthetic, sourceExecutable, sourceRoot, metadataPath, receiptPath, hostExecutable, hostRoot, origin, model, keyEnv, timeoutSecs };
}
async function absent(path: string) {
  try { await access(path); } catch (error) { if ((error as NodeJS.ErrnoException).code === "ENOENT") return; throw new ReviewError("START_PATH_UNAVAILABLE"); }
  throw new ReviewError("START_PATH_ALREADY_EXISTS");
}
function exitOf(child: ChildProcess): Promise<number | null> { return new Promise((resolve) => { child.once("exit", resolve); child.once("error", () => resolve(null)); }); }
function localEnvironment(): NodeJS.ProcessEnv {
  const env: NodeJS.ProcessEnv = {}; for (const key of ["PATH", "Path", "SystemRoot", "WINDIR", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA"]) if (process.env[key] !== undefined) env[key] = process.env[key]; return env;
}
async function sourceBundle(options: StartOptions) {
  const child = spawn(options.sourceExecutable, options.synthetic ? ["--synthetic"] : ["--source-root", options.sourceRoot!], { windowsHide: true, env: localEnvironment(), stdio: ["ignore", "pipe", "ignore"] });
  const exited = exitOf(child), timer = setTimeout(() => child.kill(), 15000);
  try { const [bundle, code] = await Promise.all([readBundle(child.stdout!), exited]); check(code === 0 && bundle.synthetic === options.synthetic, "SOURCE_READER_FAILED"); return bundle; }
  catch { child.kill(); await exited; throw new ReviewError("SOURCE_READER_FAILED"); } finally { clearTimeout(timer); }
}
export async function settleReview(viewer: { closed: Promise<void>; failure(): string | null }, stopHost: () => Promise<void>) {
  try { try { await viewer.closed; } finally { await stopHost(); } }
  catch (error) { if (viewer.failure() === "UPSTREAM_HTTP_401") throw new ReviewError("UPSTREAM_HTTP_401_WITH_SETTLEMENT_UNKNOWN"); throw error; }
  check(viewer.failure() === null, viewer.failure()!);
}
export async function startReview(options: StartOptions) {
  await absent(options.metadataPath); if (options.receiptPath) await absent(options.receiptPath);
  const deadline = Date.now() + 20 * 60 * 1000; let host: ChildProcess | null = null; let hostExit: Promise<number | null> | null = null; let hostStopped = false;
  const environment = localEnvironment();
  const stopHost = async () => {
    if (!host || hostStopped) return; hostStopped = true;
    try { await writeFile(join(options.hostRoot!, "stop"), "", { encoding: "utf8", flag: "wx" }); } catch (error) { check((error as NodeJS.ErrnoException).code === "EEXIST", "HOST_STOP_UNAVAILABLE"); }
    const timeout = Symbol("timeout"); const timer = delay(180000, timeout, { ref: false });
    const code = await Promise.race([hostExit!, timer]); check(code !== timeout && code === 0, "HOST_SETTLEMENT_FAILED_OR_UNKNOWN");
    if (options.keyEnv) environment[options.keyEnv] = "";
  };
  try {
    let credentialsPath: string | undefined;
    if (options.mode !== "browse-only") {
      check(options.hostRoot && options.hostExecutable, "GENERATION_HOST_REQUIRED"); await absent(options.hostRoot);
      const args = ["--author-review", "--root", options.hostRoot, "--serve-seconds", "1200"];
      if (options.mode === "real") { check(options.origin && options.model && options.keyEnv && process.env[options.keyEnv]?.trim(), "DESIGNATED_KEY_ENV_UNAVAILABLE");
        environment[options.keyEnv] = process.env[options.keyEnv]; args.push("--real", "--origin", options.origin, "--model", options.model, "--timeout-secs", String(options.timeoutSecs), "--key-env", options.keyEnv); }
      host = spawn(options.hostExecutable, args, { windowsHide: true, env: environment, stdio: ["ignore", "ignore", "ignore"] }); hostExit = exitOf(host);
      credentialsPath = join(options.hostRoot, "credentials.json");
      const readyBy = Date.now() + 15000;
      for (;;) { try { await access(credentialsPath); break; } catch {}
        check(host.exitCode === null && host.pid !== undefined && Date.now() < readyBy, "AUTHOR_REVIEW_HOST_NOT_READY"); await delay(25); }
      const client = await generationHost(credentialsPath); let info: any;
      try { info = await client.request("/v1/review/info"); } finally { client.clear?.(); }
      check(info.purpose === "author_review" && info.synthetic_only === false && info.mode === options.mode, "AUTHOR_REVIEW_HOST_MISMATCH");
      if (options.mode === "real") check(info.endpoint?.origin === new URL(options.origin!).origin && info.endpoint?.model === options.model, "AUTHOR_REVIEW_ENDPOINT_MODEL_MISMATCH");
      else check(typeof info.endpoint?.origin === "string" && /^http:\/\/127\.0\.0\.1:[1-9]\d*$/.test(info.endpoint.origin) && info.endpoint.model === "synthetic-fake", "AUTHOR_REVIEW_FAKE_HOST_MISMATCH");
    }
    const bundle = await sourceBundle(options);
    const viewerOptions: ReviewerOptions = { metadataPath: options.metadataPath, receiptPath: options.receiptPath, generationCredentialsPath: credentialsPath, browseOnly: options.mode === "browse-only",
      ttlMs: Math.max(1, deadline - Date.now()), verifyFreshness: options.synthetic ? undefined : executableFreshness(options.sourceExecutable, options.sourceRoot!) };
    const viewer = await createReviewer(bundle, viewerOptions);
    const closed = settleReview(viewer, stopHost);
    return { origin: viewer.origin, url: viewer.url, closed, close: async () => { await viewer.close(); await closed; }, mode: options.mode, configured: options.mode !== "browse-only" };
  } catch (error) {
    if (host?.pid !== undefined) {
      // A rejected host may already have exited without creating its root.
      // Settle that child directly; writing stop would mask the startup error.
      if (host.exitCode !== null || host.signalCode !== null) await hostExit;
      else await stopHost();
    }
    throw error instanceof ReviewError ? error : new ReviewError("B_REPLY_START_FAILED");
  }
}
async function cli() {
  const session = await startReview(parseStartArgs(process.argv.slice(2))); process.stdout.write(session.configured ? "B_REPLY_READY\n" : "B_BROWSE_ONLY_READY\n");
  const close = () => { void session.close().catch(() => {}); }; process.once("SIGINT", close); process.once("SIGTERM", close); await session.closed; process.removeListener("SIGINT", close); process.removeListener("SIGTERM", close);
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) void cli().catch((error) => { process.stderr.write(`${error instanceof ReviewError ? error.message : "B_REPLY_START_FAILED"}\n`); process.exitCode = 1; });
