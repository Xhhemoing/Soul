import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { Draft } from "./Draft";
import type { ConversationSegment, ConversationSegmentRequest, ConversationTimeline } from "../core";
import {
  aConversationList, aConversationSegment, aConversationTimeline, CONVERSATION_KEY, CONVERSATION_TARGET_ID,
  installFakeCore, type FakeCore, type FakeCoreOptions,
} from "../test/fakeCore";

// The core refuses a whole fragment when any message in it has no body, or when
// the fragment is longer than 4000 characters. The page reads the same ordered
// metadata first, so it asks only for the part the core accepts, never skips a
// message to reach an earlier one, and says what it left out and why.
type Row = ConversationTimeline["messages"][number];
/** One synthetic message of the conversation the stubbed core holds. */
interface Synthetic {
  readonly id: string;
  readonly n: number;
  readonly direction: Row["direction"];
  /** Length of the stored body; null when there is no body to open. */
  readonly chars: number | null;
  /** What the timeline metadata says where it differs from what `chars` implies. */
  readonly listed?: Partial<Pick<Row, "availability" | "body_chars">>;
}
const eventId = (n: number): string => `0192f000-0000-7000-8000-0000000f${n.toString(16).padStart(4, "0")}`;
const message = (n: number, chars: number | null = 8, direction: Row["direction"] = "incoming", listed?: Synthetic["listed"]): Synthetic =>
  ({ id: eventId(n), n, direction, chars, ...(listed === undefined ? {} : { listed }) });
const occurredAt = (row: Synthetic): string => `2026-10-24T10:${String(row.n).padStart(2, "0")}:00Z`;
const bodyOf = (row: Synthetic): string => `合成第${row.n}条正文`.padEnd(row.chars ?? 0, "字").slice(0, row.chars ?? 0);
const rowsOf = (conversation: readonly Synthetic[]): Row[] => conversation.map((row) => ({
  event_id: row.id, occurred_at: occurredAt(row), direction: row.direction, body_chars: row.chars,
  availability: row.chars === null ? "no_body" : row.chars > 4000 ? "too_large" : "available", ...row.listed,
}));
const CHANGED = { reason_code: "CONVERSATION_SOURCE_UNAVAILABLE", explanation: "会话来源无法完整核对、已变更或已遗忘。请重新选择；没有读取或发送失效片段。" };
const TOO_LARGE = { reason_code: "CONVERSATION_SEGMENT_TOO_LARGE", explanation: "所选完整片段超过4000个Unicode字符，未截断或准备。请减少前文条数。" };
/** The rule of the core's `select`, over the same ordered list the metadata came from. */
function coreSelect(conversation: readonly Synthetic[], request: ConversationSegmentRequest): ConversationSegment {
  const preceding = request.preceding ?? 6;
  const at = conversation.findIndex((row) => row.id === request.target_event_id && row.direction === "incoming");
  if (preceding > 9 || at < 0) throw CHANGED;
  let total = 0;
  const messages = conversation.slice(Math.max(0, at - preceding), at + 1).map((row) => {
    if (row.chars === null) throw CHANGED;
    if (row.chars > 4000 || total + row.chars > 4000) throw TOO_LARGE;
    total += row.chars;
    return { event_id: row.id, occurred_at: occurredAt(row), direction: row.direction, body: bodyOf(row) };
  });
  return aConversationSegment({ target_event_id: request.target_event_id, messages, message_count: messages.length, total_chars: total });
}
/** A fragment made of exactly these messages, whatever was asked for. */
const fragmentOf = (rows: readonly Synthetic[]): ConversationSegment => aConversationSegment({
  target_event_id: rows.at(-1)!.id, message_count: rows.length, total_chars: rows.reduce((sum, row) => sum + (row.chars ?? 0), 0),
  messages: rows.map((row) => ({ event_id: row.id, occurred_at: occurredAt(row), direction: row.direction, body: bodyOf(row) })),
});

