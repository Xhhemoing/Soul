import type { LibrarySearchRequest } from "../core";

interface SearchFields {
  readonly text: string; readonly namespace: string; readonly speaker: string | null; readonly since: string; readonly until: string;
}
function calendarDate(value: string): Date | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const date = new Date(`${value}T00:00:00`);
  return Number.isFinite(date.getTime()) && localCalendarDate(date.toISOString()) === value ? date : null;
}
export function localCalendarDate(instant: string): string {
  const date = new Date(instant);
  return `${String(date.getFullYear()).padStart(4, "0")}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}
export function librarySearchRequest(fields: SearchFields): { readonly request: LibrarySearchRequest | null; readonly problem: string | null } {
  const since = fields.since === "" ? null : calendarDate(fields.since);
  const until = fields.until === "" ? null : calendarDate(fields.until);
  if (fields.since !== "" && since === null) return { request: null, problem: "开始日期无效，请按 YYYY-MM-DD 填写真实的本地日期。" };
  if (fields.until !== "" && until === null) return { request: null, problem: "结束日期无效，请按 YYYY-MM-DD 填写真实的本地日期。" };
  if (fields.since !== "" && fields.until !== "" && fields.since > fields.until) return { request: null, problem: "开始日期不能晚于结束日期。" };
  if (fields.text.trim() === "") return { request: null, problem: null };
  // Construct both endpoints in local calendar time: DST days need not be 24 hours.
  until?.setHours(23, 59, 59, 0);
  return { request: { text: fields.text.trim(), ...(fields.namespace ? { namespace_id: fields.namespace } : {}),
    ...(fields.speaker === null ? {} : { contact_id: fields.speaker }), ...(since === null ? {} : { since: since.toISOString() }),
    ...(until === null ? {} : { until: until.toISOString() }), limit: 20 }, problem: null };
}
