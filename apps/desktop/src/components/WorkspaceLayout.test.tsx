import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { WorkspaceLayout } from "./WorkspaceLayout";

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
