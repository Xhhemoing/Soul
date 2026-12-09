import { StrictMode } from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";

import { Draft } from "./Draft";
import { DraftConversation } from "./DraftConversation";
import { draftLane } from "./draftRequests";
import { DraftSourceChangedError, selectConversationSegment, setUserEndpoint, type ConversationSegment, type ConversationTimeline } from "../core";
import { aConversationList, aConversationSegment, aConversationTimeline, CONVERSATION_KEY, installFakeCore, type FakeCoreOptions } from "../test/fakeCore";

// After the default preview a fragment is already held. Changing the target, the
// range or the intent must void and natively discard it, and still leave the
// conversation on screen so that one more click previews the new choice.
type Row = ConversationTimeline["messages"][number];
const eventId = (n: number): string => `0192f000-0000-7000-8000-0000000e${n.toString(16).padStart(4, "0")}`;
const row = (n: number, direction: Row["direction"] = "incoming"): Row => ({
  event_id: eventId(n), occurred_at: `2026-10-24T10:0${n}:00Z`, direction, body_chars: 6, availability: "available",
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
const previewButton = (): HTMLElement => screen.getByRole("button", { name: "在本机预览所选片段" });
const previewHeading = (): HTMLElement | null => screen.queryByRole("heading", { name: "仅在本机查看的会话原文" });

/** Three messages; the default target is the third, the first is an earlier incoming one. */
async function previewed(options: FakeCoreOptions = {}) {
  const core = installFakeCore({
    listingConversations: () => aConversationList({ conversations: [{ ...aConversationList().conversations[0]!, message_count: 3 }] }),
    readingConversationTimeline: () => aConversationTimeline({ messages: [row(1), row(2, "outgoing"), row(3)] }),
    selectingConversation: (request) => segmentFor(request.target_event_id),
    ...options,
  });
  const user = userEvent.setup(); const view = render(<Draft />);
  await user.selectOptions(await screen.findByLabelText("输入方式"), "conversation");
  await user.click(await screen.findByRole("button", { name: /选择会话：合成联系人/ }));
  expect(await screen.findByText(bodyOf(eventId(3)))).toBeVisible();
  return { core, user, ...view };
}

it("空白会话起草在 StrictMode 重放和卸载时均不丢弃原生草稿", async () => {
  const core = installFakeCore();
  const { unmount } = render(<StrictMode><DraftConversation Confirmation={() => null} renderResult={() => null} /></StrictMode>);
  await screen.findByRole("button", { name: /选择会话：合成联系人/ });
  unmount(); await settle();
  expect(core.callsTo("discard_draft")).toHaveLength(0);
});

it("来源更新后刷新会话和时间线，保留明确选择与补充说明，旧准备不可批准", async () => {
  let updated = false;
  const { core, user } = await previewed({
    listingConversations: () => aConversationList({ notice: updated ? "合成新列表" : "合成旧列表" }),
    readingConversationTimeline: () => aConversationTimeline({ messages: [row(1), row(2, "outgoing"), row(3)], notice: updated ? "合成新时间线" : "合成旧时间线" }),
  });
  await user.click(screen.getByLabelText(`目标消息：${eventId(1)}`));
  const note = screen.getByLabelText("补充说明（用于模型回复）");
  await user.type(note, "合成补充说明");
  await user.click(previewButton());
  await user.click(await screen.findByRole("button", { name: "用片段准备模型请求" }));
  const staleApprove = await screen.findByRole("button", { name: "确认，开始生成" });

  updated = true;
  await act(async () => { const change = setUserEndpoint("http://127.0.0.1:9"); staleApprove.click(); await change; });
  expect(await screen.findByText("合成新时间线")).toBeVisible();
  expect(screen.getByText("合成新列表")).toBeVisible();
  expect(screen.getByText("资料有更新")).toBeVisible();
  expect(screen.getByLabelText(`目标消息：${eventId(1)}`)).toBeChecked();
  expect(note).toHaveValue("合成补充说明");
  expect(screen.queryByText(bodyOf(eventId(1)))).toBeNull();
  expect(screen.queryByRole("button", { name: "确认，开始生成" })).toBeNull();
  expect(core.callsTo("select_conversation_segment")).toHaveLength(2);
  expect(core.callsTo("start_draft")).toHaveLength(0);
});

it("默认预览后改选目标：旧片段作废并丢弃，会话与时间线保留，再点一次预览得到新目标", async () => {
  const { core, user } = await previewed();
  const discards = core.callsTo("discard_draft").length;
  await user.click(screen.getByLabelText(`目标消息：${eventId(1)}`));
  expect(previewHeading()).toBeNull();
  expect(screen.queryByText(bodyOf(eventId(3)))).toBeNull();
  await waitFor(() => expect(core.callsTo("discard_draft")).toHaveLength(discards + 1));
  await waitFor(() => expect(previewButton()).toBeEnabled());
  expect(screen.getAllByRole("radio")).toHaveLength(3);
  expect(screen.getByLabelText(`目标消息：${eventId(1)}`)).toBeChecked();
  expect(screen.getByRole("button", { name: /选择会话：合成联系人/ })).toBeVisible();
  // Choosing a target is not a preview: nothing more was read.
  expect(core.callsTo("select_conversation_segment")).toHaveLength(1);
  expect(core.callsTo("list_conversations")).toHaveLength(1);
  expect(core.callsTo("conversation_timeline")).toHaveLength(1);

  await user.click(previewButton());
  expect(await screen.findByText(bodyOf(eventId(1)))).toBeVisible();
  // The new target is the first message of the conversation: nothing precedes it, so none is requested.
  expect(core.callsTo("select_conversation_segment").at(-1)?.payload).toEqual({ request: {
    conversation: CONVERSATION_KEY, target_event_id: eventId(1), preceding: 0,
  } });
  expect(core.callsTo("select_conversation_segment")).toHaveLength(2);
  expect(screen.getByText(/你明确选中的收到消息及紧邻的上文/)).toBeVisible();
  expect(screen.queryByText(/默认选中了最近一条收到的消息/)).toBeNull();
  expect(core.callsTo("prepare_conversation_draft")).toHaveLength(0);
  expect(core.callsTo("start_draft")).toHaveLength(0);
});

it("默认预览后改条数：旧片段作废并丢弃，再点预览用新条数预览同一目标", async () => {
  const { core, user } = await previewed();
  const discards = core.callsTo("discard_draft").length;
  fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "2" } });
  expect(previewHeading()).toBeNull();
  await waitFor(() => expect(core.callsTo("discard_draft")).toHaveLength(discards + 1));
  await waitFor(() => expect(previewButton()).toBeEnabled());
  expect(screen.getByLabelText(`目标消息：${eventId(3)}`)).toBeChecked();
  expect(core.callsTo("select_conversation_segment")).toHaveLength(1);
  await user.click(previewButton());
  expect(await screen.findByText(bodyOf(eventId(3)))).toBeVisible();
  expect(core.callsTo("select_conversation_segment").at(-1)?.payload).toEqual({ request: {
    conversation: CONVERSATION_KEY, target_event_id: eventId(3), preceding: 2,
  } });
  expect(screen.getByText(/默认选中了最近一条收到的消息及其前面的连续消息，可改选/)).toBeVisible();
});

