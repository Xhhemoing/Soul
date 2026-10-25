import { ENUMS, makeBatchStart, makeBatchEnd, makeTask, validateRecord, summarize } from './feedback.mjs';

const MODELS = ['gpt-6.1-sol', 'gpt-6-luna'];
const OUTCOMES = ['endpoint', 'fallback', 'refused', 'unknown'];
const MAX_LEASE_MS = 20 * 60_000;
const DISPATCH_MARGIN_MS = 150_000;
const SOURCE_POLL_MS = 500;
// Fixed result/error codes emitted by the bounded C1 driver. Unknown strings
// must not become report fields, even if they resemble a diagnostic prefix.
const DRIVER_META_CODES = new Set([
  'PLAN_HASH_MISMATCH', 'CONSENT_MISSING', 'ROUTINE', 'EGRESS_TARGET_UNPARSABLE',
  'C1_REFUSED', 'C1_UI_UNKNOWN', 'C1_SOURCE_UNKNOWN', 'C1_ENDPOINT_RESULT', 'C1_FALLBACK_RESULT',
  'C1_CDP_FAILED', 'C1_WAIT_TIMEOUT', 'C1_ROUTE_UNAVAILABLE', 'C1_FIELD_UNAVAILABLE',
  'C1_BUTTON_UNAVAILABLE', 'C1_OPERATION_FAILED', 'C1_MATERIAL_EXPIRED', 'C1_PREVIOUS_UNKNOWN',
  'C1_INTENT_UNAVAILABLE', 'C1_PLACEHOLDER_INVALID', 'C1_ORIGINAL_UNAVAILABLE', 'C1_ORIGINAL_INVALID',
  'C1_INTENT_MATERIAL_MISMATCH', 'C1_PREPARATION_CHANGED',
]);
const CHOICES = Object.freeze({
  outcome: Object.freeze(['accepted', 'light_edit', 'heavy_edit', 'rejected', 'abandoned', 'no_feedback', 'context_insufficient']),
  content_acceptable: Object.freeze([...ENUMS.content_acceptable]),
  severe_error: Object.freeze([...ENUMS.severe_error]),
});
const object = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
const boolOrNull = (value) => typeof value === 'boolean' ? value : null;

function checkInput(options) {
  try {
    const fields = ['driver', 'target', 'model', 'deadline', 'isLive', 'review', 'localContext'];
    if (!object(options) || !Object.keys(options).every((key) => fields.includes(key))) throw Error();
    const { driver, target, model, deadline, isLive, review, localContext } = options;
    if (!object(driver) || !['generate', 'clearDraft', 'clearEndpoint'].every((key) => typeof driver[key] === 'function')
      || typeof target !== 'string' || !target.trim() || [...target].length > 4000
      || !MODELS.includes(model) || !Number.isFinite(deadline)
      || deadline > Date.now() + MAX_LEASE_MS || typeof isLive !== 'function'
      || (review !== undefined && typeof review !== 'function')) throw Error();
    let context = null;
    if (localContext !== undefined) {
      if (!object(localContext) || !Object.keys(localContext).every((key) => ['messages', 'incomplete', 'targetSpeaker'].includes(key))
        || !['messages', 'incomplete'].every((key) => Object.hasOwn(localContext, key))) throw Error();
      const { messages, incomplete } = localContext;
      const hasTargetSpeaker = Object.hasOwn(localContext, 'targetSpeaker');
      const targetSpeaker = hasTargetSpeaker ? localContext.targetSpeaker : undefined;
      if (!Array.isArray(messages) || messages.length > 9 || typeof incomplete !== 'boolean') throw Error();
      if (hasTargetSpeaker && (typeof targetSpeaker !== 'string' || !targetSpeaker.trim())) throw Error();
      let size = [...target].length + (hasTargetSpeaker ? [...targetSpeaker].length : 0);
      if (size > 4000) throw Error();
      const copied = Array.from(messages, (message) => {
        if (!object(message) || Object.keys(message).length !== 2
          || !['speaker', 'text'].every((key) => Object.hasOwn(message, key))) throw Error();
        const { speaker, text } = message;
        if (typeof speaker !== 'string' || !speaker.trim() || !(text === null || typeof text === 'string')) throw Error();
        size += [...speaker].length + (text === null ? 0 : [...text].length);
        if (size > 4000) throw Error();
        return Object.freeze({ speaker, text });
      });
      context = Object.freeze({ messages: Object.freeze(copied), incomplete, ...(hasTargetSpeaker ? { targetSpeaker } : {}) });
    }
    return { driver, target, model, deadline, isLive, review, localContext: context };
  } catch { throw Error('INVALID_REVIEW_INPUT'); }
}

