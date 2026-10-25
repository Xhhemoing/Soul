import { createServer } from 'node:http';
import { randomBytes, randomInt } from 'node:crypto';
import { ENUMS } from './feedback.mjs';

const OUTCOMES = ['accepted', 'light_edit', 'heavy_edit', 'rejected', 'abandoned', 'no_feedback', 'context_insufficient'];
const KEYS = ['outcome', 'content_acceptable', 'severe_error'];
const object = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
const same = (a, b) => Array.isArray(a) && a.length === b.length && a.every((value, i) => value === b[i]);

// The shell never contains material. Body-bearing data is fetched once, only
// after this capability page runs. No storage, text editing, or remote assets.
function client() {
  const base = location.pathname;
  const content = document.getElementById('content');
  const status = document.getElementById('status');
  let active = true, heartbeat, expiry;
  const post = (path, data = {}, keepalive = false) => fetch(base + path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data), cache: 'no-store', credentials: 'omit', keepalive,
  });
  function clear(message = '本次评阅已关闭，材料和回复已从页面移除。') {
    if (!active) return;
    active = false;
    clearTimeout(heartbeat); clearTimeout(expiry);
    content.replaceChildren(); status.textContent = message;
  }
  function close() {
    if (!active) return;
    clear(); void post('/close', {}, true).catch(() => {});
  }
  addEventListener('pagehide', close);
  addEventListener('beforeunload', close);
  document.addEventListener('visibilitychange', () => { if (document.hidden) close(); });
  addEventListener('pageshow', (event) => { if (event.persisted) close(); });
  const labels = {
    accepted: '可直接采用', light_edit: '需少量修改', heavy_edit: '需大量修改', rejected: '不可采用',
    abandoned: '放弃本次起草', no_feedback: '跳过评价', yes: '是', no: '否', unassessed: '未评',
    not_applicable: '不适用（模板来源）', none: '无严重错误', fact_error: '事实错误',
    commitment_or_boundary_reversal: '承诺或边界反转', relationship_error: '关系判断错误', privacy: '隐私问题',
  };
  const element = (tag, text) => { const node = document.createElement(tag); if (text) node.textContent = text; return node; };
  function select(form, name, label, values) {
    const wrap = element('label', label);
    const field = element('select'); field.name = name; field.required = true;
    if (name === 'outcome') { const empty = element('option', '请选择'); empty.value = ''; field.append(empty); }
    for (const value of values) { const option = element('option', labels[value]); option.value = value; field.append(option); }
    if (values.includes('unassessed')) field.value = 'unassessed';
    wrap.append(field); form.append(wrap); return field;
  }
  async function watch() {
    try {
      const response = await post('/status');
      if (!response.ok) throw Error();
      if (active) heartbeat = setTimeout(watch, 400);
    } catch { clear('连接已结束，材料和回复已从页面移除。'); }
  }
  (async () => {
    let data;
    try {
      const response = await post('/snapshot');
      if (!response.ok) throw Error();
      data = await response.json();
      if (!active || document.hidden || Date.now() >= data.deadline) { close(); return; }
      content.append(element('p', '请根据待回目标和前文，判断本次回复是否可用；本页不会发送到QQ。'));
      content.append(element('h2', '待回复的目标'), element('strong', data.context?.targetSpeaker ?? '待回消息'), element('pre', data.target));
      content.append(element('h2', '本机核对前文'));
      content.append(element('p', '以下前文只供本机评阅，未作为本次模型输入。'));
      if (data.context === null) {
        content.append(element('p', '未提供上下文；无法判断时可选择“材料不足，无法评价”。'));
      } else {
        const messages = element('ol');
        for (const message of data.context.messages) {
          const row = element('li');
          row.append(element('strong', message.speaker), element('pre', message.text === null ? '【文字缺失】' : message.text));
          messages.append(row);
        }
        content.append(messages);
        if (!data.context.messages.length) content.append(element('p', '本次没有提供前文消息。'));
        if (data.context.incomplete) content.append(element('p', '前文存在缺段或不完整，请结合已显示材料判断；无法判断时可选择“材料不足，无法评价”。'));
      }
      const details = element('details'); details.append(element('summary', data.actualSource === 'endpoint'
        ? '模型实际收到的材料（展开查看）' : '本次已准备的材料（展开查看）'));
      details.append(element('pre', data.material)); content.append(details);
      content.append(element('h2', '本次回复'), element('pre', data.reply));
      content.append(element('p', '实际来源：' + (data.actualSource === 'endpoint' ? '端点生成（只读）' : '模板回退（只读）')));
      const form = element('form'); form.autocomplete = 'off';
      form.append(element('p', '轻改：保留事实和立场，只调少量措辞；重写：核心内容或结构需明显改动；不可采用：这次不使用。诊断可不填，材料不足请直接选择“材料不足，无法评价”。'));
      let outcome = '';
      const outcomeChoices = element('fieldset'); outcomeChoices.append(element('legend', '采用情况'));
      const outcomeButtons = [];
      const selectedOutcome = element('p', '请选择采用情况');
      for (const value of data.choices.outcome.filter((v) => !['no_feedback', 'context_insufficient'].includes(v))) {
        const button = element('button', labels[value]); button.type = 'button'; button.name = 'outcome'; button.value = value;
        button.ariaPressed = 'false';
        button.addEventListener('click', () => {
          outcome = value; selectedOutcome.textContent = '已选择：' + labels[value];
          for (const choice of outcomeButtons) choice.ariaPressed = String(choice.value === value);
          submit.disabled = false;
        });
        outcomeButtons.push(button); outcomeChoices.append(button);
      }
      form.append(outcomeChoices, selectedOutcome);
      const diagnostics = element('details'); diagnostics.append(element('summary', '可选诊断'));
      const acceptable = select(diagnostics, 'content_acceptable', '内容是否可接受', data.choices.content_acceptable);
      if (data.actualSource === 'template') acceptable.value = 'not_applicable';
      if (data.actualSource === 'template') acceptable.disabled = true;
      const severe = select(diagnostics, 'severe_error', '严重错误', data.choices.severe_error);
      form.append(diagnostics);
      const submit = element('button', '提交评价'); submit.type = 'submit'; submit.disabled = true; form.append(submit);
      const skip = element('button', '跳过评价并清除'); skip.type = 'button'; form.append(skip);
      const insufficient = element('button', '材料不足，无法评价'); insufficient.type = 'button'; form.append(insufficient);
      const insufficientAnswer = { outcome: 'context_insufficient', content_acceptable: data.actualSource === 'template' ? 'not_applicable' : 'unassessed', severe_error: 'unassessed' };
      form.addEventListener('submit', async (event) => {
        event.preventDefault(); if (!active || !outcome) return;
        const answer = { outcome, content_acceptable: acceptable.value, severe_error: severe.value };
        clear();
        try { await post('/answer', answer); } catch { /* Never retry an uncertain submission. */ }
      });
      skip.addEventListener('click', () => { if (active) { clear(); void post('/skip').catch(() => {}); } });
      insufficient.addEventListener('click', () => {
        if (!active) return;
        clear(); void post('/answer', insufficientAnswer).catch(() => {});
      });
      content.append(form);
      status.textContent = '仅评价当前结果；不记录正文、修改比例、用时或风格推断。切换或隐藏窗口会关闭本次评阅。';
      expiry = setTimeout(close, Math.max(0, data.deadline - Date.now()));
      heartbeat = setTimeout(watch, 400);
    } catch { clear('本次材料不可用或已过期。'); void post('/close').catch(() => {}); }
    finally { data = null; }
  })();
}

