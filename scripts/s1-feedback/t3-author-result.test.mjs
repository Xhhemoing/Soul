import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';

const module = await import('./t3-author-result.mjs').catch(() => ({}));
function project(report) {
  assert.equal(typeof module.projectT3AuthorResult, 'function', 'safe terminal projection is required');
  return module.projectT3AuthorResult(report);
}
function report() {
  return { execution: { state: 'finished', started: true, meta: { outcome: 'endpoint', workerSettled: true } },
    review: { reason: 'submitted' }, task: { actual_source: 'endpoint', outcome: 'light_edit',
      content_acceptable: 'unassessed', severe_error: 'unassessed' },
    cleanup: { draft: { cleared: true, workerSettled: true }, endpoint: { cleared: true, keySaved: false } } };
}

test('only an explicit assessment with physical settlement and both cleanups is evaluated and cleared', () => {
  const result = project(report());
  assert.equal(result.execution, 'endpoint');
  assert.equal(result.result_state, 'evaluated_and_cleared');
  assert.equal(result.stop_reason, 'evaluated_and_cleared');
  assert.equal(result.ready_for_next, true);
  assert.equal(result.outcome, 'light_edit');
  assert.equal(result.content_acceptable, 'unassessed');
  assert.equal(result.severe_error, 'unassessed');
  for (const change of [
    (r) => { r.cleanup.draft.cleared = false; }, (r) => { r.cleanup.draft.workerSettled = null; },
    (r) => { r.cleanup.endpoint.cleared = false; }, (r) => { r.cleanup.endpoint.keySaved = null; },
  ]) {
    const changed = report(); change(changed);
    const result = project(changed);
    assert.equal(result.result_state, 'evaluated');
    assert.equal(result.stop_reason, 'cleanup_unconfirmed');
    assert.equal(result.ready_for_next, false);
  }
});

test('refused, unknown and not started cannot appear as reviewed even with a stale assessment', () => {
  for (const [state, outcome, want] of [['finished', 'refused', 'refused'], ['unknown', 'endpoint', 'unknown'], ['not_started', 'endpoint', 'not_started']]) {
    const changed = report(); changed.execution.state = state; changed.execution.meta.outcome = outcome;
    const result = project(changed);
    assert.equal(result.execution, want); assert.equal(result.result_state, want);
    assert.equal(result.outcome, 'unassessed'); assert.equal(result.ready_for_next, false);
  }
  const changed = report(); changed.execution.meta.workerSettled = false;
  assert.equal(project(changed).execution, 'unknown');
  for (const invalid of ['UNSAFE_SYNTHETIC_TEXT', '__proto__', 'constructor', {}, null]) {
    const changed = report(); changed.execution.meta.outcome = invalid;
    assert.equal(project(changed).execution, 'unknown');
  }
});

test('skipped and context-insufficient material stay outside the assessed denominator', () => {
  for (const [reason, state] of [['skipped', 'unrated'], ['no_feedback', 'unrated'], ['context_insufficient', 'context_insufficient']]) {
    const changed = report(); changed.review.reason = reason; changed.task.outcome = 'no_feedback';
    const result = project(changed);
    assert.equal(result.result_state, state); assert.equal(result.ready_for_next, false);
    assert.equal(result.outcome, 'unassessed');
  }
});

test('template stays a template and cannot receive endpoint content credit', () => {
  const changed = report(); changed.execution.meta.outcome = 'fallback';
  changed.task.actual_source = 'template'; changed.task.content_acceptable = 'not_applicable';
  assert.equal(project(changed).execution, 'template');
  assert.equal(project(changed).actual_source, 'template');
  assert.equal(project(changed).content_acceptable, 'not_applicable');
  assert.equal(project(changed).result_state, 'evaluated_and_cleared');
  changed.task.content_acceptable = 'yes';
  assert.equal(project(changed).ready_for_next, false);
});

test('projection drops body, identity, URL, key, model and every unknown string', () => {
  const changed = report(), secret = 'UNSAFE_SYNTHETIC_TEXT';
  changed.target = secret; changed.reply = secret; changed.material = secret;
  changed.model = secret; changed.url = secret; changed.key = secret;
  changed.execution.reason = secret; changed.execution.meta.code = secret;
  changed.execution.meta.model = secret; changed.review.reason = secret;
  changed.task.outcome = secret; changed.task.content_acceptable = secret; changed.task.severe_error = secret;
  changed.cleanup.endpoint.keySaved = secret;
  const result = project(changed);
  assert.equal(JSON.stringify(result).includes(secret), false);
  assert.equal(result.ready_for_next, false);
  changed.execution.meta.code = 'C1_REFUSED';
  assert.equal(project(changed).diagnostic_code, 'C1_REFUSED');
  for (const invalid of [undefined, null, [], secret, {}]) assert.equal(project(invalid).ready_for_next, false);
});

