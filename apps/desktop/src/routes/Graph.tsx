/**
 * 人脉图. Who Soul has seen you talk to, how often, and what says so.
 *
 * Two things this screen deliberately does not show. It shows no names: a
 * person's label is sealed text in the store and the initial graph metadata
 * never opens that name seal, so people are told apart by the leading
 * characters of an identifier digest. The separate source viewer can show
 * one event body only after an explicit second click. And the graph says
 * nothing about what anybody is like — the
 * summary underneath is the core's sentences and the evidence rows behind
 * them, it carries 工作假设，非临床结论 from the core, and every sentence in
 * it was built on the other side of the IPC where `soul-policy`'s denylist
 * could see it. Where those sentences came from is on screen, and the
 * distinction the wording has to keep is which of them this machine derived:
 * the points are counts with rows behind them, and the one line an endpoint
 * may have written is the endpoint's own sentence rather than a rewrite of
 * anything — the core cannot verify that it is one, so this screen does not
 * say it is.
 *
 * ## Correcting a tie
 *
 * The band under each tie is a working hypothesis, and constraint 10 rules out
 * one the user cannot overrule. So the three band words are buttons, the same
 * way the profile page's axis positions are, and the screen keeps showing what
 * the counts say after a correction: a lock the user can see the machine
 * disagreeing with is the only kind that is honest about what it did. What a
 * correction fixes is the one word; the counts beside it go on accumulating
 * and a later rebuild recomputes them without moving the band, which is why
 * there is a way back out to them as well.
 *
 * Agreeing with the band is a correction too. `soul_graph::correct_tie` locks
 * whatever band it is handed, including the one already in force, so pressing
 * the current word on an unlocked tie pins it: the counts go on accumulating
 * and the next rebuild leaves the word alone. Greying that button would have
 * left the only route to it 改成别的再改回来, which writes a `UserCorrection`
 * asserting a band the user never held. It is grey once the tie is locked,
 * because there the press really would restate a verdict already recorded.
 *
 * A correction is a write, so the whole graph comes back from the core rather
 * than being patched here — the band, the lock and the evidence rows behind
 * that edge all move, and a screen that updated one of them itself would be
 * guessing at the other two. Same shape as `Profile.tsx`, for the same reason.
 *
 * The band row is grey on a tie touching somebody who has been forgotten. A
 * forget leaves the relationship row and its evidence standing — deleting them
 * would take this whole page down, because the core resolves every id on every
 * edge — so the stale tie is still drawn with counts and a band. The core
 * refuses the write now, and this is the same fact said where the user is
 * looking: live buttons whose only outcome is a refusal invite the press.
 */

