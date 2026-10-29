import assert from "node:assert/strict";
import { test } from "node:test";
import { createServer, request as rawRequest } from "node:http";
import { mkdtemp, readFile, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { Script, createContext } from "node:vm";
import { createReviewer, projectCandidate, readBundle, type ReviewBundle } from "../b-group-review.ts";
import { reviewPage } from "../b-review-page.ts";
function bundle(): ReviewBundle {
  return { group:"B",synthetic:true,source_kind:"legacy_group",candidate_count:2,
    exclusions:{invalid_time:0,missing_body:0,unavailable_body:0,same_second:0,not_adjacent_owner:0,outside_window:0,reference_length:0,duplicate:0,limit:0},
    redaction:{method:"soul_policy_identifiers",known_name_count:0,known_account_count:0,unavailable_label_count:0,unknown_identifiers_may_remain:true,text_kind:"identifier_redacted_local_text"},notice:"合成视觉样本，不是真实聊天",
    candidates:[1,2].map((index)=>({id:'b-0'+index,target:{event_id:'target-'+index,occurred_at:'2026-10-26T12:02:00Z',speaker:'群友 '+index,text:'明天下午三点见面可以吗？合成样本 '+index},context:[{event_id:'context-'+index,occurred_at:'2026-10-26T12:01:00Z',speaker:'我',role:'owner' as const,text:'我明天下午有空，我们可以再确认具体时间。'}],reference:{event_id:'reference-'+index,occurred_at:'2026-10-26T12:03:00Z',speaker:'我',text:'PRIVATE_REFERENCE_'+index},reply_target_verified:false,source_continuity_verified:false,one_to_one_verified:false})) };
}
const auth=(viewer:{url:string;origin:string})=>({Authorization:'Bearer '+new URL(viewer.url).hash.slice(1),Origin:viewer.origin,'Content-Type':'application/json'});
const post=(viewer:{url:string;origin:string},path:string,body:unknown={},headers:Record<string,string>=auth(viewer))=>fetch(viewer.origin+path,{method:'POST',headers,body:JSON.stringify(body)});
async function fakeHost(onResult?: () => void, faults: { lostStart?: boolean; firstStatusFails?: boolean; template?: boolean; degraded?: boolean; bodySlot?: boolean; chinesePlaceholder?: boolean } = {}) {
  const calls:{path:string;body:any}[]=[];let operation:any;let cancellationPolls=0;let statusFailed=false;
  const server=createServer(async(req,res)=>{let raw='';for await(const chunk of req)raw+=chunk;const body=raw?JSON.parse(raw):undefined;const path=req.url!;calls.push({path,body});assert.equal(req.headers.authorization,'Bearer PRIVATE_HOST_TOKEN');let value:any;
    if(path==='/v1/review/info')value={purpose:'author_review',synthetic_only:false,mode:'fake',endpoint:{origin:'https://synthetic.invalid',model:'fake-only'}};
    else if(path==='/v1/review/draft/prepare')value={preparation_id:'private-preparation',plan_hash:'private-plan',origin:'https://synthetic.invalid',model:'fake-only',body_preview:body.pasted};
    else if(path==='/v1/review/draft/start'){operation={operation_id:body.operation_id,state:'running',physical_running:true,result_available:false};if(faults.lostStart){req.socket.destroy();return;}value=operation;}
    else if(path.endsWith('/cancel')){operation.state='cancelled';operation.result_available=false;value=operation;}
    else if(path.endsWith('/result')){if(operation.state==='cancelled'){res.writeHead(409,{'Content-Type':'application/json'});res.end(JSON.stringify({reason_code:'DRAFT_CANCELLED',explanation:'本次起草已撤回。'}));return;}onResult?.();value={draft:{text:faults.chinesePlaceholder?'（这里写你要说的内容）':faults.bodySlot?'BODY_SLOT':'可以，明天下午三点见，地点我们再确认一下。',source:faults.template?'tone_template':'user_endpoint',delivery:false,degraded:faults.degraded?'reply_empty':null},usage:{prompt_tokens:4300,completion_tokens:20,cached_tokens:4200},cost:null};}
    else if(path.includes('/operations/')){if(faults.firstStatusFails&&!statusFailed){statusFailed=true;req.socket.destroy();return;}if(operation.state==='cancelled'&&cancellationPolls++<1)value=operation;else{operation.physical_running=false;if(operation.state==='running'){operation.state='completed';operation.result_available=true;}value=operation;}}
    else if(path==='/v1/review/draft/discard')value=true;else{res.writeHead(404);res.end();return;}
    res.writeHead(200,{'Content-Type':'application/json'});res.end(JSON.stringify(value));});
  await new Promise<void>(resolve=>server.listen(0,'127.0.0.1',resolve));const directory=await mkdtemp(join(tmpdir(),'b-review-host-'));const credentials=join(directory,'private.json');await writeFile(credentials,JSON.stringify({endpoint:'http://127.0.0.1:'+(server.address() as any).port,token:'PRIVATE_HOST_TOKEN'}),'utf8');
  return {calls,credentials,close:()=>new Promise<void>(resolve=>server.close(()=>resolve()))};
}
const preparation={candidate_id:'b-01',mode:'context_target',names_to_hide:[],accounts_to_hide:[],third_party_original_confirmed:true,identifiers_reviewed:true};
test('全局reference与未来不进任何投影，匿名speaker保留，未知不伪造同人',async()=>{
  const data=bundle();data.candidates[1].context.push({...data.candidates[0].reference,role:'owner'});
  for(const row of data.candidates){const projection=JSON.stringify(projectCandidate(data,row.id,'context_target'));assert.ok(projection.includes(row.target.speaker!));for(const ref of data.candidates.map(row=>row.reference))assert.ok(!projection.includes(ref.text)&&!projection.includes(ref.event_id));}
  async function* serialized(){yield JSON.stringify(data);}await assert.rejects(readBundle(serialized()),/INVALID_BUNDLE/);
  const unknown=bundle();delete unknown.candidates[0].target.speaker;assert.match(projectCandidate(unknown,'b-01','target_only').target,/群友（身份未核实）/);
});
test('无凭据为真实未生成；评分不代表生成且receipt无正文；旧路径不覆盖',async()=>{
  const directory=await mkdtemp(join(tmpdir(),'b-review-score-'));const receipt=join(directory,'scores.json');const viewer=await createReviewer(bundle(),{receiptPath:receipt});
  const state=await(await post(viewer,'/api/generation/status')).json();assert.equal(state.reason,'尚未生成：本机凭据未就绪');assert.equal(state.result,null);
  assert.equal((await post(viewer,'/api/generation/prepare',preparation)).status,409);
  assert.equal((await post(viewer,'/api/rating',{candidate_id:'b-01',rating:'可直接用'})).status,409);const scored=await(await post(viewer,'/api/rating',{candidate_id:'b-01',rating:'未生成'})).json();assert.equal(scored.ratings[0].generated,false);assert.equal(scored.ratings[0].quality_eligible,false);
  await viewer.close();const saved=await readFile(receipt,'utf8');assert.ok(!saved.includes('PRIVATE_REFERENCE')&&!saved.includes('明天下午'));assert.equal(JSON.parse(saved).ratings[0].generated,false);
  await assert.rejects(createReviewer(bundle(),{receiptPath:receipt}),/OUTPUT_ALREADY_EXISTS/);
});
test('真实HTTP边界、nonce CSP、QQ布局与脚本语法；cap/正文不在HTML',async()=>{
  const viewer=await createReviewer(bundle());try{const r=await fetch(viewer.origin);const html=await r.text();assert.equal(r.status,200);assert.match(r.headers.get('content-security-policy')!,/default-src 'none'/);assert.match(r.headers.get('content-security-policy')!,/connect-src 'self'/);assert.ok(!html.includes(new URL(viewer.url).hash.slice(1)));assert.ok(!html.includes('PRIVATE_REFERENCE_1'));assert.ok(!html.includes('innerHTML'));assert.match(html,/grid-template-columns:260px/);assert.match(html,/prefers-reduced-motion/);assert.match(html,/预览本条外发内容/);assert.match(html,/<strong>本次已脱敏用户材料预览<\/strong>/);assert.match(html,/未登记的姓名、昵称、机构、街道地址可能残留。请完整核对；发现不想提供的信息，请先取消。/);assert.match(html,/批准本条并生成/);assert.doesNotThrow(()=>new Script(html.match(/<script[^>]*>([\s\S]*?)<\/script>/)![1]));assert.equal((await post(viewer,'/api/bundle',{}, {Origin:viewer.origin})).status,401);assert.equal((await post(viewer,'/api/bundle',{}, {...auth(viewer),Origin:'https://evil.invalid'})).status,403);
    const hostStatus=await new Promise<number>((resolve,reject)=>{const req=rawRequest(viewer.origin+'/api/bundle',{method:'POST',headers:{...auth(viewer),Host:'localhost:'+new URL(viewer.origin).port}},res=>{res.resume();res.on('end',()=>resolve(res.statusCode!));});req.on('error',reject);req.end('{}');});assert.equal(hostStatus,403);
  }finally{await viewer.close();}
});
test('人类prepare和一次approve真实HTTP链，浏览器不拿hostBearer，无reference，usage保留',async()=>{
  const host=await fakeHost();const viewer=await createReviewer(bundle(),{generationCredentialsPath:host.credentials,verifyFreshness:async()=>true});
  try{assert.equal((await post(viewer,'/api/generation/prepare',{...preparation,third_party_original_confirmed:false})).status,409);const prepared=await(await post(viewer,'/api/generation/prepare',preparation)).json();assert.equal(prepared.phase,'awaiting_approval');assert.ok(prepared.plan.body_preview.includes('群友 1'));assert.ok(!JSON.stringify(prepared).includes('PRIVATE_HOST_TOKEN'));assert.equal(host.calls.filter(row=>row.path.endsWith('/start')).length,0);for(const row of host.calls.filter(row=>row.path.endsWith('/prepare')))for(const forbidden of ['PRIVATE_REFERENCE','target-1','reference-1','context-1'])assert.ok(!row.body.pasted.includes(forbidden));
    assert.equal((await post(viewer,'/api/generation/approve',{revision:prepared.revision})).status,200);assert.equal((await post(viewer,'/api/generation/approve',{revision:prepared.revision})).status,409);const done=await(await post(viewer,'/api/generation/status')).json();assert.equal(done.phase,'generated');assert.equal(done.result.actual_source,'user_endpoint');assert.equal(done.result.usage.prompt_tokens,4300);assert.equal(done.result.usage.cached_tokens,4200);const rated=await(await post(viewer,'/api/rating',{candidate_id:'b-01',rating:'轻改'})).json();assert.equal(rated.ratings[0].actual_source,'user_endpoint');assert.equal(rated.ratings[0].host_mode,'fake');assert.equal(rated.ratings[0].quality_eligible,false);assert.equal(rated.ratings[0].material_mode,'context_target');assert.equal(rated.ratings[0].operation_id,done.result.operation_id);assert.equal(rated.ratings[0].usage.prompt_tokens,4300);assert.equal(host.calls.filter(row=>row.path.endsWith('/start')).length,1);
  }finally{await viewer.close();await host.close();}
});
test('source失效与编辑撤旧plan；取消必须等physicalsettle，旧result不恢复',async()=>{
  const host=await fakeHost();let fresh=true;const viewer=await createReviewer(bundle(),{generationCredentialsPath:host.credentials,verifyFreshness:async()=>fresh});
  try{let prepared=await(await post(viewer,'/api/generation/prepare',preparation)).json();fresh=false;assert.equal((await post(viewer,'/api/generation/approve',{revision:prepared.revision})).status,409);assert.equal(host.calls.filter(row=>row.path.endsWith('/start')).length,0);fresh=true;prepared=await(await post(viewer,'/api/generation/prepare',preparation)).json();await post(viewer,'/api/generation/invalidate');assert.equal((await post(viewer,'/api/generation/approve',{revision:prepared.revision})).status,409);
    prepared=await(await post(viewer,'/api/generation/prepare',preparation)).json();await post(viewer,'/api/generation/approve',{revision:prepared.revision});const cancelled=await(await post(viewer,'/api/generation/invalidate')).json();assert.equal(cancelled.operation.physical_running,true);let state=await(await post(viewer,'/api/generation/status')).json();assert.equal(state.phase,'settling');state=await(await post(viewer,'/api/generation/status')).json();assert.equal(state.phase,'cancelled');assert.equal(state.result,null);assert.equal(host.calls.filter(row=>row.path.endsWith('/result')).length,1);
  }finally{await viewer.close();await host.close();}
});
class Element {children:Element[]=[];value='';checked=false;disabled=false;hidden=false;dataset:Record<string,string>={};className='';classList={toggle(){}};onclick?:()=>any;oninput?:()=>any;onchange?:()=>any;#text='';get textContent():string{return this.#text+this.children.map(row=>row.textContent).join('');}set textContent(value:string){this.#text=value;this.children=[];}append(...nodes:Element[]){this.children.push(...nodes);}replaceChildren(...nodes:Element[]){this.#text='';this.children=nodes;}}
test('QQ页面关闭/pagehide/TTL后迟到bundle不恢复气泡、reference或状态',async()=>{
  const html=reviewPage('synthetic-nonce',new Date(Date.now()+10000).toISOString());const source=html.match(/<script[^>]*>([\s\S]*?)<\/script>/)![1];
  for(const finish of ['close','pagehide','ttl'])for(const rejectLate of [false,true]){const ids=['samples','thread','draft','preview','approve','plan','reviewed','mode','names','accounts','preview-button','status','cancel','ratings','actual','usage','close','heading','chat-sub','count','recheck','dataset-kind','intent','intent-note'];const nodes=new Map(ids.map(id=>[id,new Element()]));nodes.get('mode')!.value='context_target';nodes.get('intent')!.value='decline';nodes.get('intent-note')!.value='SYNTHETIC_PRIVATE_CLOSURE_FACT';let resolveBundle!:(value:any)=>void,rejectBundle!:(error:Error)=>void;const pending=new Promise((resolve,reject)=>{resolveBundle=resolve;rejectBundle=reject;});const events=new Map<string,()=>void>();const timers:(()=>void)[]=[];
    new Script(source).runInContext(createContext({document:{getElementById:(id:string)=>nodes.get(id),createElement:()=>new Element()},location:{hash:'#synthetic-cap',pathname:'/'},history:{replaceState(){}},window:{addEventListener:(name:string,fn:()=>void)=>events.set(name,fn)},setTimeout:(fn:()=>void)=>{timers.push(fn);return timers.length;},clearTimeout(){},fetch:(path:string)=>path==='/api/bundle'?pending:Promise.resolve({ok:true,json:async()=>({configured:false,revision:0,phase:'idle',reason:'未配置',plan:null,operation:null,result:null,ratings:[]})})}));
    if(finish==='close')await nodes.get('close')!.onclick!();if(finish==='pagehide')events.get('pagehide')!();if(finish==='ttl'){timers[0]();await new Promise(setImmediate);}const terminal=nodes.get('status')!.textContent;if(rejectLate)rejectBundle(new Error('synthetic-late-error'));else resolveBundle({ok:true,json:async()=>bundle()});await new Promise(setImmediate);assert.equal(nodes.get('thread')!.textContent,'');assert.equal(nodes.get('samples')!.textContent,'');assert.equal(nodes.get('status')!.textContent,terminal);assert.equal(nodes.get('intent-note')!.value,'');assert.equal(nodes.get('intent')!.value,'answer_only');
  }
});
test('TTL与4MiB保持边界，metadata保留计数无正文',async()=>{const directory=await mkdtemp(join(tmpdir(),'b-review-meta-'));const path=join(directory,'control.json');const data=bundle();const viewer=await createReviewer(data,{ttlMs:30,metadataPath:path});await viewer.closed;assert.equal(data.candidates.length,0);const meta=JSON.parse(await readFile(path,'utf8'));assert.equal(meta.candidate_count,2);assert.ok(!JSON.stringify(meta).includes('PRIVATE_REFERENCE'));await assert.rejects(fetch(viewer.origin));async function* huge(){yield Buffer.alloc(4*1024*1024+1);}await assert.rejects(readBundle(huge()),/BUNDLE_TOO_LARGE/);});

test('result前后源重核失败清旧结果，迟到prepare在导航撤销后不能复活',async()=>{
  let fresh=true;const host=await fakeHost(()=>{fresh=false;});const viewer=await createReviewer(bundle(),{generationCredentialsPath:host.credentials,verifyFreshness:async()=>fresh});
  try{const prepared=await(await post(viewer,'/api/generation/prepare',preparation)).json();await post(viewer,'/api/generation/approve',{revision:prepared.revision});assert.equal((await post(viewer,'/api/generation/status')).status,409);const state=await(await post(viewer,'/api/generation/status')).json();assert.equal(state.result,null);assert.equal(state.plan,null);}finally{await viewer.close();await host.close();}
  const second=await fakeHost();let release!:(value:boolean)=>void;let entered!:()=>void;const waiting=new Promise<void>(resolve=>{entered=resolve;});let first=true;const later=await createReviewer(bundle(),{generationCredentialsPath:second.credentials,verifyFreshness:async()=>{if(first){first=false;entered();return new Promise(resolve=>{release=resolve;});}return true;}});
  try{const pending=post(later,'/api/generation/prepare',preparation);await waiting;await post(later,'/api/generation/invalidate');release(true);assert.equal((await pending).status,409);const state=await(await post(later,'/api/generation/status')).json();assert.equal(state.plan,null);assert.equal(state.result,null);assert.equal(second.calls.filter(row=>row.path.endsWith('/prepare')||row.path.endsWith('/start')).length,0);}finally{await later.close();await second.close();}
});


import { createGeneration } from "../b-review-generation.ts";
function deferred<T>() { let resolve!: (value:T)=>void; const promise=new Promise<T>(done=>{resolve=done;}); return {promise,resolve}; }
function controlledGeneration() {
  const data=bundle();let heldPlan:string|null=null;let operation:any;let serial=0;let discardGate:ReturnType<typeof deferred<void>>|null=null;let freshGate:{id:string;gate:ReturnType<typeof deferred<boolean>>}|null=null;
  const calls:string[]=[];
  const controller=createGeneration(()=>data,{async request(path:string,body?:any){calls.push(path);
    if(path.endsWith('/info'))return{purpose:'author_review',synthetic_only:false,mode:'fake',endpoint:{origin:'https://synthetic.invalid',model:'fake-only'}};
    if(path.endsWith('/prepare')){heldPlan='plan-'+(++serial);return{preparation_id:heldPlan,plan_hash:heldPlan,origin:'https://synthetic.invalid',model:'fake-only',body_preview:body.pasted};}
    if(path.endsWith('/start')){assert.equal(body.approval.preparation_id,heldPlan);heldPlan=null;operation={operation_id:body.operation_id,state:'completed',physical_running:false,result_available:true};return operation;}
    if(path.endsWith('/result'))return{draft:{text:'SYNTHETIC_GENERATED_'+serial,source:'user_endpoint',delivery:false,degraded:null},usage:null,cost:null};
    if(path.includes('/operations/'))return operation;
    if(path.endsWith('/discard')){const gate=discardGate;discardGate=null;if(gate)await gate.promise;heldPlan=null;return true;}
    throw Error('unexpected synthetic route');
  }},async(id)=>{if(freshGate?.id===id){const gate=freshGate.gate;freshGate=null;return gate.promise;}return true;});
  return{controller,calls,held:()=>heldPlan,holdDiscard:()=>{discardGate=deferred<void>();return discardGate;},holdFresh:(id:string)=>{const gate=deferred<boolean>();freshGate={id,gate};return gate;}};
}
async function cacheBoth(control:ReturnType<typeof controlledGeneration>) { for(const id of ['b-01','b-02']){const prepared=await control.controller.prepare({...preparation,candidate_id:id});await control.controller.approve({revision:prepared.revision});await control.controller.poll();} }
test('activate A等待旧discard时，新B prepare不得越过discard且批准不能被迟到清理清除',async()=>{
  const control=controlledGeneration();await cacheBoth(control);const gate=control.holdDiscard();const old=control.controller.activate({candidate_id:'b-01'});await new Promise(setImmediate);
  const preparesBefore=control.calls.filter(path=>path.endsWith('/prepare')).length;const pending=control.controller.prepare({...preparation,candidate_id:'b-02'});await new Promise(setImmediate);
  const preparesWhileDiscard=control.calls.filter(path=>path.endsWith('/prepare')).length;gate.resolve();const settled=await Promise.allSettled([old,pending]);
  assert.equal(preparesWhileDiscard,preparesBefore,'new prepare must wait for old core discard');assert.equal(settled[1].status,'fulfilled');const current=control.controller.state();assert.equal(current.phase,'awaiting_approval');assert.ok(current.plan);assert.equal(control.held(),current.plan.preparation_id);assert.equal(current.result,null);await control.controller.approve({revision:current.revision});await control.controller.poll();
});
test('A cached freshness迟到无论成功失败，都不能覆盖已完成activate B结果或状态',async()=>{
  for(const decision of [true,false]){const control=controlledGeneration();await cacheBoth(control);const gate=control.holdFresh('b-01');const old=control.controller.activate({candidate_id:'b-01'});await new Promise(setImmediate);await control.controller.activate({candidate_id:'b-02'});assert.equal(control.controller.state().result?.candidate_id,'b-02');gate.resolve(decision);await old;assert.equal(control.controller.state().result?.candidate_id,'b-02');assert.equal(control.controller.state().phase,'generated');}
});

test('A→B activate的core discard按调用次序结算，A恢复不借用B的ticket',async()=>{
  const control=controlledGeneration();await cacheBoth(control);const gate=control.holdDiscard();const a=control.controller.activate({candidate_id:'b-01'});await new Promise(setImmediate);let bFinished=false;const b=control.controller.activate({candidate_id:'b-02'}).then(value=>{bFinished=true;return value;});await new Promise(setImmediate);assert.equal(bFinished,false);gate.resolve();await Promise.all([a,b]);assert.equal(control.controller.state().result?.candidate_id,'b-02');assert.equal(control.controller.state().phase,'generated');
});

test('lost-start响应与首次status网络失败仍可查同operation结果，start绝不重发',async()=>{
  const host=await fakeHost(undefined,{lostStart:true,firstStatusFails:true});const viewer=await createReviewer(bundle(),{generationCredentialsPath:host.credentials,verifyFreshness:async()=>true});
  try{const prepared=await(await post(viewer,'/api/generation/prepare',preparation)).json();assert.equal((await post(viewer,'/api/generation/approve',{revision:prepared.revision})).status,409);assert.equal((await post(viewer,'/api/generation/status')).status,409);const recovered=await(await post(viewer,'/api/generation/status')).json();assert.equal(recovered.phase,'generated');assert.ok(recovered.result);assert.equal(host.calls.filter(row=>row.path.endsWith('/start')).length,1);}finally{await viewer.close();await host.close();}
});
test('缓存回看恢复实际生成的mode与隐藏词，不把当前B条件冒称旧A条件',async()=>{
  const host=await fakeHost();const viewer=await createReviewer(bundle(),{generationCredentialsPath:host.credentials,verifyFreshness:async()=>true});
  try{for(const [id,mode,name] of [['b-01','context_target','ALPHA'],['b-02','target_only','BETA']]){const p=await(await post(viewer,'/api/generation/prepare',{...preparation,candidate_id:id,mode,names_to_hide:[name]})).json();await post(viewer,'/api/generation/approve',{revision:p.revision});await post(viewer,'/api/generation/status');}const state=await(await post(viewer,'/api/generation/activate',{candidate_id:'b-01'})).json();assert.deepEqual(state.result.generation_conditions,{mode:'context_target',names_to_hide:['ALPHA'],accounts_to_hide:[],intent:{kind:'answer_only',note:''}});}finally{await viewer.close();await host.close();}
});
import { executableFreshness } from '../b-review-source.ts';
test('source不存在的exe仅固定错误，spawn/exit与stdout共同结算不泄露路径',async()=>{
  const root=await mkdtemp(join(tmpdir(),'b-missing-source-'));const callback=executableFreshness(join(root,'missing-source.exe'),root);await assert.rejects(callback('b-01',projectCandidate(bundle(),'b-01','context_target'),{material_mode:'context_target',target_event_id:'target-1',context_event_ids:['context-1'],reference_event_ids:['reference-1','reference-2']}),error=>error instanceof Error&&error.message==='SOURCE_RECHECK_FAILED');await new Promise(setImmediate);
});
test('生成出站阶段允许有界source核对超过5秒，入站body限制仍独立',async()=>{
  const host=await fakeHost();const viewer=await createReviewer(bundle(),{generationCredentialsPath:host.credentials,verifyFreshness:async()=>{await new Promise(resolve=>setTimeout(resolve,1850));return true;}});
  try{const prepared=await(await post(viewer,'/api/generation/prepare',preparation)).json();assert.equal(prepared.phase,'awaiting_approval');}finally{await viewer.close();await host.close();}
});

test('撤回本条确认同步撤旧plan并阻止迟到prepare恢复，禁用按钮不能触发approve',async()=>{
  const html=reviewPage('synthetic-nonce',new Date(Date.now()+10000).toISOString());const source=html.match(/<script[^>]*>([\s\S]*?)<\/script>/)![1];
  for(const late of [false,true])for(const changed of ['confirmation','intent','intent-note']){const ids=['samples','thread','draft','preview','approve','plan','plan-meta','reviewed','mode','names','accounts','preview-button','status','cancel','ratings','actual','usage','close','heading','chat-sub','count','recheck','dataset-kind','intent','intent-note'];const nodes=new Map(ids.map(id=>[id,new Element()]));nodes.get('mode')!.value='context_target';const calls:string[]=[];const pending=deferred<any>();const idle={configured:true,revision:1,phase:'idle',reason:null,plan:null,operation:null,result:null,ratings:[]};const prepared={...idle,revision:2,phase:'awaiting_approval',plan:{origin:'https://synthetic.invalid',model:'fake-only',body_preview:'SYNTHETIC_PREVIEW'}};
    new Script(source).runInContext(createContext({document:{getElementById:(id:string)=>nodes.get(id),createElement:()=>new Element()},location:{hash:'#synthetic-cap',pathname:'/'},history:{replaceState(){}},window:{addEventListener(){}},setTimeout(){return 0;},clearTimeout(){},fetch:(path:string)=>{calls.push(path);if(path==='/api/bundle')return Promise.resolve({ok:true,json:async()=>bundle()});if(path.endsWith('/prepare'))return late?pending.promise:Promise.resolve({ok:true,json:async()=>prepared});return Promise.resolve({ok:true,json:async()=>idle});}}));
    await new Promise(setImmediate);assert.ok(nodes.get('ratings')!.children.slice(0,4).every(node=>node.disabled));nodes.get('reviewed')!.checked=true;nodes.get('reviewed')!.onchange!();const preparing=nodes.get('preview-button')!.onclick!();if(!late)await preparing;if(changed==='confirmation'){nodes.get('reviewed')!.checked=false;nodes.get('reviewed')!.onchange!();}else{nodes.get(changed)!.value=changed==='intent'?'decline':'SYNTHETIC_NOTE';nodes.get(changed)!.oninput!();}assert.equal(nodes.get('approve')!.disabled,true);assert.equal(nodes.get('plan')!.hidden,true);assert.equal(nodes.get('preview')!.textContent,'');assert.ok(calls.includes('/api/generation/invalidate'));if(late){pending.resolve({ok:true,json:async()=>prepared});await preparing;}await new Promise(setImmediate);assert.equal(nodes.get('approve')!.disabled,true);assert.equal(nodes.get('plan')!.hidden,true);await nodes.get('approve')!.onclick!();assert.ok(!calls.includes('/api/generation/approve'));
  }
});


test('页面unknown-start和status失败显示取消/重查，只查同请求；缓存条件回填取消旧确认',async()=>{
  const source=reviewPage('synthetic-nonce',new Date(Date.now()+10000).toISOString()).match(/<script[^>]*>([\s\S]*?)<\/script>/)![1];
  const ids=['samples','thread','draft','preview','approve','plan','plan-meta','reviewed','mode','names','accounts','preview-button','status','cancel','ratings','actual','usage','close','heading','chat-sub','count','recheck','dataset-kind','intent','intent-note'];const nodes=new Map(ids.map(id=>[id,new Element()]));nodes.get('mode')!.value='target_only';nodes.get('names')!.value='BETA';const calls:string[]=[];let statusCalls=0;
  const idle={configured:true,revision:1,phase:'idle',reason:null,plan:null,operation:null,result:null,ratings:[]};const prepared={...idle,revision:2,phase:'awaiting_approval',plan:{origin:'https://synthetic.invalid',model:'fake-only',body_preview:'SYNTHETIC_PREVIEW'}};const generated={...idle,revision:2,phase:'generated',result:{candidate_id:'b-01',text:'SYNTHETIC_RECOVERED',usable:true,actual_source:'user_endpoint',host_mode:'fake',fallback:null,usage:null,generation_conditions:{mode:'context_target',names_to_hide:['ALPHA'],accounts_to_hide:[]}}};
  new Script(source).runInContext(createContext({document:{getElementById:(id:string)=>nodes.get(id),createElement:()=>new Element()},location:{hash:'#synthetic-cap',pathname:'/'},history:{replaceState(){}},window:{addEventListener(){}},setTimeout(){return 0;},clearTimeout(){},fetch:async(path:string)=>{calls.push(path);if(path==='/api/bundle')return{ok:true,json:async()=>bundle()};if(path.endsWith('/prepare'))return{ok:true,json:async()=>prepared};if(path.endsWith('/approve'))return{ok:false,json:async()=>({code:'GENERATION_TRANSPORT_UNKNOWN_NO_RETRY'})};if(path.endsWith('/status')){statusCalls++;return statusCalls===1?{ok:false,json:async()=>({code:'GENERATION_TRANSPORT_UNKNOWN_NO_RETRY'})}:{ok:true,json:async()=>generated};}return{ok:true,json:async()=>idle};}}));
  await new Promise(setImmediate);nodes.get('reviewed')!.checked=true;nodes.get('reviewed')!.onchange!();await nodes.get('preview-button')!.onclick!();await nodes.get('approve')!.onclick!();assert.equal(nodes.get('cancel')!.hidden,false);assert.equal(nodes.get('recheck')!.hidden,false);assert.match(nodes.get('status')!.textContent,/只查询状态，不重新发送/);await nodes.get('recheck')!.onclick!();assert.equal(nodes.get('recheck')!.hidden,false);await nodes.get('recheck')!.onclick!();assert.equal(calls.filter(path=>path.endsWith('/approve')).length,1);assert.equal(calls.filter(path=>path.endsWith('/status')).length,2);assert.equal(nodes.get('draft')!.value,'SYNTHETIC_RECOVERED');assert.equal(nodes.get('mode')!.value,'context_target');assert.equal(nodes.get('names')!.value,'ALPHA');assert.equal(nodes.get('reviewed')!.checked,false);assert.equal(nodes.get('approve')!.disabled,true);assert.equal(nodes.get('plan')!.hidden,true);assert.ok(nodes.get('ratings')!.children.slice(0,4).every(node=>!node.disabled));assert.match(nodes.get('actual')!.textContent,/host fake/);
});

test('本次intent经prepare传递、缓存恢复，note不进入评分receipt',async()=>{
  const host=await fakeHost();const directory=await mkdtemp(join(tmpdir(),'b-intent-receipt-'));const receipt=join(directory,'scores.json');const viewer=await createReviewer(bundle(),{generationCredentialsPath:host.credentials,receiptPath:receipt,verifyFreshness:async()=>true});
  try{const intent={kind:'decline',note:'SYNTHETIC_PRIVATE_INTENT'};const prepared=await(await post(viewer,'/api/generation/prepare',{...preparation,intent})).json();assert.deepEqual(host.calls.find(row=>row.path.endsWith('/prepare'))!.body.intent,intent);await post(viewer,'/api/generation/approve',{revision:prepared.revision});await post(viewer,'/api/generation/status');await post(viewer,'/api/generation/activate',{candidate_id:'b-02'});const restored=await(await post(viewer,'/api/generation/activate',{candidate_id:'b-01'})).json();assert.deepEqual(restored.result.generation_conditions.intent,intent);await post(viewer,'/api/rating',{candidate_id:'b-01',rating:'轻改'});}finally{await viewer.close();await host.close();}assert.ok(!(await readFile(receipt,'utf8')).includes('SYNTHETIC_PRIVATE_INTENT'));
});
test('模板、degraded与BODY_SLOT不计完成草稿，不能评前四档但保留用量来源',async()=>{
  for(const fault of [{template:true},{degraded:true},{bodySlot:true},{chinesePlaceholder:true}]){const host=await fakeHost(undefined,fault);const viewer=await createReviewer(bundle(),{generationCredentialsPath:host.credentials,verifyFreshness:async()=>true});try{const p=await(await post(viewer,'/api/generation/prepare',preparation)).json();await post(viewer,'/api/generation/approve',{revision:p.revision});const state=await(await post(viewer,'/api/generation/status')).json();assert.equal(state.phase,'generation_incomplete');assert.equal(state.result.usable,false);assert.equal(state.result.usage.prompt_tokens,4300);await post(viewer,'/api/generation/activate',{candidate_id:'b-02'});const recalled=await(await post(viewer,'/api/generation/activate',{candidate_id:'b-01'})).json();assert.equal(recalled.phase,'generation_incomplete');assert.equal(recalled.result.usable,false);assert.equal((await post(viewer,'/api/rating',{candidate_id:'b-01',rating:'可直接用'})).status,409);const rated=await(await post(viewer,'/api/rating',{candidate_id:'b-01',rating:'未生成'})).json();assert.equal(rated.ratings[0].generated,false);assert.equal(rated.ratings[0].actual_source,state.result.actual_source);assert.equal(rated.ratings[0].quality_eligible,false);}finally{await viewer.close();await host.close();}}
});


import { reviewIntent } from '../b-review-generation.ts';
test('intent协议仅五kind、trim后60 Unicode、custom非空，未知字段不透传',()=>{
  assert.deepEqual(reviewIntent(undefined),{kind:'answer_only',note:''});assert.deepEqual(reviewIntent({kind:'defer',note:'  合成事实  '}),{kind:'defer',note:'合成事实'});assert.equal(Array.from(reviewIntent({kind:'custom',note:'🙂'.repeat(60)}).note).length,60);
  for(const intent of [{kind:'other',note:''},{kind:'custom',note:'  '},{kind:'accept',note:'🙂'.repeat(61)},{kind:'decline',note:42},{kind:'accept',note:'',extra:true}])assert.throws(()=>reviewIntent(intent),/INVALID_REPLY_INTENT/);
});
test('纯浏览标题与状态明确，不称回复服务凭据未就绪',async()=>{
  const viewer=await createReviewer(bundle(),{browseOnly:true});try{const html=await(await fetch(viewer.origin)).text();assert.ok(!html.includes('回复效果'));assert.ok(!html.includes('尚未生成：本机凭据未就绪'));assert.match(html,/仅浏览历史片段/);const state=await(await post(viewer,'/api/generation/status')).json();assert.equal(state.configured,false);assert.equal(state.reason,'仅浏览历史片段：未启用回复生成。');}finally{await viewer.close();}
});