it("默认预览后改意图：旧片段作废并丢弃，再预览后准备带上新意图", async () => {
  const { core, user } = await previewed();
  const discards = core.callsTo("discard_draft").length;
  await user.selectOptions(screen.getByLabelText("本次模型回复意图"), "decline");
  expect(previewHeading()).toBeNull();
  await waitFor(() => expect(core.callsTo("discard_draft")).toHaveLength(discards + 1));
  await waitFor(() => expect(previewButton()).toBeEnabled());
  await user.click(previewButton());
  await user.click(await screen.findByRole("button", { name: "用片段准备模型请求" }));
  expect(await screen.findByTestId("e1-body-preview")).toBeVisible();
  expect(core.callsTo("prepare_conversation_draft")).toHaveLength(1);
  expect(core.callsTo("prepare_conversation_draft")[0]?.payload).toEqual({ request: {
    selection_id: "0192f000-0000-7000-8000-00000000cc03", include_original: false, intent: { kind: "decline", note: "" },
  } });
  expect(core.callsTo("start_draft")).toHaveLength(0);
});

it("准备后在确认面板丢掉准备：片段作废并丢弃，选材保留，可再预览", async () => {
  const { core, user } = await previewed();
  await user.click(screen.getByRole("button", { name: "用片段准备模型请求" }));
  const discards = core.callsTo("discard_draft").length;
  await user.click(await screen.findByRole("button", { name: "不了，丢掉这次准备" }));
  expect(screen.queryByRole("button", { name: "确认，开始生成" })).toBeNull();
  expect(previewHeading()).toBeNull();
  await waitFor(() => expect(core.callsTo("discard_draft")).toHaveLength(discards + 1));
  await waitFor(() => expect(previewButton()).toBeEnabled());
  expect(screen.getByLabelText(`目标消息：${eventId(3)}`)).toBeChecked();
  expect(core.callsTo("start_draft")).toHaveLength(0);
});

