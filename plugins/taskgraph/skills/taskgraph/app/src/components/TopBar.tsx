import type { ManagerState } from "@/lib/api";
import { graphUrl } from "@/lib/api";
import { s } from "@/strings";
import { Logo } from "./Icons";
import { TabsList, TabsTrigger } from "./ui/tabs";

export type View = "plan" | "live" | "decisions";

export interface TopBarProps {
  project: string;
  decisions: number;
  attention: number;
  manager: ManagerState;
}

export function TopBar({ project, decisions, attention, manager }: TopBarProps) {
  return (
    <header className="top">
      <div className="top-in">
        <div className="brand">
          <div className="logo" aria-hidden="true">
            <Logo />
          </div>
          <div className="proj">
            <b>{project}</b>
            <span>{s.app}</span>
          </div>
        </div>
        {manager.online !== null && (
          <span className="mgr" title={s.manager.title}>
            <span className={`dot${manager.online ? "" : " off"}`} aria-hidden="true" />
            {manager.online ? s.manager.online : s.manager.offline}
          </span>
        )}
        <div className="tabs-root">
          <TabsList className="tabs" aria-label={s.views}>
            <TabsTrigger value="plan" className="tab" asChild>
              <a href={graphUrl(project)}>{s.tab.plan}</a>
            </TabsTrigger>
            <TabsTrigger value="live" className="tab">
              {s.tab.live}
              {attention > 0 && (
                <span className="n amber" aria-label={s.tabBadge.live(attention)}>
                  {attention}
                </span>
              )}
            </TabsTrigger>
            <TabsTrigger value="decisions" className="tab">
              {s.tab.decisions}
              {decisions > 0 && (
                <span className="n" aria-label={s.tabBadge.decisions(decisions)}>
                  {decisions}
                </span>
              )}
            </TabsTrigger>
          </TabsList>
        </div>
      </div>
    </header>
  );
}
