import { StrictMode } from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { App } from "../App";
import { Draft } from "./Draft";
import {
  ignoreLocalInsight, setUserEndpoint, type ConversationList, type ConversationSegment, type ConversationTimeline,
  type ConversationTimelineRequest, type LocalInsight,
} from "../core";
import {
  aConversationList, aConversationSegment, aConversationTimeline, CONVERSATION_KEY, CONVERSATION_TARGET_ID,
  forbidNetwork, installFakeCore, type FakeCoreOptions,
} from "../test/fakeCore";

type Row = ConversationTimeline["messages"][number];
const eventId = (n: number): string => `0192f000-0000-7000-8000-0000000d${n.toString(16).padStart(4, "0")}`;
const row = (n: number, direction: Row["direction"] = "incoming", availability: Row["availability"] = "available"): Row => ({
  event_id: eventId(n), occurred_at: `2026-10-24T${String(10 + Math.floor(n / 60)).padStart(2, "0")}:${String(n % 60).padStart(2, "0")}:00Z`,
  direction, body_chars: availability === "available" ? 6 : null, availability,
});
const rows = (from: number, to: number): Row[] => Array.from({ length: to - from + 1 }, (_, index) => row(from + index));
const listOf = (messageCount: number): ConversationList => aConversationList({
  conversations: [{ ...aConversationList().conversations[0]!, message_count: messageCount }],
});
const bodyOf = (target: string): string => `合成正文 ${target.slice(-4)}`;
const segmentFor = (target: string): ConversationSegment => aConversationSegment({
  target_event_id: target, message_count: 1, total_chars: Array.from(bodyOf(target)).length,
  messages: [{ event_id: target, occurred_at: "2026-10-24T10:01:00Z", direction: "incoming", body: bodyOf(target) }],
});
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}
const settle = (): Promise<void> => act(async () => { await new Promise<void>((done) => { window.setTimeout(done, 40); }); });
const conversationButton = (): Promise<HTMLElement> => screen.findByRole("button", { name: /选择会话：合成联系人/ });
const payloads = (calls: readonly { readonly payload: unknown }[]): unknown[] => calls.map((call) => call.payload);

async function page(options: FakeCoreOptions = {}) {
  const core = installFakeCore(options);
  const user = userEvent.setup();
  const view = render(<Draft />);
  await user.selectOptions(await screen.findByLabelText("输入方式"), "conversation");
  return { core, user, ...view };
}
type Change = "source" | "range" | "mode" | "route" | "unmount";
async function apply(change: Change, user: ReturnType<typeof userEvent.setup>, unmount: () => void): Promise<void> {
  if (change === "source") await act(async () => { await setUserEndpoint("http://127.0.0.1:9"); });
  else if (change === "range") fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "0" } });
  else if (change === "mode") await user.selectOptions(screen.getByLabelText("输入方式"), "paste");
  else if (change === "route") act(() => { window.location.hash = "#/graph"; window.dispatchEvent(new HashChangeEvent("hashchange")); });
  else unmount();
}

