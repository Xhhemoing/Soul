import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import net from 'node:net';
import { spawn, spawnSync } from 'node:child_process';
import { setTimeout as delay } from 'node:timers/promises';
import { runInNewContext } from 'node:vm';

const module = await import('./local-author-review.mjs').catch(() => ({}));
const choices = Object.freeze({ outcome: ['accepted', 'light_edit', 'heavy_edit', 'rejected', 'abandoned', 'no_feedback', 'context_insufficient'],
  content_acceptable: ['yes', 'no', 'unassessed'],
  severe_error: ['none', 'fact_error', 'commitment_or_boundary_reversal', 'relationship_error', 'privacy', 'unassessed'] });
const answer = { outcome: 'accepted', content_acceptable: 'yes', severe_error: 'none' };
async function start(options = {}) {
  assert.equal(typeof module.createLocalAuthorReviewer, 'function', 'local reviewer implementation is required');
  const controller = new AbortController();
  let ready;
  const opened = new Promise((resolve) => { ready = resolve; });
  const review = module.createLocalAuthorReviewer({ onReady: ready });
  const pending = review({ view: { target: 'SYNTHETIC target', context: null, material: 'SYNTHETIC <script>bad()</script>', reply: 'SYNTHETIC reply' },
    signal: controller.signal, choices, actualSource: 'endpoint', deadline: Date.now() + 60_000, ...options });
  const url = await opened;
  return { url, pending, controller };
}
function request(url, suffix = '', { method = 'POST', body = '{}', headers = {} } = {}) {
  const target = new URL(url + suffix);
  return new Promise((resolve, reject) => {
    const req = http.request(target, { method, headers: { Origin: target.origin, 'Content-Type': 'application/json', ...headers } }, (res) => {
      let text = ''; res.setEncoding('utf8'); res.on('data', (part) => { text += part; });
      res.on('end', () => resolve({ status: res.statusCode, headers: res.headers, text }));
    });
    req.on('error', reject); req.end(body);
  });
}
async function assertClosed(url) {
  await assert.rejects(request(url, '/status'), /ECONNREFUSED|ECONNRESET|socket hang up/);
}

test('page is body-free; one authorized snapshot and fixed answer close the lease', async () => {
  const run = await start();
  try {
    assert.match(run.url, /^http:\/\/127\.0\.0\.1:\d+\/[a-f0-9]{48}$/);
    const port = Number(new URL(run.url).port);
    assert.ok(port >= 49152 && port <= 65535, `browser-safe high port required; observed ${port}`);
    const page = await request(run.url, '', { method: 'GET', body: '' });
    assert.equal(page.status, 200);
    assert.equal(page.headers['cache-control'], 'no-store');
    assert.ok(!page.text.includes('SYNTHETIC'));
    const first = await request(run.url, '/snapshot');
    assert.equal(first.status, 200);
    const data = JSON.parse(first.text);
    assert.equal(data.material, 'SYNTHETIC <script>bad()</script>');
    assert.equal(data.actualSource, 'endpoint');
    assert.equal((await request(run.url, '/snapshot')).status, 409);
    assert.equal((await request(run.url, '/answer', { body: JSON.stringify(answer) })).status, 200);
    assert.deepEqual(await run.pending, answer);
    await assertClosed(run.url);
  } finally { run.controller.abort(); }
});

