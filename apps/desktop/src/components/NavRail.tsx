/** The left-hand rail. Links only; every route decides its own contents. */

import { ROUTES, type RouteDefinition } from "../router";
import { useId, useState } from "react";
import { Icon } from "./Icon";

const GROUPS = [
  { title: "工作台", routes: ["draft", "home"] },
  { title: "资料库", routes: ["library", "import", "files", "collect", "insights"] },
  { title: "记忆与人物", routes: ["memory", "graph", "profile"] },
  { title: "事项与提醒", routes: ["assistance"] },
  { title: "设置与权限", routes: ["settings", "audit", "research"] },
] as const;

export interface NavRailProps {
  readonly current: RouteDefinition;
}

export function NavRail({ current }: NavRailProps): React.JSX.Element {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme === "light" ? "light" : "dark");
  const [expanded, setExpanded] = useState(false); const menuId = useId();
  return (
    <nav className="rail" aria-label="主导航">
      <p className="wordmark"><Icon name="logo" />Soul</p>
      <span className="rail-current">{current.title}</span>
      <button type="button" className="theme-toggle" aria-label={`切换为${theme === "dark" ? "浅" : "深"}色主题`} title={`切换为${theme === "dark" ? "浅" : "深"}色主题`} onClick={() => {
        const next = theme === "dark" ? "light" : "dark";
        document.documentElement.dataset.theme = next; setTheme(next);
      }}><Icon name={theme === "dark" ? "sun" : "moon"} /></button>
      <button type="button" className="nav-toggle" aria-controls={menuId} aria-expanded={expanded} aria-label={expanded ? "收起工作区导航" : "展开工作区导航"} onClick={() => setExpanded(!expanded)}>{expanded ? "收起" : "导航"}</button>
      <div id={menuId} className="nav-groups" data-open={expanded} onClick={(event) => { if ((event.target as HTMLElement).closest("a")) setExpanded(false); }}>
      {GROUPS.map((group) => <div role="group" aria-label={group.title} key={group.title} className="nav-group">
      <p className="nav-group-title">{group.title}</p>
      <ul>
        {group.routes.map((id) => ROUTES.find((route) => route.id === id)!).map((route) => (
          <li key={route.id}>
            <a
              href={`#${route.path}`}
              aria-current={route.id === current.id ? "page" : undefined}
              className={route.ownedBy === null ? "" : "muted"}
            >
              <Icon name={route.icon} />
              {route.title}
            </a>
          </li>
        ))}
      </ul>
      </div>)}
      </div>
    </nav>
  );
}
