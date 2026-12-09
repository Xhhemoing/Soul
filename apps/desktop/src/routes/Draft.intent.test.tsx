import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { Draft } from "./Draft";
import type { Draft as DraftValue, E1DraftPlan } from "../core";
import { anE1Plan, aTemplateDraft, installFakeCore } from "../test/fakeCore";

const TEXT = "合成明天几点见面";
function deferred<T>() { let resolve!: (value: T) => void; const promise = new Promise<T>((done) => { resolve = done; }); return { promise, resolve }; }
function paste() {
  fireEvent.change(screen.getByLabelText("原文"), { target: { value: TEXT } });
  fireEvent.click(screen.getByText("更多模型回复选项"));
}

describe("本次模型回复意图", () => {
  it("默认只回答问题；自定义意图缺说明时阻止模型准备，T1仍可使用", async () => {
    const core = installFakeCore(); const user = userEvent.setup(); render(<Draft />);
    fireEvent.change(await screen.findByLabelText("原文"), { target: { value: "合成明天几点见面" } });
    await user.click(screen.getByText("更多模型回复选项"));
    expect(screen.getByLabelText("本次模型回复意图")).toHaveValue("answer_only");
    await user.selectOptions(screen.getByLabelText("本次模型回复意图"), "custom");
    fireEvent.change(screen.getByLabelText("补充说明（用于模型回复）"), { target: { value: "  \n  " } });
    expect(screen.getByRole("button", { name: "用你自己的模型端点写" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "写一版草稿" })).toBeEnabled();
    expect(core.callsTo("prepare_draft")).toHaveLength(0);
  });

  it("默认AnswerOnly显式进入普通prepare，展示核心返回的实际预览", async () => {
    const core = installFakeCore({ preparing: () => anE1Plan({ body_preview: "核心返回的合成意图材料" }) });
    const user = userEvent.setup(); render(<Draft />); paste();
    await user.click(screen.getByRole("button", { name: "用你自己的模型端点写" }));
    expect(await screen.findByTestId("e1-body-preview")).toHaveTextContent("核心返回的合成意图材料");
    expect(core.callsTo("prepare_draft")[0]?.payload).toEqual({ pasted: TEXT, includeOriginal: false, intent: { kind: "answer_only", note: "" } });
  });

  it.each(["accept", "decline", "defer", "answer_only", "custom"])("%s意图和trim后的补充说明进入请求", async (kind) => {
    const core = installFakeCore(); const user = userEvent.setup(); render(<Draft />); paste();
    await user.selectOptions(screen.getByLabelText("本次模型回复意图"), kind);
    fireEvent.change(screen.getByLabelText("补充说明（用于模型回复）"), { target: { value: "  合成补充事实  " } });
    await user.click(screen.getByRole("button", { name: "用你自己的模型端点写" }));
    expect(core.callsTo("prepare_draft")[0]?.payload).toEqual({ pasted: TEXT, includeOriginal: false, intent: { kind, note: "合成补充事实" } });
  });

  it("按Unicode scalar允许60个非BMP字符，61个明确拒绝且不截断输入", async () => {
    const core = installFakeCore(); const user = userEvent.setup(); render(<Draft />); paste();
    const note = screen.getByLabelText("补充说明（用于模型回复）");
    fireEvent.change(note, { target: { value: ` \n${"😀".repeat(60)} \n` } });
    expect(screen.getByRole("button", { name: "用你自己的模型端点写" })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "用你自己的模型端点写" }));
    expect(core.callsTo("prepare_draft")[0]?.payload).toEqual({ pasted: TEXT, includeOriginal: false, intent: { kind: "answer_only", note: "😀".repeat(60) } });
    fireEvent.change(note, { target: { value: "😀".repeat(61) } });
    expect(note).toHaveValue("😀".repeat(61));
    expect(screen.getByRole("button", { name: "用你自己的模型端点写" })).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent("60");
    expect(core.callsTo("prepare_draft")).toHaveLength(1);
  });

  it.each(["kind", "note"])("修改%s同步失效旧批准并保留原文", async (field) => {
    const core = installFakeCore(); const user = userEvent.setup(); render(<Draft />); paste();
    await user.click(screen.getByRole("button", { name: "用你自己的模型端点写" }));
    const oldApprove = await screen.findByRole("button", { name: "确认，开始生成" });
    act(() => {
      fireEvent.change(screen.getByLabelText(field === "kind" ? "本次模型回复意图" : "补充说明（用于模型回复）"), { target: { value: field === "kind" ? "decline" : "合成新事实" } });
      oldApprove.click();
    });
    await act(async () => { await Promise.resolve(); });
    expect(core.callsTo("generate_draft")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: "确认，开始生成" })).toBeNull();
    expect(screen.getByLabelText("原文")).toHaveValue(TEXT);
  });

  it.each(["prepare", "generate"])("%s在途改意图拒收迟到结果，实际结束前保持忙碌", async (stage) => {
    const prepared = deferred<E1DraftPlan>(); const generated = deferred<DraftValue>();
    const core = installFakeCore({ preparing: () => stage === "prepare" ? prepared.promise : anE1Plan(), generating: () => generated.promise });
    const user = userEvent.setup(); render(<Draft />); paste();
    await user.click(screen.getByRole("button", { name: "用你自己的模型端点写" }));
    if (stage === "generate") await user.click(await screen.findByRole("button", { name: "确认，开始生成" }));
    await waitFor(() => expect(core.callsTo(stage === "prepare" ? "prepare_draft" : "generate_draft")).toHaveLength(1));
    fireEvent.change(screen.getByLabelText("补充说明（用于模型回复）"), { target: { value: "合成已改变的事实" } });
    expect(screen.getByRole("button", { name: "写一版草稿" })).toBeDisabled();
    await act(async () => {
      if (stage === "prepare") { prepared.resolve(anE1Plan()); await prepared.promise; }
      else { generated.resolve(aTemplateDraft({ text: "迟到草稿不应显示" })); await generated.promise; }
    });
    expect(screen.queryByRole("button", { name: "确认，开始生成" })).toBeNull();
    expect(screen.queryByLabelText("你可以直接改")).toBeNull();
  });

  it("意图变化保留已显示的草稿和原文供重新准备", async () => {
    const core = installFakeCore(); const user = userEvent.setup(); render(<Draft />); paste();
    await user.click(screen.getByRole("button", { name: "用你自己的模型端点写" }));
    await user.click(await screen.findByRole("button", { name: "确认，开始生成" }));
    const result = await screen.findByLabelText("你可以直接改");
    fireEvent.change(result, { target: { value: "保留用户编辑的合成草稿" } });
    fireEvent.change(screen.getByLabelText("本次模型回复意图"), { target: { value: "defer" } });
    expect(result).toBeVisible();
    expect(result).toHaveValue("保留用户编辑的合成草稿");
    expect(screen.getByLabelText("原文")).toHaveValue(TEXT);
    expect(core.callsTo("generate_draft")).toHaveLength(1);
  });

  it("原文确认点击后、IPC微任务前改意图，不派发旧豁免", async () => {
    const core = installFakeCore(); const user = userEvent.setup(); render(<Draft />); paste();
    await user.click(screen.getByRole("button", { name: "用你自己的模型端点写" }));
    const original = await screen.findByRole("button", { name: "这一条按原文带上" });
    act(() => {
      original.click();
      fireEvent.change(screen.getByLabelText("补充说明（用于模型回复）"), { target: { value: "合成新事实" } });
    });
    await act(async () => { await Promise.resolve(); });
    expect(core.callsTo("prepare_draft")).toHaveLength(1);
    expect(core.callsTo("generate_draft")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: "确认，开始生成" })).toBeNull();
  });
});
