import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { NavRail } from "./NavRail";
import { routeForHash } from "../router";

afterEach(() => { delete document.documentElement.dataset.theme; });

describe("工作区导航", () => {
  it("五个工作区分组保留旧入口并标记当前页", () => {
    render(<NavRail current={routeForHash("#/memory")} />);
    for (const name of ["工作台", "资料库", "记忆与人物", "事项与提醒", "设置与权限"]) {
      expect(screen.getByRole("group", { name })).toBeInTheDocument();
    }
    const people = screen.getByRole("group", { name: "记忆与人物" });
    expect(within(people).getByRole("link", { name: "自传记忆" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "导入" })).toHaveAttribute("href", "#/import");
    expect(screen.getByRole("link", { name: "资料浏览" })).toHaveAttribute("href", "#/library");
  });

  it("主题按钮切换当前窗口的亮暗配色", async () => {
    const user = userEvent.setup();
    render(<NavRail current={routeForHash("#/")} />);
    await user.click(screen.getByRole("button", { name: "切换为浅色主题" }));
    expect(document.documentElement).toHaveAttribute("data-theme", "light");
    await user.click(screen.getByRole("button", { name: "切换为深色主题" }));
    expect(document.documentElement).toHaveAttribute("data-theme", "dark");
  });
  it("紧凑导航默认收起，打开后旧入口可达，选择入口自动收起", async () => {
    const user = userEvent.setup(); render(<NavRail current={routeForHash("#/library")} />);
    const toggle = screen.getByRole("button", { name: "展开工作区导航" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await user.click(toggle);
    expect(screen.getByRole("button", { name: "收起工作区导航" })).toHaveAttribute("aria-expanded", "true");
    await user.click(screen.getByRole("link", { name: "设置" }));
    expect(screen.getByRole("button", { name: "展开工作区导航" })).toHaveAttribute("aria-expanded", "false");
  });
});
