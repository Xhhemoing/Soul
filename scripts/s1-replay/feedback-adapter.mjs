import { pathToFileURL } from 'node:url';
import { ENUMS, makeBatchStart, makeBatchEnd, makeTask, validateRecord, summarize } from '../s1-feedback/feedback.mjs';

const CONDITIONS = ['C0', 'C1', 'C2'];
const REASONS = [null, 'SESSION_UNAVAILABLE', 'IMPORT_FAILED', 'ENDPOINT_SETUP_FAILED', 'SOURCE_UNAVAILABLE',
  'PREPARE_REFUSED', 'GENERATION_REFUSED', 'REPLY_UNREADABLE', 'REPLY_EMPTY', 'REPLY_CLINICAL'];
const MANUAL = ['outcome', 'content_acceptable', 'severe_error', 'edit_ratio', 'task_seconds',
  'correction_status', 'correction_opportunity', 'failure_layer', 'failure_type', 'severity'];
const RATED = ['rejected', 'heavy_edit', 'light_edit', 'accepted'];
const COMMON = ['type', 'run_id', 'at_ms'];
const SLOT = ['case_id', 'condition', 'model'];
const invalid = () => { throw new Error('INVALID_REPLAY'); };
const invalidFeedback = () => { throw new Error('INVALID_FEEDBACK'); };
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const exact = (value, keys) => object(value) && Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
const finite = value => typeof value === 'number' && Number.isFinite(value);
const nonnegative = value => finite(value) && value >= 0;
const identifier = value => typeof value === 'string' && /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/.test(value);
const timestamp = value => Number.isSafeInteger(value) && value >= 0 && Number.isFinite(new Date(value).getTime());
const slotKey = slot => JSON.stringify([slot.case_id, slot.condition, slot.model]);
const sameSlot = (slot, models) => identifier(slot.case_id) && CONDITIONS.includes(slot.condition)
  && (slot.condition === 'C0' ? slot.model === null : typeof slot.model === 'string' && models.includes(slot.model));
const sum = values => values.length ? values.reduce((a, b) => a + b, 0) : null;

function metric(value, reasons, lower = 0, upper = Infinity) {
  return exact(value, ['value', 'missing_reason']) && (value.value === null
    ? reasons.includes(value.missing_reason)
    : finite(value.value) && value.value >= lower && value.value <= upper && value.missing_reason === null);
}
function validMetrics(value) {
  return exact(value, ['output_chars', 'reference_chars', 'char_ratio', 'sentence_count_delta', 'tone_jaccard',
    'emoji_frequency_delta', 'normalized_edit_distance', 'has_pending_marker'])
    && Number.isSafeInteger(value.output_chars) && value.output_chars >= 0
    && Number.isSafeInteger(value.reference_chars) && value.reference_chars >= 0
    && Number.isSafeInteger(value.sentence_count_delta) && typeof value.has_pending_marker === 'boolean'
    && metric(value.char_ratio, ['empty_reference'])
    && metric(value.tone_jaccard, ['empty_union'], 0, 1)
    && metric(value.emoji_frequency_delta, ['empty_output_or_reference'], 0, 1)
    && metric(value.normalized_edit_distance, ['empty_denominator', 'input_limit', 'work_limit'], 0, 1);
}
function validateResult(event, started) {
  if (!['generated', 'not_generated', 'abandoned', 'unknown'].includes(event.outcome)
    || !ENUMS.fallback_reason.includes(event.fallback_reason) || !REASONS.includes(event.reason_code)
    || !(event.generation_elapsed_ms === null || nonnegative(event.generation_elapsed_ms))
    || (event.generation_elapsed_ms !== null && event.generation_elapsed_ms > event.at_ms - started.at_ms + 1)
    || !exact(event.cost_usd, ['state', 'value'])) invalid();
  const cost = event.cost_usd;
  if (!['known', 'unknown', 'not_applicable'].includes(cost.state)
    || (cost.state === 'known' ? !nonnegative(cost.value) : cost.value !== null)) invalid();
  if (event.condition === 'C0') {
    if (event.usage_state !== 'not_applicable' || cost.state !== 'not_applicable' || event.fallback_reason !== '无') invalid();
  } else if (event.usage_state !== 'unknown' || cost.state === 'not_applicable') invalid();
  if (event.outcome === 'unknown') {
    if (event.actual_source !== null || event.reason_code !== null || event.auto_metrics !== null) invalid();
  } else if (event.outcome !== 'generated') {
    if (event.actual_source !== 'none' || event.auto_metrics !== null
      || (event.outcome === 'not_generated' && event.reason_code === null)) invalid();
  } else {
    if (!validMetrics(event.auto_metrics)) invalid();
    if (event.condition === 'C0' || event.actual_source === 'endpoint') {
      if (event.actual_source !== (event.condition === 'C0' ? 'template' : 'endpoint')
        || event.fallback_reason !== '无' || event.reason_code !== null) invalid();
    } else {
      const fallbacks = { REPLY_UNREADABLE: '回复不可读', REPLY_EMPTY: '回复为空', REPLY_CLINICAL: '其他' };
      if (event.actual_source !== 'template' || !Object.hasOwn(fallbacks, event.reason_code)
        || fallbacks[event.reason_code] !== event.fallback_reason) invalid();
    }
  }
}

