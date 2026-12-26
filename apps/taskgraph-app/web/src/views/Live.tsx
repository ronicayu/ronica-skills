import { useState } from "react";
import { ArrowLeftIcon, CheckIcon, ChevronRightIcon, CircleDotIcon, CircleIcon, MoonIcon, TriangleAlertIcon } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { Link } from "@/components/Link";
import { Notice } from "@/components/notice";
import { ProofBlock, SessionPanel } from "@/components/SessionPanel";
import { Button } from "@/components/ui/registry-button";
import { apiPath, getJson, type LivePayload, type LiveTask } from "@/lib/api";
import { useNow, usePoll } from "@/lib/hooks";
import { current, stateOf, type Group, type Step, type TaskState } from "@/lib/live";
import { problemText } from "@/lib/problem";
import { ago } from "@/lib/time";
import { s } from "@/strings";

const GROUPS: { key: Group; title: string; note: string }[] = [
  { key: "look", title: s.live.look, note: s.live.lookNote },
  { key: "working", title: s.live.working, note: "" },
  { key: "next", title: s.live.next, note: s.live.nextNote },
];

const PILL: Record<Group, string> = { look: "bg-warning-subtle text-warning", working: "bg-success-subtle text-success", next: "bg-secondary text-secondary-foreground" };

interface Row {
  project: string;
  task: LiveTask;
  state: TaskState;
}

export function rowsOf(live: Record<string, LivePayload>, names: string[]): Row[] {
  return names
    .filter((name) => live[name]?.provider === "ok")
    .flatMap((project) => live[project].tasks.map((task) => ({ project, task, state: stateOf(task) })))
    .sort((a, b) => a.project.localeCompare(b.project) || a.task.id - b.task.id);
}

function Steps({ step }: { step: Step }) {
  return (
    <ol aria-label={s.live.stepsLabel} className="flex items-center gap-1.5 text-xs text-muted-foreground">
      {s.live.steps.map((name, n) => {
        const Icon = n < step ? CheckIcon : n === step ? CircleDotIcon : CircleIcon;
        return (
          <li key={name} aria-current={n === step ? "step" : undefined} className={`flex items-center gap-1 ${n === step ? "font-medium text-foreground" : ""}`}>
            <Icon aria-hidden className={`size-3 ${n < step ? "text-success" : ""}`} />
            {name}
          </li>
        );
      })}
    </ol>
  );
}

function TaskRow({ row: { project, task, state }, all, now, defaultOpen }: { row: Row; all: boolean; now: number; defaultOpen: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const id = `task-${project}-${task.id}`;
  const sessions = [...current(task)].reverse();
  const proof = sessions.find((x) => x.proof?.items.length)?.proof;
  return (
    <li className="border-b last:border-b-0" data-task={task.id} data-group={state.group}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
        className="grid w-full grid-cols-[1rem_minmax(0,1fr)_auto] items-start gap-x-3 gap-y-1 px-4 py-3 text-left hover:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus-ring lg:grid-cols-[1rem_minmax(0,5fr)_minmax(0,6fr)_12rem_4.5rem]"
      >
        <ChevronRightIcon aria-hidden className={`mt-0.5 size-4 text-muted-foreground transition-transform motion-reduce:transition-none ${open ? "rotate-90" : ""}`} />
        <span className="min-w-0">
          <span className="block font-medium [overflow-wrap:anywhere]">{task.title}</span>
          <span className="text-xs text-muted-foreground">
            {all && `${project} · `}#{task.id}
            {state.attempt > 1 && ` · ${s.live.attempt(state.attempt)}`}
          </span>
        </span>
        <span className="min-w-0 max-lg:order-last max-lg:col-span-2 max-lg:col-start-2">
          <span className={`-ml-2 flex w-fit items-center gap-1.5 rounded-md px-2 font-medium ${PILL[state.group]}`} data-state-text>
            {state.group === "look" && <TriangleAlertIcon aria-hidden className="size-3.5 shrink-0" />}
            {state.group === "working" && <span aria-hidden className="size-2 shrink-0 rounded-full bg-success motion-safe:animate-pulse" />}
            {state.state}
          </span>
          <span className="line-clamp-1 [overflow-wrap:anywhere] text-muted-foreground">{state.says}</span>
        </span>
        <span className="pt-0.5 max-lg:hidden">
          <Steps step={state.step} />
        </span>
        <span className="pt-0.5 text-right text-xs text-muted-foreground">{ago(state.at, now)}</span>
      </button>
      {open && (
        <div id={id} className="flex flex-col gap-5 border-t bg-background px-4 py-4 md:pl-11">
          <div className="lg:hidden">
            <Steps step={state.step} />
          </div>
          {sessions.filter((x) => x.status === "waiting_prompt" && x.waiting_for).map((x) => (
            <Notice key={x.id} tone="warning" title={s.live.permission} description={<code className="font-mono text-xs [overflow-wrap:anywhere]">{x.waiting_for}</code>} />
          ))}
          {proof && <ProofBlock proof={proof} />}
          {sessions.map((session) => (
            <SessionPanel key={session.id} session={session} taskId={task.id} now={now} />
          ))}
          {sessions.length === 0 && <p className="text-muted-foreground">{s.live.noSessions}</p>}
          <div className="flex flex-wrap gap-2">
            {state.decision !== null && (
              <Button asChild size="sm" className="pointer-coarse:h-10">
                <Link to={{ project, view: "decisions", id: state.decision }}>{s.live.openDecision}</Link>
              </Button>
            )}
            <Button asChild variant="outline" size="sm" className="pointer-coarse:h-10">
              <Link to={{ project, view: "plan", id: task.id }}>{s.live.openPlan}</Link>
            </Button>
          </div>
        </div>
      )}
    </li>
  );
}

const list = "overflow-hidden rounded-lg border bg-card shadow-card";

/** One task by its number, also when it is finished. */
function OneTask({ project, id }: { project: string; id: number }) {
  const now = useNow(1000);
  const { data, error } = usePoll<LivePayload>((signal) => getJson(apiPath("live", project, { task: String(id) }), signal), 5000, `live-task-${project}-${id}`);
  const task = data?.tasks[0];
  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-4">
      <Button asChild variant="ghost" size="sm" className="-ml-2 self-start pointer-coarse:h-10">
        <Link to={{ project, view: "live" }}>
          <ArrowLeftIcon aria-hidden />
          {s.live.back}
        </Link>
      </Button>
      {task ? (
        <ul className={list}>
          <TaskRow row={{ project, task, state: stateOf(task) }} all={false} now={now} defaultOpen />
        </ul>
      ) : data ? (
        <EmptyState title={s.live.notFound(id)} />
      ) : (
        <p role="status" className="text-muted-foreground">
          {error ? (problemText(error) ?? s.error.server) : s.common.loading}
        </p>
      )}
    </div>
  );
}

