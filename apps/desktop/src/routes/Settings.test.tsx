/**
 * 设置: the page that finally reaches the endpoint the core has always had.
 *
 * Rust tests cover persistence, origin binding and encrypted key storage.
 * These tests exercise the real React page and IPC argument marshalling:
 * public settings are editable, while the key is write-only.
 *
 * The snapshot is held by the harness rather than by the page, because that is
 * how `App` holds it: 概览 renders 语言模型端点 off the same value, and a page
 * that kept its own copy would let the two disagree.
 */

import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { mockIPC } from "@tauri-apps/api/mocks";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { Settings } from "./Settings";
import { denylistHits, diagnosticTerms, renderedText } from "../test/denylist";
import {
  CLOSED_SNAPSHOT,
  ENDPOINT_UNPARSABLE_NOTICE,
  forbidNetwork,
  installFakeCore,
  LLM_ENDPOINT_SESSION_ONLY_NOTICE,
  type FakeCoreOptions,
} from "../test/fakeCore";
import type { ConfigSnapshot } from "../core";

/** A loopback model server, the way somebody running one would name it. */
const AN_ADDRESS = "http://127.0.0.1:11434/v1";

/**
 * `App`, reduced to the part this page depends on: it owns the snapshot and
 * hands the page whatever the core last answered with.
 */
function Harness({ onSnapshot, initial = CLOSED_SNAPSHOT }: { onSnapshot?: (next: ConfigSnapshot) => void; initial?: ConfigSnapshot }) {
  const [snapshot, setSnapshot] = useState<ConfigSnapshot>(initial);
  return (
    <Settings
      snapshot={snapshot}
      onSnapshot={(next) => {
        setSnapshot(next);
        onSnapshot?.(next);
      }}
    />
  );
}

function open(options: FakeCoreOptions = {}) {
  const core = installFakeCore(options);
  const user = userEvent.setup();
  const seen = vi.fn();
  const view = render(<Harness onSnapshot={seen} initial={options.snapshot ?? CLOSED_SNAPSHOT} />);
  return { core, user, seen, ...view };
}

async function type(user: ReturnType<typeof userEvent.setup>, address: string): Promise<void> {
  await user.type(screen.getByLabelText("端点地址"), address);
  await user.type(screen.getByLabelText("模型名称"), "synthetic-model");
}

