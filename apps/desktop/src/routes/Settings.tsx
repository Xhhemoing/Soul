/**
 * 设置. The cloud switch, a short checkable list of what the shell does not do,
 * and the one address the user can give Soul.
 *
 * The three lines under 出网 are not decoration. They are the claims the build
 * makes about itself: no automatic updates, no remote page in the WebView, no
 * elevation. `apps/desktop/src-tauri` has a test for each of them.
 *
 * The endpoint form is the other half of the same subject, and until it existed
 * the address was unreachable from an installed Soul: `soul-policy` had the
 * guard, `soulcore` had `PolicySession::with_user_endpoint`, and this page could
 * only report 未填写 forever. It is the same gap 采集 had before `/collect`.
 *
 * The snapshot returns public endpoint settings and whether a key exists.
 * The key itself is write-only: a blank password keeps it, an explicit choice
 * removes it, and a successful save clears the password field.
 *
 * Collection deliberately does not live here. It is a capability gated by a
 * consent ledger; the cloud switch is a notice about a capability this build
 * does not have, and the endpoint is an address the user owns. Putting all
 * three side by side would suggest they are the same kind of thing.
 */

import { useEffect, useRef, useState } from "react";

import { CloudToggle } from "../components/CloudToggle";
import {
  clearUserEndpoint,
  configureUserEndpoint,
  type ConfigSnapshot,
  type Refusal,
} from "../core";
import { Refused } from "../refusal";

export interface SettingsProps {
  readonly snapshot: ConfigSnapshot;
  /**
   * The snapshot the core answered with, handed back up.
   *
   * 概览 renders 语言模型端点 off the same value, and it is held by `App`. Without
   * this the line there would go on saying 未填写 until the window was reloaded,
   * which is the shell disagreeing with the core about what the user just did.
   */
  readonly onSnapshot: (snapshot: ConfigSnapshot) => void;
}

