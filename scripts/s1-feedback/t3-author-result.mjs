// A body-free terminal view of one existing report. This grants no permission
// to dispatch another item: its source, original deadline and budget still apply.
const OUTCOMES = ['accepted', 'light_edit', 'heavy_edit', 'rejected', 'abandoned'];
const CONTENT = ['yes', 'no', 'unassessed'];
const SEVERE = ['none', 'fact_error', 'commitment_or_boundary_reversal', 'relationship_error', 'privacy', 'unassessed'];
const REVIEW_REASONS = ['not_reviewable', 'submitted', 'no_feedback', 'context_insufficient', 'skipped',
  'expired', 'source_invalid', 'no_reviewer', 'reviewer_failed', 'invalid_feedback', 'held_material_unavailable'];
const EXECUTION_REASONS = ['source_expired_or_insufficient_time', 'invalid_driver_metadata', 'start_unconfirmed',
  'worker_unconfirmed', 'invalid_driver_result', 'driver_unconfirmed'];
const DIAGNOSTIC_CODES = ['PLAN_HASH_MISMATCH', 'CONSENT_MISSING', 'ROUTINE', 'EGRESS_TARGET_UNPARSABLE',
  'C1_REFUSED', 'C1_UI_UNKNOWN', 'C1_SOURCE_UNKNOWN', 'C1_ENDPOINT_RESULT', 'C1_FALLBACK_RESULT',
  'C1_CDP_FAILED', 'C1_WAIT_TIMEOUT', 'C1_ROUTE_UNAVAILABLE', 'C1_FIELD_UNAVAILABLE',
  'C1_BUTTON_UNAVAILABLE', 'C1_OPERATION_FAILED', 'C1_MATERIAL_EXPIRED', 'C1_PREVIOUS_UNKNOWN',
  'C1_INTENT_UNAVAILABLE', 'C1_PLACEHOLDER_INVALID', 'C1_ORIGINAL_UNAVAILABLE', 'C1_ORIGINAL_INVALID',
  'C1_INTENT_MATERIAL_MISMATCH', 'C1_PREPARATION_CHANGED'];
const fixed = (value, choices, otherwise = 'unavailable') => choices.includes(value) ? value : otherwise;

export function projectT3AuthorResult(report) {
  const observed = report?.execution;
  const meta = observed?.meta;
  const execution = observed?.state === 'not_started' ? 'not_started'
    : observed?.state === 'finished' && observed.started === true && meta?.workerSettled === true
      ? (meta.outcome === 'endpoint' ? 'endpoint' : meta.outcome === 'fallback' ? 'template'
        : meta.outcome === 'refused' ? 'refused' : 'unknown') : 'unknown';
  let httpStatus = null;
  if (execution === 'refused') {
    try {
      const status = meta.httpStatus;
      if (typeof status === 'number' && Number.isInteger(status) && status >= 100 && status <= 599
        && (status < 200 || status > 299)) httpStatus = status;
    } catch { /* An optional diagnostic cannot change confirmed execution. */ }
  }
  const reviewReason = fixed(report?.review?.reason, REVIEW_REASONS);
  const source = ['endpoint', 'template'].includes(execution) ? execution : 'none';
  const task = report?.task;
  const outcome = task?.outcome, content = task?.content_acceptable, severe = task?.severe_error;
  const assessed = source !== 'none' && reviewReason === 'submitted' && task?.actual_source === source
    && OUTCOMES.includes(outcome) && SEVERE.includes(severe)
    && (source === 'template' ? content === 'not_applicable' : CONTENT.includes(content));
  const draftCleared = report?.cleanup?.draft?.cleared === true;
  const workerSettled = report?.cleanup?.draft?.workerSettled === true;
  const endpointCleared = report?.cleanup?.endpoint?.cleared === true;
  const keyAbsent = report?.cleanup?.endpoint?.keySaved === false;
  const cleaned = draftCleared && workerSettled && endpointCleared && keyAbsent;
  const resultState = ['not_started', 'unknown', 'refused'].includes(execution) ? execution
    : assessed ? (cleaned ? 'evaluated_and_cleared' : 'evaluated')
      : reviewReason === 'context_insufficient' ? 'context_insufficient' : 'unrated';
  const stopReason = ['not_started', 'unknown', 'refused'].includes(execution) ? execution
    : !cleaned ? 'cleanup_unconfirmed' : resultState === 'evaluated_and_cleared' ? resultState
      : reviewReason === 'submitted' ? 'invalid_feedback' : reviewReason;
  return {
    execution, execution_reason: fixed(observed?.reason, EXECUTION_REASONS),
    review_reason: reviewReason, actual_source: source,
    outcome: assessed ? outcome : 'unassessed',
    content_acceptable: assessed ? content : source === 'template' ? 'not_applicable' : 'unassessed',
    severe_error: assessed ? severe : 'unassessed',
    result_state: resultState, stop_reason: stopReason,
    // Previous item completion only; never a next-item authorization.
    ready_for_next: resultState === 'evaluated_and_cleared',
    diagnostic_code: fixed(meta?.code, DIAGNOSTIC_CODES),
    http_status: httpStatus,
    cleanup: { draft_cleared: draftCleared, worker_settled: workerSettled, endpoint_cleared: endpointCleared, key_absent: keyAbsent },
  };
}
