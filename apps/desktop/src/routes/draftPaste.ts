let pendingPaste: { readonly text: string } | null = null;
const listeners = new Set<() => void>();

function clearWhenLeaving(event: HashChangeEvent): void {
  const leftDraft = event.oldURL && new URL(event.oldURL).hash === "#/draft"
    && new URL(event.newURL).hash !== "#/draft";
  if (leftDraft || window.location.hash !== "#/draft") clearDraftPaste();
}

export function openDraftFromPaste(text: string): void {
  pendingPaste = { text };
  window.location.hash = "#/draft";
  window.addEventListener("hashchange", clearWhenLeaving);
  for (const listener of listeners) listener();
}

export function readDraftPaste(): typeof pendingPaste {
  return window.location.hash === "#/draft" ? pendingPaste : null;
}

export function clearDraftPaste(): void {
  pendingPaste = null;
  window.removeEventListener("hashchange", clearWhenLeaving);
}

export function takeDraftPaste(): typeof pendingPaste {
  const paste = readDraftPaste();
  clearDraftPaste();
  return paste;
}

export function subscribeDraftPaste(listener: () => void): () => void {
  listeners.add(listener);
  if (readDraftPaste() !== null) listener();
  return () => { listeners.delete(listener); };
}