describe("设置页的端点表单", () => {
  it("本机 Gemini 快捷按钮只填地址，显式保存时才提交", async () => {
    const { core, user, seen } = open();
    await user.type(screen.getByLabelText("模型名称"), "synthetic-model");
    await user.click(screen.getByRole("button", { name: "填入本机 Gemini 端点" }));
    expect(screen.getByLabelText("端点地址")).toHaveValue("http://127.0.0.1:17321/v1");
    expect(screen.getByLabelText("模型名称")).toHaveValue("synthetic-model");
    expect(core.callsTo("configure_user_endpoint")).toHaveLength(0);
    expect(seen).not.toHaveBeenCalled();
    expect(screen.getByTestId("endpoint-state")).toHaveTextContent("未填写");

    await user.click(screen.getByRole("button", { name: "保存端点" }));
    expect(screen.getByTestId("endpoint-state")).toHaveTextContent("已填写");
    expect(core.callsTo("configure_user_endpoint")[0]?.payload).toEqual({
      correlationId: expect.any(String),
      configuration: {
        url: "http://127.0.0.1:17321/v1", model: "synthetic-model", timeout_secs: 30, key_update: { action: "keep" },
      },
    });
  });

  it("默认未填写，两个按钮都在，保存要先有地址", () => {
    open();

    expect(screen.getByTestId("endpoint-state")).toHaveTextContent("未填写");
    expect(screen.getByTestId("endpoint-notice")).toHaveTextContent(
      LLM_ENDPOINT_SESSION_ONLY_NOTICE,
    );
    expect(screen.getByRole("button", { name: "保存端点" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "清除端点" })).toBeDisabled();
  });

  it("填地址按保存，屏幕上变成已填写；按清除，又回到未填写", async () => {
    const { core, user, seen } = open();

    await type(user, AN_ADDRESS);
    await user.click(screen.getByRole("button", { name: "保存端点" }));

    expect(await screen.findByTestId("endpoint-state")).toHaveTextContent("已填写");
    expect(core.callsTo("configure_user_endpoint")).toEqual([
      { cmd: "configure_user_endpoint", payload: { correlationId: expect.any(String), configuration: {
        url: AN_ADDRESS, model: "synthetic-model", timeout_secs: 30, key_update: { action: "keep" },
      } } },
    ]);
    // 概览 is drawn from the value the core answered with, so the page has to
    // hand it up rather than keep the change to itself.
    expect(seen).toHaveBeenCalledWith(
      expect.objectContaining({ llm_endpoint_configured: true, fully_closed: false }),
    );

    await user.click(screen.getByRole("button", { name: "清除端点" }));

    expect(await screen.findByTestId("endpoint-state")).toHaveTextContent("未填写");
    expect(core.callsTo("clear_user_endpoint")).toHaveLength(1);
    expect(screen.getByRole("button", { name: "清除端点" })).toBeDisabled();
  });

  /**
   * Public configuration is shown in its editable controls. The surrounding
   * explanatory prose does not need to repeat an endpoint address.
   */
  it("保存之后，地址只在输入框里，不在页面的说明里", async () => {
    const { user } = open();

    await type(user, AN_ADDRESS);
    await user.click(screen.getByRole("button", { name: "保存端点" }));
    await screen.findByTestId("endpoint-state");

    expect(renderedText()).not.toContain("11434");
    await user.click(screen.getByRole("button", { name: "清除端点" }));
    expect(await screen.findByLabelText("端点地址")).toHaveValue("");
  });

  it("地址不是地址的时候，屏幕上是核心的理由码和那句话", async () => {
    const { user } = open();

    await type(user, "我的模型");
    await user.click(screen.getByRole("button", { name: "保存端点" }));

    expect(await screen.findByTestId("endpoint-refusal-code")).toHaveTextContent(
      "EGRESS_TARGET_UNPARSABLE",
    );
    expect(screen.getByRole("alert")).toHaveTextContent(ENDPOINT_UNPARSABLE_NOTICE);
    expect(screen.getByTestId("endpoint-state")).toHaveTextContent("未填写");
  });

  it("页面上没有发送、上传或者执行的按钮", () => {
    open();

    for (const button of screen.queryAllByRole("button")) {
      expect(button.textContent ?? "").not.toMatch(/发送|上传|导出|执行|同步/);
    }
    expect(renderedText()).not.toMatch(/上传|同步到/);
  });

  it("渲染出来的页面里没有一个诊断词或量表词", async () => {
    const { user } = open();
    await type(user, AN_ADDRESS);
    await user.click(screen.getByRole("button", { name: "保存端点" }));
    await screen.findByTestId("endpoint-state");

    expect(denylistHits(renderedText(), diagnosticTerms())).toEqual([]);
  });

  /**
   * The whole point of the form: naming an address is not contacting it. The
   * core proves that against a real loopback server; here the claim is about
   * this page, which has no client of its own and must not grow one.
   */
  it("填写与清除的全程没有碰过网络", async () => {
    const attempts = forbidNetwork();
    const { user } = open();

    await type(user, AN_ADDRESS);
    await user.click(screen.getByRole("button", { name: "保存端点" }));
    await screen.findByTestId("endpoint-state");
    await user.click(screen.getByRole("button", { name: "清除端点" }));
    await screen.findByTestId("endpoint-state");

    expect(attempts).toEqual([]);
  });
});

