import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { App } from "../App";
import { aConversationSegment, aLibraryItem, anE1Plan, CONVERSATION_KEY, CONVERSATION_TARGET_ID, installFakeCore, type FakeCoreOptions } from "../test/fakeCore";
import { setUserEndpoint, type LibraryItemDetail } from "../core";
import { draftOperationFlow } from "./draftOperationFlow";

const FIRST = "0192f000-0000-7000-8000-00000000cc01";
function deferred<T>() { let resolve!: (value: T) => void; const promise = new Promise<T>((done) => { resolve = done; }); return { promise, resolve }; }
async function resumed(options: FakeCoreOptions = {}) {
  window.location.hash = "#/draft";
  await new Promise<void>((resolve) => window.setTimeout(resolve, 0));
  const core = installFakeCore({ libraryItem: (request) => ({ item: aLibraryItem({ ...request }), body: `当前合成来源 ${request.event_id}`, notice: "当前本机原文" }), ...options });
  const user = userEvent.setup(); const view = render(<App />);
  await user.selectOptions(await screen.findByLabelText("输入方式"), "conversation");
  await user.click(screen.getByRole("button", { name: "读取已导入的一对一会话" }));
  await user.click(await screen.findByRole("button", { name: /选择会话：合成联系人/ }));
  await user.click(await screen.findByLabelText(`目标消息：${CONVERSATION_TARGET_ID}`));
  await user.click(screen.getByRole("button", { name: "在本机预览所选片段" }));
  await user.click(await screen.findByRole("button", { name: "用片段准备模型请求" }));
  await user.click(await screen.findByRole("button", { name: "确认，开始生成" }));
  const operationId = draftOperationFlow.snapshot().operationId!;
  await user.click(screen.getByRole("link", { name: "概览" }));
  await user.click(await screen.findByRole("link", { name: "继续这次回复任务" }));
  await screen.findByRole("heading", { name: "继续回复任务" });
  return { core, user, operationId, ...view };
}

it("续办只持白名单有序引用，进入与核状态不读原文，明确点击才读指定一条", async () => {
  const segment = aConversationSegment(); const fixture = { ...segment, messages: segment.messages.map((message) => ({ ...message })) };
  const { core, user } = await resumed({ selectingConversation: () => fixture });
  const references = draftOperationFlow.snapshot().references;
  expect(references).toEqual({ namespace_id: CONVERSATION_KEY.namespace_id, target_event_id: CONVERSATION_TARGET_ID, event_ids: [FIRST, CONVERSATION_TARGET_ID], message_count: 2 });
  fixture.messages[0]!.event_id = "0192f000-0000-7000-8000-000000000099";
  expect(references?.event_ids).toEqual([FIRST, CONVERSATION_TARGET_ID]);
  expect(await screen.findByText(/当次选择了 2 条消息/)).toBeVisible();
  expect(core.callsTo("library_item")).toHaveLength(0);
  await user.click(screen.getByRole("button", { name: "核对本次选材第 1 条当前原文" }));
  expect(await screen.findByText(`当前合成来源 ${FIRST}`)).toBeVisible();
  expect(core.callsTo("library_item")[0]?.payload).toEqual({ request: { namespace_id: CONVERSATION_KEY.namespace_id, event_id: FIRST } });
  expect(core.callsTo("select_conversation_segment")).toHaveLength(1);
  expect(core.callsTo("prepare_conversation_draft")).toHaveLength(1);
  expect(core.callsTo("start_draft")).toHaveLength(1);
});

it("原结果过期仍可明确回看当前有效原资料，读取不改写operation来源或恢复批准", async () => {
  const { core, user } = await resumed({ readingDraftResult: () => { throw { reason_code: "DRAFT_OPERATION_UNAVAILABLE", explanation: "合成结果已过期" }; } });
  expect(await screen.findByRole("alert")).toHaveTextContent("合成结果已过期");
  const originalSource = draftOperationFlow.snapshot().source;
  await user.click(screen.getByRole("button", { name: "核对本次选材第 2 条当前原文" }));
  expect(await screen.findByText(`当前合成来源 ${CONVERSATION_TARGET_ID}`)).toBeVisible();
  expect(draftOperationFlow.snapshot().source).toBe(originalSource);
  expect(core.callsTo("prepare_conversation_draft")).toHaveLength(1);
  expect(core.callsTo("start_draft")).toHaveLength(1);
});

