export interface DraftLibraryTarget { readonly namespace_id: string; readonly conversation_ref: string; readonly event_id: string }
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** A navigation hint only. Native reads and the explicit preview still validate the scope. */
export function draftLibraryTarget(hash: string): DraftLibraryTarget | null {
  if (!hash.startsWith("#/draft?")) return null;
  const params = new URLSearchParams(hash.slice("#/draft?".length));
  if ([...params.keys()].some((key) => !["namespace", "conversation", "event"].includes(key))
    || ["namespace", "conversation", "event"].some((key) => params.getAll(key).length !== 1)) return null;
  const namespace_id = params.get("namespace")!; const conversation_ref = params.get("conversation")!; const event_id = params.get("event")!;
  return UUID.test(namespace_id) && UUID.test(event_id) && conversation_ref.trim() !== "" && conversation_ref.length <= 512
    ? { namespace_id, conversation_ref, event_id } : null;
}
