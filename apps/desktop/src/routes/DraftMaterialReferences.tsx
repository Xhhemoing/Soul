import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { getDraftSourceRevision, libraryItem, subscribeDraftSource, type LibraryItemDetail } from "../core";
import { asRefusal } from "../refusal";
import { getRouteAddress, useRouteAddress } from "../routeAddress";
import { draftOperationFlow, type DraftMaterialReferenceSet } from "./draftOperationFlow";

interface ReadOwner {
  readonly operationId: string; readonly references: DraftMaterialReferenceSet; readonly eventId: string;
  readonly source: symbol; readonly address: ReturnType<typeof getRouteAddress>; readonly generation: number;
}
const UNAVAILABLE = { no_body: "这条当前没有正文。", unavailable: "这条当前来源不可用。", too_large: "这条当前正文超出本机查看上限。", available: "这条当前没有返回可显示的正文。" };

/** A local view of current source content, independent of the old result's TTL and approval. */
export function DraftMaterialReferences({ operationId }: { readonly operationId: string }): React.JSX.Element {
  const execution = useSyncExternalStore(draftOperationFlow.subscribe, draftOperationFlow.snapshot);
  const source = useSyncExternalStore(subscribeDraftSource, getDraftSourceRevision); const address = useRouteAddress();
  const references = execution.operationId === operationId ? execution.references : null;
  const [body, setBody] = useState<{ readonly detail: LibraryItemDetail; readonly owner: ReadOwner } | null>(null);
  const [pending, setPending] = useState<ReadOwner | null>(null);
  const [error, setError] = useState<{ readonly text: string; readonly owner: ReadOwner } | null>(null);
  const generation = useRef(0); const live = useRef(false); const heading = useRef<HTMLHeadingElement>(null);
  const current = (owner: ReadOwner): boolean => live.current && generation.current === owner.generation
    && owner.source === getDraftSourceRevision() && owner.address === getRouteAddress()
    && draftOperationFlow.snapshot().operationId === owner.operationId && draftOperationFlow.snapshot().references === owner.references
    && owner.references.event_ids.includes(owner.eventId);
  useEffect(() => {
    live.current = true; const ticket = ++generation.current;
    void Promise.resolve().then(() => { if (live.current && ticket === generation.current) { setBody(null); setError(null); setPending(null); } });
    return () => { live.current = false; generation.current += 1; };
  }, [operationId, references, source, address]);
  const show = (eventId: string): void => {
    const latest = draftOperationFlow.snapshot();
    if (references === null || latest.operationId !== operationId || latest.references !== references || !references.event_ids.includes(eventId)
      || source !== getDraftSourceRevision() || address !== getRouteAddress()) return;
    const owner: ReadOwner = { operationId, references, eventId, source, address, generation: ++generation.current };
    setBody(null); setError(null); setPending(owner);
    void Promise.resolve().then(() => {
      if (!current(owner)) return null;
      return libraryItem({ namespace_id: references.namespace_id, event_id: eventId });
    }).then((value) => {
      if (value === null || !current(owner)) return;
      if (value.item.namespace_id !== references.namespace_id || value.item.event_id !== eventId) throw new Error("来源返回与本次引用不一致，未显示正文。");
      setBody({ detail: value, owner });
      window.requestAnimationFrame(() => { if (current(owner)) heading.current?.focus(); });
    }).catch((problem: unknown) => { if (current(owner)) setError({ text: asRefusal(problem).explanation, owner }); })
      .finally(() => { if (current(owner)) setPending(null); });
  };
  const inScope = (owner: ReadOwner): boolean => owner.operationId === operationId && owner.references === references && owner.source === source && owner.address === address;
  const shown = body !== null && inScope(body.owner) ? body.detail : null;
  return <section className="panel" aria-labelledby="draft-material-references">
    <h2 id="draft-material-references">本次选材出处</h2>
    {references === null ? <p>本次选材范围未知：这个窗口没有这次任务的可用引用。</p> : <>
      <p>当次选择了 {references.message_count} 条消息。下面逐条回看本机当前来源；当前原文可能与当时不同。</p>
      <p>引用说明当次选材范围，不证明逐字外发，也不证明请求已经发出。查看来源不会恢复或延长原结果与批准。</p>
      <ol>{references.event_ids.map((eventId, index) => <li key={eventId}>
        <button type="button" onClick={() => show(eventId)}>核对本次选材第 {index + 1} 条当前原文</button>
        {eventId === references.target_event_id ? <span> 本次选定的目标消息</span> : null}
      </li>)}</ol>
      <details><summary>选材引用技术详情</summary><p>来源 {references.namespace_id}；目标 {references.target_event_id}</p><p>有序事件：{references.event_ids.join("、")}</p></details>
    </>}
    {pending === null || !inScope(pending) ? null : <p role="status">正在核对明确选择的这一条当前来源…</p>}
    {error === null || !inScope(error.owner) ? null : <p role="alert">{error.text}</p>}
    {shown === null ? null : <section aria-labelledby="draft-material-current-body"><h3 id="draft-material-current-body" tabIndex={-1} ref={heading}>当前这一条来源</h3>
      <p>{shown.notice}</p>{shown.body === null || shown.item.availability !== "available" ? <p>{UNAVAILABLE[shown.item.availability]}</p> : <pre>{shown.body}</pre>}
      <button type="button" onClick={() => { generation.current += 1; setBody(null); setError(null); setPending(null); }}>关闭并清除当前来源正文</button>
    </section>}
  </section>;
}
