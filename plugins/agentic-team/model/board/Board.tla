---------------------------- MODULE Board ----------------------------
\* The Board protocol of agentic-team: run.py's snapshot read and batched, guarded writes (`tg apply`).
\* Modelled at commit add071b07d927299f53e3ce842a51c8b4e1ad85c (branch board-snapshot-apply); first modelled at aa31014.
\* Spec: plugins/agentic-team/docs/design/board-snapshot-apply.md sections 6, 7 and 9.
\* NOTES.md maps each action to the lines of board.py, run.py and mailbox.py that it models.
\*
\* One task. Its store state: a guarded list key (`sessions` / `mailbox`, as a set of the elements each writer
\* appended), its status (open or started), the plain writes of the command, the result rows.
\* Actors:
\*   C  a run.py command with a Board (launch-like: lock, read, queue, add a row, outside effect, start), run up to
\*      twice: the Manager runs it again after a refusal, a crash or a Conflict exit.
\*   W  another run.py process that appends to the key under the task lock (one atomic read-modify-write).
\*   B  record's fill_usage / fill_session_ids: since add071b under the task lock (skipped when busy); before, a
\*      guarded read-modify-write with no lock (REGRESS_FILL_USAGE_NO_LOCK).
\*   A  the worker's mailbox.py ask/ack: a result row with no lock and no meta.
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS
  ALLOW_LOCKED_WRITER,         \* W exists
  ALLOW_ASKS,                  \* A exists
  ALLOW_UNLOCKED_GUARDED,      \* B exists: record's fill_usage / fill_session_ids (under the task lock since add071b)
  ALLOW_LOSS_ON_FAILED_FLUSH,  \* round 1 break: a refusal/crash whose final flush conflicts drops the whole queue
  ALLOW_DIRECT_WRITE,          \* C writes once through Run.tg (a direct `tg` write)
  ALLOW_STALE_DICT,            \* C builds the new value from the pre-lock task dict, while get() refreshed the guard basis
  REGRESS_NO_GUARD,            \* a guarded edit carries no `expect` (the read-modify-write before the Board)
  REGRESS_FLUSH_NOT_COUNTED,   \* a flush that wrote does not count as an effect (before 9ffe970)
  REGRESS_NO_EFFECT_FLUSH,     \* effect() does not flush first
  REGRESS_NO_FINAL_FLUSH,      \* a refusal or crash exits without flushing
  REGRESS_DROP_WHOLE_BATCH,    \* a Conflict drops the whole batch, naming only the failed operation (before 7cae635)
  REGRESS_DIRECT_NOT_COUNTED,  \* a Run.tg write does not count as an effect (before 7cae635)
  REGRESS_UNGROUPED,           \* no Board.together(): start and attempt_edit fall apart (before add071b)
  REGRESS_FILL_USAGE_NO_LOCK   \* fill_usage writes `sessions` without the task lock (before add071b)

Elems == {"c1", "c2", "c3", "w", "b"}
\* g: the Board.together() group of the operation ("none" or "grp"; one group per batch is enough here).
KeyOp(t, v, e) == [t |-> t, k |-> "key", v |-> v, e |-> e, g |-> "none"]
PlainOp(t) == [t |-> t, k |-> "plain", v |-> {}, e |-> {}, g |-> "none"]
RowOp == [t |-> "row", k |-> "row", v |-> {}, e |-> {}, g |-> "none"]
StartOp == [t |-> "start", k |-> "start", v |-> {}, e |-> {}, g |-> "none"]
Grouped(o) == [o EXCEPT !.g = IF REGRESS_UNGROUPED THEN "none" ELSE "grp"]

