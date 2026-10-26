import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { App } from "../App";
import { CONVERSATION_TARGET_ID, DRAFT_MEMORY_ID, installFakeCore, type FakeCoreOptions } from "../test/fakeCore";
import { setUserEndpoint, type DraftOperationView, type DraftStartRequest } from "../core";
import { draftMemoryCandidates } from "./draftMaterialSelection";

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}
async function prepared(options: FakeCoreOptions = {}) {
  window.location.hash = "#/draft";
  await new Promise<void>((resolve) => window.setTimeout(resolve, 0));
  const core = installFakeCore(options); const user = userEvent.setup(); render(<App />);
  await user.selectOptions(await screen.findByLabelText("输入方式"), "conversation");
  await user.click(screen.getByRole("button", { name: "读取已导入的一对一会话" }));
  await user.click(await screen.findByRole("button", { name: /选择会话：合成联系人/ }));
  await user.click(await screen.findByLabelText(`目标消息：${CONVERSATION_TARGET_ID}`));
  await user.click(screen.getByRole("button", { name: "在本机预览所选片段" }));
  await user.click(await screen.findByRole("button", { name: "用片段准备模型请求" }));
  await screen.findByRole("button", { name: "确认，开始生成" });
  return { core, user };
}

it("批准后离页查资料，概览只核对元数据，明确继续才重读同一任务原始结果", async () => {
  const { core, user } = await prepared({ startingDraft: (request) => ({ operation_id: request.operation_id, state: "running", physical_running: true, result_available: false, reason_code: null }) });
  const previousDiscards = core.callsTo("discard_draft").length;
  await user.click(screen.getByRole("button", { name: "确认，开始生成" }));
  const request = (core.callsTo("start_draft")[0]!.payload as { request: DraftStartRequest }).request;
  await user.click(screen.getByRole("link", { name: "资料浏览" }));
  await screen.findByRole("heading", { name: "本地资料" });
  await user.click(screen.getByRole("link", { name: "概览" }));
  expect(await screen.findByRole("heading", { name: "当前回复任务" })).toBeVisible();
  await waitFor(() => expect(core.callsTo("draft_operation").length).toBeGreaterThan(0), { timeout: 2000 });
  expect(core.callsTo("discard_draft")).toHaveLength(previousDiscards);
  expect(core.callsTo("draft_operation_result")).toHaveLength(0);
  const resume = screen.getByRole("link", { name: "继续这次回复任务" });
  expect(resume).toHaveAttribute("href", `#/draft?resume=${request.operation_id}`);
  await user.click(resume);
  expect(await screen.findByLabelText("你可以直接改")).toBeVisible();
  expect(screen.getByText(/重新读取核心原始结果/)).toBeVisible();
  expect(core.callsTo("start_draft")).toHaveLength(1);
  expect(core.callsTo("prepare_conversation_draft")).toHaveLength(1);
  expect(core.callsTo("draft_operation_result")[0]?.payload).toEqual({ operationId: request.operation_id });
});

it("start响应挂起仍可离页核对同ID，旧start迟到running不能覆盖已完成回执", async () => {
  const start = deferred<DraftOperationView>();
  const { core, user } = await prepared({ startingDraft: () => start.promise });
  const previousDiscards = core.callsTo("discard_draft").length;
  await user.click(screen.getByRole("button", { name: "确认，开始生成" }));
  const request = (core.callsTo("start_draft")[0]!.payload as { request: DraftStartRequest }).request;
  await user.click(screen.getByRole("link", { name: "概览" }));
  await user.click(await screen.findByRole("link", { name: "继续这次回复任务" }));
  expect(await screen.findByLabelText("你可以直接改")).toBeVisible();
  expect(core.callsTo("discard_draft")).toHaveLength(previousDiscards);
  await act(async () => { start.resolve({ operation_id: request.operation_id, state: "running", physical_running: true, result_available: false, reason_code: null }); await start.promise; });
  expect(screen.getByRole("status", { name: "任务状态" })).toHaveTextContent("执行已完成");
  expect(core.callsTo("start_draft")).toHaveLength(1);
});