const settle = (): Promise<void> => act(async () => { await new Promise<void>((done) => { window.setTimeout(done, 40); }); });
const conversationButton = (): Promise<HTMLElement> => screen.findByRole("button", { name: /选择会话：合成联系人/ });
const previewButton = (): HTMLElement => screen.getByRole("button", { name: "在本机预览所选片段" });
const range = (): HTMLElement => screen.getByLabelText("包含目标前面的连续消息条数");
const shortened = (): HTMLElement | null => screen.queryByText(/这次要的是目标前/);
const selects = (core: FakeCore): ConversationSegmentRequest[] =>
  core.callsTo("select_conversation_segment").map((call) => (call.payload as { request: ConversationSegmentRequest }).request);
const asked = (target: string, preceding: number): ConversationSegmentRequest => ({ conversation: CONVERSATION_KEY, target_event_id: target, preceding });
function stubs(conversation: readonly Synthetic[]): FakeCoreOptions {
  return {
    listingConversations: () => aConversationList({ conversations: [{ ...aConversationList().conversations[0]!, message_count: conversation.length }] }),
    readingConversationTimeline: () => aConversationTimeline({ messages: rowsOf(conversation) }),
    selectingConversation: (request) => coreSelect(conversation, request),
  };
}
async function page(conversation: readonly Synthetic[], options: FakeCoreOptions = {}) {
  const core = installFakeCore({ ...stubs(conversation), ...options });
  const user = userEvent.setup(); const view = render(<Draft />);
  await user.selectOptions(await screen.findByLabelText("输入方式"), "conversation");
  return { core, user, ...view };
}
async function fromLibrary(options: FakeCoreOptions) {
  window.location.hash = `#/draft?namespace=${CONVERSATION_KEY.namespace_id}&conversation=synthetic-direct-conversation&event=${CONVERSATION_TARGET_ID}`;
  await new Promise<void>((resolve) => { window.setTimeout(resolve, 0); });
  const core = installFakeCore(options); const user = userEvent.setup(); const view = render(<Draft />);
  return { core, user, ...view };
}
/** Six messages; the third from the target back has no body. The default target is the last one. */
const gapped = (): Synthetic[] => [message(1), message(2), message(3, null), message(4, 8, "outgoing"), message(5), message(6)];

