import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { Draft } from "./Draft";
import { setUserEndpoint, type ConversationSegment, type E1DraftPlan } from "../core";
import { aConversationList, aConversationSegment, aConversationTimeline, anE1Plan, CONVERSATION_KEY, CONVERSATION_TARGET_ID, forbidNetwork, installFakeCore, type FakeCoreOptions } from "../test/fakeCore";

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}

async function page(options: FakeCoreOptions = {}) {
  const core = installFakeCore(options);
  const user = userEvent.setup();
  const view = render(<Draft />);
  await user.selectOptions(await screen.findByLabelText("输入方式"), "conversation");
  return { core, user, ...view };
}

/**
 * Leaves the target picked with nothing previewed, so the explicit preview
 * button is what gets exercised. The list is read on entry and clicking a
 * conversation previews its default target, unless the range is invalid at
 * that moment; the range is put back to its default afterwards.
 */
async function target(user: ReturnType<typeof userEvent.setup>) {
  const range = screen.getByLabelText("包含目标前面的连续消息条数");
  await screen.findByRole("button", { name: /选择会话：合成联系人/ });
  fireEvent.change(range, { target: { value: "10" } });
  await user.click(await screen.findByRole("button", { name: /选择会话：合成联系人/ }));
  await waitFor(() => expect(screen.getByLabelText(`目标消息：${CONVERSATION_TARGET_ID}`)).toBeChecked());
  fireEvent.change(range, { target: { value: "6" } });
}

/** One click on the conversation reads its metadata and previews the default target locally. */
async function preview(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("button", { name: /选择会话：合成联系人/ }));
  return screen.findByRole("heading", { name: "仅在本机查看的会话原文" });
}

