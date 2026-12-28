import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Settings2Icon } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { Notice } from "@/components/notice";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/registry-button";
import { Input } from "@/components/ui/registry-input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/registry-native-select";
import { useAnnounce } from "@/lib/announce";
import { apiPath, getJson, postSetting, type Setting, type SettingChange, type SettingEdit, type SettingsPayload, type SettingValue } from "@/lib/api";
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

type Save = (change: Omit<SettingChange, "section">) => Promise<string | null>;

function Choice({ label, value, options, onChange }: { label: string; value: string; options: (readonly [string, string])[]; onChange: (value: string) => void }) {
  const known = options.some(([key]) => key === value);
  return (
    <NativeSelect className="w-auto min-w-36 pointer-coarse:[&_select]:min-h-10" aria-label={label} required value={known ? value : ""} onChange={(e) => onChange(e.target.value)}>
      {!known && (
        <NativeSelectOption value="" disabled>
          {s.settings.pick}
        </NativeSelectOption>
      )}
      {options.map(([key, text]) => (
        <NativeSelectOption key={key || "none"} value={key}>
          {text}
        </NativeSelectOption>
      ))}
    </NativeSelect>
  );
}

const same = (options: string[]) => options.map((o) => [o, o] as const);

function EditForm({ name, edit, save, done }: { name: string; edit: SettingEdit; save: Save; done: () => void }) {
  const [start] = useState(edit); // a poll may bring a newer value; the server then refuses to overwrite it
  const [text, setText] = useState(start.type === "model" ? (start.value?.model ?? "") : String(start.value));
  const [effort, setEffort] = useState(start.type === "model" ? (start.value?.effort ?? "none") : "none");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const form = useRef<HTMLFormElement>(null);
  const errorId = useId();
  useEffect(() => form.current?.querySelector<HTMLElement>("input, select")?.focus(), []);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const value = start.type === "number" ? Number(text) : start.type === "switch" ? text === "true" : start.type === "model" ? { model: text, effort: effort === "none" ? null : effort } : text;
    setBusy(true);
    const problem = await save({ key: name, was: start.value, value });
    if (problem === null) return done();
    setBusy(false);
    setError(problem);
  };
  return (
    <form ref={form} onSubmit={submit} onKeyDown={(e) => e.key === "Escape" && !busy && done()} aria-describedby={error ? errorId : undefined}>
      <div className="flex flex-wrap items-center gap-2">
        {start.type === "number" && (
          <>
            <Input type="number" inputMode="numeric" className="w-24 pointer-coarse:h-10" aria-label={name} required step={1} min={start.min} max={start.max} value={text} onChange={(e) => setText(e.target.value)} />
            <span className="text-xs text-muted-foreground">{s.settings.range(start.min, start.max)}</span>
          </>
        )}
        {start.type === "switch" && <Choice label={name} value={text} onChange={setText} options={[["true", s.settings.on], ["false", s.settings.off]]} />}
        {start.type === "choice" && <Choice label={name} value={text} onChange={setText} options={same(start.options)} />}
        {start.type === "model" && (
          <>
            <Choice label={`${name}: ${s.settings.model}`} value={text} onChange={setText} options={same(start.models)} />
            <Choice label={`${name}: ${s.settings.effort}`} value={effort} onChange={setEffort} options={[["none", s.settings.defaultEffort], ...same(start.efforts)]} />
          </>
        )}
        <Button type="submit" size="sm" className="pointer-coarse:h-10" disabled={busy}>
          {busy ? s.settings.saving : s.settings.save}
        </Button>
        <Button type="button" variant="ghost" size="sm" className="pointer-coarse:h-10" disabled={busy} onClick={done}>
          {s.settings.cancel}
        </Button>
      </div>
      {error && (
        <p id={errorId} role="alert" className="mt-1.5 text-sm text-destructive">
          {error}
        </p>
      )}
    </form>
  );
}

