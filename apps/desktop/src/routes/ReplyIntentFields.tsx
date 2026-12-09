import { useId } from "react";
import type { ReplyIntent, ReplyIntentKind } from "../core";

export function replyIntentProblem(intent: ReplyIntent): string | null {
  const note = intent.note.trim();
  if (Array.from(note).length > 60) return "补充说明最多 60 个字符，请自行修改；不会自动截断。";
  if (intent.kind === "custom" && note === "") return "选择自己写要点时，请填写补充说明。";
  return null;
}

export function ReplyIntentFields({ value, onChange, compact = false }: {
  readonly value: ReplyIntent;
  readonly onChange: (value: ReplyIntent) => void;
  readonly compact?: boolean;
}): React.JSX.Element {
  const id = useId(); const problem = replyIntentProblem(value);
  return <section className={compact ? undefined : "panel"} aria-labelledby={compact ? undefined : `${id}-heading`}>
    {compact ? null : <h2 id={`${id}-heading`}>这次想怎样回复</h2>}
    <label className="field" htmlFor={`${id}-kind`}>本次模型回复意图</label>
    <select id={`${id}-kind`} value={value.kind} onChange={(event) => onChange({ ...value, kind: event.target.value as ReplyIntentKind })}>
      <option value="answer_only">只回答问题，不做新承诺</option>
      <option value="accept">答应</option><option value="decline">婉拒</option>
      <option value="defer">晚点再说</option><option value="custom">自己写要点</option>
    </select>
    <label className="field" htmlFor={`${id}-note`}>补充说明（用于模型回复）</label>
    <textarea id={`${id}-note`} className="text-input" rows={2} value={value.note}
      aria-describedby={`${id}-help`} aria-invalid={problem !== null}
      onChange={(event) => onChange({ ...value, note: event.target.value })} />
    <p id={`${id}-help`} className="muted">回复态度以上面的选择为准，说明仅补充事实；首尾空白不计，最多 60 个字符。这里只用于本次模型回复，本机模板不使用这些选择。</p>
    <p className="muted">当前说明：{Array.from(value.note.trim()).length} / 60</p>
    {problem === null ? null : <p role="alert">{problem}</p>}
  </section>;
}