import { useCallback, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";

import {
  subscribeExternalSource,
  hasPendingSourceChanges,
  getExternalSourceRevision,
  correctTie,
  DraftSourceChangedError,
  getDraftSourceRevision,
  peopleGraph,
  personSummary,
  releaseTie,
  subscribeDraftSource,
  SummarySourceChangedError,
  type PeopleGraph,
  type PersonNode,
  type PersonSummary,
  type Refusal,
  type TieEdge,
  type EvidenceRow,
} from "../core";
import { asRefusal, Refused } from "../refusal";
import { GraphRequests } from "./graphRequests";
import { parseGraphTarget, resolveGraphTarget } from "./graphTarget";
import { EvidenceSourceViewer, type EvidenceSelection } from "./EvidenceSourceViewer";

/**
 * The band, in words. COPY_ZH allows only 弱 / 中等 / 强 for a档位; the
 * counts sit beside it so the reader can check the observation, not a
 * homemade scale (较少 / 较多).
 */
const BAND: Record<string, string> = {
  weak: "弱",
  moderate: "中等",
  strong: "强",
};

/**
 * The bands a correction may name, weakest first.
 *
 * Read off [`BAND`] rather than written out a second time: the three words are
 * COPY_ZH's whole vocabulary for a 档位, and a fourth key here would be a word
 * the core refuses anyway — `graph::band_named` is a closed set of the same
 * three.
 */
const BANDS: readonly string[] = Object.keys(BAND);

/** The shapes `soul-graph` will admit to seeing. It names no relationships. */
const TIE_TYPE: Record<string, string> = {
  direct: "一对一说过话",
  group_only: "只在多人会话里出现",
  reciprocal: "两边都发过",
  one_sided: "只有一边发过",
};

/**
 * Where the summary text came from. The codes are `PersonSummaryView.source`.
 *
 * `user_endpoint` used to read 这一份是你自己的端点根据本机统计改写的, which was
 * a claim nobody had checked: the core sends the counts and asks for a
 * rewrite, and an endpoint that answers with something else entirely was
 * getting its sentence displayed under this machine's provenance.
 * `soul-draft` now drops an answer that states a figure the counts do not or
 * that has nothing to do with them, and what survives that is still the
 * endpoint's own sentence — so this says whose sentence it is, and how little
 * was checked, rather than claiming it was derived here.
 */
const SUMMARY_SOURCE: Record<string, string> = {
  counts: "这一份是本机根据往来次数写的统计。",
  user_endpoint:
    "这一份里带证据的每一条仍然是本机根据往来次数算的；最后「整体来看」那一句是你自己的端点写的，本机只挡下了新出现的数字和跑题的回答，没有替你核对它说得对不对。",
};

function words(source: Record<string, string>, key: string): string {
  return source[key] ?? key;
}

export function Graph(): React.JSX.Element {
  const [graph, setGraph] = useState<PeopleGraph | null>(null);
  const graphValue = useRef<PeopleGraph | null>(null);
  const [evidenceSelection, setEvidenceSelection] = useState<EvidenceSelection | null>(null);
  const evidenceSelectionRef = useRef<EvidenceSelection | null>(null);
  const evidenceGeneration = useRef(0);
  const getEvidenceSelection = useCallback((): EvidenceSelection | null => evidenceSelectionRef.current, []);
  const closeEvidence = useCallback((expected: EvidenceSelection): void => {
    if (evidenceSelectionRef.current !== expected) return;
    evidenceGeneration.current += 1; evidenceSelectionRef.current = null; setEvidenceSelection(null);
    if (expected.hash === window.location.hash && expected.source === getDraftSourceRevision() && expected.opener.isConnected) expected.opener.focus();
  }, []);
  const [refusal, setRefusal] = useState<Refusal | null>(null);
  const [summary, setSummary] = useState<PersonSummary | null>(null);
  const [summaryRefusal, setSummaryRefusal] = useState<Refusal | null>(null);
  const [tieRefusal, setTieRefusal] = useState<Refusal | null>(null);
  const [busy, setBusy] = useState(false);
  const requests = useRef(new GraphRequests());
  const [summaryContact, setSummaryContact] = useState<string | null>(null);
  const [summaryChanged, setSummaryChanged] = useState(false);
  const [targetHash, setTargetHash] = useState(() => window.location.hash);
  const targetHashRef = useRef(targetHash);
  const targetGeneration = useRef(0);
  const readGeneration = useRef(0);
  const pendingRead = useRef<number | null>(null);
  const [readAttempt, setReadAttempt] = useState(0);
  const [readStale, setReadStale] = useState(false);
  const [targetStale, setTargetStale] = useState(false);
  const [targetWriteConfirmed, setTargetWriteConfirmed] = useState(false);
  const targetHeading = useRef<HTMLHeadingElement>(null);
  const renderedSource = useSyncExternalStore(subscribeDraftSource, getDraftSourceRevision);
  const externalRefresh = useRef(false);
  const target = parseGraphTarget(targetHash);
  const resolution = graph === null ? null : resolveGraphTarget(graph, target);
  const targetRelationship = resolution?.kind === "ready" ? resolution.tie.relationship_id : null;

  useLayoutEffect(() => {
    const lifecycle = requests.current;
    lifecycle.activate();
    let live = true;
    let source = getDraftSourceRevision();
    const unsubscribe = subscribeDraftSource((next) => {
      if (next === source) return;
      source = next;
      evidenceGeneration.current += 1; evidenceSelectionRef.current = null; setEvidenceSelection(null);
      lifecycle.invalidateSummary();
      setSummary(null);
      setSummaryRefusal(null);
      setSummaryContact(null);
      setSummaryChanged(true);
      readGeneration.current += 1;
      if (parseGraphTarget(targetHashRef.current).kind !== "none") setTargetStale(true);
      else if (pendingRead.current !== null) {
        pendingRead.current = null;
        setReadStale(true);
      }
      if (externalRefresh.current && !hasPendingSourceChanges()) setReadAttempt((value) => value + 1);
    });
    const unsubscribeExternal = subscribeExternalSource(() => {
      externalRefresh.current = true;
      graphValue.current = null; setGraph(null);
      if (!hasPendingSourceChanges()) setReadAttempt((value) => value + 1);
    });
    const navigate = (): void => {
      if (!live || targetHashRef.current === window.location.hash) return;
      targetHashRef.current = window.location.hash;
      targetGeneration.current += 1;
      evidenceGeneration.current += 1; evidenceSelectionRef.current = null; setEvidenceSelection(null);
      readGeneration.current += 1;
      pendingRead.current = null;
      lifecycle.invalidateSummary();
      graphValue.current = null; setGraph(null); setRefusal(null); setSummary(null); setSummaryRefusal(null); setSummaryContact(null);
      setTieRefusal(null); setTargetWriteConfirmed(false); setTargetStale(false); setReadStale(false); setTargetHash(window.location.hash);
    };
    window.addEventListener("hashchange", navigate);
    return () => {
      live = false;
      unsubscribe();
      unsubscribeExternal();
      window.removeEventListener("hashchange", navigate);
      readGeneration.current += 1;
      pendingRead.current = null;
      evidenceGeneration.current += 1; evidenceSelectionRef.current = null;
      lifecycle.deactivate();
    };
  }, []);

  useEffect(() => {
    if (externalRefresh.current && hasPendingSourceChanges()) return;
    const ticket = ++readGeneration.current;
    const source = getDraftSourceRevision();
    if (parseGraphTarget(targetHash).kind === "invalid") return;
    const current = (): boolean => ticket === readGeneration.current && targetHashRef.current === targetHash
      && window.location.hash === targetHash && source === getDraftSourceRevision();
    pendingRead.current = ticket;
    void Promise.resolve().then(() => {
      if (!current()) return null;
      if (externalRefresh.current) {
        if (hasPendingSourceChanges()) return null;
        externalRefresh.current = false;
        setTargetStale(false);
        setReadStale(false);
        setRefusal(null);
      }
      return peopleGraph();
    }).then((value) => {
      if (value !== null && current()) {
        pendingRead.current = null;
        graphValue.current = value;
        setGraph(value);
      }
    }, (error: unknown) => {
      if (!current()) return;
      pendingRead.current = null;
      if (error instanceof DraftSourceChangedError && hasPendingSourceChanges()) externalRefresh.current = true;
      else setRefusal(asRefusal(error));
    });
    return () => {
      if (ticket === readGeneration.current) readGeneration.current += 1;
      if (pendingRead.current === ticket) pendingRead.current = null;
    };
  }, [targetHash, readAttempt]);

  useEffect(() => {
    if (targetRelationship === null || targetStale) return;
    const heading = targetHeading.current;
    const source = getDraftSourceRevision();
    const initialFocus = document.activeElement;
    // A native hash link can reset focus after the route commits. Move focus
    // after that navigation, while keeping ownership with this exact target.
    const frame = window.requestAnimationFrame(() => {
      if (targetHashRef.current === targetHash && window.location.hash === targetHash
        && source === getDraftSourceRevision() && heading?.isConnected && targetHeading.current === heading
        && document.activeElement === initialFocus) heading.focus();
    });
    return () => window.cancelAnimationFrame(frame);
  }, [targetHash, targetRelationship, targetStale]);

  /**
   * Both writes answer with the whole graph, so both are the same call.
   *
   * The person summary on screen goes with them. It was written from the
   * counts as they stood before this correction and it states the band among
   * them, so leaving it up would put a sentence from the machine's reading
   * underneath a lock that just overruled it — and the user has no way to
   * tell which of the two is current. It comes back by asking for it again.
   */
  const write = (change: () => Promise<PeopleGraph>): void => {
    if (targetHash !== targetHashRef.current || targetHash !== window.location.hash || renderedSource !== getDraftSourceRevision()) return;
    const request = requests.current.beginWrite();
    if (request === null) return;
    const generation = targetGeneration.current;
    const submittedExternalSource = getExternalSourceRevision();
    const current = (): boolean => generation === targetGeneration.current && targetHash === window.location.hash
      && submittedExternalSource === getExternalSourceRevision();
    setTargetWriteConfirmed(false);
    setBusy(true);
    setTieRefusal(null);
    setSummary(null);
    setSummaryRefusal(null);
    setSummaryContact(null);
    // A factory, not an already-started promise: a refused second click must
    // not reach the core. The async wrapper also catches synchronous throws.
    void (async () => {
      try {
        const value = await change();
        if (!requests.current.finishWrite(request)) return;
        setBusy(false);
        if (!current()) return;
        evidenceGeneration.current += 1; evidenceSelectionRef.current = null; setEvidenceSelection(null);
        graphValue.current = value;
        setGraph(value);
        if (parseGraphTarget(targetHash).kind === "selection") setTargetWriteConfirmed(true);
      } catch (error: unknown) {
        if (!requests.current.finishWrite(request)) return;
        setBusy(false);
        if (current()) setTieRefusal(asRefusal(error));
      }
    })();
  };

  const summarize = (contactId: string): void => {
    if (targetHash !== targetHashRef.current || targetHash !== window.location.hash || renderedSource !== getDraftSourceRevision()) return;
    const request = requests.current.beginSummary(contactId);
    if (request === null) return;
    setSummary(null);
    setSummaryRefusal(null);
    setSummaryContact(contactId);
    setSummaryChanged(false);
    void (async () => {
      try {
        const value = await personSummary(contactId);
        if (!requests.current.finishSummary(request)) return;
        setSummaryContact(null);
        if (value.contact_id !== request.contactId) {
          setSummaryRefusal({
            reason_code: "ROUTINE",
            explanation: "摘要返回的对象与本次选择不一致，未显示该结果。请重新选择。",
          });
          return;
        }
        setSummary(value);
      } catch (error: unknown) {
        if (!requests.current.finishSummary(request)) return;
        setSummaryContact(null);
        if (error instanceof SummarySourceChangedError) setSummaryChanged(true);
        else setSummaryRefusal(asRefusal(error));
      }
    })();
  };

  const openEvidence = (tie: TieEdge, evidenceId: string, opener: HTMLButtonElement): void => {
    if (graph === null || graphValue.current !== graph || targetHash !== targetHashRef.current || targetHash !== window.location.hash
      || renderedSource !== getDraftSourceRevision() || !tie.evidence.some((row) => row.evidence_id === evidenceId)) return;
    const self = graph.self_contact_id;
    const contact = tie.from_contact_id === self ? tie.to_contact_id : tie.to_contact_id === self ? tie.from_contact_id : null;
    if (contact === null || !graph.people.some((person) => person.contact_id === contact && !person.forgotten && !person.is_you)
      || !graph.people.some((person) => person.contact_id === self && !person.forgotten)) return;
    const label = (id: string): string => graph.people.find((person) => person.contact_id === id)?.identifier_hint || id;
    const selection: EvidenceSelection = {
      request: { contact_id: contact, relationship_id: tie.relationship_id, evidence_id: evidenceId },
      generation: ++evidenceGeneration.current, hash: targetHash, source: renderedSource, opener,
      fromHint: tie.from_contact_id === self ? "本人" : label(tie.from_contact_id), toHint: tie.to_contact_id === self ? "本人" : label(tie.to_contact_id),
    };
    evidenceSelectionRef.current = selection; setEvidenceSelection(selection);
  };

  if (target.kind === "invalid" || targetStale || resolution?.kind === "unavailable") return <>
    <UnavailableTarget />
    {busy ? <p role="status">本次手动修改仍在进行。定位失效不代表操作没有发生，请等待核心回复。</p> : null}
    {targetWriteConfirmed ? <p role="status">本次手动修改已收到核心回复。请明确清除旧定位，查看更新后的关系。</p> : null}
    {tieRefusal === null ? null : <Refused title="这次手动修改需要核对" refusal={tieRefusal} testId="tie-refusal-code" />}
  </>;

  if (readStale) return <section className="panel" role="status">
    <h2>资料已变更，这次读取已停止</h2>
    <p>旧读取的结果不会显示。请重新读取当前人脉图。</p>
    <button type="button" disabled={busy} onClick={() => { setReadStale(false); setRefusal(null); setReadAttempt((attempt) => attempt + 1); }}>重新读取人脉图</button>
  </section>;

  if (refusal !== null) {
    return <Refused title="这一次没有读成" refusal={refusal} testId="graph-refusal-code" />;
  }

  if (graph === null) {
    return (
      <section className="panel" aria-busy="true">
        <p>正在读本机的人脉图…</p>
      </section>
    );
  }

  const others = graph.people.filter((person) => !person.is_you && (resolution?.kind !== "ready" || person.contact_id === resolution.contact.contact_id));
  const ties = resolution?.kind === "ready" ? [resolution.tie] : graph.ties;
  const hint = (id: string): string => {
    const person = graph.people.find((row) => row.contact_id.toLowerCase() === id.toLowerCase());
    return person?.is_you ? "本人" : person?.identifier_hint || id;
  };
  /**
   * Everybody on this page who is a tombstone. A tie is read off both ends
   * because the view names two contact ids and says nothing about which of
   * them is you.
   */
  const forgotten = new Set(
    graph.people.filter((person) => person.forgotten).map((person) => person.contact_id),
  );

  return (
    <>
      {resolution?.kind === "ready" ? <section className="panel" role="status">
        <h2>当前联系人的证据条目定位</h2>
        <p>这个定位入口只核对此联系人当前关系中的指定证据元数据，不打开姓名。正文须另行明确点击单条来源查看；这里不认证旧洞察陈述或计数仍然有效。当前关系还可能有其它证据条目。</p>
        <p>联系对象：<code>{resolution.contact.contact_id}</code>；本机标识：{resolution.contact.identifier_hint}。</p>
        <a href="#/graph">清除定位，查看整个人脉图</a>
      </section> : null}
      <section className="panel" aria-labelledby="people-heading">
        <h2 id="people-heading">这台机器上看得见的人（{others.length}）</h2>
        <p className="muted">
          节点和边都是核心从你导入的往来记录里推出来的，不是谁填进去的。这一版不显示姓名：名字在库里是密封的，
          这个页面不去打开它。
        </p>
        {others.length === 0 ? (
          <p className="muted" data-testid="no-people">
            还没有可以显示的人。库里还没有往来记录可以推出关系：到「导入」页读一份你自己导出的聊天记录，
            人和关系会从那里面推出来。
          </p>
        ) : (
          <ul className="facts" data-testid="people-list">
            {others.map((person) => (
              <Person
                key={person.contact_id}
                person={person}
                busy={busy || summaryContact === person.contact_id}
                onSummarize={summarize}
              />
            ))}
          </ul>
        )}
      </section>

      {ties.length === 0 ? null : (
        <section className="panel" aria-labelledby="ties-heading">
          <h2 id="ties-heading">关系与证据（{ties.length}）</h2>
          <p className="muted" data-testid="ties-explanation">
            档位是核心按下面那些计数算出来的，是工作假设，不是对谁的判断。你觉得哪一条不对，
            就按下面的 弱 / 中等 / 强 改；改过之后这一档就锁住了，以后再导入、再重算也不会覆盖你，
            计数照旧继续累加。觉得现在这一档就对、不想让以后重算动它，就按当前那一档把它锁住。
            想让计数重新说话，按「按计数重新算」。
          </p>
          {tieRefusal === null ? null : (
            <Refused title="这一档没有改成" refusal={tieRefusal} testId="tie-refusal-code" />
          )}
          <ul className="facts" data-testid="ties-list">
            {ties.map((tie) => (
              <Tie
                key={tie.relationship_id}
                tie={tie}
                busy={busy}
                fromHint={hint(tie.from_contact_id)}
                toHint={hint(tie.to_contact_id)}
                targetHeading={resolution?.kind === "ready" ? targetHeading : undefined}
                targetEvidence={resolution?.kind === "ready" ? resolution.evidence : undefined}
                forgotten={
                  forgotten.has(tie.from_contact_id) || forgotten.has(tie.to_contact_id)
                }
                onCorrect={(band) => write(() => correctTie(tie.relationship_id, band))}
                onRelease={() => write(() => releaseTie(tie.relationship_id))}
                onSources={(id, opener) => openEvidence(tie, id, opener)}
                canViewSources={graph.self_contact_id !== null && (tie.from_contact_id === graph.self_contact_id || tie.to_contact_id === graph.self_contact_id)}
              />
            ))}
          </ul>
          {/*
            The outgoing half has to name what goes, not just that something
            does. `soul-draft`'s summary body is the whole set of statements
            the core derived from this edge — interaction count, active days,
            conversations, who sent how many, whether there was a one-to-one
            exchange, the date of the last one, and the band those counts put
            the tie in — under a fixed rewriting instruction. Saying only
            往来次数 understates that by five facts.

            The instruction is now the summary one rather than the drafting
            one (`soul_policy::e1::PERSON_SUMMARY_INSTRUCTION`), so naming what
            it asks for is naming something that is actually in the request
            body.
          */}
          <p className="muted" data-testid="local-only">
            {graph.third_party_data_is_local_only
              ? "别人的密封姓名和节点、边本身只留在本机，也不进研究预览。若你填了语言模型地址，按「看这个人的摘要」会把本机从这条边上算出来的那一整组统计发给那个地址：往来次数、有往来的天数与会话数、你和对方各发出多少条、有没有一对一说过话、最近一次往来的日期，还有本机按这些计数给出的关系档位，外加一句固定的系统指令（只许把这些计数改写成一段话，不许添新事实、不许改数字）——都是聚合出来的计数和结论，不带姓名，也不带任何人说过的原话，中间不会再问你一次。"
              : "有节点或边没有标成只留本机，请把这件事报告出来。"}
          </p>
        </section>
      )}

      {evidenceSelection === null ? null : <EvidenceSourceViewer key={evidenceSelection.generation} selection={evidenceSelection} getSelection={getEvidenceSelection} onClose={closeEvidence} />}

      {summaryChanged ? <p className="badge" role="status">资料或端点已变更，请重新选择联系人查看摘要。旧摘要已清除。</p> : null}
      {summaryRefusal === null ? null : (
        <Refused
          title="这个人的摘要没有出来"
          refusal={summaryRefusal}
          testId="summary-refusal-code"
        />
      )}

      {summary === null ? null : <Summary summary={summary} />}

      <p className="badge" data-testid="graph-notice">
        {graph.notice}
      </p>
    </>
  );
}

interface PersonProps {
  readonly person: PersonNode;
  readonly busy: boolean;
  readonly onSummarize: (contactId: string) => void;
}

/**
 * One person in the list, and the one button that can reach an endpoint.
 *
 * The button is grey on a tombstone. The core refuses that summary anyway —
 * `soul-draft` reads the node's forget state before it builds a single point,
 * so nothing is derived and nothing is offered to the endpoint — and this is
 * the same fact said where the user is looking: a row that reads 已被遗忘 with
 * a live button beside it invites a press whose only outcome is a refusal.
 */
function Person({ person, busy, onSummarize }: PersonProps): React.JSX.Element {
  return (
    <li>
      <code>{person.identifier_hint}</code>
      <span className="muted">
        {" "}
        往来 {person.interaction_count} 次，{person.tie_count} 条关系
        {person.last_contact_utc === null ? "" : `，最近一次 ${person.last_contact_utc}`}
        {person.forgotten ? "（已被遗忘，只剩下墓碑）" : ""}
      </span>
      <button
        type="button"
        disabled={person.forgotten || busy}
        onClick={() => onSummarize(person.contact_id)}
      >
        看这个人的摘要
      </button>
    </li>
  );
}

interface TieProps {
  readonly tie: TieEdge;
  readonly busy: boolean;
  /** Somebody on one end of this tie has been forgotten. */
  readonly forgotten: boolean;
  readonly onCorrect: (band: string) => void;
  readonly onRelease: () => void;
  readonly fromHint: string;
  readonly toHint: string;
  readonly targetHeading: React.RefObject<HTMLHeadingElement | null> | undefined;
  readonly targetEvidence: readonly EvidenceRow[] | undefined;
  readonly onSources: (evidenceId: string, opener: HTMLButtonElement) => void;
  readonly canViewSources: boolean;
}

/**
 * One tie: the band, the counts it was derived from, and the way to overrule
 * it.
 *
 * The machine's own reading stays on screen once the two disagree. The core
 * keeps `machine_band` beside the effective band exactly so this line can be
 * drawn without asking the scorer to run again, and a lock that hid what it
 * overruled would be the uncorrectable black box read backwards — the user
 * could no longer tell what the counts say about the edge they pinned.
 *
 * Every button in the row is grey once either end is a tombstone, the release
 * along with the three band words: `soul_graph::release_tie` is a write on the
 * same edge and the core refuses it for the same reason. The row stays visible
 * and says why, rather than disappearing — the counts behind it are still what
 * this machine observed, and a tie that vanished from the page would read as
 * the forget having deleted it, which is not what a forget does.
 */
function Tie({ tie, busy, forgotten, onCorrect, onRelease, fromHint, toHint, targetHeading, targetEvidence, onSources, canViewSources }: TieProps): React.JSX.Element {
  const disagrees =
    tie.locked_by_user && tie.machine_band !== null && tie.machine_band !== tie.band;

  return (
    <li data-testid={`tie-${tie.relationship_id}`}>
      <h3 ref={targetHeading} tabIndex={targetHeading === undefined ? undefined : -1}>关系：{fromHint} ↔ {toHint}</h3>
      <span>
        {words(BAND, tie.band)}：往来 {tie.interaction_count} 次（发出 {tie.outgoing_count}，收到{" "}
        {tie.incoming_count}）
        {tie.venue_split_measured
          ? `，一对一 ${tie.direct_count} 次，群里 ${tie.group_count} 次`
          : "（含群/过渡）"}
        ，{tie.conversation_count} 个会话，{tie.active_day_count} 天有往来，最近一次{" "}
        {tie.last_contact_utc}。
      </span>
      <details open={targetEvidence !== undefined}>
        <summary>{targetEvidence === undefined ? "查看这条关系的证据元数据" : "本次指定的证据元数据"}</summary>
        <p>这份列表只展示证据条目编号、类别、方法和强度。核对本地来源后，还需明确点击单个事件才会显示那一条正文。</p>
        <p>关系编号：<code>{tie.relationship_id}</code></p>
        <ul aria-label="证据条目元数据">{(targetEvidence ?? tie.evidence).map((row) => <li key={row.evidence_id}>
          <code>{row.evidence_id}</code>；类别：{row.kind}；方法：{row.method}；强度：{row.strength}。
          <button type="button" disabled={busy || forgotten || !canViewSources} onClick={(event) => onSources(row.evidence_id, event.currentTarget)}>核对这条证据的本地来源：{row.evidence_id}</button>
        </li>)}</ul>
      </details>
      <span className="muted">
        {" "}
        {tie.types.map((type) => words(TIE_TYPE, type)).join("、")}
      </span>
      <span className="muted" data-testid="tie-evidence">
        {" "}
        依据 {tie.evidence.length} 条证据（{tie.evidence.map((row) => row.kind).join("、")}）
      </span>
      {tie.locked_by_user ? (
        <span className="badge" data-testid={`tie-locked-${tie.relationship_id}`}>
          你改过这一档，重算不再动它
        </span>
      ) : null}
      {disagrees ? (
        <span className="muted" data-testid={`tie-machine-${tie.relationship_id}`}>
          {" "}
          机器按这些计数算的是「{words(BAND, tie.machine_band ?? "")}」，你改过之后它没有生效。
        </span>
      ) : null}
      {forgotten ? (
        <span className="muted" data-testid={`tie-forgotten-${tie.relationship_id}`}>
          {" "}
          这条边上有人已被遗忘，这一档不能再改。留在这里的是本机原来数出来的计数，删掉它这一页就读不出来了。
        </span>
      ) : null}
      <div className="switch-row">
        {BANDS.map((band) => (
          <button
            key={band}
            type="button"
            disabled={busy || forgotten || (tie.locked_by_user && band === tie.band)}
            onClick={() => onCorrect(band)}
          >
            {words(BAND, band)}
          </button>
        ))}
        {tie.locked_by_user ? (
          <button type="button" disabled={busy || forgotten} onClick={onRelease}>
            按计数重新算
          </button>
        ) : null}
      </div>
    </li>
  );
}

function UnavailableTarget(): React.JSX.Element {
  return <section className="panel" role="status"><h2>这次证据定位已失效</h2>
    <p>定位参数不完整、联系人未知或已遗忘、指定引用已变化、关系不唯一，或资料已变更。没有改为定位另一条关系；定位本身不会执行纠正或生成摘要。</p>
    <a href="#/graph">清除定位，查看整个人脉图</a>
  </section>;
}

interface SummaryProps {
  readonly summary: PersonSummary;
}

/**
 * The summary the core wrote, rendered verbatim.
 *
 * The text is not assembled here on purpose: every line of it went through
 * `soul-policy`'s non-clinical check on the Rust side, and a sentence this
 * component built would not have.
 */
function Summary({ summary }: SummaryProps): React.JSX.Element {
  return (
    <section className="panel" aria-labelledby="summary-heading">
      <h2 id="summary-heading">这个人的摘要</h2>
      <p className="muted" data-testid="summary-source">
        {words(SUMMARY_SOURCE, summary.source)}
      </p>
      {/*
        `reading`, because the core wrote this as lines and each line carries
        its own 依据 N 条记录 — or, for the one line an endpoint may have
        written, the sentence saying it has none. Collapsed into a paragraph,
        the claim and what is behind it stop being on the same line, which is
        the whole of AC-16's shape.
      */}
      <p className="reading" data-testid="summary-text">
        {summary.text}
      </p>
      <ul className="facts" data-testid="summary-points">
        {summary.points.map((point) => (
          <li key={point.statement}>
            {point.statement}
            <span className="muted">（依据 {point.evidence_ids.length} 条证据）</span>
          </li>
        ))}
      </ul>
      <p className="badge" data-testid="summary-notice">
        {summary.notice}
      </p>
    </section>
  );
}