it.each(["source", "route", "operation", "unmount"] as const)("来源回看遇%s变化拒绝迟到正文", async (change) => {
  const pending = deferred<LibraryItemDetail>();
  const { core, user, unmount, operationId } = await resumed({ libraryItem: () => pending.promise });
  await user.click(screen.getByRole("button", { name: "核对本次选材第 1 条当前原文" }));
  await waitFor(() => expect(core.callsTo("library_item")).toHaveLength(1));
  if (change === "source") await act(async () => { await setUserEndpoint("http://127.0.0.1:9410"); });
  else if (change === "route") await user.click(screen.getByRole("link", { name: "返回概览" }));
  else if (change === "operation") await act(async () => { draftOperationFlow.start({ preparation_id: anE1Plan().preparation_id, plan_hash: anE1Plan().plan_hash }); await Promise.resolve(); });
  else unmount();
  await act(async () => { pending.resolve({ item: aLibraryItem({ event_id: FIRST }), body: "不应恢复的迟到来源正文", notice: "合成" }); await pending.promise; });
  expect(screen.queryByText("不应恢复的迟到来源正文")).toBeNull();
  if (change === "operation") {
    const currentId = draftOperationFlow.snapshot().operationId;
    expect(currentId).not.toBe(operationId);
    act(() => { window.location.hash = `#/draft?resume=${currentId}`; window.dispatchEvent(new HashChangeEvent("hashchange")); });
    expect(await screen.findByText(/本次选材范围未知/)).toBeVisible();
  }
});

it("任意URL操作编号没有当次选材引用，也不能读正文", async () => {
  const { core } = await resumed();
  act(() => { window.location.hash = "#/draft?resume=10000000-0000-4000-8000-000000000001"; window.dispatchEvent(new HashChangeEvent("hashchange")); });
  expect(await screen.findByText(/本次选材范围未知/)).toBeVisible();
  expect(screen.queryByRole("button", { name: /核对本次选材第/ })).toBeNull();
  expect(core.callsTo("library_item")).toHaveLength(0);
});

it.each(["namespace", "event"] as const)("返回%s不匹配时拒绝正文，无正文状态不恢复错配内容", async (field) => {
  let mismatch = true;
  const { user } = await resumed({ libraryItem: (request) => ({ item: aLibraryItem({ ...request, ...(mismatch ? field === "namespace" ? { namespace_id: "0192f000-0000-7000-8000-000000000099" } : { event_id: CONVERSATION_TARGET_ID } : { availability: "no_body" as const }) }), body: mismatch ? "错配正文" : null, notice: "合成当前来源" }) });
  await user.click(screen.getByRole("button", { name: "核对本次选材第 1 条当前原文" }));
  expect(await screen.findByText(/来源返回与本次引用不一致/)).toBeVisible();
  expect(screen.queryByText("错配正文")).toBeNull();
  mismatch = false;
  await user.click(screen.getByRole("button", { name: "核对本次选材第 2 条当前原文" }));
  expect(await screen.findByText(/这条当前没有正文/)).toBeVisible();
  expect(screen.queryByText("错配正文")).toBeNull();
});

it.each(["no_body", "unavailable", "too_large"] as const)("当前%s明确显示不可读原因且移除上一条正文", async (availability) => {
  const { user } = await resumed({ libraryItem: (request) => ({ item: aLibraryItem({ ...request, availability: request.event_id === FIRST ? "available" : availability }),
    body: request.event_id === FIRST ? "上一条已显示的当前原文" : null, notice: "合成来源状态" }) });
  await user.click(screen.getByRole("button", { name: "核对本次选材第 1 条当前原文" }));
  expect(await screen.findByText("上一条已显示的当前原文")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "核对本次选材第 2 条当前原文" }));
  const expected = { no_body: "这条当前没有正文。", unavailable: "这条当前来源不可用。", too_large: "这条当前正文超出本机查看上限。" };
  expect(await screen.findByText(expected[availability])).toBeVisible();
  expect(screen.queryByText("上一条已显示的当前原文")).toBeNull();
});
