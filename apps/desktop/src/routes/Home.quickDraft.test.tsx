import { StrictMode } from "react";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";

import { App } from "../App";
import { Draft } from "./Draft";
import { openDraftFromPaste, readDraftPaste } from "./draftPaste";
import { aTemplateDraft, installFakeCore } from "../test/fakeCore";

const MESSAGE = "  合成消息：周五有空吗？\n还可以改时间。  ";

it("已挂载的会话起草立即消费同地址的新粘贴，之后可重复粘贴", async () => {
  window.location.hash = "#/draft";
  installFakeCore();
  const user = userEvent.setup();
  render(<Draft />);
  await user.selectOptions(screen.getByLabelText("输入方式"), "conversation");
  act(() => openDraftFromPaste(MESSAGE));
  expect(await screen.findByLabelText("原文")).toHaveValue(MESSAGE);
  expect(readDraftPaste()).toBeNull();
  act(() => openDraftFromPaste("第二次合成粘贴"));
  expect(screen.getByLabelText("原文")).toHaveValue("第二次合成粘贴");
  expect(readDraftPaste()).toBeNull();
});

it("离开起草前未消费的粘贴不会在返回后复现", () => {
  openDraftFromPaste(MESSAGE);
  expect(readDraftPaste()?.text).toBe(MESSAGE);
  window.location.hash = "#/home";
  window.dispatchEvent(new HashChangeEvent("hashchange"));
  window.location.hash = "#/draft";
  expect(readDraftPaste()).toBeNull();
});

it("Esc 撤回准备、归还原文焦点，并且不批准生成", async () => {
  window.location.hash = "#/draft";
  const core = installFakeCore();
  const user = userEvent.setup();
  render(<Draft />);
  const original = screen.getByLabelText("原文");
  await user.paste(MESSAGE);
  await user.keyboard("{Control>}{Shift>}{Enter}{/Shift}{/Control}");
  expect(await screen.findByRole("button", { name: "确认，开始生成" })).toHaveFocus();
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("button", { name: "确认，开始生成" })).toBeNull();
  expect(original).toHaveFocus();
  expect(original).toHaveValue(MESSAGE);
  expect(core.callsTo("discard_draft")).toHaveLength(1);
  expect(core.callsTo("generate_draft")).toHaveLength(0);
});

async function openOverview() {
  window.location.hash = "#/";
  const user = userEvent.setup();
  const core = installFakeCore({
    generating: () => aTemplateDraft({ text: "合成草稿：周五不方便，谢谢邀请。", source: "user_endpoint" }),
  });
  render(<StrictMode><App /></StrictMode>);
  const paste = await screen.findByRole("textbox", { name: "贴一句话，立刻起草" });
  return { core, paste, user };
}

it("概览带入完整原文并聚焦，选意图后沿用批准与复制流程", async () => {
  const { core, paste, user } = await openOverview();
  await user.click(paste);
  await user.paste(MESSAGE);
  await user.keyboard("{Meta>}{Enter}{/Meta}");

  const original = await screen.findByRole("textbox", { name: "原文" });
  expect(window.location.hash).toBe("#/draft");
  expect(original).toHaveValue(MESSAGE);
  expect(original).toHaveFocus();
  expect(core.callsTo("prepare_draft")).toHaveLength(0);

  await user.click(screen.getByRole("button", { name: "温和婉拒" }));
  original.focus();
  await user.keyboard("{Meta>}{Shift>}{Enter}{/Shift}{/Meta}");
  expect(core.callsTo("prepare_draft")[0]?.payload).toEqual({
    pasted: MESSAGE,
    includeOriginal: false,
    intent: { kind: "decline", note: "" },
  });
  expect(core.callsTo("generate_draft")).toHaveLength(0);
  expect(await screen.findByRole("button", { name: "确认，开始生成" })).toHaveFocus();
  await user.keyboard("{Control>}{Enter}{/Control}");
  await user.click(await screen.findByRole("button", { name: "复制" }));
  expect(await navigator.clipboard.readText()).toBe("合成草稿：周五不方便，谢谢邀请。");
});

it("空白不能提交，离开后从普通入口打开不会再次带入原文", async () => {
  const { paste, user } = await openOverview();
  await user.type(paste, "   ");
  expect(screen.getByRole("button", { name: "去起草" })).toBeDisabled();
  await user.paste(MESSAGE);
  await user.click(screen.getByRole("button", { name: "去起草" }));
  expect(await screen.findByRole("textbox", { name: "原文" })).toHaveValue(`   ${MESSAGE}`);

  await user.click(screen.getByRole("link", { name: "概览" }));
  await screen.findByRole("textbox", { name: "贴一句话，立刻起草" });
  await user.click(screen.getByRole("link", { name: "起草回复" }));
  const original = await screen.findByRole("textbox", { name: "原文" });
  expect(original).toHaveValue("");
  expect(original).toHaveFocus();
});