describe("本机预览：前文条数按元数据缩到核心会接受的范围", () => {
  it("目标前第 3 条没有正文、填 6：只请求前 2 条，预览成功，写明要 6 条、实际 2 条和原因；准备与批准照旧各等一次点击", async () => {
    const conversation = gapped();
    const { core, user } = await page(conversation);
    await user.click(await conversationButton());
    expect(await screen.findByText(/实际包含 3 条，目标前 2 条，共 24 个 Unicode 字符/)).toBeVisible();
    expect(selects(core)).toEqual([asked(eventId(6), 2)]);
    expect(screen.getByText(/这次要的是目标前 6 条，实际带了前 2 条：再往前的那条消息没有正文。这里只缩短范围，不会跳过它去取更早的消息。/)).toBeVisible();
    expect(range()).toHaveValue(6);
    for (const kept of conversation.slice(3)) expect(screen.getByText(bodyOf(kept))).toBeVisible();
    for (const left of conversation.slice(0, 2)) expect(screen.queryByText(bodyOf(left))).toBeNull();
    expect(screen.queryByTestId("conversation-refusal")).toBeNull();
    expect(core.callsTo("prepare_conversation_draft")).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "用片段准备模型请求" }));
    expect(await screen.findByRole("button", { name: "确认，开始生成" })).toBeVisible();
    expect(shortened()).toBeVisible();
    expect(core.callsTo("prepare_conversation_draft")).toHaveLength(1);
    expect(core.callsTo("start_draft")).toHaveLength(0);
    await settle();
    expect(selects(core)).toHaveLength(1);
  });

  it.each([
    ["没有正文", message(2, null), "再往前的那条消息没有正文"],
    ["正文超出上限", message(2, 4001), "再往前的那条消息正文超出上限"],
    ["来源不可用", message(2, null, "incoming", { availability: "unavailable" }), "再往前的那条消息来源不可用"],
    ["字数未知", message(2, 8, "outgoing", { body_chars: null }), "再往前的那条消息字数未知"],
  ] as const)("紧邻目标的前一条%s：前文一条也不带，不跨过它", async (_name, blocked, reason) => {
    const conversation = [message(1), blocked, message(3)];
    const { core, user } = await page(conversation);
    await user.click(await conversationButton());
    expect(await screen.findByText(/实际包含 1 条，目标前 0 条，共 8 个 Unicode 字符/)).toBeVisible();
    expect(selects(core)).toEqual([asked(eventId(3), 0)]);
    expect(screen.getByText(new RegExp(`这次要的是目标前 6 条，实际带了前 0 条：${reason}。`))).toBeVisible();
    expect(screen.queryByText(bodyOf(conversation[0]!))).toBeNull();
    expect(screen.queryByTestId("conversation-refusal")).toBeNull();
  });

  it.each([
    ["合计恰好 4000 字：不缩", [message(1), ...[2, 3, 4, 5, 6, 7].map((n) => message(n, 500, n % 2 === 0 ? "incoming" : "outgoing")), message(8, 1000)], 6, 4000],
    ["合计 4001 字：缩到不超过 4000 的位置", [message(1), message(2, 501), ...[3, 4, 5, 6, 7].map((n) => message(n, 500, n % 2 === 0 ? "incoming" : "outgoing")), message(8, 1000)], 5, 3500],
    ["目标自己就有 4000 字：前文一条也不带", [message(1), message(2, 4000)], 0, 4000],
  ] as const)("%s", async (_name, conversation, preceding, total) => {
    const { core, user } = await page(conversation);
    await user.click(await conversationButton());
    expect(await screen.findByText(new RegExp(`实际包含 ${preceding + 1} 条，目标前 ${preceding} 条，共 ${total} 个 Unicode 字符`))).toBeVisible();
    expect(selects(core)).toEqual([asked(conversation.at(-1)!.id, preceding)]);
    if (preceding === 6) expect(shortened()).toBeNull();
    else expect(screen.getByText(new RegExp(`这次要的是目标前 6 条，实际带了前 ${preceding} 条：加上再往前的那条消息，合计会超过 4000 字。`))).toBeVisible();
    expect(screen.queryByTestId("conversation-refusal")).toBeNull();
  });

  it.each([9, 6, 3, 0])("前面的消息都可用、够数、不超字数，填 %i：请求的条数就是填写的条数，没有缩短说明", async (filled) => {
    const conversation = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11].map((n) => message(n, 8, n % 3 === 0 ? "outgoing" : "incoming"));
    const { core, user } = await page(conversation);
    await conversationButton();
    fireEvent.change(range(), { target: { value: String(filled) } });
    await user.click(await conversationButton());
    expect(await screen.findByText(new RegExp(`实际包含 ${filled + 1} 条，目标前 ${filled} 条，`))).toBeVisible();
    expect(selects(core)).toEqual([asked(eventId(11), filled)]);
    expect(shortened()).toBeNull();
    expect(range()).toHaveValue(filled);
  });

  it("字数按 Unicode 字符算：两条各 2000 个基本平面之外的字符合计恰好 4000，照常显示，只在第三条前停下", async () => {
    const conversation = [message(1), message(2, 2000, "outgoing"), message(3, 2000)];
    const wide = "𠮷";
    expect(wide).toHaveLength(2);
    const { core, user } = await page(conversation, { selectingConversation: (request) => {
      const value = coreSelect(conversation, request);
      return { ...value, messages: value.messages.map((row) => ({ ...row, body: wide.repeat(Array.from(row.body).length) })) };
    } });
    await user.click(await conversationButton());
    expect(await screen.findByText(/实际包含 2 条，目标前 1 条，共 4000 个 Unicode 字符/)).toBeVisible();
    expect(selects(core)).toEqual([asked(eventId(3), 1)]);
    expect(screen.getByText(/这次要的是目标前 6 条，实际带了前 1 条：加上再往前的那条消息，合计会超过 4000 字。/)).toBeVisible();
    expect(screen.queryByTestId("conversation-refusal")).toBeNull();
  });

  it("目标前面不足 6 条但都可用：按实际有的条数请求，不写缩短说明", async () => {
    const { core, user } = await page([message(1), message(2, 8, "outgoing"), message(3)]);
    await user.click(await conversationButton());
    expect(await screen.findByText(/实际包含 3 条，目标前 2 条，共 24 个 Unicode 字符/)).toBeVisible();
    expect(selects(core)).toEqual([asked(eventId(3), 2)]);
    expect(shortened()).toBeNull();
    expect(range()).toHaveValue(6);
  });

  it("核心带回的比请求的还少时照实写：请求了几条、实际带了几条", async () => {
    const conversation = gapped();
    const { core, user } = await page(conversation, { selectingConversation: () => fragmentOf([conversation[5]!]) });
    await user.click(await conversationButton());
    expect(await screen.findByText(/实际包含 1 条，目标前 0 条/)).toBeVisible();
    expect(selects(core)).toEqual([asked(eventId(6), 2)]);
    expect(screen.getByText(/这次要的是目标前 6 条，按消息元数据只请求了前 2 条：再往前的那条消息没有正文；实际带了前 0 条。/)).toBeVisible();
  });

  it.each([["来源已变化", CHANGED], ["片段超长", TOO_LARGE]] as const)("缩短后核心仍以%s拒绝：照旧报错，不换条数再试", async (_name, refusal) => {
    const { core, user } = await page(gapped(), { selectingConversation: () => { throw refusal; } });
    await user.click(await conversationButton());
    expect(await screen.findByTestId("conversation-refusal")).toHaveTextContent(refusal.reason_code);
    await settle();
    expect(selects(core)).toEqual([asked(eventId(6), 2)]);
    expect(screen.queryByRole("heading", { name: "仅在本机查看的会话原文" })).toBeNull();
    expect(shortened()).toBeNull();
    expect(core.callsTo("prepare_conversation_draft")).toHaveLength(0);
  });
});

