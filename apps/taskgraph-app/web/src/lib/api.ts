export type Urgency = "overdue" | "soon" | "later" | "none";
export type ReadOnlyReason = "no_handler" | "no_identity" | "not_allowed" | "legacy" | null;

export interface Option {
  key: string;
  label: string;
  detail: string;
}

export interface BlockRef {
  id: number;
  title: string;
}

export interface AskedBy {
  session?: string;
  task?: number;
  ask?: number;
  at?: string;
}

export interface Card {
  id: number;
  title: string;
  lang: string;
  state: "open";
  options: Option[];
  recommended: string | null;
  default: string | null;
  long_term: string | null;
  due_at: string | null;
  urgency: Urgency;
  blocks: BlockRef[];
  blocks_open: number;
  asked_by: AskedBy | null;
  context: string | null;
  description: string | null;
  evidence: { label: string; ref: string }[];
  /** The links in the text and the evidence that the app can show as pictures. */
  pictures?: string[];
  decider: string | null;
  approval?: boolean;
  answerable: boolean;
  read_only: ReadOnlyReason;
}

export type Via = "page" | "manager" | "cli" | "default" | null;

export interface HistoryRow {
  id: number;
  title: string;
  lang: string;
  outcome: "answered" | "custom" | "defaulted" | "overridden";
  choice: string | null;
  label: string | null;
  custom: string | null;
  note: string | null;
  description: string | null;
  by_you: boolean;
  via: Via;
  at: string;
  pictures?: string[];
  delivery: "socket" | "queued" | "failed" | "none" | null;
  picked_up_at: string | null;
  replanned_at: string | null;
  needs_replan: boolean;
  override: { choice: string | null; label: string | null; custom: string | null; at: string } | null;
  blocks: BlockRef[];
}

export interface ManagerState {
  online: boolean | null;
  last_drain: string | null;
}

export interface StoreHint {
  backend: "sqlite" | "github";
  stale: boolean;
  error: string | null;
  refreshed_at: string | null;
}

export interface ProjectInfo {
  name: string;
  backend: StoreHint["backend"];
  error?: string | null;
}

export interface DecisionsPayload {
  project: string;
  at: string;
  answerable: boolean;
  read_only: ReadOnlyReason;
  local_login: string | null;
  manager: ManagerState;
  store: StoreHint;
  projects: ProjectInfo[];
  open: Card[];
  needs_replan: { id: number; title: string; custom: string | null; answered_at: string; blocks_open: number }[];
  history: HistoryRow[];
}

export type SessionStatus = "ended" | "waiting_prompt" | "waiting_answer" | "stuck" | "busy" | "quiet" | "idle" | "ghost";

export interface TailItem {
  at: string;
  kind: "text" | "tool" | "result" | "user" | "system";
  text: string;
  tool?: string;
  error?: boolean;
  cut?: number;
}

export interface ProofItem {
  kind: string;
  text: string;
  ref: string | null;
}

export interface Proof {
  row: number;
  status: string;
  items: ProofItem[];
}

export interface Session {
  id: string;
  role?: string;
  attempt?: number;
  name?: string;
  status: SessionStatus;
  waiting_for?: string | null;
  model?: string;
  started_at?: string;
  last_write?: string;
  transcript?: "local" | "none" | "unreadable";
  tail?: TailItem[];
  skipped?: { sidechain?: number; thinking?: number };
  ask?: number;
  decision?: number;
  detail?: string;
  proof?: Proof;
}

export interface LiveTask {
  id: number;
  title: string;
  attempt: number | null;
  sessions: Session[];
}

export interface LivePayload {
  project: string;
  at: string;
  provider: "ok" | "none" | "failed";
  error: string | null;
  store: StoreHint;
  tasks: LiveTask[];
  manager?: Partial<ManagerState> & { workers?: number };
}

export type SettingValue = string | number | boolean | null | SettingValue[] | { [key: string]: SettingValue };

export interface Setting {
  name: string;
  value: SettingValue;
  /** The file that sets it, or null for a default. */
  source: string | null;
  about: string;
  /** How to change it. Missing: the page only shows it. */
  edit?: SettingEdit;
}

export type ModelChoice = { model: string; effort: string | null };
/** `restore`: the value that comes back when the one of this computer goes; missing when there is none. */
export type SettingEdit = { restore?: SettingValue } & (
  | { type: "number"; min: number; max: number; value: number }
  | { type: "switch"; value: boolean }
  | { type: "choice"; options: string[]; value: string }
  | { type: "model"; models: string[]; efforts: string[]; value: ModelChoice | null }
);

export interface SettingChange {
  section: string;
  key: string;
  was: SettingEdit["value"];
  value?: SettingEdit["value"];
  reset?: true;
}

export interface SettingReply {
  http_status: number;
  state: "saved" | "refused" | "changed" | "failed";
  message: string;
  code?: string;
}