describe("一对一会话起草：进入即读列表", () => {
  it("复合 emoji 的无效计数可恢复，正确的 Unicode scalar 计数可预览", async () => {
    const emoji = "👩‍💻";
    let totalChars = 5;
    const { user } = await page({ selectingConversation: (request) => {
      const segment = segmentFor(request.target_event_id);
      return { ...segment, total_chars: totalChars, messages: [{ ...segment.messages[0]!, body: emoji }] };
    } });
    await user.click(await conversationButton());
    expect(await screen.findByText(/片段返回的范围或字数与本次选择不一致/)).toBeVisible();
    totalChars = 3;
    const retry = screen.getByRole("button", { name: "在本机预览所选片段" });
    expect(retry).toBeEnabled();
    await user.click(retry);
    expect(await screen.findByText(emoji)).toBeVisible();
  });

  it("进入会话模式后自动读一次会话列表；选会话前不读时间线、不选片段", async () => {
    const network = forbidNetwork(); const { core } = await page();
    expect(await conversationButton()).toBeVisible();
    await settle();
    expect(payloads(core.callsTo("list_conversations"))).toEqual([{ request: {} }]);
    for (const command of ["conversation_timeline", "select_conversation_segment", "library_item", "prepare_conversation_draft", "draft_conversation_reply", "start_draft"]) {
      expect(core.callsTo(command)).toHaveLength(0);
    }
    expect(screen.getByRole("button", { name: "读取已导入的一对一会话" })).toBeEnabled();
    expect(screen.getByText(/默认选中其中最近一条正文可用的收到消息/)).toBeVisible();
    expect(network).toEqual([]);
  });

  it("StrictMode 重放挂载时也只读一次列表", async () => {
    const core = installFakeCore(); const user = userEvent.setup();
    render(<StrictMode><Draft /></StrictMode>);
    await user.selectOptions(await screen.findByLabelText("输入方式"), "conversation");
    expect(await conversationButton()).toBeVisible();
    await settle();
    expect(core.callsTo("list_conversations")).toHaveLength(1);
    expect(core.callsTo("conversation_timeline")).toHaveLength(0);
  });

  it("进入时别处的来源写入还没结束：等它结束后才读一次列表，期间不读也不显示拒绝", async () => {
    const pending = deferred<LocalInsight>();
    const core = installFakeCore({ ignoringInsight: () => pending.promise });
    const user = userEvent.setup(); render(<Draft />);
    const write = ignoreLocalInsight("synthetic-pending-write");
    await user.selectOptions(await screen.findByLabelText("输入方式"), "conversation");
    await settle();
    expect(core.callsTo("list_conversations")).toHaveLength(0);
    expect(screen.queryByTestId("conversation-refusal")).toBeNull();
    // Nothing is being read yet, and the page says so.
    expect(screen.getByText("正在等上一步操作结束，结束后再读取本地会话元数据…")).toBeVisible();
    expect(screen.queryByText("正在读取本地会话元数据…")).toBeNull();
    await act(async () => { pending.resolve({} as LocalInsight); await write; });
    expect(await conversationButton()).toBeVisible();
    await settle();
    expect(core.callsTo("list_conversations")).toHaveLength(1);
    expect(core.callsTo("conversation_timeline")).toHaveLength(0);
    expect(screen.queryByTestId("conversation-refusal")).toBeNull();
  });

  it("来源变化自动刷新列表，按钮仍可手动重读", async () => {
    let notice = "旧会话列表";
    const { core, user } = await page({ listingConversations: () => aConversationList({ notice }) });
    expect(await conversationButton()).toBeVisible();
    notice = "新会话列表";
    await act(async () => { await setUserEndpoint("http://127.0.0.1:9"); });
    expect(await screen.findByText(notice)).toBeVisible();
    expect(core.callsTo("list_conversations")).toHaveLength(2);
    await user.click(screen.getByRole("button", { name: "读取已导入的一对一会话" }));
    expect(await conversationButton()).toBeVisible();
    expect(core.callsTo("list_conversations")).toHaveLength(3);
    expect(core.callsTo("conversation_timeline")).toHaveLength(0);
  });
});

