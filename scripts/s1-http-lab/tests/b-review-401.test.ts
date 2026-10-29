import assert from "node:assert/strict";
import { test } from "node:test";
import { createServer } from "node:http";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import { mkdtemp, writeFile, readFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createGeneration, generationHost } from "../b-review-generation.ts";
import { createReviewer } from "../b-group-review.ts";
import type { ReviewBundle } from "../b-review-model.ts";
function bundle(): ReviewBundle {
  return { group:"B", synthetic:true, source_kind:"legacy_group", candidate_count:1,
    exclusions:{invalid_time:0,missing_body:0,unavailable_body:0,same_second:0,not_adjacent_owner:0,outside_window:0,reference_length:0,duplicate:0,limit:0},
    redaction:{method:"soul_policy_identifiers",known_name_count:0,known_account_count:0,unavailable_label_count:0,unknown_identifiers_may_remain:true,text_kind:"identifier_redacted_local_text"},notice:"synthetic",
    candidates:[{id:"b-01",target:{event_id:"target",occurred_at:"2026-10-26T12:02:00Z",text:"SYNTHETIC_TARGET"},context:[],reference:{event_id:"reference",occurred_at:"2026-10-26T12:03:00Z",text:"SYNTHETIC_REFERENCE"},reply_target_verified:false,source_continuity_verified:false,one_to_one_verified:false}] };
}
const preparation={candidate_id:"b-01",mode:"target_only",third_party_original_confirmed:true,identifiers_reviewed:true};
async function refusalHost(explanation = "the endpoint answered 401", beforeResult?: () => Promise<void>, terminalState = "failed", resultFault?: "transport" | "json" | "shape") {
  const calls:string[]=[];let operation:any;
  const server=createServer(async(req,res)=>{let text="";for await(const chunk of req)text+=chunk;const body=text?JSON.parse(text):null;const path=req.url!;calls.push(path);let value:any;
    if(path.endsWith("/info"))value={purpose:"author_review",synthetic_only:false,mode:"fake",endpoint:{origin:"https://synthetic.invalid",model:"synthetic"}};
    else if(path.endsWith("/prepare"))value={preparation_id:"synthetic-plan",plan_hash:"synthetic-plan",body_preview:body.pasted,origin:"https://synthetic.invalid",model:"synthetic"};
    else if(path.endsWith("/start")){operation={operation_id:body.operation_id,state:"running",physical_running:true,result_available:false};value=operation;}
    else if(path.endsWith("/cancel"))value=operation;
    else if(path.endsWith("/result")){await beforeResult?.();if(resultFault==="transport"){req.socket.destroy();return;}res.writeHead(409,{"Content-Type":"application/json"});res.end(resultFault==="json"?"not-json":JSON.stringify(resultFault==="shape"?{reason_code:"ROUTINE"}:{reason_code:"ROUTINE",explanation}));return;}
    else if(path.includes("/operations/"))value={...operation,state:terminalState,physical_running:false,result_available:false,reason_code:terminalState==="cancelled"?"DRAFT_CANCELLED":"ROUTINE"};
    else if(path.endsWith("/discard"))value=true;
    else throw Error("unexpected synthetic route");
    res.writeHead(200,{"Content-Type":"application/json"});res.end(JSON.stringify(value));
  });
  await new Promise<void>(resolve=>server.listen(0,"127.0.0.1",resolve));const root=await mkdtemp(join(tmpdir(),"b-401-"));const credentials=join(root,"private.json");
  await writeFile(credentials,JSON.stringify({endpoint:`http://127.0.0.1:${(server.address() as any).port}`,token:"SYNTHETIC_TOKEN"}),"utf8");
  return {calls,root,credentials,close:()=>new Promise<void>(resolve=>server.close(()=>resolve()))};
}
test("upstream 401 permanently stops dispatch after edits, activation, invalidation and renewed approval",async()=>{
  for(const invalidated of [false,true]){const host=await refusalHost();const client=await generationHost(host.credentials);const generation=createGeneration(()=>bundle(),client,async()=>true);
    try{const prepared=await generation.prepare(preparation);await generation.approve({revision:prepared.revision});if(invalidated)await generation.invalidate();
      await generation.poll().catch(()=>{});const attempts=host.calls.filter(path=>path.endsWith("/start")).length;
      await generation.invalidate();await generation.activate({candidate_id:"b-01"}).catch(()=>{});
      try{const again=await generation.prepare({...preparation,names_to_hide:["EDITED"]});await generation.approve({revision:again.revision});}catch{}
      assert.equal(host.calls.filter(path=>path.endsWith("/start")).length,attempts,"401 must not permit a second dispatch");
      assert.equal(generation.state().reason,"UPSTREAM_HTTP_401");assert.equal(generation.state().plan,null);assert.equal(generation.state().result,null);
    }finally{await generation.shutdown();await host.close();}
  }
});
test("only existing result 409 with exact upstream explanation classifies upstream 401",async()=>{
  for(const explanation of ["the endpoint answered 401","the endpoint answered 403","PRIVATE_UNKNOWN_FAILURE"]){const host=await refusalHost(explanation);const client=await generationHost(host.credentials);
    try{await assert.rejects(client.request("/v1/review/draft/operations/00000000-0000-0000-0000-000000000000/result"),new RegExp(explanation==="the endpoint answered 401"?"UPSTREAM_HTTP_401":"GENERATION_HTTP_409"));}finally{client.clear?.();await host.close();}
  }
});
test("cancelled and invalidated operation states retain upstream 401 refusal without enabling another dispatch",async()=>{
  for(const state of ["cancelled","invalidated"]){const host=await refusalHost("the endpoint answered 401",undefined,state);const generation=createGeneration(()=>bundle(),await generationHost(host.credentials),async()=>true);
    try{const prepared=await generation.prepare(preparation);await generation.approve({revision:prepared.revision});if(state==="cancelled")await generation.invalidate();
      await assert.rejects(generation.poll(),/UPSTREAM_HTTP_401/);await generation.invalidate();await assert.rejects(generation.activate({candidate_id:"b-01"}),/UPSTREAM_HTTP_401/);await assert.rejects(generation.prepare(preparation),/UPSTREAM_HTTP_401/);
      assert.equal(generation.state().reason,"UPSTREAM_HTTP_401");assert.equal(generation.state().result,null);assert.equal(host.calls.filter(path=>path.endsWith("/start")).length,1);assert.equal(host.calls.filter(path=>path.endsWith("/result")).length,1);
    }finally{await generation.shutdown();await host.close();}
  }
});
test("ordinary cancelled and invalidated refusals preserve withdrawal outcomes without fatal shutdown",async()=>{
  for(const state of ["cancelled","invalidated"]){const host=await refusalHost("本次起草已失效、被其他入口占用或尚未结算；没有重新生成。",undefined,state);let notifications=0;const generation=createGeneration(()=>bundle(),await generationHost(host.credentials),async()=>true,false,()=>{notifications++;});
    try{const prepared=await generation.prepare(preparation);await generation.approve({revision:prepared.revision});if(state==="cancelled")await generation.invalidate();const settled=await generation.poll();
      assert.equal(settled.phase,state==="cancelled"?"cancelled":"error");assert.equal(settled.result,null);assert.equal(generation.failure(),null);assert.equal(notifications,0);assert.equal(host.calls.filter(path=>path.endsWith("/result")).length,1);
    }finally{await generation.shutdown();await host.close();}
  }
});
test("unknown terminal refusal diagnosis blocks edits and renewed approval without claiming upstream 401",async()=>{
  for(const state of ["failed","cancelled","invalidated"])for(const fault of ["transport","json","shape"] as const){const host=await refusalHost("the endpoint answered 401",undefined,state,fault);let notifications=0;const generation=createGeneration(()=>bundle(),await generationHost(host.credentials),async()=>true,false,()=>{notifications++;});
    try{const prepared=await generation.prepare(preparation);await generation.approve({revision:prepared.revision});if(state==="cancelled")await generation.invalidate();
      await assert.rejects(generation.poll(),/GENERATION_FAILURE_DIAGNOSIS_UNKNOWN_NO_RETRY/);await generation.invalidate();await assert.rejects(generation.activate({candidate_id:"b-01"}),/GENERATION_FAILURE_DIAGNOSIS_UNKNOWN_NO_RETRY/);await assert.rejects(generation.prepare({...preparation,names_to_hide:["EDITED"]}),/GENERATION_FAILURE_DIAGNOSIS_UNKNOWN_NO_RETRY/);await assert.rejects(generation.approve({revision:prepared.revision}),/GENERATION_FAILURE_DIAGNOSIS_UNKNOWN_NO_RETRY/);
      assert.equal(generation.failure(),"GENERATION_FAILURE_DIAGNOSIS_UNKNOWN_NO_RETRY");assert.equal(notifications,1);assert.equal(host.calls.filter(path=>path.endsWith("/start")).length,1);
    }finally{await generation.shutdown();await host.close();}
  }
});
test("viewer closes and writes metadata-only receipt after upstream 401 without a busy shutdown deadlock",async()=>{
  const host=await refusalHost();const receipt=join(host.root,"receipt.json");const viewer=await createReviewer(bundle(),{generationCredentialsPath:host.credentials,receiptPath:receipt,verifyFreshness:async()=>true});
  const post=(path:string,body:any={})=>fetch(viewer.origin+path,{method:"POST",headers:{Authorization:"Bearer "+new URL(viewer.url).hash.slice(1),Origin:viewer.origin,"Content-Type":"application/json"},body:JSON.stringify(body)});
  try{const prepared=await(await post("/api/generation/prepare",preparation)).json();await post("/api/generation/approve",{revision:prepared.revision});await post("/api/generation/status").catch(()=>{});
    const ended=await Promise.race([viewer.closed.then(()=>true),new Promise<boolean>(resolve=>setTimeout(()=>resolve(false),1000))]);assert.equal(ended,true,"fatal upstream result must close viewer");
    assert.equal((viewer as any).failure(),"UPSTREAM_HTTP_401");assert.equal(host.calls.filter(path=>path.endsWith("/start")).length,1);assert.ok(!(await readFile(receipt,"utf8")).includes("SYNTHETIC_TARGET"));await assert.rejects(fetch(viewer.origin));
  }finally{await viewer.close();await host.close();}
});
test("navigation and prepare racing the refused result cannot clear fatal or dispatch again",async()=>{
  let enter!:()=>void,release!:()=>void;const entered=new Promise<void>(resolve=>{enter=resolve;});const released=new Promise<void>(resolve=>{release=resolve;});
  const host=await refusalHost("the endpoint answered 401",async()=>{enter();await released;});const client=await generationHost(host.credentials);let notified=0;let closing:Promise<void>|undefined;
  const generation=createGeneration(()=>bundle(),client,async()=>true,false,()=>{notified++;closing=generation.shutdown();});
  try{const prepared=await generation.prepare(preparation);await generation.approve({revision:prepared.revision});const polling=generation.poll().catch(()=>{});await entered;
    const activating=generation.activate({candidate_id:"b-01"}).catch(()=>{});const editing=generation.prepare({...preparation,mode:"context_target"}).catch(()=>{});await generation.invalidate();release();
    await Promise.all([polling,activating,editing]);await closing;await assert.rejects(generation.prepare(preparation),/UPSTREAM_HTTP_401/);await assert.rejects(generation.approve({revision:prepared.revision}),/UPSTREAM_HTTP_401/);
    assert.equal(notified,1);assert.equal(generation.state().reason,"UPSTREAM_HTTP_401");assert.equal(host.calls.filter(path=>path.endsWith("/start")).length,1);
  }finally{release();await generation.shutdown();await host.close();}
});
test("stdin reviewer CLI settles and exits 1 with exactly one fixed upstream 401 line",async()=>{
  const host=await refusalHost();const metadata=join(host.root,"control.json"),receipt=join(host.root,"receipt.json");
  const child=spawn(process.execPath,["--experimental-strip-types",fileURLToPath(new URL("../b-group-review.ts",import.meta.url)),"--generation-credentials",host.credentials,"--metadata",metadata,"--receipt",receipt],{windowsHide:true,stdio:["pipe","pipe","pipe"]});
  let output="",errors="";child.stdout.on("data",chunk=>{output+=chunk;});child.stderr.on("data",chunk=>{errors+=chunk;});const exited=new Promise<number|null>(resolve=>child.once("exit",resolve));child.stdin.end(JSON.stringify(bundle()));
  const timeout=setTimeout(()=>child.kill(),5000);
  try{let control:any;for(let attempt=0;attempt<100;attempt++){try{control=JSON.parse(await readFile(metadata,"utf8"));break;}catch{await new Promise(resolve=>setTimeout(resolve,10));}}assert.ok(control,"synthetic CLI metadata must become ready");const origin=new URL(control.url).origin;
    const post=(path:string,body:any={})=>fetch(origin+path,{method:"POST",headers:{Authorization:"Bearer "+new URL(control.url).hash.slice(1),Origin:origin,"Content-Type":"application/json"},body:JSON.stringify(body)});
    const prepared=await(await post("/api/generation/prepare",preparation)).json();await post("/api/generation/approve",{revision:prepared.revision});await post("/api/generation/status").catch(()=>{});
    assert.equal(await exited,1);assert.equal(errors.trim(),"UPSTREAM_HTTP_401");assert.equal(output.trim(),"B_REVIEWER_READY");assert.equal(host.calls.filter(path=>path.endsWith("/start")).length,1);assert.ok(!(await readFile(receipt,"utf8")).includes("SYNTHETIC_TARGET"));
  }finally{clearTimeout(timeout);if(child.exitCode===null)child.kill();await exited;await host.close();}
});
