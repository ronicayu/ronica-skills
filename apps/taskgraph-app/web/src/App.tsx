import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FolderIcon, LayersIcon, TriangleAlertIcon } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { Link } from "@/components/Link";
import { Notice } from "@/components/notice";
import { ThemeMenu } from "@/components/theme-menu";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/registry-button";
import { AnnounceProvider } from "@/lib/announce";
import { apiPath, getJson, postAnswer, type DecisionsPayload, type LivePayload, type ProjectInfo } from "@/lib/api";
import { usePoll, usePollMany } from "@/lib/hooks";
import { needLook } from "@/lib/live";
import { problemText } from "@/lib/problem";
import { follow, href, useRoute, type View } from "@/lib/route";
import { savedMode, setMode, type Mode } from "@/lib/theme";
import { s } from "@/strings";
import { DecisionsView } from "@/views/Decisions";
import { LiveView } from "@/views/Live";
import { PlanView } from "@/views/Plan";
import { SettingsView } from "@/views/Settings";

const LIVE_MS = 5000;
const LIVE_ALL_MS = 15_000;
const REST_MS = 30_000;
const NONE: string[] = [];
// Plan and the two columns of Decisions fill the window below the header and scroll inside it.
const FRAME: Record<View, string> = {
  plan: "-m-4 flex h-[calc(100svh-var(--app-shell-header,3.5rem))] flex-col md:-m-6",
  decisions: "-m-4 flex flex-col md:-m-6 lg:h-[calc(100svh-var(--app-shell-header,3.5rem))]",
  live: "",
  settings: "",
};