describe("一对一会话起草：点会话即本机预览", () => {
  it("短会话默认选最近一条可用的收到消息并预览；此时不准备、不批准，点准备后才出现确认", async () => {
    const network = forbidNetwork(); const { core, user } = await page();
    await user.click(await conversationButton());
    expect(await screen.findByRole("heading", { name: "仅在本机查看的会话原文" })).toBeVisible();
    expect(screen.getByText("合成我先确认时间")).toBeVisible();
    expect(payloads(core.callsTo("conversation_timeline"))).toEqual([{ request: { conversation: CONVERSATION_KEY } }]);
    // Six are asked for; the metadata lists one message before the target, so one is requested.
    expect(payloads(core.callsTo("select_conversation_segment"))).toEqual([{ request: {
      conversation: CONVERSATION_KEY, target_event_id: CONVERSATION_TARGET_ID, preceding: 1,
    } }]);
    expect(screen.getByLabelText(`目标消息：${CONVERSATION_TARGET_ID}`)).toBeChecked();
    expect(screen.getByText(/本地查看不等于提供给模型/)).toBeVisible();
    expect(screen.getByText(/默认选中了最近一条收到的消息及其前面的连续消息，可改选/)).toBeVisible();
    expect(screen.queryByText(/你明确选中的/)).toBeNull();
    await settle();
    expect(core.callsTo("prepare_conversation_draft")).toHaveLength(0);
    expect(core.callsTo("draft_conversation_reply")).toHaveLength(0);
    expect(core.callsTo("start_draft")).toHaveLength(0);
    expect(core.callsTo("select_conversation_segment")).toHaveLength(1);
    expect(screen.queryByRole("heading", { name: "确认这一次要生成什么" })).toBeNull();
    expect(screen.queryByTestId("e1-body-preview")).toBeNull();

    await user.click(screen.getByRole("button", { name: "用片段准备模型请求" }));
    expect(await screen.findByTestId("e1-body-preview")).toHaveTextContent("[本次片段正文默认占位]");
    expect(payloads(core.callsTo("prepare_conversation_draft"))).toEqual([{ request: {
      selection_id: "0192f000-0000-7000-8000-00000000cc03", include_original: false, intent: { kind: "answer_only", note: "" },
    } }]);
    expect(core.callsTo("start_draft")).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "确认，开始生成" }));
    expect(await screen.findByLabelText("你可以直接改")).toBeVisible();
    expect(core.callsTo("start_draft")).toHaveLength(1);
    expect(core.callsTo("select_conversation_segment")).toHaveLength(1);
    expect(network).toEqual([]);
  });

  it.each([
    ["最后一条是本人发出", row(4, "outgoing")],
    ["最后一条收到但没有正文", row(4, "incoming", "no_body")],
    ["最后一条收到但来源不可用", row(4, "incoming", "unavailable")],
    ["最后一条收到但正文超限", row(4, "incoming", "too_large")],
  ] as const)("%s时默认取更早那条可用的收到消息", async (_name, last) => {
    const { core, user } = await page({
      listingConversations: () => listOf(4),
      readingConversationTimeline: () => aConversationTimeline({ messages: [row(1), row(2), row(3, "outgoing"), last] }),
      selectingConversation: (request) => segmentFor(request.target_event_id),
    });
    await user.click(await conversationButton());
    expect(await screen.findByText(bodyOf(eventId(2)))).toBeVisible();
    // Only the first message precedes the second, so one is requested although six are asked for.
    expect(payloads(core.callsTo("select_conversation_segment"))).toEqual([{ request: {
      conversation: CONVERSATION_KEY, target_event_id: eventId(2), preceding: 1,
    } }]);
    expect(screen.getByLabelText(`目标消息：${eventId(2)}`)).toBeChecked();
    expect(screen.getByLabelText(`目标消息：${eventId(4)}`)).toBeDisabled();
    expect(screen.getByText(/默认选中了最近一条收到的消息及其前面的连续消息，可改选/)).toBeVisible();
    // Only a newer incoming message that could not be used is reported as passed over.
    expect(screen.queryAllByText(/更新的收到消息没有可用正文，所以没有选它/)).toHaveLength(last.direction === "incoming" ? 1 : 0);
  });

  it("一条可用的收到消息都没有时不自动预览，并说明原因", async () => {
    const { core, user } = await page({
      listingConversations: () => listOf(2),
      readingConversationTimeline: () => aConversationTimeline({ messages: [row(1, "outgoing"), row(2, "incoming", "no_body")] }),
    });
    await user.click(await conversationButton());
    expect(await screen.findByText(/这个会话里没有正文可用的收到消息/)).toBeVisible();
    await settle();
    expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
    expect(screen.queryByRole("heading", { name: "仅在本机查看的会话原文" })).toBeNull();
    expect(screen.getAllByRole("radio").every((input) => !(input as HTMLInputElement).checked)).toBe(true);
    expect(screen.getByRole("button", { name: "在本机预览所选片段" })).toBeDisabled();
  });

  it("条数无效时点会话只选中默认目标，不读取正文", async () => {
    const { core, user } = await page();
    await conversationButton();
    fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "10" } });
    await user.click(await conversationButton());
    expect(await screen.findByLabelText(`目标消息：${CONVERSATION_TARGET_ID}`)).toBeChecked();
    await settle();
    expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
    expect(screen.getByRole("button", { name: "在本机预览所选片段" })).toBeDisabled();
  });
});

