import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { adaptReplay } from './feedback-adapter.mjs';

const BASE = 1792800000000;
const key = (case_id, condition, model = condition === 'C0' ? null : 'mock') => ({ case_id, condition, model });
function metrics() {
  return { output_chars: 10, reference_chars: 10,
    char_ratio: { value: 1, missing_reason: null }, sentence_count_delta: 0,
    tone_jaccard: { value: null, missing_reason: 'empty_union' },
    emoji_frequency_delta: { value: 0, missing_reason: null },
    normalized_edit_distance: { value: 0.1, missing_reason: null }, has_pending_marker: false };
}
function fixture(cases = ['case-01']) {
  let at = BASE;
  const common = (type) => ({ type, run_id: 'synthetic-run', at_ms: at++ });
  const events = [{ ...common('manifest'), format_version: 1, synthetic_only: true, mode: 'synthetic_mock',
    cases, models: ['mock'], slots: cases.flatMap((id) => ['C0', 'C1', 'C2'].map((condition) => key(id, condition))) }];
  return {
    events,
    start(slot) { events.push({ ...common('started'), ...slot }); },
    result(slot, overrides = {}) { events.push({ ...common('result'), ...slot, outcome: 'generated',
      actual_source: slot.condition === 'C0' ? 'template' : 'endpoint', fallback_reason: '无', reason_code: null,
      generation_elapsed_ms: 1, usage_state: slot.condition === 'C0' ? 'not_applicable' : 'unknown',
      cost_usd: { state: slot.condition === 'C0' ? 'not_applicable' : 'unknown', value: null }, auto_metrics: metrics(), ...overrides }); },
    finish() { events.push(common('finished')); },
  };
}
function group(report, condition = 'C1') {
  return report.groups.find((row) => row.condition === condition);
}
const rating = (slot, overrides = {}) => ({ run_id: 'synthetic-run', ...slot, outcome: 'accepted', content_acceptable: 'yes', severe_error: 'none', edit_ratio: 0.2, ...overrides });

test('all generated but unassessed keeps whole quality null and does not manufacture human observations', () => {
  const f = fixture();
  for (const condition of ['C0', 'C1', 'C2']) { const slot = key('case-01', condition); f.start(slot); f.result(slot); }
  f.finish();
  const report = adaptReplay(f.events);
  assert.equal(report.funnel.planned, 3);
  assert.equal(report.funnel.started, 3);
  assert.equal(report.funnel.generated, 3);
  assert.equal(group(report).quality.whole_started_usable.rate, null);
  assert.equal(group(report).quality.whole_generated_usable.rate, null);
  assert.equal(group(report).quality.unassessed_endpoint, 1);
  assert.equal(group(report).s1_feedback.strata.T3.endpoint.with_feedback, 0);
  assert.equal(group(report).s1_feedback.strata.T3.endpoint.edit_ratio.median, null);
  assert.equal(group(report).s1_feedback.strata.T3.endpoint.task_seconds.sum, null);
});

test('three generated with two rated and one unrated keep whole rates null and S1 assessed denominator two', () => {
  const f = fixture(['case-01', 'case-02', 'case-03']);
  for (const id of f.events[0].cases) { const slot = key(id, 'C1'); f.start(slot); f.result(slot); }
  f.finish();
  const report = adaptReplay(f.events, [rating(key('case-01', 'C1')), rating(key('case-02', 'C1'))]);
  const row = group(report);
  assert.equal(row.quality.known_usable, 2);
  assert.equal(row.quality.sufficiently_assessed_endpoint, 2);
  assert.equal(row.quality.unassessed_endpoint, 1);
  assert.equal(row.quality.whole_started_usable.rate, null);
  assert.equal(row.quality.whole_generated_usable.rate, null);
  assert.deepEqual(row.s1_feedback.strata.T3.endpoint.acceptability, { numerator: 2, denominator: 2, rate: 1 });
  assert.equal(report.funnel.not_started, 6);
});

