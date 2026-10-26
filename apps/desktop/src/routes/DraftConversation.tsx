import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type ComponentType, type ReactNode } from "react";
import {
  conversationTimeline, draftConversationReply, DraftSourceChangedError, draftOperationResult, libraryItem,
  getDraftSourceRevision, listConversations, prepareConversationDraft, selectConversationSegment,
  subscribeDraftSource, type ConversationList, type ConversationSegment, type ConversationTimeline,
  type Draft, type E1DraftPlan, type Refusal, type ReplyIntent,
} from "../core";
import { asRefusal, Refused } from "../refusal";
import { getRouteAddress, subscribeRouteAddress } from "../routeAddress";
import { requestDraftDiscard } from "./draftDiscard";
import { draftMaterialSelection } from "./draftMaterialSelection";
import { draftLane, isDraftRefusal, type DraftRequestKind } from "./draftRequests";
import { ReplyIntentFields, replyIntentProblem } from "./ReplyIntentFields";
import type { DraftLibraryTarget } from "./draftLibraryTarget";
import { WorkspaceLayout } from "../components/WorkspaceLayout";
import { draftOperationFlow } from "./draftOperationFlow";

type Conversation = ConversationList["conversations"][number];
interface ConversationConfirmationProps {
  readonly plan: E1DraftPlan;
  readonly onApprove: (plan: E1DraftPlan) => void;
  readonly onCarryOriginal: () => void;
  readonly onAbandon: () => void;
  readonly segment?: boolean;
}
export interface DraftConversationProps {
  readonly Confirmation: ComponentType<ConversationConfirmationProps>;
  readonly renderResult: (draft: Draft, attempt: number) => ReactNode;
  readonly initialTarget?: DraftLibraryTarget | null;
}
const AVAILABILITY = { available: "正文可用", no_body: "没有正文", unavailable: "来源不可用", too_large: "正文超出上限" };
const sameConversation = (left: ConversationTimeline["conversation"], right: ConversationTimeline["conversation"]): boolean =>
  left.namespace_id === right.namespace_id && left.conversation_ref === right.conversation_ref;

