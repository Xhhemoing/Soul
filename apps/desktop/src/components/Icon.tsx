/**
 * The shell's line icons, drawn inline: the WebView loads nothing it did not
 * ship with, and an icon font or a remote sprite would be the first thing to
 * break that.
 *
 * Every icon sits beside a text label that already says what it means, so the
 * drawing is hidden from assistive technology rather than given a name of its
 * own. Stroke, caps and size come from `.icon` in `styles.css`.
 */

export type IconName =
  | "logo"
  | "home"
  | "draft"
  | "library"
  | "import"
  | "files"
  | "collect"
  | "insights"
  | "memory"
  | "graph"
  | "profile"
  | "assistance"
  | "settings"
  | "audit"
  | "research"
  | "sun"
  | "moon";

const DRAWINGS: Readonly<Record<IconName, React.JSX.Element>> = {
  logo: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.2a4.8 4.8 0 0 1 0 9.6" />
      <circle cx="12" cy="12" r="1.4" fill="currentColor" stroke="none" />
    </>
  ),
  home: (
    <>
      <rect x="4" y="4" width="7" height="7" rx="1.5" />
      <rect x="13" y="4" width="7" height="7" rx="1.5" />
      <rect x="4" y="13" width="7" height="7" rx="1.5" />
      <rect x="13" y="13" width="7" height="7" rx="1.5" />
    </>
  ),
  draft: <path d="M4 20h4l10.5-10.5a2.1 2.1 0 0 0-3-3L5 17v3zM13.5 7.5l3 3" />,
  library: <path d="M6 3.5h8.5L18 7v13.5H6zM9 11h6M9 15h6" />,
  import: <path d="M12 4v10M8 10l4 4 4-4M4 15v4.5h16V15" />,
  files: <path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z" />,
  collect: <path d="M3 12h4l2.5-6 5 12 2.5-6h4" />,
  insights: <path d="M5 20v-8M12 20V5M19 20v-5" />,
  memory: <path d="M7 4h10v16l-5-3.5L7 20z" />,
  graph: (
    <>
      <circle cx="6" cy="12" r="2.5" />
      <circle cx="18" cy="6" r="2.5" />
      <circle cx="18" cy="18" r="2.5" />
      <path d="M8.3 10.9l7.4-3.8M8.3 13.1l7.4 3.8" />
    </>
  ),
  profile: (
    <>
      <circle cx="12" cy="8.5" r="3.5" />
      <path d="M5 20c1.2-3.6 3.8-5.5 7-5.5s5.8 1.9 7 5.5" />
    </>
  ),
  assistance: (
    <>
      <rect x="4" y="4" width="16" height="16" rx="3" />
      <path d="M8.5 12.5l2.5 2.5 4.5-5" />
    </>
  ),
  settings: (
    <>
      <path d="M4 7h10M18 7h2M4 17h4M12 17h8" />
      <circle cx="16" cy="7" r="2" />
      <circle cx="10" cy="17" r="2" />
    </>
  ),
  audit: <path d="M12 3.5l7 3v5c0 4.5-3 7.6-7 9-4-1.4-7-4.5-7-9v-5zM9 12l2 2 4-4" />,
  research: (
    <>
      <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z" />
      <circle cx="12" cy="12" r="2.8" />
    </>
  ),
  sun: (
    <>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2.5v2M12 19.5v2M4.6 4.6L6 6M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4L6 18M18 6l1.4-1.4" />
    </>
  ),
  moon: <path d="M20 14.2A8 8 0 1 1 9.8 4a6.3 6.3 0 0 0 10.2 10.2z" />,
};

export function Icon({ name }: { readonly name: IconName }): React.JSX.Element {
  return (
    <svg className="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      {DRAWINGS[name]}
    </svg>
  );
}
