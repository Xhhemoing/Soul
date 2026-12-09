/**
 * The overview: the three things to do first, and one short list of what is on.
 *
 * Collection status is refreshed alongside the shell's configuration.
 *
 * The collection line comes from `collect_status`, which knows three states
 * where the snapshot knows two: consented and collecting, consented with
 * nothing on this machine to watch, and off. The line says which, in the same
 * words `/collect` uses, so the two pages cannot disagree.
 *
 * The badge comes from `config_snapshot`. `ConfigSnapshot.collect_enabled` is
 * the in-memory `Config` field, and `Session::grant_collection` now writes it
 * when the ledger records a grant — the same thing `set_user_endpoint` does
 * with the address. It reaches no file: `StoredConfig` has two fields and
 * neither is this one, so a restart finds the capability closed because there
 * was nowhere to write it down. Until that grant wrote the field, 概览 could
 * say 全部能力默认关闭 with a collector running one page over.
 */

import { useEffect, useState } from "react";

import { Icon } from "../components/Icon";
import {
  collectStatus,
  configSnapshot,
  hasPendingSourceChanges,
  subscribeDraftSource,
  type CollectStatus,
  type ConfigSnapshot,
  type SessionStatus,
} from "../core";
import { ROUTES } from "../router";
import { openDraftFromPaste } from "./draftPaste";
import { DraftTaskStatus } from "./DraftTaskStatus";

export interface HomeProps {
  /** The current configuration read by the shell. */
  readonly snapshot: ConfigSnapshot;
  readonly status: SessionStatus;
}

/** How a value is coloured: on and fine, on and worth knowing, needs a look, off. */
type Tone = "ok" | "info" | "warn" | "off";

interface Reading {
  readonly text: string;
  readonly tone: Tone;
}

const CAPABILITIES = new Map([
  ["collect_enabled", "前台应用采集"],
  ["cloud_enabled", "云端深度分析"],
  ["llm_endpoint", "语言模型端点"],
  ["authorized_roots", "已授权目录"],
]);

/**
 * The user's word for a name in `open_capabilities`. A name this screen has
 * not learned yet is shown as it came rather than dropped: the badge claims
 * that something is open, and leaving a name out would make it a smaller claim
 * than the core made.
 */
export function capabilityLabel(name: string): string {
  return CAPABILITIES.get(name) ?? name;
}

function collectReading(collect: CollectStatus | null): Reading {
  if (collect === null) return { text: "读取中…", tone: "off" };
  if (collect.collector_running) return { text: "正在采集", tone: "info" };
  // Same three phrases as `/collect`, so the overview line and that page
  // cannot disagree about what the ledger is doing.
  return collect.consent_granted
    ? { text: "已经同意，但没有在采", tone: "warn" }
    : { text: "没有在采集", tone: "off" };
}

function endpointReading(snapshot: ConfigSnapshot): Reading {
  // Same three phrases as 设置.
  if (snapshot.llm_endpoint_configured) return { text: "已填写", tone: "ok" };
  return snapshot.llm_endpoint == null
    ? { text: "未填写", tone: "off" }
    : { text: "已保存但不可用", tone: "warn" };
}

