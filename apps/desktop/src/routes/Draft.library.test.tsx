import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { Draft } from "./Draft";
import { aLibraryItem, CONVERSATION_KEY, CONVERSATION_TARGET_ID, installFakeCore } from "../test/fakeCore";

it("资料库导航只带定位提示，明确点击读取后仍须预览选材", async () => {
  window.location.hash = `#/draft?namespace=${CONVERSATION_KEY.namespace_id}&conversation=synthetic-direct-conversation&event=${CONVERSATION_TARGET_ID}`;
  await new Promise<void>((resolve) => window.setTimeout(resolve, 0));
  const core = installFakeCore(); const user = userEvent.setup(); render(<Draft />);
  expect(core.callsTo("library_item")).toHaveLength(0);
  expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
  await user.click(screen.getByRole("button", { name: "读取资料库所选消息" }));
  expect(await screen.findByLabelText(`目标消息：${CONVERSATION_TARGET_ID}`)).toBeChecked();
  expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
  await user.click(screen.getByRole("button", { name: "在本机预览所选片段" }));
  expect(await screen.findByText("合成我先确认时间")).toBeVisible();
});

it("篡改定位为群消息时不形成可用于起草的目标", async () => {
  window.location.hash = `#/draft?namespace=${CONVERSATION_KEY.namespace_id}&conversation=synthetic-direct-conversation&event=${CONVERSATION_TARGET_ID}`;
  await new Promise<void>((resolve) => window.setTimeout(resolve, 0));
  const core = installFakeCore({ libraryItem: () => ({ item: aLibraryItem({ venue: "group" }), body: "合成群正文", notice: "本地" }) });
  const user = userEvent.setup(); render(<Draft />);
  await user.click(screen.getByRole("button", { name: "读取资料库所选消息" }));
  expect(await screen.findByTestId("conversation-refusal")).toBeVisible();
  expect(core.callsTo("conversation_timeline")).toHaveLength(0);
  expect(core.callsTo("select_conversation_segment")).toHaveLength(0);
});
