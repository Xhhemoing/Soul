import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

test('online refresh preserves expanded page and expiry blocks stale events', async () => {
  const source=fs.readFileSync(new URL('./online_source.py',import.meta.url),'utf8');
  const shell=source.match(/SHELL = r'''([\s\S]*?)'''/)[1];
  const script=shell.match(/<script nonce="NONCE">([\s\S]*?)<\/script>/)[1];
  class Element {
    constructor(tag){this.tag=tag;this.children=[];this.events={};this.textContent='';this.open=false;}
    append(n){this.children.push(n);} replaceChildren(){this.children=[];}
    addEventListener(name,f){this.events[name]=f;}
  }
  const root=new Element('main');const timers=[];
  const rows=Array.from({length:201},(_,i)=>({row:i+1,status:'plain_text',direct_text:'SYNTH_'+i,cached_text:null,storage_reason:'blob_decoded'}));
  const ctx=vm.createContext({document:{getElementById:()=>root,createElement:t=>new Element(t),addEventListener(){}},
    window:{addEventListener(){}},Date,Math,Number,setTimeout:(fn,ms)=>timers.push({fn,ms}),
    fetch:async()=>({ok:true,json:async()=>({remaining_ms:20000,bundle:{summary:{},source_rows_preview:rows}})})});
  vm.runInContext(script,ctx);await new Promise(setImmediate);
  const all=n=>[n,...n.children.flatMap(all)];
  let details=all(root).find(n=>n.tag==='details');details.open=true;details.events.toggle();
  all(root).find(n=>n.textContent==='下一页').events.click();
  assert.equal(all(root).filter(n=>n.tag==='pre')[0].textContent,'SYNTH_100');
  await vm.runInContext('load()',ctx);
  details=all(root).find(n=>n.tag==='details');
  assert.equal(details.open,true);
  assert.equal(all(root).filter(n=>n.tag==='pre')[0].textContent,'SYNTH_100');
  const next=all(root).find(n=>n.textContent==='下一页');
  vm.runInContext('clearPage()',ctx);next.events.click();details.events.toggle();
  assert.equal(all(root).filter(n=>n.tag==='pre').length,0);
});

test('quote projections keep their source label and clear with the page', async () => {
  const source=fs.readFileSync(new URL('./online_source.py',import.meta.url),'utf8');
  const script=source.match(/SHELL = r'''([\s\S]*?)'''/)[1].match(/<script nonce="NONCE">([\s\S]*?)<\/script>/)[1];
  class Element {
    constructor(tag){this.tag=tag;this.children=[];this.events={};this.textContent='';this.open=false;}
    append(n){this.children.push(n);} replaceChildren(){this.children=[];}
    addEventListener(name,f){this.events[name]=f;}
    set innerHTML(_){throw Error('HTML must not be interpreted');}
  }
  const root=new Element('main');
  const bundle={summary:{},quote_projection:{state:'available',matched_rows:2},
    source_rows_preview:[{row:1,status:'primary_body_missing',direct_text:null,cached_text:null,
      quoted_text:'<b>WINDOW QUOTE</b>',quote_reason:'matched_quote_projection',storage_reason:'storage_null'}],
    historical_quote_previews:[{row:1,quoted_text:'HISTORICAL QUOTE',quote_reason:'matched_quote_projection'}]};
  const ctx=vm.createContext({document:{getElementById:()=>root,createElement:t=>new Element(t),addEventListener(){}},
    window:{addEventListener(){}},Date,Math,Number,setTimeout(){},
    fetch:async()=>({ok:true,json:async()=>({remaining_ms:20000,bundle})})});
  vm.runInContext(script,ctx);await new Promise(setImmediate);
  const all=n=>[n,...n.children.flatMap(all)];
  for(const detail of all(root).filter(n=>n.tag==='details')){detail.open=true;detail.events.toggle?.();}
  const text=all(root).map(n=>n.textContent).join('\n');
  assert.ok(text.includes('<b>WINDOW QUOTE</b>'));
  assert.ok(text.includes('HISTORICAL QUOTE'));
  assert.ok(text.includes('主正文仍缺失'));
  vm.runInContext('clearPage()',ctx);
  assert.equal(all(root).filter(n=>n.tag==='pre').length,0);
});
