import { describe, expect, it } from "vitest";

import { capabilityLabel } from "./Home";

describe("概览徽章上的能力名", () => {
  it("核心报的四项能力换成中文", () => {
    expect(capabilityLabel("collect_enabled")).toBe("前台应用采集");
    expect(capabilityLabel("cloud_enabled")).toBe("云端深度分析");
    expect(capabilityLabel("llm_endpoint")).toBe("语言模型端点");
    expect(capabilityLabel("authorized_roots")).toBe("已授权目录");
  });

  it("认不出来的能力原样显示，不从徽章上丢掉", () => {
    expect(capabilityLabel("some_future_capability")).toBe("some_future_capability");
    expect(capabilityLabel("constructor")).toBe("constructor");
  });
});