function stream(events) {
  if (!Array.isArray(events) || events.length === 0) invalid();
  const manifest = events[0];
  if (!exact(manifest, [...COMMON, 'format_version', 'synthetic_only', 'mode', 'cases', 'models', 'slots'])
    || manifest.type !== 'manifest' || manifest.format_version !== 1 || manifest.synthetic_only !== true
    || manifest.mode !== 'synthetic_mock' || !identifier(manifest.run_id) || !timestamp(manifest.at_ms)
    || !Array.isArray(manifest.cases) || manifest.cases.length === 0 || !manifest.cases.every(identifier)
    || new Set(manifest.cases).size !== manifest.cases.length
    || !Array.isArray(manifest.models) || manifest.models.length !== 1 || manifest.models[0] !== 'mock'
    || !Array.isArray(manifest.slots)) invalid();
  const planned = new Map();
  for (const slot of manifest.slots) {
    if (!exact(slot, SLOT) || !sameSlot(slot, manifest.models) || !manifest.cases.includes(slot.case_id) || planned.has(slotKey(slot))) invalid();
    planned.set(slotKey(slot), { slot, started: null, result: null });
  }
  const expected = manifest.cases.flatMap(case_id => [{ case_id, condition: 'C0', model: null },
    ...manifest.models.flatMap(model => ['C1', 'C2'].map(condition => ({ case_id, condition, model })))]);
  if (planned.size !== expected.length || expected.some(slot => !planned.has(slotKey(slot)))) invalid();
  let previous = manifest.at_ms, finished = false;
  for (const event of events.slice(1)) {
    if (!object(event) || finished || event.run_id !== manifest.run_id || !timestamp(event.at_ms) || event.at_ms < previous) invalid();
    previous = event.at_ms;
    if (event.type === 'finished') {
      if (!exact(event, COMMON)) invalid();
      finished = true; continue;
    }
    const fields = event.type === 'started' ? [...COMMON, ...SLOT] : event.type === 'result'
      ? [...COMMON, ...SLOT, 'outcome', 'actual_source', 'fallback_reason', 'reason_code', 'generation_elapsed_ms', 'usage_state', 'cost_usd', 'auto_metrics'] : [];
    if (!exact(event, fields) || !sameSlot(event, manifest.models)) invalid();
    const state = planned.get(slotKey(event)); if (!state) invalid();
    if (event.type === 'started') {
      if (state.started !== null) invalid();
      state.started = event;
    } else {
      if (state.started === null || state.result !== null) invalid();
      validateResult(event, state.started); state.result = event;
    }
  }
  return { manifest, states: [...planned.values()], finished, latest: previous };
}