test('usable requires edit at most .3, no severe error and measured edit; S1 acceptability remains its original metric', () => {
  const f = fixture(['case-01', 'case-02', 'case-03', 'case-04']);
  for (const id of f.events[0].cases) { const slot = key(id, 'C1'); f.start(slot); f.result(slot); }
  f.finish();
  const feedback = [rating(key('case-01', 'C1'), { edit_ratio: 0.3 }),
    rating(key('case-02', 'C1'), { edit_ratio: 0.31 }),
    rating(key('case-03', 'C1'), { severe_error: 'fact_error' }),
    rating(key('case-04', 'C1'), { edit_ratio: null })];
  const partial = group(adaptReplay(f.events, feedback));
  assert.equal(partial.quality.known_usable, 1);
  assert.equal(partial.quality.unassessed_endpoint, 1);
  assert.equal(partial.quality.whole_generated_usable.rate, null);
  assert.equal(partial.s1_feedback.strata.T3.endpoint.acceptability.rate, 1);
  feedback[3].edit_ratio = 0.2;
  const complete = group(adaptReplay(f.events, feedback));
  assert.deepEqual(complete.quality.whole_started_usable, { numerator: 2, denominator: 4, rate: 0.5 });
  assert.deepEqual(complete.quality.whole_generated_usable, { numerator: 2, denominator: 4, rate: 0.5 });
});

test('unknown, not-started, fallback and refusal retain all planned and started membership', () => {
  const f = fixture(['case-01', 'case-02']);
  f.start(key('case-01', 'C0')); f.result(key('case-01', 'C0'));
  f.start(key('case-01', 'C1')); f.result(key('case-01', 'C1'), { actual_source: 'template', fallback_reason: '回复为空', reason_code: 'REPLY_EMPTY' });
  f.start(key('case-01', 'C2')); f.result(key('case-01', 'C2'), { outcome: 'unknown', actual_source: null, fallback_reason: '其他', auto_metrics: null, generation_elapsed_ms: null });
  f.start(key('case-02', 'C1')); f.result(key('case-02', 'C1'), { outcome: 'not_generated', actual_source: 'none', fallback_reason: '审批不匹配', reason_code: 'GENERATION_REFUSED', auto_metrics: null });
  f.start(key('case-02', 'C2'));
  f.finish();
  const report = adaptReplay(f.events);
  assert.equal(report.stream_finished, true);
  for (const [field, value] of Object.entries({ planned: 6, started: 5, known_terminal: 3, unknown: 2, not_started: 1,
    generated: 2, endpoint_generated: 0, degraded_template_generated: 1, mapped_started: 3, unmapped_started: 2 })) assert.equal(report.funnel[field], value, field);
  assert.equal(group(report, 'C2').s1_feedback.total.started, 0);
  assert.equal(group(report, 'C2').quality.whole_started_usable.rate, null);
  assert.equal(group(report).cost.unknown_count, 2);
  assert.equal(group(report).cost.total_usd, null);
  assert.equal(report.pair_coverage.both_terminal_known, 0);
});

test('planned missing C2 execution and unfinished stream are reported, missing manifest membership is rejected', () => {
  const f = fixture(); f.start(key('case-01', 'C1')); f.result(key('case-01', 'C1'));
  const report = adaptReplay(f.events);
  assert.equal(report.stream_finished, false);
  assert.equal(report.funnel.not_started, 2);
  assert.deepEqual(report.pair_coverage.missing_conditions, [{ case_id: 'case-01', model: 'mock', conditions: ['C2'] }]);
  const bad = structuredClone(f.events); bad[0].slots.pop();
  assert.throws(() => adaptReplay(bad), /INVALID_REPLAY/);
});

