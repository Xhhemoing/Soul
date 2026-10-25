import test from 'node:test';
import assert from 'node:assert/strict';
import * as controller from 'file:///E:/SoulFeedback/tools/s1-replay-intake/preview_controller.mjs';

test('R4 uses explicit live-only routing and keeps ordinary online requests unchanged',()=>{
  assert.equal(typeof controller.previewRequest,'function');
  assert.deepEqual(controller.previewRequest('Live',1200,{r4Candidates:true}),
    {recoverQuotedText:true,r4Candidates:true,flag:'R4Candidates'});
  assert.deepEqual(controller.previewRequest('Live',1200,{}),
    {recoverQuotedText:false,r4Candidates:false,flag:null});
  assert.deepEqual(controller.previewRequest('Live',1200,{recoverQuotedText:true}),
    {recoverQuotedText:true,r4Candidates:false,flag:'RecoverQuotedText'});
  for(const mode of ['Synthetic','Fixture'])assert.throws(()=>controller.previewRequest(mode,20,{r4Candidates:true}),/INVALID_PREVIEW_START/);
  for(const options of [{r4Candidates:'true'},{r4Candidates:true,extra:'SYNTHETIC'}])
    assert.throws(()=>controller.previewRequest('Live',20,options),/INVALID_PREVIEW_START/);
});