it("片段还在时再点预览：先丢弃旧片段，再自动预览同一目标一次", async () => {
  const { core, user } = await previewed();
  const discards = core.callsTo("discard_draft").length;
  await user.click(previewButton());
  await waitFor(() => expect(core.callsTo("select_conversation_segment")).toHaveLength(2));
  expect(await screen.findByText(bodyOf(eventId(3)))).toBeVisible();
  await settle();
  expect(core.callsTo("discard_draft")).toHaveLength(discards + 1);
  expect(core.callsTo("select_conversation_segment")).toHaveLength(2);
  expect(core.callsTo("prepare_conversation_draft")).toHaveLength(0);
});

it("片段还在时再点同一会话：先丢弃旧片段，再重读时间线并预览默认目标", async () => {
  const { core, user } = await previewed();
  const discards = core.callsTo("discard_draft").length;
  await user.click(screen.getByRole("button", { name: /选择会话：合成联系人/ }));
  await waitFor(() => expect(core.callsTo("select_conversation_segment")).toHaveLength(2));
  expect(await screen.findByText(bodyOf(eventId(3)))).toBeVisible();
  await settle();
  expect(core.callsTo("discard_draft")).toHaveLength(discards + 1);
  expect(core.callsTo("conversation_timeline")).toHaveLength(2);
  expect(core.callsTo("select_conversation_segment")).toHaveLength(2);
});

it("片段还在时再点同一会话、丢弃还没返回：写明在等上一步结束，返回后才读时间线并预览", async () => {
  const pending = deferred<boolean>(); let hold = false;
  const { core, user } = await previewed({ discardingDraft: () => hold ? pending.promise : true });
  const discards = core.callsTo("discard_draft").length;
  hold = true;
  await user.click(screen.getByRole("button", { name: /选择会话：合成联系人/ }));
  await waitFor(() => expect(core.callsTo("discard_draft")).toHaveLength(discards + 1));
  await settle();
  expect(screen.getByText("正在等上一步操作结束，结束后再读取本地会话元数据…")).toBeVisible();
  expect(screen.queryByText("正在读取本地会话元数据…")).toBeNull();
  expect(core.callsTo("conversation_timeline")).toHaveLength(1);
  expect(core.callsTo("select_conversation_segment")).toHaveLength(1);

  hold = false;
  await act(async () => { pending.resolve(true); await pending.promise; });
  await waitFor(() => expect(core.callsTo("select_conversation_segment")).toHaveLength(2));
  expect(await screen.findByText(bodyOf(eventId(3)))).toBeVisible();
  expect(screen.queryByText(/正在等上一步操作结束/)).toBeNull();
  expect(core.callsTo("conversation_timeline")).toHaveLength(2);
  expect(core.callsTo("discard_draft")).toHaveLength(discards + 1);
});