function observedMeta(meta, model) {
  if (!object(meta) || !OUTCOMES.includes(meta.outcome) || meta.model !== model
    || typeof meta.approved !== 'boolean' || typeof meta.workerSettled !== 'boolean'
    || !Number.isFinite(meta.elapsedMs) || meta.elapsedMs < 0) return null;
  const observed = { outcome: meta.outcome, model: meta.model, approved: meta.approved,
    workerSettled: meta.workerSettled, elapsedMs: meta.elapsedMs };
  // Diagnostic data is optional and cannot invalidate confirmed generation.
  // Read once, with no coercion or exception/error-payload propagation.
  try {
    const code = meta.code;
    if (typeof code === 'string' && DRIVER_META_CODES.has(code)) observed.code = code;
  } catch { /* Ignore an unavailable optional diagnostic only. */ }
  if (observed.outcome === 'refused') {
    try {
      const status = meta.httpStatus;
      if (Number.isInteger(status) && status >= 100 && status <= 599 && (status < 200 || status >= 300)) observed.httpStatus = status;
    } catch { /* A missing HTTP diagnostic cannot unconfirm the result. */ }
  }
  return observed;
}

function fixedAnswer(value, source) {
  if (!object(value) || Object.keys(value).length !== 3
    || !['outcome', 'content_acceptable', 'severe_error'].every((key) => Object.hasOwn(value, key))) return null;
  // Read each caller-owned value once, then validate only that snapshot.
  const { outcome, content_acceptable, severe_error } = value;
  if (!CHOICES.outcome.includes(outcome) || !CHOICES.severe_error.includes(severe_error)
    || !(source === 'template' ? content_acceptable === 'not_applicable'
      : ['yes', 'no', 'unassessed'].includes(content_acceptable))
    || (['no_feedback', 'context_insufficient'].includes(outcome) && (severe_error !== 'unassessed'
      || content_acceptable !== (source === 'template' ? 'not_applicable' : 'unassessed')))) return null;
  return { outcome, content_acceptable, severe_error };
}

// This lease owns only its references. A reviewer must clear its own display on
// abort and must not retain copies. Releasing strings is not secure memory erasure.
async function reviewHeld({ held, source, deadline, isLive, review }) {
  const controller = new AbortController();
  let active = true, reason = null, timer, poll, stop;
  const stopped = new Promise((resolve) => { stop = resolve; });
  const invalidate = (why) => {
    if (!active) return;
    active = false;
    reason = why;
    held.material = null;
    held.reply = null;
    held.target = null;
    held.context = null;
    controller.abort();
    stop({ stopped: true });
  };
  const current = () => {
    if (Date.now() >= deadline) invalidate('expired');
    return active;
  };
  const view = Object.freeze({
    get target() { return current() ? held.target : null; },
    get context() { return current() ? held.context : null; },
    get material() { return current() ? held.material : null; },
    get reply() { return current() ? held.reply : null; },
  });
  const live = async () => {
    try {
      if (await isLive() !== true) invalidate('source_invalid');
    } catch { invalidate('source_invalid'); }
    return current();
  };
  const watch = async () => {
    if (await live() && active) poll = setTimeout(watch, SOURCE_POLL_MS);
  };
  timer = setTimeout(() => invalidate('expired'), Math.max(0, deadline - Date.now()));
  try {
    if (await Promise.race([live(), stopped]) !== true) return { reason };
    if (!review) return { reason: 'no_reviewer' };
    poll = setTimeout(watch, SOURCE_POLL_MS);
    const choices = Object.freeze({ ...CHOICES, content_acceptable: Object.freeze(source === 'template'
      ? ['not_applicable'] : ['yes', 'no', 'unassessed']) });
    const currentReview = Object.freeze({ view, signal: controller.signal, choices, actualSource: source, deadline });
    const completed = Promise.resolve().then(() => review(currentReview))
      .then((value) => ({ value }), () => ({ failed: true }));
    const selected = await Promise.race([completed, stopped]);
    if (!active || !current()) return { reason };
    if (selected.failed) return { reason: 'reviewer_failed' };
    if (selected.value === null || selected.value === undefined) return { reason: 'skipped' };
    const answer = fixedAnswer(selected.value, source);
    // Caller-owned accessors may change time/source while being snapshotted.
    // Recheck after validation and again after the asynchronous source check.
    if (!current()) return { reason };
    if (await Promise.race([live(), stopped]) !== true) return { reason };
    if (!current()) return { reason };
    if (answer?.outcome === 'context_insufficient') return { reason: 'context_insufficient' };
    return answer ? { answer, reason: answer.outcome === 'no_feedback' ? 'no_feedback' : 'submitted' }
      : { reason: 'invalid_feedback' };
  } finally {
    clearTimeout(timer);
    clearTimeout(poll);
    invalidate('closed');
  }
}

