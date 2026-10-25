// Deterministic synthetic integration only. No file, key, endpoint, or network
// input exists here; the selected answer is NOT an author's assessment.
import { runReviewedC1 } from './t3-author-review.mjs';
import { projectT3AuthorResult } from './t3-author-result.mjs';

const selections = {
  accepted: { outcome: 'accepted', content_acceptable: 'yes', severe_error: 'none' },
  rejected: { outcome: 'rejected', content_acceptable: 'no', severe_error: 'fact_error' },
  context_insufficient: { outcome: 'context_insufficient', content_acceptable: 'unassessed', severe_error: 'unassessed' },
  skipped: null,
};

async function main() {
  const [flag, ...args] = process.argv.slice(2);
  if (flag !== '--synthetic') throw Error('SYNTHETIC_OPT_IN_REQUIRED');
  const compact = args.includes('--compact');
  const selected = args.filter((value) => value !== '--compact');
  const selection = selected[0] ?? 'skipped';
  if (selected.length > 1 || args.filter((value) => value === '--compact').length > 1
    || !Object.hasOwn(selections, selection)) throw Error('INVALID_SYNTHETIC_SELECTION');
  let draftHeld = false, endpointHeld = true;
  const driver = {
    async generate({ model, onStarted }) {
      await onStarted({ model, startedAt: Date.now() });
      draftHeld = true;
      return { meta: { outcome: 'endpoint', model, approved: true, workerSettled: true, elapsedMs: 0 },
        bodyPreview: 'SYNTHETIC_HELD：明天几点开门？', text: 'SYNTHETIC_REPLY：我还需要确认开门时间。' };
    },
    async clearDraft() { draftHeld = false; return { cleared: true, workerSettled: true }; },
    async clearEndpoint() { endpointHeld = false; return { cleared: true, keySaved: false }; },
  };
  const report = await runReviewedC1({ driver, model: 'gpt-6.1-sol', target: '明天几点开门？',
    localContext: { messages: [{ speaker: '发言者1', text: '明天想去你说的展览。' },
      { speaker: '本人', text: '开门时间我还没有确认。' }], incomplete: false, targetSpeaker: '发言者1' },
    deadline: Date.now() + 300_000, isLive: () => true,
    review: ({ view, signal }) => {
      if (!view.target || !view.context?.messages.length || !view.material || !view.reply || signal.aborted || !draftHeld) throw Error('SYNTHETIC_HANDOFF_FAILED');
      return selections[selection];
    } });
  if (draftHeld || endpointHeld) throw Error('SYNTHETIC_CLEANUP_FAILED');
  // Keep the original metadata report for existing synthetic CLI consumers;
  // --compact explicitly selects the fixed terminal projection.
  process.stdout.write(`${JSON.stringify({ synthetic_only: true, human_assessment: false,
    ...(compact ? projectT3AuthorResult(report) : { report }) }, null, 2)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${['SYNTHETIC_OPT_IN_REQUIRED', 'INVALID_SYNTHETIC_SELECTION'].includes(error?.message)
    ? error.message : 'SYNTHETIC_DEMO_FAILED'}\n`);
  process.exitCode = 1;
});
