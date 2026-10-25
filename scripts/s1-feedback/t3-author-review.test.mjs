import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { runReviewedC1 } from './t3-author-review.mjs';
import { summarize, validateRecord } from './feedback.mjs';

const MODEL = 'gpt-6.1-sol';
const TARGET = 'SYNTHETIC_TARGET_PRIVATE';
const BODY = 'SYNTHETIC_HELD_REDACTED';
const REPLY = 'SYNTHETIC_REPLY_PRIVATE';
const answer = (extra = {}) => ({ outcome: 'accepted', content_acceptable: 'yes', severe_error: 'none', ...extra });
const result = (outcome = 'endpoint', extra = {}) => ({
  meta: { outcome, model: MODEL, approved: true, workerSettled: outcome !== 'unknown', elapsedMs: 42 },
  bodyPreview: BODY, text: ['endpoint', 'fallback'].includes(outcome) ? REPLY : null,
  ...extra,
});

// The external native driver is deliberately replaced: these tests must not
// open a browser, read a source, configure an endpoint, or dispatch a model.
function setup(options = {}) {
  const calls = [];
  const driver = {
    async generate(input) {
      calls.push('generate');
      assert.equal(input.target, TARGET);
      assert.equal(input.model, MODEL);
      assert.equal(typeof input.isLive, 'function');
      await input.onStarted({ model: MODEL, startedAt: Date.now() });
      return options.generate ? options.generate(input) : result();
    },
    async clearDraft() { calls.push('clearDraft'); return { cleared: true, workerSettled: true }; },
    async clearEndpoint() { calls.push('clearEndpoint'); return { cleared: true, keySaved: false }; },
  };
  return { calls, driver, input: { driver, target: TARGET, model: MODEL,
    deadline: Date.now() + 300_000, isLive: () => true, ...options.input } };
}

test('one endpoint generation reaches review before clearing and uses the real strict summary', async () => {
  const s = setup();
  let view, signal;
  const report = await runReviewedC1({ ...s.input, review: async (current) => {
    ({ view, signal } = current);
    assert.deepEqual(Object.keys(view).sort(), ['context', 'material', 'reply', 'target']);
    assert.equal(view.material, BODY);
    assert.equal(view.reply, REPLY);
    assert.deepEqual(s.calls, ['generate']);
    assert.equal(signal.aborted, false);
    assert.ok(current.choices.outcome.includes('accepted'));
    return answer();
  } });
  assert.deepEqual(s.calls, ['generate', 'clearDraft', 'clearEndpoint']);
  assert.equal(view.material, null);
  assert.equal(view.reply, null);
  assert.equal(signal.aborted, true);
  assert.equal(report.execution.planned, 1);
  assert.equal(report.execution.started, true);
  assert.equal(report.execution.state, 'finished');
  assert.deepEqual(report.execution.meta, { outcome: 'endpoint', model: MODEL, approved: true, workerSettled: true, elapsedMs: 42 });
  assert.equal(report.task.actual_source, 'endpoint');
  assert.equal(report.task.requested_mode, 'T3');
  assert.equal(report.task.outcome, 'accepted');
  assert.equal(report.task.edit_ratio, null);
  assert.equal(report.task.task_seconds, null);
  assert.equal(report.task.correction_opportunity, 'unassessed');
  assert.equal(validateRecord(report.task), report.task);
  assert.deepEqual(report.summary, summarize(report.records));
  assert.equal(report.summary.strata.T3.endpoint.acceptability.denominator, 1);
  assert.equal(report.summary.strata.T3.endpoint.acceptability.numerator, 1);
});

