import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { NavRail } from "./NavRail";
import { routeForHash } from "../router";

afterEach(() => { delete document.documentElement.dataset.theme; localStorage.clear(); });

describe("工作区导航", () => {
  it("直出五个常用入口，进入低频页面时展开更多工具并标记当前页", () => {
    const { rerender } = render(<NavRail current={routeForHash("#/draft")} />);
    const more = screen.getByRole("button", { name: "更多工具" });
    expect(more).toHaveAttribute("aria-expanded", "false");
    expect(screen.getAllByRole("link").map((link) => link.textContent)).toEqual([
      "起草", "概览", "资料浏览", "人脉图", "灵魂档案",
    ]);
    expect(screen.getByRole("link", { name: "资料浏览" })).toHaveAttribute("href", "#/library");

    rerender(<NavRail current={routeForHash("#/memory")} />);
    expect(more).toHaveAttribute("aria-expanded", "true");
    const tools = screen.getByRole("list", { name: "更多工具" });
    expect(more).toHaveAttribute("aria-controls", tools.id);
    expect(within(tools).getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual([
      "#/import", "#/files", "#/collect", "#/insights", "#/memory", "#/assistance", "#/research", "#/audit", "#/settings",
    ]);
    expect(within(tools).getByRole("link", { name: "自传记忆" })).toHaveAttribute("aria-current", "page");
    expect(screen.getAllByRole("link")).toHaveLength(14);
  });

  it("主题按钮切换当前窗口的亮暗配色", async () => {
    const user = userEvent.setup();
    render(<NavRail current={routeForHash("#/")} />);
    await user.click(screen.getByRole("button", { name: "切换为浅色主题" }));
    expect(document.documentElement).toHaveAttribute("data-theme", "light");
    await user.click(screen.getByRole("button", { name: "切换为深色主题" }));
    expect(document.documentElement).toHaveAttribute("data-theme", "dark");
  });
  it("重新挂载时恢复上次主题", async () => {
    const user = userEvent.setup();
    const current = routeForHash("#/draft");
    const view = render(<NavRail current={current} />);
    await user.click(screen.getByRole("button", { name: "切换为浅色主题" }));
    view.unmount();
    delete document.documentElement.dataset.theme;
    render(<NavRail current={current} />);
    expect(document.documentElement).toHaveAttribute("data-theme", "light");
    expect(screen.getByRole("button", { name: "切换为深色主题" })).toBeVisible();
  });
  it("紧凑导航默认收起，打开后旧入口可达，选择入口自动收起", async () => {
    const user = userEvent.setup(); render(<NavRail current={routeForHash("#/library")} />);
    const toggle = screen.getByRole("button", { name: "展开工作区导航" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await user.click(toggle);
    expect(screen.getByRole("button", { name: "收起工作区导航" })).toHaveAttribute("aria-expanded", "true");
    const more = screen.getByRole("button", { name: "更多工具" });
    await user.click(more);
    expect(screen.getByRole("link", { name: "设置" })).toBeVisible();
    await user.click(more);
    expect(screen.queryByRole("link", { name: "设置" })).toBeNull();
    await user.click(more);
    await user.click(screen.getByRole("link", { name: "设置" }));
    expect(screen.getByRole("button", { name: "展开工作区导航" })).toHaveAttribute("aria-expanded", "false");
  });
});
