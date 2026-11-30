import { useMemo } from "react";
import { BigCheck, InfoCircle, LockIcon, TriangleWarn } from "@/components/Icons";
import { SessionPanel } from "@/components/SessionPanel";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import type { LivePayload, LiveTask, Session } from "@/lib/api";
import { useNow } from "@/lib/hooks";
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
    <div className="wait-box">
      <LockIcon />
      <div>
        {tool ? (
          <>
            <b>{tool}</b> {s.live.wantsTo} <code>{text.slice(at + 2)}</code>
          </>
        ) : (
          <code>{text}</code>
        )}
        <div className="small">{s.live.answerInTerminal}</div>
      </div>
    </div>
  );
}

function LiveCard({ task, now }: { task: LiveTask; now: number }) {
  const first = task.sessions[0];
  const sub = [
    task.attempt ? s.live.attempt(task.attempt) : null,
    first ? [first.role, first.name].filter(Boolean).join(" ") : null,
    first?.model ?? null,
    first?.started_at ? s.live.started(hhmm(first.started_at)) : null,
  ].filter(Boolean);
  const id = `t${task.id}`;
  return (
    <article className="live-card" aria-labelledby={id}>
      <div className="lc-head">
        <div className="lc-title" id={id}>
          #{task.id} {task.title}
          {sub.length > 0 && <small lang="en">{sub.join(" · ")}</small>}
        </div>
        <div className="lc-badges">
          {task.sessions.map((session) => (
            <StatusBadge key={session.id} session={session} now={now} />
          ))}
        </div>
      </div>
      {task.sessions.filter((x) => x.status === "waiting_prompt" && x.waiting_for).map((x) => <WaitBox key={x.id} session={x} />)}
      {task.sessions.filter((x) => x.detail).map((x) => (
        <p key={x.id} className="detail-line">
          {x.detail}
        </p>
      ))}
      {task.sessions.length === 0 ? (
        <div className="term-empty">{s.live.noSessions}</div>
      ) : (
        task.sessions.map((session) => <SessionPanel key={session.id} session={session} taskId={task.id} now={now} />)
      )}
    </article>
  );
}

export interface LiveViewProps {
  live: LivePayload | null;
  error: Error | null;
  updatedAt: number | null;
  project: string;
  onRetry: () => void;
}

export function LiveView({ live, error, updatedAt, project, onRetry }: LiveViewProps) {
  const now = useNow(1000);
  const tasks = useMemo(() => sortTasks(live?.tasks ?? []), [live]);
  const sessions = tasks.flatMap((t) => t.sessions);
  const count = (...names: string[]) => sessions.filter((x) => names.includes(x.status)).length;
  const updated = updatedAt ? ago(new Date(updatedAt).toISOString(), now) : "";

  return (
    <section aria-labelledby="live-title">
      <div className="grid">
        <div>
          <div className="head">
            <div>
              <h1 id="live-title">{s.live.title}</h1>
              <p className="sub">{live ? s.live.sub(tasks.length, updated) : s.common.loading}</p>
            </div>
            <span className="live-legend">
              <span className="dot" aria-hidden="true" />
              {s.live.polling}
            </span>
          </div>

          {error && (
            <div className="banner bad" role="alert">
              <TriangleWarn />
              <span>{s.error.server}</span>
              <Button onClick={onRetry}>{s.common.retry}</Button>
            </div>
          )}
          {live?.provider === "none" && (
            <div className="banner warn">
              <InfoCircle />
              <span>
                <b>{s.live.none(project)}</b> {s.live.noneBody}
              </span>
            </div>
          )}
          {live?.provider === "failed" && (
            <div className="banner bad" role="alert">
              <TriangleWarn />
              <span>{live.error}</span>
            </div>
          )}

          {live && tasks.length === 0 ? (
            <div className="empty">
              <div className="art">
                <BigCheck />
              </div>
              <h2>{s.live.noTasks}</h2>
              <p>{s.live.noTasksBody}</p>
            </div>
          ) : (
            tasks.map((task) => <LiveCard key={task.id} task={task} now={now} />)
          )}
        </div>
        <aside className="rail" aria-label={s.rail.sessions}>
          <div className="panel">
            <h2>{s.rail.sessions}</h2>
            <div className="stat">
              <span>
                <i className="sw-soon" />
                {s.rail.waitingPrompt}
              </span>
              <b>{count("waiting_prompt")}</b>
            </div>
            <div className="stat">
              <span>
                <i className="sw-violet" />
                {s.rail.waitingAnswer}
              </span>
              <b>{count("waiting_answer")}</b>
            </div>
            <div className="stat">
              <span>
                <i className="sw-ok" />
                {s.rail.working}
              </span>
              <b>{count("busy")}</b>
            </div>
            <div className="stat">
              <span>
                <i className="sw-urgent" />
                {s.rail.stuck}
              </span>
              <b>{count("stuck", "quiet")}</b>
            </div>
          </div>
        </aside>
      </div>
    </section>
  );
}