export function Home({ snapshot, status }: HomeProps): React.JSX.Element {
  const unfinished = ROUTES.filter((route) => route.ownedBy !== null);
  const [paste, setPaste] = useState("");
  const [collect, setCollect] = useState<CollectStatus | null>(null);
  const [collectFailed, setCollectFailed] = useState(false);
  const [initialSnapshot] = useState(snapshot);
  const [fetched, setFetched] = useState<ConfigSnapshot | null>(null);
  const shown = snapshot === initialSnapshot ? fetched ?? snapshot : snapshot;

  useEffect(() => {
    let live = true;
    void configSnapshot().then((config) => {
      if (live) setFetched(config);
    }, () => undefined);
    return () => { live = false; };
  }, []);

  const [collectRetry, setCollectRetry] = useState(0);
  useEffect(() => {
    let generation = 0;
    const refresh = (): void => {
      const ticket = ++generation;
      if (hasPendingSourceChanges()) return;
      void collectStatus().then((value) => {
        if (ticket !== generation) return;
        setCollect(value);
        setCollectFailed(false);
      }, () => {
        if (ticket === generation) setCollectFailed(true);
      });
    };
    const unsubscribe = subscribeDraftSource(refresh);
    return () => { generation += 1; unsubscribe(); };
  }, [collectRetry]);

  const collection = collectReading(collect);
  const endpoint = endpointReading(shown);
  // The platform-protected key is the normal case; anything else is a store
  // that did not open or a development key file, and the line says so in the
  // warning colour.
  const storeNeedsLook = !status.store_opened || status.key_protection !== "dpapi";

  return (
    <>
      <form className="panel" onSubmit={(event) => {
        event.preventDefault();
        if (paste.trim() !== "") {
          openDraftFromPaste(paste);
          setPaste("");
        }
      }}>
        <h2><label htmlFor="quick-draft-paste">贴一句话，立刻起草</label></h2>
        <textarea
          id="quick-draft-paste"
          className="paste-box"
          rows={2}
          autoFocus
          value={paste}
          onChange={(event) => setPaste(event.target.value)}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing) return;
            if (event.key === "Escape") {
              event.currentTarget.blur();
              return;
            }
            if (event.key !== "Enter" || !(event.metaKey || event.ctrlKey) || event.altKey || event.shiftKey) return;
            event.preventDefault();
            if (!event.repeat) event.currentTarget.form?.requestSubmit();
          }}
          placeholder="把对方发给你的消息贴在这里"
        />
        <button type="submit" className="primary" aria-keyshortcuts="Control+Enter Meta+Enter" disabled={paste.trim() === ""}>去起草</button>
      </form>

      <DraftTaskStatus />

      <div className="home-actions">
        <a className="button-link" href="#/draft">
          <Icon name="draft" />
          起草回复
        </a>
        <a className="button-link" href="#/import">
          导入资料
        </a>
        <a className="button-link" href="#/library">
          浏览资料
        </a>
      </div>

      <section className="home-state" aria-labelledby="state-heading">
        <div className="home-state-head">
          <h2 id="state-heading">本机状态</h2>
          <p data-tone={shown.fully_closed ? "ok" : "info"} data-testid="closed-state">
            {shown.fully_closed
              ? "全部能力默认关闭"
              : `已打开：${shown.open_capabilities.map(capabilityLabel).join("、")}`}
          </p>
        </div>
        <dl className="state-list">
          <div>
            <dt>加密库</dt>
            <dd data-tone={status.store_opened ? "ok" : "warn"}>{status.store_opened ? "已打开" : "没有打开"}</dd>
          </div>
          <div data-testid="collect-fact">
            <dt>
              <a href="#/collect">采集</a>
            </dt>
            <dd data-tone={collectFailed ? "warn" : collection.tone}>{collectFailed
              ? <>暂时无法读取。 <button type="button" onClick={() => setCollectRetry((previous) => previous + 1)}>重试读取采集状态</button></>
              : collection.text}</dd>
          </div>
          <div>
            <dt>
              <a href="#/settings">模型端点</a>
            </dt>
            <dd data-tone={endpoint.tone}>{endpoint.text}</dd>
          </div>
          <div>
            <dt>
              <a href="#/files">已授权目录</a>
            </dt>
            <dd data-tone={shown.authorized_root_count > 0 ? "info" : "off"}>{shown.authorized_root_count} 个</dd>
          </div>
          <div>
            <dt>
              <a href="#/settings">云端深度分析</a>
            </dt>
            <dd data-tone="off">{shown.cloud.label}</dd>
          </div>
        </dl>
        <p className="state-note" data-tone={storeNeedsLook ? "warn" : undefined} data-testid="store-notice">
          {status.store_notice}
        </p>
        {status.config_problem === null ? null : (
          <p className="notice" data-tone="warn" data-testid="config-problem">
            {status.config_problem}
          </p>
        )}
      </section>

      {/*
        Every route has a view now, so this list is empty and the section is
        not drawn. A heading over an empty list reads as 「什么都不缺」, which
        is a claim this page has no way to check; the honest version of an
        empty list is no list. The section stays for the next route that is
        added before its view exists — that one should say whose it is rather
        than looking like a finished feature.
      */}
      {unfinished.length === 0 ? null : (
        <section className="panel" aria-labelledby="unfinished-heading">
          <h2 id="unfinished-heading">这一版还没有的东西</h2>
          <ul className="facts">
            {unfinished.map((route) => (
              <li key={route.id}>
                <a href={`#${route.path}`}>{route.title}</a>
                <span className="muted">（{route.ownedBy}）</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