describe("一对一会话起草：多页与长会话", () => {
  it("多页但不超过 250 条时自动读完，再默认选最新一条可用的收到消息", async () => {
    const requests: ConversationTimelineRequest[] = [];
    const { core, user } = await page({
      listingConversations: () => listOf(45),
      readingConversationTimeline: (request) => {
        requests.push(request);
        return request.after_event_id === undefined
          ? aConversationTimeline({ messages: rows(1, 20), next_after_event_id: eventId(20) })
          : aConversationTimeline({ messages: [...rows(21, 44), row(45, "outgoing")] });
      },
      selectingConversation: (request) => segmentFor(request.target_event_id),
    });
    await user.click(await conversationButton());
    expect(await screen.findByText(bodyOf(eventId(44)))).toBeVisible();
    expect(requests).toEqual([
      { conversation: CONVERSATION_KEY },
      { conversation: CONVERSATION_KEY, after_event_id: eventId(20), limit: 50 },
    ]);
    expect(payloads(core.callsTo("select_conversation_segment"))).toEqual([{ request: {
      conversation: CONVERSATION_KEY, target_event_id: eventId(44), preceding: 6,
    } }]);
    expect(screen.getAllByRole("radio")).toHaveLength(45);
    expect(screen.getByLabelText(`目标消息：${eventId(44)}`)).toBeChecked();
    expect(screen.queryByRole("button", { name: "继续读取消息元数据" })).toBeNull();
    expect(screen.queryByText(/这个会话较长/)).toBeNull();
  });

  it("超过 250 条时只显示第一页：不选默认、不自动预览，提示去资料库找最近的消息", async () => {
    const { core, user } = await page({
      listingConversations: () => listOf(300),
      readingConversationTimeline: () => aConversationTimeline({ messages: rows(1, 20), next_after_event_id: eventId(20) }),
    });
    await user.click(await conversationButton());
    expect(await screen.findByText(/这个会话较长（300 条），这里从最早的消息开始显示。要回复最近的消息，可以在资料库里找到那条消息，再点“选择这条消息开始回复”。/)).toBeVisible();
    await settle();
    expect(screen.getByRole("link", { name: "去资料库找这条消息" })).toHaveAttribute("href", "#/library");
    expect(payloads(core.callsTo("conversation_timeline"))).toEqual([{ request: { conversation: CONVERSATION_KEY } }]);
    expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
    expect(screen.getAllByRole("radio")).toHaveLength(20);
    expect(screen.getAllByRole("radio").every((input) => !(input as HTMLInputElement).checked)).toBe(true);
    expect(screen.getByRole("button", { name: "继续读取消息元数据" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "在本机预览所选片段" })).toBeDisabled();
    expect(screen.queryByRole("heading", { name: "仅在本机查看的会话原文" })).toBeNull();
  });

  it("列表说不超过 250 条但一直读不完时，最多再读 5 页就停，不选默认、不自动预览", async () => {
    let page_ = 0;
    const { core, user } = await page({
      listingConversations: () => listOf(30),
      readingConversationTimeline: (request) => {
        const from = request.after_event_id === undefined ? 1 : 21 + 50 * page_++;
        const size = request.after_event_id === undefined ? 20 : 50;
        return aConversationTimeline({ messages: rows(from, from + size - 1), next_after_event_id: eventId(from + size - 1) });
      },
    });
    await user.click(await conversationButton());
    // Six reads and 270 rendered rows: on a busy machine this outlasts the default one second.
    expect(await screen.findByText(/这个会话较长（超过 270 条）/, {}, { timeout: 8000 })).toBeVisible();
    await settle();
    expect(core.callsTo("conversation_timeline")).toHaveLength(6);
    expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
    expect(screen.getAllByRole("radio").every((input) => !(input as HTMLInputElement).checked)).toBe(true);
    expect(screen.getByRole("button", { name: "继续读取消息元数据" })).toBeEnabled();
  }, 15000);

  it("后续页读取被拒绝时停止自动读取：不重试、不选默认、不预览，已读的仍可继续手动读取", async () => {
    const { core, user } = await page({
      listingConversations: () => listOf(45),
      readingConversationTimeline: (request) => {
        if (request.after_event_id !== undefined) throw { reason_code: "CONVERSATION_SOURCE_UNAVAILABLE", explanation: "合成来源无法核对" };
        return aConversationTimeline({ messages: rows(1, 20), next_after_event_id: eventId(20) });
      },
    });
    await user.click(await conversationButton());
    expect(await screen.findByTestId("conversation-refusal")).toBeVisible();
    await settle();
    expect(core.callsTo("conversation_timeline")).toHaveLength(2);
    expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
    expect(screen.getAllByRole("radio")).toHaveLength(20);
    expect(screen.getAllByRole("radio").every((input) => !(input as HTMLInputElement).checked)).toBe(true);
    expect(screen.getByRole("button", { name: "继续读取消息元数据" })).toBeEnabled();
    expect(screen.getByText(/消息还没有读完，所以没有默认选中目标/)).toBeVisible();
  });

  it("后续页与所选会话不一致或事件重复时不采用，也不预览", async () => {
    const { core, user } = await page({
      listingConversations: () => listOf(45),
      readingConversationTimeline: (request) => request.after_event_id === undefined
        ? aConversationTimeline({ messages: rows(1, 20), next_after_event_id: eventId(20) })
        : aConversationTimeline({ messages: rows(20, 30) }),
    });
    await user.click(await conversationButton());
    expect(await screen.findByTestId("conversation-refusal")).toBeVisible();
    expect(screen.getByText(/时间线事件重复，未采用/)).toBeVisible();
    await settle();
    expect(core.callsTo("conversation_timeline")).toHaveLength(2);
    expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
    expect(screen.getAllByRole("radio")).toHaveLength(20);
  });
});