test('local context is snapshotted once, frozen for review, never passed to generation or returned', async () => {
  const reads = { context: 0, messages: 0, incomplete: 0, speaker: 0, text: 0 };
  let speaker = '发言者1', text = 'LOCAL_CONTEXT_PRIVATE';
  const message = { get speaker() { reads.speaker++; return speaker; }, get text() { reads.text++; return text; } };
  const context = { get messages() { reads.messages++; return [message, { speaker: '本人', text: null }]; },
    get incomplete() { reads.incomplete++; return true; } };
  const s = setup({ generate: (input) => {
    assert.deepEqual(Object.keys(input).sort(), ['deadline', 'isLive', 'model', 'onStarted', 'target']);
    assert.equal(input.target, TARGET);
    speaker = '已改变'; text = '已改变';
    return result();
  } });
  let view;
  const report = await runReviewedC1({ ...s.input, get localContext() { reads.context++; return context; },
    review: (current) => {
      view = current.view;
      assert.equal(view.target, TARGET);
      assert.deepEqual(view.context, { messages: [{ speaker: '发言者1', text: 'LOCAL_CONTEXT_PRIVATE' }, { speaker: '本人', text: null }], incomplete: true });
      assert.throws(() => { view.context.messages[0].text = '修改'; }, TypeError);
      assert.throws(() => { view.context.messages.push({ speaker: '未知', text: '新增' }); }, TypeError);
      assert.throws(() => { view.context.incomplete = false; }, TypeError);
      return answer();
    } });
  assert.equal(report.task.outcome, 'accepted', 'incomplete context is a warning, not an automatic disqualification');
  assert.deepEqual(reads, { context: 1, messages: 1, incomplete: 1, speaker: 1, text: 1 });
  for (const field of ['target', 'context', 'material', 'reply']) assert.equal(view[field], null);
  for (const value of [TARGET, 'LOCAL_CONTEXT_PRIVATE', '发言者1']) assert.equal(JSON.stringify(report).includes(value), false);
});

test('missing local context is distinct from supplied incomplete context and all view fields expire', async (t) => {
  let now = Date.now();
  t.mock.method(Date, 'now', () => now);
  const s = setup();
  const report = await runReviewedC1({ ...s.input, review: ({ view, deadline }) => {
    assert.equal(view.target, TARGET);
    assert.equal(view.context, null);
    now = deadline + 1;
    for (const field of ['target', 'context', 'material', 'reply']) assert.equal(view[field], null);
    return answer();
  } });
  assert.equal(report.review.reason, 'expired');
  assert.equal(report.task.outcome, 'no_feedback');
});

test('invalid or oversize local context is rejected before dispatch with a fixed error', async () => {
  const withinLimit = setup();
  const accepted = await runReviewedC1({ ...withinLimit.input,
    localContext: { messages: [{ speaker: '本人', text: '🙂'.repeat(3974) }], incomplete: false } });
  assert.equal(accepted.execution.state, 'finished', '24 target + 2 speaker + 3974 code points is allowed');
  const valid = { messages: [{ speaker: '本人', text: '合成' }], incomplete: false };
  for (const localContext of [null, [], { ...valid, extra: 'PRIVATE' }, { messages: valid.messages },
    { ...valid, incomplete: 'yes' }, { ...valid, messages: Array(10).fill({ speaker: '本人', text: null }) },
    { ...valid, messages: Array(1) },
    { ...valid, messages: [{ speaker: '', text: '正文' }] }, { ...valid, messages: [{ speaker: '本人', text: undefined }] },
    { ...valid, messages: [{ speaker: '本人', text: '正文', source: 'PRIVATE' }] },
    { ...valid, messages: [{ speaker: '本人', text: '🙂'.repeat(4000) }] }]) {
    const s = setup();
    await assert.rejects(runReviewedC1({ ...s.input, localContext }), { message: 'INVALID_REVIEW_INPUT' });
    assert.deepEqual(s.calls, []);
  }
});