function Editable({ row, edit, save }: { row: Setting; edit: SettingEdit; save: Save }) {
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const change = useRef<HTMLButtonElement>(null);
  const back = useRef(false);
  useEffect(() => {
    if (!editing && back.current) change.current?.focus();
    back.current = editing;
  }, [editing]);

  if (editing) return <EditForm name={row.name} edit={edit} save={save} done={() => setEditing(false)} />;
  const restore = async () => {
    setBusy(true);
    setError(await save({ key: row.name, was: edit.value, reset: true }));
    setBusy(false);
    change.current?.focus();
  };
  return (
    <>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Value value={row.value} />
        <Button ref={change} variant="outline" size="sm" className="pointer-coarse:h-10" aria-label={s.settings.changeOf(row.name)} onClick={() => { setError(null); setEditing(true); }}>
          {s.settings.change}
        </Button>
        {edit.restore !== undefined && (
          <Button variant="ghost" size="sm" className="pointer-coarse:h-10" disabled={busy} onClick={() => void restore()}>
            <span>
              {s.settings.backTo} <Value value={edit.restore} />
              <span className="sr-only">: {row.name}</span>
            </span>
          </Button>
        )}
      </div>
      {error && (
        <p role="alert" className="mt-1.5 text-sm text-destructive">
          {error}
        </p>
      )}
    </>
  );
}

function Row({ row, file, save }: { row: Setting; file: string | null; save: Save | null }) {
  const [open, setOpen] = useState(false);
  const long = row.about.length > 160;
  return (
    <div className="grid gap-x-6 gap-y-1 border-b px-4 py-3 last:border-b-0 md:grid-cols-[13rem_minmax(0,1fr)]" data-setting={row.name}>
      <dt className="flex flex-wrap items-start gap-x-2 gap-y-1 self-start">
        <code className="font-mono text-[0.92em] wrap-anywhere">{row.name}</code>
        {row.source === null ? <Badge variant="outline" className="text-muted-foreground">{s.settings.default}</Badge> : row.source !== file && <Badge variant="secondary">{row.source}</Badge>}
      </dt>
      <dd className="min-w-0 wrap-anywhere">
        <div>{row.edit && save ? <Editable row={row} edit={row.edit} save={save} /> : <Value value={row.value} />}</div>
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

/** How the tool that runs the sessions is set up in this project. The owner changes the settings that the tool offers for it. */
export function SettingsView({ project }: { project: string | null }) {
  const [saves, setSaves] = useState(0); // a new key drops a read that began before the save
  const announce = useAnnounce();
  const { data, error, reload } = usePoll<SettingsPayload>((signal) => getJson(apiPath("settings", project ?? ""), signal), POLL_MS, `settings-${project}-${saves}`, project !== null);
  const [all, setAll] = useState(false);
  const icon = <Settings2Icon />;
  if (project === null) return <EmptyState icon={icon} title={s.project.pick} description={s.project.pickBody} />;
  const retry = <Button variant="outline" size="sm" onClick={reload}>{s.common.retry}</Button>;
  if (!data) return error ? <Notice tone="error" role="alert" title={problemText(error) ?? s.error.server} actions={retry} /> : <p className="text-muted-foreground">{s.common.loading}</p>;
  if (data.provider === "none") return <EmptyState icon={icon} title={s.settings.none} description={s.settings.noneBody} />;
  if (data.provider === "failed") return <Notice tone="error" role="alert" title={s.settings.failed} errorText={data.error ?? undefined} actions={retry} />;

  const saveIn = (section: string): Save => async (change) => {
    const reply = await postSetting(project, { section, ...change });
    setSaves((n) => n + 1);
    if (reply.state !== "saved") return reply.message || s.settings.notSaved;
    announce(s.settings.saved(change.key));
    return null;
  };
  const sections = data.sections.map((x) => ({ ...x, keys: all ? x.keys : x.keys.filter((k) => k.source !== null || k.edit) })).filter((x) => x.keys.length);
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-6">
      {error && <Notice tone="error" role="alert" title={problemText(error) ?? s.error.server} actions={retry} />}
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
        <p className="text-muted-foreground">
          {data.editable && (
            <>
              {s.settings.fromEditable} <code className="font-mono text-[0.92em]">{data.local_file}</code>.{" "}
            </>
          )}
          {data.editable ? s.settings.rest : s.settings.from} <code className="font-mono text-[0.92em]">{data.file}</code>.
        </p>
        <div role="group" aria-label={s.settings.show} className="flex gap-1">
          {([[false, s.settings.main], [true, s.settings.everything]] as const).map(([every, label]) => (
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
              <Row key={row.name} row={row} file={data.file} save={data.editable ? saveIn(x.name) : null} />
            ))}
          </dl>
        </section>
      ))}
    </div>
  );
}
