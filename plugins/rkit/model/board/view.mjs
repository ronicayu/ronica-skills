// View of Board.tla for the statechart runner: one region for the run.py command, one for record's unlocked usage
// write. The other run.py under the task lock and the worker's asks change no state label: their steps show on a bug
// path only.

export const title = "run.py command with a Board: snapshot, guarded batch writes, outside effect";

const COMMAND = {
  snap: "Command started, nothing read",
  lock: "Snapshot read, task lock not held",
  get: "Task lock held, task not read again",
  q1: "Task read again under the lock",
  refuse: "Task found already started",
  repair: "Live worker found for an open task",
  ar1: "Writes queued before the result row",
  ar2: "Result row being filed",
  ar3: "Result row being filed",
  q2: "Result row filed in Taskgraph",
  eff: "Mailbox write queued before the effect",
  spawn: "Writes sent, worker not started",
  after: "Worker session started",
  rel: "Start writes queued after the effect",
  unlock: "Start writes sent to Taskgraph",
  end: "Start writes sent to Taskgraph",
  exitok: "Start writes sent to Taskgraph",
  conflicted: "Conflict found at a flush",
  failing: "Command refused or crashed, final flush pending",
};

const EXIT = {
  ok: "Command finished",
  refused: "Command refused or crashed",
  crash: "Command refused or crashed",
  conflict: "Command stopped on a conflict",
};

// The Manager's second run of the command goes through the same states: the chart does not tell the two runs apart.
const commandLabel = (v) => (v.pc === "exit" ? EXIT[v.exitKind] : COMMAND[v.pc]);

// A refusal or crash is drawn only from the states that hold queued writes; from the others it adds nothing to see.
const QUEUED = ["ar1", "eff", "rel"];

const RECORD = {
  off: "Record usage write not running",
  idle: "Record usage write not started",
  read: "Record usage value read",
  held: "Record holds the task lock",
  skipped: "Record usage write skipped",
  done: "Record usage value written",
  conflict: "Record usage write refused",
};

export const state = (v) => ({ Command: commandLabel(v), Record: RECORD[v.bpc] });

export const group = (v) => (v.pc === "exit" ? "ended" : "running");
export const colors = { ended: "teal", running: "blue" };

const STEP = {
  CSnapshot: "the command reads one Taskgraph snapshot",
  CLock: "the command takes the task lock and marks the task stale",
  CGet: "the command reads the task again under the lock",
  CQueue1: "the command queues a guarded list write, with or without a plain write",
  CQueue1Alone: "the command queues a guarded list write, with or without a plain write",
  CDirectWrite: "the command writes through a direct tg call",
  CQueueRow: "the command queues its result row",
  CQueue2: "the command queues the guarded mailbox listing",
  CSpawn: "the command starts the worker session",
  CQueueAfter: "the command queues start and the session entry",
  CQueueRepair: "the command queues start for the live worker",
  CFlushOK: "Taskgraph applies the whole batch",
  CSkipEffectFlush: "the command skips the flush before the effect",
  CFlushConflict: "Taskgraph drops the write with a failed guard and applies the rest",
  CUnlock: "the command releases the task lock",
  CRestart: "the command starts over from a new snapshot",
  CConflictExit: "the command exits on the conflict",
  CRefuseStarted: "the command refuses the started task",
  CFailFlush: "Taskgraph applies the final flush, less any write with a failed guard",
  CFailNoFlush: "the command exits and drops the queue",
  CExitOK: "the command exits normally",
  CRerun: "the Manager runs the command again",
  BRead: "record reads the session list without the lock",
  BLock: "record takes the task lock for the usage write",
  BSkip: "record skips the usage write [the task lock is busy]",
  BWrite: "record writes the usage and releases the lock",
  WTakeLock: "another run.py takes the task lock",
  WAppend: "another run.py appends to the list and releases the lock",
  AAsk: "the worker files an ask row",
  BApply: "record writes the usage with a guard",
};

export const step = (action, from, to) => {
  if (action === "CFail") return QUEUED.includes(from.pc) ? "the command refuses or crashes with writes queued" : null;
  if (action === "CGet") return to.pc === "q1" ? "the command reads the task again under the lock [task open, no live worker]"
    : to.pc === "repair" ? "the command reads the task again under the lock [task open, worker live]"
    : "the command reads the task again under the lock [task already started]";
  if (action === "BApply") return to.bpc === "done" ? "record writes the usage with a guard [the list is unchanged]" : "record writes the usage with a guard [the list has changed]";
  if (action === "CFlushConflict" || action === "CFlushOK" || action === "CFailFlush" || action === "CFailNoFlush") return STEP[action];
  return STEP[action] ?? null;
};

export const glossary = {
  "the command": "One run.py process (such as launch) that reads and writes Taskgraph through its Board.",
  record: "run.py record; it writes session usage under the task lock, or skips it when the lock is busy.",
  "another run.py": "A second run.py process (the operator's terminal) that changes the same task under the task lock.",
  "the worker": "The worker session; its mailbox.py ask and ack add rows with no lock.",
  "the Manager": "The session that runs run.py commands and runs a failed one again.",
  Taskgraph: "The task store; `tg apply` checks each guard in order and writes all or nothing.",
  snapshot: "One `tg snapshot` read of the project.",
  guard: "An expected value of a list key (sessions, mailbox); a different stored value fails the batch.",
  batch: "The writes queued since the last flush, sent as one `tg apply`.",
  flush: "Sending the queued batch.",
  "result row": "A Taskgraph result row (a report, an answer, a steer).",
  "task lock": "The flock of the task that run.py commands that change it hold.",
  "worker session": "The claude --bg session that the command starts: the outside effect.",
};