test('context insufficient is a review-only unassessed exit for endpoint and template', async () => {
  for (const outcome of ['endpoint', 'fallback']) {
    const s = setup({ generate: () => result(outcome) });
    const report = await runReviewedC1({ ...s.input, localContext: { messages: [{ speaker: '发言者1', text: null }], incomplete: true },
      review: ({ choices, actualSource }) => {
        assert.ok(choices.outcome.includes('context_insufficient'));
        return { outcome: 'context_insufficient', content_acceptable: actualSource === 'endpoint' ? 'unassessed' : 'not_applicable', severe_error: 'unassessed' };
      } });
    assert.equal(report.review.reason, 'context_insufficient');
    assert.equal(report.task.outcome, 'no_feedback');
    assert.equal(report.task.actual_source, outcome === 'endpoint' ? 'endpoint' : 'template');
    assert.equal(report.task.severe_error, 'unassessed');
    assert.equal(report.summary.total.generated, 1);
    assert.equal(report.summary.total.with_feedback, 0);
    assert.equal(report.summary.strata.T3.endpoint.acceptability.denominator, 0);
    assert.deepEqual(s.calls, ['generate', 'clearDraft', 'clearEndpoint']);
  }
  for (const value of [answer({ outcome: 'context_insufficient' }),
    answer({ outcome: 'context_insufficient', content_acceptable: 'unassessed' })]) {
    const { input } = setup();
    const report = await runReviewedC1({ ...input, review: () => value });
    assert.equal(report.review.reason, 'invalid_feedback');
    assert.equal(report.task.outcome, 'no_feedback');
  }
});

test('target speaker is a local anonymous label with the same shared size budget', async () => {
  const s = setup({ generate: (input) => {
    assert.equal(Object.hasOwn(input, 'targetSpeaker'), false);
    assert.equal(Object.hasOwn(input, 'localContext'), false);
    return result();
  } });
  const report = await runReviewedC1({ ...s.input,
    localContext: { messages: [], incomplete: false, targetSpeaker: '发言者2' },
    review: ({ view }) => {
      assert.equal(view.context.targetSpeaker, '发言者2');
      assert.throws(() => { view.context.targetSpeaker = '本人'; }, TypeError);
      return answer();
    } });
  assert.equal(report.task.outcome, 'accepted');
  assert.equal(JSON.stringify(report).includes('发言者2'), false);
  for (const targetSpeaker of ['', null, '🙂'.repeat(3977)]) {
    const invalid = setup();
    await assert.rejects(runReviewedC1({ ...invalid.input,
      localContext: { messages: [], incomplete: false, targetSpeaker } }), { message: 'INVALID_REVIEW_INPUT' });
    assert.deepEqual(invalid.calls, []);
  }
});

test('missing reviewer keeps generated endpoint feedback and severe assessment missing', async () => {
  const { input } = setup();
  const report = await runReviewedC1(input);
  assert.equal(report.task.outcome, 'no_feedback');
  assert.equal(report.task.content_acceptable, 'unassessed');
  assert.equal(report.task.severe_error, 'unassessed');
  assert.equal(report.summary.total.generated, 1);
  assert.equal(report.summary.total.with_feedback, 0);
  assert.equal(report.summary.strata.T3.endpoint.acceptability.denominator, 0);
});

test('template fallback stays template with honest unknown reason and not applicable content', async () => {
  const { input } = setup({ generate: () => result('fallback') });
  const report = await runReviewedC1({ ...input, review: () => answer({ content_acceptable: 'not_applicable' }) });
  assert.equal(report.task.actual_source, 'template');
  assert.equal(report.task.fallback_reason, '其他');
  assert.equal(report.task.content_acceptable, 'not_applicable');
  assert.equal(report.summary.strata.T3.endpoint.started, 0);
  assert.equal(report.summary.strata.T3.template.content_not_applicable, 1);
});

test('review exposes read-only actual source and only source-compatible content choices', async () => {
  for (const [outcome, actualSource, choices] of [
    ['endpoint', 'endpoint', ['yes', 'no', 'unassessed']],
    ['fallback', 'template', ['not_applicable']],
  ]) {
    const { input } = setup({ generate: () => result(outcome) });
    const report = await runReviewedC1({ ...input, review: (current) => {
      assert.equal(current.actualSource, actualSource);
      assert.equal(current.deadline, input.deadline);
      assert.deepEqual(current.choices.content_acceptable, choices);
      assert.throws(() => { current.actualSource = 'forged'; }, TypeError);
      assert.throws(() => { current.deadline += 60_000; }, TypeError);
      assert.throws(() => { current.choices.content_acceptable.push('forged'); }, TypeError);
      return answer({ content_acceptable: actualSource === 'template' ? 'not_applicable' : 'yes' });
    } });
    assert.equal(report.task.actual_source, actualSource);
    assert.equal(report.task.outcome, 'accepted');
  }
});