export interface SettingsPayload {
  project: string;
  provider: "ok" | "none" | "failed";
  error: string | null;
  /** The file that the project shares. A setting from another file says so. */
  file: string | null;
  /** The file of this computer, which gets the changes of the page. */
  local_file: string | null;
  editable: boolean;
  problems: string[];
  sections: { name: string; about: string; keys: Setting[] }[];
}

export interface Winner {
  choice: string | null;
  label: string | null;
  custom: string | null;
  via: Via;
  at: string | null;
  row: number | null;
}

export interface AnswerReply {
  http_status: number;
  state: "recorded" | "already_decided" | "defaulted" | "closed" | "refused" | "failed";
  needs_replan: boolean;
  delivery: "socket" | "queued" | "failed" | "none" | null;
  row: number | null;
  winner: Winner | null;
  message: string;
  code?: string;
  override?: boolean;
}

export interface AnswerBody {
  choice: string;
  note?: string;
  custom?: string;
  override?: boolean;
}

export type ProblemCode = "tg_too_old" | "project_error" | "store_unavailable";

// What the server says when it cannot read Taskgraph: a code, a sentence without paths, and for a project it cannot read the project list.
export interface Problem {
  error: ProblemCode | "unknown_project" | "bad_task";
  message: string;
  projects?: ProjectInfo[];
}

export class ApiError extends Error {
  status: number;
  problem: Problem | null;
  constructor(status: number, message: string, problem: Problem | null = null) {
    super(message);
    this.status = status;
    this.problem = problem;
  }
}

export function problemOf(error: Error | null): Problem | null {
  return error instanceof ApiError && error.problem && ["tg_too_old", "project_error", "store_unavailable"].includes(error.problem.error) ? error.problem : null;
}

export function apiPath(path: string, project: string, extra: Record<string, string> = {}): string {
  return `api/${path}?${new URLSearchParams({ ...extra, project })}`;
}

const RETRY_MS = [500, 2000];
// Longer than the two `tg` calls of 45 s that one reply can take on the server. Without a limit, one lost reply stops the poll for ever.
const READ_MS = 100_000;
const GATEWAY = [502, 503, 504];

const wait = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const stop = () => {
      clearTimeout(timer);
      reject(signal?.reason);
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", stop);
      resolve();
    }, ms);
    signal?.addEventListener("abort", stop, { once: true });
  });

/** Reads. A lost connection or an error of a proxy is tried again; a timeout or what the server itself says is not. */
export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  for (const pause of RETRY_MS) {
    try {
      return await readJson<T>(path, signal);
    } catch (e) {
      const passing = e instanceof ApiError ? !e.problem && GATEWAY.includes(e.status) : (e as Error).name !== "TimeoutError";
      if (signal?.aborted || !passing) throw e;
    }
    await wait(pause, signal);
  }
  return readJson<T>(path, signal);
}

async function readJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const limit = AbortSignal.timeout(READ_MS);
  const res = await fetch(path, { headers: { Accept: "application/json" }, cache: "no-store", signal: signal ? AbortSignal.any([signal, limit]) : limit });
  if (!res.ok) {
    let problem: Problem | null = null;
    try {
      const body = await res.json();
      if (body && typeof body.error === "string" && typeof body.message === "string") problem = body as Problem;
    } catch {
      // no JSON body: the status says it
    }
    throw new ApiError(res.status, `${path} ${res.status}`, problem);
  }
  return (await res.json()) as T;
}

let token: string | null = null;

function csrfFrom(html: string): string | null {
  return /<meta name="tg-csrf" content="([^"]*)"/.exec(html)?.[1] || null;
}

export function csrfToken(): string {
  if (token === null) token = document.querySelector<HTMLMetaElement>('meta[name="tg-csrf"]')?.content ?? "";
  return token;
}

async function renewCsrf(): Promise<void> {
  try {
    const res = await fetch("./", { cache: "no-store" });
    token = csrfFrom(await res.text()) ?? token;
  } catch {
    // the next send shows the failure
  }
}

/** One POST. `failure` makes the reply when the server gives none. */
async function post<T extends { code?: string }>(path: string, body: unknown, failure: (status: number, code: string) => T): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Taskgraph-CSRF": csrfToken() },
      body: JSON.stringify(body),
    });
  } catch {
    return failure(0, "network");
  }
  let reply: T;
  try {
    reply = (await res.json()) as T;
  } catch {
    return failure(res.status, "bad_reply");
  }
  if (reply.code === "csrf") await renewCsrf();
  return { ...reply, http_status: res.status };
}

export const postAnswer = (project: string, id: number, body: AnswerBody) =>
  post<AnswerReply>(apiPath(`decisions/${id}/answer`, project), body, (status, code) => ({ http_status: status, state: "failed", needs_replan: false, delivery: null, row: null, winner: null, message: "", code }));

export const postSetting = (project: string, change: SettingChange) =>
  post<SettingReply>(apiPath("settings", project), change, (status, code) => ({ http_status: status, state: "failed", message: "", code }));