describe("本机预览：改条数或改目标后重新计算", () => {
  /** m2 has no body; the default target m6 can carry m5, m4 and m3 at most. */
  const conversation = (): Synthetic[] => [message(1), message(2, null), message(3), message(4), message(5, 8, "outgoing"), message(6)];

  it("改条数：旧说明随旧片段一起消失，再预览按新条数重新计算，输入框里的数字不被改写", async () => {
    const { core, user } = await page(conversation());
    await user.click(await conversationButton());
    expect(await screen.findByText(/这次要的是目标前 6 条，实际带了前 3 条：再往前的那条消息没有正文。/)).toBeVisible();
    expect(selects(core).at(-1)).toEqual(asked(eventId(6), 3));

    fireEvent.change(range(), { target: { value: "2" } });
    expect(shortened()).toBeNull();
    expect(screen.queryByRole("heading", { name: "仅在本机查看的会话原文" })).toBeNull();
    await waitFor(() => expect(previewButton()).toBeEnabled());
    expect(shortened()).toBeNull();
    await user.click(previewButton());
    expect(await screen.findByText(/实际包含 3 条，目标前 2 条/)).toBeVisible();
    expect(selects(core).at(-1)).toEqual(asked(eventId(6), 2));
    expect(shortened()).toBeNull();

    fireEvent.change(range(), { target: { value: "5" } });
    expect(screen.queryByText(/实际包含/)).toBeNull();
    await waitFor(() => expect(previewButton()).toBeEnabled());
    await user.click(previewButton());
    expect(await screen.findByText(/这次要的是目标前 5 条，实际带了前 3 条：再往前的那条消息没有正文。/)).toBeVisible();
    expect(selects(core).at(-1)).toEqual(asked(eventId(6), 3));
    expect(selects(core)).toHaveLength(3);
    expect(range()).toHaveValue(5);
  });

  it("改目标：按新目标前面的消息重新计算；前面没有更多消息不算缩短", async () => {
    const { core, user } = await page(conversation());
    await user.click(await conversationButton());
    expect(await screen.findByText(/这次要的是目标前 6 条，实际带了前 3 条/)).toBeVisible();

    await user.click(screen.getByLabelText(`目标消息：${eventId(4)}`));
    expect(shortened()).toBeNull();
    await waitFor(() => expect(previewButton()).toBeEnabled());
    await user.click(previewButton());
    expect(await screen.findByText(/这次要的是目标前 6 条，实际带了前 1 条：再往前的那条消息没有正文。/)).toBeVisible();
    expect(selects(core).at(-1)).toEqual(asked(eventId(4), 1));
    expect(screen.getByText(/你明确选中的收到消息及紧邻的上文/)).toBeVisible();

    await user.click(screen.getByLabelText(`目标消息：${eventId(3)}`));
    await waitFor(() => expect(previewButton()).toBeEnabled());
    await user.click(previewButton());
    expect(await screen.findByText(/这次要的是目标前 6 条，实际带了前 0 条：再往前的那条消息没有正文。/)).toBeVisible();
    expect(selects(core).at(-1)).toEqual(asked(eventId(3), 0));

    await user.click(screen.getByLabelText(`目标消息：${eventId(1)}`));
    await waitFor(() => expect(previewButton()).toBeEnabled());
    await user.click(previewButton());
    expect(await screen.findByText(/实际包含 1 条，目标前 0 条/)).toBeVisible();
    expect(selects(core).at(-1)).toEqual(asked(eventId(1), 0));
    expect(shortened()).toBeNull();
    expect(selects(core)).toHaveLength(4);
  });

  it("片段用掉以后，缩短说明还在：结果旁边仍能对照要了几条、带了几条和原因；改条数后才随片段消失", async () => {
    const { core, user } = await page(conversation());
    await user.click(await conversationButton());
    expect(await screen.findByText(/这次要的是目标前 6 条，实际带了前 3 条/)).toBeVisible();
    await user.click(screen.getByRole("button", { name: "用片段写本机模板" }));
    expect(await screen.findByLabelText("你可以直接改")).toBeVisible();
    expect(screen.getByText(/选材已消费或失效/)).toBeVisible();
    expect(screen.getByText(/这次要的是目标前 6 条，实际带了前 3 条：再往前的那条消息没有正文。这里只缩短范围，不会跳过它去取更早的消息。/)).toBeVisible();
    expect(core.callsTo("prepare_conversation_draft")).toHaveLength(0);
    expect(core.callsTo("start_draft")).toHaveLength(0);

    fireEvent.change(range(), { target: { value: "2" } });
    expect(shortened()).toBeNull();
    expect(screen.queryByText(/选材已消费或失效/)).toBeNull();
  });

  it("批准提交以后，缩短说明也还在", async () => {
    const { core, user } = await page(conversation());
    await user.click(await conversationButton());
    expect(await screen.findByText(/这次要的是目标前 6 条，实际带了前 3 条/)).toBeVisible();
    await user.click(screen.getByRole("button", { name: "用片段准备模型请求" }));
    await user.click(await screen.findByRole("button", { name: "确认，开始生成" }));
    expect(await screen.findByLabelText("你可以直接改")).toBeVisible();
    expect(screen.getByText(/选材已消费或失效/)).toBeVisible();
    expect(screen.getByText(/这次要的是目标前 6 条，实际带了前 3 条：再往前的那条消息没有正文。/)).toBeVisible();
    expect(core.callsTo("start_draft")).toHaveLength(1);
    expect(selects(core)).toHaveLength(1);
  });
});