VARIABLES
  sKey, sStarted, sRows, sAsks, sDirect,       \* the store (Taskgraph)
  lockHolder,                                  \* the task lock: "none", "C" or "W"
  live, spawns,                                \* the worker session C started; how many C started in all
  landed,                                      \* key elements whose write reached the store
  pc, run, restarted, effected, loaded, stale, \* C: program counter, run (1, 2), restart taken, board.effects > 0
  snapKey, cKey, cStarted, basis,              \* C: the snapshot's key, the Board's copy, the guard basis
  queue, queued, reachedAt, exitKind, rowsProc, didDirect,
  badEffect, badRestart,                       \* an effect ran with writes queued; a restart after a write landed
  droppedT,                                    \* C: operations a Conflict dropped and named to the operator
  sAttempt,                                    \* the store holds the attempt meta (attempt_edit: one edit with `sessions`)
  wpc, bpc, bBasis, apc

vars == <<sKey, sStarted, sRows, sAsks, sDirect, lockHolder, live, spawns, landed, pc, run, restarted, effected,
          loaded, stale, snapKey, cKey, cStarted, basis, queue, queued, reachedAt, exitKind, rowsProc, didDirect,
          badEffect, badRestart, droppedT, sAttempt, wpc, bpc, bBasis, apc>>

\* --- tg apply on SQLite: guards checked per operation, in order, against the state at that moment; all or nothing.
RECURSIVE OK(_, _, _)
OK(q, key, st) ==
  IF q = <<>> THEN TRUE
  ELSE LET o == Head(q) IN
    IF o.k = "key" THEN (REGRESS_NO_GUARD \/ key = o.e) /\ OK(Tail(q), o.v, st)
    ELSE IF o.k = "start" THEN ~st /\ OK(Tail(q), key, TRUE)
    ELSE OK(Tail(q), key, st)

RECURSIVE FinalKey(_, _)
FinalKey(q, key) == IF q = <<>> THEN key ELSE FinalKey(Tail(q), IF Head(q).k = "key" THEN Head(q).v ELSE key)

OpsOf(q) == {q[i] : i \in 1..Len(q)}
TagsOf(q) == {o.t : o \in OpsOf(q)}
KeyTags(q) == {o.t : o \in {x \in OpsOf(q) : x.k = "key"}}
HasStart(q) == \E o \in OpsOf(q) : o.k = "start"
NRows(q) == Cardinality({i \in 1..Len(q) : q[i].k = "row"})

CanApply == OK(queue, sKey, sStarted)

Pass(o, key, st) == IF o.k = "key" THEN REGRESS_NO_GUARD \/ key = o.e ELSE IF o.k = "start" THEN ~st ELSE TRUE

\* Board.flush since 7cae635 / add071b: at the first operation whose guard fails, that operation and the others of its
\* together() group are dropped, and the rest is sent again, until a batch applies (board.py flush).
RECURSIVE FI(_, _, _, _)
FI(q, key, st, i) ==
  IF i > Len(q) THEN 0
  ELSE IF ~Pass(q[i], key, st) THEN i
  ELSE FI(q, IF q[i].k = "key" THEN q[i].v ELSE key, st \/ q[i].k = "start", i + 1)