const known = state => state.result !== null && state.result.outcome !== 'unknown';
const generated = state => known(state) && state.result.outcome === 'generated';
function funnel(states) {
  const started = states.filter(state => state.started !== null);
  const terminal = started.filter(state => state.result !== null);
  const mapped = started.filter(known);
  const outputs = mapped.filter(generated);
  return { planned: states.length, started: started.length, terminal: terminal.length, known_terminal: mapped.length,
    unknown: started.length - mapped.length, not_started: states.length - started.length,
    unknown_explicit: terminal.filter(state => state.result.outcome === 'unknown').length,
    unknown_missing_terminal: started.filter(state => state.result === null).length,
    generated: outputs.length, endpoint_generated: outputs.filter(state => state.result.actual_source === 'endpoint').length,
    local_template_generated: outputs.filter(state => state.slot.condition === 'C0').length,
    degraded_template_generated: outputs.filter(state => state.slot.condition !== 'C0' && state.result.actual_source === 'template').length,
    not_generated: mapped.filter(state => state.result.outcome === 'not_generated').length,
    abandoned: mapped.filter(state => state.result.outcome === 'abandoned').length,
    mapped_started: mapped.length, unmapped_started: started.length - mapped.length };
}
function manualMap(feedback, states, models, runId) {
  if (!Array.isArray(feedback)) invalidFeedback();
  const map = new Map();
  for (const row of feedback) {
    if (!object(row) || row.run_id !== runId || !SLOT.every(field => Object.hasOwn(row, field))
      || Object.keys(row).some(field => !['run_id', ...SLOT, ...MANUAL].includes(field)) || !sameSlot(row, models)) invalidFeedback();
    const key = slotKey(row), state = states.find(item => slotKey(item.slot) === key);
    if (!state || !generated(state) || map.has(key)) invalidFeedback();
    map.set(key, Object.fromEntries(Object.entries(row).filter(([field]) => MANUAL.includes(field))));
  }
  return map;
}
const sufficientlyAssessed = row => RATED.includes(row.outcome) && ['yes', 'no'].includes(row.content_acceptable)
  && row.severe_error !== 'unassessed' && row.edit_ratio !== null;
function quality(condition, counts, rows) {
  const outputs = rows.filter(row => row.actual_source !== 'none');
  const endpoint = outputs.filter(row => row.actual_source === 'endpoint');
  const assessed = endpoint.filter(sufficientlyAssessed);
  const usable = assessed.filter(row => ['accepted', 'light_edit'].includes(row.outcome)
    && row.content_acceptable === 'yes' && row.severe_error === 'none' && row.edit_ratio <= 0.3);
  const unassessedGenerated = outputs.filter(row => row.actual_source === 'endpoint'
    ? !sufficientlyAssessed(row) : !RATED.includes(row.outcome)).length;
  const applicable = condition !== 'C0';
  const complete = applicable && counts.unknown === 0 && unassessedGenerated === 0;
  const fraction = denominator => ({ numerator: applicable ? usable.length : null, denominator,
    rate: complete && denominator > 0 ? usable.length / denominator : null });
  return { applicable, known_usable: applicable ? usable.length : null,
    unassessed_generated: unassessedGenerated,
    sufficiently_assessed_endpoint: applicable ? assessed.length : null,
    unassessed_endpoint: applicable ? endpoint.length - assessed.length : null,
    field_coverage: { rated_outcome: outputs.filter(row => RATED.includes(row.outcome)).length,
      content_assessed: outputs.filter(row => ['yes', 'no'].includes(row.content_acceptable)).length,
      severe_error_assessed: outputs.filter(row => row.severe_error !== 'unassessed').length,
      edit_ratio_measured: outputs.filter(row => row.edit_ratio !== null).length },
    whole_started_usable: fraction(counts.started), whole_generated_usable: fraction(counts.generated) };
}
function observations(states) {
  const started = states.filter(state => state.started !== null);
  const times = started.map(state => state.result?.generation_elapsed_ms ?? null).filter(value => value !== null);
  const costs = started.map(state => state.result?.cost_usd ?? { state: state.slot.condition === 'C0' ? 'not_applicable' : 'unknown', value: null });
  const knownCosts = costs.filter(cost => cost.state === 'known');
  const unknownCount = costs.filter(cost => cost.state === 'unknown').length;
  const notApplicable = costs.filter(cost => cost.state === 'not_applicable').length;
  return { generation_time: { measured_count: times.length, missing_count: started.length - times.length,
    observed_sum_ms: sum(times), whole_sum_ms: times.length === started.length ? sum(times) : null },
    cost: { known_count: knownCosts.length, unknown_count: unknownCount, not_applicable_count: notApplicable,
      known_usd_sum: sum(knownCosts.map(cost => cost.value)),
      total_state: unknownCount > 0 || costs.length === 0 ? 'unknown' : knownCosts.length > 0 ? 'known' : 'not_applicable',
      total_usd: unknownCount === 0 ? sum(knownCosts.map(cost => cost.value)) : null } };
}

