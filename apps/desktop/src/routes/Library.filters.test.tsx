import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { aLibraryItem, CONVERSATION_KEY, CONVERSATION_TARGET_ID, installFakeCore, type FakeCoreOptions } from "../test/fakeCore";
import { setUserEndpoint, type LibrarySearchView } from "../core";

afterEach(() => vi.unstubAllEnvs());

async function page(options: FakeCoreOptions = {}) {
  window.location.hash = "#/library";
  await new Promise<void>((resolve) => window.setTimeout(resolve, 0));
  const core = installFakeCore({
    librarySources: () => ({ sources: [{ namespace_id: CONVERSATION_KEY.namespace_id, source: "soul-import-v1", state: "active", coverage: "full_from_creation", message_count: 1, available_body_count: 1, no_body_count: 0, unavailable_count: 0, external_missing_count: null }], notice: "合成来源" }),
    libraryItems: () => ({ items: [aLibraryItem()], next_after_event_id: null, notice: "合成列表" }),
    searchLibrary: () => ({ hits: [{ item: aLibraryItem(), relevance: 1.2, matched_terms: 1 }], notice: "合成命中" }), ...options,
  });
  const user = userEvent.setup(); render(<App />);
  await screen.findByRole("button", { name: /查看消息 1/ }); return { core, user };
}
async function chooseSpeaker(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole("button", { name: /查看消息/ }));
  await user.click(await screen.findByRole("button", { name: "将这条消息的发言人用于查找" }));
}

it("来源、本地日期及当前详情明确选定的发言人组成查找请求，再回看原文并明确回复", async () => {
  vi.stubEnv("TZ", "Asia/Shanghai");
  const { core, user } = await page();
  await user.click(screen.getByRole("button", { name: "查看来源 1" }));
  await chooseSpeaker(user);
  expect(core.callsTo("library_item")).toHaveLength(1);
  await user.type(screen.getByRole("textbox", { name: "关键词查找" }), "见面");
  fireEvent.change(screen.getByLabelText("开始日期（本地）"), { target: { value: "2026-10-24" } });
  fireEvent.change(screen.getByLabelText("结束日期（本地）"), { target: { value: "2026-10-25" } });
  await user.click(screen.getByRole("button", { name: "查找本地资料" }));
  const applied = await screen.findByRole("region", { name: "已应用查找条件" });
  expect(within(applied).getByText(/2026-10-24.*2026-10-25/)).toBeVisible();
  expect(core.callsTo("search_library")[0]?.payload).toEqual({ request: { text: "见面", namespace_id: CONVERSATION_KEY.namespace_id,
    contact_id: "0192f000-0000-7000-8000-000000000002", since: "2026-10-23T16:00:00.000Z", until: "2026-10-25T15:59:59.000Z", limit: 20 } });
  await user.click(screen.getByRole("button", { name: /查看消息/ }));
  expect(await screen.findByText("合成正文")).toBeVisible();
  expect(screen.getByRole("link", { name: "选择这条消息开始回复" })).toHaveAttribute("href", `#/draft?namespace=${CONVERSATION_KEY.namespace_id}&conversation=synthetic-direct-conversation&event=${CONVERSATION_TARGET_ID}`);
  await user.click(screen.getByRole("button", { name: "清除发言人筛选" }));
  expect(screen.getByText(/条件已修改，尚未提交/)).toBeVisible();
  await user.click(screen.getByRole("button", { name: "查找本地资料" }));
  expect(core.callsTo("search_library")[1]?.payload).toEqual({ request: { text: "见面", namespace_id: CONVERSATION_KEY.namespace_id,
    since: "2026-10-23T16:00:00.000Z", until: "2026-10-25T15:59:59.000Z", limit: 20 } });
  for (const command of ["select_conversation_segment", "prepare_conversation_draft", "start_draft"]) expect(core.callsTo(command)).toHaveLength(0);
});

it("未提交的编辑不重标旧结果，迟到查找也显示实际原条件", async () => {
  let resolve!: (value: LibrarySearchView) => void;
  const pending = new Promise<LibrarySearchView>((done) => { resolve = done; });
  const { core, user } = await page({ searchLibrary: () => pending });
  const query = screen.getByRole("textbox", { name: "关键词查找" });
  await user.type(query, "原关键词");
  await user.click(screen.getByRole("button", { name: "查找本地资料" }));
  await user.clear(query); await user.type(query, "尚未提交的新词");
  fireEvent.change(screen.getByLabelText("开始日期（本地）"), { target: { value: "2026-10-25" } });
  await act(async () => { resolve({ hits: [{ item: aLibraryItem(), relevance: 1, matched_terms: 1 }], notice: "旧条件命中" }); await pending; });
  const applied = await screen.findByRole("region", { name: "已应用查找条件" });
  expect(within(applied).getByText("关键词：原关键词")).toBeVisible();
  expect(within(applied).queryByText(/尚未提交的新词/)).toBeNull();
  expect(screen.getByText(/条件已修改，尚未提交/)).toBeVisible();
  expect(core.callsTo("search_library")).toHaveLength(1);
});

