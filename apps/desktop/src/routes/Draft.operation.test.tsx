import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { Draft } from "./Draft";
import { CONVERSATION_TARGET_ID, installFakeCore, type FakeCoreOptions } from "../test/fakeCore";
import { setUserEndpoint, type DraftOperationView, type DraftStartRequest } from "../core";

async function prepared(options: FakeCoreOptions = {}) {
  const core = installFakeCore(options); const user = userEvent.setup(); const view = render(<Draft />);
  await user.selectOptions(screen.getByLabelText("输入方式"), "conversation");
  await user.click(screen.getByRole("button", { name: "读取已导入的一对一会话" }));
  await user.click(await screen.findByRole("button", { name: /选择会话：合成联系人/ }));
  await user.click(await screen.findByLabelText(`目标消息：${CONVERSATION_TARGET_ID}`));
  await user.click(screen.getByRole("button", { name: "在本机预览所选片段" }));
  await user.click(await screen.findByRole("button", { name: "用片段准备模型请求" }));
  await screen.findByRole("button", { name: "确认，开始生成" });
  return { core, user, ...view };
}

it("开始响应丢失后只用同一操作编号回读，不重放批准", async () => {
  const { core, user } = await prepared({ startingDraft: () => { throw new Error("合成响应断连"); } });
  await user.click(screen.getByRole("button", { name: "确认，开始生成" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("结果尚未确认");
  await user.click(screen.getByRole("button", { name: "核对本次执行结果" }));
  expect(await screen.findByLabelText("你可以直接改")).toBeVisible();
  const request = core.callsTo("start_draft")[0]?.payload as { request: { operation_id: string; approval: { preparation_id: string; plan_hash: string } } };
  expect(request.request.approval).toEqual({ preparation_id: "0192f000-0000-7000-8000-00000000ee11", plan_hash: "a".repeat(64) });
  expect(core.callsTo("start_draft")).toHaveLength(1);
  expect(core.callsTo("draft_operation")[0]?.payload).toEqual({ operationId: request.request.operation_id });
  expect(core.callsTo("draft_operation_result")[0]?.payload).toEqual({ operationId: request.request.operation_id });
});

it("取消仍在物理运行时不宣称工作已停，结算后才允许新的准备", async () => {
  let settled = false;
  const { core, user } = await prepared({
    startingDraft: (request) => ({ operation_id: request.operation_id, state: "running", physical_running: true, result_available: false, reason_code: null }),
    cancellingDraftOperation: (id) => ({ operation_id: id, state: "cancelled", physical_running: true, result_available: false, reason_code: "CANCELLED" }),
    readingDraftOperation: (id) => ({ operation_id: id, state: "cancelled", physical_running: !settled, result_available: false, reason_code: "CANCELLED" }),
  });
  await user.click(screen.getByRole("button", { name: "确认，开始生成" }));
  await user.click(await screen.findByRole("button", { name: "取消本次结果" }));
  expect(await screen.findByText(/取消已记录，物理工作仍在结算/)).toBeVisible();
  expect(screen.getByRole("button", { name: "在本机预览所选片段" })).toBeDisabled();
  settled = true;
  await user.click(screen.getByRole("button", { name: "核对本次执行结果" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "读取已导入的一对一会话" })).toBeEnabled());
  expect(core.callsTo("draft_operation_result")).toHaveLength(0);
  expect(screen.queryByLabelText("你可以直接改")).toBeNull();
});

it("开始被核心明确拒绝时释放准入槽，作者可重新选材准备而不自动重放批准", async () => {
  const { core, user } = await prepared({ startingDraft: () => { throw { reason_code: "DRAFT_SOURCE_CHANGED", explanation: "合成准备已失效" }; } });
  await user.click(screen.getByRole("button", { name: "确认，开始生成" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("本次批准被拒绝");
  await user.click(screen.getByRole("button", { name: "读取已导入的一对一会话" }));
  await user.click(await screen.findByRole("button", { name: /选择会话：合成联系人/ }));
  await user.click(await screen.findByLabelText(`目标消息：${CONVERSATION_TARGET_ID}`));
  await user.click(screen.getByRole("button", { name: "在本机预览所选片段" }));
  await user.click(await screen.findByRole("button", { name: "用片段准备模型请求" }));
  expect(await screen.findByRole("button", { name: "确认，开始生成" })).toBeEnabled();
  expect(core.callsTo("start_draft")).toHaveLength(1);
  expect(core.callsTo("draft_operation")).toHaveLength(0);
});

it.each(["input", "route", "source", "unmount"] as const)("已批准执行遇%s变化后迟到完成不回读或显示旧结果", async (change) => {
  let resolve!: (value: DraftOperationView) => void;
  const pending = new Promise<DraftOperationView>((done) => { resolve = done; });
  const { core, user, unmount } = await prepared({ startingDraft: () => pending });
  await user.click(screen.getByRole("button", { name: "确认，开始生成" }));
  await waitFor(() => expect(core.callsTo("start_draft")).toHaveLength(1));
  const started = (core.callsTo("start_draft")[0]!.payload as { request: DraftStartRequest }).request;
  if (change === "input") fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "0" } });
  else if (change === "route") act(() => { window.location.hash = "#/library"; window.dispatchEvent(new HashChangeEvent("hashchange")); });
  else if (change === "source") await act(async () => { await setUserEndpoint("http://127.0.0.1:9"); });
  else unmount();
  await act(async () => {
    resolve({ operation_id: started.operation_id, state: "completed", physical_running: false, result_available: true, reason_code: null });
    await pending;
  });
  expect(core.callsTo("draft_operation_result")).toHaveLength(0);
  expect(screen.queryByLabelText("你可以直接改")).toBeNull();
});