test('occupied listen ports are retried within a fixed limit and can recover or close', () => {
  for (const mode of ['recover', 'exhaust']) {
    const child = spawnSync(process.execPath, ['--input-type=module', '-e', `
      import assert from 'node:assert/strict';
      import http from 'node:http';
      import crypto from 'node:crypto';
      import { syncBuiltinESMExports } from 'node:module';
      const blocker = http.createServer();
      await new Promise((resolve) => blocker.listen(0, '127.0.0.1', resolve));
      const occupied = blocker.address().port;
      const original = crypto.randomInt;
      let attempts = 0, opened = false;
      crypto.randomInt = (min, max) => {
        assert.equal(min, 49152); assert.equal(max, 65536); attempts++;
        return '${mode}' === 'exhaust' || attempts === 1 ? occupied : original(min, max);
      };
      syncBuiltinESMExports();
      const { createLocalAuthorReviewer } = await import('./scripts/s1-feedback/local-author-review.mjs');
      const controller = new AbortController();
      try {
        const answer = await createLocalAuthorReviewer({ onReady() { opened = true; controller.abort(); } })({
          view: { target: 'SYNTHETIC target', material: 'SYNTHETIC material', reply: 'SYNTHETIC reply' },
          signal: controller.signal, choices: ${JSON.stringify(choices)}, actualSource: 'endpoint', deadline: Date.now() + 1000,
        });
        assert.equal(answer, null);
        assert.equal(opened, '${mode}' === 'recover');
        assert.ok('${mode}' === 'recover' ? attempts >= 2 && attempts <= 8 : attempts === 8);
        console.log(JSON.stringify({ attempts, opened }));
      } finally { controller.abort(); await new Promise((resolve) => blocker.close(resolve)); }
    `], { encoding: 'utf8', timeout: 5000 });
    assert.equal(child.status, 0, child.stderr || String(child.error));
  }
});

test('snapshot carries ordered local roles, missing text and incomplete warning separately from model material', async () => {
  const context = { messages: [{ speaker: '本人', text: 'LOCAL_SYNTHETIC 前文' }, { speaker: '发言者1', text: null }], incomplete: true };
  const run = await start({ view: { target: 'LOCAL_SYNTHETIC 待回目标', context, material: 'MODEL_SYNTHETIC 单条', reply: 'SYNTHETIC reply' } });
  try {
    const page = await request(run.url, '', { method: 'GET', body: '' });
    assert.equal(page.text.includes('LOCAL_SYNTHETIC'), false);
    const snapshot = JSON.parse((await request(run.url, '/snapshot')).text);
    assert.equal(snapshot.target, 'LOCAL_SYNTHETIC 待回目标');
    assert.deepEqual(snapshot.context, context);
    assert.equal(snapshot.material, 'MODEL_SYNTHETIC 单条');
    await request(run.url, '/skip');
    assert.equal(await run.pending, null);
    await assertClosed(run.url);
  } finally { run.controller.abort(); }
});

test('material-insufficient answer closes without requiring a rating for either source', async () => {
  for (const source of ['endpoint', 'template']) {
    const run = await start({ actualSource: source, choices: { ...choices, content_acceptable: source === 'template' ? ['not_applicable'] : choices.content_acceptable } });
    try {
      await request(run.url, '/snapshot');
      const selected = { outcome: 'context_insufficient', content_acceptable: source === 'template' ? 'not_applicable' : 'unassessed', severe_error: 'unassessed' };
      assert.equal((await request(run.url, '/answer', { body: JSON.stringify({ ...selected, severe_error: 'none' }) })).status, 400);
      assert.equal((await request(run.url, '/answer', { body: JSON.stringify(selected) })).status, 200);
      assert.deepEqual(await run.pending, selected);
      await assertClosed(run.url);
    } finally { run.controller.abort(); }
  }
});

// Execute the actual served client against a small DOM fixture. Network/server
// authorization and lifecycle are tested above; this catches rendering/controls.
async function renderClient(page, snapshot) {
  class Node {
    constructor(tag) { this.tag = tag; this.children = []; this.handlers = {}; this.value = ''; this.ownText = ''; }
    get textContent() { return this.ownText + this.children.map((child) => child.textContent).join(''); }
    set textContent(value) { this.ownText = value; if (this.onText) this.onText(value); }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; this.ownText = ''; }
    addEventListener(event, handler) { this.handlers[event] = handler; }
  }
  const content = new Node('div'), status = new Node('p'), actions = [];
  let ready;
  const rendered = new Promise((resolve) => { ready = resolve; });
  status.onText = (text) => { if (text.includes('切换或隐藏')) ready(); };
  const script = /<script nonce="[^"]+">([\s\S]+)<\/script>/.exec(page)[1];
  runInNewContext(script, {
    document: { hidden: false, getElementById: (id) => id === 'content' ? content : status,
      createElement: (tag) => new Node(tag), addEventListener() {} },
    location: { pathname: '/synthetic' }, addEventListener() {}, Date,
    setTimeout: () => 1, clearTimeout() {},
    fetch: async (path, options) => {
      if (path.endsWith('/snapshot')) return { ok: true, json: async () => snapshot };
      actions.push({ path, data: JSON.parse(options.body) }); return { ok: true };
    },
  });
  await Promise.race([rendered, delay(1000).then(() => { throw Error('synthetic client did not render'); })]);
  const all = (node) => [node, ...node.children.flatMap(all)];
  return { content, actions, nodes: all(content) };
}

