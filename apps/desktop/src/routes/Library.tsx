import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { getDraftSourceRevision, librarySources, libraryItems, libraryItem, searchLibrary, subscribeDraftSource,
  type LibraryItem, type LibraryItemDetail, type LibrarySourcesView, type LibraryItemsView, type LibrarySearchView, type LibrarySearchRequest } from "../core";
import { asRefusal } from "../refusal";
import { getRouteAddress, useRouteAddress } from "../routeAddress";
import { WorkspaceLayout } from "../components/WorkspaceLayout";
import { librarySearchRequest, localCalendarDate } from "./librarySearchFilters";

const AVAILABILITY = { available: "正文可用", no_body: "没有正文", unavailable: "来源不可用", too_large: "正文超出查看上限" };
const SOURCE = { "soul-import-v1": "JSONL", "telegram-desktop": "Telegram" };
const sameItem = (left: LibraryItem, right: LibraryItem): boolean => left.namespace_id === right.namespace_id && left.event_id === right.event_id
  && left.conversation_ref === right.conversation_ref && left.source === right.source && left.venue === right.venue && left.direction === right.direction
  && left.sender_contact_id === right.sender_contact_id && left.occurred_at === right.occurred_at;
const localMessageTime = (instant: string): string => {
  const date = new Date(instant);
  const time = [date.getHours(), date.getMinutes(), date.getSeconds()].map((part) => String(part).padStart(2, "0")).join(":");
  return `${localCalendarDate(instant)} ${time}`;
};
interface AppliedSearch { readonly view: LibrarySearchView; readonly request: LibrarySearchRequest }
interface SpeakerSelection { readonly contact_id: string; readonly namespace_id: string; readonly event_id: string }

