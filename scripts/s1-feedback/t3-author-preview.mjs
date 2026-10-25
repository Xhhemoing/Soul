// Actual interactive local page, fixed synthetic driver only. No real inputs.
import { runReviewedC1 } from './t3-author-review.mjs';
import { createLocalAuthorReviewer } from './local-author-review.mjs';
import { projectT3AuthorResult } from './t3-author-result.mjs';

async function main() {
  if (process.argv.length !== 3 || process.argv[2] !== '--synthetic') throw Error('SYNTHETIC_OPT_IN_REQUIRED');
  const review = createLocalAuthorReviewer({ onReady: (url) => {
    process.stdout.write(`${JSON.stringify({ synthetic_only: true, human_assessment: false, review_url: url })}\n`);
  } });
  const report = await runReviewedC1({ model: 'gpt-6.1-sol', target: '明天几点开门？',
    localContext: { messages: [{ speaker: '发言者1', text: '明天想去你说的展览。' },
      { speaker: '本人', text: '开门时间我还没有确认。' }, { speaker: '发言者1', text: null }], incomplete: true, targetSpeaker: '发言者1' },
    deadline: Date.now() + 500_000, isLive: () => true, review,
    driver: {
      async generate({ model, onStarted }) {
        await onStarted();
        return { meta: { outcome: 'endpoint', model, approved: true, workerSettled: true, elapsedMs: 0 },
          bodyPreview: '【合成材料】对方问：明天几点开门？',
          text: '【合成回复】开门时间我还需要确认，目前不能给你一个确定的时间。' };
      },
      async clearDraft() { return { cleared: true, workerSettled: true }; },
      async clearEndpoint() { return { cleared: true, keySaved: false }; },
    } });
  process.stdout.write(`${JSON.stringify({ synthetic_only: true, human_assessment: false,
    ...projectT3AuthorResult(report) })}\n`);
}
main().catch((error) => {
  process.stderr.write(`${error?.message === 'SYNTHETIC_OPT_IN_REQUIRED' ? error.message : 'SYNTHETIC_PREVIEW_FAILED'}\n`);
  process.exitCode = 1;
});
