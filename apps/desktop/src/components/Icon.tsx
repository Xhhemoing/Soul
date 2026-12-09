/**
 * The shell's duotone line icons, drawn inline: the WebView loads nothing it
 * did not ship with, and an icon font or a remote sprite would be the first
 * thing to break that.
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
      <circle cx="12" cy="12" r="8.5" fill="currentColor" fillOpacity="0.16" />
      <path d="M12 6.8a5.2 5.2 0 0 1 0 10.4" />
      <circle cx="12" cy="12" r="1.8" fill="currentColor" stroke="none" />
    </>
  ),
  home: (
    <>
      <rect x="3.5" y="3.5" width="7.2" height="7.2" rx="2" fill="currentColor" fillOpacity="0.2" />
      <rect x="13.3" y="3.5" width="7.2" height="7.2" rx="2" />
      <rect x="3.5" y="13.3" width="7.2" height="7.2" rx="2" />
      <rect x="13.3" y="13.3" width="7.2" height="7.2" rx="2" fill="currentColor" fillOpacity="0.2" />
    </>
  ),
  draft: (
    <>
      <path
        d="M16.2 4.2a2.3 2.3 0 0 1 3.3 3.3L9.3 17.7l-4.5 1.2 1.2-4.5L16.2 4.2Z"
        fill="currentColor"
        fillOpacity="0.18"
      />
      <path d="M14.2 6.2l3.4 3.4" />
    </>
  ),
  library: (
    <>
      <path
        d="M5.5 4.5A1.5 1.5 0 0 1 7 3h7.5L19 7.5V19.5A1.5 1.5 0 0 1 17.5 21H7a1.5 1.5 0 0 1-1.5-1.5V4.5Z"
        fill="currentColor"
        fillOpacity="0.16"
      />
      <path d="M14 3.2V8h4.8M9 12h6M9 15.8h4.5" />
    </>
  ),
  import: (
    <>
      <rect x="4" y="14.5" width="16" height="5.5" rx="2" fill="currentColor" fillOpacity="0.18" />
      <path d="M12 3.8v10.2M8.3 10.5L12 14.2l3.7-3.7" />
    </>
  ),
  files: (
    <>
      <path
        d="M3.5 7a2 2 0 0 1 2-2h4.2l2 2h6.8a2 2 0 0 1 2 2v8.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2V7Z"
        fill="currentColor"
        fillOpacity="0.18"
      />
      <path d="M3.5 10.5h17" />
    </>
  ),
  collect: (
    <>
      <circle cx="12" cy="12" r="8.5" fill="currentColor" fillOpacity="0.14" stroke="none" />
      <path d="M3 12h4l2.4-5.5 4.8 11 2.4-5.5H21" />
    </>
  ),
  insights: (
    <>
      <rect x="4.2" y="12.5" width="3.6" height="7.5" rx="1.2" fill="currentColor" fillOpacity="0.18" />
      <rect x="10.2" y="5" width="3.6" height="15" rx="1.2" fill="currentColor" fillOpacity="0.22" />
      <rect x="16.2" y="9.5" width="3.6" height="10.5" rx="1.2" fill="currentColor" fillOpacity="0.18" />
    </>
  ),
  memory: (
    <>
      <path
        d="M6.5 4.5A1.8 1.8 0 0 1 8.3 2.7h7.4a1.8 1.8 0 0 1 1.8 1.8v16l-5.5-3.6-5.5 3.6v-16Z"
        fill="currentColor"
        fillOpacity="0.18"
      />
      <path d="M9.5 7.5h5" />
    </>
  ),
  graph: (
    <>
      <circle cx="5.8" cy="12" r="2.6" fill="currentColor" fillOpacity="0.22" />
      <circle cx="18.2" cy="6.2" r="2.6" fill="currentColor" fillOpacity="0.22" />
      <circle cx="18.2" cy="17.8" r="2.6" fill="currentColor" fillOpacity="0.22" />
      <path d="M8.2 10.9l7.5-3.6M8.2 13.1l7.5 3.6" />
    </>
  ),
  profile: (
    <>
      <circle cx="12" cy="8.2" r="3.6" fill="currentColor" fillOpacity="0.2" />
      <path
        d="M5 19.8c1.2-3.4 3.7-5.3 7-5.3s5.8 1.9 7 5.3"
        fill="currentColor"
        fillOpacity="0.14"
      />
    </>
  ),
  assistance: (
    <>
      <rect x="4" y="4" width="16" height="16" rx="4" fill="currentColor" fillOpacity="0.18" />
      <path d="M8.5 12.2l2.4 2.4 4.8-5" />
    </>
  ),
  settings: (
    <>
      <path d="M4 7.5h9.5M18.5 7.5H20M4 16.5h4M13 16.5h7" />
      <circle cx="16" cy="7.5" r="2.3" fill="currentColor" fillOpacity="0.22" />
      <circle cx="10.5" cy="16.5" r="2.3" fill="currentColor" fillOpacity="0.22" />
    </>
  ),
  audit: (
    <>
      <path
        d="M12 3.2l7.2 3v5.1c0 4.6-3.1 7.8-7.2 9.4-4.1-1.6-7.2-4.8-7.2-9.4V6.2l7.2-3Z"
        fill="currentColor"
        fillOpacity="0.18"
      />
      <path d="M9 12.2l2.1 2.1 4.1-4.3" />
    </>
  ),
  research: (
    <>
      <path
        d="M2.6 12S6.2 5.8 12 5.8 21.4 12 21.4 12 17.8 18.2 12 18.2 2.6 12 2.6 12Z"
        fill="currentColor"
        fillOpacity="0.14"
      />
      <circle cx="12" cy="12" r="2.8" fill="currentColor" fillOpacity="0.24" />
    </>
  ),
  sun: (
    <>
      <circle cx="12" cy="12" r="4.2" fill="currentColor" fillOpacity="0.22" />
      <path d="M12 2.8v2M12 19.2v2M4.8 4.8l1.4 1.4M17.8 17.8l1.4 1.4M2.8 12h2M19.2 12h2M4.8 19.2l1.4-1.4M17.8 6.2l1.4-1.4" />
    </>
  ),
  moon: (
    <path
      d="M19.8 14.3A7.8 7.8 0 1 1 9.7 4.2a6.2 6.2 0 0 0 10.1 10.1Z"
      fill="currentColor"
      fillOpacity="0.2"
    />
  ),
};

export function Icon({ name }: { readonly name: IconName }): React.JSX.Element {
  return (
    <svg className="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      {DRAWINGS[name]}
    </svg>
  );
}