describe("一对一会话起草：自动步骤在途时的失效", () => {
  it.each(["source", "route", "mode", "unmount"] as const)("自动读取会话列表在途遇%s变化，迟到列表不显示", async (change) => {
    const pending = deferred<ConversationList>();
    let obsolete = true;
    const { core, user, unmount } = await page({ listingConversations: () => obsolete ? pending.promise : aConversationList({ notice: "合成最新列表" }) });
    await waitFor(() => expect(core.callsTo("list_conversations")).toHaveLength(1));
    obsolete = false;
    await apply(change, user, unmount);
    await act(async () => { pending.resolve(aConversationList({ notice: "合成迟到列表" })); await pending.promise; });
    await settle();
    expect(screen.queryByText("合成迟到列表")).toBeNull();
    if (change === "source") expect(await screen.findByText("合成最新列表")).toBeVisible();
    else expect(screen.queryByRole("button", { name: /选择会话：/ })).toBeNull();
    expect(screen.queryByTestId("conversation-refusal")).toBeNull();
    expect(core.callsTo("list_conversations")).toHaveLength(change === "source" ? 2 : 1);
    expect(core.callsTo("conversation_timeline")).toHaveLength(0);
  });

  it.each(["range", "intent"] as const)("自动读取会话列表在途时用户自己改了%s：那次读取作废，只再读一次，列表照常出现", async (change) => {
    const pending = deferred<ConversationList>();
    const { core } = await page({ listingConversations: () => pending.promise });
    await waitFor(() => expect(core.callsTo("list_conversations")).toHaveLength(1));
    if (change === "range") fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "0" } });
    else fireEvent.change(screen.getByLabelText("本次模型回复意图"), { target: { value: "decline" } });
    await waitFor(() => expect(core.callsTo("list_conversations")).toHaveLength(2));
    await act(async () => { pending.resolve(aConversationList()); await pending.promise; });
    expect(await conversationButton()).toBeVisible();
    await settle();
    expect(payloads(core.callsTo("list_conversations"))).toEqual([{ request: {} }, { request: {} }]);
    expect(core.callsTo("conversation_timeline")).toHaveLength(0);
    expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
  });

  it.each(["source", "range", "route", "mode", "unmount"] as const)("点会话后读取时间线在途遇%s变化，迟到时间线不显示、不选目标、不预览", async (change) => {
    const pending = deferred<ConversationTimeline>();
    let obsolete = true;
    const { core, user, unmount } = await page({ readingConversationTimeline: () => obsolete ? pending.promise : aConversationTimeline({ notice: "合成最新时间线" }) });
    await user.click(await conversationButton());
    await waitFor(() => expect(core.callsTo("conversation_timeline")).toHaveLength(1));
    obsolete = false;
    await apply(change, user, unmount);
    await act(async () => { pending.resolve(aConversationTimeline({ notice: "合成迟到时间线" })); await pending.promise; });
    await settle();
    expect(screen.queryByText("合成迟到时间线")).toBeNull();
    if (change === "source") expect(await screen.findByText("合成最新时间线")).toBeVisible();
    else expect(screen.queryAllByRole("radio")).toHaveLength(0);
    expect(core.callsTo("conversation_timeline")).toHaveLength(change === "source" ? 2 : 1);
    expect(screen.queryAllByRole("radio", { checked: true })).toHaveLength(0);
    expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
    expect(screen.queryByRole("heading", { name: "仅在本机查看的会话原文" })).toBeNull();
  });

  it.each(["source", "range", "route", "mode", "unmount"] as const)("自动读后续页在途遇%s变化：不再读下一页、不选默认、不预览", async (change) => {
    const pending = deferred<ConversationTimeline>();
    const { core, user, unmount } = await page({
      listingConversations: () => listOf(95),
      readingConversationTimeline: (request) => request.after_event_id === undefined
        ? aConversationTimeline({ messages: rows(1, 20), next_after_event_id: eventId(20) })
        : pending.promise,
      selectingConversation: (request) => segmentFor(request.target_event_id),
    });
    await user.click(await conversationButton());
    await waitFor(() => expect(core.callsTo("conversation_timeline")).toHaveLength(2));
    await apply(change, user, unmount);
    await act(async () => { pending.resolve(aConversationTimeline({ messages: rows(21, 70), next_after_event_id: eventId(70) })); await pending.promise; });
    await settle();
    expect(core.callsTo("conversation_timeline")).toHaveLength(change === "source" ? 3 : 2);
    expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
    // An input edit keeps the first page, and a source change refreshes it without adopting the late second page.
    expect(screen.queryAllByRole("radio")).toHaveLength(change === "range" || change === "source" ? 20 : 0);
    expect(screen.queryAllByRole("radio").filter((input) => (input as HTMLInputElement).checked)).toHaveLength(0);
    expect(screen.queryByRole("heading", { name: "仅在本机查看的会话原文" })).toBeNull();
  });

  it.each([["source", 0], ["range", 1], ["mode", 1], ["route", 0], ["unmount", 1]] as const)(
    "自动本机预览在途遇%s变化，迟到片段不显示，丢弃请求与原先一样多 %i 次", async (change, discards) => {
      const pending = deferred<ConversationSegment>();
      const { core, user, unmount } = await page({ selectingConversation: () => pending.promise });
      await user.click(await conversationButton());
      await waitFor(() => expect(core.callsTo("select_conversation_segment")).toHaveLength(1));
      const before = core.callsTo("discard_draft").length;
      await apply(change, user, unmount);
      await act(async () => { pending.resolve(aConversationSegment()); await pending.promise; });
      await settle();
      expect(screen.queryByRole("heading", { name: "仅在本机查看的会话原文" })).toBeNull();
      expect(screen.queryByText("合成我先确认时间")).toBeNull();
      expect(core.callsTo("discard_draft")).toHaveLength(before + discards);
      expect(core.callsTo("select_conversation_segment")).toHaveLength(1);
      expect(core.callsTo("prepare_conversation_draft")).toHaveLength(0);
      expect(core.callsTo("start_draft")).toHaveLength(0);
    });
});

