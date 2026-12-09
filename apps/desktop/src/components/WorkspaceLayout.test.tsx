import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { WorkspaceLayout } from "./WorkspaceLayout";

it("遮罩关闭抽屉且不会触发主操作，Escape 在主区也能关闭并归还焦点", async () => {
  const user = userEvent.setup();
  const approve = vi.fn();
  render(<WorkspaceLayout sources={<p>导入资料</p>} context={<p>明确选择的依据</p>}>
    <textarea aria-label="编辑草稿" /><button type="button" onClick={approve}>确认</button>
  </WorkspaceLayout>);
  const editor = screen.getByRole("textbox");
  const sources = screen.getByRole("button", { name: "来源与会话" });
  const context = screen.getByRole("button", { name: "本次依据" });
  for (const toggle of [sources, context]) {
    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    await user.click(screen.getByRole("button", { name: "关闭工作区抽屉" }));
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(toggle).toHaveFocus();
    expect(approve).not.toHaveBeenCalled();
  }
  await user.click(context);
  editor.focus();
  await user.keyboard("{Escape}");
  expect(context).toHaveAttribute("aria-expanded", "false");
  expect(context).toHaveFocus();
});

it("来源和依据抽屉保留编辑中的草稿，关闭后焦点返回开关", async () => {
  const user = userEvent.setup();
  render(<WorkspaceLayout sources={<p>导入资料</p>} context={<p>明确选择的依据</p>}><textarea aria-label="编辑草稿" defaultValue="待修改" /></WorkspaceLayout>);
  const editor = screen.getByRole("textbox");
  await user.type(editor, "继续写");
  const sources = screen.getByRole("button", { name: "来源与会话" });
  await user.click(sources);
  expect(sources).toHaveAttribute("aria-expanded", "true");
  await user.click(screen.getByRole("button", { name: "关闭来源与会话" }));
  expect(sources).toHaveFocus();
  await user.click(screen.getByRole("button", { name: "本次依据" }));
  expect(screen.getByRole("textbox")).toHaveValue("待修改继续写");
});