test('actual client displays target and ordered local context, folds model material, and insufficient exits directly', async () => {
  const run = await start();
  try {
    const page = await request(run.url, '', { method: 'GET', body: '' });
    const rendered = await renderClient(page.text, { target: 'TARGET_SYNTHETIC 待回问题',
      context: { messages: [{ speaker: '本人', text: 'CONTEXT_SYNTHETIC 前文' }, { speaker: '发言者1', text: null }], incomplete: true, targetSpeaker: '发言者2' },
      material: 'MODEL_SYNTHETIC 实际模型材料', reply: 'REPLY_SYNTHETIC 回复', choices, actualSource: 'endpoint', deadline: Date.now() + 60_000 });
    const text = rendered.content.textContent;
    assert.ok(text.indexOf('TARGET_SYNTHETIC') < text.indexOf('CONTEXT_SYNTHETIC'));
    assert.ok(text.includes('本机核对前文'));
    assert.ok(text.includes('本人') && text.includes('发言者1'));
    assert.ok(text.indexOf('发言者2') < text.indexOf('TARGET_SYNTHETIC'));
    assert.ok(text.includes('文字缺失') && text.includes('缺段'));
    assert.ok(text.includes('不会发送到QQ'));
    const details = rendered.nodes.find((node) => node.tag === 'details');
    assert.ok(details.textContent.includes('MODEL_SYNTHETIC'));
    assert.ok(!details.open);
    const button = rendered.nodes.find((node) => node.tag === 'button' && node.textContent === '材料不足，无法评价');
    assert.ok(button);
    button.handlers.click();
    assert.equal(rendered.content.textContent, '');
    assert.deepEqual(JSON.parse(JSON.stringify(rendered.actions.at(-1).data)),
      { outcome: 'context_insufficient', content_acceptable: 'unassessed', severe_error: 'unassessed' });
  } finally { run.controller.abort(); await run.pending; }
});

test('actual client explicitly reports that local context was not provided', async () => {
  const run = await start();
  try {
    const page = await request(run.url, '', { method: 'GET', body: '' });
    const rendered = await renderClient(page.text, { target: 'SYNTHETIC target', context: null,
      material: 'SYNTHETIC material', reply: 'SYNTHETIC reply', choices, actualSource: 'endpoint', deadline: Date.now() + 60_000 });
    assert.ok(rendered.content.textContent.includes('未提供上下文'));
    assert.ok(rendered.content.textContent.includes('待回消息'));
  } finally { run.controller.abort(); await run.pending; }
});

