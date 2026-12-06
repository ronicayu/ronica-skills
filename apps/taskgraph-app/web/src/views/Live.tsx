import { useMemo } from "react";
import { Info, Lock, TriangleAlert } from "lucide-react";
import { Banner, Dot, EmptyState, Rail, RailPanel, Stat, btnOutline, gridClass, headClass, titleClass } from "@/components/parts";
import { SessionPanel, termEmpty } from "@/components/SessionPanel";
import { StatusBadge } from "@/components/StatusBadge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardTitle } from "@/components/ui/card";
import type { LivePayload, LiveTask, Session } from "@/lib/api";
import { useNow } from "@/lib/hooks";
import { problemText } from "@/lib/problem";
import { ago, hhmm } from "@/lib/time";
import { s } from "@/strings";

const NEEDS = new Set(["waiting_prompt", "stuck", "quiet"]);

function rank(session: Session): number {
  return NEEDS.has(session.status) ? 0 : session.status === "busy" ? 1 : 2;
}

export function taskRank(task: LiveTask): number {
  return task.sessions.length ? Math.min(...task.sessions.map(rank)) : 3;
}

export function sortTasks(tasks: LiveTask[]): LiveTask[] {
  return [...tasks].sort((a, b) => taskRank(a) - taskRank(b) || a.id - b.id);
}

export function needAttention(live: LivePayload | null): number {
  return live ? live.tasks.reduce((n, t) => n + t.sessions.filter((x) => NEEDS.has(x.status)).length, 0) : 0;
}

function WaitBox({ session }: { session: Session }) {
  const text = session.waiting_for ?? "";
  const at = text.indexOf(": ");
  const tool = at > 0 ? text.slice(0, at) : null;
  return (
    <Alert role="note" className="mx-4 mb-3 w-auto border-transparent bg-soon-soft px-3 py-2.5 text-foreground [&>svg]:text-soon [&>svg]:size-4">
      <Lock />
      <AlertDescription className="block text-sm text-foreground">
        {tool ? (
          <>
            <b>{tool}</b> {s.live.wantsTo} <code className="font-mono text-[13px] [overflow-wrap:anywhere]">{text.slice(at + 2)}</code>
          </>
        ) : (
          <code className="font-mono text-[13px] [overflow-wrap:anywhere]">{text}</code>
        )}
        <div className="text-xs text-muted-foreground">{s.live.answerInTerminal}</div>
      </AlertDescription>
    </Alert>
  );
}

function LiveCard({ task, now }: { task: LiveTask; now: number }) {
  const latest = Math.max(0, ...task.sessions.filter((x) => x.proof).map((x) => x.attempt ?? 0));
  const first = task.sessions[0];
  const sub = [
    task.attempt ? s.live.attempt(task.attempt) : null,
    first ? [first.role, first.name].filter(Boolean).join(" ") : null,
    first?.model ?? null,
    first?.started_at ? s.live.started(hhmm(first.started_at)) : null,
  ].filter(Boolean);
  const id = `t${task.id}`;
  return (
    <Card className="gap-0 overflow-hidden py-0 shadow-(--shadow)" aria-labelledby={id} data-task={task.id}>
      <CardHeader className="flex flex-wrap items-start justify-between gap-2.5 px-4 py-3.5">
        <CardTitle className="min-w-0 text-base leading-[22px] [overflow-wrap:anywhere]" id={id}>
          #{task.id} {task.title}
          {sub.length > 0 && (
            <small className="block text-xs font-medium text-muted-foreground" lang="en">
              {sub.join(" · ")}
            </small>
          )}
        </CardTitle>
        <div className="flex flex-wrap gap-1.5">
          {task.sessions.map((session) => (
            <StatusBadge key={session.id} session={session} now={now} />
          ))}
        </div>
      </CardHeader>
      {task.sessions.filter((x) => x.status === "waiting_prompt" && x.waiting_for).map((x) => <WaitBox key={x.id} session={x} />)}
      {task.sessions.filter((x) => x.detail).map((x) => (
        <p key={x.id} className="mx-4 mb-3 text-xs text-muted-foreground">
          {x.detail}
        </p>
      ))}
      {task.sessions.length === 0 ? (
        <div className={termEmpty}>{s.live.noSessions}</div>
      ) : (
        task.sessions.map((session) => <SessionPanel key={session.id} session={session} taskId={task.id} now={now} showProof={(session.attempt ?? 0) === latest} />)
      )}
    </Card>
  );
}

export interface LiveViewProps {
  live: LivePayload | null;
  error: Error | null;
  updatedAt: number | null;
  project: string;
  onRetry: () => void;
  taskId?: number | null;
}

export function LiveView({ live, error, updatedAt, project, onRetry, taskId = null }: LiveViewProps) {
  const now = useNow(1000);
  const tasks = useMemo(() => sortTasks(live?.tasks ?? []), [live]);
  const sessions = tasks.flatMap((t) => t.sessions);
  const count = (...names: string[]) => sessions.filter((x) => names.includes(x.status)).length;
  const updated = updatedAt ? ago(new Date(updatedAt).toISOString(), now) : "";

  return (
    <section aria-labelledby="live-title">
      <div className={gridClass}>
        <div>
          <div className={headClass}>
            <div>
              <h1 id="live-title" className={titleClass}>
                {s.live.title}
              </h1>
              <p className="mt-0.5 text-sm text-muted-foreground">
                {taskId !== null ? (
                  <>
                    {s.live.oneTask(taskId)} · <a href="#/live" className="underline">{s.live.back}</a>
                  </>
                ) : live ? s.live.sub(tasks.length, updated) : s.common.loading}
              </p>
            </div>
            <span className="flex items-center gap-2 text-xs text-muted-foreground">
              <Dot />
              {s.live.polling}
            </span>
          </div>

          {error && (
            <Banner kind="bad" role="alert" icon={<TriangleAlert />}>
              <span>{problemText(error) ?? s.error.server}</span>
              <Button variant="outline" className={`${btnOutline} ml-auto h-9`} onClick={onRetry}>
                {s.common.retry}
              </Button>
            </Banner>
          )}
          {live?.provider === "none" && (
            <Banner kind="warn" role="status" icon={<Info />}>
              <span>
                <b>{s.live.none(project)}</b> {s.live.noneBody}
              </span>
            </Banner>
          )}
          {live?.provider === "failed" && (
            <Banner kind="bad" role="alert" icon={<TriangleAlert />}>
              <span>{live.error}</span>
            </Banner>
          )}

          {live && tasks.length === 0 ? (
            taskId !== null ? <EmptyState title={s.live.notFound(taskId)}>{s.live.noSessions}</EmptyState> : <EmptyState title={s.live.noTasks}>{s.live.noTasksBody}</EmptyState>
          ) : (
            <div className="flex flex-col gap-3.5">
              {tasks.map((task) => (
                <LiveCard key={task.id} task={task} now={now} />
              ))}
            </div>
          )}
        </div>
        <Rail label={s.rail.sessions}>
          <RailPanel title={s.rail.sessions}>
            <Stat swatch="bg-soon" label={s.rail.waitingPrompt} value={count("waiting_prompt")} />
            <Stat swatch="bg-violet" label={s.rail.waitingAnswer} value={count("waiting_answer")} />
            <Stat swatch="bg-ok" label={s.rail.working} value={count("busy")} />
            <Stat swatch="bg-urgent" label={s.rail.stuck} value={count("stuck", "quiet")} />
          </RailPanel>
        </Rail>
      </div>
    </section>
  );
}