test('a forged source or arbitrary text in feedback cannot override observed provenance', async () => {
  for (const extra of [{ actual_source: 'endpoint' }, { note: TARGET }, { edit_ratio: 0 }, { task_seconds: 4 }]) {
    const { input } = setup({ generate: () => result('fallback') });
    const report = await runReviewedC1({ ...input,
      review: () => answer({ content_acceptable: 'not_applicable', ...extra }) });
    assert.equal(report.task.actual_source, 'template');
    assert.equal(report.task.outcome, 'no_feedback');
    assert.equal(report.review.reason, 'invalid_feedback');
    assert.equal(JSON.stringify(report).includes(TARGET), false);
  }
});

test('only fixed choices with source-compatible content assessment are accepted', async () => {
  for (const value of [answer({ outcome: 'five_stars' }), answer({ content_acceptable: 'not_applicable' }),
    answer({ severe_error: 'maybe' }), answer({ outcome: 'no_feedback' })]) {
    const { input } = setup();
    const report = await runReviewedC1({ ...input, review: () => value });
    assert.equal(report.task.outcome, 'no_feedback');
    assert.equal(report.task.content_acceptable, 'unassessed');
    assert.equal(report.task.severe_error, 'unassessed');
    assert.equal(report.review.reason, 'invalid_feedback');
  }
});

test('unstable feedback accessors cannot change validated choices into arbitrary output', async () => {
  const { input } = setup();
  let reads = 0;
  const report = await runReviewedC1({ ...input, review: () => ({
    get outcome() { return ++reads === 1 ? 'accepted' : REPLY; },
    content_acceptable: 'yes', severe_error: 'none',
  }) });
  assert.equal(report.task.outcome, 'accepted');
  assert.equal(reads, 1);
  assert.equal(JSON.stringify(report).includes(REPLY), false);
});

test('a feedback getter crossing original deadline cannot submit its validated answer', async (t) => {
  let now = Date.now(), view, signal;
  t.mock.method(Date, 'now', () => now);
  const s = setup();
  const report = await runReviewedC1({ ...s.input, review: (current) => {
    ({ view, signal } = current);
    return {
      get outcome() { now = current.deadline + 1; return 'accepted'; },
      content_acceptable: 'yes', severe_error: 'none',
    };
  } });
  assert.equal(report.review.reason, 'expired');
  assert.equal(report.task.outcome, 'no_feedback');
  assert.equal(report.task.content_acceptable, 'unassessed');
  assert.equal(report.task.severe_error, 'unassessed');
  assert.equal(report.summary.total.with_feedback, 0);
  assert.equal(view.material, null);
  assert.equal(view.reply, null);
  assert.equal(signal.aborted, true);
  assert.deepEqual(s.calls, ['generate', 'clearDraft', 'clearEndpoint']);
});

test('a feedback getter revoking the source cannot submit its validated answer', async () => {
  let live = true;
  const s = setup({ input: { isLive: () => live } });
  const report = await runReviewedC1({ ...s.input, review: () => ({
    get outcome() { live = false; return 'accepted'; },
    content_acceptable: 'yes', severe_error: 'none',
  }) });
  assert.equal(report.review.reason, 'source_invalid');
  assert.equal(report.task.outcome, 'no_feedback');
  assert.equal(report.task.content_acceptable, 'unassessed');
  assert.equal(report.summary.total.with_feedback, 0);
  assert.deepEqual(s.calls, ['generate', 'clearDraft', 'clearEndpoint']);
});

test('known settled refusal creates a none/not_generated task without asking for review', async () => {
  const s = setup({ generate: () => result('refused') });
  const report = await runReviewedC1({ ...s.input, review: () => assert.fail('refusal reviewed') });
  assert.equal(report.task.actual_source, 'none');
  assert.equal(report.task.outcome, 'not_generated');
  assert.equal(report.summary.total.started, 1);
  assert.equal(report.summary.total.generated, 0);
  assert.deepEqual(s.calls, ['generate', 'clearDraft', 'clearEndpoint']);
});

