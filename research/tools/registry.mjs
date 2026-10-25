#!/usr/bin/env node
// Builds research/registry.md from experiment cards and run records.
// Usage: node research/tools/registry.mjs [--check]
//   --check  validate only; exit 1 if any card or run is malformed or the
//            committed registry.md is out of date.

import { readFileSync, readdirSync, existsSync, writeFileSync } from "node:fs";
import { join, dirname, relative } from "node:path";
import { fileURLToPath } from "node:url";

const STAGES = ["connector", "store", "process", "index", "context", "model", "ui"];
const STATUSES = ["planned", "running", "done", "abandoned"];
const RUN_STATUSES = ["ok", "failed", "interrupted", "partial"];
const REQUIRED = ["id", "title", "stage", "status", "dataset", "metrics", "decision", "created"];

// Front matter is flat `key: value` lines between two `---` fences.
export function parseFrontMatter(text) {
  const match = /^---\r?\n([\s\S]*?)\r?\n---/.exec(text);
  if (!match) return null;
  const fields = {};
  for (const line of match[1].split(/\r?\n/)) {
    const at = line.indexOf(":");
    if (at <= 0) continue;
    fields[line.slice(0, at).trim()] = line.slice(at + 1).trim();
  }
  return fields;
}

export function validateCard(card, dirName) {
  const problems = [];
  for (const key of REQUIRED) {
    if (!card[key]) problems.push(`missing field "${key}"`);
  }
  if (card.id && !/^(EXP|HIST)-\d{3}$/.test(card.id)) problems.push(`bad id "${card.id}"`);
  if (card.id && !dirName.startsWith(`${card.id}-`)) problems.push(`directory should start with "${card.id}-"`);
  if (card.stage && !STAGES.includes(card.stage)) problems.push(`unknown stage "${card.stage}"`);
  if (card.status && !STATUSES.includes(card.status)) problems.push(`unknown status "${card.status}"`);
  if (card.created && !/^\d{4}-\d{2}-\d{2}$/.test(card.created)) problems.push(`bad created date "${card.created}"`);
  if (card.id?.startsWith("HIST-") && !card.source) problems.push(`historical card needs "source"`);
  return problems;
}

export function validateRun(run, card) {
  const problems = [];
  if (run.exp !== card.id) problems.push(`exp "${run.exp}" does not match card ${card.id}`);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(run.date ?? "")) problems.push(`bad date "${run.date}"`);
  if (!run.sha) problems.push(`missing sha`);
  if (!RUN_STATUSES.includes(run.status)) problems.push(`unknown status "${run.status}"`);
  if (run.metrics === undefined || typeof run.metrics !== "object" || Array.isArray(run.metrics)) {
    problems.push(`metrics must be an object`);
  } else {
    const allowed = card.metrics.split(",").map((m) => m.trim());
    for (const [name, value] of Object.entries(run.metrics)) {
      if (!allowed.includes(name)) problems.push(`metric "${name}" not listed on the card`);
      if (typeof value !== "number" || !Number.isFinite(value)) {
        problems.push(`metric "${name}" must be a finite number; record untested metrics under "missing"`);
      }
    }
  }
  if (run.missing !== undefined && !Array.isArray(run.missing)) problems.push(`missing must be an array`);
  return problems;
}

export function loadExperiments(root) {
  const dir = join(root, "experiments");
  const experiments = [];
  const problems = [];
  for (const name of readdirSync(dir, { withFileTypes: true })) {
    if (!name.isDirectory() || name.name.startsWith("_")) continue;
    const cardPath = join(dir, name.name, "card.md");
    if (!existsSync(cardPath)) {
      problems.push(`${name.name}: no card.md`);
      continue;
    }
    const card = parseFrontMatter(readFileSync(cardPath, "utf8"));
    if (!card) {
      problems.push(`${name.name}/card.md: no front matter`);
      continue;
    }
    for (const p of validateCard(card, name.name)) problems.push(`${name.name}/card.md: ${p}`);
    const runs = [];
    const runDir = join(dir, name.name, "runs");
    if (existsSync(runDir)) {
      for (const file of readdirSync(runDir).filter((f) => f.endsWith(".json")).sort()) {
        let run;
        try {
          run = JSON.parse(readFileSync(join(runDir, file), "utf8"));
        } catch (error) {
          problems.push(`${name.name}/runs/${file}: invalid JSON (${error.message})`);
          continue;
        }
        for (const p of validateRun(run, card)) problems.push(`${name.name}/runs/${file}: ${p}`);
        runs.push(run);
      }
    }
    experiments.push({ dir: name.name, card, runs });
  }
  experiments.sort((a, b) => a.card.id.localeCompare(b.card.id));
  return { experiments, problems };
}

function lastRunSummary(runs) {
  if (runs.length === 0) return "—";
  const last = runs[runs.length - 1];
  const failed = runs.filter((r) => r.status !== "ok").length;
  return `${runs.length} 次（最近 ${last.date} ${last.status}${failed ? `，未成功 ${failed}` : ""}）`;
}

export function renderRegistry(experiments) {
  const lines = [
    "# 实验总表",
    "",
    "由 `node research/tools/registry.mjs` 生成，不要手改。流程与字段见 [README](README.md)。",
    "",
    "| 编号 | 问题 | 环节 | 状态 | 数据集 | 运行 | 决定 |",
    "| --- | --- | --- | --- | --- | --- | --- |",
  ];
  for (const { dir, card, runs } of experiments) {
    const title = card.title.replaceAll("|", "\\|");
    lines.push(
      `| [${card.id}](experiments/${dir}/card.md) | ${title} | ${card.stage} | ${card.status} | ${card.dataset} | ${lastRunSummary(runs)} | ${card.decision} |`,
    );
  }
  const counts = STATUSES.map((s) => `${s} ${experiments.filter((e) => e.card.status === s).length}`).join("，");
  lines.push("", `合计 ${experiments.length}：${counts}。`, "");
  return lines.join("\n");
}

function main() {
  const root = join(dirname(fileURLToPath(import.meta.url)), "..");
  const check = process.argv.includes("--check");
  const { experiments, problems } = loadExperiments(root);
  if (problems.length > 0) {
    for (const p of problems) console.error(`research: ${p}`);
    process.exit(1);
  }
  const output = renderRegistry(experiments);
  const target = join(root, "registry.md");
  if (check) {
    const current = existsSync(target) ? readFileSync(target, "utf8").replaceAll("\r\n", "\n") : "";
    if (current !== output) {
      console.error(`research: ${relative(process.cwd(), target)} is out of date; run node research/tools/registry.mjs`);
      process.exit(1);
    }
    console.log(`research: ${experiments.length} experiments OK`);
    return;
  }
  writeFileSync(target, output, "utf8");
  console.log(`research: wrote ${experiments.length} experiments to ${relative(process.cwd(), target)}`);
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) main();