describe("可保留的端点配置", () => {
  const saved: ConfigSnapshot = {
    ...CLOSED_SNAPSHOT,
    llm_endpoint_configured: true,
    llm_endpoint: { origin: "http://127.0.0.1:11434", model: "saved-model", timeout_secs: 45, key_configured: true },
    fully_closed: false,
    open_capabilities: ["llm_endpoint"],
  };

  it("已保存但不可用的端点仍可回填并清除以恢复配置", async () => {
    const { core, user } = open({ snapshot: {
      ...saved, llm_endpoint_configured: false, fully_closed: true, open_capabilities: [],
    } });
    expect(screen.getByTestId("endpoint-state")).toHaveTextContent("已保存但不可用");
    expect(screen.getByLabelText("端点地址")).toHaveValue("http://127.0.0.1:11434");
    expect(screen.getByLabelText("API key")).toHaveValue("");
    expect(screen.getByTestId("endpoint-key-state")).toHaveTextContent("已保存");
    expect(screen.getByRole("button", { name: "清除端点" })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "清除端点" }));
    expect(core.callsTo("clear_user_endpoint")).toHaveLength(1);
    expect(screen.getByTestId("endpoint-state")).toHaveTextContent("未填写");
    expect(screen.getByLabelText("端点地址")).toHaveValue("");
    expect(screen.getByTestId("endpoint-key-state")).toHaveTextContent("未保存");
  });

  it("回填公开配置，API key 只显示已保存状态且留空不会清除", async () => {
    const { core, user } = open({ snapshot: saved });
    expect(screen.getByLabelText("端点地址")).toHaveValue("http://127.0.0.1:11434");
    expect(screen.getByLabelText("模型名称")).toHaveValue("saved-model");
    expect(screen.getByLabelText("请求超时（秒）")).toHaveValue(45);
    expect(screen.getByLabelText("API key")).toHaveAttribute("type", "password");
    expect(screen.getByLabelText("API key")).toHaveValue("");
    expect(screen.getByTestId("endpoint-key-state")).toHaveTextContent("已保存");
    await user.click(screen.getByRole("button", { name: "保存端点" }));
    expect(core.callsTo("configure_user_endpoint")[0]?.payload).toEqual({ correlationId: expect.any(String), configuration: {
      url: "http://127.0.0.1:11434", model: "saved-model", timeout_secs: 45, key_update: { action: "keep" },
    } });
    expect(screen.getByTestId("endpoint-key-state")).toHaveTextContent("已保存");
  });

  it("新 key 只进入 replace 请求，成功后清空密码输入且不出现在可见文案", async () => {
    const { core, user } = open();
    await type(user, AN_ADDRESS);
    await user.type(screen.getByLabelText("API key"), "synthetic-secret-981");
    await user.click(screen.getByRole("button", { name: "保存端点" }));
    await waitFor(() => expect(screen.getByLabelText("API key")).toHaveValue(""));
    expect(core.callsTo("configure_user_endpoint")[0]?.payload).toEqual({ correlationId: expect.any(String), configuration: {
      url: AN_ADDRESS, model: "synthetic-model", timeout_secs: 30,
      key_update: { action: "replace", value: "synthetic-secret-981" },
    } });
    expect(screen.getByTestId("endpoint-key-state")).toHaveTextContent("已保存");
    expect(renderedText()).not.toContain("synthetic-secret-981");
  });

  it("明确移除 key 后保存使用 clear，清除端点同时清除整个配置", async () => {
    const { core, user } = open({ snapshot: saved });
    await user.click(screen.getByLabelText("移除已保存的 API key"));
    await user.click(screen.getByRole("button", { name: "保存端点" }));
    expect(core.callsTo("configure_user_endpoint")[0]?.payload).toEqual({ correlationId: expect.any(String), configuration: {
      url: "http://127.0.0.1:11434", model: "saved-model", timeout_secs: 45, key_update: { action: "clear" },
    } });
    expect(screen.getByTestId("endpoint-key-state")).toHaveTextContent("未保存");
    await user.click(screen.getByRole("button", { name: "清除端点" }));
    expect(screen.getByLabelText("端点地址")).toHaveValue("");
    expect(screen.getByLabelText("模型名称")).toHaveValue("");
    expect(screen.getByTestId("endpoint-key-state")).toHaveTextContent("未保存");
  });

  it.each(["", "0", "121", "1.5"])("超时 %s 时不提交无效配置", async (timeout) => {
    const { core, user } = open();
    await type(user, AN_ADDRESS);
    fireEvent.change(screen.getByLabelText("请求超时（秒）"), { target: { value: timeout } });
    expect(screen.getByRole("button", { name: "保存端点" })).toBeDisabled();
    expect(core.callsTo("configure_user_endpoint")).toHaveLength(0);
  });

  it("保存中禁用提交；离开页面后旧保存结果不再上交给 App", async () => {
    const { user, seen, unmount } = open({ snapshot: saved });
    let resolve!: (value: ConfigSnapshot) => void;
    const pending = new Promise<ConfigSnapshot>((done) => { resolve = done; });
    const commands: string[] = [];
    mockIPC((command) => {
      commands.push(command);
      if (command === "configure_user_endpoint") return pending;
      throw new Error(`Unexpected command: ${command}`);
    });
    await user.click(screen.getByRole("button", { name: "保存端点" }));
    expect(screen.getByRole("button", { name: "保存端点" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "清除端点" })).toBeDisabled();
    unmount();
    await act(async () => { resolve(saved); await pending; });
    expect(seen).not.toHaveBeenCalled();
    expect(commands).toEqual(["configure_user_endpoint"]);
  });

  it.each([false, true])("保存失败时不会把回显 key 的错误展示到页面（结构化=%s）", async (structured) => {
    const { user } = open({ snapshot: saved });
    mockIPC((command) => {
      if (command === "configure_user_endpoint") {
        const message = "synthetic-secret-981 failed";
        throw structured ? { reason_code: "ROUTINE", explanation: message } : new Error(message);
      }
      throw new Error(`Unexpected command: ${command}`);
    });
    await user.type(screen.getByLabelText("API key"), "synthetic-secret-981");
    await user.click(screen.getByRole("button", { name: "保存端点" }));
    expect(await screen.findByRole("alert")).toBeVisible();
    expect(renderedText()).not.toContain("synthetic-secret-981");
    expect(screen.getByLabelText("端点地址")).toHaveValue("http://127.0.0.1:11434");
    expect(screen.getByTestId("endpoint-key-state")).toHaveTextContent("已保存");
  });
});

