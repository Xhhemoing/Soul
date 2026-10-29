import assert from "node:assert/strict";
import { test } from "node:test";
import { parseStartArgs } from "../b-review-start.ts";
const paths = ["--source-executable",process.execPath,"--synthetic","--metadata","E:/Synthetic/new-control.json"];
test("正式入口不默认为无服务或real，纯浏览必须显式",()=>{
  assert.throws(()=>parseStartArgs(paths),/EXPLICIT_START_MODE_REQUIRED/);
  assert.throws(()=>parseStartArgs(["--fake",...paths]),/GENERATION_HOST_REQUIRED/);
  assert.throws(()=>parseStartArgs(["--real",...paths,"--host-executable",process.execPath,"--host-root","E:/Synthetic/new-host"]),/EXPLICIT_REAL_ENDPOINT_MODEL_KEY_ENV_REQUIRED/);
  assert.equal(parseStartArgs(["--browse-only",...paths]).mode,"browse-only");
  assert.throws(()=>parseStartArgs(["--browse-only",...paths,"--key-env","SECRET"]),/BROWSE_ONLY_CANNOT_CONFIGURE_GENERATION/);
});
test("真实入口只使用显式源root、hostroot、origin/model/key-env，key不出现在args值",()=>{
  const args=["--real","--source-executable",process.execPath,"--source-root","E:/ExplicitSource","--metadata","E:/Synthetic/new-control.json","--host-executable",process.execPath,"--host-root","E:/Synthetic/new-host","--origin","https://example.invalid/v1","--model","explicit-model","--key-env","EXPLICIT_KEY"];
  const result=parseStartArgs(args);assert.equal(result.keyEnv,"EXPLICIT_KEY");assert.equal(result.sourceRoot,"E:/ExplicitSource");assert.equal(result.model,"explicit-model");
  assert.throws(()=>parseStartArgs(args.map(value=>value==='https://example.invalid/v1'?'https://user:secret@example.invalid':value)),/INVALID_REAL_ORIGIN/);
  assert.throws(()=>parseStartArgs(["--fake",...paths,"--host-executable",process.execPath,"--host-root","E:/Synthetic/new-host","--model","explicit-model"]),/FAKE_MODE_CANNOT_CONFIGURE_REAL_ENDPOINT/);
});

import { startReview, settleReview } from "../b-review-start.ts";
import { reviewerCliOptions, createReviewer } from "../b-group-review.ts";
import { mkdtemp, access } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
test("普通stdin回复CLI先拒缺失凭据，显式browse-only才允许纯浏览",()=>{
  assert.throws(()=>reviewerCliOptions(["--metadata","E:/Synthetic/new.json"]),/GENERATION_CREDENTIALS_OR_EXPLICIT_BROWSE_ONLY_REQUIRED/);
  const options=reviewerCliOptions(["--browse-only","--metadata","E:/Synthetic/new.json"]);assert.equal(options.browseOnly,true);
  assert.throws(()=>reviewerCliOptions(["--browse-only","--metadata","E:/Synthetic/new.json","--generation-credentials","E:/Synthetic/private.json"]),/GENERATION_CREDENTIALS_OR_EXPLICIT_BROWSE_ONLY_REQUIRED/);
});
test("host不存在时固定失败，不读取source且不发布无生成服务的URL",async()=>{
  const root=await mkdtemp(join(tmpdir(),'b-start-missing-'));const metadata=join(root,'control.json');
  await assert.rejects(startReview(parseStartArgs(['--fake','--synthetic','--source-executable',process.execPath,'--host-executable',join(root,'missing.exe'),'--host-root',join(root,'host'),'--metadata',metadata])),error=>error instanceof Error&&error.message==='AUTHOR_REVIEW_HOST_NOT_READY');
  await assert.rejects(access(metadata));await new Promise(setImmediate);
});

test("存在但早退的own host没有root时结算退出，保留启动错误且不发URL/读source",async()=>{
  const root=await mkdtemp(join(tmpdir(),'b-start-exits-'));const metadata=join(root,'control.json');const hostRoot=join(root,'host-never-created');
  const before=process.getActiveResourcesInfo().filter(name=>name==='ProcessWrap').length;
  // Node is an existing executable; it rejects --author-review and exits before
  // creating a host root. No native Soul host or source reader is launched.
  await assert.rejects(startReview(parseStartArgs(['--fake','--synthetic','--source-executable',join(root,'SOURCE_MUST_NOT_RUN.exe'),'--host-executable',process.execPath,'--host-root',hostRoot,'--metadata',metadata])),error=>error instanceof Error&&error.message==='AUTHOR_REVIEW_HOST_NOT_READY');
  await assert.rejects(access(metadata));await assert.rejects(access(hostRoot));
  for(let count=0;count<20&&process.getActiveResourcesInfo().filter(name=>name==='ProcessWrap').length>before;count++)await new Promise(resolve=>setTimeout(resolve,10));
  assert.ok(process.getActiveResourcesInfo().filter(name=>name==='ProcessWrap').length<=before);
});
test("known upstream 401 is reported once with settlement unknown only after attempting host settlement",async()=>{
  let attempted=false;
  await assert.rejects(settleReview({closed:Promise.resolve(),failure:()=>"UPSTREAM_HTTP_401"},async()=>{attempted=true;throw new Error("SYNTHETIC_PRIVATE_SETTLEMENT_ERROR");}),error=>error instanceof Error&&error.message==="UPSTREAM_HTTP_401_WITH_SETTLEMENT_UNKNOWN");
  assert.equal(attempted,true);
});