/** One already-configured C1 generation, an in-memory fixed-choice review, then
 * normal driver cleanup. No endpoint configuration, key, persistence, or retry.
 * The caller supplies the original source deadline, never a renewed deadline.
 */
export async function runReviewedC1(options) {
  let { driver, target, model, deadline, isLive, review, localContext } = checkInput(options);
  options = null;
  const startedAt = Date.now();
  const batch = makeBatchStart(new Date(startedAt).toISOString());
  const report = {
    execution: { planned: 1, attempted: false, started: false, state: 'not_started', meta: null, reason: null },
    review: { reason: 'not_reviewable' }, task: null, records: [], summary: null,
    cleanup: { draft: null, endpoint: null },
  };
  let generated = null;
  // Source checks can be asynchronous, but cannot extend the source deadline.
  const liveBeforeDispatch = async () => {
    let timer;
    try {
      return await Promise.race([
        Promise.resolve().then(isLive).then((value) => value === true, () => false),
        new Promise((resolve) => { timer = setTimeout(() => resolve(false), Math.max(0, deadline - Date.now() - DISPATCH_MARGIN_MS)); }),
      ]);
    } finally { clearTimeout(timer); }
  };
  try {
    if (Date.now() + DISPATCH_MARGIN_MS >= deadline || !await liveBeforeDispatch()
      || Date.now() + DISPATCH_MARGIN_MS >= deadline) {
      report.execution.reason = 'source_expired_or_insufficient_time';
    } else {
      report.execution.state = 'unknown';
      report.execution.attempted = true;
      report.execution.started = null;
      try {
        // Do not race native generation against a timer or pretend to cancel it.
        generated = await driver.generate({ target, model, deadline, isLive,
          onStarted: async () => { report.execution.started = true; } });
        report.execution.meta = observedMeta(generated?.meta, model);
        const meta = report.execution.meta;
        if (!meta) report.execution.reason = 'invalid_driver_metadata';
        else if (report.execution.started !== true) report.execution.reason = 'start_unconfirmed';
        else if (meta.outcome === 'unknown' || !meta.workerSettled) report.execution.reason = 'worker_unconfirmed';
        else if (['endpoint', 'fallback'].includes(meta.outcome)
          && (typeof generated.text !== 'string' || !generated.text.trim()
            || (meta.outcome === 'endpoint' && !meta.approved))) report.execution.reason = 'invalid_driver_result';
        else {
          report.execution.state = 'finished';
          const task = makeTask(batch.batch_id, 'T3', batch.recorded_at);
          report.task = task;
          if (meta.outcome !== 'refused') {
            task.actual_source = meta.outcome === 'endpoint' ? 'endpoint' : 'template';
            task.fallback_reason = meta.outcome === 'endpoint' ? '无' : '其他';
            task.content_acceptable = meta.outcome === 'endpoint' ? 'unassessed' : 'not_applicable';
            task.outcome = 'no_feedback';
            if (typeof generated.bodyPreview === 'string' && generated.bodyPreview.trim()) {
              const held = { target, context: localContext, material: generated.bodyPreview, reply: generated.text };
              generated = null;
              target = null;
              localContext = null;
              const selected = await reviewHeld({ held, source: task.actual_source, deadline, isLive, review });
              report.review.reason = selected.reason;
              if (selected.answer) Object.assign(task, selected.answer);
            } else report.review.reason = 'held_material_unavailable';
          }
          validateRecord(task);
        }
      } catch {
        // A thrown native operation has no confirmed generation outcome. Never
        // infer a refusal, retry it, or project it into a none/not_generated row.
        if (report.execution.state !== 'finished') report.execution.reason = 'driver_unconfirmed';
        else report.review.reason = 'reviewer_failed';
      }
    }
  } finally {
    generated = null;
    target = null;
    localContext = null;
    try {
      const cleared = await driver.clearDraft();
      report.cleanup.draft = { cleared: cleared?.cleared === true, workerSettled: boolOrNull(cleared?.workerSettled) };
    } catch { report.cleanup.draft = { cleared: false, workerSettled: null }; }
    try {
      const cleared = await driver.clearEndpoint();
      report.cleanup.endpoint = { cleared: cleared?.cleared === true, keySaved: boolOrNull(cleared?.keySaved) };
    } catch { report.cleanup.endpoint = { cleared: false, keySaved: null }; }
  }
  const end = makeBatchEnd(batch.batch_id, new Date(Math.max(startedAt, Date.now())).toISOString());
  report.records = [batch, ...(report.task ? [report.task] : []), end];
  report.summary = summarize(report.records);
  return report;
}