it("本页丢弃期间别处也改了来源：保留选择，刷新元数据，无旧片段", async () => {
  const { core } = await previewed();
  await act(async () => {
    fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "2" } });
    await setUserEndpoint("http://127.0.0.1:9");
  });
  await settle();
  expect(screen.getAllByRole("radio")).toHaveLength(3);
  expect(screen.getByLabelText(`目标消息：${eventId(3)}`)).toBeChecked();
  expect(previewButton()).toBeEnabled();
  expect(previewHeading()).toBeNull();
  expect(core.callsTo("select_conversation_segment")).toHaveLength(1);
  expect(core.callsTo("list_conversations")).toHaveLength(2);
  expect(core.callsTo("conversation_timeline")).toHaveLength(2);
});

it("本页丢弃在途时别处只改了一次来源：确认前等候，确认后刷新元数据并保留目标", async () => {
  const pending = deferred<boolean>(); let hold = false;
  const { core } = await previewed({ discardingDraft: () => hold ? pending.promise : true });
  const discards = core.callsTo("discard_draft").length;
  hold = true;
  fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "2" } });
  await waitFor(() => expect(core.callsTo("discard_draft")).toHaveLength(discards + 1));
  // Exactly one change that is not this page's: a select invalidates the source
  // once, and is refused before any IPC because the discard is still pending.
  await act(async () => {
    await expect(selectConversationSegment({ conversation: CONVERSATION_KEY, target_event_id: eventId(1), preceding: 0 })).rejects.toBeInstanceOf(DraftSourceChangedError);
  });
  expect(core.callsTo("select_conversation_segment")).toHaveLength(1);
  // Keep the selection visible while the discard still holds the lane.
  expect(screen.getAllByRole("radio")).toHaveLength(3);
  expect(previewHeading()).toBeNull();
  expect(screen.queryByText(bodyOf(eventId(3)))).toBeNull();
  expect(previewButton()).toBeDisabled();
  expect(screen.getByRole("button", { name: /选择会话：合成联系人/ })).toBeDisabled();
  expect(screen.getByRole("button", { name: "读取已导入的一对一会话" })).toBeDisabled();
  expect(core.callsTo("list_conversations")).toHaveLength(1);
  expect(core.callsTo("conversation_timeline")).toHaveLength(1);

  hold = false;
  await act(async () => { pending.resolve(true); await pending.promise; });
  await settle();
  expect(screen.getAllByRole("radio")).toHaveLength(3);
  expect(screen.getByLabelText(`目标消息：${eventId(3)}`)).toBeChecked();
  expect(previewButton()).toBeEnabled();
  expect(previewHeading()).toBeNull();
  expect(core.callsTo("select_conversation_segment")).toHaveLength(1);
  expect(core.callsTo("list_conversations")).toHaveLength(2);
  expect(core.callsTo("conversation_timeline")).toHaveLength(2);
  expect(core.callsTo("discard_draft")).toHaveLength(discards + 1);
  expect(draftLane.snapshot()).toEqual({ busy: false, uncertain: false });
});