test('visible outcome buttons submit without optional diagnostics and never infer them', async () => {
  for (const source of ['endpoint', 'template']) {
    const run = await start();
    try {
      const page = await request(run.url, '', { method: 'GET', body: '' });
      const rendered = await renderClient(page.text, { target: 'SYNTHETIC target', context: null,
        material: 'SYNTHETIC material', reply: 'SYNTHETIC reply',
        choices: { ...choices, content_acceptable: source === 'template' ? ['not_applicable'] : choices.content_acceptable },
        actualSource: source, deadline: Date.now() + 60_000 });
      assert.equal(rendered.nodes.some((node) => node.tag === 'select' && node.name === 'outcome'), false);
      const buttons = rendered.nodes.filter((node) => node.tag === 'button' && node.name === 'outcome');
      assert.deepEqual(buttons.map((node) => node.value), ['accepted', 'light_edit', 'heavy_edit', 'rejected', 'abandoned']);
      const diagnostics = rendered.nodes.find((node) => node.tag === 'details' && node.textContent.includes('可选诊断'));
      assert.ok(diagnostics); assert.ok(!diagnostics.open);
      const form = rendered.nodes.find((node) => node.tag === 'form');
      await form.handlers.submit({ preventDefault() {} });
      assert.equal(rendered.actions.length, 0, 'an outcome must be selected explicitly');
      buttons.find((node) => node.value === 'light_edit').handlers.click();
      await form.handlers.submit({ preventDefault() {} });
      assert.deepEqual(JSON.parse(JSON.stringify(rendered.actions.at(-1).data)), {
        outcome: 'light_edit', content_acceptable: source === 'template' ? 'not_applicable' : 'unassessed', severe_error: 'unassessed',
      });
      assert.equal(rendered.content.textContent, '');
    } finally { run.controller.abort(); await run.pending; }
  }
});

test('explicit optional diagnostics survive a visible outcome choice', async () => {
  const run = await start();
  try {
    const page = await request(run.url, '', { method: 'GET', body: '' });
    const rendered = await renderClient(page.text, { target: 'SYNTHETIC target', context: null,
      material: 'SYNTHETIC material', reply: 'SYNTHETIC reply', choices, actualSource: 'endpoint', deadline: Date.now() + 60_000 });
    const button = rendered.nodes.find((node) => node.tag === 'button' && node.name === 'outcome' && node.value === 'rejected');
    assert.ok(button);
    button.handlers.click();
    rendered.nodes.find((node) => node.name === 'content_acceptable').value = 'no';
    rendered.nodes.find((node) => node.name === 'severe_error').value = 'fact_error';
    await rendered.nodes.find((node) => node.tag === 'form').handlers.submit({ preventDefault() {} });
    assert.deepEqual(JSON.parse(JSON.stringify(rendered.actions.at(-1).data)), {
      outcome: 'rejected', content_acceptable: 'no', severe_error: 'fact_error',
    });
  } finally { run.controller.abort(); await run.pending; }
});

test('capability, exact host, origin, method, JSON and strict answer fields are enforced', async () => {
  const run = await start();
  try {
    assert.equal((await request(run.url.replace(/.$/, 'z'), '/snapshot')).status, 404);
    assert.equal((await request(run.url, '/snapshot', { headers: { Origin: 'https://evil.invalid' } })).status, 403);
    assert.equal((await request(run.url, '/snapshot', { headers: { Origin: '' } })).status, 403);
    assert.equal((await request(run.url, '/snapshot', { headers: { Host: 'localhost:1' } })).status, 403);
    assert.equal((await request(run.url, '/snapshot', { method: 'GET', body: '' })).status, 405);
    assert.equal((await request(run.url, '/snapshot', { headers: { 'Content-Type': 'text/plain' } })).status, 415);
    assert.equal((await request(run.url, '/answer', { body: JSON.stringify(answer) })).status, 409);
    await request(run.url, '/snapshot');
    for (const bad of [{ ...answer, actualSource: 'template' }, { ...answer, content_acceptable: 'not_applicable' },
      { ...answer, outcome: 'invented' }, { ...answer, severe_error: 'free text' }, [],
      { ...answer, outcome: 'no_feedback' }]) {
      const result = await request(run.url, '/answer', { body: JSON.stringify(bad) });
      assert.equal(result.status, 400);
      assert.ok(!result.text.includes('free text'));
    }
    assert.equal((await request(run.url, '/answer', { body: 'x'.repeat(2049) })).status, 413);
    assert.equal((await request(run.url, '/unknown')).status, 404);
    assert.equal((await request(run.url, '/skip')).status, 200);
    assert.equal(await run.pending, null);
    await assertClosed(run.url);
  } finally { run.controller.abort(); }
});