export function adaptReplay(events, syntheticFeedback = []) {
  const data = stream(events), feedback = manualMap(syntheticFeedback, data.states, data.manifest.models, data.manifest.run_id);
  const groups = [];
  const descriptors = [{ condition: 'C0', model: null }, ...data.manifest.models.flatMap(model => ['C1', 'C2'].map(condition => ({ condition, model })))];
  const projected = new Map();
  for (const descriptor of descriptors) {
    const states = data.states.filter(state => state.slot.condition === descriptor.condition && state.slot.model === descriptor.model);
    const counts = funnel(states), start = makeBatchStart(new Date(data.manifest.at_ms).toISOString());
    const rows = states.filter(known).map(state => {
      const result = state.result;
      const row = { ...makeTask(start.batch_id, descriptor.condition === 'C0' ? 'T1' : 'T3', new Date(state.started.at_ms).toISOString()),
        actual_source: result.actual_source, fallback_reason: result.fallback_reason,
        outcome: result.outcome === 'generated' ? 'no_feedback' : result.outcome,
        content_acceptable: result.actual_source === 'template' || descriptor.condition === 'C0' ? 'not_applicable' : 'unassessed',
        ...feedback.get(slotKey(state.slot)) };
      try { validateRecord(row); } catch { invalidFeedback(); }
      projected.set(slotKey(state.slot), row); return row;
    });
    const end = makeBatchEnd(start.batch_id, new Date(data.latest).toISOString());
    groups.push({ ...descriptor, funnel: counts,
      s1_feedback: summarize([start, ...rows, end]),
      s1_acceptability_definition: 'generated_with_feedback_and_assessed_subset',
      quality: quality(descriptor.condition, counts, rows), ...observations(states),
      reference_metrics: states.filter(generated).map(state => {
        const value = structuredClone(state.result.auto_metrics);
        return { case_id: state.slot.case_id, output_chars: value.output_chars, reference_chars: value.reference_chars,
          reference_char_ratio: value.char_ratio, reference_sentence_count_delta: value.sentence_count_delta,
          reference_tone_jaccard: value.tone_jaccard, reference_emoji_frequency_delta: value.emoji_frequency_delta,
          reference_normalized_edit_distance: value.normalized_edit_distance, has_pending_marker: value.has_pending_marker };
      }) });
  }
  const pairs = { conditions: ['C1', 'C2'], planned_pairs: data.manifest.cases.length * data.manifest.models.length,
    both_started: 0, both_terminal_known: 0, both_endpoint_generated: 0, both_sufficiently_assessed: 0, missing_conditions: [] };
  for (const case_id of data.manifest.cases) for (const model of data.manifest.models) {
    const sides = ['C1', 'C2'].map(condition => data.states.find(state => slotKey(state.slot) === slotKey({ case_id, condition, model })));
    pairs.both_started += Number(sides.every(state => state.started !== null));
    pairs.both_terminal_known += Number(sides.every(known));
    pairs.both_endpoint_generated += Number(sides.every(state => generated(state) && state.result.actual_source === 'endpoint'));
    pairs.both_sufficiently_assessed += Number(sides.every(state => {
      const row = projected.get(slotKey(state.slot)); return row?.actual_source === 'endpoint' && sufficientlyAssessed(row);
    }));
    const missing = sides.filter(state => !known(state)).map(state => state.slot.condition);
    if (missing.length) pairs.missing_conditions.push({ case_id, model, conditions: missing });
  }
  return { synthetic_only: true, mode: 'synthetic_mock', run_id: data.manifest.run_id,
    stream_finished: data.finished, funnel: funnel(data.states), groups, pair_coverage: pairs };
}

async function main() {
  try {
    if (process.argv.length !== 2 || process.stdin.isTTY) throw new Error();
    const chunks = []; let size = 0;
    for await (const chunk of process.stdin) { size += chunk.length; if (size > 8 * 1024 * 1024) throw new Error(); chunks.push(chunk); }
    const input = Buffer.concat(chunks).toString('utf8').replace(/^\uFEFF/, '');
    const events = input.split(/\r?\n/).filter(line => line.trim() !== '').map(line => JSON.parse(line));
    process.stdout.write(`${JSON.stringify(adaptReplay(events), null, 2)}\n`);
  } catch { process.stderr.write('INVALID_INPUT\n'); process.exitCode = 1; }
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) await main();