Gone(q, i) == {j \in 1..Len(q) : j = i \/ (q[i].g # "none" /\ q[j].g = q[i].g)}
Remove(q, i) == SelectSeq([j \in 1..Len(q) |-> <<j, q[j]>>], LAMBDA x : x[1] \notin Gone(q, i))
Strip(q) == [j \in 1..Len(q) |-> q[j][2]]

RECURSIVE Iter(_)
Iter(q) == LET i == FI(q, sKey, sStarted, 1) IN IF i = 0 THEN q ELSE Iter(Strip(Remove(q, i)))

RECURSIVE FirstFail(_, _, _)
FirstFail(q, key, st) ==
  IF q = <<>> THEN {}
  ELSE LET o == Head(q) IN
    IF ~Pass(o, key, st) THEN {o.t}
    ELSE FirstFail(Tail(q), IF o.k = "key" THEN o.v ELSE key, st \/ o.k = "start")

\* What reaches the store, and what the Conflict names. Before 7cae635 a Conflict wrote nothing and named the first failure.
Sent == IF REGRESS_DROP_WHOLE_BATCH /\ ~CanApply THEN <<>> ELSE Iter(queue)
Named == IF REGRESS_DROP_WHOLE_BATCH THEN FirstFail(queue, sKey, sStarted) ELSE TagsOf(queue) \ TagsOf(Sent)

\* The store and C after a flush: the operations in Sent land; the others are named in the Conflict.
Applied ==
  /\ sKey' = FinalKey(Sent, sKey)
  /\ sStarted' = (sStarted \/ HasStart(Sent))
  /\ sAttempt' = (sAttempt \/ "c3" \in TagsOf(Sent))
  /\ sRows' = sRows + NRows(Sent)
  /\ landed' = landed \cup KeyTags(Sent)
  /\ reachedAt' = reachedAt \cup TagsOf(Sent)
  /\ droppedT' = droppedT \cup (IF CanApply THEN {} ELSE Named)
  /\ rowsProc' = rowsProc + NRows(Sent)
  /\ effected' = (effected \/ (Sent # <<>> /\ ~REGRESS_FLUSH_NOT_COUNTED))
  /\ cKey' = IF Sent = <<>> THEN cKey ELSE FinalKey(Sent, sKey)
  /\ cStarted' = IF Sent = <<>> THEN cStarted ELSE (sStarted \/ HasStart(Sent))
  /\ queue' = <<>>

Init ==
  /\ sKey = {} /\ sStarted = FALSE /\ sRows = 0 /\ sAsks = 0 /\ sDirect = 0
  /\ lockHolder = "none" /\ live = FALSE /\ spawns = 0 /\ landed = {}
  /\ pc = "snap" /\ run = 1 /\ restarted = FALSE /\ effected = FALSE /\ loaded = FALSE /\ stale = FALSE
  /\ snapKey = {} /\ cKey = {} /\ cStarted = FALSE /\ basis = {}
  /\ queue = <<>> /\ queued = {} /\ reachedAt = {} /\ exitKind = "none" /\ rowsProc = 0 /\ didDirect = FALSE
  /\ badEffect = FALSE /\ badRestart = FALSE /\ droppedT = {} /\ sAttempt = FALSE
  /\ wpc = (IF ALLOW_LOCKED_WRITER THEN "idle" ELSE "off") /\ bpc = (IF ALLOW_UNLOCKED_GUARDED THEN "idle" ELSE "off") /\ bBasis = {} /\ apc = (IF ALLOW_ASKS THEN "idle" ELSE "off")

Others == <<wpc, bpc, bBasis, apc, sAsks>>
CUnchanged(keep) == UNCHANGED keep

\* ------------------------------------------------------------------ C: the run.py command

\* Board.load: one `tg snapshot`.
CSnapshot ==
  /\ pc = "snap"
  /\ loaded' = TRUE /\ stale' = FALSE /\ snapKey' = sKey /\ cKey' = sKey /\ cStarted' = sStarted
  /\ pc' = "lock"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, lockHolder, live, spawns, landed, run, restarted, effected, basis,
                 queue, queued, reachedAt, exitKind, rowsProc, didDirect, badEffect, badRestart, droppedT, sAttempt>> /\ UNCHANGED Others

\* task_lock: flock, then board.expire (flush, mark stale).
CLock ==
  /\ pc = "lock" /\ lockHolder = "none"
  /\ lockHolder' = "C" /\ stale' = TRUE /\ pc' = "get"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, live, spawns, landed, run, restarted, effected, loaded, snapKey, cKey,
                 cStarted, basis, queue, queued, reachedAt, exitKind, rowsProc, didDirect, badEffect, badRestart, droppedT, sAttempt>>
  /\ UNCHANGED Others

\* run.show -> board.get: a stale task is read again (reload); the guard basis is what get() returns.
\* launch: a started task refuses; an open task with a live session is repaired (run.py 3803-3815).
CGet ==
  /\ pc = "get"
  /\ loaded' = TRUE /\ stale' = FALSE /\ cKey' = sKey /\ cStarted' = sStarted /\ basis' = sKey
  /\ pc' = IF sStarted THEN "refuse" ELSE IF live THEN "repair" ELSE "q1"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, lockHolder, live, spawns, landed, run, restarted, effected, snapKey,
                 queue, queued, reachedAt, exitKind, rowsProc, didDirect, badEffect, badRestart, droppedT, sAttempt>> /\ UNCHANGED Others

Built == IF ALLOW_STALE_DICT THEN snapKey ELSE basis

\* edit_meta of a guarded key (expect the basis) and a plain edit, queued and applied to the copy.
CQueue1 ==
  /\ pc = "q1"
  /\ queue' = queue \o <<KeyOp("c1", Built \cup {"c1"}, basis), PlainOp("p1")>>
  /\ queued' = queued \cup {"c1", "p1"}
  /\ basis' = Built \cup {"c1"} /\ cKey' = Built \cup {"c1"}
  /\ pc' = "ar1"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, lockHolder, live, spawns, landed, run, restarted, effected, loaded,
                 stale, snapKey, cStarted, reachedAt, exitKind, rowsProc, didDirect, badEffect, badRestart, droppedT, sAttempt>>
  /\ UNCHANGED Others

\* The same with the guarded write alone in its batch (no plain write beside it).
CQueue1Alone ==
  /\ pc = "q1"
  /\ queue' = queue \o <<KeyOp("c1", Built \cup {"c1"}, basis)>>
  /\ queued' = queued \cup {"c1"}
  /\ basis' = Built \cup {"c1"} /\ cKey' = Built \cup {"c1"}
  /\ pc' = "ar1"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, lockHolder, live, spawns, landed, run, restarted, effected, loaded,
                 stale, snapKey, cStarted, reachedAt, exitKind, rowsProc, didDirect, badEffect, badRestart, droppedT, sAttempt>>
  /\ UNCHANGED Others

\* Run.tg write (tg rm / dep / add): flushes the Board, writes, drops the copy and forgets the basis; since 7cae635 it
\* counts as an effect (run.py Run.tg 573-588).
CDirectWrite ==
  /\ ALLOW_DIRECT_WRITE /\ pc = "q1" /\ ~didDirect /\ queue = <<>>
  /\ sDirect' = sDirect + 1 /\ reachedAt' = reachedAt \cup {"direct"} /\ didDirect' = TRUE
  /\ effected' = (effected \/ ~REGRESS_DIRECT_NOT_COUNTED)
  /\ loaded' = FALSE /\ stale' = TRUE /\ pc' = "get"
  /\ UNCHANGED <<sKey, sStarted, sRows, lockHolder, live, spawns, landed, run, restarted, snapKey, cKey,
                 cStarted, basis, queue, queued, exitKind, rowsProc, badEffect, badRestart, droppedT, sAttempt>> /\ UNCHANGED Others

\* add_result: the row is queued between two flushes (run.py 661-671).
CQueueRow ==
  /\ pc = "ar2"
  /\ queue' = queue \o <<RowOp>> /\ queued' = queued \cup {"row"} /\ pc' = "ar3"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, lockHolder, live, spawns, landed, run, restarted, effected, loaded,
                 stale, snapKey, cKey, cStarted, basis, reachedAt, exitKind, rowsProc, didDirect, badEffect, badRestart, droppedT, sAttempt>>
  /\ UNCHANGED Others

\* file_message: after the row, the mailbox listing (a guarded key).
CQueue2 ==
  /\ pc = "q2"
  /\ queue' = queue \o <<KeyOp("c2", basis \cup {"c2"}, basis)>> /\ queued' = queued \cup {"c2"}
  /\ basis' = basis \cup {"c2"} /\ cKey' = basis \cup {"c2"} /\ pc' = "eff"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, lockHolder, live, spawns, landed, run, restarted, effected, loaded,
                 stale, snapKey, cStarted, reachedAt, exitKind, rowsProc, didDirect, badEffect, badRestart, droppedT, sAttempt>>
  /\ UNCHANGED Others

\* The outside effect (claude --bg): effect() flushed before it (state "eff" -> "spawn"), then effects += 1.
CSpawn ==
  /\ pc = "spawn"
  /\ badEffect' = (badEffect \/ queue # <<>>)
  /\ effected' = TRUE /\ spawns' = spawns + 1 /\ live' = TRUE /\ pc' = "after"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, lockHolder, landed, run, restarted, loaded, stale, snapKey, cKey,
                 cStarted, basis, queue, queued, reachedAt, exitKind, rowsProc, didDirect, badRestart, droppedT, sAttempt>>
  /\ UNCHANGED Others

\* After the spawn: board.start (expect open), attempt_edit (sessions appended, guarded) and a plain key.
CQueueAfter ==
  /\ pc = "after"
  /\ queue' = queue \o <<Grouped(StartOp), Grouped(KeyOp("c3", basis \cup {"c3"}, basis)), PlainOp("p2")>>
  /\ queued' = queued \cup {"start", "c3", "p2"}
  /\ basis' = basis \cup {"c3"} /\ cKey' = basis \cup {"c3"} /\ cStarted' = TRUE /\ pc' = "rel"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, lockHolder, live, spawns, landed, run, restarted, effected, loaded,
                 stale, snapKey, reachedAt, exitKind, rowsProc, didDirect, badEffect, badRestart, droppedT, sAttempt>>
  /\ UNCHANGED Others

\* launch's crash repair: a live session for an open task: start and the sessions entry.
CQueueRepair ==
  /\ pc = "repair"
  /\ queue' = queue \o <<Grouped(StartOp), Grouped(KeyOp("c3", basis \cup {"c3"}, basis))>>
  /\ queued' = queued \cup {"start", "c3"}
  /\ basis' = basis \cup {"c3"} /\ cKey' = basis \cup {"c3"} /\ cStarted' = TRUE /\ pc' = "rel"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, lockHolder, live, spawns, landed, run, restarted, effected, loaded,
                 stale, snapKey, reachedAt, exitKind, rowsProc, didDirect, badEffect, badRestart, droppedT, sAttempt>>
  /\ UNCHANGED Others

\* The flush points of a command that runs on: add_result (twice), effect(), the lock release, the end of execute.
FlushNext == [ar1 |-> "ar2", ar3 |-> "q2", eff |-> "spawn", rel |-> "unlock", end |-> "exitok"]
FlushPcs == DOMAIN FlushNext

CFlushOK ==
  /\ pc \in FlushPcs
  /\ ~(pc = "eff" /\ REGRESS_NO_EFFECT_FLUSH)
  /\ CanApply
  /\ Applied
  /\ pc' = FlushNext[pc]
  /\ UNCHANGED <<sDirect, lockHolder, live, spawns, run, restarted, loaded, stale, snapKey, basis, queued, exitKind,
                 didDirect, badEffect, badRestart>> /\ UNCHANGED Others

CSkipEffectFlush ==
  /\ pc = "eff" /\ REGRESS_NO_EFFECT_FLUSH /\ pc' = "spawn"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, lockHolder, live, spawns, landed, run, restarted, effected, loaded,
                 stale, snapKey, cKey, cStarted, basis, queue, queued, reachedAt, exitKind, rowsProc, didDirect,
                 badEffect, badRestart, droppedT, sAttempt>> /\ UNCHANGED Others

\* tg apply exits 3: the failing operations are dropped, the rest is applied; the Board drops its copy; Conflict.
CFlushConflict ==
  /\ pc \in FlushPcs
  /\ ~(pc = "eff" /\ REGRESS_NO_EFFECT_FLUSH)
  /\ ~CanApply
  /\ Applied
  /\ loaded' = FALSE /\ pc' = "conflicted"
  /\ UNCHANGED <<sDirect, lockHolder, live, spawns, run, restarted, stale, snapKey, basis, queued, exitKind,
                 didDirect, badEffect, badRestart>> /\ UNCHANGED Others

CUnlock ==
  /\ pc = "unlock" /\ lockHolder' = "none" /\ pc' = "end"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, live, spawns, landed, run, restarted, effected, loaded, stale, snapKey,
                 cKey, cStarted, basis, queue, queued, reachedAt, exitKind, rowsProc, didDirect, badEffect, badRestart, droppedT, sAttempt>>
  /\ UNCHANGED Others

\* execute: the lock goes (its release flush finds an empty queue); restart once while board.effects is 0,
\* else the Conflict ends the command (main flushes an empty queue, exit 6).
CRestart ==
  /\ pc = "conflicted"
  /\ ~restarted /\ ~effected
  /\ badRestart' = (badRestart \/ reachedAt # {})
  /\ lockHolder' = IF lockHolder = "C" THEN "none" ELSE lockHolder
  /\ restarted' = TRUE /\ effected' = FALSE /\ queue' = <<>> /\ queued' = {} /\ reachedAt' = {} /\ loaded' = FALSE
  /\ stale' = FALSE /\ basis' = {} /\ didDirect' = FALSE /\ droppedT' = {} /\ pc' = "snap"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, live, spawns, landed, run, snapKey, cKey, cStarted, exitKind, rowsProc,
                 badEffect, sAttempt>> /\ UNCHANGED Others

CConflictExit ==
  /\ pc = "conflicted"
  /\ (restarted \/ effected)
  /\ lockHolder' = IF lockHolder = "C" THEN "none" ELSE lockHolder
  /\ exitKind' = "conflict" /\ pc' = "exit"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, live, spawns, landed, run, restarted, effected, loaded, stale, snapKey,
                 cKey, cStarted, basis, queue, queued, reachedAt, rowsProc, didDirect, badEffect, badRestart, droppedT, sAttempt>>
  /\ UNCHANGED Others

\* A Refused (or an interrupt / bug) between two steps of the command.
\* Also at a flush point, before its flush: a refusal raised while writes are queued (publish sets `pushed`, then refuses).
RefusablePcs == {"q1", "ar1", "ar2", "ar3", "q2", "eff", "spawn", "after", "repair", "rel", "unlock", "end"}

CFail(kind) ==
  /\ pc \in RefusablePcs
  /\ (ALLOW_LOSS_ON_FAILED_FLUSH \/ CanApply)
  /\ exitKind' = kind /\ pc' = "failing"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, lockHolder, live, spawns, landed, run, restarted, effected, loaded,
                 stale, snapKey, cKey, cStarted, basis, queue, queued, reachedAt, rowsProc, didDirect, badEffect,
                 badRestart, droppedT, sAttempt>> /\ UNCHANGED Others

\* launch refuses a task that is already started.
CRefuseStarted ==
  /\ pc = "refuse"
  /\ exitKind' = "refused" /\ pc' = "failing"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, lockHolder, live, spawns, landed, run, restarted, effected, loaded,
                 stale, snapKey, cKey, cStarted, basis, queue, queued, reachedAt, rowsProc, didDirect, badEffect,
                 badRestart, droppedT, sAttempt>> /\ UNCHANGED Others

\* flush_at_release(failing=True) at the lock, then main's flush: a Conflict here is printed and swallowed; the
\* operations it did not drop were applied.
CFailFlush ==
  /\ pc = "failing" /\ ~REGRESS_NO_FINAL_FLUSH
  /\ Applied
  /\ loaded' = (loaded /\ CanApply)
  /\ lockHolder' = IF lockHolder = "C" THEN "none" ELSE lockHolder
  /\ pc' = "exit"
  /\ UNCHANGED <<sDirect, live, spawns, run, restarted, stale, snapKey, basis, queued, exitKind, didDirect,
                 badEffect, badRestart>> /\ UNCHANGED Others

CFailNoFlush ==
  /\ pc = "failing" /\ REGRESS_NO_FINAL_FLUSH
  /\ queue' = <<>> /\ loaded' = FALSE
  /\ lockHolder' = IF lockHolder = "C" THEN "none" ELSE lockHolder
  /\ pc' = "exit"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, live, spawns, landed, run, restarted, effected, stale, snapKey, cKey,
                 cStarted, basis, queued, reachedAt, exitKind, rowsProc, didDirect, badEffect, badRestart, droppedT,
                 sAttempt>>
  /\ UNCHANGED Others

CExitOK ==
  /\ pc = "exitok" /\ exitKind' = "ok" /\ pc' = "exit"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, lockHolder, live, spawns, landed, run, restarted, effected, loaded,
                 stale, snapKey, cKey, cStarted, basis, queue, queued, reachedAt, rowsProc, didDirect, badEffect,
                 badRestart, droppedT, sAttempt>> /\ UNCHANGED Others

\* The Manager runs the command again after a refusal, a crash or a Conflict exit (a new process).
CRerun ==
  /\ pc = "exit" /\ exitKind # "ok" /\ run = 1
  /\ run' = 2 /\ restarted' = FALSE /\ effected' = FALSE /\ loaded' = FALSE /\ stale' = FALSE /\ basis' = {}
  /\ queue' = <<>> /\ queued' = {} /\ reachedAt' = {} /\ exitKind' = "none" /\ rowsProc' = 0 /\ didDirect' = FALSE
  /\ droppedT' = {}
  /\ pc' = "snap"
  /\ UNCHANGED <<sKey, sStarted, sRows, sDirect, lockHolder, live, spawns, landed, snapKey, cKey, cStarted, badEffect,
                 badRestart, sAttempt>> /\ UNCHANGED Others

\* ------------------------------------------------------------------ the other actors

Store == <<droppedT, sAttempt, sKey, sStarted, sRows, sDirect, live, spawns, pc, run, restarted, effected, loaded, stale, snapKey, cKey,
           cStarted, basis, queue, queued, reachedAt, exitKind, rowsProc, didDirect, badEffect, badRestart, droppedT, sAttempt>>

WTakeLock ==
  /\ wpc = "idle" /\ lockHolder = "none"
  /\ lockHolder' = "W" /\ wpc' = "held"
  /\ UNCHANGED Store /\ UNCHANGED <<landed, bpc, bBasis, apc, sAsks>>

WAppend ==
  /\ wpc = "held"
  /\ sKey' = sKey \cup {"w"} /\ landed' = landed \cup {"w"} /\ lockHolder' = "none" /\ wpc' = "done"
  /\ UNCHANGED <<sStarted, sRows, sDirect, live, spawns, pc, run, restarted, effected, loaded, stale, snapKey, cKey,
                 cStarted, basis, queue, queued, reachedAt, exitKind, rowsProc, didDirect, badEffect, badRestart, droppedT, sAttempt>>
  /\ UNCHANGED <<bpc, bBasis, apc, sAsks>>

\* Before add071b: fill_usage reads, then writes with a guard, with no task lock.
BRead ==
  /\ REGRESS_FILL_USAGE_NO_LOCK
  /\ bpc = "idle" /\ bBasis' = sKey /\ bpc' = "read"
  /\ UNCHANGED Store /\ UNCHANGED <<lockHolder, landed, wpc, apc, sAsks>>

BApply ==
  /\ bpc = "read"
  /\ (ALLOW_LOSS_ON_FAILED_FLUSH \/ pc \notin {"failing"})
  /\ IF REGRESS_NO_GUARD \/ sKey = bBasis
       THEN /\ sKey' = bBasis \cup {"b"} /\ landed' = landed \cup {"b"} /\ bpc' = "done"
       ELSE /\ bpc' = "conflict" /\ UNCHANGED <<sKey, landed>>
  /\ UNCHANGED <<sStarted, sRows, sDirect, live, spawns, pc, run, restarted, effected, loaded, stale, snapKey, cKey,
                 cStarted, basis, queue, queued, reachedAt, exitKind, rowsProc, didDirect, badEffect, badRestart, droppedT, sAttempt>>
  /\ UNCHANGED <<lockHolder, wpc, bBasis, apc, sAsks>>

\* Since add071b (run.py fill_usage, fill_session_ids): take the task lock, read the entries again, write by entry id,
\* release (the release flushes). A busy lock: skip; the next record tries again.
BLock ==
  /\ ~REGRESS_FILL_USAGE_NO_LOCK
  /\ bpc = "idle" /\ lockHolder = "none"
  /\ lockHolder' = "B" /\ bpc' = "held"
  /\ UNCHANGED Store /\ UNCHANGED <<landed, wpc, bBasis, apc, sAsks>>

BSkip ==
  /\ ~REGRESS_FILL_USAGE_NO_LOCK
  /\ bpc = "idle" /\ lockHolder # "none" /\ bpc' = "skipped"
  /\ UNCHANGED Store /\ UNCHANGED <<lockHolder, landed, wpc, bBasis, apc, sAsks>>

BWrite ==
  /\ bpc = "held"
  /\ sKey' = sKey \cup {"b"} /\ landed' = landed \cup {"b"} /\ lockHolder' = "none" /\ bpc' = "done"
  /\ UNCHANGED <<sStarted, sRows, sDirect, live, spawns, pc, run, restarted, effected, loaded, stale, snapKey, cKey,
                 cStarted, basis, queue, queued, reachedAt, exitKind, rowsProc, didDirect, badEffect, badRestart, droppedT, sAttempt>>
  /\ UNCHANGED <<wpc, bBasis, apc, sAsks>>

AAsk ==
  /\ apc = "idle" /\ sAsks' = 1 /\ apc' = "done"
  /\ UNCHANGED Store /\ UNCHANGED <<sKey, lockHolder, landed, wpc, bpc, bBasis>>

CFinal == pc = "exit" /\ (exitKind = "ok" \/ run = 2)

Done ==
  /\ CFinal /\ wpc \in {"done", "off"} /\ bpc \in {"done", "conflict", "off", "skipped"} /\ apc \in {"done", "off"}
  /\ UNCHANGED vars

Next ==
  \/ CSnapshot \/ CLock \/ CGet \/ CQueue1 \/ CQueue1Alone \/ CDirectWrite \/ CQueueRow \/ CQueue2 \/ CSpawn \/ CQueueAfter
  \/ CQueueRepair \/ CFlushOK \/ CSkipEffectFlush \/ CFlushConflict \/ CUnlock \/ CRestart \/ CConflictExit
  \/ CFail("refused") \/ CFail("crash") \/ CRefuseStarted \/ CFailFlush \/ CFailNoFlush \/ CExitOK \/ CRerun
  \/ WTakeLock \/ WAppend \/ BRead \/ BApply \/ BLock \/ BSkip \/ BWrite \/ AAsk \/ Done

Spec == Init /\ [][Next]_vars

\* ------------------------------------------------------------------ rules

\* No lost update: every element whose write reached the store is still there.
NoLostUpdate == landed \subseteq sKey
\* No task starts twice: one worker session for the task.
NoDoubleStart == spawns <= 1
\* No outside effect runs while writes before it are still queued.
NoEffectWithQueuedWrites == ~badEffect
\* A refusal or a crash loses no write the command queued before it.
\* A write that a Conflict named to the operator (droppedT) is reported, not lost.
FailedExitKeepsWrites == (pc = "exit" /\ exitKind \in {"refused", "crash"}) => queued \subseteq reachedAt \cup droppedT
\* A Conflict exit loses no write the command queued before it (exit 6 is a refusal too).
ConflictExitKeepsWrites == (pc = "exit" /\ exitKind = "conflict") => queued \subseteq reachedAt \cup droppedT
\* When every actor is done, a started task has its attempt recorded (session, attempt, the sessions entry).
StartHasAttempt == (CFinal /\ wpc \in {"done", "off"} /\ bpc \in {"done", "conflict", "off", "skipped"}) => (sStarted => sAttempt)
\* One command (one process, restarts included) files its result row at most once.
NoRowTwice == rowsProc <= 1
\* No command restarts after one of its writes reached the store.
NoRestartAfterWrite == ~badRestart
=============================================================================