test('fixed driver diagnostic codes survive without changing generation source or denominators', async () => {
  for (const [outcome, code, state, source, generated] of [
    ['refused', 'C1_REFUSED', 'finished', 'none', 0],
    ['refused', 'PLAN_HASH_MISMATCH', 'finished', 'none', 0],
    ['endpoint', 'C1_ENDPOINT_RESULT', 'finished', 'endpoint', 1],
    ['fallback', 'C1_FALLBACK_RESULT', 'finished', 'template', 1],
    ['unknown', 'C1_WAIT_TIMEOUT', 'unknown', null, 0],
    ['refused', 'C1_INTENT_MATERIAL_MISMATCH', 'finished', 'none', 0],
  ]) {
    const s = setup({ generate: () => { const observed = result(outcome); observed.meta.code = code; return observed; } });
    const report = await runReviewedC1(s.input);
    assert.equal(report.execution.meta.code, code);
    assert.equal(report.execution.meta.approved, true);
    assert.equal(report.execution.state, state);
    assert.equal(report.task?.actual_source ?? null, source);
    assert.equal(report.summary.total.generated, generated);
    assert.equal(report.summary.total.with_feedback, 0);
    assert.deepEqual(s.calls, ['generate', 'clearDraft', 'clearEndpoint']);
  }
});

test('unsafe driver diagnostic values are omitted without coercion or loss of confirmed refusal', async () => {
  let coerced = 0;
  for (const code of [undefined, 'C1_NOT_IN_DRIVER', BODY, `C1_${TARGET}`, 12,
    { toString() { coerced++; return BODY; } }]) {
    const s = setup({ generate: () => { const observed = result('refused'); observed.meta.code = code; return observed; } });
    const report = await runReviewedC1(s.input);
    assert.equal(Object.hasOwn(report.execution.meta, 'code'), false);
    assert.equal(report.execution.state, 'finished');
    assert.equal(report.execution.meta.outcome, 'refused');
    assert.equal(report.execution.meta.approved, true);
    assert.equal(report.execution.meta.workerSettled, true);
    assert.equal(report.task.actual_source, 'none');
    assert.equal(report.task.outcome, 'not_generated');
    for (const secret of [TARGET, BODY, 'C1_NOT_IN_DRIVER']) assert.equal(JSON.stringify(report).includes(secret), false);
  }
  assert.equal(coerced, 0);
});

test('driver diagnostic getter is read once and a thrown getter cannot unconfirm the result', async () => {
  for (const throws of [false, true]) {
    let reads = 0;
    const s = setup({ generate: () => {
      const observed = result('refused');
      Object.defineProperty(observed.meta, 'code', { get() {
        reads++;
        if (throws) throw Error(BODY);
        return reads === 1 ? 'C1_REFUSED' : BODY;
      } });
      return observed;
    } });
    const report = await runReviewedC1(s.input);
    assert.equal(reads, 1);
    assert.equal(report.execution.state, 'finished');
    assert.equal(report.execution.meta.outcome, 'refused');
    assert.equal(report.execution.meta.approved, true);
    assert.equal(report.execution.meta.workerSettled, true);
    assert.equal(report.task.outcome, 'not_generated');
    if (throws) assert.equal(Object.hasOwn(report.execution.meta, 'code'), false);
    else assert.equal(report.execution.meta.code, 'C1_REFUSED');
    assert.equal(JSON.stringify(report).includes(BODY), false);
    assert.deepEqual(s.calls, ['generate', 'clearDraft', 'clearEndpoint']);
  }
});

test('HTTP diagnostic adapter preserves valid refusal status without changing source or feedback', async () => {
  for (const httpStatus of [401, 429, 500, 100, 199, 300, 599]) {
    const s = setup({ generate: () => { const observed = result('refused'); observed.meta.httpStatus = httpStatus; return observed; } });
    const report = await runReviewedC1({ ...s.input, review: () => assert.fail('refusal reviewed') });
    assert.equal(report.execution.meta.httpStatus, httpStatus);
    assert.equal(report.execution.state, 'finished');
    assert.equal(report.execution.meta.approved, true);
    assert.equal(report.execution.meta.workerSettled, true);
    assert.equal(report.task.actual_source, 'none');
    assert.equal(report.task.outcome, 'not_generated');
    assert.equal(report.summary.total.generated, 0);
    assert.equal(report.summary.total.with_feedback, 0);
    assert.deepEqual(s.calls, ['generate', 'clearDraft', 'clearEndpoint']);
  }
});

