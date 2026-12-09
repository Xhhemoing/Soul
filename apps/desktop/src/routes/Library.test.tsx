import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { App } from "../App";
import { aLibraryItem, CONVERSATION_KEY, CONVERSATION_TARGET_ID, installFakeCore, type FakeCoreOptions } from "../test/fakeCore";
import { setUserEndpoint, type LibraryItemDetail } from "../core";

async function page(options: FakeCoreOptions = {}) {
  window.location.hash = "#/library";
  await new Promise<void>((resolve) => window.setTimeout(resolve, 0));
  const core = installFakeCore({ libraryItems: () => ({ items: [aLibraryItem()], next_after_event_id: null, notice: "合成列表" }), ...options });
  const user = userEvent.setup(); render(<App />);
  await screen.findByRole("heading", { name: "本地资料" });
  return { core, user };
}

describe("资料库", () => {
  it.each(["全部来源", "查找本地资料"])("初次加载失败后用%s同时恢复消息和来源面板", async (name) => {
    let attempts = 0;
    const { core, user } = await page({
      librarySources: () => {
        if (++attempts === 1) throw new Error("首次读取来源失败");
        return { sources: [{ namespace_id: CONVERSATION_KEY.namespace_id, source: "soul-import-v1", state: "active",
          coverage: "full_from_creation", message_count: 1, available_body_count: 1, no_body_count: 0,
          unavailable_count: 0, external_missing_count: null }], notice: "合成来源已恢复" };
      },
      searchLibrary: () => ({ hits: [{ item: aLibraryItem(), relevance: 1.2, matched_terms: 2 }], notice: "合成关键词命中" }),
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("首次读取来源失败");
    if (name === "查找本地资料") await user.type(screen.getByRole("textbox", { name: "关键词查找" }), "合成关键词");
    await user.click(screen.getByRole("button", { name }));
    expect(await screen.findByRole("button", { name: /查看消息/ })).toBeVisible();
    expect(await screen.findByRole("button", { name: "查看来源 1" })).toBeVisible();
    expect(core.callsTo("library_sources")).toHaveLength(2);
  });

  it("列元数据不预取正文，明确查看后再明确选择用途", async () => {
    const { core, user } = await page();
    expect(core.callsTo("library_item")).toHaveLength(0);
    expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
    await user.click(await screen.findByRole("button", { name: /查看消息/ }));
    expect(await screen.findByText("合成正文")).toBeVisible();
    expect(core.callsTo("library_item")[0]?.payload).toEqual({ request: { namespace_id: CONVERSATION_KEY.namespace_id, event_id: CONVERSATION_TARGET_ID } });
    expect(screen.getByRole("link", { name: "选择这条消息开始回复" })).toHaveAttribute("href", `#/draft?namespace=${CONVERSATION_KEY.namespace_id}&conversation=synthetic-direct-conversation&event=${CONVERSATION_TARGET_ID}`);
    expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
  });

  it("群消息可回看但不提供回复用途，未知字数不填零", async () => {
    const group = aLibraryItem({ venue: "group", body_chars: null });
    const { user } = await page({ libraryItems: () => ({ items: [group], next_after_event_id: null, notice: "合成群资料" }), libraryItem: () => ({ item: group, body: "合成群正文", notice: "仅本地" }) });
    expect(await screen.findByText(/字数未知/)).toBeVisible();
    await user.click(screen.getByRole("button", { name: /查看消息/ }));
    expect(await screen.findByText("合成群正文")).toBeVisible();
    expect(screen.queryByRole("link", { name: "选择这条消息开始回复" })).toBeNull();
  });

  it("搜索只交关键词，来源变化清除已显示正文与迟到结果", async () => {
    let resolve!: (value: LibraryItemDetail) => void;
    const pending = new Promise<LibraryItemDetail>((done) => { resolve = done; });
    const { core, user } = await page({ libraryItem: () => pending, searchLibrary: () => ({ hits: [{ item: aLibraryItem(), relevance: 1.2, matched_terms: 2 }], notice: "关键词命中" }) });
    await user.type(screen.getByRole("textbox", { name: "关键词查找" }), "明天见面");
    await user.click(screen.getByRole("button", { name: "查找本地资料" }));
    expect(await screen.findByText(/命中 2 个词项/)).toBeVisible();
    expect(core.callsTo("search_library")[0]?.payload).toEqual({ request: { text: "明天见面", limit: 20 } });
    await user.click(screen.getByRole("button", { name: /查看消息/ }));
    await act(async () => { await setUserEndpoint("http://127.0.0.1:9"); });
    await act(async () => { resolve({ item: aLibraryItem(), body: "不得恢复的旧正文", notice: "旧" }); await pending; });
    expect(screen.queryByText("不得恢复的旧正文")).toBeNull();
  });
  it("来源失效后刷新失败也不会把旧正文和回复入口绑定到新来源", async () => {
    let failed = false;
    const { user } = await page({ librarySources: () => { if (failed) throw new Error("合成来源刷新失败"); return { sources: [], notice: "可读" }; } });
    await user.click(await screen.findByRole("button", { name: /查看消息/ }));
    expect(await screen.findByText("合成正文")).toBeVisible();
    failed = true;
    await act(async () => { await setUserEndpoint("http://127.0.0.1:9"); });
    expect(await screen.findByRole("alert")).toHaveTextContent("合成来源刷新失败");
    expect(screen.queryByText("合成正文")).toBeNull();
    expect(screen.queryByRole("link", { name: "选择这条消息开始回复" })).toBeNull();
  });
});