export function LiveView({ project, names, live, loading, taskId }: { project: string | null; names: string[]; live: Record<string, LivePayload>; loading: boolean; taskId: number | null }) {
  const now = useNow(5000);
  if (project && taskId !== null) return <OneTask key={taskId} project={project} id={taskId} />;
  const all = project === null;
  const rows = rowsOf(live, names);
  const failed = names.filter((name) => live[name]?.provider === "failed");
  // Without a provider nobody knows more than that a task runs. Only the page of that project says so.
  const silent = !all && live[project]?.provider === "none";
  const bare = [...failed, ...(silent ? [project] : [])].flatMap((name) => live[name].tasks.map((task) => ({ name, task })));
  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-7">
      <h1 className="sr-only">{s.tab.live}</h1>
      {failed.map((name) => (
        <Notice key={name} tone="error" role="alert" title={live[name].error} description={all ? name : undefined} />
      ))}
      {silent && <Notice title={s.live.none(project)} description={s.live.noneBody} />}
      {GROUPS.map(({ key, title, note }) => {
        const mine = rows.filter((r) => r.state.group === key);
        return (
          mine.length > 0 && (
            <section key={key} aria-labelledby={`group-${key}`}>
              <div className="mb-2 flex flex-wrap items-baseline gap-x-2">
                <h2 id={`group-${key}`} className="font-heading text-base font-semibold">
                  {title} <span className="font-normal text-muted-foreground">{mine.length}</span>
                </h2>
                {note && <p className="text-muted-foreground">{note}</p>}
              </div>
              <ul className={list}>
                {mine.map((r) => (
                  <TaskRow key={`${r.project}/${r.task.id}`} row={r} all={all} now={now} defaultOpen={r.task.id === taskId} />
                ))}
              </ul>
            </section>
          )
        );
      })}
      {bare.length > 0 && (
        <ul className={list}>
          {bare.map(({ name, task }) => (
            <li key={`${name}/${task.id}`} className="border-b last:border-b-0" data-task={task.id}>
              <Link to={{ project: name, view: "plan", id: task.id }} className="flex gap-3 px-4 py-3 hover:bg-muted">
                <span className="text-muted-foreground">#{task.id}</span>
                <span className="min-w-0 font-medium [overflow-wrap:anywhere]">{task.title}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {loading && <p role="status" className="text-muted-foreground">{s.common.loading}</p>}
      {rows.length + bare.length === 0 && names.every((name) => live[name]) && <EmptyState icon={<MoonIcon />} title={s.live.noTasks} description={s.live.noTasksBody} />}
    </div>
  );
}
