import { useId, useLayoutEffect, useState } from "react";
import { ROUTES, type RouteDefinition, type RouteId } from "../router";
import { Icon } from "./Icon";

const PRIMARY_ROUTES: readonly RouteId[] = ["draft", "home", "library", "graph", "profile"];
const THEME_KEY = "soul-theme";
const TOOL_ROUTES: readonly RouteId[] = [
  "import", "files", "collect", "insights", "memory", "assistance", "research", "audit", "settings",
];

export interface NavRailProps {
  readonly current: RouteDefinition;
}

export function NavRail({ current }: NavRailProps): React.JSX.Element {
  const [theme, setTheme] = useState(() => {
    const saved = localStorage.getItem(THEME_KEY) ?? document.documentElement.dataset.theme;
    return saved === "light" ? "light" : "dark";
  });
  useLayoutEffect(() => { document.documentElement.dataset.theme = theme; }, [theme]);
  const [expanded, setExpanded] = useState(false);
  const menuId = useId();
  const toolsId = useId();
  const toolsToggleId = useId();
  const [tools, setTools] = useState(() => ({ route: current.id, expanded: TOOL_ROUTES.includes(current.id) }));
  const toolsExpanded = tools.route === current.id ? tools.expanded : TOOL_ROUTES.includes(current.id);
  if (tools.route !== current.id) setTools({ route: current.id, expanded: toolsExpanded });

  const renderLinks = (ids: readonly RouteId[]): React.JSX.Element[] =>
    ids.map((id) => ROUTES.find((route) => route.id === id)!).map((route) => (
      <li key={route.id}>
        <a
          href={`#${route.path}`}
          aria-current={route.id === current.id ? "page" : undefined}
          className={route.ownedBy === null ? "" : "muted"}
          onClick={() => setExpanded(false)}
        >
          <Icon name={route.icon} />
          {route.title}
        </a>
      </li>
    ));

  return (
    <nav className="rail" aria-label="主导航">
      <p className="wordmark"><Icon name="logo" />Soul</p>
      <span className="rail-current">{current.title}</span>
      <button type="button" className="theme-toggle" aria-label={`切换为${theme === "dark" ? "浅" : "深"}色主题`} title={`切换为${theme === "dark" ? "浅" : "深"}色主题`} onClick={() => {
        const next = theme === "dark" ? "light" : "dark";
        localStorage.setItem(THEME_KEY, next);
        setTheme(next);
      }}><Icon name={theme === "dark" ? "sun" : "moon"} /></button>
      <button type="button" className="nav-toggle" aria-controls={menuId} aria-expanded={expanded} aria-label={expanded ? "收起工作区导航" : "展开工作区导航"} onClick={() => setExpanded(!expanded)}>{expanded ? "收起" : "导航"}</button>
      <div id={menuId} className="nav-groups" data-open={expanded}>
        <ul aria-label="常用入口">{renderLinks(PRIMARY_ROUTES)}</ul>
        <div className="nav-tools">
          <button
            id={toolsToggleId}
            type="button"
            className="nav-tools-toggle"
            aria-controls={toolsId}
            aria-expanded={toolsExpanded}
            onClick={() => setTools({ route: current.id, expanded: !toolsExpanded })}
          >
            更多工具
          </button>
          <ul id={toolsId} aria-labelledby={toolsToggleId} hidden={!toolsExpanded}>{renderLinks(TOOL_ROUTES)}</ul>
        </div>
      </div>
    </nav>
  );
}