it("明确继续时任务还在运行，状态结算后在同一续办页读取原结果", async () => {
  let completed = false;
  const { core, user } = await prepared({
    startingDraft: (request) => ({ operation_id: request.operation_id, state: "running", physical_running: true, result_available: false, reason_code: null }),
    readingDraftOperation: (id) => ({ operation_id: id, state: completed ? "completed" : "running", physical_running: !completed, result_available: completed, reason_code: null }),
  });
  await user.click(screen.getByRole("button", { name: "确认，开始生成" }));
  await user.click(screen.getByRole("link", { name: "概览" }));
  await user.click(await screen.findByRole("link", { name: "继续这次回复任务" }));
  await screen.findByRole("heading", { name: "继续回复任务" });
  await waitFor(() => expect(core.callsTo("draft_operation").length).toBeGreaterThan(0));
  expect(core.callsTo("draft_operation_result")).toHaveLength(0);
  completed = true;
  expect(await screen.findByLabelText("你可以直接改", {}, { timeout: 2500 })).toBeVisible();
  expect(core.callsTo("start_draft")).toHaveLength(1);
});

it("继续时原结果过期只显示核心拒绝，不重新准备或批准", async () => {
  const { core, user } = await prepared({ readingDraftResult: () => { throw { reason_code: "DRAFT_OPERATION_UNAVAILABLE", explanation: "合成原准备已过期" }; } });
  await user.click(screen.getByRole("button", { name: "确认，开始生成" }));
  await user.click(screen.getByRole("link", { name: "概览" }));
  await user.click(await screen.findByRole("link", { name: "继续这次回复任务" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("合成原准备已过期");
  expect(screen.queryByLabelText("你可以直接改")).toBeNull();
  expect(core.callsTo("start_draft")).toHaveLength(1);
  expect(core.callsTo("prepare_conversation_draft")).toHaveLength(1);
});

it("旧已完成任务不能保护下一轮未批准准备，离页仍实际丢弃", async () => {
  const { core, user } = await prepared();
  await user.click(screen.getByRole("button", { name: "确认，开始生成" }));
  await screen.findByLabelText("你可以直接改");
  await user.click(screen.getByRole("link", { name: "概览" }));
  await user.click(await screen.findByRole("link", { name: "起草" }));
  await user.selectOptions(await screen.findByLabelText("输入方式"), "conversation");
  await user.click(screen.getByRole("button", { name: "读取已导入的一对一会话" }));
  await user.click(await screen.findByRole("button", { name: /选择会话：合成联系人/ }));
  await user.click(await screen.findByLabelText(`目标消息：${CONVERSATION_TARGET_ID}`));
  await user.click(screen.getByRole("button", { name: "在本机预览所选片段" }));
  await user.click(await screen.findByRole("button", { name: "用片段准备模型请求" }));
  await screen.findByRole("button", { name: "确认，开始生成" });
  const previousDiscards = core.callsTo("discard_draft").length;
  await user.click(screen.getByRole("link", { name: "概览" }));
  await waitFor(() => expect(core.callsTo("discard_draft")).toHaveLength(previousDiscards + 1));
  expect(core.callsTo("start_draft")).toHaveLength(1);
  expect(screen.queryByRole("link", { name: "继续这次回复任务" })).toBeNull();
});

it("续办读取迟到遇来源变化不显示正文，也不把旧任务绑定新来源", async () => {
  const result = deferred<import("../core").Draft>();
  const { core, user } = await prepared({ readingDraftResult: () => result.promise });
  await user.click(screen.getByRole("button", { name: "确认，开始生成" }));
  await user.click(screen.getByRole("link", { name: "概览" }));
  await user.click(await screen.findByRole("link", { name: "继续这次回复任务" }));
  await waitFor(() => expect(core.callsTo("draft_operation_result").length).toBeGreaterThan(0));
  await act(async () => { await setUserEndpoint("http://127.0.0.1:9410"); });
  await act(async () => { result.resolve({ text: "不得恢复的合成旧草稿", source: "user_endpoint", delivery: false, third_party_turns: 0, placeheld_turns: 0, carries_exempted_original: false, degraded: null, injection_signals: [], not_sent_notice: "合成未发送", source_notice: "合成结果" }); await result.promise; });
  expect(screen.queryByDisplayValue("不得恢复的合成旧草稿")).toBeNull();
  expect(screen.getByRole("alert")).toHaveTextContent("原材料与用途已经变化");
  expect(core.callsTo("start_draft")).toHaveLength(1);
});

it("任意URL操作编号不能获得本窗口续办读取", async () => {
  window.location.hash = "#/draft?resume=10000000-0000-4000-8000-000000000001";
  await new Promise<void>((resolve) => window.setTimeout(resolve, 0));
  const core = installFakeCore(); render(<App />);
  expect(await screen.findByRole("alert")).toHaveTextContent("不能按网址恢复任意旧任务");
  expect(core.callsTo("draft_operation")).toHaveLength(0);
  expect(core.callsTo("draft_operation_result")).toHaveLength(0);
  expect(core.callsTo("start_draft")).toHaveLength(0);
});

it("取消回执未知也立即撤销续办资格，物理槽只由后续同ID结算释放", async () => {
  let settled = false;
  const { core, user } = await prepared({
    startingDraft: (request) => ({ operation_id: request.operation_id, state: "running", physical_running: true, result_available: false, reason_code: null }),
    readingDraftOperation: (id) => ({ operation_id: id, state: settled ? "completed" : "running", physical_running: !settled, result_available: settled, reason_code: null }),
    cancellingDraftOperation: () => { throw new Error("合成取消回执断连"); },
  });
  await user.click(screen.getByRole("button", { name: "确认，开始生成" }));
  await user.click(screen.getByRole("link", { name: "概览" }));
  await user.click(await screen.findByRole("link", { name: "继续这次回复任务" }));
  await user.click(await screen.findByRole("button", { name: "取消这次结果" }));
  await user.click(screen.getByRole("link", { name: "返回概览" }));
  expect(screen.queryByRole("link", { name: "继续这次回复任务" })).toBeNull();
  settled = true;
  await user.click(await screen.findByRole("button", { name: "核对任务状态" }));
  expect(core.callsTo("draft_operation_result")).toHaveLength(0);
  expect(core.callsTo("start_draft")).toHaveLength(1);
});

it("worker实际失败终态明确显示固定原因，不继续取回结果或说成仍在核对", async () => {
  const { core, user } = await prepared({
    startingDraft: (request) => ({ operation_id: request.operation_id, state: "running", physical_running: true, result_available: false, reason_code: null }),
    readingDraftOperation: (id) => ({ operation_id: id, state: "failed", physical_running: false, result_available: false, reason_code: "DRAFT_FAILED" }),
  });
  await user.click(screen.getByRole("button", { name: "确认，开始生成" }));
  const id = (core.callsTo("start_draft")[0]!.payload as { request: DraftStartRequest }).request.operation_id;
  await user.click(screen.getByRole("link", { name: "概览" }));
  await user.click(await screen.findByRole("button", { name: "核对任务状态" }));
  expect(await screen.findByText(/执行失败.*DRAFT_FAILED/)).toBeVisible();
  expect(screen.queryByRole("link", { name: "继续这次回复任务" })).toBeNull();
  act(() => { window.location.hash = `#/draft?resume=${id}`; window.dispatchEvent(new HashChangeEvent("hashchange")); });
  expect(await screen.findByRole("alert")).toHaveTextContent("执行失败");
  expect(screen.getByRole("alert")).toHaveTextContent("DRAFT_FAILED");
  expect(screen.queryByText("正在核对同一任务的执行状态。")).toBeNull();
  expect(core.callsTo("draft_operation_result")).toHaveLength(0);
  expect(core.callsTo("start_draft")).toHaveLength(1);
});

it("批准离页后选择新材料立即撤销旧续办，不等待排队discard改变source", async () => {
  let completed = false;
  const { core, user } = await prepared({
    startingDraft: (request) => ({ operation_id: request.operation_id, state: "running", physical_running: true, result_available: false, reason_code: null }),
    readingDraftOperation: (id) => ({ operation_id: id, state: completed ? "completed" : "running", physical_running: !completed, result_available: completed, reason_code: null }),
  });
  await user.click(screen.getByRole("button", { name: "确认，开始生成" }));
  await user.click(screen.getByRole("link", { name: "概览" }));
  await screen.findByRole("link", { name: "继续这次回复任务" });
  const previousDiscards = core.callsTo("discard_draft").length;
  // This is the real window-local material API used by Memory's explicit selection button.
  act(() => { draftMemoryCandidates.add(DRAFT_MEMORY_ID); });
  expect(core.callsTo("discard_draft")).toHaveLength(previousDiscards);
  expect(screen.queryByRole("link", { name: "继续这次回复任务" })).toBeNull();
  completed = true;
  await user.click(screen.getByRole("button", { name: "核对任务状态" }));
  await waitFor(() => expect(core.callsTo("discard_draft").length).toBeGreaterThan(previousDiscards));
  expect(core.callsTo("draft_operation_result")).toHaveLength(0);
  act(() => { for (const id of draftMemoryCandidates.snapshot()) draftMemoryCandidates.remove(id); });
});
