import { useCallback, useEffect, useEffectEvent, useRef, useState, useSyncExternalStore, type ComponentType, type ReactNode } from "react";
import {
  conversationTimeline, discardDraft, draftConversationReply, DraftSourceChangedError, draftOperationResult, libraryItem,
  getDraftSourceRevision, hasPendingSourceChanges, listConversations, prepareConversationDraft, selectConversationSegment,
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
type Message = ConversationTimeline["messages"][number];
/** The message the next local preview is for, and how it came to be picked. */
interface Picked {
  readonly id: string;
  readonly origin: "default" | "chosen" | "library";
}
/**
 * The one automatic step still owed to the user's last click. It is carried out
 * through the same guarded calls as the buttons, and is dead as soon as
 * `generation` moves on: any input, route or material change drops it, and so
 * does any source change from outside this page's current selection or discard.
 */
type Next =
  | { readonly step: "timeline"; readonly generation: number; readonly pages: number; readonly whole: boolean }
  | { readonly step: "library"; readonly generation: number }
  | { readonly step: "preview"; readonly generation: number };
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
/** Conversations up to this many messages are read to the end before a default target is picked. */
const WHOLE_LIMIT = 250;
/** Follow-up pages use the largest page the core allows, so five of them cover WHOLE_LIMIT. */
const WHOLE_PAGE = 50;
const WHOLE_PAGES = 5;
const sameConversation = (left: ConversationTimeline["conversation"], right: ConversationTimeline["conversation"]): boolean =>
  left.namespace_id === right.namespace_id && left.conversation_ref === right.conversation_ref;
const replyable = (row: Message): boolean => row.direction === "incoming" && row.availability === "available";
/** The core refuses a whole fragment, target included, that is longer than this many characters. */
const FRAGMENT_CHARS = 4000;
/** Why the walk back from the target ended before the number of messages asked for. */
type Stop = Exclude<Message["availability"], "available"> | "unknown" | "total";
const STOPPED: Record<Stop, string> = {
  no_body: "再往前的那条消息没有正文",
  too_large: "再往前的那条消息正文超出上限",
  unavailable: "再往前的那条消息来源不可用",
  unknown: "再往前的那条消息字数未知",
  total: `加上再往前的那条消息，合计会超过 ${FRAGMENT_CHARS} 字`,
};
const counted = (chars: number | null): chars is number => typeof chars === "number" && Number.isInteger(chars) && chars >= 0;
/**
 * How many of the messages right before the target the core will accept, read
 * from metadata alone: at most `wanted`, ending before the first message that
 * has no usable body or would take the fragment past FRAGMENT_CHARS. It only
 * shortens: it never skips a message and never exceeds `wanted`. `stop` is null
 * when nothing was cut short, which includes the conversation starting there.
 * Null when the target, or its own length, is not in the metadata read.
 */
function carriable(messages: readonly Message[], target: string, wanted: number): { readonly preceding: number; readonly stop: Stop | null } | null {
  const at = messages.findIndex((row) => row.event_id === target);
  const own = at < 0 ? null : messages[at]!.body_chars;
  if (!counted(own)) return null;
  let total = own; let preceding = 0;
  while (preceding < wanted) {
    const row = messages[at - preceding - 1];
    if (row === undefined) break;
    if (row.availability !== "available") return { preceding, stop: row.availability };
    if (!counted(row.body_chars)) return { preceding, stop: "unknown" };
    if (total + row.body_chars > FRAGMENT_CHARS) return { preceding, stop: "total" };
    total += row.body_chars; preceding += 1;
  }
  return { preceding, stop: null };
}

/** Local text is never assembled into an outbound request by this component. */
export function DraftConversation({ Confirmation, renderResult, initialTarget }: DraftConversationProps): React.JSX.Element {
  const [intent, setIntent] = useState<ReplyIntent>({ kind: "answer_only", note: "" });
  const lane = useSyncExternalStore(draftLane.subscribe, draftLane.snapshot);
  const execution = useSyncExternalStore(draftOperationFlow.subscribe, draftOperationFlow.snapshot);
  const [list, setList] = useState<ConversationList | null>(null);
  // "owed": the first page of the list is read once the lane is free;
  // "reading": that read is in flight. It is owed once after mounting without a
  // library target and once per press of the list button. A source or input
  // change replaces any in-flight read with one for the current source.
  const [listWanted, setListWanted] = useState<"owed" | "reading" | null>(initialTarget == null ? "owed" : null);
  const [chosen, setChosen] = useState<Conversation | null>(null);
  const [timeline, setTimeline] = useState<ConversationTimeline | null>(null);
  const [picked, setPicked] = useState<Picked | null>(null);
  const [next, setNext] = useState<Next | null>(null);
  const [preceding, setPreceding] = useState("6");
  const [segment, setSegment] = useState<ConversationSegment | null>(null);
  // Set and cleared together with `segment`: what was wanted, what was asked of the core, and why it was less.
  const [shortened, setShortened] = useState<{ readonly wanted: number; readonly asked: number; readonly stop: Stop } | null>(null);
  const [usable, setUsable] = useState(false);
  const [plan, setPlan] = useState<E1DraftPlan | null>(null);
  const [result, setResult] = useState<Draft | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState<Refusal | null>(null);
  const [reading, setReading] = useState(false);
  const [metadataRefresh, setMetadataRefresh] = useState<"owed" | "reading" | null>(null);
  const [stalePlan, setStalePlan] = useState(false);
  const live = useRef(false);
  const generation = useRef(0);
  const segmentRef = useRef<ConversationSegment | null>(null);
  const planRef = useRef<E1DraftPlan | null>(null);
  const address = getRouteAddress();
  const material = draftMaterialSelection.generation();
  const [renderedSource, setRenderedSource] = useState(getDraftSourceRevision);
  const retrieved = useRef<string | null>(null);
  const executionOwner = useRef<{ readonly id: string; readonly generation: number } | null>(null);
  const submitted = useRef<string | null>(null);
  const sourceOwner = useRef(Symbol("conversation draft"));
  const selecting = useRef(false);
  const count = Number(preceding);
  const validRange = preceding.trim() !== "" && Number.isInteger(count) && count >= 0 && count <= 9;

  const clearDraft = useCallback((): void => {
    generation.current += 1;
    executionOwner.current = null;
    segmentRef.current = null; planRef.current = null;
    // An owed automatic step belongs to the generation that just ended.
    setSegment(null); setShortened(null); setUsable(false); setPlan(null); setResult(null); setError(null); setReading(false); setNext(null);
  }, []);
  const invalidate = useCallback((): void => {
    clearDraft(); setList(null); setChosen(null); setTimeline(null); setPicked(null);
    setMetadataRefresh(null); setStalePlan(false);
    setListWanted((wanted) => wanted === "reading" ? null : wanted);
  }, [clearDraft]);
  useEffect(() => {
    live.current = true;
    let source = getDraftSourceRevision();
    const releaseDraft = (includePendingSelection: boolean): void => {
      const task = submitted.current;
      submitted.current = null;
      const held = segmentRef.current !== null || planRef.current !== null || task !== null
        || (includePendingSelection && selecting.current);
      if (held && (task === null || !draftOperationFlow.retains(task))) requestDraftDiscard();
    };
    const unsubscribe = subscribeDraftSource((revision, owner) => {
      if (revision === source) return;
      source = revision; setRenderedSource(revision);
      if (owner === sourceOwner.current) return;
      if (planRef.current !== null) setStalePlan(true);
      submitted.current = null;
      selecting.current = false;
      clearDraft();
      setListWanted((wanted) => wanted === "reading" ? "owed" : wanted);
      setMetadataRefresh("owed");
    });
    // The hash change clears display state before the shell unmounts this route.
    const unsubscribeRoute = subscribeRouteAddress(() => { releaseDraft(false); invalidate(); });
    const unsubscribeMaterial = draftMaterialSelection.subscribe(() => { submitted.current = null; draftOperationFlow.abandon(); invalidate(); });
    return () => {
      live.current = false; generation.current += 1;
      unsubscribe(); unsubscribeRoute(); unsubscribeMaterial();
      releaseDraft(true);
      segmentRef.current = null; planRef.current = null;
    };
  }, [clearDraft, invalidate]);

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
  /** Keep the selection after a confirmed discard. An unknown receipt pauses the lane. */
  const discardHeld = (): void => {
    const slot = draftLane.begin("discard");
    if (slot === null) { requestDraftDiscard(); return; }
    const owner = sourceOwner.current;
    void Promise.resolve().then(() => discardDraft(owner)).then(() => true, () => false).then((confirmed) => {
      if (live.current && !confirmed) invalidate();
      draftLane.finish(slot, !confirmed);
    });
  };
  const changedInput = (): void => {
    const held = segmentRef.current !== null || planRef.current !== null || draftLane.isPreparing() || draftOperationFlow.retains();
    submitted.current = null; draftOperationFlow.abandon();
    clearDraft();
    setStalePlan(false);
    setListWanted((wanted) => wanted === "reading" ? "owed" : wanted);
    setMetadataRefresh((refresh) => refresh === "reading" ? "owed" : refresh);
    if (held) discardHeld();
  };
  const fail = (problem: unknown): void => {
    // A refused or failed step ends the automatic sequence; nothing is retried.
    setNext(null); setListWanted((wanted) => wanted === "reading" ? null : wanted);
    setError(problem instanceof DraftSourceChangedError
      ? { reason_code: "SOURCE_CHANGED", explanation: "来源或授权已变化，请重新读取会话并选择片段。" }
      : asRefusal(problem));
  };

  const read = <T,>(work: () => Promise<T>, deliver: (value: T) => void): void => {
    if (!scopeCurrent() || reading || lane.busy || hasPendingSourceChanges()) return;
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
        if (replacesSource) { selecting.current = true; delivery = ownership(); }
        const value = await pending;
        const current = owns(delivery);
        draftLane.finish(slot, false);
        if (current && owns(delivery)) deliver(value);
      } catch (problem: unknown) {
        const current = owns(delivery);
        draftLane.finish(slot, !replacesSource && !isDraftRefusal(problem) && !(problem instanceof DraftSourceChangedError));
        if (current && owns(delivery)) { setUsable(false); segmentRef.current = null; fail(problem); }
      } finally {
        if (replacesSource) selecting.current = false;
      }
    });
  };

  const readList = async (after?: string): Promise<ConversationList> => {
    const value = await listConversations(after === undefined ? {} : { after });
    const rows = after === undefined ? value.conversations : [...(list?.conversations ?? []), ...value.conversations];
    if (new Set(rows.map((row) => JSON.stringify(row.conversation))).size !== rows.length) throw new Error("会话列表重复，未采用。请重新读取。");
    return { ...value, conversations: rows };
  };
  const load = (after?: string): void => read(() => readList(after), (value) => {
    setList(value);
    if (after === undefined) setListWanted(null);
  });
  const reload = (): void => {
    if (!controlsCurrent()) return;
    changedInput(); setChosen(null); setTimeline(null); setPicked(null); setListWanted("owed");
  };
  const startLibrary = (): void => {
    if (!controlsCurrent() || initialTarget == null) return;
    changedInput(); setChosen(null); setTimeline(null); setPicked(null);
    setNext({ step: "library", generation: generation.current });
  };
  const locate = (): void => {
    if (initialTarget == null) return;
    const hint = initialTarget;
    read(async () => {
      const value = await libraryItem({ namespace_id: hint.namespace_id, event_id: hint.event_id });
      const item = value.item;
      if (item.namespace_id !== hint.namespace_id || item.event_id !== hint.event_id || item.conversation_ref !== hint.conversation_ref
        || item.venue !== "direct" || item.direction !== "incoming" || item.availability !== "available") throw new Error("这条定位不是当前可用的一对一收到消息，未选入起草。");
      const conversation = { namespace_id: item.namespace_id, conversation_ref: item.conversation_ref };
      const page = await conversationTimeline({ conversation });
      if (!sameConversation(page.conversation, conversation)) throw new Error("时间线与资料库定位不一致，未显示。");
      return { item, page, conversation };
    }, ({ item, page, conversation }) => {
      setChosen({ conversation, source: item.source, peer_contact_id: item.sender_contact_id, peer_label: "资料库所选会话", message_count: page.messages.length, last_occurred_at: item.occurred_at ?? "时间未知" });
      // The checked library message is the target even when the first page of
      // metadata does not list it; the local preview is the next owed step.
      setTimeline(page); setPicked({ id: hint.event_id, origin: "library" });
      setNext({ step: "preview", generation: generation.current });
    });
  };
  const choose = (value: Conversation): void => {
    if (!controlsCurrent() || lane.busy || reading || !list?.conversations.includes(value)) return;
    changedInput(); setChosen(value); setTimeline(null); setPicked(null);
    setNext({ step: "timeline", generation: generation.current, pages: 0, whole: value.message_count <= WHOLE_LIMIT });
  };
  const readTimeline = async (value: Conversation, previous: ConversationTimeline | null = null, limit?: number): Promise<ConversationTimeline> => {
    const after = previous?.next_after_event_id;
    const page = await conversationTimeline({ conversation: value.conversation,
      ...(after == null ? {} : { after_event_id: after }), ...(limit === undefined ? {} : { limit }) });
    if (!sameConversation(page.conversation, value.conversation)) throw new Error("时间线与所选会话不一致，未显示。");
    if (previous === null) return page;
    const messages = [...previous.messages, ...page.messages];
    if (new Set(messages.map((row) => row.event_id)).size !== messages.length) throw new Error("时间线事件重复，未采用。请重新读取。");
    return { ...page, messages };
  };
  const moreMessages = (limit?: number): void => {
    if (!controlsCurrent() || chosen === null || timeline?.next_after_event_id == null) return;
    read(() => readTimeline(chosen, timeline, limit), setTimeline);
  };
  const refreshMetadata = (refreshList: boolean): void => {
    const ticket = ownership();
    const refreshTimeline = async (value: Conversation): Promise<ConversationTimeline> => {
      let page = await readTimeline(value);
      while (owns(ticket) && page.next_after_event_id !== null && page.messages.length < (timeline?.messages.length ?? 0)) {
        const more = await readTimeline(value, page, WHOLE_PAGE);
        if (more.messages.length === page.messages.length) return more;
        page = more;
      }
      return page;
    };
    read(() => Promise.allSettled([
      refreshList ? readList() : null,
      chosen === null ? null : refreshTimeline(chosen),
    ]), ([conversations, messages]) => {
      setMetadataRefresh(null);
      if (refreshList) setListWanted(null);
      if (conversations.status === "fulfilled" && conversations.value !== null) {
        setList(conversations.value);
        if (chosen !== null) {
          const updated = conversations.value.conversations.find((row) => sameConversation(row.conversation, chosen.conversation));
          if (updated !== undefined) setChosen(updated);
        }
      }
      if (messages.status === "fulfilled") setTimeline(messages.value);
      else { setTimeline(null); fail(messages.reason); }
      if (conversations.status === "rejected") fail(conversations.reason);
    });
  };
  /** A target is either a replyable message in the metadata already read, or the library message checked by this page. */
  const previewable = (choice: Picked): boolean => timeline !== null && (choice.origin === "library"
    ? initialTarget != null && choice.id === initialTarget.event_id
    : timeline.messages.some((row) => row.event_id === choice.id && replyable(row)));
  const preview = (choice: Picked | null = picked): void => {
    if (!controlsCurrent() || metadataRefresh !== null || hasPendingSourceChanges()
      || chosen === null || choice === null || !validRange || !previewable(choice)) return;
    const expected = chosen; const expectedTarget = choice.id;
    // The one place the range is decided, for every origin and for automatic and
    // manual previews alike. `fit` is null when the target is not in the metadata
    // read (a library target beyond the pages read): then the number is sent as filled in.
    const wanted = count;
    const fit = timeline === null ? null : carriable(timeline.messages, expectedTarget, wanted);
    const asked = fit === null ? wanted : fit.preceding;
    changedInput(); setPicked(choice);
    // A fragment that was still held is being discarded first; the preview is owed once that has settled.
    if (draftLane.snapshot().busy) { setNext({ step: "preview", generation: generation.current }); return; }
    perform("prepare", () => selectConversationSegment({ conversation: expected.conversation, target_event_id: expectedTarget, preceding: asked }, sourceOwner.current).then((value) => {
      if (value.namespace_id !== expected.conversation.namespace_id || value.source !== expected.source || value.contact_id !== expected.peer_contact_id
        || value.target_event_id !== expectedTarget || value.messages.at(-1)?.event_id !== expectedTarget || value.messages.at(-1)?.direction !== "incoming"
        || value.message_count !== value.messages.length || value.message_count < 1 || value.message_count > asked + 1
        || new Set(value.messages.map((row) => row.event_id)).size !== value.messages.length
        || value.total_chars !== value.messages.reduce((sum, row) => sum + Array.from(row.body).length, 0) || value.total_chars > 4000) {
        throw { reason_code: "invalid_segment", explanation: "片段返回的范围或字数与本次选择不一致，未显示。" } satisfies Refusal;
      }
      return value;
    }), (value) => {
      segmentRef.current = value; setSegment(value); setUsable(true);
      setShortened(fit === null || fit.stop === null ? null : { wanted, asked, stop: fit.stop });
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
      submitted.current = executionOwner.current.id;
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
  /**
   * Local reads and the local preview only. This never prepares a model request
   * and never approves one: those stay behind their own buttons.
   */
  const proceed = useEffectEvent((): void => {
    if (reading || lane.busy || draftLane.snapshot().busy || !scopeCurrent() || hasPendingSourceChanges()) return;
    if (metadataRefresh === "owed") {
      const refreshList = list !== null || listWanted === "owed";
      if (refreshList || chosen !== null) {
        setMetadataRefresh("reading");
        if (refreshList) setListWanted("reading");
        refreshMetadata(refreshList);
      } else setMetadataRefresh(null);
      return;
    }
    if (listWanted === "owed") {
      setListWanted("reading"); load();
      return;
    }
    if (next === null) return;
    if (next.generation !== generation.current || !controlsCurrent()) { setNext(null); return; }
    if (next.step === "library") { setNext(null); locate(); return; }
    if (next.step === "preview") {
      setNext(null);
      if (validRange && !lane.uncertain) preview();
      return;
    }
    if (chosen === null) { setNext(null); return; }
    if (timeline === null) { read(() => readTimeline(chosen), setTimeline); return; }
    if (!next.whole) { setNext(null); return; }
    if (timeline.next_after_event_id !== null) {
      if (next.pages >= WHOLE_PAGES) { setNext(null); return; }
      setNext({ ...next, pages: next.pages + 1 }); moreMessages(WHOLE_PAGE);
      return;
    }
    setNext(null);
    const latest = [...timeline.messages].reverse().find(replyable);
    if (latest === undefined) return;
    const choice: Picked = { id: latest.event_id, origin: "default" };
    setPicked(choice);
    if (validRange && !lane.uncertain) preview(choice);
  });
  const sourcePending = hasPendingSourceChanges();
  useEffect(() => {
    if (reading || lane.busy || sourcePending || (listWanted !== "owed" && next === null && metadataRefresh !== "owed")) return;
    let cancelled = false;
    void Promise.resolve().then(() => { if (!cancelled) proceed(); });
    return () => { cancelled = true; };
  }, [reading, lane.busy, listWanted, next, metadataRefresh, sourcePending, renderedSource, timeline]);
  const target = picked?.id ?? "";
  const working = reading || next !== null || listWanted === "owed";
  const fetching = reading || listWanted === "owed" || (next !== null && next.step !== "preview");
  // A read that is owed but cannot start yet: the lane is held, or a source write elsewhere has not settled.
  const waiting = !reading && (lane.busy || (listWanted === "owed" && hasPendingSourceChanges()));
  const listed = chosen !== null && list?.conversations.some((row) => sameConversation(row.conversation, chosen.conversation)) === true;
  const basis = segment !== null && picked?.id === segment.target_event_id ? picked.origin : null;
  const carried = segment === null ? 0 : segment.message_count - 1;
  // Counts and metadata only, never body text. Shown as long as the fragment it describes is on screen, used up or not.
  const shortNote = segment === null || shortened === null ? null
    : carried === shortened.asked
      ? `这次要的是目标前 ${shortened.wanted} 条，实际带了前 ${carried} 条：${STOPPED[shortened.stop]}。这里只缩短范围，不会跳过它去取更早的消息。`
      : `这次要的是目标前 ${shortened.wanted} 条，按消息元数据只请求了前 ${shortened.asked} 条：${STOPPED[shortened.stop]}；实际带了前 ${carried} 条。`;
  const pickedAt = timeline?.messages.findIndex((row) => row.event_id === target) ?? -1;
  // The default is the latest replyable message; say so when a newer incoming one had to be passed over.
  const passedOver = picked?.origin === "default" && timeline !== null && pickedAt >= 0
    && timeline.messages.slice(pickedAt + 1).some((row) => row.direction === "incoming");
  let timelineNote: ReactNode = null;
  if (timeline !== null && chosen !== null && !working) {
    if (picked?.origin === "library" && !timeline.messages.some((row) => row.event_id === picked.id)) {
      timelineNote = <p>本次目标是资料库所选的那条消息，它不在上面已显示的消息里。改选上面的消息会换掉这个目标。这种情况下算不出它前面能带几条，所以按填写的条数请求；其中有不可用的消息或合计超过 {FRAGMENT_CHARS} 字时，预览会被整段拒绝，可以把条数改小再预览。</p>;
    } else if (timeline.next_after_event_id !== null && listed && (chosen.message_count > WHOLE_LIMIT || timeline.messages.length >= WHOLE_LIMIT)) {
      timelineNote = <p>这个会话较长（{chosen.message_count > WHOLE_LIMIT ? `${chosen.message_count} 条` : `超过 ${timeline.messages.length} 条`}），这里从最早的消息开始显示。要回复最近的消息，可以在资料库里找到那条消息，再点“选择这条消息开始回复”。<a href="#/library">去资料库找这条消息</a></p>;
    } else if (timeline.next_after_event_id !== null && listed && picked === null) {
      timelineNote = <p>消息还没有读完，所以没有默认选中目标。可以点“继续读取消息元数据”接着读，或重新点一次这个会话。</p>;
    } else if (timeline.next_after_event_id === null && picked === null && !timeline.messages.some(replyable)) {
      timelineNote = <p>这个会话里没有正文可用的收到消息，所以没有默认目标，也没有自动预览。</p>;
    }
  }

  return <WorkspaceLayout sources={<section className="panel" aria-labelledby="conversation-heading">
      <h2 id="conversation-heading">选择已导入的一对一会话</h2>
      {initialTarget == null ? null : <>
        {picked?.origin === "library"
          ? <p>已按资料库定位核对并选中这条消息；改条数后可以重新预览。</p>
          : <p>资料库定位只是一条导航提示，尚未选择任何起草材料。点下面的按钮才会核对这条消息，并在本机预览它和它前面的连续消息。</p>}
        <button type="button" disabled={reading || lane.busy} onClick={startLibrary}>读取并预览资料库所选消息</button>
      </>}
      <p>{initialTarget == null ? "进入本模式会先读取本机已导入的一对一会话列表。" : "从资料库进入时不会自动读取会话列表。"}点一个不超过 {WHOLE_LIMIT} 条的会话，会默认选中其中最近一条正文可用的收到消息，并在本机预览它和它前面的连续消息；更长的会话先显示最早的一页，不默认选中；可以改选目标或条数后重新预览。本模式不合并手选记忆、统计或辅助事项。</p>
      <button type="button" disabled={reading || lane.busy} onClick={reload}>读取已导入的一对一会话</button>
      {fetching ? <p role="status">{waiting ? "正在等上一步操作结束，结束后再读取本地会话元数据…" : "正在读取本地会话元数据…"}</p> : null}
      {list === null ? null : <><p>{list.notice}</p>{list.conversations.length === 0 ? <p>没有可用的一对一会话。</p> : <ul>{list.conversations.map((row) => <li key={JSON.stringify(row.conversation)}>
        <button type="button" disabled={reading || lane.busy} onClick={() => choose(row)}>选择会话：{row.peer_label}（{row.source}）</button>
        <span> {row.message_count} 条；最近 {row.last_occurred_at}</span>
      </li>)}</ul>}{list.next_cursor === null ? null : <button type="button" disabled={reading || lane.busy} onClick={() => { if (controlsCurrent()) load(list.next_cursor!); }}>继续读取会话</button>}</>}
      {chosen === null ? null : <><p>当前会话：{chosen.peer_label}；来源 {chosen.source}。</p><details><summary>会话技术详情</summary><p>命名空间 {chosen.conversation.namespace_id}；会话 {chosen.conversation.conversation_ref}</p></details></>}
      {timeline === null ? null : <><p>{timeline.notice}</p><ul aria-label="会话消息元数据">{timeline.messages.map((row) => <li key={row.event_id}>
        <label><input type="radio" name="conversation-target" aria-label={`目标消息：${row.event_id}`} checked={target === row.event_id}
          disabled={!replyable(row)}
          onChange={() => { if (!controlsCurrent()) return; changedInput(); setPicked({ id: row.event_id, origin: "chosen" }); }} />
          {row.direction === "incoming" ? "对方" : "本人"}；{row.occurred_at}；{row.body_chars ?? "未知"} 字；{AVAILABILITY[row.availability]}</label>
      </li>)}</ul>{timeline.next_after_event_id === null ? null : <button type="button" disabled={reading || lane.busy} onClick={() => moreMessages()}>继续读取消息元数据</button>}{timelineNote}</>}
      <details><summary>调整前文范围</summary>
        <label className="field" htmlFor="conversation-preceding">包含目标前面的连续消息条数</label>
        <input id="conversation-preceding" type="number" min={0} max={9} step={1} value={preceding}
          onChange={(event) => { if (!scopeCurrent()) return; changedInput(); setPreceding(event.target.value); }} />
        <p>默认取前 6 条，含目标最多 10 条、4000 个 Unicode 字符。遇到不可用的消息或达到字数上限时，实际范围与原因会显示在“本次用了什么”。</p>
      </details>
      <button type="button" disabled={picked === null || !previewable(picked) || !validRange || reading || lane.busy || lane.uncertain
        || metadataRefresh !== null || hasPendingSourceChanges()} onClick={() => preview()}>在本机预览所选片段</button>
    </section>} context={<section className="panel"><h2>本次用了什么</h2>
      {segment === null ? <p>还没有在本机预览任何片段，所以还没有选入材料。</p>
        : <p>{basis === "default" ? "默认选入了" : basis === "library" ? "按资料库所选消息选入了" : basis === "chosen" ? "已明确选择" : "已选入"} {segment.message_count} 条连续消息，共 {segment.total_chars} 个字符。{usable ? "本次选材可用。" : "选材已消费或失效。"}</p>}
      {shortNote === null ? null : <p>{shortNote}</p>}
      <h2>为什么用</h2>
      <p>{picked?.origin === "default" ? `默认选中了最近一条收到的消息及其前面的连续消息，可改选；${passedOver ? "更新的收到消息没有可用正文，所以没有选它；" : ""}`
        : picked?.origin === "library" ? "你在资料库里选的那条收到消息及紧邻的上文，"
        : picked?.origin === "chosen" ? "你明确选中的收到消息及紧邻的上文，"
        : "只用一条收到的消息及紧邻的上文，"}用于理解这一次回复；不混入其他会话、手选记忆或统计。</p>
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
    {stalePlan ? <p role="status">资料有更新</p> : null}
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
    {plan === null ? null : <Confirmation key={plan.preparation_id} plan={plan} onApprove={() => approve(plan)}
      onCarryOriginal={() => prepare(true, plan)} onAbandon={() => discardPlan(plan)} segment />}
  </WorkspaceLayout>;
}
