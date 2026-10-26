import { useEffect, useSyncExternalStore } from "react";
import { getDraftSourceRevision, subscribeDraftSource } from "../core";
import { draftOperationFlow } from "./draftOperationFlow";
import { draftMaterialSelection } from "./draftMaterialSelection";

export function useDraftOperationMonitor(): void {
  const execution = useSyncExternalStore(draftOperationFlow.subscribe, draftOperationFlow.snapshot);
  useEffect(() => draftMaterialSelection.subscribe(draftOperationFlow.abandon), []);
  useEffect(() => {
    if (execution.operationId === null || execution.pending || execution.error !== null || execution.operation?.physical_running === false) return;
    const timer = window.setTimeout(() => { void draftOperationFlow.read(); }, 700);
    return () => window.clearTimeout(timer);
  }, [execution]);
}

export function DraftTaskStatus(): React.JSX.Element | null {
  const execution = useSyncExternalStore(draftOperationFlow.subscribe, draftOperationFlow.snapshot);
  useSyncExternalStore(subscribeDraftSource, getDraftSourceRevision);
  if (execution.operationId === null) return null;
  return <section className="panel" aria-labelledby="current-reply-task">
    <h2 id="current-reply-task">当前回复任务</h2>
    <p>{execution.operation?.state === "failed" ? `执行失败，本次没有可回读结果。原因：${execution.operation.reason_code ?? "核心未提供原因"}` : execution.operation?.physical_running ? "物理工作尚未结算。离开起草页不会自动重试或重新批准。" : execution.operation?.state === "completed" ? "执行已完成；继续后会重新核对结果是否仍然有效。" : execution.startPending ? "批准已提交，开始回执尚未确认，可以核对同一任务。" : "请核对这次任务的执行状态。"}</p>
    {execution.error === null ? null : <p role="status">{execution.error}</p>}
    {draftOperationFlow.retains() ? <a href={`#/draft?resume=${execution.operationId}`}>继续这次回复任务</a> : execution.operation?.state === "failed" ? null : <p>原材料、输入或用途已变化，不能恢复旧结果；物理工作仍按实际回执结算。</p>}
    <button type="button" disabled={execution.pending} onClick={() => { void draftOperationFlow.read(); }}>核对任务状态</button>
    <details><summary>任务技术详情</summary><p>{execution.operationId}</p><p>{execution.operation?.state ?? "等待回执"}</p></details>
  </section>;
}