export function Settings({ snapshot, onSnapshot }: SettingsProps): React.JSX.Element {
  const endpoint = snapshot.llm_endpoint;
  const [url, setUrl] = useState(endpoint?.origin ?? "");
  const [model, setModel] = useState(endpoint?.model ?? "");
  const [timeout, setTimeout] = useState(String(endpoint?.timeout_secs ?? 30));
  const [apiKey, setApiKey] = useState("");
  const [removeKey, setRemoveKey] = useState(false);
  const [refusal, setRefusal] = useState<Refusal | null>(null);
  const [busy, setBusy] = useState(false);
  const live = useRef(false);
  const inFlight = useRef(false);
  const generation = useRef(0);
  const endpointVersion = JSON.stringify(endpoint ?? null);
  const syncedVersion = useRef(endpointVersion);

  useEffect(() => {
    live.current = true;
    return () => { live.current = false; generation.current += 1; };
  }, []);

  useEffect(() => {
    if (busy || syncedVersion.current === endpointVersion) return;
    syncedVersion.current = endpointVersion;
    setUrl(endpoint?.origin ?? "");
    setModel(endpoint?.model ?? "");
    setTimeout(String(endpoint?.timeout_secs ?? 30));
    setApiKey("");
    setRemoveKey(false);
  }, [busy, endpointVersion, endpoint?.origin, endpoint?.model, endpoint?.timeout_secs]);

  const ask = (change: () => Promise<ConfigSnapshot>): void => {
    if (inFlight.current) return;
    inFlight.current = true;
    const ticket = ++generation.current;
    const submittedKey = apiKey;
    setBusy(true);
    setRefusal(null);
    void (async () => {
      try {
        const value = await change();
        if (!live.current || ticket !== generation.current) return;
        syncedVersion.current = JSON.stringify(value.llm_endpoint ?? null);
        setUrl(value.llm_endpoint?.origin ?? "");
        setModel(value.llm_endpoint?.model ?? "");
        setTimeout(String(value.llm_endpoint?.timeout_secs ?? 30));
        setApiKey("");
        setRemoveKey(false);
        inFlight.current = false;
        setBusy(false);
        onSnapshot(value);
      } catch (error: unknown) {
        if (!live.current || ticket !== generation.current) return;
        const shaped = error as Partial<Refusal> | null;
        const safe = typeof shaped?.reason_code === "string"
          && /^[A-Z][A-Z0-9_]*$/.test(shaped.reason_code)
          && typeof shaped.explanation === "string"
          && (submittedKey === "" || !(shaped.reason_code + shaped.explanation).includes(submittedKey));
        setRefusal(safe ? { reason_code: shaped.reason_code!, explanation: shaped.explanation! } : {
          reason_code: "unavailable", explanation: "未能确认端点设置已保存，请重新打开设置核对后重试。",
        });
        inFlight.current = false;
        setBusy(false);
      }
    })();
  };

  const timeoutSecs = Number(timeout);
  const validTimeout = timeout.trim() !== "" && Number.isInteger(timeoutSecs) && timeoutSecs >= 1 && timeoutSecs <= 120;
  const endpointState = snapshot.llm_endpoint_configured ? "已填写" : endpoint == null ? "未填写" : "已保存但不可用";

  return (
    <>
      <CloudToggle notice={snapshot.cloud} />

      <section className="panel" aria-labelledby="endpoint-heading">
        <h2 id="endpoint-heading">你自己的语言模型端点</h2>
        <p className="badge" data-testid="endpoint-state">
          {endpointState}
        </p>
        <p className="muted" data-testid="endpoint-notice">
          {snapshot.llm_endpoint_notice}
        </p>
        <ul className="facts">
          <li>
            只取地址里的协议、主机和端口：生成的时候请求发到同一个来源下的{" "}
            <code>/v1/chat/completions</code>，别的来源一律拒绝。
          </li>
          <li>保存的端点、模型和超时会在重新打开 Soul 后继续使用；API key 只显示是否已保存，不会回填。</li>
          <li>保存不会请求端点。清除端点也会移除已保存的 API key。</li>
          <li>不填也能用：起草会走本机的确定性语气模板，什么都不出网。</li>
        </ul>
        <label className="field" htmlFor="endpoint-url">
          端点地址
        </label>
        <div className="switch-row">
          <input
            id="endpoint-url"
            className="text-input"
            type="text"
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            placeholder="例如 http://127.0.0.1:11434/v1"
            disabled={busy}
          />
          <button type="button" disabled={busy} onClick={() => setUrl("http://127.0.0.1:17321/v1")}>
            填入本机 Gemini 端点
          </button>
        </div>
        <label className="field" htmlFor="endpoint-model">模型名称</label>
        <input
          id="endpoint-model" className="text-input" type="text" value={model}
          onChange={(event) => setModel(event.target.value)} disabled={busy}
          placeholder="填写服务提供方支持的准确模型名称"
        />
        <p className="muted">使用端点支持的模型名称；此处的选择会用于明确发起的生成请求。</p>
        <label className="field" htmlFor="endpoint-timeout">请求超时（秒）</label>
        <input
          id="endpoint-timeout" className="text-input" type="number" min={1} max={120} step={1}
          value={timeout} onChange={(event) => setTimeout(event.target.value)} disabled={busy}
          aria-describedby="endpoint-timeout-help"
        />
        <p id="endpoint-timeout-help" className="muted">填写 1 到 120 的整数，默认 30 秒。</p>
        <label className="field" htmlFor="endpoint-key">API key</label>
        <input
          id="endpoint-key" className="text-input" type="password" autoComplete="new-password"
          value={apiKey} onChange={(event) => setApiKey(event.target.value)} disabled={busy || removeKey}
          aria-describedby="endpoint-key-help"
        />
        <p data-testid="endpoint-key-state">API key：{endpoint?.key_configured ? "已保存" : "未保存"}</p>
        <p id="endpoint-key-help" className="muted">
          留空保留现有 key；填写新 key 会替换。更换来源时，如已有 key，请填写新 key 或选择移除。
        </p>
        <label className="field">
          <input type="checkbox" checked={removeKey} disabled={busy}
            onChange={(event) => { setRemoveKey(event.target.checked); setApiKey(""); }} />
          移除已保存的 API key
        </label>
        <div className="switch-row">
          <button
            type="button"
            className="primary"
            onClick={() => ask(() => configureUserEndpoint({
              url: url.trim(), model: model.trim(), timeout_secs: timeoutSecs,
              key_update: removeKey ? { action: "clear" } : apiKey === "" ? { action: "keep" } : { action: "replace", value: apiKey },
            }))}
            disabled={busy || url.trim() === "" || model.trim() === "" || !validTimeout}
          >
            保存端点
          </button>
          <button
            type="button"
            onClick={() => ask(clearUserEndpoint)}
            disabled={busy || (!snapshot.llm_endpoint_configured && endpoint == null)}
          >
            清除端点
          </button>
        </div>
      </section>

      {refusal === null ? null : (
        <Refused title="端点这一步没有做成" refusal={refusal} testId="endpoint-refusal-code" />
      )}

      <section className="panel" aria-labelledby="egress-heading">
        <h2 id="egress-heading">这个壳会不会自己上网</h2>
        <ul className="facts">
          <li>不自动更新：这一版没有打包更新器，也没有检查更新的入口。</li>
          <li>界面全部来自安装目录里的文件，不加载任何远程页面。</li>
          <li>以普通用户身份运行，日常使用不要求管理员权限。</li>
          <li data-testid="egress-endpoint-when">
            只有你自己填写的语言模型地址会被访问，而且只在你确认生成草稿、或在人脉图上看某个人的摘要时。现在
            <strong>{endpointState}</strong>。
          </li>
        </ul>
      </section>
    </>
  );
}
