import { useCallback, useEffect } from "react";
import { TopBar, type View } from "@/components/TopBar";
import { Tabs, TabsContent } from "@/components/ui/tabs";
import { AnnounceProvider } from "@/lib/announce";
import { getJson, graphUrl, postAnswer, problemOf, projectParam, withProject, type DecisionsPayload, type LivePayload } from "@/lib/api";
import { useHash, usePoll } from "@/lib/hooks";
import { DecisionsView } from "@/views/Decisions";
import { LiveView, needAttention } from "@/views/Live";

const LIVE_MS = 5000;
const REST_MS = 30_000;

export function parseRoute(hash: string): { view: View; id: number | null } {
  const m = /^#\/(plan|live|decisions)(?:\/(\d+))?/.exec(hash);
  return m ? { view: m[1] as View, id: m[2] ? Number(m[2]) : null } : { view: "decisions", id: null };
}

export function App() {
  const { view, id } = parseRoute(useHash());
  const decisions = usePoll<DecisionsPayload>((signal) => getJson(withProject("api/decisions"), signal), REST_MS, "decisions");
  // Live is polled every 5 s on its own view. On Decisions it is read now and then, for the Manager panel.
  const live = usePoll<LivePayload>((signal) => getJson(withProject("api/live"), signal), view === "live" && id === null ? LIVE_MS : view === "decisions" || view === "live" ? REST_MS : null, `live-${view}`);

  // `#/live/<id>` shows one task in any state; the all-tasks poll still feeds the tab badge and the Manager panel.
  const one = usePoll<LivePayload>((signal) => getJson(withProject("api/live", { task: String(id) }), signal), LIVE_MS, `live-task-${id}`, view === "live" && id !== null);

  const project = decisions.data?.project ?? live.data?.project ?? projectParam() ?? "";

  useEffect(() => {
    if (view === "plan") window.location.replace(graphUrl(project));
  }, [view, project]);
  useEffect(() => {
    document.title = `${view === "live" ? "Live" : "Decisions"} · ${project || "Taskgraph"}`;
  }, [view, project]);

  const manager = {
    online: live.data?.manager?.online ?? decisions.data?.manager.online ?? null,
    last_drain: live.data?.manager?.last_drain ?? decisions.data?.manager.last_drain ?? null,
  };
  const workers = live.data?.manager?.workers ?? (live.data ? live.data.tasks.reduce((n, t) => n + t.sessions.filter((x) => x.status !== "ended").length, 0) : null);
  const reload = useCallback(() => decisions.reload(), [decisions]);

  return (
    <AnnounceProvider>
      <Tabs value={view} onValueChange={(v) => (window.location.hash = `#/${v}`)} className="gap-0">
      <TopBar project={project} decisions={decisions.data?.open.length ?? 0} attention={needAttention(live.data)} manager={manager} projects={decisions.data?.projects ?? problemOf(decisions.error)?.projects} store={decisions.data?.store} />
      <main className="mx-auto max-w-[1104px] px-4 pt-4 pb-[120px] min-[960px]:pt-7 max-[380px]:px-3">
        <TabsContent value={view}>
        {view === "live" ? (
          <LiveView live={id !== null ? one.data : live.data} error={id !== null ? one.error : live.error} updatedAt={id !== null ? one.updatedAt : live.updatedAt} project={project} onRetry={id !== null ? one.reload : live.reload} taskId={id} />
        ) : (
          <DecisionsView
            data={decisions.data}
            error={decisions.error}
            project={project}
            manager={manager}
            workers={workers}
            focusId={id}
            onAnswer={postAnswer}
            onReload={reload}
          />
        )}
        </TabsContent>
      </main>
      </Tabs>
    </AnnounceProvider>
  );
}