/** Local text is never assembled into an outbound request by this component. */
export function DraftConversation({ Confirmation, renderResult, initialTarget }: DraftConversationProps): React.JSX.Element {
  const [intent, setIntent] = useState<ReplyIntent>({ kind: "answer_only", note: "" });
  const lane = useSyncExternalStore(draftLane.subscribe, draftLane.snapshot);
  const execution = useSyncExternalStore(draftOperationFlow.subscribe, draftOperationFlow.snapshot);
  const [list, setList] = useState<ConversationList | null>(null);
  const [chosen, setChosen] = useState<Conversation | null>(null);
  const [timeline, setTimeline] = useState<ConversationTimeline | null>(null);
  const [target, setTarget] = useState("");
  const [preceding, setPreceding] = useState("6");
  const [segment, setSegment] = useState<ConversationSegment | null>(null);
  const [usable, setUsable] = useState(false);
  const [plan, setPlan] = useState<E1DraftPlan | null>(null);
  const [result, setResult] = useState<Draft | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState<Refusal | null>(null);
  const [reading, setReading] = useState(false);
  const live = useRef(false);
  const generation = useRef(0);
  const segmentRef = useRef<ConversationSegment | null>(null);
  const planRef = useRef<E1DraftPlan | null>(null);
  const address = getRouteAddress();
  const material = draftMaterialSelection.generation();
  const [renderedSource, setRenderedSource] = useState(getDraftSourceRevision);
  const retrieved = useRef<string | null>(null);
  const executionOwner = useRef<{ readonly id: string; readonly generation: number } | null>(null);
  const submitted = useRef<{ readonly id: string; readonly source: symbol } | null>(null);

  const clearDraft = useCallback((): void => {
    generation.current += 1;
    executionOwner.current = null;
    segmentRef.current = null; planRef.current = null;
    setSegment(null); setUsable(false); setPlan(null); setResult(null); setError(null); setReading(false);
  }, []);
  useEffect(() => {
    live.current = true;
    let source = getDraftSourceRevision();
    const invalidate = (): void => {
      clearDraft(); setList(null); setChosen(null); setTimeline(null); setTarget("");
    };
    const unsubscribe = subscribeDraftSource((next) => {
      if (next === source) return;
      source = next; submitted.current = null; setRenderedSource(next); invalidate();
    });
    const unsubscribeRoute = subscribeRouteAddress(invalidate);
    const unsubscribeMaterial = draftMaterialSelection.subscribe(() => { submitted.current = null; draftOperationFlow.abandon(); invalidate(); });
    return () => {
      live.current = false; generation.current += 1;
      segmentRef.current = null; planRef.current = null;
      unsubscribe(); unsubscribeRoute(); unsubscribeMaterial();
      const task = submitted.current;
      if (task === null || task.source !== getDraftSourceRevision() || !draftOperationFlow.retains(task.id)) requestDraftDiscard();
    };
  }, [clearDraft]);

  useEffect(() => {
    const id = execution.operationId;
    const owner = executionOwner.current;
    if (execution.source === getDraftSourceRevision() && execution.address === getRouteAddress()
      && execution.operation?.physical_running === false && execution.operation.state !== "completed") {
      segmentRef.current = null; planRef.current = null;
    }
    if (id === null || owner === null || owner.id !== id || owner.generation !== generation.current
      || !draftOperationFlow.retains(id)
      || execution.operation?.result_available !== true || execution.operation.state !== "completed"
      || execution.source !== getDraftSourceRevision() || execution.address !== getRouteAddress() || retrieved.current === id) return;
    retrieved.current = id;
    const source = getDraftSourceRevision(); const route = getRouteAddress(); const input = owner.generation;
    void draftOperationResult(id).then((value) => {
      if (live.current && executionOwner.current === owner && draftOperationFlow.retains(id) && source === getDraftSourceRevision() && route === getRouteAddress() && input === generation.current) {
        segmentRef.current = null; setUsable(false); setResult(value); setError(null); setAttempt((previous) => previous + 1);
      }
    }, (problem: unknown) => {
      if (live.current && executionOwner.current === owner && draftOperationFlow.retains(id) && source === getDraftSourceRevision() && route === getRouteAddress() && input === generation.current) {
        retrieved.current = null; setError(asRefusal(problem));
      }
    });
  }, [execution]);

  const renderedGeneration = generation.current;
  const scopeCurrent = (): boolean => live.current && address === getRouteAddress()
    && material === draftMaterialSelection.generation() && renderedSource === getDraftSourceRevision();
  const controlsCurrent = (): boolean => scopeCurrent() && renderedGeneration === generation.current;
  const ownership = () => ({ generation: generation.current, source: getDraftSourceRevision(), address: getRouteAddress(), material: draftMaterialSelection.generation() });
  const owns = (ticket: ReturnType<typeof ownership>): boolean => live.current && ticket.generation === generation.current
    && ticket.source === getDraftSourceRevision() && ticket.address === getRouteAddress() && ticket.material === draftMaterialSelection.generation();
  const changedInput = (): void => {
    const held = segmentRef.current !== null || planRef.current !== null || draftLane.isPreparing() || draftOperationFlow.retains();
    submitted.current = null; draftOperationFlow.abandon();
    clearDraft();
    if (held) requestDraftDiscard();
  };
  const fail = (problem: unknown): void => setError(problem instanceof DraftSourceChangedError
    ? { reason_code: "SOURCE_CHANGED", explanation: "来源或授权已变化，请重新读取会话并选择片段。" }
    : asRefusal(problem));

  const read = <T,>(work: () => Promise<T>, deliver: (value: T) => void): void => {
    if (!scopeCurrent() || reading || lane.busy) return;
    const ticket = ownership(); setReading(true); setError(null);
    void Promise.resolve().then(async () => {
      if (!owns(ticket)) return;
      const value = await work();
      if (owns(ticket)) deliver(value);
    }).catch((problem: unknown) => { if (owns(ticket)) fail(problem); })
      .finally(() => { if (owns(ticket)) setReading(false); });
  };
  const perform = <T,>(kind: DraftRequestKind, work: () => Promise<T>, deliver: (value: T) => void, replacesSource = false): void => {
    if (!scopeCurrent()) return;
    const ticket = ownership(); const slot = draftLane.begin(kind); if (slot === null) return;
    planRef.current = null; setPlan(null); setResult(null); setError(null);
    void Promise.resolve().then(async () => {
      let delivery = ticket;
      try {
        if (!owns(ticket)) { draftLane.finish(slot, false); return; }
        const pending = work();
        // Only the synchronous invalidation caused by this exact select is
        // adopted. Any later source/input change still invalidates delivery.
        if (replacesSource) delivery = ownership();
        const value = await pending;
        const current = owns(delivery);
        draftLane.finish(slot, false);
        if (current && owns(delivery)) deliver(value);
      } catch (problem: unknown) {
        const current = owns(delivery);
        draftLane.finish(slot, !isDraftRefusal(problem) && !(problem instanceof DraftSourceChangedError));
        if (current && owns(delivery)) { setUsable(false); segmentRef.current = null; fail(problem); }
      }
    });
  };

  const load = (after?: string): void => read(() => listConversations(after === undefined ? {} : { after }), (value) => {
    const rows = after === undefined ? value.conversations : [...(list?.conversations ?? []), ...value.conversations];
    if (new Set(rows.map((row) => JSON.stringify(row.conversation))).size !== rows.length) throw new Error("会话列表重复，未采用。请重新读取。");
    setList({ ...value, conversations: rows });
  });
  const readLibraryTarget = (): void => {
    if (!controlsCurrent() || initialTarget == null) return;
    changedInput();
    read(async () => {
      const value = await libraryItem({ namespace_id: initialTarget.namespace_id, event_id: initialTarget.event_id });
      const item = value.item;
      if (item.namespace_id !== initialTarget.namespace_id || item.event_id !== initialTarget.event_id || item.conversation_ref !== initialTarget.conversation_ref
        || item.venue !== "direct" || item.direction !== "incoming" || item.availability !== "available") throw new Error("这条定位不是当前可用的一对一收到消息，未选入起草。");
      const conversation = { namespace_id: item.namespace_id, conversation_ref: item.conversation_ref };
      const page = await conversationTimeline({ conversation });
      if (!sameConversation(page.conversation, conversation)) throw new Error("时间线与资料库定位不一致，未显示。");
      return { item, page, conversation };
    }, ({ item, page, conversation }) => {
      setChosen({ conversation, source: item.source, peer_contact_id: item.sender_contact_id, peer_label: "资料库所选会话", message_count: page.messages.length, last_occurred_at: item.occurred_at ?? "时间未知" });
      setTimeline(page); setTarget(page.messages.some((row) => row.event_id === initialTarget.event_id) ? initialTarget.event_id : "");
    });
  };
  const choose = (value: Conversation): void => {
    if (!controlsCurrent() || lane.busy || reading || !list?.conversations.includes(value)) return;
    changedInput(); setChosen(value); setTimeline(null); setTarget("");
    read(() => conversationTimeline({ conversation: value.conversation }), (page) => {
      if (!sameConversation(page.conversation, value.conversation)) throw new Error("时间线与所选会话不一致，未显示。");
      setTimeline(page);
    });
  };
  const moreMessages = (): void => {
    if (!controlsCurrent() || chosen === null || timeline?.next_after_event_id == null) return;
    const expected = chosen;
    read(() => conversationTimeline({ conversation: expected.conversation, after_event_id: timeline.next_after_event_id! }), (page) => {
      if (!sameConversation(page.conversation, expected.conversation)) throw new Error("时间线与所选会话不一致，未显示。");
      const messages = [...timeline.messages, ...page.messages];
      if (new Set(messages.map((row) => row.event_id)).size !== messages.length) throw new Error("时间线事件重复，未采用。请重新读取。");
      setTimeline({ ...page, messages });
    });
  };
  const preview = (): void => {
    if (!controlsCurrent() || chosen === null || !validRange || !timeline?.messages.some((row) => row.event_id === target && row.direction === "incoming" && row.availability === "available")) return;
    const expected = chosen; const expectedTarget = target; const expectedTimeline = timeline; const expectedList = list;
    changedInput();
    perform("prepare", () => selectConversationSegment({ conversation: expected.conversation, target_event_id: expectedTarget, preceding: count }).then((value) => {
      if (value.namespace_id !== expected.conversation.namespace_id || value.source !== expected.source || value.contact_id !== expected.peer_contact_id
        || value.target_event_id !== expectedTarget || value.messages.at(-1)?.event_id !== expectedTarget || value.messages.at(-1)?.direction !== "incoming"
        || value.message_count !== value.messages.length || value.message_count < 1 || value.message_count > count + 1
        || new Set(value.messages.map((row) => row.event_id)).size !== value.messages.length
        || value.total_chars !== value.messages.reduce((sum, row) => sum + Array.from(row.body).length, 0) || value.total_chars > 4000) {
        throw new Error("片段返回的范围或字数与本次选择不一致，未显示。");
      }
      return value;
    }), (value) => {
      setChosen(expected); setTarget(expectedTarget); setTimeline(expectedTimeline); setList(expectedList);
      segmentRef.current = value; setSegment(value); setUsable(true);
    }, true);
  };
  const prepare = (original = false, expected?: E1DraftPlan): void => {
    if (replyIntentProblem(intent) !== null) return;
    const selected = segmentRef.current;
    if (selected === null || (expected !== undefined && (planRef.current !== expected || expected.carries_exempted_original))) return;
    const capturedIntent = { ...intent, note: intent.note.trim() };
    perform(original ? "original" : "prepare", () => prepareConversationDraft(selected.selection_id, original, capturedIntent), (value) => {
      planRef.current = value; setPlan(value);
    });
  };
  const approve = (expected: E1DraftPlan): void => {
    const selected = segmentRef.current;
    if (!scopeCurrent() || planRef.current !== expected || selected === null) return;
    const references = { namespace_id: selected.namespace_id, target_event_id: selected.target_event_id,
      event_ids: selected.messages.map((message) => message.event_id), message_count: selected.message_count };
    if (draftOperationFlow.start({ preparation_id: expected.preparation_id, plan_hash: expected.plan_hash }, references)) {
      executionOwner.current = { id: draftOperationFlow.snapshot().operationId!, generation: generation.current };
      submitted.current = { id: draftOperationFlow.snapshot().operationId!, source: getDraftSourceRevision() };
      planRef.current = null; setPlan(null); setResult(null); setError(null); setUsable(false);
    }
  };
  const discardPlan = (expected: E1DraftPlan): void => {
    if (planRef.current === expected && scopeCurrent()) changedInput();
  };
  const local = (): void => {
    const selected = segmentRef.current; if (selected === null) return;
    perform("local", () => draftConversationReply(selected.selection_id), (value) => {
      segmentRef.current = null; setUsable(false); setResult(value); setAttempt((previous) => previous + 1);
    });
  };
  const count = Number(preceding);
  const validRange = preceding.trim() !== "" && Number.isInteger(count) && count >= 0 && count <= 9;

  return <WorkspaceLayout sources={<section className="panel" aria-labelledby="conversation-heading">
      <h2 id="conversation-heading">选择已导入的一对一会话</h2>
      {initialTarget == null ? null : <><p>资料库定位只是一条导航提示，尚未选择任何起草材料。</p><button type="button" disabled={reading || lane.busy} onClick={readLibraryTarget}>读取资料库所选消息</button></>}
      <p>先选择会话和收到的目标消息，再在本机预览目标及其前面的连续消息。本模式不合并手选记忆、统计或辅助事项。</p>
      <button type="button" disabled={reading || lane.busy} onClick={() => { if (!controlsCurrent()) return; changedInput(); setChosen(null); setTimeline(null); setTarget(""); load(); }}>读取已导入的一对一会话</button>
      {reading ? <p role="status">正在读取本地会话元数据…</p> : null}
      {list === null ? null : <><p>{list.notice}</p>{list.conversations.length === 0 ? <p>没有可用的一对一会话。</p> : <ul>{list.conversations.map((row) => <li key={JSON.stringify(row.conversation)}>
        <button type="button" disabled={reading || lane.busy} onClick={() => choose(row)}>选择会话：{row.peer_label}（{row.source}）</button>
        <span> {row.message_count} 条；最近 {row.last_occurred_at}</span>
      </li>)}</ul>}{list.next_cursor === null ? null : <button type="button" disabled={reading || lane.busy} onClick={() => { if (controlsCurrent()) load(list.next_cursor!); }}>继续读取会话</button>}</>}
      {chosen === null ? null : <><p>当前会话：{chosen.peer_label}；来源 {chosen.source}。</p><details><summary>会话技术详情</summary><p>命名空间 {chosen.conversation.namespace_id}；会话 {chosen.conversation.conversation_ref}</p></details></>}
      {timeline === null ? null : <><p>{timeline.notice}</p><ul aria-label="会话消息元数据">{timeline.messages.map((row) => <li key={row.event_id}>
        <label><input type="radio" name="conversation-target" aria-label={`目标消息：${row.event_id}`} checked={target === row.event_id}
          disabled={row.direction !== "incoming" || row.availability !== "available"}
          onChange={() => { if (!controlsCurrent()) return; changedInput(); setTarget(row.event_id); }} />
          {row.direction === "incoming" ? "对方" : "本人"}；{row.occurred_at}；{row.body_chars ?? "未知"} 字；{AVAILABILITY[row.availability]}</label>
      </li>)}</ul>{timeline.next_after_event_id === null ? null : <button type="button" disabled={reading || lane.busy} onClick={moreMessages}>继续读取消息元数据</button>}</>}
      <label className="field" htmlFor="conversation-preceding">包含目标前面的连续消息条数</label>
      <input id="conversation-preceding" type="number" min={0} max={9} step={1} value={preceding}
        onChange={(event) => { if (!scopeCurrent()) return; changedInput(); setPreceding(event.target.value); }} />
      <p>默认前 6 条；含目标最多 10 条、4000 个 Unicode 字符。不足时会显示实际范围；中间不可用消息不会被静默跳过。</p>
      <button type="button" disabled={target === "" || !validRange || reading || lane.busy || lane.uncertain} onClick={preview}>在本机预览所选片段</button>
    </section>} context={<section className="panel"><h2>本次用了什么</h2>
      {segment === null ? <p>尚未明确选择材料。先选择收到的消息，再预览连续片段。</p> : <p>已明确选择 {segment.message_count} 条连续消息，共 {segment.total_chars} 个字符。{usable ? "本次选材可用。" : "选材已消费或失效。"}</p>}
      <h2>为什么用</h2><p>你明确选中的收到消息及紧邻的上文，用于理解这一次回复；不混入其他会话、手选记忆或统计。</p>
      <h2>缺什么</h2><p>时间线逐条标记无正文、来源不可用和超限；本地资料不能证明导出范围完整。</p>
      <h2>实际执行了什么</h2><p>{lane.busy ? "操作仍在实际执行；修改输入不会停止物理工作。" : result !== null ? result.source_notice : plan !== null ? "准备已完成，等待你批准；还没有调用模型。" : "还没有生成结果。"}</p>
      <a href="#/library">查证导入范围与来源</a>
    </section>}>
    <ol className="task-steps" aria-label="回复流程"><li>1 选消息与材料</li><li>2 表达意图</li><li>3 预览与批准</li><li>4 编辑与复制</li></ol>
    {result === null ? null : renderResult(result, attempt)}
    <ReplyIntentFields value={intent} onChange={(next) => {
      if (!scopeCurrent()) return;
      changedInput(); setIntent(next);
    }} />
    {segment === null ? null : <section className="panel"><h2>仅在本机查看的会话原文</h2>
      <p>{segment.notice}</p><p>实际包含 {segment.message_count} 条，目标前 {segment.message_count - 1} 条，共 {segment.total_chars} 个 Unicode 字符。</p>
      <p>本地查看不等于提供给模型。默认包括本人历史在内的片段正文都占位；只有本次片段原文二次确认后才提供整段脱敏正文。</p>
      <ol>{segment.messages.map((row) => <li key={row.event_id}><p>{row.direction === "incoming" ? "对方" : "本人"}；{row.occurred_at}{row.event_id === segment.target_event_id ? "；本次目标" : ""}</p><pre className="pre-wrap">{row.body}</pre></li>)}</ol>
      <button type="button" disabled={!usable || lane.busy} onClick={local}>用片段写本机模板</button>
      <button type="button" disabled={!usable || lane.busy || lane.uncertain || replyIntentProblem(intent) !== null} onClick={() => prepare()}>用片段准备模型请求</button>
      {!usable ? <p role="status">本次片段用途已消费或失效，请重新预览。</p> : null}
    </section>}
    {lane.busy ? <p role="status">正在等待本次操作实际结束。修改范围会使旧结果失效，不会取消已经开始的请求。</p> : null}
    {execution.operationId === null || (execution.source !== renderedSource && !execution.operation?.physical_running && execution.error === null) ? null : <section className="panel" aria-label="本次执行状态">
      <h2>执行与结果</h2>
      <p role="status">{execution.operation?.state === "cancelled" ? execution.operation.physical_running ? "取消已记录，物理工作仍在结算。已发出的请求无法撤回。" : "本次结果已取消，物理工作已结算。" : execution.operation?.state === "invalidated" ? "来源或准备已变化，本次结果失效。" : execution.operation?.state === "failed" ? "本次执行失败，没有可用结果。" : execution.operation?.state === "completed" ? "本次执行已完成，可回读结果。" : "本次批准已提交，等待执行回执。"}</p>
      {execution.error === null ? null : <p role="alert">{execution.error}</p>}
      <button type="button" disabled={execution.pending} onClick={draftOperationFlow.read}>核对本次执行结果</button>
      {execution.operation?.state === "cancelled" || execution.operation?.state === "invalidated" ? null : <button type="button" disabled={execution.pending || execution.operation?.physical_running === false} onClick={draftOperationFlow.cancel}>取消本次结果</button>}
      <details><summary>执行编号与技术详情</summary><p>{execution.operationId}</p><p>{execution.operation?.reason_code}</p></details>
    </section>}
    {lane.uncertain ? <p role="alert">上一次端点操作的结果未能确认，端点起草已暂停。请完全退出并重新打开应用；不会自动重试。</p> : null}
    {error === null ? null : <Refused title="会话起草这一步未完成" refusal={error} testId="conversation-refusal" />}
    {plan === null ? null : <Confirmation plan={plan} onApprove={() => approve(plan)}
      onCarryOriginal={() => prepare(true, plan)} onAbandon={() => discardPlan(plan)} segment />}
  </WorkspaceLayout>;
}
