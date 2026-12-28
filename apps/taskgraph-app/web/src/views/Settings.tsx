import { useState } from "react";
import { Settings2Icon } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { Notice } from "@/components/notice";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/registry-button";
import { apiPath, getJson, type Setting, type SettingsPayload, type SettingValue } from "@/lib/api";
import { usePoll } from "@/lib/hooks";
import { Markdown } from "@/lib/markdown";
import { problemText } from "@/lib/problem";
import { s } from "@/strings";

const POLL_MS = 30_000;
const WORDS = 24; // characters; a list of longer texts stands as a list of lines

const titled = (name: string) => name.charAt(0).toUpperCase() + name.slice(1).replaceAll("_", " ");

function Value({ value }: { value: SettingValue }) {
  if (value === null || value === "") return <span className="text-muted-foreground">{s.settings.unset}</span>;
  if (typeof value === "boolean") return <>{value ? s.settings.on : s.settings.off}</>;
  if (typeof value !== "object") return <>{String(value)}</>;
  if (Array.isArray(value)) {
    if (!value.length) return <span className="text-muted-foreground">{s.settings.nothing}</span>;
    const short = value.every((v) => typeof v !== "object" && String(v).length <= WORDS);
    return (
      <ul className={short ? "flex flex-wrap gap-1.5" : "flex list-disc flex-col gap-1.5 pl-4 marker:text-muted-foreground"}>
        {value.map((v, n) => (
          <li key={n} className={short ? "rounded-sm bg-muted px-1.5" : undefined}>
            <Value value={v} />
          </li>
        ))}
      </ul>
    );
  }
  const pairs = Object.entries(value);
  if (!pairs.length) return <span className="text-muted-foreground">{s.settings.nothing}</span>;
  return (
    <dl className="flex flex-col gap-1.5">
      {pairs.map(([key, v]) => (
        <div key={key} className="flex flex-wrap gap-x-3">
          <dt className="text-muted-foreground">{key}</dt>
          <dd className="min-w-0">
            <Value value={v} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

function Row({ row, file }: { row: Setting; file: string | null }) {
  const [open, setOpen] = useState(false);
  const long = row.about.length > 160;
  return (
    <div className="grid gap-x-6 gap-y-1 border-b px-4 py-3 last:border-b-0 md:grid-cols-[13rem_minmax(0,1fr)]" data-setting={row.name}>
      <dt className="flex flex-wrap items-start gap-x-2 gap-y-1 self-start">
        <code className="font-mono text-[0.92em] wrap-anywhere">{row.name}</code>
        {row.source === null ? <Badge variant="outline" className="text-muted-foreground">{s.settings.default}</Badge> : row.source !== file && <Badge variant="secondary">{row.source}</Badge>}
      </dt>
      <dd className="min-w-0 wrap-anywhere">
        <div>
          <Value value={row.value} />
        </div>
        {row.about && (
          <div className="mt-1 text-xs text-muted-foreground">
            <div className={`*:last:mb-0 ${long && !open ? "line-clamp-2" : ""}`}>
              <Markdown text={row.about} />
            </div>
            {long && (
              <Button variant="link" size="sm" className="h-auto px-0 py-1 text-xs pointer-coarse:min-h-10" aria-expanded={open} aria-label={`${open ? s.common.showLess : s.common.showMore}: ${row.name}`} onClick={() => setOpen(!open)}>
                {open ? s.common.showLess : s.common.showMore}
              </Button>
            )}
          </div>
        )}
      </dd>
    </div>
  );
}

/** How the tool that runs the sessions is set up in this project. Read only. */
export function SettingsView({ project }: { project: string | null }) {
  const { data, error, reload } = usePoll<SettingsPayload>((signal) => getJson(apiPath("settings", project ?? ""), signal), POLL_MS, `settings-${project}`, project !== null);
  const [all, setAll] = useState(false);
  const icon = <Settings2Icon />;
  if (project === null) return <EmptyState icon={icon} title={s.project.pick} description={s.project.pickBody} />;
  const retry = <Button variant="outline" size="sm" onClick={reload}>{s.common.retry}</Button>;
  if (!data) return error ? <Notice tone="error" role="alert" title={problemText(error) ?? s.error.server} actions={retry} /> : <p className="text-muted-foreground">{s.common.loading}</p>;
  if (data.provider === "none") return <EmptyState icon={icon} title={s.settings.none} description={s.settings.noneBody} />;
  if (data.provider === "failed") return <Notice tone="error" role="alert" title={s.settings.failed} errorText={data.error ?? undefined} actions={retry} />;

  const sections = data.sections.map((x) => ({ ...x, keys: all ? x.keys : x.keys.filter((k) => k.source !== null) })).filter((x) => x.keys.length);
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-6">
      {error && <Notice tone="error" role="alert" title={problemText(error) ?? s.error.server} actions={retry} />}
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
        <p className="text-muted-foreground">
          {s.settings.from} <code className="font-mono text-[0.92em]">{data.file}</code>.
        </p>
        <div role="group" aria-label={s.settings.show} className="flex gap-1">
          {([[false, s.settings.changed], [true, s.settings.everything]] as const).map(([every, label]) => (
            <Button key={label} variant={all === every ? "secondary" : "ghost"} size="sm" className="pointer-coarse:h-10" aria-pressed={all === every} onClick={() => setAll(every)}>
              {label}
            </Button>
          ))}
        </div>
      </div>
      {data.problems.length > 0 && (
        <Notice
          tone="warning"
          title={s.settings.problems}
          description={
            <ul className="list-disc pl-4">
              {data.problems.map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
          }
        />
      )}
      {sections.length === 0 && <EmptyState icon={icon} title={s.settings.noneSet} />}
      {sections.map((x) => (
        <section key={x.name} aria-labelledby={`settings-${x.name}`}>
          <h2 id={`settings-${x.name}`} className="mb-2 font-semibold">
            {titled(x.name)}
          </h2>
          {all && x.about && (
            <div className="mb-2 text-xs text-muted-foreground *:last:mb-0">
              <Markdown text={x.about} />
            </div>
          )}
          <dl className="rounded-lg border bg-card">
            {x.keys.map((row) => (
              <Row key={row.name} row={row} file={data.file} />
            ))}
          </dl>
        </section>
      ))}
    </div>
  );
}