it("反向日期不提交，空关键词也不能用日期枚举资料", async () => {
  vi.stubEnv("TZ", "Asia/Shanghai");
  const { core, user } = await page();
  fireEvent.change(screen.getByLabelText("开始日期（本地）"), { target: { value: "2026-10-26" } });
  fireEvent.change(screen.getByLabelText("结束日期（本地）"), { target: { value: "2026-10-25" } });
  await user.type(screen.getByRole("textbox", { name: "关键词查找" }), "合成");
  expect(screen.getByRole("button", { name: "查找本地资料" })).toBeDisabled();
  expect(screen.getByRole("alert")).toHaveTextContent("开始日期不能晚于结束日期");
  await user.clear(screen.getByRole("textbox", { name: "关键词查找" }));
  expect(screen.getByRole("button", { name: "查找本地资料" })).toBeDisabled();
  expect(core.callsTo("search_library")).toHaveLength(0);
});

it("来源切换和失效清除发言人引用及旧正文，不能沿旧详情重新选入", async () => {
  let failed = false;
  const { user } = await page({ librarySources: () => { if (failed) throw new Error("合成来源刷新失败"); return { sources: [{ namespace_id: CONVERSATION_KEY.namespace_id, source: "soul-import-v1", state: "active", coverage: "full_from_creation", message_count: 1, available_body_count: 1, no_body_count: 0, unavailable_count: 0, external_missing_count: null }], notice: "合成" }; } });
  await chooseSpeaker(user);
  expect(screen.getByRole("button", { name: "清除发言人筛选" })).toBeVisible();
  await user.click(screen.getByRole("button", { name: "查看来源 1" }));
  expect(screen.queryByRole("button", { name: "清除发言人筛选" })).toBeNull();
  expect(screen.queryByText("合成正文")).toBeNull();
  await chooseSpeaker(user); failed = true;
  await act(async () => { await setUserEndpoint("http://127.0.0.1:9410"); });
  expect(await screen.findByRole("alert")).toHaveTextContent("合成来源刷新失败");
  expect(screen.queryByRole("button", { name: "清除发言人筛选" })).toBeNull();
  expect(screen.queryByRole("button", { name: "将这条消息的发言人用于查找" })).toBeNull();
});

it("详情返回的发言人与所选元数据不符时，不展示正文或提供发言人筛选", async () => {
  const { user } = await page({ libraryItem: () => ({ item: aLibraryItem({ sender_contact_id: "0192f000-0000-7000-8000-000000000099" }), body: "不匹配的合成正文", notice: "合成" }) });
  await user.click(screen.getByRole("button", { name: /查看消息/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent("正文与本次指定消息不一致");
  expect(screen.queryByText("不匹配的合成正文")).toBeNull();
  expect(screen.queryByRole("button", { name: "将这条消息的发言人用于查找" })).toBeNull();
});

it("关闭详情后尚未卸下的旧按钮不能选入发言人，旧提交也不采用同步修改前的条件", async () => {
  vi.stubEnv("TZ", "Asia/Shanghai");
  const { core, user } = await page();
  await user.click(screen.getByRole("button", { name: /查看消息/ }));
  const oldSpeaker = await screen.findByRole("button", { name: "将这条消息的发言人用于查找" });
  act(() => { screen.getByRole("button", { name: "关闭正文" }).click(); oldSpeaker.click(); });
  expect(screen.queryByRole("button", { name: "清除发言人筛选" })).toBeNull();
  await user.type(screen.getByRole("textbox", { name: "关键词查找" }), "合成");
  const oldSubmit = screen.getByRole("button", { name: "查找本地资料" });
  act(() => { fireEvent.change(screen.getByLabelText("开始日期（本地）"), { target: { value: "2026-10-25" } }); oldSubmit.click(); });
  expect(core.callsTo("search_library")).toHaveLength(0);
});


it("消息时间按本机时区显示，保留UTC时间便于查证且未知时间仍未知", async () => {
  vi.stubEnv("TZ", "Asia/Shanghai");
  const item = aLibraryItem({ occurred_at: "2026-10-23T16:00:00Z" });
  await page({ libraryItems: () => ({ items: [item, aLibraryItem({ event_id: "synthetic-unknown-time", occurred_at: null })], next_after_event_id: null, notice: "合成跨日消息" }) });
  const message = screen.getByRole("button", { name: /查看消息 1.*2026-10-24 00:00:00/ });
  const time = message.querySelector("time");
  expect(time).toHaveAttribute("datetime", "2026-10-23T16:00:00Z");
  expect(time).toHaveAttribute("title", "2026-10-23T16:00:00Z");
  expect(screen.getByRole("button", { name: /查看消息 2.*时间未知/ })).toBeVisible();
});
