import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { draftOperationResult, getDraftSourceRevision, subscribeDraftSource, type Draft } from "../core";
import { asRefusal } from "../refusal";
import { getRouteAddress, useRouteAddress } from "../routeAddress";
import { draftOperationFlow } from "./draftOperationFlow";
import { DraftMaterialReferences } from "./DraftMaterialReferences";

export function draftResumeTarget(hash: string): string | null {
  if (!hash.startsWith("#/draft?")) return null;
  const params = new URLSearchParams(hash.slice("#/draft?".length));
  const id = params.get("resume");
  return id !== null && [...params.keys()].length === 1 && params.getAll("resume").length === 1
    && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id) ? id : null;
}
interface ResumeOwner {
  readonly id: string; readonly source: symbol; readonly address: ReturnType<typeof getRouteAddress>; readonly generation: number;
  verified: boolean; requested: boolean;
}
export function DraftResume({ operationId, renderResult }: { readonly operationId: string; readonly renderResult: (draft: Draft, attempt: number) => ReactNode }): React.JSX.Element {
  const execution = useSyncExternalStore(draftOperationFlow.subscribe, draftOperationFlow.snapshot);
  const source = useSyncExternalStore(subscribeDraftSource, getDraftSourceRevision); const address = useRouteAddress();
  const [result, setResult] = useState<{ readonly draft: Draft; readonly owner: ResumeOwner } | null>(null);
  const [error, setError] = useState<string | null>(null); const [reading, setReading] = useState(false);
  const generation = useRef(0); const mounted = useRef(false); const displayOwner = useRef<ResumeOwner | null>(null);
  const allowed = execution.operationId === operationId && draftOperationFlow.retains(operationId);
  const owns = (owner: ResumeOwner): boolean => mounted.current && displayOwner.current === owner && generation.current === owner.generation
    && owner.source === getDraftSourceRevision() && owner.address === getRouteAddress() && draftOperationFlow.retains(owner.id);
  const readOriginal = (owner: ResumeOwner): void => {
    const current = draftOperationFlow.snapshot();
    if (!owns(owner) || !owner.verified || owner.requested || current.operationId !== owner.id
      || current.operation?.state !== "completed" || !current.operation.result_available) return;
    owner.requested = true; setReading(true);
    void draftOperationResult(owner.id).then((value) => { if (owns(owner)) setResult({ draft: value, owner }); },
      (problem: unknown) => { if (owns(owner)) setError(asRefusal(problem).explanation); })
      .finally(() => { if (owns(owner)) setReading(false); });
  };
  const resume = (): void => {
    if (!allowed || reading || source !== getDraftSourceRevision() || address !== getRouteAddress()) return;
    const owner: ResumeOwner = { id: operationId, source, address, generation: ++generation.current, verified: false, requested: false };
    displayOwner.current = owner; setResult(null); setError(null); setReading(true);
    void draftOperationFlow.read().then(() => {
      const current = draftOperationFlow.snapshot();
      if (!owns(owner) || current.operationId !== owner.id) return;
      if (current.error !== null) throw new Error(current.error);
      owner.verified = true; setReading(false); readOriginal(owner);
    }).catch((problem: unknown) => { if (owns(owner)) setError(asRefusal(problem).explanation); })
      .finally(() => { if (owns(owner) && !owner.requested) setReading(false); });
  };
  useEffect(() => {
    mounted.current = true;
    void Promise.resolve().then(() => {
      if (!mounted.current || source !== getDraftSourceRevision() || address !== getRouteAddress()) return;
      setResult(null); setError(null); setReading(false); resume();
    });
    return () => { mounted.current = false; displayOwner.current = null; generation.current += 1; };
    // The explicit route handoff is the only automatic creation of a new display owner.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [operationId, source, address]);
  useEffect(() => {
    const owner = displayOwner.current;
    if (owner !== null) void Promise.resolve().then(() => readOriginal(owner));
    // Status completion may release a result only for the already verified continuation owner.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [execution]);
  return <>
    <section className="panel"><h2>继续回复任务</h2>
      <p>这里重新读取核心原始结果。离页前对草稿的编辑没有保存；导航和核对不会延长原准备的有效期，也不会重新批准或生成。</p>
      {!allowed ? <p role="alert">{execution.operationId === operationId && execution.operation?.state === "failed"
        ? `执行失败，本次没有可回读结果。原因：${execution.operation.reason_code ?? "核心未提供原因"}`
        : "这不是当前窗口仍有效的任务，或原材料与用途已经变化。不能按网址恢复任意旧任务。"}</p> : <>
        <p role="status" aria-label="任务状态">{execution.operation?.state === "completed" ? "执行已完成" : execution.operation?.state === "cancelled" ? execution.operation.physical_running ? "结果已取消，物理工作仍在结算。" : "结果已取消。" : "正在核对同一任务的执行状态。"}</p>
        {error === null ? null : <p role="alert">{error}</p>}
        <button type="button" disabled={reading || execution.pending} onClick={resume}>重新核对并读取原始结果</button>
        <button type="button" disabled={execution.pending} onClick={() => { generation.current += 1; displayOwner.current = null; setResult(null); setReading(false); void draftOperationFlow.cancel(); }}>取消这次结果</button>
      </>}
      <a href="#/">返回概览</a><details><summary>任务技术详情</summary><p>{operationId}</p></details>
    </section>
    <DraftMaterialReferences operationId={operationId} />
    {!allowed || result === null || result.owner.source !== source || result.owner.address !== address ? null : renderResult(result.draft, result.owner.generation)}
  </>;
}