describe("从已导入的一对一会话起草", () => {
  it("可明确选择会话输入方式，进入时不自动准备或生成", async () => {
    const network = forbidNetwork();
    const core = installFakeCore();
    const user = userEvent.setup();
    render(<Draft />);

    await user.selectOptions(await screen.findByLabelText("输入方式"), "conversation");

    expect(screen.getByRole("heading", { name: "选择已导入的一对一会话" })).toBeVisible();
    expect(screen.queryByLabelText("原文")).toBeNull();
    for (const command of ["select_conversation_segment", "prepare_conversation_draft", "start_draft"]) {
      expect(core.callsTo(command)).toHaveLength(0);
    }
    expect(network).toEqual([]);
  });

  it("默认前6条，先只读metadata；明确预览后显示完整本地片段，准备只交selection_id", async () => {
    const network = forbidNetwork(); const { core, user } = await page();
    const range = screen.getByLabelText("包含目标前面的连续消息条数");
    expect(range).not.toBeVisible();
    await user.click(screen.getByText("调整前文范围"));
    expect(range).toBeVisible();
    expect(range).toHaveValue(6);
    await target(user);
    expect(screen.getByLabelText("包含目标前面的连续消息条数")).toHaveValue(6);
    expect(screen.queryByText("合成我先确认时间")).toBeNull();
    expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
    await user.click(screen.getByRole("button", { name: "在本机预览所选片段" }));
    expect(await screen.findByText("合成我先确认时间")).toBeVisible();
    // Six are asked for; the metadata lists one message before the target, so one is requested.
    expect(core.callsTo("select_conversation_segment")[0]?.payload).toEqual({ request: {
      conversation: CONVERSATION_KEY, target_event_id: CONVERSATION_TARGET_ID, preceding: 1,
    } });
    expect(screen.getByLabelText("包含目标前面的连续消息条数")).toHaveValue(6);
    expect(screen.queryByText(/这次要的是目标前/)).toBeNull();
    expect(screen.getByText(/实际包含 2 条/)).toBeVisible();
    await user.click(screen.getByRole("button", { name: "用片段准备模型请求" }));
    expect(await screen.findByTestId("e1-body-preview")).toHaveTextContent("[本次片段正文默认占位]");
    expect(core.callsTo("prepare_conversation_draft")[0]?.payload).toEqual({ request: {
      selection_id: "0192f000-0000-7000-8000-00000000cc03", include_original: false, intent: { kind: "answer_only", note: "" },
    } });
    expect(core.callsTo("start_draft")).toHaveLength(0);
    expect(network).toEqual([]);
  });

  it("片段原文仅本次二次确认，批准仍只交核心返回的ID与hash", async () => {
    const { core, user } = await page(); await preview(user);
    await user.click(screen.getByRole("button", { name: "用片段准备模型请求" }));
    await user.click(await screen.findByRole("button", { name: "本次片段按原文带上" }));
    expect(await screen.findByTestId("e1-body-preview")).toHaveTextContent("合成我先确认时间");
    expect(core.callsTo("prepare_conversation_draft").map((call) => call.payload)).toEqual([
      { request: { selection_id: "0192f000-0000-7000-8000-00000000cc03", include_original: false, intent: { kind: "answer_only", note: "" } } },
      { request: { selection_id: "0192f000-0000-7000-8000-00000000cc03", include_original: true, intent: { kind: "answer_only", note: "" } } },
    ]);
    await user.click(screen.getByRole("button", { name: "确认，开始生成" }));
    expect(await screen.findByLabelText("你可以直接改")).toBeVisible();
    expect(core.callsTo("start_draft")[0]?.payload).toEqual({ request: { operation_id: expect.any(String), approval: {
      preparation_id: "0192f000-0000-7000-8000-00000000ee11", plan_hash: "a".repeat(64),
    } } });
    fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "0" } });
    expect(screen.queryByLabelText("你可以直接改")).toBeNull();
    expect(screen.queryByRole("button", { name: "确认，开始生成" })).toBeNull();
  });

  it.each(["source", "range", "mode", "route", "unmount"] as const)("select迟到遇%s变化不恢复旧片段", async (change) => {
    const pending = deferred<ConversationSegment>();
    const { user, core, unmount } = await page({ selectingConversation: () => pending.promise });
    await target(user);
    await user.click(screen.getByRole("button", { name: "在本机预览所选片段" }));
    await waitFor(() => expect(core.callsTo("select_conversation_segment")).toHaveLength(1));
    if (change === "source") await act(async () => { await setUserEndpoint("http://127.0.0.1:9"); });
    else if (change === "range") fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "0" } });
    else if (change === "mode") await user.selectOptions(screen.getByLabelText("输入方式"), "paste");
    else if (change === "route") act(() => { window.location.hash = "#/graph"; window.dispatchEvent(new HashChangeEvent("hashchange")); });
    else unmount();
    await act(async () => { pending.resolve(aConversationSegment()); await pending.promise; });
    expect(screen.queryByRole("heading", { name: "仅在本机查看的会话原文" })).toBeNull();
    expect(screen.queryByText("合成我先确认时间")).toBeNull();
  });

  it("只允许incoming可用消息作为目标，范围无效时不读取正文", async () => {
    const { core, user } = await page(); await target(user);
    expect(screen.getByLabelText("目标消息：0192f000-0000-7000-8000-00000000cc01")).toBeDisabled();
    fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "10" } });
    expect(screen.getByRole("button", { name: "在本机预览所选片段" })).toBeDisabled();
    expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
  });

  it("本地T1仅交selection_id且不准备或生成E1", async () => {
    const { core, user } = await page(); await preview(user);
    await user.click(screen.getByRole("button", { name: "用片段写本机模板" }));
    expect(await screen.findByLabelText("你可以直接改")).toBeVisible();
    expect(core.callsTo("draft_conversation_reply")).toHaveLength(1);
    expect(core.callsTo("prepare_conversation_draft")).toHaveLength(0);
    expect(core.callsTo("start_draft")).toHaveLength(0);
  });

  it("预览点击后、IPC工厂微任务前改变范围，不以旧范围开始select", async () => {
    const { core, user } = await page(); await target(user);
    const oldPreview = screen.getByRole("button", { name: "在本机预览所选片段" });
    act(() => {
      oldPreview.click();
      fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "0" } });
    });
    await act(async () => { await Promise.resolve(); });
    expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
  });

  it("会话和时间线分页使用核心cursor并保留返回顺序，不自动读正文", async () => {
    const nextEvent = "0192f000-0000-7000-8000-00000000cc04";
    // Only a conversation longer than 250 messages is still paged by hand; a
    // shorter one is read to the end and previewed (Draft.conversationFlow).
    // The first page of the list is read on entry, without a click.
    const { core, user } = await page({
      listingConversations: (request) => request.after === undefined
        ? aConversationList({ conversations: [{ ...aConversationList().conversations[0]!, message_count: 300 }], next_cursor: "next-conversation" })
        : aConversationList({ conversations: [] }),
      readingConversationTimeline: (request) => request.after_event_id === undefined
        ? aConversationTimeline({ next_after_event_id: CONVERSATION_TARGET_ID })
        : aConversationTimeline({ messages: [{ event_id: nextEvent, occurred_at: "2026-10-24T10:01:00Z", direction: "incoming", body_chars: 8, availability: "available" }] }),
    });
    await user.click(await screen.findByRole("button", { name: "继续读取会话" }));
    await user.click(screen.getByRole("button", { name: /选择会话：合成联系人/ }));
    await user.click(await screen.findByRole("button", { name: "继续读取消息元数据" }));
    expect(core.callsTo("list_conversations").map((call) => call.payload)).toEqual([
      { request: {} }, { request: { after: "next-conversation" } },
    ]);
    expect(core.callsTo("conversation_timeline").map((call) => call.payload)).toEqual([
      { request: { conversation: CONVERSATION_KEY } },
      { request: { conversation: CONVERSATION_KEY, after_event_id: CONVERSATION_TARGET_ID } },
    ]);
    expect(screen.getAllByRole("radio").map((input) => input.getAttribute("aria-label"))).toEqual([
      "目标消息：0192f000-0000-7000-8000-00000000cc01", `目标消息：${CONVERSATION_TARGET_ID}`, `目标消息：${nextEvent}`,
    ]);
    expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
  });

  it("prepare在途改变范围时旧批准不能恢复且实际结束前保持忙碌", async () => {
    const pending = deferred<E1DraftPlan>();
    const { core, user } = await page({ preparingConversation: () => pending.promise });
    await preview(user);
    await user.click(screen.getByRole("button", { name: "用片段准备模型请求" }));
    await waitFor(() => expect(core.callsTo("prepare_conversation_draft")).toHaveLength(1));
    fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "1" } });
    expect(screen.getByRole("button", { name: "在本机预览所选片段" })).toBeDisabled();
    await act(async () => { pending.resolve(anE1Plan()); await pending.promise; });
    expect(screen.queryByRole("button", { name: "确认，开始生成" })).toBeNull();
    expect(screen.queryByRole("button", { name: "本次片段按原文带上" })).toBeNull();
  });

  it("本地片段正文只按纯文本展示，不把标记当页面结构", async () => {
    const original = aConversationSegment();
    const { user } = await page({ selectingConversation: () => ({ ...original,
      messages: [{ ...original.messages[0]!, body: "<script>fail()</script>" }, original.messages[1]!], total_chars: 31,
    }) });
    await preview(user);
    expect(screen.getByText("<script>fail()</script>")).toBeVisible();
    expect(document.querySelector("script")).toBeNull();
  });

  it("已批准原文的范围被修改后，重选片段再次准备默认恢复占位", async () => {
    const { core, user } = await page(); await preview(user);
    await user.click(screen.getByRole("button", { name: "用片段准备模型请求" }));
    await user.click(await screen.findByRole("button", { name: "本次片段按原文带上" }));
    expect(await screen.findByTestId("e1-body-preview")).toHaveTextContent("合成我先确认时间");
    fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "1" } });
    await waitFor(() => expect(screen.getByRole("button", { name: "读取已导入的一对一会话" })).toBeEnabled());
    await preview(user);
    await user.click(screen.getByRole("button", { name: "用片段准备模型请求" }));
    expect(await screen.findByTestId("e1-body-preview")).toHaveTextContent("[本次片段正文默认占位]");
    expect(core.callsTo("prepare_conversation_draft").at(-1)?.payload).toEqual({ request: {
      selection_id: "0192f000-0000-7000-8000-00000000cc03", include_original: false, intent: { kind: "answer_only", note: "" },
    } });
  });

  it("范围同步改变后，尚未卸下的旧批准按钮不能启动生成", async () => {
    const { core, user } = await page(); await preview(user);
    await user.click(screen.getByRole("button", { name: "用片段准备模型请求" }));
    const oldApprove = await screen.findByRole("button", { name: "确认，开始生成" });
    act(() => {
      fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "1" } });
      oldApprove.click();
    });
    await act(async () => { await Promise.resolve(); });
    expect(core.callsTo("start_draft")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: "确认，开始生成" })).toBeNull();
  });

  it("片段prepare的request内显式携带本次意图，原文二次确认保留该意图", async () => {
    const { core, user } = await page();
    await user.selectOptions(screen.getByLabelText("本次模型回复意图"), "defer");
    fireEvent.change(screen.getByLabelText("补充说明（用于模型回复）"), { target: { value: " 合成尚待确认时间 " } });
    await preview(user);
    await user.click(screen.getByRole("button", { name: "用片段准备模型请求" }));
    await user.click(await screen.findByRole("button", { name: "本次片段按原文带上" }));
    expect(core.callsTo("prepare_conversation_draft").map((call) => call.payload)).toEqual([
      { request: { selection_id: "0192f000-0000-7000-8000-00000000cc03", include_original: false, intent: { kind: "defer", note: "合成尚待确认时间" } } },
      { request: { selection_id: "0192f000-0000-7000-8000-00000000cc03", include_original: true, intent: { kind: "defer", note: "合成尚待确认时间" } } },
    ]);
  });

  it.each(["kind", "note"])("片段原文确认后编辑%s撤销旧批准，重选后原文许可恢复false", async (field) => {
    const { core, user } = await page(); await preview(user);
    await user.click(screen.getByRole("button", { name: "用片段准备模型请求" }));
    await user.click(await screen.findByRole("button", { name: "本次片段按原文带上" }));
    const oldApprove = await screen.findByRole("button", { name: "确认，开始生成" });
    act(() => {
      fireEvent.change(screen.getByLabelText(field === "kind" ? "本次模型回复意图" : "补充说明（用于模型回复）"), { target: { value: field === "kind" ? "decline" : "合成另有安排" } });
      oldApprove.click();
    });
    await waitFor(() => expect(screen.getByRole("button", { name: "读取已导入的一对一会话" })).toBeEnabled());
    expect(core.callsTo("start_draft")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: "确认，开始生成" })).toBeNull();
    await preview(user);
    await user.click(screen.getByRole("button", { name: "用片段准备模型请求" }));
    expect(core.callsTo("prepare_conversation_draft").at(-1)?.payload).toEqual({ request: {
      selection_id: "0192f000-0000-7000-8000-00000000cc03", include_original: false,
      intent: { kind: field === "kind" ? "decline" : "answer_only", note: field === "note" ? "合成另有安排" : "" },
    } });
  });

  it("片段prepare在途编辑意图不接纳旧准备，实际调用结束前保持忙碌", async () => {
    const pending = deferred<E1DraftPlan>(); const { core, user } = await page({ preparingConversation: () => pending.promise });
    await preview(user);
    await user.click(screen.getByRole("button", { name: "用片段准备模型请求" }));
    await waitFor(() => expect(core.callsTo("prepare_conversation_draft")).toHaveLength(1));
    fireEvent.change(screen.getByLabelText("补充说明（用于模型回复）"), { target: { value: "合成事实已变" } });
    expect(screen.getByRole("button", { name: "在本机预览所选片段" })).toBeDisabled();
    await act(async () => { pending.resolve(anE1Plan()); await pending.promise; });
    expect(screen.queryByRole("button", { name: "确认，开始生成" })).toBeNull();
  });

  it("片段自定义要点为空时只阻止模型准备，本机模板仍可明确使用", async () => {
    const { core, user } = await page();
    await user.selectOptions(screen.getByLabelText("本次模型回复意图"), "custom");
    await preview(user);
    expect(screen.getByRole("button", { name: "用片段准备模型请求" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "用片段写本机模板" })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "用片段写本机模板" }));
    expect(core.callsTo("prepare_conversation_draft")).toHaveLength(0);
    expect(core.callsTo("draft_conversation_reply")).toHaveLength(1);
  });

  it("核心返回不同namespace的片段时不显示正文或形成可批准准备", async () => {
    const { core, user } = await page({ selectingConversation: () => aConversationSegment({ namespace_id: "0192f000-0000-7000-8000-00000000aa02" }) });
    await target(user);
    await user.click(screen.getByRole("button", { name: "在本机预览所选片段" }));
    expect(await screen.findByTestId("conversation-refusal")).toBeVisible();
    expect(screen.queryByText("合成我先确认时间")).toBeNull();
    expect(screen.queryByRole("button", { name: "用片段准备模型请求" })).toBeNull();
    expect(core.callsTo("prepare_conversation_draft")).toHaveLength(0);
  });
});