test('C0 template acceptance stays S1-only and endpoint fallback cannot count as content usable', () => {
  const f = fixture();
  f.start(key('case-01', 'C0')); f.result(key('case-01', 'C0'));
  f.start(key('case-01', 'C1')); f.result(key('case-01', 'C1'), { actual_source: 'template', fallback_reason: '回复为空', reason_code: 'REPLY_EMPTY' });
  f.finish();
  const report = adaptReplay(f.events, [rating(key('case-01', 'C0'), { content_acceptable: 'not_applicable' }),
    rating(key('case-01', 'C1'), { content_acceptable: 'not_applicable' })]);
  assert.equal(group(report, 'C0').quality.known_usable, null);
  assert.equal(group(report, 'C0').quality.whole_started_usable.rate, null);
  assert.equal(group(report, 'C0').s1_feedback.strata.T1.template.acceptability.rate, 1);
  assert.equal(group(report).quality.known_usable, 0);
  assert.equal(group(report).quality.whole_generated_usable.rate, 0);
  assert.equal(group(report).s1_feedback.strata.T3.template.acceptability.rate, null);
});

test('unrated fallback keeps whole quality null; explicit feedback covers it without making template content correct', () => {
  const f = fixture(); const slot = key('case-01', 'C1'); f.start(slot);
  f.result(slot, { actual_source: 'template', fallback_reason: '回复为空', reason_code: 'REPLY_EMPTY' }); f.finish();
  const unrated = group(adaptReplay(f.events));
  assert.equal(unrated.quality.whole_started_usable.rate, null);
  assert.equal(unrated.quality.whole_generated_usable.rate, null);
  assert.equal(unrated.quality.known_usable, 0);
  assert.equal(unrated.quality.unassessed_generated, 1);
  const rated = group(adaptReplay(f.events, [{ run_id: 'synthetic-run', ...slot, outcome: 'light_edit' }]));
  assert.equal(rated.quality.unassessed_generated, 0);
  assert.equal(rated.quality.whole_generated_usable.rate, 0);
  assert.equal(rated.s1_feedback.strata.T3.template.content_not_applicable, 1);
});

test('time and reference proxy observations never become human task time, edit ratio or a score', () => {
  const f = fixture(); const slot = key('case-01', 'C1'); f.start(slot); f.result(slot); f.finish();
  const row = group(adaptReplay(f.events));
  assert.equal(row.generation_time.observed_sum_ms, 1);
  assert.equal(row.s1_feedback.total.task_seconds.sum, null);
  assert.equal(row.s1_feedback.strata.T3.endpoint.edit_ratio.median, null);
  assert.equal(row.reference_metrics[0].reference_normalized_edit_distance.value, 0.1);
  assert.equal(row.s1_feedback.strata.T3.endpoint.severe_error_unassessed, 1);
  assert.equal(row.quality.field_coverage.edit_ratio_measured, 0);
});

test('known costs are only a subtotal while any started cost is unknown; missing time is not zero', () => {
  const f = fixture(['case-01', 'case-02']);
  f.start(key('case-01', 'C1')); f.result(key('case-01', 'C1'), { cost_usd: { state: 'known', value: 0.25 } });
  f.start(key('case-02', 'C1'));
  const row = group(adaptReplay(f.events));
  assert.equal(row.cost.known_usd_sum, 0.25);
  assert.equal(row.cost.known_count, 1);
  assert.equal(row.cost.unknown_count, 1);
  assert.equal(row.cost.total_usd, null);
  assert.equal(row.generation_time.missing_count, 1);
  assert.equal(row.generation_time.whole_sum_ms, null);
});

test('only generated known slots accept a strict whitelist of synthetic manual observations', () => {
  const f = fixture(); const slot = key('case-01', 'C1'); f.start(slot); f.result(slot); f.finish();
  for (const extra of [{ actual_source: 'template' }, { auto_metrics: metrics() }, { reference_normalized_edit_distance: 0.1 }, { note: 'PRIVATE_MARKER' }, { scope_used: true }]) {
    assert.throws(() => adaptReplay(f.events, [{ run_id: 'synthetic-run', ...slot, ...extra }]), /INVALID_FEEDBACK/);
  }
  assert.throws(() => adaptReplay(f.events, [rating(key('case-01', 'C2'))]), /INVALID_FEEDBACK/);
  assert.throws(() => adaptReplay(f.events, [rating(slot), rating(slot)]), /INVALID_FEEDBACK/);
  const partial = group(adaptReplay(f.events, [{ run_id: 'synthetic-run', ...slot, content_acceptable: 'yes', edit_ratio: null, severe_error: 'none' }]));
  assert.equal(partial.quality.sufficiently_assessed_endpoint, 0);
  assert.equal(partial.quality.whole_started_usable.rate, null);
});

