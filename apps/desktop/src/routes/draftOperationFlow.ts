import { cancelDraftOperation, draftOperation, getDraftSourceRevision, startDraft, type Approval, type DraftOperationView } from "../core";
import { asRefusal } from "../refusal";
import { getRouteAddress } from "../routeAddress";
import { draftLane, isDraftRefusal } from "./draftRequests";

export interface DraftMaterialReferenceSet {
  readonly namespace_id: string; readonly target_event_id: string;
  readonly event_ids: readonly string[]; readonly message_count: number;
}
interface Execution {
  readonly operationId: string | null; readonly operation: DraftOperationView | null;
  readonly source: symbol | null; readonly address: ReturnType<typeof getRouteAddress> | null;
  readonly pending: boolean; readonly startPending: boolean; readonly resumable: boolean; readonly error: string | null;
  readonly references: DraftMaterialReferenceSet | null;
}
let state: Execution = { operationId: null, operation: null, source: null, address: null, pending: false, startPending: false, resumable: false, error: null, references: null };
let slot: ReturnType<typeof draftLane.begin> = null;
let sequence = 0; let accepted = 0;
let metadataWork: { readonly id: string; readonly promise: Promise<void> } | null = null;
const listeners = new Set<() => void>();
const publish = (next: Execution): void => { state = next; for (const listener of listeners) listener(); };
function settle(value: DraftOperationView, id: string, ticket: number, start = false): void {
  if (state.operationId !== id) return;
  if (start) publish({ ...state, startPending: false });
  if (ticket < accepted) return;
  if (value.operation_id !== id) throw new Error("执行回执编号与本次操作不一致，未采用。");
  if (!value.physical_running && value.state === "running") throw new Error("执行状态尚未得到一致确认。");
  accepted = ticket;
  if (!value.physical_running && slot !== null) { const held = slot; slot = null; draftLane.finish(held, false); }
  publish({ ...state, operation: value, pending: start ? state.pending : false,
    resumable: state.resumable && value.state !== "cancelled" && value.state !== "invalidated" && value.state !== "failed", error: null });
}
function failed(error: unknown, id: string, ticket: number, start = false): void {
  if (state.operationId !== id) return;
  if (start) publish({ ...state, startPending: false });
  if (ticket < accepted) return;
  publish({ ...state, pending: start ? state.pending : false,
    error: `结果尚未确认：${asRefusal(error).explanation}。只核对同一操作，不自动重放批准。` });
}
function startFailed(error: unknown, id: string, ticket: number): void {
  if (state.operationId !== id) return;
  if (ticket < accepted) { publish({ ...state, startPending: false }); return; }
  if (!isDraftRefusal(error)) { failed(error, id, ticket, true); return; }
  const refusal = asRefusal(error);
  if (slot !== null) { const held = slot; slot = null; draftLane.finish(held, false); }
  publish({ ...state, operation: { operation_id: id, state: "failed", physical_running: false, result_available: false, reason_code: refusal.reason_code },
    startPending: false, resumable: false, error: `本次批准被拒绝：${refusal.explanation}。请重新核对材料并准备，不会自动重放批准。` });
}
function metadata(cancel: boolean): Promise<void> {
  const id = state.operationId; if (id === null) return Promise.resolve();
  if (metadataWork?.id === id) return metadataWork.promise;
  const ticket = ++sequence; publish({ ...state, pending: true });
  const promise = (cancel ? cancelDraftOperation(id) : draftOperation(id))
    .then((value) => settle(value, id, ticket)).catch((error: unknown) => failed(error, id, ticket))
    .finally(() => { if (metadataWork?.promise === promise) metadataWork = null; });
  metadataWork = { id, promise }; return promise;
}

/** Window-local operation metadata only. No bodies, draft text, intent notes, previews or approvals are retained. */
export const draftOperationFlow = {
  snapshot: (): Execution => state,
  subscribe: (listener: () => void): (() => void) => { listeners.add(listener); return () => { listeners.delete(listener); }; },
  retains: (id: string | null = state.operationId): boolean => id !== null && state.operationId === id && state.resumable && state.source === getDraftSourceRevision(),
  abandon: (): void => { if (state.resumable) publish({ ...state, resumable: false }); },
  start: (approval: Approval, references?: DraftMaterialReferenceSet): boolean => {
    const held = draftLane.begin("generate"); if (held === null) return false;
    const id = crypto.randomUUID(); const ticket = ++sequence; slot = held; accepted = 0;
    const selectedReferences = references === undefined ? null : { namespace_id: references.namespace_id, target_event_id: references.target_event_id,
      event_ids: [...references.event_ids], message_count: references.message_count };
    publish({ operationId: id, operation: null, source: getDraftSourceRevision(), address: getRouteAddress(), pending: false, startPending: true, resumable: true, error: null, references: selectedReferences });
    // A hanging start can be reconciled by the same ID. Its older response cannot overwrite a newer receipt.
    void startDraft({ operation_id: id, approval }).then((value) => settle(value, id, ticket, true)).catch((error: unknown) => startFailed(error, id, ticket));
    return true;
  },
  read: (): Promise<void> => metadata(false),
  cancel: (): Promise<void> => {
    if (state.resumable) publish({ ...state, resumable: false });
    return metadata(true);
  },
};