test('validated assessment fields are read once so mutable accessors cannot leak text', () => {
  for (const [key, valid] of [['outcome', 'accepted'], ['content_acceptable', 'yes'], ['severe_error', 'none']]) {
    const changed = report(); let reads = 0;
    Object.defineProperty(changed.task, key, { get: () => ++reads === 1 ? valid : 'UNSAFE_SYNTHETIC_TEXT' });
    const result = project(changed);
    assert.equal(JSON.stringify(result).includes('UNSAFE_SYNTHETIC_TEXT'), false);
    assert.equal(result[key], valid);
    assert.equal(reads, 1);
  }
});

test('only refused execution can retain a valid non-2xx integer HTTP status', () => {
  const changed = report(); changed.execution.meta.outcome = 'refused';
  changed.execution.meta.httpStatus = 401;
  assert.equal(project(changed).http_status, 401);
  for (const invalid of [200, 299, '401', 99, 600, 401.5, null, undefined, NaN, Infinity]) {
    changed.execution.meta.httpStatus = invalid;
    const result = project(changed);
    assert.equal(result.http_status, null);
    assert.equal(result.execution, 'refused');
    assert.equal(result.cleanup.endpoint_cleared, true);
  }
  changed.execution.meta.httpStatus = 401;
  changed.execution.meta.outcome = 'endpoint';
  assert.equal(project(changed).http_status, null);
});

test('optional HTTP status getters are read once and exceptions cannot change execution or cleanup', () => {
  const changed = report(); changed.execution.meta.outcome = 'refused'; let reads = 0;
  Object.defineProperty(changed.execution.meta, 'httpStatus', {
    configurable: true, get: () => ++reads === 1 ? 401 : 'UNSAFE_SYNTHETIC_TEXT',
  });
  const result = project(changed);
  assert.equal(result.http_status, 401); assert.equal(reads, 1);
  assert.equal(JSON.stringify(result).includes('UNSAFE_SYNTHETIC_TEXT'), false);
  Object.defineProperty(changed.execution.meta, 'httpStatus', { get() { throw Error('UNSAFE_SYNTHETIC_TEXT'); } });
  const unavailable = project(changed);
  assert.equal(unavailable.http_status, null);
  assert.equal(unavailable.execution, 'refused');
  assert.equal(unavailable.result_state, 'refused');
  assert.equal(unavailable.cleanup.endpoint_cleared, true);
  assert.equal(JSON.stringify(unavailable).includes('UNSAFE_SYNTHETIC_TEXT'), false);
});

test('synthetic demo compact mode emits the projection without a raw report or human assessment claim', () => {
  const child = spawnSync(process.execPath, ['scripts/s1-feedback/t3-author-demo.mjs', '--synthetic', 'accepted', '--compact'], { encoding: 'utf8' });
  assert.equal(child.status, 0, child.stderr);
  const result = JSON.parse(child.stdout);
  assert.equal(result.synthetic_only, true); assert.equal(result.human_assessment, false);
  assert.equal(result.report, undefined);
  assert.equal(result.result_state, 'evaluated_and_cleared');
  assert.equal(result.ready_for_next, true);
  assert.equal(child.stdout.includes('SYNTHETIC_HELD'), false);
});

test('synthetic demo retains legacy metadata by default and rejects unknown or duplicate flags', () => {
  const run = (args) => spawnSync(process.execPath, ['scripts/s1-feedback/t3-author-demo.mjs', ...args], { encoding: 'utf8' });
  const legacy = run(['--synthetic', 'accepted']);
  assert.equal(legacy.status, 0, legacy.stderr);
  const output = JSON.parse(legacy.stdout);
  assert.equal(output.report.execution.meta.outcome, 'endpoint');
  assert.equal(output.report.task.outcome, 'accepted');
  assert.equal(output.report.summary.strata.T3.endpoint.acceptability.numerator, 1);
  assert.equal(output.report.cleanup.endpoint.keySaved, false);
  assert.equal(legacy.stdout.includes('SYNTHETIC_HELD'), false);
  assert.equal(legacy.stdout.includes('SYNTHETIC_REPLY'), false);
  for (const args of [[], ['--compact'], ['--synthetic', 'accepted', '--unknown'],
    ['--synthetic', 'accepted', '--compact', '--compact'], ['--synthetic', 'accepted', 'rejected']]) {
    const denied = run(args);
    assert.equal(denied.status, 1);
    assert.equal(denied.stdout, '');
    assert.ok(['SYNTHETIC_OPT_IN_REQUIRED', 'INVALID_SYNTHETIC_SELECTION'].includes(denied.stderr.trim()));
  }
  const compactSkipped = run(['--synthetic', '--compact']);
  assert.equal(compactSkipped.status, 0, compactSkipped.stderr);
  assert.equal(JSON.parse(compactSkipped.stdout).result_state, 'unrated');
});