test('synthetic ratings cannot be reused for the same slot in another run', () => {
  const f = fixture(); const slot = key('case-01', 'C1'); f.start(slot); f.result(slot); f.finish();
  const runA = f.events.map(event => ({ ...event, run_id: 'run-A' }));
  const runB = f.events.map(event => ({ ...event, run_id: 'run-B' }));
  const feedback = [rating(slot, { run_id: 'run-A' })];
  assert.equal(group(adaptReplay(runA, feedback)).quality.known_usable, 1);
  assert.throws(() => adaptReplay(runB, feedback), /INVALID_FEEDBACK/);
  const missingRun = { ...feedback[0] }; delete missingRun.run_id;
  assert.throws(() => adaptReplay(runA, [missingRun]), /INVALID_FEEDBACK/);
});

test('duplicate starts/results, unstarted terminals, outside slots and events after finished are rejected', () => {
  const f = fixture(); const slot = key('case-01', 'C1'); f.start(slot); f.result(slot); f.finish();
  const variants = [
    [f.events[0], f.events[1], f.events[1]],
    [f.events[0], f.events[1], f.events[2], f.events[2]],
    [f.events[0], f.events[2]],
    [f.events[0], { ...f.events[1], case_id: 'outside' }],
    [...f.events, { ...f.events[1], at_ms: BASE + 10 }],
    [f.events[0], { ...f.events[1], run_id: 'different' }],
  ];
  for (const events of variants) assert.throws(() => adaptReplay(events), /INVALID_REPLAY/);
  for (const change of [{ cases: ['case-01', 'case-01'] }, { slots: [...f.events[0].slots, f.events[0].slots[0]] }]) {
    assert.throws(() => adaptReplay([{ ...f.events[0], ...change }]), /INVALID_REPLAY/);
  }
});

test('invalid event times, costs, states and automatic metric keys are rejected without coercion', () => {
  const f = fixture(); const slot = key('case-01', 'C1'); f.start(slot); f.result(slot); f.finish();
  for (const change of [{ at_ms: BASE - 1 }, { generation_elapsed_ms: -1 }, { generation_elapsed_ms: 100 },
    { cost_usd: { state: 'unknown', value: 0 } }, { cost_usd: { state: 'known', value: null } },
    { actual_source: null }, { reason_code: 'PRIVATE_MARKER' }, { body: 'PRIVATE_MARKER' },
    { auto_metrics: { ...metrics(), edit_ratio: 0.1 } }]) {
    const events = structuredClone(f.events); Object.assign(events[2], change);
    assert.throws(() => adaptReplay(events), /INVALID_REPLAY/);
  }
});

test('stdin-only CLI reports fixed errors without reflecting invalid metadata or accepting path arguments', () => {
  const file = fileURLToPath(new URL('./feedback-adapter.mjs', import.meta.url));
  const bad = spawnSync(process.execPath, [file], { input: '{"PRIVATE_MARKER":"body"}\n', encoding: 'utf8' });
  assert.equal(bad.status, 1); assert.equal(bad.stdout, ''); assert.equal(bad.stderr, 'INVALID_INPUT\n');
  const args = spawnSync(process.execPath, [file, 'PRIVATE_MARKER'], { input: '', encoding: 'utf8' });
  assert.equal(args.status, 1); assert.equal(args.stdout, ''); assert.equal(args.stderr, 'INVALID_INPUT\n');
  const f = fixture(); f.finish();
  const good = spawnSync(process.execPath, [file], { input: f.events.map(JSON.stringify).join('\n'), encoding: 'utf8' });
  assert.equal(good.status, 0); assert.equal(good.stderr, '');
  assert.equal(JSON.parse(good.stdout).funnel.not_started, 3);
});