function shell(nonce) {
  return `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="referrer" content="no-referrer">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Soul · 单次作者评阅</title>
<style nonce="${nonce}">body{font:16px/1.6 system-ui,sans-serif;color:#172b35;background:#f3f6f7;margin:0}main{max-width:850px;margin:32px auto;padding:28px;background:white;border-radius:12px}h1{margin:0;font-size:24px}h2{font-size:19px}pre{white-space:pre-wrap;overflow-wrap:anywhere;padding:16px;background:#edf3f5;border-radius:7px;font:inherit}summary{cursor:pointer;font-weight:600}label{display:block;margin:16px 0}select{display:block;width:100%;padding:9px;font:inherit}button{font:inherit;padding:10px 16px;margin:12px 12px 0 0;cursor:pointer}button[aria-pressed=true]{background:#172b35;color:white}button:disabled{cursor:default;opacity:.55}fieldset{border:1px solid #c8d4da;border-radius:7px;padding:12px}#status{color:#50616b}</style>
<main><h1>单次作者评阅</h1><p id="status">正在读取当前结果…</p><div id="content"></div></main>
<script nonce="${nonce}">(${client.toString()})();</script></html>`;
}

/** One loopback capability, one held result, fixed fields, no persistence.
 * onReady receives a capability URL; only a trusted local caller may open it.
 * The caller owns the original lease and must abort when its source is invalid.
 * Releasing references and clearing DOM are not secure memory erasure.
 */
