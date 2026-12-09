import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";

/** Panels stay mounted when a narrow-window drawer closes; task state stays with its owner. */
export function WorkspaceLayout({ sources, context, children }: {
  readonly sources: ReactNode; readonly context: ReactNode; readonly children: ReactNode;
}): React.JSX.Element {
  const [open, setOpen] = useState<"sources" | "context" | null>(null);
  const sourcesButton = useRef<HTMLButtonElement>(null);
  const contextButton = useRef<HTMLButtonElement>(null);
  const id = useId();
  const close = useCallback((): void => {
    (open === "sources" ? sourcesButton : contextButton).current?.focus(); setOpen(null);
  }, [open]);
  useEffect(() => {
    if (open === null) return;
    const escape = (event: KeyboardEvent): void => {
      if (event.key !== "Escape" || event.isComposing) return;
      event.preventDefault();
      event.stopPropagation();
      close();
    };
    window.addEventListener("keydown", escape, true);
    return () => { window.removeEventListener("keydown", escape, true); };
  }, [close, open]);
  return <div className="workspace">
    <div className="workspace-tools">
      <button type="button" ref={sourcesButton} aria-expanded={open === "sources"} aria-controls={`${id}-sources`} onClick={() => setOpen(open === "sources" ? null : "sources")}>来源与会话</button>
      <button type="button" ref={contextButton} aria-expanded={open === "context"} aria-controls={`${id}-context`} onClick={() => setOpen(open === "context" ? null : "context")}>本次依据</button>
    </div>
    {open === null ? null : <button type="button" className="workspace-backdrop" aria-label="关闭工作区抽屉" tabIndex={-1} onClick={close} />}
    <aside id={`${id}-sources`} className="workspace-sources" data-open={open === "sources"} aria-label="来源与会话">
      <button type="button" className="drawer-close" onClick={close}>关闭来源与会话</button>{sources}
    </aside>
    <div className="workspace-main">{children}</div>
    <aside id={`${id}-context`} className="workspace-context" data-open={open === "context"} aria-label="本次依据">
      <button type="button" className="drawer-close" onClick={close}>关闭本次依据</button>{context}
    </aside>
  </div>;
}
