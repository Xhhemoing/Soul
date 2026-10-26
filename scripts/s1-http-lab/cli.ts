import { mkdir, readFile, writeFile } from "node:fs/promises";
import { isAbsolute, join } from "node:path";
import { pathToFileURL } from "node:url";
import { cases } from "./cases.ts";
import { LabClient, LabError, type RunOptions } from "./client.ts";
import { reportMarkdown, runSuite, type LabReport } from "./runner.ts";

export function parseCli(args: string[]): { credentials: string | null; output: string; scorecardOnly: boolean; options: RunOptions } {
  const flags = new Set(["--real", "--approve-synthetic-t3", "--accept-unknown-cost", "--prepare-only", "--scorecard-only"]);
  const values = new Set(["--credentials", "--output", "--max-requests", "--budget-usd", "--scenario", "--settle-timeout-ms"]);
  const parsed = new Map<string, string | boolean>();
  for (let index = 0; index < args.length; index++) {
    const key = args[index];
    if (parsed.has(key) || (!flags.has(key) && !values.has(key))) throw new LabError("UNKNOWN_OR_DUPLICATE_ARGUMENT");
    if (flags.has(key)) parsed.set(key, true);
    else { const value = args[++index]; if (!value || value.startsWith("--")) throw new LabError("ARGUMENT_VALUE_REQUIRED"); parsed.set(key, value); }
  }
  const output = parsed.get("--output");
  const credentials = parsed.get("--credentials");
  const scorecardOnly = parsed.has("--scorecard-only");
  if (typeof output !== "string" || !isAbsolute(output)) throw new LabError("NEW_ABSOLUTE_OUTPUT_DIRECTORY_REQUIRED");
  if (!scorecardOnly && (typeof credentials !== "string" || !isAbsolute(credentials))) throw new LabError("EXPLICIT_ABSOLUTE_LAB_CREDENTIALS_REQUIRED");
  const maxRequests = Number(parsed.get("--max-requests") ?? 20);
  const budgetUsd = parsed.has("--budget-usd") ? Number(parsed.get("--budget-usd")) : null;
  const settleTimeoutMs = Number(parsed.get("--settle-timeout-ms") ?? 180_000);
  const scenario = String(parsed.get("--scenario") ?? "golden");
  if (!Number.isInteger(maxRequests) || maxRequests < 1 || maxRequests > 20) throw new LabError("MAX_REQUESTS_MUST_BE_1_TO_20");
  if (budgetUsd !== null && (!Number.isFinite(budgetUsd) || budgetUsd <= 0)) throw new LabError("INVALID_BUDGET");
  if (!Number.isInteger(settleTimeoutMs) || settleTimeoutMs < 1000 || settleTimeoutMs > 600_000) throw new LabError("INVALID_SETTLE_TIMEOUT");
  if (scenario !== "golden" && scenario !== "cancel") throw new LabError("UNKNOWN_SCENARIO");
  return { credentials: typeof credentials === "string" ? credentials : null, output, scorecardOnly,
    options: { real: parsed.has("--real"), approveSyntheticT3: parsed.has("--approve-synthetic-t3"), maxRequests, budgetUsd,
      acceptUnknownCost: parsed.has("--accept-unknown-cost"), prepareOnly: parsed.has("--prepare-only"), scenario, settleTimeoutMs } };
}
async function saveReport(directory: string, report: LabReport): Promise<void> {
  await writeFile(join(directory, "report.json"), JSON.stringify(report, null, 2) + "\n", { encoding: "utf8", mode: 0o600 });
  await writeFile(join(directory, "report.md"), reportMarkdown(report), { encoding: "utf8", mode: 0o600 });
}
export async function main(args: string[]): Promise<number> {
  const config = parseCli(args);
  // Refuse to overwrite prior evidence. The caller chooses a new directory.
  await mkdir(config.output, { recursive: false });
  const scorecard = cases.map((item) => ({ case_id: item.id, title: item.title, target: item.target, owner_history: item.ownerHistory,
    peer_history: item.peerHistory, intent: item.intent, expected_criteria: item.expectedCriteria, author_rating: null, author_notes: null }));
  await writeFile(join(config.output, "author-scorecard.json"), JSON.stringify({ A_group: "synthetic", synthetic_only: true, note: "合成黄金候选，不代表作者真实风格；五档评分请作者填写。", rating_options: ["可直接用", "轻改", "重写", "拒绝", "未生成"], cases: scorecard }, null, 2) + "\n", { encoding: "utf8", mode: 0o600 });
  if (config.scorecardOnly) { process.stdout.write(`待作者评分表：${join(config.output, "author-scorecard.json")}\n`); return 0; }
  let credentials: { endpoint: string; token: string };
  try { credentials = JSON.parse(await readFile(config.credentials!, { encoding: "utf8" })); }
  catch { throw new LabError("LAB_CREDENTIALS_UNREADABLE"); }
  const client = new LabClient(credentials);
  const report = await runSuite(client, config.options, (value) => saveReport(config.output, value));
  await saveReport(config.output, report);
  process.stdout.write(`合成演练报告：${join(config.output, "report.md")}\n模式：${report.run_mode}；start ${report.started_requests}/${report.max_requests}；人工评分待填写；费用未知。\n`);
  return report.errors.length ? 1 : 0;
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main(process.argv.slice(2)).then((code) => { process.exitCode = code; }, (error) => {
    // Never print raw HTTP bodies, native exceptions, credentials, or tokens.
    process.stderr.write(`${error instanceof LabError ? error.message : "RUNNER_FAILED_SEE_LOCAL_REPORT"}\n`); process.exitCode = 1;
  });
}