test('HTTP diagnostic adapter omits invalid statuses and does not read them for other outcomes', async () => {
  let coerced = 0;
  for (const httpStatus of [undefined, null, 99, 600, 999, 200, 299, -1, 401.5, NaN, Infinity, '401', BODY,
    { valueOf() { coerced++; return 401; }, toString() { coerced++; return BODY; } }]) {
    const { input } = setup({ generate: () => { const observed = result('refused'); observed.meta.httpStatus = httpStatus; return observed; } });
    const report = await runReviewedC1(input);
    assert.equal(report.execution.state, 'finished');
    assert.equal(report.execution.meta.outcome, 'refused');
    assert.equal(Object.hasOwn(report.execution.meta, 'httpStatus'), false);
    assert.equal(JSON.stringify(report).includes(BODY), false);
  }
  assert.equal(coerced, 0);
  for (const outcome of ['endpoint', 'fallback', 'unknown']) {
    const { input } = setup({ generate: () => {
      const observed = result(outcome);
      Object.defineProperty(observed.meta, 'httpStatus', { get() { assert.fail('non-refusal status read'); } });
      return observed;
    } });
    const report = await runReviewedC1(input);
    assert.equal(report.execution.meta.outcome, outcome);
    assert.equal(Object.hasOwn(report.execution.meta, 'httpStatus'), false);
  }
});

test('HTTP diagnostic adapter snapshots a getter once and ignores getter exceptions', async () => {
  for (const throws of [false, true]) {
    let reads = 0;
    const s = setup({ generate: () => {
      const observed = result('refused');
      Object.defineProperty(observed.meta, 'httpStatus', { get() {
        reads++; if (throws) throw Error(BODY); return reads === 1 ? 401 : BODY;
      } });
      return observed;
    } });
    const report = await runReviewedC1(s.input);
    assert.equal(reads, 1);
    assert.equal(report.execution.state, 'finished');
    assert.equal(report.execution.meta.outcome, 'refused');
    assert.equal(report.execution.meta.approved, true);
    assert.equal(report.execution.meta.workerSettled, true);
    if (throws) assert.equal(Object.hasOwn(report.execution.meta, 'httpStatus'), false);
    else assert.equal(report.execution.meta.httpStatus, 401);
    assert.equal(JSON.stringify(report).includes(BODY), false);
    assert.deepEqual(s.calls, ['generate', 'clearDraft', 'clearEndpoint']);
  }
});

test('unknown native work is not reviewed, retried or falsely projected as ungenerated', async () => {
  const s = setup({ generate: () => result('unknown') });
  const report = await runReviewedC1({ ...s.input, review: () => assert.fail('unknown reviewed') });
  assert.equal(report.execution.state, 'unknown');
  assert.equal(report.execution.meta.outcome, 'unknown');
  assert.equal(report.execution.meta.workerSettled, false);
  assert.equal(report.task, null);
  assert.equal(report.summary.total.started, 0);
  assert.equal(report.execution.planned, 1);
  assert.equal(report.execution.started, true);
  assert.deepEqual(s.calls, ['generate', 'clearDraft', 'clearEndpoint']);
});

test('a result without onStarted preserves attempted but unknown start instead of a finished task', async () => {
  const s = setup();
  let attempts = 0;
  s.driver.generate = async () => { attempts++; return result(); };
  const report = await runReviewedC1({ ...s.input, review: () => assert.fail('unconfirmed start reviewed') });
  assert.equal(attempts, 1);
  assert.equal(report.execution.attempted, true);
  assert.equal(report.execution.started, null);
  assert.equal(report.execution.state, 'unknown');
  assert.equal(report.execution.reason, 'start_unconfirmed');
  assert.equal(report.execution.meta.outcome, 'endpoint');
  assert.equal(report.task, null);
  assert.equal(report.summary.total.started, 0);
});