describe("一对一会话起草：批准后的结果", () => {
  it("正式应用里批准后不点“核对本次执行结果”也会出现结果，批准只提交一次", async () => {
    window.location.hash = "#/draft";
    await new Promise<void>((resolve) => { window.setTimeout(resolve, 0); });
    let completed = false;
    const core = installFakeCore({
      startingDraft: (request) => ({ operation_id: request.operation_id, state: "running", physical_running: true, result_available: false, reason_code: null }),
      readingDraftOperation: (id) => ({ operation_id: id, state: completed ? "completed" : "running", physical_running: !completed, result_available: completed, reason_code: null }),
    });
    const user = userEvent.setup(); render(<App />);
    await user.selectOptions(await screen.findByLabelText("输入方式"), "conversation");
    await user.click(await conversationButton());
    await user.click(await screen.findByRole("button", { name: "用片段准备模型请求" }));
    await user.click(await screen.findByRole("button", { name: "确认，开始生成" }));
    await waitFor(() => expect(core.callsTo("draft_operation").length).toBeGreaterThan(0), { timeout: 3000 });
    expect(screen.queryByLabelText("你可以直接改")).toBeNull();
    completed = true;
    expect(await screen.findByLabelText("你可以直接改", {}, { timeout: 3000 })).toBeVisible();
    expect(core.callsTo("start_draft")).toHaveLength(1);
    expect(core.callsTo("prepare_conversation_draft")).toHaveLength(1);
    expect(core.callsTo("draft_operation_result")).toHaveLength(1);
  });
});
