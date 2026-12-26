---------------------------- MODULE Mailbox ----------------------------
\* The messages between a worker and the Manager, as scripts/run.py and scripts/mailbox.py deliver them. NOTES.md maps
\* each action to the code.
\*
\* Delivery: one post of the doorbell line to the socket of the attempt's check-in file. Else, for a worker that is not
\* busy, or with --interrupt, `claude stop` plus `claude --bg --resume`. A message for a busy worker that has no usable
\* address, or whose post was refused, stays pending. A post with no ack in time is delivered once more, by a resume. A
\* resume with no ack in time is not delivered again: the Manager gets the hint to stop the session.
\*
\* One task, up to MaxAttempts attempts. Each attempt has one worker session (w1, w2) and room for one
\* resume copy (c1, c2). The message rows are a sequence (the row order is the index); an ack is not a
\* row of its own here: it marks the rows it covers "acked" and moves the inbox cursor (lastAck).
\* The delivery state (`via` in the mailbox meta) and Carried are run.py's task meta. The model has no time: a post or a
\* resume may count as late at any moment.
\*
\* Switches. ALLOW_*: what the world (or the operator) can do; a fault spends one unit of MaxFaults. FIX_* and IMPL_*:
\* a mechanism of the code; a need-* config turns one off to show that a rule needs it. CLI_*: facts about the Claude CLI.
\* TRACK_NEW_RULES: record the history that the rules 10 to 13 read.
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS
  MaxAttempts,          \* 1, 2 or 3 (run.py allows 3)
  ASKS,                 \* blocking asks per attempt: 0 or 1 (asks_per_attempt is 3)
  MaxSteers,            \* steers the Manager files in the whole run
  MaxFaults,            \* how many environment faults one behaviour may contain
  DESIGN_SID_CHECK,     \* step 2 posts only when .addr session_id = the agents row's sessionId and .addr is newer than the row's start
  MANAGER_STOPS,        \* the Manager may run `run.py stop` on an attempt in progress at any time (FALSE: only when a hint names it)
  MANAGER_INTERRUPTS,   \* the Manager may file a steer with --interrupt: no post, stop plus resume even when the worker is busy
  ALLOW_DIE,            \* a worker process dies; its conversation is kept or lost
  ALLOW_SUP_STOP,       \* the supervisor stops an idle unattended session: no pid, conversation kept
  ALLOW_ACCOUNT_FAIL,   \* the worker's account fails; a later resume starts and fails at once
  ALLOW_PID_REUSE,      \* a gone process's pid is reused, so its socket path now belongs to another process
  ALLOW_NO_CHECKIN,     \* a process starts but the SessionStart checkin does not run (L1/L4 not confirmed)
  ALLOW_SOCKET_HOLD,    \* a socket post "succeeds" but the worker holds the message (bypass, hold, format change)
  ALLOW_OPERATOR,       \* the operator runs `run.py steer --by operator` from a terminal, concurrently (9.8)
  ALLOW_SUPERSEDE,      \* the Manager may give a second answer with --supersede
  FIX_ASK_OPEN_UNTIL_ACK,  \* record treats an ask as open until its answer is acked, not until an answer row exists
  FIX_CARRY_ON_EVERY_END,  \* every attempt end (report, DIED, failed row, launch) marks its messages Carried, not only stop/close/abandon
  FIX_DELIVER_OWN_ATTEMPT, \* deliver targets the message's own attempt and drops (carries) a message whose attempt has ended
  FIX_SUPERSEDE_SETTLES,   \* when the newer answer is acked, the older answers of that ask are settled (superseded)
  FIX_INBOX_UNACKED,       \* inbox prints every unacked row of the attempt, not only rows after the last ack
  FIX_STEER_REFUSES_ENDED, \* run.py steer refuses once the attempt has an end row (a report), even if a process is live
  FIX_REPORT_CHECK_ATOMIC, \* the report command itself refuses while a steer is unacked (check and file are one step)
  FIX_DELIVER_LOCK,        \* one run.py lock per task: a deliver, and every command that stops sessions or files an end row, waits for a running deliver
  \* ---- the code beyond the basic design, and the CLI
  IMPL_RESUME_COPIES,      \* every deliver resume starts a copy: resume_with passes --settings, and the CLI copies on any flag
  IMPL_COPY_NOTE_MISSED,   \* run.py looks for the note: line on stdout; the CLI prints it on stderr: the copy is not recorded,
                           \* the row is marked delivered by resume, the original stays the attempt's session
  IMPL_HOLDS,              \* record files no DIED while `holds`: an ask open until its newest answer is acked, or an unacked
                           \* answer or steer whose delivery is pending or socket; a resume-delivered one does not hold
  IMPL_SALVAGE,            \* the worker writes its report file before the report command (wst "checked"); record files that
                           \* report (salvage) instead of DIED when the turn is over with no task row
  IMPL_LIVE_ROWS,          \* steer and stop act on a live row: busy, or idle and waiting on an ask; steer also when the thread holds
  IMPL_DETAILS,            \* a failed row goes to salvage or DIED
  IMPL_PRUNE_META,         \* launch drops the mailbox meta of earlier attempts after it renders the brief; abandon drops it all;
                           \* the brief's thread (carried_text) counts only answers and steers that the meta lists
  ALLOW_RELAUNCH,          \* the operator runs `run.py launch <id> --attempt n+1` after an abandon
  CLI_COPY_IN_WORKTREE,    \* the copy's row has its cwd in the task worktree: run.py ties it to the task by folder and targets it
                           \* (FALSE: run.py does not see it, the live check's reading)
  CLI_WAKE_KEEPS_START,    \* an in-place resume does not change the row's startedAt: an .addr from before the wake looks fresh
  FIX_ADDR_AFTER_WAKE,     \* an .addr written before the wake is never used
  FIX_SALVAGE_REFUSES_UNACKED_STEER, \* salvage files no report while a steer has no ack (DIED instead)
  TRACK_NEW_RULES,         \* record the history that the rules 10 to 13 read (bad)
  FIX_FAILED_ENDS,         \* a failed row of the current attempt ends it even while the thread holds
                           \* (salvage or a FAILED row, carried); deliver never resumes a failed row
  FIX_STOP_OPEN_THREAD,    \* run.py stop also accepts the attempt's session with no live row when its thread holds
  ALLOW_NO_EXIT,           \* a process does not exit after `claude stop` (wait_for_exit gives up); spends a fault
  ALLOW_ROW_GONE,          \* a fault: the attempt's session disappears from `claude agents` (no row at all)
  ROW_GONE_KEEPS_PROCESS,  \* the session's process keeps running after its row is gone (FALSE: it is gone too)
  ALLOW_ABANDON_OPEN,      \* the Manager may abandon an attempt that has no end row (cmd_abandon needs only in_progress)
  FIX_NO_ROW_ENDS,         \* an attempt whose session has no row: record files DIED and carries, even while it holds
                           \* (with FIX_NO_ROW_RESUMES: only when its conversation is lost)
  FIX_NO_ROW_RESUMES,      \* deliver resumes a session with no row by its recorded sessionId; steer and stop accept it
  FIX_ABANDON_ENDS,        \* abandon of an attempt with no end row files its end row (and carries)
  CLI_ROW_LAG,             \* right after an in-place resume, the row still reads "no process" for one read
  FIX_RESUMED_HOLDS        \* an attempt that run.py just resumed holds for the rest of the command (no end row)

ASSUME MaxAttempts \in {1, 2, 3} /\ ASKS \in {0, 1} /\ MaxSteers \in Nat /\ MaxFaults \in Nat

VARIABLES
  attempt,      \* the current attempt (attempt meta)
  ends,         \* ends[a]: the end row of attempt a: "none", "report" (the worker's result), "DIED"
                \* (also stands for stuck and a ghost end: record's Manager rows), "FAILED" (a failed row,
                \* the profiles spec's handling), "STOPPED" (run.py stop)
  taskEnd,      \* "no", "closed" (close after a report), "abandoned"
  proc,         \* proc[s]: the process of session s: "unborn", "none" (no pid: parked, stopped, dead,
                \* ghost), "busy", "idle" (turn over, process alive), "failed" (resumed, failed at once)
  conv,         \* conv[s]: the conversation on disk: "kept" or "lost"
  wst,          \* wst[s]: where the worker is in its brief: "work", "wait" (blocking ask filed, turn ended),
                \* "checked" (check-report passed, the report is next), "done" (report filed)
  bell,         \* bell[s]: a doorbell (socket post or resume prompt) is in session s, not yet read
  seen,         \* seen[s]: the rows the worker's last `inbox` printed, not yet acked
  cur,          \* cur[a]: the session id run.py has recorded for attempt a (sessions meta)
  addr,         \* addr[a]: the .addr checkin file of attempt a: [sid, cur (the socket path still belongs
                \* to the process that wrote it), reused (that path now belongs to another process),
                \* fresh (the file is newer than the start of the sid's current process)]
  msgs,         \* the message rows: [kind, att, re (the ask an answer answers), st]; st is `via` (pending, socket,
                \* resume), copied (a resume started a copy), acked, carried or superseded
  lastAck,      \* lastAck[a]: rows 1..lastAck[a] come before the attempt's newest ack row (inbox cursor)
  acct,         \* the worker's account: "ok" or "failed"
  faults,       \* environment faults so far
  dpc,          \* dpc[d]: where deliverer d (the Manager's run.py, the operator's run.py) is in deliver
  dmsg,         \* dmsg[d]: the row it delivers
  dsess,        \* dsess[d]: the session it stopped and will resume
  mgrSteers,    \* steers the Manager filed
  opSteers,     \* steers the operator filed
  stray,        \* where doorbells went that should not have: "otherAttempt", "otherProcess", "endedAttempt"
  resumeOverProc, \* deliver ran --bg --resume while the session still had a process
  overflow,     \* a second copy was needed for one attempt: beyond what the model tracks
  untracked,    \* copies that run.py did not record in the sessions meta
  bad,          \* history for the rules 10 to 13: "endOverBusy", "reportOverSteer", "settledShownOpen", "carriedLost"
  metaGone,     \* the attempts whose mailbox meta entries run.py has dropped (launch prune, abandon)
  noExit,       \* sessions whose process does not exit after `claude stop` (ALLOW_NO_EXIT)
  rowGone,      \* sessions that `claude agents` no longer lists (ALLOW_ROW_GONE)
  lag           \* sessions resumed in place whose row still reads "no process" until the Manager's next step (CLI_ROW_LAG)

vars == <<attempt, ends, taskEnd, proc, conv, wst, bell, seen, cur, addr, msgs, lastAck, acct,
          faults, dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow, untracked, bad, metaGone, noExit,
          rowGone, lag>>
newVars == <<untracked, bad, metaGone, noExit, rowGone>>

\* ---------------------------------------------------------------- values

Attempts == 1..MaxAttempts
\* Each attempt has two session slots: the original and room for one resume copy. With IMPL_RESUME_COPIES a
\* copy may take the other slot again once the session in it has no process.
Orig(a) == <<"w1", "w2", "w3">>[a]
CopyOf(a) == <<"c1", "c2", "c3">>[a]
SessOf(a) == {Orig(a), CopyOf(a)}
Sids == UNION {SessOf(a) : a \in Attempts}
AttOf == [s \in Sids |-> CHOOSE a \in Attempts : s \in SessOf(a)]
Other(s) == IF s = Orig(AttOf[s]) THEN CopyOf(AttOf[s]) ELSE Orig(AttOf[s])
NoSid == "none"
Deliverers == {"mgr", "op"}
AnswersPerAsk == IF ALLOW_SUPERSEDE THEN 2 ELSE 1
MaxMsgs == MaxAttempts * ASKS * (1 + AnswersPerAsk) + MaxSteers + (IF ALLOW_OPERATOR THEN 1 ELSE 0)
NoAddr == [sid |-> NoSid, cur |-> FALSE, reused |-> FALSE, fresh |-> FALSE]
NewMail(k, a, r) == [kind |-> k, att |-> a, re |-> r, st |-> "pending"]
MaxOf(S) == CHOOSE x \in S : \A y \in S : y <= x
BadIf(b, F) == IF TRACK_NEW_RULES THEN b \cup F ELSE b

\* ---------------------------------------------------------------- derived

Ids == 1..Len(msgs)
Alive(s) == proc[s] \in {"busy", "idle"}
IsMail(i) == msgs[i].kind \in {"answer", "steer"}
Settled(i) == msgs[i].st \in {"acked", "carried", "superseded"}
\* The attempt has an end row, or the Manager has moved past it.
AttemptEnded(a) == a < attempt \/ ends[a] # "none" \/ taskEnd # "no"
\* The Manager has moved past the attempt: the next attempt runs, or the task is over.
AttemptOver(a) == a < attempt \/ taskEnd # "no"
AsksOf(a) == {i \in Ids : msgs[i].kind = "ask" /\ msgs[i].att = a}
AnswersTo(k) == {i \in Ids : msgs[i].kind = "answer" /\ msgs[i].re = k}
AskAcked(k) == \E i \in AnswersTo(k) : msgs[i].st = "acked"
NewerAnswer(i) == msgs[i].kind = "answer" /\ \E j \in AnswersTo(msgs[i].re) : j > i
\* What record_in_progress reads as "an open blocking ask" of attempt a.
\* As written: an ask row with no answer row. FIX: until the answer is acked.
AskOpenForRecord(a) ==
  \E k \in AsksOf(a) : IF FIX_ASK_OPEN_UNTIL_ACK THEN ~AskAcked(k) ELSE AnswersTo(k) = {}
\* mailbox.py inbox: answer and steer rows of this task and attempt that come after the last ack.
Inbox(a) == {i \in Ids : IsMail(i) /\ msgs[i].att = a /\ ~Settled(i) /\ (FIX_INBOX_UNACKED \/ i > lastAck[a])}
\* check-report: a steer of the attempt with no ack.
UnackedSteers(a) == {i \in Ids : msgs[i].kind = "steer" /\ msgs[i].att = a /\ msgs[i].st \notin {"acked", "carried"}}
\* A doorbell for rows I lands in session s: where it should not.
StrayOf(I, s) ==
  (IF \E i \in I : msgs[i].att # AttOf[s] THEN {"otherAttempt"} ELSE {})
  \cup (IF I # {} /\ AttemptEnded(AttOf[s]) THEN {"endedAttempt"} ELSE {})
\* ---- what the code reads
\* Thread.blocking: an ask stays open until its newest answer is acked.
Blocking(a) ==
  \E k \in AsksOf(a) :
     IF AnswersTo(k) = {} THEN TRUE ELSE msgs[MaxOf(AnswersTo(k))].st # "acked"
\* Thread.holds, which cmd_steer reads: blocking, or any answer or steer with no ack.
ThreadHolds(a) == Blocking(a) \/ \E i \in Ids : IsMail(i) /\ msgs[i].att = a /\ msgs[i].st \notin {"acked", "superseded"}
\* record's holds: blocking, or an unacked row that is pending or posted. A row delivered by resume does not hold.
RecordHolds(a) ==
  \/ Blocking(a)
  \/ \E i \in Ids : IsMail(i) /\ msgs[i].att = a /\ ~Settled(i) /\ msgs[i].st \in {"pending", "socket"}
\* Session.live: a row with a running turn, or a parked asker (state blocked). A row whose turn is over
\* (state done), a stopped row and a failed row have ended. A dead process (a young ghost) is merged into "ended":
\* the model has no time, and after 30 quiet minutes the code ends it too.
RowLive(s) == proc[s] = "busy" \/ (proc[s] = "idle" /\ wst[s] = "wait")
\* What run.py sees: a copy that it did not record is invisible unless its row is tied to the task by its folder.
Visible(s) == (s \notin untracked \/ CLI_COPY_IN_WORKTREE) /\ s \notin rowGone
VisibleSet(S) == {s \in S : Visible(s)}

\* run.py steer refuses "a task with no live worker in its current attempt". The code (cmd_steer)
\* refuses an attempt with a task row, and a worker whose row is not live unless its thread holds.
SteerAllowed ==
  /\ taskEnd = "no"
  /\ IF IMPL_LIVE_ROWS
       THEN ends[attempt] = "none" /\ (cur[attempt] \notin rowGone \/ FIX_NO_ROW_RESUMES) /\ (RowLive(cur[attempt]) \/ ThreadHolds(attempt))
       ELSE /\ \E s \in SessOf(attempt) : Alive(s)
            /\ FIX_STEER_REFUSES_ENDED => ends[attempt] = "none"
\* With the lock, a deliver starts, and record's DIED / failed rows, launch, close, abandon and stop run,
\* only when no deliver runs.
LockFree == FIX_DELIVER_LOCK => \A e \in Deliverers : dpc[e] = "idle"

CarryAtt(ms, a) ==
  [j \in 1..Len(ms) |->
     IF ms[j].att = a /\ ms[j].kind \in {"answer", "steer"} /\ ms[j].st \notin {"acked", "carried", "superseded"}
     THEN [ms[j] EXCEPT !.st = "carried"] ELSE ms[j]]
CarryIf(ms, a) == IF FIX_CARRY_ON_EVERY_END THEN CarryAtt(ms, a) ELSE ms

\* Processes. A stop or an exit ends the process; the socket file no longer belongs to it.
StopSet(p, S) == [s \in Sids |-> IF s \in S /\ p[s] \in {"busy", "idle"} THEN "none" ELSE p[s]]
AddrStop(ad, S) == [a \in Attempts |-> IF ad[a].sid \in S THEN [ad[a] EXCEPT !.cur = FALSE] ELSE ad[a]]
\* A process of session s starts. The SessionStart hook (matchers startup and resume) writes the .addr
\* file with the new socket and the session id. Without the checkin the file stays: when it
\* names s, it is now older than s's start and its socket path is the old process's. `wake`: an in-place resume of s;
\* if the CLI keeps the row's startedAt then, the old file still passes the freshness check (unless A.3 is fixed).
AddrStart(ad, s, ci, wake) ==
  IF ci THEN [ad EXCEPT ![AttOf[s]] = [sid |-> s, cur |-> TRUE, reused |-> FALSE, fresh |-> TRUE]]
  ELSE IF ad[AttOf[s]].sid = s
       THEN [ad EXCEPT ![AttOf[s]].fresh = IF wake /\ CLI_WAKE_KEEPS_START /\ ~FIX_ADDR_AFTER_WAKE THEN @ ELSE FALSE,
                       ![AttOf[s]].cur = FALSE]
  ELSE ad
\* The brief of attempt n (render -> carried_text): the thread of the newest earlier attempt E with
\* message rows. With E's meta gone, every ask of E reads OPEN and no answer or steer of E is pasted.
\* "settledShownOpen": an ask whose answer was acked is shown OPEN. "carriedLost": E is the attempt that just ended
\* and an answer or steer of it with no ack is not pasted (Carried means "the next brief pastes it").
BriefFlaws(n) ==
  LET withRows == {e \in 1..(n - 1) : \E i \in Ids : msgs[i].att = e}
      E == MaxOf(withRows)
  IN IF ~IMPL_PRUNE_META THEN {} ELSE IF withRows = {} THEN {} ELSE IF E \notin metaGone THEN {}
     ELSE (IF \E k \in AsksOf(E) : AskAcked(k) THEN {"settledShownOpen"} ELSE {})
          \cup (IF E = n - 1 /\ \E i \in Ids : IsMail(i) /\ msgs[i].att = E /\ msgs[i].st \notin {"acked", "superseded"}
                THEN {"carriedLost"} ELSE {})
\* launch drops the mailbox meta of the attempts before n, after it renders the brief.
PruneBefore(n) == IF IMPL_PRUNE_META THEN metaGone \cup {e \in Attempts : e < n} ELSE metaGone
CheckinChoices == IF ALLOW_NO_CHECKIN /\ faults < MaxFaults THEN {TRUE, FALSE} ELSE {TRUE}
HoldChoices == IF ALLOW_SOCKET_HOLD /\ faults < MaxFaults THEN {FALSE, TRUE} ELSE {FALSE}

\* ---------------------------------------------------------------- init

Init ==
  /\ attempt = 1
  /\ ends = [a \in Attempts |-> "none"]
  /\ taskEnd = "no"
  /\ proc = [s \in Sids |-> IF s = "w1" THEN "busy" ELSE "unborn"]
  /\ conv = [s \in Sids |-> "kept"]
  /\ wst = [s \in Sids |-> "work"]
  /\ bell = [s \in Sids |-> FALSE]
  /\ seen = [s \in Sids |-> {}]
  /\ cur = [a \in Attempts |-> Orig(a)]
  /\ addr = [a \in Attempts |-> IF a = 1 THEN [sid |-> "w1", cur |-> TRUE, reused |-> FALSE, fresh |-> TRUE] ELSE NoAddr]
  /\ msgs = <<>>
  /\ lastAck = [a \in Attempts |-> 0]
  /\ acct = "ok"
  /\ faults = 0
  /\ dpc = [d \in Deliverers |-> "idle"]
  /\ dmsg = [d \in Deliverers |-> 0]
  /\ dsess = [d \in Deliverers |-> NoSid]
  /\ mgrSteers = 0
  /\ opSteers = 0
  /\ stray = {}
  /\ resumeOverProc = FALSE
  /\ overflow = FALSE
  /\ untracked = {}
  /\ bad = {}
  /\ metaGone = {}
  /\ noExit = {}
  /\ rowGone = {}
  /\ lag = {}

\* ---------------------------------------------------------------- the worker

\* mailbox.py ask: file the ask row (OPEN), end the turn with "Waiting for answer to ask #N" (worker.md, Asking).
WorkerAsks(s) ==
  /\ proc[s] = "busy" /\ wst[s] = "work" /\ seen[s] = {}
  /\ Cardinality(AsksOf(AttOf[s])) < ASKS
  /\ msgs' = Append(msgs, [kind |-> "ask", att |-> AttOf[s], re |-> 0, st |-> "open"])
  /\ wst' = [wst EXCEPT ![s] = "wait"]
  /\ proc' = [proc EXCEPT ![s] = "idle"]
  /\ UNCHANGED <<attempt, ends, taskEnd, conv, bell, seen, cur, addr, lastAck, acct, faults,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED newVars
  /\ UNCHANGED lag

\* mailbox.py inbox: after a doorbell (a post wakes an idle session; a resume prompt), or at
\* a checkpoint (after a commit, before REPORT). It prints this attempt's rows only.
WorkerReadsInbox(s) ==
  LET a == AttOf[s] IN
  /\ Alive(s) /\ seen[s] = {}
  /\ bell[s] \/ (proc[s] = "busy" /\ Inbox(a) # {})
  /\ seen' = [seen EXCEPT ![s] = Inbox(a)]
  /\ bell' = [bell EXCEPT ![s] = FALSE]
  /\ wst' = [wst EXCEPT ![s] = IF @ = "checked" /\ Inbox(a) # {} THEN "work" ELSE @]
  \* Something to act on: the turn goes on. Nothing: a waiting or reported worker ends its turn again.
  /\ proc' = [proc EXCEPT ![s] = IF Inbox(a) # {} \/ wst[s] \in {"work", "checked"} THEN "busy" ELSE "idle"]
  /\ UNCHANGED <<attempt, ends, taskEnd, conv, cur, addr, msgs, lastAck, acct, faults,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED newVars
  /\ UNCHANGED lag

\* mailbox.py ack: one ack row per row it read; for an ask with two answers it acks the latest it read
\*. The ack rows come after every row filed so far, which moves the inbox cursor.
WorkerAcks(s) ==
  LET a == AttOf[s]
      isAns(x, k) == msgs[x].kind = "answer" /\ msgs[x].re = k
      latest(k) == CHOOSE j \in seen[s] : isAns(j, k) /\ \A x \in seen[s] : isAns(x, k) => x <= j
      toAck == {i \in seen[s] : ~Settled(i) /\ (msgs[i].kind = "answer" => i = latest(msgs[i].re))}
      ackedAsks == {msgs[i].re : i \in {j \in toAck : msgs[j].kind = "answer"}}
      newW == IF wst[s] = "wait" /\ (\E k \in AsksOf(a) : k \in ackedAsks) THEN "work"
              ELSE IF wst[s] = "checked" /\ toAck # {} THEN "work"
              ELSE wst[s]
  IN
  /\ proc[s] = "busy" /\ seen[s] # {}
  /\ msgs' = [j \in Ids |->
                IF j \in toAck THEN [msgs[j] EXCEPT !.st = "acked"]
                ELSE IF FIX_SUPERSEDE_SETTLES /\ msgs[j].kind = "answer" /\ msgs[j].re \in ackedAsks /\ ~Settled(j)
                     THEN [msgs[j] EXCEPT !.st = "superseded"]
                ELSE msgs[j]]
  /\ lastAck' = IF toAck = {} THEN lastAck ELSE [lastAck EXCEPT ![a] = Len(msgs)]
  /\ seen' = [seen EXCEPT ![s] = {}]
  /\ wst' = [wst EXCEPT ![s] = newW]
  /\ proc' = [proc EXCEPT ![s] = IF newW \in {"wait", "done"} THEN "idle" ELSE "busy"]
  /\ UNCHANGED <<attempt, ends, taskEnd, conv, bell, cur, addr, acct, faults,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED newVars
  /\ UNCHANGED lag

\* check-report: refuses while a steer of the attempt has no ack. A doorbell that arrived
\* between tool calls is read first.
CanReport(s) ==
  /\ proc[s] = "busy" /\ seen[s] = {} /\ ~bell[s]
  /\ UnackedSteers(AttOf[s]) = {}

\* With IMPL_SALVAGE, "checked" also means: the report file is written (worker.md REPORT: write the file, run
\* check-report, then the report command), so record can salvage it.
WorkerChecksReport(s) ==
  /\ ~FIX_REPORT_CHECK_ATOMIC \/ IMPL_SALVAGE
  /\ wst[s] = "work" /\ CanReport(s)
  /\ wst' = [wst EXCEPT ![s] = "checked"]
  /\ UNCHANGED <<attempt, ends, taskEnd, proc, conv, bell, seen, cur, addr, msgs, lastAck, acct, faults,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED newVars
  /\ UNCHANGED lag

\* The worker files its result row and ends its turn. A late report of an attempt that already has an
\* end row changes no end row. The code: mailbox.py cmd_report, check and file under the task lock.
WorkerReports(s) ==
  LET a == AttOf[s] IN
  /\ IF FIX_REPORT_CHECK_ATOMIC THEN wst[s] = (IF IMPL_SALVAGE THEN "checked" ELSE "work") /\ CanReport(s)
     ELSE wst[s] = "checked" /\ proc[s] = "busy" /\ seen[s] = {} /\ ~bell[s]
  /\ wst' = [wst EXCEPT ![s] = "done"]
  /\ proc' = [proc EXCEPT ![s] = "idle"]
  /\ IF a = attempt /\ ends[a] = "none" /\ taskEnd = "no"
     THEN /\ ends' = [ends EXCEPT ![a] = "report"]
          /\ msgs' = CarryIf(msgs, a)
          /\ bad' = BadIf(bad, IF UnackedSteers(a) # {} THEN {"reportOverSteer"} ELSE {})
     ELSE UNCHANGED <<ends, msgs, bad>>
  /\ UNCHANGED <<attempt, taskEnd, conv, bell, seen, cur, addr, lastAck, acct, faults,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED <<untracked, metaGone, noExit, rowGone>>
  /\ UNCHANGED lag

\* ---------------------------------------------------------------- the environment

\* The worker process dies; the conversation is kept or lost.
Die(s) ==
  /\ ALLOW_DIE /\ faults < MaxFaults /\ taskEnd = "no" /\ Alive(s)
  /\ \E c \in {"kept", "lost"} : conv' = [conv EXCEPT ![s] = c]
  /\ proc' = [proc EXCEPT ![s] = "none"]
  /\ bell' = [bell EXCEPT ![s] = FALSE]
  /\ seen' = [seen EXCEPT ![s] = {}]
  /\ addr' = AddrStop(addr, {s})
  /\ faults' = faults + 1
  /\ UNCHANGED <<attempt, ends, taskEnd, wst, cur, msgs, lastAck, acct,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED newVars
  /\ UNCHANGED lag

\* The supervisor stops an idle session with no terminal after about 1 hour.
SupervisorStops(s) ==
  /\ ALLOW_SUP_STOP /\ faults < MaxFaults /\ taskEnd = "no" /\ proc[s] = "idle"
  /\ proc' = [proc EXCEPT ![s] = "none"]
  /\ bell' = [bell EXCEPT ![s] = FALSE]
  /\ seen' = [seen EXCEPT ![s] = {}]
  /\ addr' = AddrStop(addr, {s})
  /\ faults' = faults + 1
  /\ UNCHANGED <<attempt, ends, taskEnd, conv, wst, cur, msgs, lastAck, acct,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED newVars
  /\ UNCHANGED lag

\* "Credit balance too low": from now on a resume starts and fails at once.
AccountFails ==
  /\ ALLOW_ACCOUNT_FAIL /\ faults < MaxFaults /\ taskEnd = "no" /\ acct = "ok"
  /\ acct' = "failed"
  /\ faults' = faults + 1
  /\ UNCHANGED <<attempt, ends, taskEnd, proc, conv, wst, bell, seen, cur, addr, msgs, lastAck,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED newVars
  /\ UNCHANGED lag

\* The pid in the .addr socket path is reused: /tmp/cc-socks/<pid>.sock now belongs to another process.
PidReused(a) ==
  /\ ALLOW_PID_REUSE /\ faults < MaxFaults /\ taskEnd = "no"
  /\ addr[a].sid # NoSid /\ ~addr[a].cur /\ ~addr[a].reused
  /\ addr' = [addr EXCEPT ![a].reused = TRUE]
  /\ faults' = faults + 1
  /\ UNCHANGED <<attempt, ends, taskEnd, proc, conv, wst, bell, seen, cur, msgs, lastAck, acct,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED newVars
  /\ UNCHANGED lag

\* A process stops answering `claude stop`: from now on a stop from deliver does not end it.
ProcessIgnoresStop(s) ==
  /\ ALLOW_NO_EXIT /\ faults < MaxFaults /\ taskEnd = "no" /\ Alive(s) /\ s \notin noExit
  /\ noExit' = noExit \cup {s}
  /\ faults' = faults + 1
  /\ UNCHANGED <<attempt, ends, taskEnd, proc, conv, wst, bell, seen, cur, addr, msgs, lastAck, acct,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow, untracked, bad, metaGone,
                 rowGone, lag>>

\* The attempt's session disappears from `claude agents`: removed, pruned, never
\* recorded. The conversation is kept or lost; the process ends too unless ROW_GONE_KEEPS_PROCESS.
RowGone(s) ==
  /\ ALLOW_ROW_GONE /\ faults < MaxFaults /\ taskEnd = "no" /\ s \notin rowGone /\ proc[s] # "unborn"
  /\ rowGone' = rowGone \cup {s}
  /\ \E c \in {conv[s], "lost"} : conv' = [conv EXCEPT ![s] = c]
  /\ proc' = IF ROW_GONE_KEEPS_PROCESS THEN proc ELSE StopSet(proc, {s})
  /\ bell' = IF ROW_GONE_KEEPS_PROCESS THEN bell ELSE [bell EXCEPT ![s] = FALSE]
  /\ seen' = IF ROW_GONE_KEEPS_PROCESS THEN seen ELSE [seen EXCEPT ![s] = {}]
  /\ addr' = IF ROW_GONE_KEEPS_PROCESS THEN addr ELSE AddrStop(addr, {s})
  /\ faults' = faults + 1
  /\ UNCHANGED <<attempt, ends, taskEnd, wst, cur, msgs, lastAck, acct, dpc, dmsg, dsess, mgrSteers, opSteers,
                 stray, resumeOverProc, overflow, untracked, bad, metaGone, noExit, lag>>

\* ---------------------------------------------------------------- the Manager's run.py commands

\* run.py answer: refuses an ask of an ended attempt, and a second answer without --supersede.
\* Files the answer row, then runs deliver in the same command.
Answer(k) ==
  /\ dpc["mgr"] = "idle" /\ LockFree /\ taskEnd = "no"
  /\ k \in Ids /\ msgs[k].kind = "ask" /\ msgs[k].att = attempt /\ ends[attempt] = "none"
  /\ Cardinality(AnswersTo(k)) < AnswersPerAsk
  /\ msgs' = Append(msgs, NewMail("answer", attempt, k))
  /\ dpc' = [dpc EXCEPT !["mgr"] = "decide"]
  /\ dmsg' = [dmsg EXCEPT !["mgr"] = Len(msgs) + 1]
  /\ UNCHANGED <<attempt, ends, taskEnd, proc, conv, wst, bell, seen, cur, addr, lastAck, acct, faults,
                 dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED newVars
  /\ lag' = {}

\* Only the first answer gets fairness (live.cfg): a supersede is the Manager's choice.
FirstAnswer(k) == k \in Ids /\ AnswersTo(k) = {} /\ Answer(k)

\* run.py steer: refuses a task with no live worker in its current attempt. Files the steer
\* row (SENT), then runs deliver.
ManagerSteers ==
  /\ dpc["mgr"] = "idle" /\ LockFree /\ mgrSteers < MaxSteers /\ SteerAllowed
  /\ msgs' = Append(msgs, NewMail("steer", attempt, 0))
  /\ \E mode \in (IF MANAGER_INTERRUPTS THEN {"decide", "interrupt"} ELSE {"decide"}) : dpc' = [dpc EXCEPT !["mgr"] = mode]
  /\ dmsg' = [dmsg EXCEPT !["mgr"] = Len(msgs) + 1]
  /\ mgrSteers' = mgrSteers + 1
  /\ UNCHANGED <<attempt, ends, taskEnd, proc, conv, wst, bell, seen, cur, addr, lastAck, acct, faults,
                 dsess, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED newVars
  /\ lag' = {}

\* The operator's `run.py steer --by operator` from a terminal (9.8): a second run.py, concurrent with the Manager's.
OperatorSteers ==
  /\ ALLOW_OPERATOR /\ dpc["op"] = "idle" /\ LockFree /\ opSteers < 1 /\ SteerAllowed
  /\ msgs' = Append(msgs, NewMail("steer", attempt, 0))
  /\ dpc' = [dpc EXCEPT !["op"] = "decide"]
  /\ dmsg' = [dmsg EXCEPT !["op"] = Len(msgs) + 1]
  /\ opSteers' = opSteers + 1
  /\ UNCHANGED <<attempt, ends, taskEnd, proc, conv, wst, bell, seen, cur, addr, lastAck, acct, faults,
                 dsess, mgrSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED newVars
  /\ UNCHANGED lag

\* deliver: the task's worker session for the row's own attempt (without FIX_DELIVER_OWN_ATTEMPT: the current one).
TargetAttOf(i) == IF FIX_DELIVER_OWN_ATTEMPT THEN msgs[i].att ELSE attempt
TargetOf(i) == cur[TargetAttOf(i)]
\* socket_address: the process is alive (pid set); the .addr session_id equals the agents row's sessionId and the .addr
\* file is newer than the row's last start.
SocketUsable(i) ==
  LET ta == TargetAttOf(i)  t == TargetOf(i) IN
  /\ Alive(t) /\ addr[ta].sid # NoSid
  /\ DESIGN_SID_CHECK => (addr[ta].sid = t /\ addr[ta].fresh)
\* The post goes through: the row was not posted before, and a process listens on that path. Else it is refused.
PostWorks(i) ==
  LET ad == addr[TargetAttOf(i)] IN msgs[i].st = "pending" /\ SocketUsable(i) /\ (ad.cur \/ ad.reused)
\* `claude stop` does not end this process: wait_for_exit gives up.
StopFails(s) == Alive(s) /\ s \in noExit

\* record delivers a pending row, and a posted row with no ack in time. The guard leaves out the calls that change
\* nothing (record prints why, and tries again at its next run), so that a dead end shows as a deadlock.
RecordRetries(i) ==
  /\ dpc["mgr"] = "idle" /\ LockFree /\ taskEnd = "no"
  /\ i \in Ids /\ IsMail(i) /\ msgs[i].st \in {"pending", "socket"}
  /\ IF FIX_DELIVER_OWN_ATTEMPT /\ AttemptEnded(msgs[i].att) THEN TRUE
     ELSE IF TargetOf(i) \in rowGone THEN FIX_NO_ROW_RESUMES
     ELSE IF FIX_FAILED_ENDS /\ proc[TargetOf(i)] = "failed" THEN FALSE
     ELSE PostWorks(i) \/ (proc[TargetOf(i)] # "busy" /\ ~StopFails(TargetOf(i)))
  /\ dpc' = [dpc EXCEPT !["mgr"] = "decide"]
  /\ dmsg' = [dmsg EXCEPT !["mgr"] = i]
  /\ UNCHANGED <<attempt, ends, taskEnd, proc, conv, wst, bell, seen, cur, addr, msgs, lastAck, acct, faults,
                 dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED newVars
  /\ lag' = {}

\* record files DIED for a worker whose turn is over (or with no pid) and no task row, unless an open
\* blocking ask stops it. DIED also stands for stuck and a ghost end.
\* The code (record_in_progress): no end row while `holds`; else salvage the report file when there is
\* one (a report row), else DIED. A failed row takes the same branch (IMPL_DETAILS).
RecordFilesDied ==
  LET a == attempt
      failedEnd == FIX_FAILED_ENDS /\ proc[cur[a]] = "failed"
      noRow == cur[a] \in rowGone
      \* CLI_ROW_LAG: the row of a session resumed just now still reads "no process"
      readProc == IF cur[a] \in lag THEN "none" ELSE proc[cur[a]]
      salvaged == /\ IMPL_SALVAGE
                  /\ \E s \in SessOf(a) : wst[s] = "checked"
                  /\ ~(FIX_SALVAGE_REFUSES_UNACKED_STEER /\ UnackedSteers(a) # {})
  IN
  /\ dpc["mgr"] = "idle" /\ LockFree /\ taskEnd = "no" /\ ends[a] = "none"
  /\ noRow \/ readProc \in (IF IMPL_DETAILS THEN {"idle", "none", "failed"} ELSE {"idle", "none"})
  /\ FIX_RESUMED_HOLDS => cur[a] \notin lag
  /\ failedEnd \/ (FIX_NO_ROW_ENDS /\ noRow /\ (FIX_NO_ROW_RESUMES => conv[cur[a]] = "lost")) \/ (IF IMPL_HOLDS THEN ~RecordHolds(a) ELSE ~AskOpenForRecord(a))
  /\ ends' = [ends EXCEPT ![a] = IF salvaged THEN "report" ELSE IF failedEnd THEN "FAILED" ELSE "DIED"]
  /\ msgs' = CarryIf(msgs, a)
  /\ bad' = BadIf(bad, (IF \E s \in SessOf(a) : proc[s] = "busy" THEN {"endOverBusy"} ELSE {})
                       \cup (IF salvaged /\ UnackedSteers(a) # {} THEN {"reportOverSteer"} ELSE {}))
  /\ UNCHANGED <<attempt, taskEnd, proc, conv, wst, bell, seen, cur, addr, lastAck, acct, faults,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED <<untracked, metaGone, noExit, rowGone>>
  /\ lag' = {}

\* record sees a failed row: the profiles spec's handling applies; read as an end row.
\* The code has no such branch (IMPL_DETAILS: RecordFilesDied takes it).
RecordFilesFailed ==
  /\ ~IMPL_DETAILS
  /\ dpc["mgr"] = "idle" /\ LockFree /\ taskEnd = "no" /\ ends[attempt] = "none"
  /\ proc[cur[attempt]] = "failed"
  /\ ends' = [ends EXCEPT ![attempt] = "FAILED"]
  /\ msgs' = CarryIf(msgs, attempt)
  /\ bad' = BadIf(bad, IF \E s \in SessOf(attempt) : proc[s] = "busy" THEN {"endOverBusy"} ELSE {})
  /\ UNCHANGED <<attempt, taskEnd, proc, conv, wst, bell, seen, cur, addr, lastAck, acct, faults,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED <<untracked, metaGone, noExit, rowGone>>
  /\ lag' = {}

\* run.py launch of the next attempt: refuses while a session of the attempt is busy; stops the idle
\* ones (stopped-idle). A fresh session; its SessionStart hook checks in. The code (cmd_launch) renders
\* the brief before it carries the thread and prunes the mailbox meta. It sees only the
\* sessions it can tie to the task.
Launch ==
  LET a == attempt  n == attempt + 1  vis == VisibleSet(SessOf(a)) IN
  /\ dpc["mgr"] = "idle" /\ LockFree /\ taskEnd = "no"
  /\ ends[a] # "none" /\ a < MaxAttempts
  /\ \A s \in vis : proc[s] # "busy"
  /\ \E ci \in CheckinChoices :
       /\ proc' = [StopSet(proc, vis) EXCEPT ![Orig(n)] = "busy"]
       /\ addr' = AddrStart(AddrStop(addr, vis), Orig(n), ci, FALSE)
       /\ faults' = IF ci THEN faults ELSE faults + 1
  /\ bell' = [s \in Sids |-> IF s \in vis THEN FALSE ELSE bell[s]]
  /\ seen' = [s \in Sids |-> IF s \in vis THEN {} ELSE seen[s]]
  /\ attempt' = n
  /\ msgs' = CarryIf(msgs, a)
  /\ bad' = BadIf(bad, BriefFlaws(n))
  /\ metaGone' = PruneBefore(n)
  /\ UNCHANGED <<ends, taskEnd, conv, wst, cur, lastAck, acct,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED <<untracked, noExit, rowGone>>
  /\ lag' = {}

\* The operator's `run.py launch <id> --attempt <n+1>` after an abandon (cmd_launch asks for --attempt).
\* Abandon stopped the sessions it saw and dropped the mailbox meta.
Relaunch ==
  LET n == attempt + 1 IN
  /\ ALLOW_RELAUNCH /\ taskEnd = "abandoned" /\ attempt < MaxAttempts
  \* cmd_launch refuses while the attempt has no end row and an open ask
  /\ ends[attempt] # "none" \/ ~Blocking(attempt)
  /\ \A e \in Deliverers : dpc[e] = "idle"
  /\ \E ci \in CheckinChoices :
       /\ proc' = [proc EXCEPT ![Orig(n)] = "busy"]
       /\ addr' = AddrStart(addr, Orig(n), ci, FALSE)
       /\ faults' = IF ci THEN faults ELSE faults + 1
  /\ attempt' = n
  /\ taskEnd' = "no"
  /\ bad' = BadIf(bad, BriefFlaws(n))
  /\ metaGone' = PruneBefore(n)
  /\ UNCHANGED <<ends, conv, wst, bell, seen, cur, msgs, lastAck, acct,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED <<untracked, noExit, rowGone>>
  /\ lag' = {}

\* run.py close after a report (PASS): stops the task's live sessions; marks open asks and unacked
\* steers of the attempt Carried. The code (stop_live) stops the rows it sees.
Close ==
  LET vis == VisibleSet(Sids) IN
  /\ dpc["mgr"] = "idle" /\ LockFree /\ taskEnd = "no" /\ ends[attempt] = "report"
  /\ proc' = StopSet(proc, vis)
  /\ addr' = AddrStop(addr, vis)
  /\ bell' = [s \in Sids |-> IF s \in vis THEN FALSE ELSE bell[s]]
  /\ seen' = [s \in Sids |-> IF s \in vis THEN {} ELSE seen[s]]
  /\ taskEnd' = "closed"
  /\ msgs' = CarryAtt(msgs, attempt)
  /\ UNCHANGED <<attempt, ends, conv, wst, cur, lastAck, acct, faults,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED newVars
  /\ lag' = {}

\* run.py abandon after an end row. The code (cmd_abandon) stops the rows it sees and drops the mailbox
\* meta (drop_mailbox); it marks nothing Carried. The model still marks the rows Carried (no delivery is
\* owed any more) and checks what a relaunched brief pastes (BriefPastesEveryCarriedMessage).
Abandon ==
  LET vis == VisibleSet(Sids) IN
  /\ dpc["mgr"] = "idle" /\ LockFree /\ taskEnd = "no" /\ (ends[attempt] # "none" \/ ALLOW_ABANDON_OPEN)
  \* an attempt with no end row: the code before it files ABANDONED only for a live row it sees; with FIX_ABANDON_ENDS always
  /\ ends' = IF ends[attempt] = "none"
                /\ (FIX_ABANDON_ENDS \/ \E s \in VisibleSet(SessOf(attempt)) : RowLive(s))
             THEN [ends EXCEPT ![attempt] = "ABANDONED"] ELSE ends
  /\ proc' = StopSet(proc, vis)
  /\ addr' = AddrStop(addr, vis)
  /\ bell' = [s \in Sids |-> IF s \in vis THEN FALSE ELSE bell[s]]
  /\ seen' = [s \in Sids |-> IF s \in vis THEN {} ELSE seen[s]]
  /\ taskEnd' = "abandoned"
  /\ msgs' = CarryAtt(msgs, attempt)
  /\ metaGone' = IF IMPL_PRUNE_META THEN metaGone \cup {e \in Attempts : e <= attempt} ELSE metaGone
  /\ UNCHANGED <<attempt, conv, wst, cur, lastAck, acct, faults,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED <<untracked, bad, noExit, rowGone>>
  /\ lag' = {}

\* run.py stop of an attempt in progress (a pause or a recovery): STOPPED row; Carried. The code (cmd_stop)
\* refuses an attempt with no live row.
\* The lines of record that name `run.py stop`: steer-pending after a resume with no ack, and a process that did not exit.
StopHinted ==
  LET t == cur[attempt] IN
  \E i \in Ids :
     /\ IsMail(i) /\ msgs[i].att = attempt
     /\ \/ msgs[i].st = "resume"
        \/ msgs[i].st \in {"pending", "socket"} /\ StopFails(t) /\ proc[t] # "busy"
ManagerStops ==
  LET vis == VisibleSet(SessOf(attempt)) IN
  /\ (MANAGER_STOPS \/ StopHinted) /\ dpc["mgr"] = "idle" /\ LockFree /\ taskEnd = "no" /\ ends[attempt] = "none"
  /\ IMPL_LIVE_ROWS => ((\E s \in vis : RowLive(s)) \/ (FIX_STOP_OPEN_THREAD /\ (cur[attempt] \notin rowGone \/ FIX_NO_ROW_RESUMES) /\ ThreadHolds(attempt)))
  /\ proc' = StopSet(proc, vis)
  /\ addr' = AddrStop(addr, vis)
  /\ bell' = [s \in Sids |-> IF s \in vis THEN FALSE ELSE bell[s]]
  /\ seen' = [s \in Sids |-> IF s \in vis THEN {} ELSE seen[s]]
  /\ ends' = [ends EXCEPT ![attempt] = "STOPPED"]
  /\ msgs' = CarryAtt(msgs, attempt)
  /\ UNCHANGED <<attempt, taskEnd, conv, wst, cur, lastAck, acct, faults,
                 dpc, dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED newVars
  /\ lag' = {}

\* ---------------------------------------------------------------- deliver(run, task, row)

DeliverDecide(d) ==
  LET i == dmsg[d]  t == TargetOf(i)  ad == addr[TargetAttOf(i)]
      interrupt == dpc[d] = "interrupt"
      idle == [dpc EXCEPT ![d] = "idle"]
      \* `claude stop` when a process is alive, and wait until the row shows no process; the resume is the next step
      stopFirst ==
        /\ proc' = StopSet(proc, {t})
        /\ bell' = [bell EXCEPT ![t] = FALSE]
        /\ seen' = [seen EXCEPT ![t] = {}]
        /\ addr' = AddrStop(addr, {t})
        /\ dpc' = [dpc EXCEPT ![d] = "resume"]
        /\ dsess' = [dsess EXCEPT ![d] = t]
        /\ UNCHANGED <<msgs, stray, faults>>
  IN
  /\ dpc[d] \in {"decide", "interrupt"}
  /\ IF msgs[i].st \notin {"pending", "socket"} THEN
        \* acked (a checkpoint read it), carried, or delivered by another row's resume meanwhile
        /\ dpc' = idle
        /\ UNCHANGED <<msgs, bell, seen, proc, addr, dsess, stray, faults>>
     ELSE IF FIX_DELIVER_OWN_ATTEMPT /\ AttemptEnded(msgs[i].att) THEN
        /\ msgs' = [msgs EXCEPT ![i].st = "carried"]
        /\ dpc' = idle
        /\ UNCHANGED <<bell, seen, proc, addr, dsess, stray, faults>>
     ELSE IF t \in rowGone THEN
        IF FIX_NO_ROW_RESUMES THEN stopFirst  \* resume the recorded sessionId although `claude agents` lists no row
        ELSE /\ dpc' = idle
             /\ UNCHANGED <<msgs, bell, seen, proc, addr, dsess, stray, faults>>
     ELSE IF FIX_FAILED_ENDS /\ proc[t] = "failed" THEN
        \* a failed row is never resumed; record files its end
        /\ dpc' = idle
        /\ UNCHANGED <<msgs, bell, seen, proc, addr, dsess, stray, faults>>
     ELSE IF ~interrupt /\ PostWorks(i) THEN
        IF ad.cur THEN
           \* the post reaches the process that checked in; it may hold the message
           \E held \in HoldChoices :
             /\ msgs' = [msgs EXCEPT ![i].st = "socket"]
             /\ bell' = IF held THEN bell ELSE [bell EXCEPT ![ad.sid] = TRUE]
             /\ stray' = IF held THEN stray ELSE stray \cup StrayOf({i}, ad.sid)
             /\ faults' = IF held THEN faults + 1 ELSE faults
             /\ dpc' = idle
             /\ UNCHANGED <<seen, proc, addr, dsess>>
        ELSE
           \* the post "succeeds" into the process that now owns the old socket path
           /\ msgs' = [msgs EXCEPT ![i].st = "socket"]
           /\ stray' = stray \cup {"otherProcess"}
           /\ dpc' = idle
           /\ UNCHANGED <<bell, seen, proc, addr, dsess, faults>>
     ELSE IF (proc[t] = "busy" /\ ~interrupt) \/ StopFails(t) THEN
        \* a busy worker is not stopped; a process that does not exit is not resumed over: the row keeps its state
        /\ dpc' = idle
        /\ UNCHANGED <<msgs, bell, seen, proc, addr, dsess, stray, faults>>
     ELSE stopFirst
  /\ UNCHANGED <<attempt, ends, taskEnd, conv, wst, cur, lastAck, acct, dmsg, mgrSteers, opSteers,
                 resumeOverProc, overflow>>
  /\ UNCHANGED newVars
  /\ UNCHANGED lag

\* resume_with, after the stop: claude --bg --resume <sessionId> "<doorbell>".
\* A copy takes the attempt's other slot. A woken worker's inbox prints every open row of its attempt, so one resume
\* delivers them all.
DeliverResume(d) ==
  LET i == dmsg[d]  t == dsess[d]  a == AttOf[t]  c == Other(t)
      mark(newSt) == [j \in Ids |-> IF (j = i \/ (IsMail(j) /\ msgs[j].att = a)) /\ msgs[j].st \in {"pending", "socket"}
                                    THEN [msgs[j] EXCEPT !.st = newSt] ELSE msgs[j]]
      copying == Alive(t) \/ IMPL_RESUME_COPIES
      slotTaken == IF IMPL_RESUME_COPIES THEN Alive(c) ELSE proc[c] # "unborn"
      ending == a = attempt /\ ends[a] = "none" /\ taskEnd = "no"
  IN
  /\ dpc[d] = "resume"
  /\ resumeOverProc' = (resumeOverProc \/ Alive(t))
  /\ IF conv[t] = "lost" THEN
        \* the resume errors (no transcript): only a failed resume files DIED; the open ask is Carried
        /\ ends' = IF ending THEN [ends EXCEPT ![a] = "DIED"] ELSE ends
        /\ bad' = IF ending /\ \E s \in SessOf(a) : proc[s] = "busy" THEN BadIf(bad, {"endOverBusy"}) ELSE bad
        /\ msgs' = CarryAtt(msgs, a)
        /\ dpc' = [dpc EXCEPT ![d] = "idle"]
        /\ UNCHANGED <<proc, conv, wst, bell, seen, cur, addr, faults, stray, overflow, untracked, rowGone, lag>>
     ELSE IF acct = "failed" /\ ~Alive(t) THEN
        \* the resume starts and the session fails at once
        /\ proc' = [proc EXCEPT ![t] = "failed"]
        /\ msgs' = mark("resume")
        /\ dpc' = [dpc EXCEPT ![d] = "idle"]
        /\ rowGone' = rowGone \ {t}
        /\ UNCHANGED <<ends, conv, wst, bell, seen, cur, addr, faults, stray, overflow, untracked, bad, lag>>
     ELSE IF copying /\ slotTaken THEN
        \* a second live copy for one attempt: not tracked (TypeOK fails)
        /\ overflow' = TRUE
        /\ dpc' = [dpc EXCEPT ![d] = "idle"]
        /\ UNCHANGED <<ends, msgs, proc, conv, wst, bell, seen, cur, addr, faults, stray, untracked, bad, rowGone, lag>>
     ELSE IF copying THEN
        \* the CLI starts a copy (#12: the session still runs; CLI 2.1.319: any flag) and prints a note: line
        \E ci \in CheckinChoices :
          /\ proc' = [proc EXCEPT ![c] = "busy"]
          /\ conv' = [conv EXCEPT ![c] = "kept"]
          /\ wst' = [wst EXCEPT ![c] = wst[t]]
          /\ bell' = [bell EXCEPT ![c] = TRUE]
          /\ seen' = [seen EXCEPT ![c] = {}]
          /\ addr' = AddrStart(addr, c, ci, FALSE)
          /\ faults' = IF ci THEN faults ELSE faults + 1
          /\ stray' = stray \cup StrayOf({i}, c)
          /\ IF IMPL_COPY_NOTE_MISSED THEN
               \* the note is on stderr: run.py takes the copy for an in-place resume
               /\ msgs' = mark("resume")
               /\ dpc' = [dpc EXCEPT ![d] = "idle"]
               /\ untracked' = untracked \cup {c}
               /\ cur' = IF CLI_COPY_IN_WORKTREE THEN [cur EXCEPT ![a] = c] ELSE cur
             ELSE
               /\ msgs' = mark("copied")
               /\ dpc' = [dpc EXCEPT ![d] = "settle"]
               /\ untracked' = untracked \ {c}
               /\ UNCHANGED cur
          /\ UNCHANGED <<ends, overflow, bad, rowGone, lag>>
     ELSE
        \* the session continues in place with the doorbell as its prompt (Delivered)
        \E ci \in CheckinChoices :
          /\ proc' = [proc EXCEPT ![t] = "busy"]
          /\ bell' = [bell EXCEPT ![t] = TRUE]
          /\ addr' = AddrStart(addr, t, ci, TRUE)
          /\ faults' = IF ci THEN faults ELSE faults + 1
          /\ stray' = stray \cup StrayOf({i}, t)
          /\ msgs' = mark("resume")
          /\ dpc' = [dpc EXCEPT ![d] = "idle"]
          /\ rowGone' = rowGone \ {t}
          /\ lag' = IF CLI_ROW_LAG THEN lag \cup {t} ELSE lag
          /\ UNCHANGED <<ends, conv, wst, seen, cur, overflow, untracked, bad>>
  /\ UNCHANGED <<attempt, taskEnd, lastAck, acct, dmsg, dsess, mgrSteers, opSteers, metaGone, noExit>>

\* After a note: line: record the copy's session id, stop the original, print deliver-copy.
\* The code: resume_with.
DeliverSettle(d) ==
  LET t == dsess[d]  a == AttOf[t] IN
  /\ dpc[d] = "settle"
  /\ proc' = IF Alive(t) THEN [proc EXCEPT ![t] = "none"] ELSE proc
  /\ bell' = [bell EXCEPT ![t] = FALSE]
  /\ seen' = [seen EXCEPT ![t] = {}]
  /\ addr' = AddrStop(addr, {t})
  /\ cur' = [cur EXCEPT ![a] = Other(t)]
  /\ msgs' = [j \in Ids |-> IF msgs[j].st = "copied" THEN [msgs[j] EXCEPT !.st = "resume"] ELSE msgs[j]]
  /\ dpc' = [dpc EXCEPT ![d] = "idle"]
  /\ UNCHANGED <<attempt, ends, taskEnd, conv, wst, lastAck, acct, faults,
                 dmsg, dsess, mgrSteers, opSteers, stray, resumeOverProc, overflow>>
  /\ UNCHANGED newVars
  /\ UNCHANGED lag

\* ---------------------------------------------------------------- next

\* The end states: the task is closed or abandoned and no deliver runs.
Finished ==
  /\ taskEnd # "no"
  /\ \A d \in Deliverers : dpc[d] = "idle"
  /\ UNCHANGED vars

Next ==
  \/ \E s \in Sids :
       \/ WorkerAsks(s) \/ WorkerReadsInbox(s) \/ WorkerAcks(s) \/ WorkerChecksReport(s) \/ WorkerReports(s)
       \/ Die(s) \/ SupervisorStops(s) \/ ProcessIgnoresStop(s) \/ RowGone(s)
  \/ \E k \in Ids : Answer(k)
  \/ ManagerSteers \/ OperatorSteers
  \/ \E i \in Ids : RecordRetries(i)
  \/ RecordFilesDied \/ RecordFilesFailed
  \/ \E d \in Deliverers : DeliverDecide(d) \/ DeliverResume(d) \/ DeliverSettle(d)
  \/ Launch \/ Relaunch \/ Close \/ Abandon \/ ManagerStops
  \/ AccountFails \/ \E a \in Attempts : PidReused(a)
  \/ Finished

Spec == Init /\ [][Next]_vars

\* live.cfg only: the Manager, run.py and the worker keep going; the environment, the steers, the
\* supersede and run.py stop are not forced.
Fairness ==
  /\ \A s \in Sids : WF_vars(WorkerReadsInbox(s)) /\ WF_vars(WorkerAcks(s))
                     /\ WF_vars(WorkerChecksReport(s)) /\ WF_vars(WorkerReports(s))
  /\ \A d \in Deliverers : WF_vars(DeliverDecide(d) \/ DeliverResume(d) \/ DeliverSettle(d))
  /\ \A k \in 1..MaxMsgs : WF_vars(FirstAnswer(k)) /\ WF_vars(RecordRetries(k))
  /\ WF_vars(RecordFilesDied) /\ WF_vars(RecordFilesFailed)
  /\ WF_vars(Launch) /\ WF_vars(Close) /\ WF_vars(Abandon)

FairSpec == Spec /\ Fairness

\* ---------------------------------------------------------------- rules, in the reader's words

TypeOK ==
  /\ attempt \in Attempts
  /\ Len(msgs) <= MaxMsgs
  /\ faults \in 0..MaxFaults
  /\ ~overflow
  /\ \A s \in Sids : proc[s] \in {"unborn", "none", "busy", "idle", "failed"} /\ wst[s] \in {"work", "wait", "checked", "done"}
  /\ \A d \in Deliverers : dpc[d] \in {"idle", "decide", "interrupt", "resume", "settle"}
  /\ untracked \subseteq Sids /\ metaGone \subseteq Attempts /\ noExit \subseteq Sids /\ rowGone \subseteq Sids /\ lag \subseteq Sids
  /\ bad \subseteq {"endOverBusy", "reportOverSteer", "settledShownOpen", "carriedLost"}

\* 1. No answer or steer is delivered to a session of another attempt: no doorbell for a row (socket
\*    post, resume prompt) reaches a session of another attempt or another process.
DoorbellOnlyToOwnAttempt == stray \cap {"otherAttempt", "otherProcess"} = {}

\* 1b. No doorbell reaches a session after its attempt has ended (a report, DIED, a stop, or a later attempt).
NoDoorbellAfterAttemptEnds == "endedAttempt" \notin stray

\* 2. An attempt whose worker waits on a blocking ask is never filed DIED (or stuck) while its
\*    conversation exists.
AskerNeverFiledDead ==
  \A a \in Attempts : ends[a] = "DIED" => ~(wst[cur[a]] = "wait" /\ conv[cur[a]] = "kept")

\* 3. At most one live session per attempt; a resume copy is settled before the next deliver starts.
OneLiveSessionPerAttempt ==
  \A a \in Attempts :
     \/ Cardinality({s \in SessOf(a) : Alive(s)}) <= 1
     \/ \E d \in Deliverers :
          /\ dpc[d] = "settle" /\ dsess[d] \in SessOf(a)
          /\ \A e \in Deliverers \ {d} : dpc[e] = "idle"

\* 4. Every steer ends Acked or Carried: once the Manager has moved past its attempt (the next attempt
\*    runs, or the task is over), each steer of that attempt is Acked or Carried.
SteersSettledOnceAttemptOver ==
  \A i \in Ids : (msgs[i].kind = "steer" /\ AttemptOver(msgs[i].att)) => Settled(i)

\* 4b. An answer is never lost: once the Manager has moved past its attempt, each answer is Acked or
\*     Carried (or settled by a newer answer the worker acked).
AnswersSettledOnceAttemptOver ==
  \A i \in Ids : (msgs[i].kind = "answer" /\ AttemptOver(msgs[i].att)) => Settled(i)

\* 5. deliver never runs --bg --resume while the session still has a process.
NoResumeOverLiveProcess == ~resumeOverProc

\* 6. A task that closes after its report has no steer of that attempt the worker did not read.
ClosedTaskHasNoUnreadSteer ==
  taskEnd = "closed" => \A i \in Ids : (msgs[i].kind = "steer" /\ msgs[i].att = attempt) => msgs[i].st = "acked"

\* 7. The inbox shows every answer and steer of a running attempt that the worker has not acked
\*    (an answer replaced by a newer answer to the same ask excepted).
InboxShowsEveryUnreadMessage ==
  \A i \in Ids :
     (IsMail(i) /\ ~AttemptEnded(msgs[i].att) /\ ~Settled(i) /\ ~NewerAnswer(i)) => i \in Inbox(msgs[i].att)

\* 8. When the task is over and no deliver runs, no worker session of the task has a process.
NoWorkerLeftAtEnd ==
  (taskEnd # "no" /\ \A d \in Deliverers : dpc[d] = "idle") => \A s \in Sids : ~Alive(s)

\* ---- with TRACK_NEW_RULES

\* 9. Every live worker session of the task is in the sessions record: run.py recorded it (no untracked copy).
EveryLiveWorkerIsRecorded == \A s \in Sids : Alive(s) => s \notin untracked

\* 10. record never files an end row (DIED, a salvaged report, a failed row) while a session of the attempt has a
\*     running turn.
NoEndRowOverRunningWorker == "endOverBusy" \notin bad

\* 11. No report row (the worker's, or one that record salvaged) is filed while a steer of the attempt has no ack.
NoReportOverUnackedSteer == "reportOverSteer" \notin bad

\* 12. A later brief never shows a settled ask (its answer was acked) as open.
BriefNeverShowsSettledAsOpen == "settledShownOpen" \notin bad

\* 13. The brief of the next attempt pastes every answer and steer that the ended attempt left without an ack
\*     (Carried: "the next brief pastes it").
BriefPastesEveryCarriedMessage == "carriedLost" \notin bad

\* 14. An abandoned task that has attempts left can be launched again: cmd_launch does not refuse it on an
\*     open ask of an attempt that has no end row. (Abandoned is an end state, so the deadlock check cannot see this.)
AbandonedTaskCanBeRelaunched ==
  (ALLOW_RELAUNCH /\ taskEnd = "abandoned" /\ attempt < MaxAttempts) => (ends[attempt] # "none" \/ ~Blocking(attempt))

\* Liveness (live.cfg, with FairSpec): every steer, and every answer, is eventually Acked or Carried.
SteersSettle ==
  \A i \in 1..MaxMsgs : (i \in Ids /\ msgs[i].kind = "steer") ~> (i \in Ids /\ Settled(i))
AnswersSettle ==
  \A i \in 1..MaxMsgs : (i \in Ids /\ msgs[i].kind = "answer") ~> (i \in Ids /\ Settled(i))

=============================================================================