test('driver failure is conservatively unknown with fixed error and no raw payload', async () => {
  const s = setup({ generate: () => { throw new Error(`${TARGET}/${BODY}/${REPLY}/KEY_PRIVATE`); } });
  const report = await runReviewedC1(s.input);
  assert.equal(report.execution.state, 'unknown');
  assert.equal(report.execution.reason, 'driver_unconfirmed');
  assert.equal(report.task, null);
  for (const secret of [TARGET, BODY, REPLY, 'KEY_PRIVATE']) assert.equal(JSON.stringify(report).includes(secret), false);
});

test('expired source or insufficient original dispatch time stays not_started', async () => {
  for (const overrides of [{ isLive: () => false }, { deadline: Date.now() + 149_999 }, { deadline: Date.now() - 1 }]) {
    const s = setup({ input: overrides });
    const report = await runReviewedC1(s.input);
    assert.equal(report.execution.state, 'not_started');
    assert.equal(report.execution.started, false);
    assert.equal(report.execution.meta, null);
    assert.equal(report.task, null);
    assert.deepEqual(s.calls, ['clearDraft', 'clearEndpoint']);
  }
});

test('the original 20 minute cap and model allowlist reject fixed-code input without dispatch', async () => {
  for (const overrides of [{ deadline: Date.now() + 1_201_000 }, { model: 'unapproved-model' }, { key: 'KEY_PRIVATE' }]) {
    const s = setup();
    await assert.rejects(runReviewedC1({ ...s.input, ...overrides }), { message: 'INVALID_REVIEW_INPUT' });
    assert.deepEqual(s.calls, []);
  }
});

test('invalid or unsettled metadata preserves uncertainty instead of endpoint success', async () => {
  for (const generated of [result('endpoint', { meta: { outcome: 'endpoint', model: MODEL, approved: true, workerSettled: false, elapsedMs: 42 } }),
    result('endpoint', { meta: { outcome: 'endpoint', model: 'KEY_PRIVATE', approved: true, workerSettled: true, elapsedMs: 42 } }),
    result('endpoint', { text: '' })]) {
    const { input } = setup({ generate: () => generated });
    const report = await runReviewedC1({ ...input, review: () => assert.fail('uncertain result reviewed') });
    assert.equal(report.execution.state, 'unknown');
    assert.equal(report.task, null);
    assert.equal(JSON.stringify(report).includes('KEY_PRIVATE'), false);
  }
});

test('source invalidation inside review rejects an otherwise completed answer and clears the view', async () => {
  let live = true, view, signal;
  const { input } = setup({ input: { isLive: () => live } });
  const report = await runReviewedC1({ ...input, review: (current) => {
    ({ view, signal } = current);
    live = false;
    return answer();
  } });
  assert.equal(report.task.outcome, 'no_feedback');
  assert.equal(report.review.reason, 'source_invalid');
  assert.equal(view.material, null);
  assert.equal(view.reply, null);
  assert.equal(signal.aborted, true);
});

test('crossing original deadline in review cannot renew the view or submit a rating', async (t) => {
  let now = Date.now(), view;
  t.mock.method(Date, 'now', () => now);
  const s = setup();
  const report = await runReviewedC1({ ...s.input, review: (current) => {
    view = current.view;
    now = s.input.deadline;
    assert.equal(view.material, null);
    return answer();
  } });
  assert.equal(report.review.reason, 'expired');
  assert.equal(report.task.outcome, 'no_feedback');
  assert.equal(view.reply, null);
});

test('an uncooperative pending reviewer cannot delay expiry cleanup or submit late', async (t) => {
  let now = Date.now(), complete, view, signal;
  t.mock.method(Date, 'now', () => now);
  const s = setup({ generate: (input) => { now = input.deadline - 20; return result(); } });
  const report = await runReviewedC1({ ...s.input, review: (current) => {
    ({ view, signal } = current);
    return new Promise((resolve) => { complete = resolve; });
  } });
  assert.equal(report.task.outcome, 'no_feedback');
  assert.equal(report.review.reason, 'expired');
  assert.equal(view.material, null);
  assert.equal(signal.aborted, true);
  assert.deepEqual(s.calls, ['generate', 'clearDraft', 'clearEndpoint']);
  complete(answer());
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(report.task.outcome, 'no_feedback');
  assert.equal(report.summary.total.with_feedback, 0);
});

