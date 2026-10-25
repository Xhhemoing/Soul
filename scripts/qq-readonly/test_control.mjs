import test from 'node:test';
import assert from 'node:assert/strict';
import { acceptControl } from 'file:///E:/SoulFeedback/tools/s1-replay-intake/preview_controller.mjs';

const state = () => ({ ready: null, closed: null, final: null, summary: null, port: null });
const terminal = (code) => ({ status: 'FINISHED', outcome: { Code: code, Mode: 'Live',
  Cleanup: 'NotStarted', Stage: 'ReadOnlyScan', Win32Code: 0 }, preview_closed: false,
  preview_cleanup_confirmed: true, preview_reason: 'NOT_STARTED', exit_code: 1 });

test('read-only source failures remain distinct fixed diagnostics without fake READY', () => {
  for (const code of ['KEY_NOT_FOUND', 'SCAN_LIMIT', 'TARGET_CHANGED', 'ACCESS_DENIED',
    'SOURCE_INVALID', 'TARGET_NOT_RUNNING', 'TARGET_AMBIGUOUS', 'SCAN_FAILED',
    'READ_FAILED', 'QUERY_FAILED', 'UNSUPPORTED_PLATFORM']) {
    const s = state();
    acceptControl(s, terminal(code));
    assert.equal(s.final.outcome.Code, code);
    assert.equal(s.ready, null);
    assert.equal(s.final.exit_code, 1);
  }
});

test('read-only diagnostics cannot contain a key, path or arbitrary exception', () => {
  for (const change of [m => m.outcome.key = 'SYNTHETIC_SECRET',
    m => m.outcome.Code = 'arbitrary source exception', m => m.outcome.path = 'private']) {
    const s = state(), message = terminal('KEY_NOT_FOUND');
    change(message);
    assert.throws(() => acceptControl(s, message), /INVALID_CONTROL/);
    assert.equal(s.final, null);
  }
});

test('online acquisition summary does not invent reply qualification counts', () => {
  const s = state();
  const summary = {kind:'online_acquisition',window_rows:3,owner_rows:1,direct_text_rows:1,
    primary_body_missing_rows:1,undecoded_blob_rows:0,after_old_snapshot_rows:2,cached_candidate_rows:0};
  acceptControl(s,{status:'READY',url:'http://127.0.0.1:23456/abcdefghijklmnopqrstuvwxyz012345/',summary});
  assert.deepEqual(s.summary,summary);
  const bad = structuredClone(summary);bad.primary_body_missing_rows=4;
  assert.throws(()=>acceptControl(state(),{status:'READY',url:'http://127.0.0.1:23456/abcdefghijklmnopqrstuvwxyz012345/',summary:bad}));
});