test('template content is fixed and source cannot be changed by a submitted answer', async () => {
  const run = await start({ actualSource: 'template', choices: { ...choices, content_acceptable: ['not_applicable'] } });
  try {
    assert.deepEqual(JSON.parse((await request(run.url, '/snapshot')).text).choices.content_acceptable, ['not_applicable']);
    assert.equal((await request(run.url, '/answer', { body: JSON.stringify(answer) })).status, 400);
    const fixed = { ...answer, content_acceptable: 'not_applicable' };
    await request(run.url, '/answer', { body: JSON.stringify(fixed) });
    assert.deepEqual(await run.pending, fixed);
  } finally { run.controller.abort(); }
});

test('abort immediately closes server including an unfinished request', async () => {
  const run = await start();
  const url = new URL(run.url);
  const socket = net.createConnection({ host: url.hostname, port: Number(url.port) });
  socket.on('error', () => {});
  await new Promise((resolve) => socket.once('connect', resolve));
  socket.write(`POST ${url.pathname}/answer HTTP/1.1\r\nHost: ${url.host}\r\nOrigin: ${url.origin}\r\nContent-Type: application/json\r\nContent-Length: 100\r\n\r\n{`);
  run.controller.abort();
  assert.equal(await run.pending, null);
  await delay(20);
  assert.equal(socket.destroyed, true);
  await assertClosed(run.url);
});

test('original deadline, null view and explicit window close settle without a rating', async () => {
  for (const mode of ['deadline', 'invalidated', 'closed']) {
    const view = { target: 'synthetic', context: null, material: 'synthetic', reply: 'synthetic' };
    const run = await start({ view, ...(mode === 'deadline' ? { deadline: Date.now() + 150 } : {}) });
    await request(run.url, '/snapshot');
    if (mode === 'invalidated') view.reply = null;
    if (mode === 'closed') await request(run.url, '/close');
    assert.equal(await run.pending, null);
    await assertClosed(run.url);
  }
});

test('client heartbeat loss releases displayed body and closes reviewer', async () => {
  const run = await start();
  await request(run.url, '/snapshot');
  assert.equal(await run.pending, null);
  await assertClosed(run.url);
});

test('an already-aborted lease never opens; callback refusal closes the listening socket', async () => {
  assert.equal(typeof module.createLocalAuthorReviewer, 'function');
  const controller = new AbortController(); controller.abort();
  let opened = false;
  const result = await module.createLocalAuthorReviewer({ onReady: () => { opened = true; } })({
    view: { target: 'synthetic', context: null, material: 'synthetic', reply: 'synthetic' }, signal: controller.signal,
    actualSource: 'endpoint', choices, deadline: Date.now() + 1000,
  });
  assert.equal(result, null); assert.equal(opened, false);
  let url;
  const refused = module.createLocalAuthorReviewer({ onReady: (value) => { url = value; throw Error('SYNTHETIC_PRIVATE_ERROR'); } });
  assert.equal(await refused({ view: { target: 'synthetic', context: null, material: 'synthetic', reply: 'synthetic' },
    signal: new AbortController().signal, actualSource: 'endpoint', choices, deadline: Date.now() + 1000 }), null);
  await assertClosed(url);
});