test('pending reviewer is aborted on source revocation without waiting for its completion', async () => {
  let live = true, view;
  const s = setup({ input: { isLive: () => live } });
  const report = await runReviewedC1({ ...s.input, review: (current) => {
    view = current.view;
    live = false;
    return new Promise(() => {});
  } });
  assert.equal(report.review.reason, 'source_invalid');
  assert.equal(view.material, null);
  assert.deepEqual(s.calls, ['generate', 'clearDraft', 'clearEndpoint']);
});

test('reviewer throwing only records fixed failure and leaves real generation unchanged', async () => {
  const s = setup();
  const report = await runReviewedC1({ ...s.input, review: () => { throw Error(`${BODY}/${REPLY}`); } });
  assert.equal(report.execution.meta.outcome, 'endpoint');
  assert.equal(report.review.reason, 'reviewer_failed');
  assert.equal(report.task.outcome, 'no_feedback');
  assert.equal(JSON.stringify(report).includes(REPLY), false);
  assert.deepEqual(s.calls, ['generate', 'clearDraft', 'clearEndpoint']);
});

test('skip and no_feedback remain unassessed rather than silently accepted', async () => {
  for (const selected of [null, undefined, { outcome: 'no_feedback', content_acceptable: 'unassessed', severe_error: 'unassessed' }]) {
    const { input } = setup();
    const report = await runReviewedC1({ ...input, review: () => selected });
    assert.equal(report.task.outcome, 'no_feedback');
    assert.equal(report.task.content_acceptable, 'unassessed');
    assert.equal(report.task.severe_error, 'unassessed');
  }
});

test('cleanup failures are separate, both clears are attempted, and errors cannot leak bodies', async () => {
  const s = setup();
  s.driver.clearDraft = async () => { s.calls.push('clearDraft'); throw Error(BODY); };
  s.driver.clearEndpoint = async () => { s.calls.push('clearEndpoint'); return { cleared: false, keySaved: true, error: REPLY }; };
  const report = await runReviewedC1({ ...s.input, review: () => answer() });
  assert.equal(report.execution.meta.outcome, 'endpoint');
  assert.equal(report.task.outcome, 'accepted');
  assert.deepEqual(report.cleanup.draft, { cleared: false, workerSettled: null });
  assert.deepEqual(report.cleanup.endpoint, { cleared: false, keySaved: true });
  assert.deepEqual(s.calls, ['generate', 'clearDraft', 'clearEndpoint']);
  for (const secret of [TARGET, BODY, REPLY]) assert.equal(JSON.stringify(report).includes(secret), false);
});

test('synthetic CLI requires opt in and runs the actual adapter and summarizer without body output', () => {
  const path = new URL('./t3-author-demo.mjs', import.meta.url);
  const denied = spawnSync(process.execPath, [path.pathname.replace(/^\/([A-Za-z]:)/, '$1')], { encoding: 'utf8' });
  assert.equal(denied.status, 1);
  assert.equal(denied.stderr.trim(), 'SYNTHETIC_OPT_IN_REQUIRED');
  const run = spawnSync(process.execPath, [path.pathname.replace(/^\/([A-Za-z]:)/, '$1'), '--synthetic', 'accepted'], { encoding: 'utf8' });
  assert.equal(run.status, 0, run.stderr);
  const output = JSON.parse(run.stdout);
  assert.equal(output.synthetic_only, true);
  assert.equal(output.human_assessment, false);
  assert.equal(output.report.execution.meta.outcome, 'endpoint');
  assert.equal(output.report.task.outcome, 'accepted');
  assert.equal(output.report.summary.strata.T3.endpoint.acceptability.numerator, 1);
  assert.deepEqual(output.report.cleanup, { draft: { cleared: true, workerSettled: true }, endpoint: { cleared: true, keySaved: false } });
  assert.equal(run.stdout.includes('SYNTHETIC_HELD'), false);
  assert.equal(run.stdout.includes('SYNTHETIC_REPLY'), false);
});
