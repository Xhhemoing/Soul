import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from "node:fs";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { parseFrontMatter, validateCard, validateRun, loadExperiments, renderRegistry } from "./registry.mjs";

const CARD = `---
id: EXP-007
title: a question | with a pipe
stage: index
status: running
dataset: DS-002
metrics: recall_at_10, latency_ms
decision: 待定
created: 2026-10-25
---

# body
`;

function withTree(build) {
  const root = mkdtempSync(join(tmpdir(), "soul-research-"));
  try {
    mkdirSync(join(root, "experiments"));
    build(root);
    return loadExperiments(root);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
}

test("front matter keeps values that contain colons", () => {
  const card = parseFrontMatter("---\nid: EXP-001\ntitle: ratio: a/b\n---\n");
  assert.deepEqual(card, { id: "EXP-001", title: "ratio: a/b" });
});

test("a card without front matter is reported, not skipped", () => {
  const { problems } = withTree((root) => {
    mkdirSync(join(root, "experiments", "EXP-001-x"));
    writeFileSync(join(root, "experiments", "EXP-001-x", "card.md"), "# no fences\n");
  });
  assert.deepEqual(problems, ["EXP-001-x/card.md: no front matter"]);
});

test("card validation names each bad field", () => {
  const card = parseFrontMatter(CARD.replace("stage: index", "stage: vibes"));
  assert.deepEqual(validateCard(card, "EXP-007-x"), ['unknown stage "vibes"']);
  assert.deepEqual(validateCard(parseFrontMatter(CARD), "EXP-008-x"), ['directory should start with "EXP-007-"']);
});

test("historical cards must point at their source record", () => {
  const card = parseFrontMatter(CARD.replace("EXP-007", "HIST-001"));
  assert.deepEqual(validateCard(card, "HIST-001-x"), ['historical card needs "source"']);
});

test("an untested metric must go under missing, never as zero or null", () => {
  const card = parseFrontMatter(CARD);
  const run = { exp: "EXP-007", date: "2026-10-26", sha: "abc", status: "partial", metrics: { recall_at_10: null } };
  assert.match(validateRun(run, card).join(), /must be a finite number/);
  const fine = { ...run, metrics: { recall_at_10: 0.8 }, missing: ["latency_ms: timer not wired"] };
  assert.deepEqual(validateRun(fine, card), []);
});

test("metrics not declared on the card are rejected", () => {
  const card = parseFrontMatter(CARD);
  const run = { exp: "EXP-007", date: "2026-10-26", sha: "abc", status: "ok", metrics: { accuracy: 1 } };
  assert.deepEqual(validateRun(run, card), ['metric "accuracy" not listed on the card']);
});

test("the registry counts failed runs and escapes pipes in titles", () => {
  const { experiments, problems } = withTree((root) => {
    const dir = join(root, "experiments", "EXP-007-x");
    mkdirSync(join(dir, "runs"), { recursive: true });
    writeFileSync(join(dir, "card.md"), CARD);
    const base = { exp: "EXP-007", sha: "abc", metrics: {} };
    writeFileSync(join(dir, "runs", "2026-10-26-1.json"), JSON.stringify({ ...base, date: "2026-10-26", status: "failed" }));
    writeFileSync(join(dir, "runs", "2026-10-27-1.json"), JSON.stringify({ ...base, date: "2026-10-27", status: "ok" }));
    mkdirSync(join(root, "experiments", "_template"));
  });
  assert.deepEqual(problems, []);
  const table = renderRegistry(experiments);
  assert.match(table, /a question \\\| with a pipe/);
  assert.match(table, /2 次（最近 2026-10-27 ok，未成功 1）/);
  assert.match(table, /合计 1：planned 0，running 1，done 0，abandoned 0。/);
});