for (const [boundary, trigger, action] of [['live abort', 3, 'controller.abort()'],
  ['snapshot abort', 4, 'controller.abort()'], ['snapshot throw', 4, "(() => { throw Error('SYNTHETIC_PRIVATE_ERROR'); })()"]]) {
test(`a getter ${boundary} cannot escape or deliver body`, () => {
  // Separate process observes the original uncaught exception without teaching
  // the production process or node:test to swallow global failures.
  const child = spawnSync(process.execPath, ['--input-type=module', '-e', `
    import http from 'node:http';
    import { mock } from 'node:test';
    import { createLocalAuthorReviewer } from './scripts/s1-feedback/local-author-review.mjs';
    import { ENUMS } from './scripts/s1-feedback/feedback.mjs';
    // Freeze only periodic polling so load cannot consume the numbered getter
    // read before the request reaches the intended boundary. Deadline stays real.
    mock.timers.enable({ apis: ['setInterval'] });
    const controller = new AbortController();
    let reads = 0, uncaught = null, ready, bodyDelivered = false;
    process.once('uncaughtException', (error) => { uncaught = error.name; });
    const opened = new Promise((resolve) => { ready = resolve; });
    const pending = createLocalAuthorReviewer({ onReady: ready })({
      view: { target: 'SYNTHETIC target', context: null, get material() { if (++reads === ${trigger}) ${action}; return 'SYNTHETIC_PRIVATE_BODY'; },
        get reply() { return 'SYNTHETIC_PRIVATE_REPLY'; } },
      signal: controller.signal, actualSource: 'endpoint', deadline: Date.now() + 1000,
      choices: { outcome: ['accepted', 'light_edit', 'heavy_edit', 'rejected', 'abandoned', 'no_feedback', 'context_insufficient'],
        content_acceptable: ['yes', 'no', 'unassessed'], severe_error: ENUMS.severe_error },
    });
    const url = new URL((await opened) + '/snapshot');
    await new Promise((resolve) => {
      const req = http.request(url, { method: 'POST', headers: { Origin: url.origin, 'Content-Type': 'application/json' } }, (res) => {
        res.on('data', (part) => { bodyDelivered ||= part.toString().includes('SYNTHETIC_PRIVATE'); }); res.on('end', resolve);
      });
      req.on('error', resolve); req.end('{}');
    });
    const settledWithoutRating = (await pending) === null;
    console.log(JSON.stringify({ reads, uncaught, settledWithoutRating, bodyDelivered }));
  `], { encoding: 'utf8', timeout: 5000 });
  assert.equal(child.status, 0, child.stderr || String(child.error));
  const result = JSON.parse(child.stdout.trim());
  assert.equal(result.reads, trigger, 'must reach the specified getter boundary');
  assert.equal(result.uncaught, null);
  assert.equal(result.settledWithoutRating, true);
  assert.equal(result.bodyDelivered, false);
});
}

test('the synthetic CLI remains interactive then emits sanitized metadata only', async () => {
  const child = spawn(process.execPath, ['scripts/s1-feedback/t3-author-preview.mjs', '--synthetic'], { stdio: ['ignore', 'pipe', 'pipe'] });
  let stdout = '', stderr = '', submitted;
  const close = new Promise((resolve, reject) => {
    child.on('error', reject); child.on('close', (code) => resolve(code));
    child.stderr.setEncoding('utf8'); child.stderr.on('data', (part) => { stderr += part; });
    child.stdout.setEncoding('utf8'); child.stdout.on('data', (part) => {
      stdout += part;
      if (!submitted && stdout.includes('\n')) {
        const info = JSON.parse(stdout.split('\n')[0]);
        submitted = (async () => {
          assert.equal(info.synthetic_only, true); assert.equal(info.human_assessment, false);
          await request(info.review_url, '/snapshot');
          await request(info.review_url, '/answer', { body: JSON.stringify(answer) });
        })();
      }
    });
  });
  const timeout = setTimeout(() => child.kill(), 5000);
  try {
    assert.equal(await close, 0); await submitted; assert.equal(stderr, '');
    const lines = stdout.trim().split('\n').map((line) => JSON.parse(line));
    assert.equal(lines.length, 2); assert.equal(lines[1].outcome, 'accepted');
    assert.equal(lines[1].actual_source, 'endpoint'); assert.equal(lines[1].human_assessment, false);
    assert.equal(lines[1].result_state, 'evaluated_and_cleared');
    assert.equal(lines[1].ready_for_next, true);
    assert.ok(!stdout.includes('【合成材料】')); assert.ok(!stdout.includes('【合成回复】'));
    assert.deepEqual(Object.keys(lines[1]).sort(), ['synthetic_only', 'human_assessment', 'execution', 'execution_reason', 'review_reason',
      'actual_source', 'outcome', 'content_acceptable', 'severe_error', 'cleanup', 'result_state', 'stop_reason', 'ready_for_next', 'diagnostic_code', 'http_status'].sort());
  } finally { clearTimeout(timeout); if (child.exitCode === null) child.kill(); }
});
