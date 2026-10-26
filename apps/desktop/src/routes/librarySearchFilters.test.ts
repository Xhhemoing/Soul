import { afterEach, describe, expect, it, vi } from "vitest";
import { librarySearchRequest } from "./librarySearchFilters";

afterEach(() => vi.unstubAllEnvs());

describe("资料库本地日期筛选", () => {
  it("UTC+8午夜属于当地自然日，发送API前转换为UTC", () => {
    vi.stubEnv("TZ", "Asia/Shanghai");
    expect(new Date("2024-02-29T00:00:00").getTimezoneOffset()).toBe(-480);
    expect(librarySearchRequest({ text: " 合成关键词 ", namespace: "source-a", speaker: "sender-a", since: "2024-02-29", until: "2024-03-01" })).toEqual({
      request: { text: "合成关键词", namespace_id: "source-a", contact_id: "sender-a", since: "2024-02-28T16:00:00.000Z", until: "2024-03-01T15:59:59.000Z", limit: 20 }, problem: null,
    });
  });
  it.each([
    ["2026-03-08", "2026-03-08T08:00:00.000Z", "2026-03-09T06:59:59.000Z", 23],
    ["2026-11-01", "2026-11-01T07:00:00.000Z", "2026-11-02T07:59:59.000Z", 25],
  ])("夏令时切换日%s保留整个本地自然日", (day, since, until, hours) => {
    vi.stubEnv("TZ", "America/Los_Angeles");
    const result = librarySearchRequest({ text: "合成", namespace: "", speaker: null, since: day, until: day });
    expect(result).toEqual({ request: { text: "合成", since, until, limit: 20 }, problem: null });
    expect((Date.parse(result.request!.until!) - Date.parse(result.request!.since!) + 1000) / 3_600_000).toBe(hours);
  });
  it.each(["2026-02-29", "2026-02-30", "2026-13-01", "2026-00-01", "2026-10-1", "not-a-date"])("无效日期%s不能形成请求", (date) => {
    expect(librarySearchRequest({ text: "合成", namespace: "", speaker: null, since: date, until: "" }).request).toBeNull();
    expect(librarySearchRequest({ text: "合成", namespace: "", speaker: null, since: "", until: date }).request).toBeNull();
  });
  it("反向范围及空关键词不能提交，仅开始日期仍可查找", () => {
    vi.stubEnv("TZ", "Asia/Shanghai");
    expect(librarySearchRequest({ text: "合成", namespace: "", speaker: null, since: "2026-10-26", until: "2026-10-25" }).request).toBeNull();
    expect(librarySearchRequest({ text: "  ", namespace: "", speaker: null, since: "2026-10-25", until: "" }).request).toBeNull();
    expect(librarySearchRequest({ text: "合成", namespace: "", speaker: null, since: "2026-10-25", until: "" }).request).toEqual({ text: "合成", since: "2026-10-24T16:00:00.000Z", limit: 20 });
  });
});