describe("本机预览：资料库所选消息的前文条数", () => {
  it("目标在已读的那页元数据里：与其他来源一样缩短并说明", async () => {
    const conversation = [message(1), message(2, null), message(3, 8, "outgoing"), { ...message(4), id: CONVERSATION_TARGET_ID }];
    const { core, user } = await fromLibrary({
      readingConversationTimeline: () => aConversationTimeline({ messages: rowsOf(conversation) }),
      selectingConversation: (request) => coreSelect(conversation, request),
    });
    await user.click(screen.getByRole("button", { name: "读取并预览资料库所选消息" }));
    expect(await screen.findByText(/实际包含 2 条，目标前 1 条，共 16 个 Unicode 字符/)).toBeVisible();
    expect(selects(core)).toEqual([asked(CONVERSATION_TARGET_ID, 1)]);
    expect(screen.getByText(/这次要的是目标前 6 条，实际带了前 1 条：再往前的那条消息没有正文。/)).toBeVisible();
    expect(screen.getByText(/你在资料库里选的那条收到消息及紧邻的上文/)).toBeVisible();
    expect(screen.queryByText(bodyOf(conversation[0]!))).toBeNull();
  });

  it("目标不在已读的那页里：算不出来，按填写的条数请求，不缩也不写说明", async () => {
    const listed = [message(1, null), message(2)];
    const { core, user } = await fromLibrary({
      readingConversationTimeline: () => aConversationTimeline({ messages: rowsOf(listed), next_after_event_id: listed[1]!.id }),
    });
    await user.click(screen.getByRole("button", { name: "读取并预览资料库所选消息" }));
    expect(await screen.findByText("合成我先确认时间")).toBeVisible();
    expect(selects(core)).toEqual([asked(CONVERSATION_TARGET_ID, 6)]);
    expect(shortened()).toBeNull();
    expect(screen.getByText(/本次目标是资料库所选的那条消息，它不在上面已显示的消息里/)).toBeVisible();
    expect(screen.getByText(/算不出它前面能带几条，所以按填写的条数请求；其中有不可用的消息或合计超过 4000 字时，预览会被整段拒绝，可以把条数改小再预览。/)).toBeVisible();
  });

  it("目标不在已读的那页里、核心整段拒绝：照旧报错，不换条数再试", async () => {
    const listed = [message(1, null), message(2)];
    const { core, user } = await fromLibrary({
      readingConversationTimeline: () => aConversationTimeline({ messages: rowsOf(listed), next_after_event_id: listed[1]!.id }),
      selectingConversation: () => { throw CHANGED; },
    });
    await user.click(screen.getByRole("button", { name: "读取并预览资料库所选消息" }));
    expect(await screen.findByTestId("conversation-refusal")).toHaveTextContent(CHANGED.reason_code);
    await settle();
    expect(selects(core)).toEqual([asked(CONVERSATION_TARGET_ID, 6)]);
    expect(screen.queryByRole("heading", { name: "仅在本机查看的会话原文" })).toBeNull();
    expect(shortened()).toBeNull();
  });
});