export function createLocalAuthorReviewer({ onReady }) {
  if (typeof onReady !== 'function') throw Error('INVALID_LOCAL_REVIEW_OPTIONS');
  let used = false;
  return async function review({ view, signal, choices, actualSource, deadline }) {
    const contentChoices = actualSource === 'template' ? ['not_applicable'] : ['yes', 'no', 'unassessed'];
    if (used || !['endpoint', 'template'].includes(actualSource) || !view || !signal
      || typeof signal.addEventListener !== 'function' || !Number.isFinite(deadline)
      || deadline > Date.now() + 20 * 60_000 || !object(choices)
      || !same(choices.outcome, OUTCOMES) || !same(choices.content_acceptable, contentChoices)
      || !same(choices.severe_error, ENUMS.severe_error)) throw Error('INVALID_LOCAL_REVIEW_INPUT');
    used = true;
    if (signal.aborted || deadline <= Date.now()) return null;
    const token = '/' + randomBytes(24).toString('hex');
    const nonce = randomBytes(18).toString('base64');
    let active = true, shown = false, lastSeen = 0, host, origin, timer, settle;
    const sockets = new Set();
    const done = new Promise((resolve) => { settle = resolve; });
    const finish = (answer = null) => {
      if (!active) return;
      active = false; view = null; choices = null;
      clearInterval(timer); signal.removeEventListener('abort', abort);
      server.close();
      for (const socket of sockets) socket.destroy();
      sockets.clear(); settle(answer);
    };
    const abort = () => finish();
    const live = () => {
      try {
        if (!active || signal.aborted || Date.now() >= deadline
          || typeof view?.material !== 'string' || typeof view?.reply !== 'string'
          || typeof view?.target !== 'string') { finish(); return false; }
        return true;
      } catch { finish(); return false; }
    };
    const send = (res, status, value = null, type = 'application/json; charset=utf-8') => {
      res.writeHead(status, { 'Content-Type': type, 'Cache-Control': 'no-store', Pragma: 'no-cache',
        'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff',
        'Content-Security-Policy': `default-src 'none'; script-src 'nonce-${nonce}'; style-src 'nonce-${nonce}'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`,
        Connection: 'close' });
      res.end(value === null ? '' : (typeof value === 'string' ? value : JSON.stringify(value)));
    };
    const server = createServer((req, res) => {
      if (!live()) { req.destroy(); return; }
      if (req.headers.host !== host) { send(res, 403); return; }
      const path = req.url;
      if (![token, ...['/snapshot', '/status', '/answer', '/skip', '/close'].map((p) => token + p)].includes(path)) { send(res, 404); return; }
      if (path === token && req.method === 'GET') { send(res, 200, shell(nonce), 'text/html; charset=utf-8'); return; }
      if (req.method !== 'POST' || path === token) { send(res, 405); return; }
      if (req.headers.origin !== origin) { send(res, 403); return; }
      if (!/^application\/json(?:;\s*charset=utf-8)?$/i.test(req.headers['content-type'] ?? '')) { send(res, 415); return; }
      let chunks = [], bytes = 0, rejected = false;
      req.on('data', (chunk) => {
        bytes += chunk.length;
        if (bytes > 2048) { rejected = true; chunks = []; if (!res.headersSent) send(res, 413); }
        else if (!rejected) chunks.push(chunk);
      });
      req.on('aborted', () => { chunks = []; if (shown) finish(); });
      req.on('error', () => { chunks = []; });
      req.on('end', () => {
        if (rejected || !live()) { chunks = []; return; }
        let value;
        try { value = JSON.parse(Buffer.concat(chunks).toString('utf8')); }
        catch { send(res, 400); return; }
        finally { chunks = []; }
        if (!object(value)) { send(res, 400); return; }
        if (path !== token + '/answer' && Object.keys(value).length) { send(res, 400); return; }
        if (path === token + '/snapshot') {
          if (shown) { send(res, 409); return; }
          try {
            // Either getter can synchronously revoke the parent lease. Keep a
            // local view reference, read once, and recheck before sending body.
            const currentView = view;
            const material = currentView.material, reply = currentView.reply, target = currentView.target, context = currentView.context;
            if (!active || signal.aborted || Date.now() >= deadline
              || typeof material !== 'string' || typeof reply !== 'string' || typeof target !== 'string') { finish(); return; }
            shown = true; lastSeen = Date.now();
            send(res, 200, { target, context, material, reply, choices, actualSource, deadline });
          } catch { finish(); }
          return;
        }
        if (path === token + '/status') { lastSeen = Date.now(); send(res, 200); return; }
        if (path === token + '/answer') {
          if (!shown) { send(res, 409); return; }
          if (Object.keys(value).length !== 3 || !KEYS.every((key) => Object.hasOwn(value, key))
            || !OUTCOMES.includes(value.outcome) || !contentChoices.includes(value.content_acceptable)
            || !ENUMS.severe_error.includes(value.severe_error)
            || (['no_feedback', 'context_insufficient'].includes(value.outcome) && (value.severe_error !== 'unassessed'
              || value.content_acceptable !== (actualSource === 'template' ? 'not_applicable' : 'unassessed')))) { send(res, 400); return; }
          const answer = Object.fromEntries(KEYS.map((key) => [key, value[key]]));
          res.once('finish', () => finish(answer)); send(res, 200); return;
        }
        res.once('finish', () => finish()); send(res, 200);
      });
    });
    server.on('connection', (socket) => { sockets.add(socket); socket.on('close', () => sockets.delete(socket)); });
    server.on('clientError', (_error, socket) => socket.destroy());
    let listenAttempts = 0;
    const listen = () => {
      if (!live()) return;
      listenAttempts++;
      // Stay above browser-blocked service ports. Never extend the source lease.
      try { server.listen(randomInt(49152, 65536), '127.0.0.1'); }
      catch { finish(); }
    };
    server.on('error', (error) => {
      if (error.code === 'EADDRINUSE' && listenAttempts < 8) listen();
      else finish();
    });
    server.requestTimeout = 3000; server.headersTimeout = 3000;
    signal.addEventListener('abort', abort, { once: true });
    timer = setInterval(() => { if (live() && shown && Date.now() - lastSeen > 2500) finish(); }, 50);
    server.once('listening', () => {
      if (!live()) return;
      host = `127.0.0.1:${server.address().port}`; origin = `http://${host}`;
      try { Promise.resolve(onReady(origin + token)).catch(() => finish()); }
      catch { finish(); }
    });
    listen();
    return done;
  };
}