export function App() {
  const { project, view, id } = useRoute();
  const all = project === null;
  const [mode, showMode] = useState<Mode>(savedMode);

  const projects = usePoll<ProjectInfo[]>((signal) => getJson("api/projects", signal), REST_MS, "projects");
  const listed = projects.data;
  const names = useMemo(() => (listed ?? []).map((p) => p.name).join("\n"), [listed]);
  const readable = useMemo(() => (names ? names.split("\n") : NONE), [names]);
  const decisions = usePollMany<DecisionsPayload>(readable, (name, signal) => getJson(apiPath("decisions", name), signal), REST_MS, "decisions");

  // Live asks the session provider of each project, so it reads all of them less often, and only the one on screen every 5 s.
  const watched = useMemo(() => (all ? readable : project && readable.includes(project) ? [project] : NONE), [all, project, readable]);
  const live = usePollMany<LivePayload>(watched, (name, signal) => getJson(apiPath("live", name), signal), view === "live" ? (all ? LIVE_ALL_MS : LIVE_MS) : REST_MS, `live-${view}`);

  const openOf = (name: string) => decisions.data[name]?.open.length ?? 0;
  const scope = all ? readable : watched;
  const open = scope.reduce((n, name) => n + openOf(name), 0);
  const total = readable.reduce((n, name) => n + openOf(name), 0);
  const look = scope.reduce((n, name) => n + needLook(live.data[name]?.tasks ?? []), 0);

  useEffect(() => {
    document.title = `${open ? `(${open}) ` : ""}${s.tab[view]} · ${project ?? s.app}`;
  }, [open, view, project]);

  const { reload } = decisions;
  const nav = useRef<HTMLElement>(null);
  useEffect(() => {
    void nav.current?.querySelector("[aria-current=page]")?.scrollIntoView?.({ block: "nearest", inline: "nearest" }); // the tabs scroll when they do not fit
  }, [view, project, look, open]);
  const answer = useCallback(postAnswer, []);
  const tabs: [View, string, number, string][] = [
    ...(all ? [] : [["plan", s.tab.plan, 0, ""] as [View, string, number, string]]),
    ["live", s.tab.live, look, s.tabBadge.live(look)],
    ["decisions", s.tab.decisions, open, s.tabBadge.decisions(open)],
    ...(all ? [] : [["settings", s.tab.settings, 0, ""] as [View, string, number, string]]),
  ];

  const mine = project ? decisions.data[project] : undefined;
  const online = (project && live.data[project]?.manager?.online) ?? mine?.manager.online ?? null;
  const failures = scope.flatMap((name) => {
    const error = decisions.errors[name] ?? live.errors[name];
    return error ? [{ name, text: problemText(error) ?? s.error.server }] : [];
  });
  // One cause can stop every project, such as an old Taskgraph: say it once.
  const causes = [...new Set(failures.map((f) => f.text))].map((text) => ({ text, names: failures.filter((f) => f.text === text).map((f) => f.name) }));
  const waits = ({ data, errors }: { data: object; errors: object }) => (listed ? scope.some((name) => !(name in data) && !(name in errors)) : !projects.error);
  const unknown = project !== null && listed !== null && !listed.some((p) => p.name === project);
  const updating = decisions.updating || live.updating;
  const login = scope.map((name) => decisions.data[name]?.local_login).find(Boolean) ?? null;
  const count = (n: number) => (n ? String(n) : undefined);

  return (
    <AnnounceProvider>
      <AppShell
        brand={s.app}
        labels={{ skipToContent: s.frame.skip, navigation: s.frame.projects, toggleSidebar: s.frame.sidebar, openMenu: s.frame.open, closeMenu: s.frame.close }}
        renderLink={({ onClick, children, ...link }) => (
          <a
            {...link}
            onClick={(event) => {
              onClick?.();
              follow(event);
            }}
          >
            {children}
          </a>
        )}
        navigation={[
          { links: [{ label: s.frame.all, href: href({ project: null, view: view === "plan" || view === "settings" ? "decisions" : view }), icon: <LayersIcon />, current: all, count: count(total) }] },
          {
            label: s.frame.projects,
            links: (listed ?? []).map((p) => ({
              label: p.error ? `${p.name} · ${s.project.unreadable}` : p.backend === "github" ? s.project.onGithub(p.name) : p.name,
              href: href({ project: p.name, view }),
              icon: p.error ? <TriangleAlertIcon /> : <FolderIcon />,
              current: p.name === project,
              count: count(openOf(p.name)),
            })),
          },
        ]}
        sidebarFooter={
          online === null ? undefined : (
            <span className="flex items-center gap-2 text-xs text-muted-foreground" title={s.manager.title}>
              <span aria-hidden className={`size-2 rounded-full ${online ? "bg-success" : "bg-input"}`} />
              {online ? s.manager.online : s.manager.offline}
            </span>
          )
        }
        header={
          <div className="flex flex-wrap items-center gap-x-4">
            <span className="py-1 font-semibold">{project ?? s.frame.all}</span>
            {mine?.store.stale && (
              <Badge variant="outline" title={s.project.staleTitle(mine.store.error ?? "")}>
                {s.project.stale}
              </Badge>
            )}
            <nav ref={nav} aria-label={s.frame.views} className="-my-1.5 flex max-md:-mx-1.5 max-md:max-w-[calc(100%+0.75rem)] max-md:overflow-x-auto max-md:[scrollbar-width:none]">
              {tabs.map(([key, label, n, say]) => (
                <Link
                  key={key}
                  to={{ project, view: key }}
                  aria-current={view === key ? "page" : undefined}
                  className="relative flex h-13 shrink-0 items-center gap-1.5 px-3 whitespace-nowrap text-muted-foreground after:absolute after:inset-x-3 after:bottom-0 hover:text-foreground focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus-ring aria-[current=page]:text-foreground aria-[current=page]:after:border-b-2 aria-[current=page]:after:border-mark max-md:h-11 max-md:gap-1 max-md:px-1.5 max-md:after:inset-x-1.5"
                >
                  {label}
                  {n > 0 && (
                    <span className="rounded-full bg-warning-subtle px-1.5 text-xs max-md:px-1 font-semibold text-warning">
                      <span aria-hidden>{n}</span>
                      <span className="sr-only">{say}</span>
                    </span>
                  )}
                </Link>
              ))}
            </nav>
          </div>
        }
        actions={
          <>
            <span role="status" className="text-xs text-muted-foreground">{updating && s.common.updating}</span>
            <ThemeMenu
              label={s.frame.appearance}
              mode={{
                label: s.frame.mode,
                value: mode,
                options: [
                  { value: "light", label: s.frame.light },
                  { value: "dark", label: s.frame.dark },
                  { value: "system", label: s.frame.system },
                ],
                onValueChange: (next) => {
                  setMode(next);
                  showMode(next);
                },
              }}
            />
          </>
        }
      >
        <div className={FRAME[view]}>
          {(projects.error || unknown || causes.length > 0) && (
            <div className={`flex flex-col gap-2 ${FRAME[view] === "" ? "mb-4" : "p-4 md:px-6"}`}>
              {projects.error && (
                <Notice tone="error" role="alert" title={problemText(projects.error) ?? (listed ? s.error.server : s.error.projects)} actions={<Button variant="outline" size="sm" onClick={projects.reload}>{s.common.retry}</Button>} />
              )}
              {unknown && <Notice tone="error" role="alert" title={s.project.unknown(project)} />}
              {!projects.error &&
                causes.map(({ text, names: at }) => (
                  <Notice key={text} tone="error" role="alert" title={text} description={all ? at.join(", ") : undefined} actions={<Button variant="outline" size="sm" onClick={() => { reload(); live.reload(); }}>{s.common.retry}</Button>} />
                ))}
            </div>
          )}
          {unknown ? null : view === "plan" ? (
            <PlanView key={project} project={project} projects={readable} picked={id} decisions={mine?.open ?? []} answered={(mine?.history ?? []).map((h) => h.id).join(",")} />
          ) : view === "settings" ? (
            <SettingsView key={project} project={project} />
          ) : view === "live" ? (
            <LiveView key={project} project={project} live={live.data} loading={waits(live)} names={scope} taskId={id} />
          ) : (
            <DecisionsView key={project} project={project} data={decisions.data} loading={waits(decisions)} updating={decisions.updating} names={scope} picked={id} login={login} onAnswer={answer} onReload={reload} />
          )}
        </div>
      </AppShell>
    </AnnounceProvider>
  );
}