// Keep last: a fragment the page refuses to show leaves the shared lane paused for the rest of this file.
describe("本机预览：返回校验按实际条数收紧", () => {
  it("核心返回的条数超过实际条数加一时页面拒收，不显示它跨过无正文消息取来的原文", async () => {
    const conversation = gapped();
    const jumped = [conversation[1]!, conversation[3]!, conversation[4]!, conversation[5]!];
    const { core, user } = await page(conversation, { selectingConversation: () => fragmentOf(jumped) });
    await user.click(await conversationButton());
    expect(await screen.findByTestId("conversation-refusal")).toBeVisible();
    expect(screen.getByText(/片段返回的范围或字数与本次选择不一致，未显示/)).toBeVisible();
    await settle();
    // Four messages would have passed the old bound of six plus one; the bound is now the two asked for plus one.
    expect(selects(core)).toEqual([asked(eventId(6), 2)]);
    expect(screen.queryByRole("heading", { name: "仅在本机查看的会话原文" })).toBeNull();
    for (const row of jumped) expect(screen.queryByText(bodyOf(row))).toBeNull();
    expect(shortened()).toBeNull();
    expect(screen.queryByRole("button", { name: "用片段准备模型请求" })).toBeNull();
    expect(core.callsTo("prepare_conversation_draft")).toHaveLength(0);
  });
});