describe("设置页的其它部分", () => {
  it("云端开关和三条出网说明还在", () => {
    open();

    expect(screen.getByTestId("cloud-state")).toHaveTextContent("尚未启用");
    const text = renderedText();
    expect(text).toContain("不自动更新");
    expect(text).toContain("不加载任何远程页面");
    expect(text).toContain("不要求管理员权限");
  });

  /**
   * 出网 has to name both of the paths that reach the endpoint. Saying 只在你按下
   * 生成的时候 reads as "the drafting page and nowhere else", and 人脉图 上
   * 「看这个人的摘要」 is one click and one request with no confirmation screen
   * in between — the surprise lands on whoever pointed Soul at a metered
   * address.
   */
  it("出网那一条把摘要那条路也说出来了", () => {
    open();

    const when = screen.getByTestId("egress-endpoint-when").textContent ?? "";
    expect(when).toContain("生成");
    expect(when).toMatch(/摘要|人脉图/);
    expect(when).not.toContain("只在你按下生成的时候");
  });

  /** 采集 lives on its own page, and this one must not grow a second switch. */
  it("这一页上没有采集开关", () => {
    open();

    for (const button of screen.queryAllByRole("button")) {
      expect(button.textContent ?? "").not.toMatch(/采集/);
    }
  });
});
