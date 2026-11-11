import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { Draft } from "./Draft";
import { aConversationTimeline, aLibraryItem, CONVERSATION_KEY, CONVERSATION_TARGET_ID, installFakeCore, type FakeCoreOptions } from "../test/fakeCore";
import type { LibraryItem } from "../core";

const LIBRARY_BUTTON = "读取并预览资料库所选消息";
const OTHER = "0192f000-0000-7000-8000-00000000cc09";
const settle = (): Promise<void> => act(async () => { await new Promise<void>((done) => { window.setTimeout(done, 40); }); });
async function fromLibrary(options: FakeCoreOptions = {}) {
  window.location.hash = `#/draft?namespace=${CONVERSATION_KEY.namespace_id}&conversation=synthetic-direct-conversation&event=${CONVERSATION_TARGET_ID}`;
  await new Promise<void>((resolve) => window.setTimeout(resolve, 0));
  const core = installFakeCore(options); const user = userEvent.setup(); const view = render(<Draft />);
  return { core, user, ...view };
}

it("资料库导航只带定位提示：挂载时什么都不读，点一次才校验并在本机预览这条消息", async () => {
  const { core, user } = await fromLibrary();
  await settle();
  for (const command of ["library_item", "conversation_timeline", "select_conversation_segment", "list_conversations"]) {
    expect(core.callsTo(command)).toHaveLength(0);
  }
  expect(screen.getByText(/资料库定位只是一条导航提示，尚未选择任何起草材料/)).toBeVisible();
  expect(screen.queryByText("合成我先确认时间")).toBeNull();

  await user.click(screen.getByRole("button", { name: LIBRARY_BUTTON }));
  expect(await screen.findByText("合成我先确认时间")).toBeVisible();
  expect(screen.getByLabelText(`目标消息：${CONVERSATION_TARGET_ID}`)).toBeChecked();
  expect(core.callsTo("library_item").map((call) => call.payload)).toEqual([{ request: { namespace_id: CONVERSATION_KEY.namespace_id, event_id: CONVERSATION_TARGET_ID } }]);
  expect(core.callsTo("conversation_timeline").map((call) => call.payload)).toEqual([{ request: { conversation: CONVERSATION_KEY } }]);
  // The target is in the page of metadata read, with one message before it, so one is requested.
  expect(core.callsTo("select_conversation_segment").map((call) => call.payload)).toEqual([{ request: {
    conversation: CONVERSATION_KEY, target_event_id: CONVERSATION_TARGET_ID, preceding: 1,
  } }]);
  expect(screen.getByText(/你在资料库里选的那条收到消息及紧邻的上文/)).toBeVisible();
  expect(screen.queryByText(/默认选中了最近一条收到的消息/)).toBeNull();
  expect(screen.getByText(/本地查看不等于提供给模型/)).toBeVisible();
  expect(core.callsTo("list_conversations")).toHaveLength(0);
  expect(core.callsTo("prepare_conversation_draft")).toHaveLength(0);
  expect(core.callsTo("start_draft")).toHaveLength(0);
  expect(screen.queryByRole("button", { name: "确认，开始生成" })).toBeNull();
});

it("资料库所选消息不在时间线第一页里也能预览，并说明它不在已显示的消息里", async () => {
  const { core, user } = await fromLibrary({
    readingConversationTimeline: () => aConversationTimeline({
      messages: [{ event_id: OTHER, occurred_at: "2026-10-01T09:00:00Z", direction: "incoming", body_chars: 4, availability: "available" }],
      next_after_event_id: OTHER,
    }),
  });
  await user.click(screen.getByRole("button", { name: LIBRARY_BUTTON }));
  expect(await screen.findByText("合成我先确认时间")).toBeVisible();
  expect(core.callsTo("select_conversation_segment").map((call) => call.payload)).toEqual([{ request: {
    conversation: CONVERSATION_KEY, target_event_id: CONVERSATION_TARGET_ID, preceding: 6,
  } }]);
  expect(screen.getByText(/本次目标是资料库所选的那条消息，它不在上面已显示的消息里/)).toBeVisible();
  expect(screen.getByLabelText(`目标消息：${OTHER}`)).not.toBeChecked();
  expect(core.callsTo("conversation_timeline")).toHaveLength(1);
  expect(screen.queryByText(/这个会话较长/)).toBeNull();
});

it("从资料库预览后改条数，可再预览同一目标", async () => {
  const { core, user } = await fromLibrary({
    readingConversationTimeline: () => aConversationTimeline({
      messages: [{ event_id: OTHER, occurred_at: "2026-10-01T09:00:00Z", direction: "incoming", body_chars: 4, availability: "available" }],
      next_after_event_id: OTHER,
    }),
  });
  await user.click(screen.getByRole("button", { name: LIBRARY_BUTTON }));
  expect(await screen.findByText("合成我先确认时间")).toBeVisible();
  fireEvent.change(screen.getByLabelText("包含目标前面的连续消息条数"), { target: { value: "3" } });
  expect(screen.queryByText("合成我先确认时间")).toBeNull();
  await waitFor(() => expect(screen.getByRole("button", { name: "在本机预览所选片段" })).toBeEnabled());
  await user.click(screen.getByRole("button", { name: "在本机预览所选片段" }));
  expect(await screen.findByText("合成我先确认时间")).toBeVisible();
  expect(core.callsTo("select_conversation_segment").map((call) => call.payload)).toEqual([
    { request: { conversation: CONVERSATION_KEY, target_event_id: CONVERSATION_TARGET_ID, preceding: 6 } },
    { request: { conversation: CONVERSATION_KEY, target_event_id: CONVERSATION_TARGET_ID, preceding: 3 } },
  ]);
  expect(core.callsTo("library_item")).toHaveLength(1);
});

it.each<[string, Partial<LibraryItem>]>([
  ["群消息", { venue: "group" }],
  ["本人发出的消息", { direction: "outgoing" }],
  ["没有正文的消息", { availability: "no_body" }],
  ["另一个会话", { conversation_ref: "synthetic-other-conversation" }],
  ["另一条事件", { event_id: OTHER }],
  ["另一个命名空间", { namespace_id: "0192f000-0000-7000-8000-00000000aa09" }],
])("篡改定位为%s时不形成可用于起草的目标", async (_name, overrides) => {
  const { core, user } = await fromLibrary({ libraryItem: () => ({ item: aLibraryItem(overrides), body: "合成正文", notice: "本地" }) });
  await user.click(screen.getByRole("button", { name: LIBRARY_BUTTON }));
  expect(await screen.findByTestId("conversation-refusal")).toBeVisible();
  await settle();
  expect(core.callsTo("conversation_timeline")).toHaveLength(0);
  expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
  expect(screen.queryByText("合成我先确认时间")).toBeNull();
  expect(screen.getByRole("button", { name: "在本机预览所选片段" })).toBeDisabled();
});

it("时间线与资料库定位不是同一会话时不显示、不预览", async () => {
  const { core, user } = await fromLibrary({
    readingConversationTimeline: () => aConversationTimeline({ conversation: { ...CONVERSATION_KEY, conversation_ref: "synthetic-other-conversation" } }),
  });
  await user.click(screen.getByRole("button", { name: LIBRARY_BUTTON }));
  expect(await screen.findByTestId("conversation-refusal")).toBeVisible();
  await settle();
  expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
  expect(screen.queryAllByRole("radio")).toHaveLength(0);
});