export function Library(): React.JSX.Element {
  const source = useSyncExternalStore(subscribeDraftSource, getDraftSourceRevision);
  const address = useRouteAddress();
  const [sources, setSources] = useState<LibrarySourcesView | null>(null);
  const [list, setList] = useState<LibraryItemsView | null>(null);
  const [search, setSearch] = useState<AppliedSearch | null>(null);
  const [detail, setDetail] = useState<LibraryItemDetail | null>(null);
  const [namespace, setNamespace] = useState(""); const [query, setQuery] = useState("");
  const [since, setSince] = useState(""); const [until, setUntil] = useState("");
  const [speaker, setSpeaker] = useState<SpeakerSelection | null>(null);
  const [busy, setBusy] = useState(false); const [failure, setFailure] = useState<string | null>(null);
  const [display, setDisplay] = useState<{ source: symbol; address: typeof address } | null>(null);
  const generation = useRef(0); const live = useRef(false); const heading = useRef<HTMLHeadingElement>(null);
  const detailRef = useRef<LibraryItemDetail | null>(null); const filtersGeneration = useRef(0);
  const renderedFilters = filtersGeneration.current;
  const currentDisplay = display?.source === source && display.address === address;
  const owns = (ticket: number): boolean => live.current && generation.current === ticket && source === getDraftSourceRevision() && address === getRouteAddress();
  useEffect(() => { live.current = true; return () => { live.current = false; generation.current += 1; }; }, []);
  useEffect(() => {
    const ticket = ++generation.current;
    void Promise.resolve().then(() => {
      if (!owns(ticket)) return null;
      detailRef.current = null; filtersGeneration.current += 1;
      setSources(null); setList(null); setSearch(null); setDetail(null); setSpeaker(null); setNamespace(""); setDisplay(null); setBusy(true); setFailure(null);
      return Promise.all([librarySources(), libraryItems()]);
    }).then((value) => {
      if (value === null) return;
      const [nextSources, nextList] = value;
      if (!owns(ticket)) return;
      setSources(nextSources); setList(nextList); setSearch(null); setDetail(null); setNamespace(""); setBusy(false); setFailure(null); setDisplay({ source, address });
    }, (error: unknown) => { if (owns(ticket)) { setFailure(asRefusal(error).explanation); setBusy(false); } });
    // Source and navigation identities revoke all previously displayed local data.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [source, address]);

  const read = <T,>(work: () => Promise<T>, deliver: (value: T) => void): void => {
    if (busy || source !== getDraftSourceRevision() || address !== getRouteAddress()) return;
    const ticket = ++generation.current; detailRef.current = null; setBusy(true); setFailure(null); setDetail(null);
    void Promise.resolve().then(() => {
      if (!owns(ticket)) return null;
      const missingSources = sources === null ? librarySources().catch((error: unknown) => {
        if (owns(ticket)) setFailure(asRefusal(error).explanation);
        return null;
      }) : null;
      return Promise.all([work(), missingSources]);
    }).then((value) => {
      if (value === null || !owns(ticket)) return;
      const [result, nextSources] = value;
      deliver(result);
      if (nextSources !== null) setSources(nextSources);
      setDisplay({ source, address });
    }).catch((error: unknown) => { if (owns(ticket)) setFailure(asRefusal(error).explanation); }).finally(() => { if (owns(ticket)) setBusy(false); });
  };
  const browse = (chosen: string, after?: string): void => {
    if (busy || source !== getDraftSourceRevision() || address !== getRouteAddress()) return;
    if (chosen !== namespace) { filtersGeneration.current += 1; setSpeaker(null); setNamespace(chosen); setSearch(null); setList(null); }
    read(() => libraryItems({ ...(chosen ? { namespace_id: chosen } : {}), ...(after ? { after_event_id: after } : {}), limit: 20 }), (value) => {
      if (value.items.some((row) => chosen !== "" && row.namespace_id !== chosen)) throw new Error("资料列表与所选来源不一致。");
      setList({ ...value, items: after ? [...(list?.items ?? []), ...value.items] : value.items }); setSearch(null); setNamespace(chosen);
    });
  };
  const show = (item: LibraryItem): void => read(() => libraryItem({ namespace_id: item.namespace_id, event_id: item.event_id }), (value) => {
    if (!sameItem(value.item, item)) throw new Error("返回的正文与本次指定消息不一致，未显示。");
    detailRef.current = value; setDetail(value); window.requestAnimationFrame(() => heading.current?.focus());
  });
  const draftSearch = librarySearchRequest({ text: query, namespace, speaker: currentDisplay ? speaker?.contact_id ?? null : null, since, until });
  const applied = currentDisplay ? search : null;
  const unapplied = applied !== null && (draftSearch.request === null || JSON.stringify(draftSearch.request) !== JSON.stringify(applied.request));
  const submit = (): void => {
    if (renderedFilters !== filtersGeneration.current || draftSearch.request === null) return;
    const request = draftSearch.request;
    read(() => searchLibrary(request), (view) => { setSearch({ view, request }); });
  };
  const chooseSpeaker = (value: LibraryItemDetail): void => {
    if (busy || !currentDisplay || detailRef.current !== value || source !== getDraftSourceRevision() || address !== getRouteAddress()) return;
    filtersGeneration.current += 1;
    setSpeaker({ contact_id: value.item.sender_contact_id, namespace_id: value.item.namespace_id, event_id: value.item.event_id });
  };
  const rows = currentDisplay ? search?.view.hits.map((hit) => hit.item) ?? list?.items ?? [] : [];
  return <WorkspaceLayout sources={<section className="panel"><h2>导入了什么</h2>
    <p>同一批本地资料，可以回看查证，也可以明确选入一次任务。</p>
    <button type="button" disabled={busy} onClick={() => browse("")}>全部来源</button>
    {!currentDisplay ? null : sources?.sources.map((row, index) => <article key={row.namespace_id} className="source-card">
      <h3>{SOURCE[row.source]} 来源 {index + 1}</h3><p>{row.state === "revoked" ? "已遗忘" : "本地可用"} · {row.message_count} 条</p>
      <p className="library-meta">{row.coverage === "forward_only" ? "仅本次及以后建立索引；旧历史可能重叠" : "自该来源建立起的导入记录"}</p>
      <p>正文可用 {row.available_body_count}；无正文 {row.no_body_count}；不可用 {row.unavailable_count}。</p>
      <p>外部遗漏：{row.external_missing_count === null ? "未知，导出未提供完整性证据" : row.external_missing_count}</p>
      <button type="button" disabled={busy || row.state === "revoked"} aria-pressed={namespace === row.namespace_id} onClick={() => browse(row.namespace_id)}>查看来源 {index + 1}</button>
      <details><summary>来源编号</summary><code>{row.namespace_id}</code></details>
    </article>)}
    <a href="#/import">导入资料</a><p className="library-meta">{currentDisplay ? sources?.notice : "正在核对来源…"}</p>
  </section>} context={<section className="panel"><h2>缺什么</h2><p>本地条数只说明已经导入的范围，不能证明外部聊天或历史完整。</p>
    <h2>本次用了什么</h2><p>浏览与搜索不会加入起草材料。先查看一条一对一收到的消息，再明确选择回复用途；到工作台预览片段后才产生本次选材。</p>
    <h2>为什么用</h2><p>{search !== null && currentDisplay ? "按你输入的关键词在本地可用正文中查找。命中不代表事实已确认。" : "按来源浏览；消息正文只有明确点击后才在本机显示。"}</p>
    <a href="#/draft">进入工作台</a>
  </section>}>
    <section className="panel"><h2>本地资料</h2>
      <form onSubmit={(event) => { event.preventDefault(); submit(); }}>
        <label className="field" htmlFor="library-query">关键词查找</label><div className="switch-row"><input id="library-query" className="text-input" value={query} maxLength={256} onChange={(event) => { filtersGeneration.current += 1; setQuery(event.target.value); }} />
        <button type="submit" disabled={busy || draftSearch.request === null}>查找本地资料</button></div>
        <div className="switch-row"><div><label className="field" htmlFor="library-since">开始日期（本地）</label><input id="library-since" type="text" inputMode="numeric" placeholder="YYYY-MM-DD" maxLength={10} value={since} onChange={(event) => { filtersGeneration.current += 1; setSince(event.target.value); }} /></div>
        <div><label className="field" htmlFor="library-until">结束日期（本地）</label><input id="library-until" type="text" inputMode="numeric" placeholder="YYYY-MM-DD" maxLength={10} value={until} onChange={(event) => { filtersGeneration.current += 1; setUntil(event.target.value); }} /></div></div>
        <p className="library-meta">日期按本机时区的自然日：开始 00:00:00，结束 23:59:59。日期可以留空；仍须填写关键词，不按日期枚举全库。</p>
        {draftSearch.problem === null ? null : <p role="alert">{draftSearch.problem}</p>}
        <p>{currentDisplay && speaker !== null ? `待查找发言人：${speaker.contact_id.slice(-8)}（仅匹配发送者）` : "尚未选择发言人；可从当前消息详情明确选入。"}</p>
        {!currentDisplay || speaker === null ? null : <><button type="button" onClick={() => { filtersGeneration.current += 1; setSpeaker(null); }}>清除发言人筛选</button>
          <details><summary>所选发言人与出处</summary><p>发言人 {speaker.contact_id}；来源 {speaker.namespace_id}；事件 {speaker.event_id}</p></details></>}
      </form>
      {applied === null ? null : <section aria-label="已应用查找条件"><h3>实际已应用的查找条件</h3><p>关键词：{applied.request.text}</p>
        <p>来源：{applied.request.namespace_id === undefined ? "全部来源" : `来源编号尾部 ${applied.request.namespace_id.slice(-8)}`}；发言人：{applied.request.contact_id === undefined ? "不限定" : `${applied.request.contact_id.slice(-8)}（仅发送者）`}</p>
        <p>本地日期：{applied.request.since === undefined ? "不限开始" : localCalendarDate(applied.request.since)} 至 {applied.request.until === undefined ? "不限结束" : localCalendarDate(applied.request.until)}</p>
      </section>}
      {unapplied ? <p role="status">条件已修改，尚未提交；下方仍显示上次实际条件的结果。</p> : null}
      {busy ? <p role="status">正在读取本地资料…</p> : null}
      {failure === null ? null : <p role="alert">{failure}</p>}
      <p className="muted">{currentDisplay ? search?.view.notice ?? list?.notice : failure === null ? "正在读取元数据…" : "资料读取未完成，请重新进入资料库核对。"}</p>
      {currentDisplay && rows.length === 0 && !busy ? <p className="library-empty">没有匹配资料。可以调整关键词、切换来源或导入一份资料。</p> : null}
      <ul className="library-list">{rows.map((item, index) => <li key={`${item.namespace_id}:${item.event_id}`}>
        <button type="button" disabled={busy} aria-pressed={detail !== null && sameItem(detail.item, item)} onClick={() => show(item)}>查看消息 {index + 1} · {item.direction === "incoming" ? "收到" : "本人发出"} · {item.occurred_at === null ? "时间未知" : <time dateTime={item.occurred_at} title={item.occurred_at}>{localMessageTime(item.occurred_at)}（本地）</time>}</button>
        <p className="library-meta">{SOURCE[item.source]} · {item.venue === "group" ? "群会话" : "一对一"} · {item.body_chars === null ? "字数未知" : `${item.body_chars} 字`} · {AVAILABILITY[item.availability]}</p>
        {search === null ? null : <p className="library-meta">命中 {search.view.hits[index]?.matched_terms} 个词项</p>}
      </li>)}</ul>
      {!currentDisplay || search !== null || list?.next_after_event_id == null ? null : <button type="button" disabled={busy} onClick={() => browse(namespace, list.next_after_event_id!)}>继续读取消息</button>}
    </section>
    {!currentDisplay || detail === null ? null : <section className="panel"><h2 ref={heading} tabIndex={-1}>当前消息详情</h2><p>{detail.notice}</p>
      {detail.body === null ? <p>{AVAILABILITY[detail.item.availability]}，没有可显示的正文。</p> : <pre>{detail.body}</pre>}
      <button type="button" disabled={busy} onClick={() => chooseSpeaker(detail)}>将这条消息的发言人用于查找</button>
      <p className="library-meta">发言人筛选只匹配消息发送者，不代表所有与此人有关的资料。</p>
      {detail.item.venue === "direct" && detail.item.direction === "incoming" && detail.item.availability === "available" ? <a className="action-link" href={`#/draft?namespace=${encodeURIComponent(detail.item.namespace_id)}&conversation=${encodeURIComponent(detail.item.conversation_ref)}&event=${encodeURIComponent(detail.item.event_id)}`}>选择这条消息开始回复</a> : <p className="muted">这条资料可在本机查证；当前回复流程只支持一对一收到且正文可用的消息。</p>}
      <details><summary>技术详情</summary><p>来源 {detail.item.namespace_id}；会话 {detail.item.conversation_ref}；事件 {detail.item.event_id}</p></details>
      <button type="button" onClick={() => { generation.current += 1; detailRef.current = null; setDetail(null); }}>关闭正文</button>
    </section>}
  </WorkspaceLayout>;
}
