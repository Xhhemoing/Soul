import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

test('online R4 page labels its fixed source without refreshing or changing qualification', async () => {
  const source=fs.readFileSync('E:/SoulFeedback/tools/s1-replay-intake/candidate_preview.py','utf8');
  const script=source.match(/<script nonce="NONCE">([\s\S]*?)<\/script>/)[1];
  const all=n=>[n,...n.children.flatMap(all)];
  for(const online of [false,true]) {
    const root={children:[],replaceChildren(){this.children=[];},append(n){this.children.push(n);}};
    const timers=[];let requests=0;
    const bundle={summary:{window_rows:8,owner_rows:1,structure_candidates:1,qualified_candidates:0,
      excluded_candidates:1,context_incomplete_candidates:0,human_reviewed:0,exclusions:{missing_text:1}},
      candidates:[{case_id:'Q01',eligible:false,reason:'MISSING_TEXT',warnings:[],context:[],
        target:{speaker:'发言者1',text:'SYNTHETIC_TARGET'},reference:{speaker:'本人',text:null}}]};
    if(online)Object.assign(bundle,{source_state:'online_committed',qualification_state:'completed',observed_at:'2026-10-24T00:00:00+00:00'});
    vm.runInNewContext(script,{document:{getElementById:()=>root,createElement:tag=>({tag,children:[],textContent:'',append(n){this.children.push(n);},addEventListener(){}}),addEventListener(){}},
      window:{addEventListener(){}},Date,Number,setTimeout:(fn,ms)=>timers.push({fn,ms}),
      fetch:async()=>{requests++;return {ok:true,json:async()=>({remaining_ms:20000,bundle})};}});
    await new Promise(setImmediate);
    const text=all(root).map(n=>n.textContent||'').join('');
    assert.equal(text.includes('在线来源 · 固定选材预览'),online);
    assert.equal(text.includes('本页不自动刷新，Q编号对应本次准备的材料'),online);
    assert.equal(text.includes('2026-10-24T00:00:00+00:00'),online);
    assert.match(text,/符合自动条件 0/);
    assert.match(text,/Q01/);
    assert.equal(requests,1);
    assert.equal(timers.length,1);
    timers[0].fn();
    assert(!all(root).some(n=>n.textContent==='SYNTHETIC_TARGET'));
  }
});