it("本页丢弃结束后来源再变化：只在外部变化后刷新元数据", async () => {
  const { core } = await previewed();
  const discards = core.callsTo("discard_draft").length;
  fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "2" } });
  await waitFor(() => expect(core.callsTo("discard_draft")).toHaveLength(discards + 1));
  await waitFor(() => expect(previewButton()).toBeEnabled());
  expect(screen.getAllByRole("radio")).toHaveLength(3);
  expect(core.callsTo("list_conversations")).toHaveLength(1);
  expect(core.callsTo("conversation_timeline")).toHaveLength(1);
  await act(async () => { await setUserEndpoint("http://127.0.0.1:9"); });
  await settle();
  expect(screen.getByLabelText(`目标消息：${eventId(3)}`)).toBeChecked();
  expect(previewButton()).toBeEnabled();
  expect(previewHeading()).toBeNull();
  expect(core.callsTo("list_conversations")).toHaveLength(2);
  expect(core.callsTo("conversation_timeline")).toHaveLength(2);
});

it("本页丢弃在途时路由变化：照旧清空，丢弃确认后也不恢复", async () => {
  const pending = deferred<boolean>(); let hold = false;
  const { core } = await previewed({ discardingDraft: () => hold ? pending.promise : true });
  const discards = core.callsTo("discard_draft").length;
  hold = true;
  fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "2" } });
  await waitFor(() => expect(core.callsTo("discard_draft")).toHaveLength(discards + 1));
  expect(screen.getAllByRole("radio")).toHaveLength(3);
  act(() => { window.location.hash = "#/graph"; window.dispatchEvent(new HashChangeEvent("hashchange")); });
  expect(screen.queryAllByRole("radio")).toHaveLength(0);
  await act(async () => { pending.resolve(true); await pending.promise; });
  await settle();
  expect(screen.queryAllByRole("radio")).toHaveLength(0);
  expect(screen.queryByRole("button", { name: /选择会话：/ })).toBeNull();
  expect(previewButton()).toBeDisabled();
  expect(core.callsTo("select_conversation_segment")).toHaveLength(1);
  expect(draftLane.snapshot()).toEqual({ busy: false, uncertain: false });
  act(() => { window.location.hash = ""; window.dispatchEvent(new HashChangeEvent("hashchange")); });
});

it("本页丢弃在途时卸载：槽照常释放，只执行已经开始的丢弃", async () => {
  const pending = deferred<boolean>(); let hold = false;
  const { core, unmount } = await previewed({ discardingDraft: () => hold ? pending.promise : true });
  const discards = core.callsTo("discard_draft").length;
  hold = true;
  fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "2" } });
  await waitFor(() => expect(core.callsTo("discard_draft")).toHaveLength(discards + 1));
  unmount();
  hold = false;
  await act(async () => { pending.resolve(true); await pending.promise; });
  await waitFor(() => expect(draftLane.snapshot()).toEqual({ busy: false, uncertain: false }));
  expect(core.callsTo("discard_draft")).toHaveLength(discards + 1);
});

// Keep last: an unconfirmed discard leaves the shared lane paused for this file.
it("本页丢弃的回执未知：不保留选材，端点起草暂停；之后点会话只选默认目标，不自动预览", async () => {
  let broken = false;
  const { core, user } = await previewed({ discardingDraft: () => { if (broken) throw new Error("合成丢弃断连"); return true; } });
  broken = true;
  fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "2" } });
  expect(await screen.findByText(/上一次端点操作的结果未能确认/)).toBeVisible();
  await settle();
  expect(screen.queryAllByRole("radio")).toHaveLength(0);
  expect(screen.queryByRole("button", { name: /选择会话：/ })).toBeNull();
  expect(previewButton()).toBeDisabled();
  expect(core.callsTo("select_conversation_segment")).toHaveLength(1);

  await user.click(screen.getByRole("button", { name: "读取已导入的一对一会话" }));
  await user.click(await screen.findByRole("button", { name: /选择会话：合成联系人/ }));
  await waitFor(() => expect(screen.getByLabelText(`目标消息：${eventId(3)}`)).toBeChecked());
  await settle();
  expect(core.callsTo("select_conversation_segment")).toHaveLength(1);
  expect(previewHeading()).toBeNull();
  expect(previewButton()).toBeDisabled();
});
