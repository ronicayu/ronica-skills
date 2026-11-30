import { Waypoints } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { ManagerState } from "@/lib/api";
import { graphUrl } from "@/lib/api";
import { s } from "@/strings";
import { Dot } from "./parts";

export type View = "plan" | "live" | "decisions";

export interface TopBarProps {
  project: string;
  decisions: number;
  attention: number;
  manager: ManagerState;
}

const tab =
  "h-11 flex-none rounded-none px-3 pb-0 text-sm font-medium text-muted-foreground group-data-[orientation=horizontal]/tabs:after:bottom-0 hover:text-foreground data-[state=active]:text-foreground dark:text-muted-foreground dark:hover:text-foreground dark:data-[state=active]:text-foreground";
const count = "h-5 min-w-5 rounded-full px-1.5 text-[11px] font-bold text-on-alert";

export function TopBar({ project, decisions, attention, manager }: TopBarProps) {
  return (
    <header className="sticky top-0 z-20 border-b bg-background/85 backdrop-blur-[14px] backdrop-saturate-[1.4]">
      <div className="mx-auto grid max-w-[1104px] grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-2 px-4 pt-2.5">
        <div className="flex min-w-0 items-center gap-2.5">
          <div className="grid size-7 flex-none place-items-center rounded-lg bg-foreground text-background" aria-hidden="true">
            <Waypoints className="size-4" />
          </div>
          <div className="flex min-w-0 flex-col leading-[1.2]">
            <b className="truncate text-sm font-semibold">{project}</b>
            <span className="truncate text-xs text-muted-foreground">{s.app}</span>
          </div>
        </div>
        {manager.online !== null && (
          <Badge variant="outline" className="h-auto gap-1.5 bg-card px-2.5 py-1 font-normal text-muted-foreground" title={s.manager.title}>
            <Dot on={manager.online} />
            {manager.online ? s.manager.online : s.manager.offline}
          </Badge>
        )}
        <TabsList variant="line" className="col-span-full -mx-1 mt-0.5 h-auto w-auto group-data-[orientation=horizontal]/tabs:h-auto justify-start gap-1 p-0" aria-label={s.views}>
          <TabsTrigger value="plan" className={tab} asChild>
            <a href={graphUrl(project)}>{s.tab.plan}</a>
          </TabsTrigger>
          <TabsTrigger value="live" className={tab}>
            {s.tab.live}
            {attention > 0 && (
              <Badge className={`${count} bg-soon`} aria-label={s.tabBadge.live(attention)}>
                {attention}
              </Badge>
            )}
          </TabsTrigger>
          <TabsTrigger value="decisions" className={tab}>
            {s.tab.decisions}
            {decisions > 0 && (
              <Badge className={`${count} bg-urgent`} aria-label={s.tabBadge.decisions(decisions)}>
                {decisions}
              </Badge>
            )}
          </TabsTrigger>
        </TabsList>
      </div>
    </header>
  );
}
