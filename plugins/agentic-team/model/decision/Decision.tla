----------------------------- MODULE Decision -----------------------------
\* The decision lifecycle of the spec "Live session view and decisions inbox":
\* plugins/agentic-team/docs/design/session-view-and-decisions.md, sections 7.1 to 7.6, as accepted at
\* commit 9edcf9b. NOTES.md maps each action to a step of 7.2 and a row T1..T21 of 7.4.
\*
\* One decision. Three run.py callers: the page ("page", one owner, any tab), the Manager answering in its
\* own session ("mgr", also the caller of `decide --replanned`), and the Manager's `record` ("rec": the
\* deadline default, the repair, the pick-up). A worker that runs `decide --replanned` is refused at
\* step 3 and changes nothing, so it is an action only under REGRESS_WORKER_REPLAN.
\*
\* A call of `decide` is a plan: a sequence of steps that run one at a time. "enter" takes the
\* per-decision lock and reads the decision again (steps 1 to 4); it chooses the rest of the plan.
\* A crash can end any call between two steps; the flock goes with the process.
\*
\* Switches. ALLOW_*: what the world or the owner can do. FIX_*: a change to the spec text where the model
\* found a rule broken; FALSE everywhere is the spec as accepted. REGRESS_*: sensitivity checks; each
\* one undoes a part of the design that a rule depends on, and its config must break that rule.
EXTENDS Integers, Sequences, FiniteSets

CONSTANTS
  MaxTries,             \* `decide` calls (an option or a custom answer) per answerer, retries after a crash included
  MaxCrashes,           \* crashes of a run.py call in one behaviour
  MaxOffline,           \* times the Manager goes offline in one behaviour
  ALLOW_CRASH,          \* a run.py call dies between two steps
  ALLOW_OUTSIDE_DONE,   \* a bare `tg done` (or `tg rm`) on the decision, outside `decide` (T12)
  ALLOW_OFFLINE,        \* the Manager session ends; a later one starts
  ALLOW_CUSTOM,         \* an answerer can send a custom answer (T17)
  ALLOW_OVERRIDE,       \* the page sends a late answer as an override (T15, T20)
  DEFAULT_HOLD,         \* the decision's default is `hold`: record applies no default
  FIX_REPAIR_BY_KIND,   \* the repair finishes the step of the newest row: REPLANNED -> T21's tail; custom -> needs_replan
                        \* and start, never done; option or default -> meta and done (as written, T7: meta, notes, done)
  FIX_REPLAN_GUARD,     \* `--replanned` is refused (exit 2) unless needs_replan holds, the winner is custom and no
                        \* REPLANNED row exists (as written: only "caller is the Manager session")
  FIX_START_IF_OPEN,    \* step 6 for a custom answer moves the node to in_progress only when it is open, inside
                        \* Taskgraph's write (as written: `tg start`, which also reopens a done node)
  FIX_ANSWER_READS_ROW, \* `run.py answer --decision` reads the winning row (as written: meta decided_choice)
  FIX_PAGE_REREADS,     \* on exit 1 or a timeout, tg serve reads the decision again and shows its state
                        \* (as written: "Not recorded. Try again.")
  REGRESS_NO_LOCK,      \* `decide` takes no per-decision lock
  REGRESS_RING_BEFORE_ROW, \* `decide` rings the Manager before it adds the row
  REGRESS_WORKER_REPLAN,   \* a worker's `decide --replanned` is accepted
  REGRESS_NO_REPAIR        \* nothing repairs a row whose step 6 did not finish

Procs == {"page", "mgr", "rec"}
Answerers == {"page", "mgr"}
MaxRows == 6
NoRow == [k |-> "none", ch |-> "none", by |-> "none"]

VARIABLES
  node,       \* the decision's Taskgraph status: "open", "inprog" (after `tg start`), "done" (done or removed)
  closedOut,  \* a `tg done` or `tg rm` outside `decide` closed the node (T12)
  rows,       \* the decision's result rows of kind `decision`, in row-id order: [k, ch, by]
  metaRow,    \* meta decided_row (0: not written)
  metaReplan, \* meta needs_replan
  seen,       \* meta decided_seen: the highest row id that record printed
  lock,       \* holder of locks/decision-<id>.lock, or "none"
  plan,       \* per caller: the steps of its call still to run; <<>> is idle
  intent,     \* per caller: what the call is: opt, custom, default, repair, replan, override
  rowSpec,    \* per caller: the row that its "addRow" step adds
  tgt,        \* per caller: the row id that its "meta" and "ring" steps use
  pend,       \* per caller: the result the call prints when its plan ends
  out,        \* per caller: the result of its last call that ended ("none" before any)
  tries,      \* per answerer: option or custom calls made
  ovr,        \* overrides the page has sent
  crashes,
  offs,
  mgrOn,      \* a Manager session is live: its socket takes a doorbell, and it runs record
  due,        \* the deadline (due_at or decide_by) has passed
  rung,       \* row ids that a doorbell named
  replanAsk,  \* record told the Manager to re-plan (a custom winner, an override, or needs_replan at a drain)
  pasted,     \* -1: the Manager has not run `answer --decision`; else the row id it pasted (0: no row, stale notes)
  pageShows   \* what the owner's card shows after the page's last call

vars == <<node, closedOut, rows, metaRow, metaReplan, seen, lock, plan, intent, rowSpec, tgt, pend, out,
          tries, ovr, crashes, offs, mgrOn, due, rung, replanAsk, pasted, pageShows>>

\* ---------------------------------------------------------------- reading the store

IsWin(r) == r.k \in {"DECIDED", "DEFAULTED"}
\* The winner: the lowest row id of status DECIDED or DEFAULTED. OVERRIDE and REPLANNED rows never win.
W == IF \E i \in DOMAIN rows : IsWin(rows[i])
       THEN CHOOSE i \in DOMAIN rows : IsWin(rows[i]) /\ \A j \in DOMAIN rows : IsWin(rows[j]) => i <= j
       ELSE 0
WinCustom == W # 0 /\ rows[W].ch = "custom"
HasReplanned == \E i \in DOMAIN rows : rows[i].k = "REPLANNED"

\* Step 6 did not finish for the winner (7.2 "Repair", T7).
NeedsRepair ==
  IF REGRESS_NO_REPAIR \/ W = 0 THEN FALSE
  ELSE IF ~FIX_REPAIR_BY_KIND THEN node # "done"
  ELSE IF HasReplanned THEN node # "done" \/ metaReplan
  ELSE IF WinCustom THEN metaRow # W \/ ~metaReplan \/ node = "open"
  ELSE metaRow # W \/ node # "done"

RepairPlan ==
  IF ~FIX_REPAIR_BY_KIND THEN <<"meta", "done", "unlock">>
  ELSE IF HasReplanned THEN <<"rmReplan", "done", "unlock">>
  ELSE IF WinCustom THEN <<"meta", "start", "unlock">>
  ELSE <<"meta", "done", "unlock">>

ReplanAccepted == IF FIX_REPLAN_GUARD THEN metaReplan /\ WinCustom /\ ~HasReplanned ELSE TRUE

Idle(p) == plan[p] = <<>>

Init ==
  /\ node = "open" /\ closedOut = FALSE /\ rows = <<>>
  /\ metaRow = 0 /\ metaReplan = FALSE /\ seen = 0 /\ lock = "none"
  /\ plan = [p \in Procs |-> <<>>] /\ intent = [p \in Procs |-> "none"]
  /\ rowSpec = [p \in Procs |-> NoRow] /\ tgt = [p \in Procs |-> 0]
  /\ pend = [p \in Procs |-> "none"] /\ out = [p \in Procs |-> "none"]
  /\ tries = [p \in Answerers |-> 0] /\ ovr = 0 /\ crashes = 0 /\ offs = 0
  /\ mgrOn \in BOOLEAN /\ due = FALSE /\ rung = {} /\ replanAsk = FALSE /\ pasted = -1
  /\ pageShows = "none"

\* ---------------------------------------------------------------- starting a call

\* The page or the Manager calls `decide <id> --choice B` or `--custom-file f` (T5, T17; 7.1).
\* An answerer answers again only after a crash ("Not recorded. Try again.").
Answer(p, c) ==
  /\ p \in Answerers /\ Idle(p) /\ tries[p] < MaxTries
  /\ c \in {"opt"} \cup (IF ALLOW_CUSTOM THEN {"custom"} ELSE {})
  /\ p = "mgr" => mgrOn
  /\ out[p] \in {"none", "crashed"} /\ (p = "page" => pageShows \in {"none", "notRecorded"})
  /\ plan' = [plan EXCEPT ![p] = <<"enter">>] /\ intent' = [intent EXCEPT ![p] = c]
  /\ tries' = [tries EXCEPT ![p] = @ + 1]
  /\ pageShows' = IF p = "page" THEN "sending" ELSE pageShows
  /\ UNCHANGED <<node, closedOut, rows, metaRow, metaReplan, seen, lock, rowSpec, tgt, pend, out, ovr, crashes, offs,
                 mgrOn, due, rung, replanAsk, pasted>>

\* The owner presses "Send B as override" after exit 3 or 5 (T15, T20). No lock and no re-read: the
\* lock sentence under 7.4 names T4-T11 and T17-T21 only.
PageOverrides ==
  /\ ALLOW_OVERRIDE /\ Idle("page") /\ ovr < 1 /\ out["page"] \in {"already", "defaulted"}
  /\ plan' = [plan EXCEPT !["page"] = <<"addRow", "ring">>] /\ intent' = [intent EXCEPT !["page"] = "override"]
  /\ rowSpec' = [rowSpec EXCEPT !["page"] = [k |-> "OVERRIDE", ch |-> "opt", by |-> "page"]]
  /\ pend' = [pend EXCEPT !["page"] = "recorded"] /\ ovr' = ovr + 1
  /\ UNCHANGED <<node, closedOut, rows, metaRow, metaReplan, seen, lock, tgt, out, tries, crashes, offs, mgrOn, due,
                 rung, replanAsk, pasted, pageShows>>

\* The Manager re-plans and runs `decide <id> --replanned --note-file plan --via manager` (T21), after
\* record told it to: a custom winner (T18), needs_replan at a drain (T19), or an override (7.2 "Override").
ManagerReplans ==
  /\ mgrOn /\ Idle("mgr") /\ replanAsk
  /\ replanAsk' = FALSE
  /\ plan' = [plan EXCEPT !["mgr"] = <<"enter">>] /\ intent' = [intent EXCEPT !["mgr"] = "replan"]
  /\ UNCHANGED <<node, closedOut, rows, metaRow, metaReplan, seen, lock, rowSpec, tgt, pend, out, tries, ovr, crashes,
                 offs, mgrOn, due, rung, pasted, pageShows>>

\* record: the deadline default, through `decide --default --by run.py` (T11; 7.3).
RecordDefaults ==
  /\ mgrOn /\ Idle("rec") /\ due /\ ~DEFAULT_HOLD /\ W = 0 /\ node # "done"
  /\ plan' = [plan EXCEPT !["rec"] = <<"enter">>] /\ intent' = [intent EXCEPT !["rec"] = "default"]
  /\ UNCHANGED <<node, closedOut, rows, metaRow, metaReplan, seen, lock, rowSpec, tgt, pend, out, tries, ovr, crashes,
                 offs, mgrOn, due, rung, replanAsk, pasted, pageShows>>

\* record: the repair of a winner whose step 6 did not finish (T7). It takes the lock like `decide`.
RecordRepairs ==
  /\ mgrOn /\ Idle("rec") /\ NeedsRepair
  /\ plan' = [plan EXCEPT !["rec"] = <<"enter">>] /\ intent' = [intent EXCEPT !["rec"] = "repair"]
  /\ UNCHANGED <<node, closedOut, rows, metaRow, metaReplan, seen, lock, rowSpec, tgt, pend, out, tries, ovr, crashes,
                 offs, mgrOn, due, rung, replanAsk, pasted, pageShows>>

\* record: the pick-up (T14, T16, T18; 7.3). It prints every row newer than decided_seen and writes
\* decided_seen. A custom winner or an override tells the Manager to re-plan.
RecordPicksUp ==
  /\ mgrOn /\ Idle("rec") /\ seen < Len(rows)
  /\ seen' = Len(rows)
  /\ replanAsk' = (replanAsk \/ \E i \in (seen + 1)..Len(rows) : (i = W /\ WinCustom) \/ rows[i].k = "OVERRIDE")
  /\ UNCHANGED <<node, closedOut, rows, metaRow, metaReplan, lock, plan, intent, rowSpec, tgt, pend, out, tries, ovr,
                 crashes, offs, mgrOn, due, rung, pasted, pageShows>>

\* record: "decision #N needs re-plan since ..." at each drain while needs_replan holds (T19).
RecordReminds ==
  /\ mgrOn /\ Idle("rec") /\ metaReplan /\ ~replanAsk /\ seen = Len(rows)
  /\ replanAsk' = TRUE
  /\ UNCHANGED <<node, closedOut, rows, metaRow, metaReplan, seen, lock, plan, intent, rowSpec, tgt, pend, out, tries,
                 ovr, crashes, offs, mgrOn, due, rung, pasted, pageShows>>

\* The Manager runs `run.py answer --decision` for a worker's ask after record printed the winner (6.2, 7.2).
ManagerPastesAnswer ==
  /\ mgrOn /\ pasted = -1 /\ W # 0 /\ seen >= W
  /\ pasted' = IF FIX_ANSWER_READS_ROW THEN W ELSE metaRow
  /\ UNCHANGED <<node, closedOut, rows, metaRow, metaReplan, seen, lock, plan, intent, rowSpec, tgt, pend, out, tries,
                 ovr, crashes, offs, mgrOn, due, rung, replanAsk, pageShows>>

\* ---------------------------------------------------------------- the steps of a call

\* Steps 1 to 4: take the lock, read the decision again, refuse or choose the rest of the plan.
Enter(p) ==
  LET i == intent[p]
      newRow == [k |-> IF i = "default" THEN "DEFAULTED" ELSE "DECIDED", ch |-> IF i = "custom" THEN "custom" ELSE "opt",
                 by |-> p]
      close == IF i = "custom" THEN "start" ELSE "done"
      answerPlan == IF REGRESS_RING_BEFORE_ROW THEN <<"ring", "addRow", "meta", close, "unlock">>
                    ELSE <<"addRow", "meta", close, "unlock", "ring">>
      lostAs == IF W # 0 /\ rows[W].k = "DEFAULTED" THEN "defaulted" ELSE "already"
  IN
  /\ plan[p] # <<>> /\ Head(plan[p]) = "enter"
  /\ REGRESS_NO_LOCK \/ lock = "none"
  /\ lock' = IF REGRESS_NO_LOCK THEN lock ELSE p
  /\ \/ /\ i \in {"opt", "custom", "default"}
        /\ \/ /\ W # 0                                       \* T8, T9 (and T7 when step 6 did not finish)
              /\ plan' = [plan EXCEPT ![p] = IF NeedsRepair THEN RepairPlan ELSE <<"unlock">>]
              /\ tgt' = [tgt EXCEPT ![p] = W]
              /\ pend' = [pend EXCEPT ![p] = lostAs]
              /\ rowSpec' = rowSpec
           \/ /\ W = 0 /\ node = "done"                      \* T10
              /\ plan' = [plan EXCEPT ![p] = <<"unlock">>]
              /\ pend' = [pend EXCEPT ![p] = "closed"]
              /\ UNCHANGED <<tgt, rowSpec>>
           \/ /\ W = 0 /\ node # "done"                      \* T5, T11, T17
              /\ plan' = [plan EXCEPT ![p] = answerPlan]
              /\ rowSpec' = [rowSpec EXCEPT ![p] = newRow]
              /\ tgt' = [tgt EXCEPT ![p] = Len(rows) + 1]
              /\ pend' = [pend EXCEPT ![p] = "recorded"]
     \/ /\ i = "repair"                                      \* T7 from record
        /\ plan' = [plan EXCEPT ![p] = IF NeedsRepair THEN RepairPlan ELSE <<"unlock">>]
        /\ tgt' = [tgt EXCEPT ![p] = W]
        /\ pend' = [pend EXCEPT ![p] = IF NeedsRepair THEN "repaired" ELSE "nothing"]
        /\ rowSpec' = rowSpec
     \/ /\ i = "replan"                                      \* T21, or T4 when refused
        /\ IF ReplanAccepted
             THEN /\ plan' = [plan EXCEPT ![p] = <<"addRow", "rmReplan", "done", "unlock">>]
                  /\ rowSpec' = [rowSpec EXCEPT ![p] = [k |-> "REPLANNED", ch |-> "none", by |-> p]]
                  /\ pend' = [pend EXCEPT ![p] = "recorded"]
             ELSE /\ plan' = [plan EXCEPT ![p] = <<"unlock">>]
                  /\ pend' = [pend EXCEPT ![p] = "refused"]
                  /\ rowSpec' = rowSpec
        /\ tgt' = tgt
  /\ UNCHANGED <<node, closedOut, rows, metaRow, metaReplan, seen, intent, out, tries, ovr, crashes, offs, mgrOn, due,
                 rung, replanAsk, pasted, pageShows>>

\* What the page shows when its call ends (7.5).
Shown(r) == r

\* Steps 5 to 8, one at a time. When the plan ends, the call prints its result (step 9).
Step(p) ==
  LET s == Head(plan[p])
      rest == Tail(plan[p])
  IN
  /\ plan[p] # <<>> /\ s # "enter"
  /\ plan' = [plan EXCEPT ![p] = rest]
  /\ IF rest = <<>>
       THEN /\ out' = [out EXCEPT ![p] = pend[p]]
            /\ pageShows' = IF p = "page" THEN Shown(pend[p]) ELSE pageShows
            /\ pend' = [pend EXCEPT ![p] = "none"] /\ rowSpec' = [rowSpec EXCEPT ![p] = NoRow]
       ELSE UNCHANGED <<out, pageShows, pend, rowSpec>>
  /\ tgt' = IF rest = <<>> THEN [tgt EXCEPT ![p] = 0]
           ELSE IF s = "addRow" THEN [tgt EXCEPT ![p] = Len(rows) + 1] ELSE tgt
  /\ CASE s = "addRow" ->                                    \* step 5 (and the T15, T21 rows)
            /\ rows' = Append(rows, rowSpec[p])
            /\ UNCHANGED <<node, metaRow, metaReplan, lock, rung>>
       [] s = "meta" ->                                      \* step 6, first half: meta and notes
            /\ metaRow' = tgt[p]
            /\ metaReplan' = (rows[tgt[p]].ch = "custom")
            /\ UNCHANGED <<node, rows, lock, rung>>
       [] s = "rmReplan" ->                                  \* T21: needs_replan removed
            /\ metaReplan' = FALSE
            /\ UNCHANGED <<node, rows, metaRow, lock, rung>>
       [] s = "done" ->                                      \* step 6, second half: `tg done`
            /\ node' = "done"
            /\ UNCHANGED <<rows, metaRow, metaReplan, lock, rung>>
       [] s = "start" ->                                     \* step 6 for a custom answer: `tg start`
            /\ node' = IF FIX_START_IF_OPEN THEN (IF node = "open" THEN "inprog" ELSE node) ELSE "inprog"
            /\ UNCHANGED <<rows, metaRow, metaReplan, lock, rung>>
       [] s = "unlock" ->                                    \* step 7
            /\ lock' = IF lock = p THEN "none" ELSE lock
            /\ UNCHANGED <<node, rows, metaRow, metaReplan, rung>>
       [] s = "ring" ->                                      \* step 8: the doorbell names the row
            /\ rung' = IF mgrOn THEN rung \cup {tgt[p]} ELSE rung
            /\ UNCHANGED <<node, rows, metaRow, metaReplan, lock>>
  /\ UNCHANGED <<closedOut, seen, intent, tries, ovr, crashes, offs, mgrOn, due, replanAsk, pasted>>

\* ---------------------------------------------------------------- the world

\* A run.py call dies between two steps. The flock is released with the process. The caller sees exit 1
\* or a timeout.
Crash(p) ==
  /\ ALLOW_CRASH /\ crashes < MaxCrashes /\ plan[p] # <<>>
  /\ crashes' = crashes + 1
  /\ plan' = [plan EXCEPT ![p] = <<>>]
  /\ lock' = IF lock = p THEN "none" ELSE lock
  /\ out' = [out EXCEPT ![p] = "crashed"]
  /\ pageShows' = IF p # "page" THEN pageShows
                  ELSE IF FIX_PAGE_REREADS /\ W # 0 THEN "winner" ELSE "notRecorded"
  /\ pend' = [pend EXCEPT ![p] = "none"] /\ rowSpec' = [rowSpec EXCEPT ![p] = NoRow] /\ tgt' = [tgt EXCEPT ![p] = 0]
  /\ UNCHANGED <<node, closedOut, rows, metaRow, metaReplan, seen, intent, tries, ovr, offs, mgrOn,
                 due, rung, replanAsk, pasted>>

\* T12: a bare `tg done` or `tg rm` outside `decide`. It takes no decision lock.
OutsideDone ==
  /\ ALLOW_OUTSIDE_DONE /\ node # "done" /\ ~closedOut
  /\ node' = "done" /\ closedOut' = TRUE
  /\ UNCHANGED <<rows, metaRow, metaReplan, seen, lock, plan, intent, rowSpec, tgt, pend, out, tries, ovr, crashes,
                 offs, mgrOn, due, rung, replanAsk, pasted, pageShows>>

\* A worker runs `decide --replanned`. Refused at step 3 (exit 2) unless REGRESS_WORKER_REPLAN.
WorkerReplans ==
  /\ REGRESS_WORKER_REPLAN /\ metaReplan
  /\ rows' = Append(rows, [k |-> "REPLANNED", ch |-> "none", by |-> "worker"])
  /\ metaReplan' = FALSE /\ node' = "done"
  /\ UNCHANGED <<closedOut, metaRow, seen, lock, plan, intent, rowSpec, tgt, pend, out, tries, ovr, crashes, offs,
                 mgrOn, due, rung, replanAsk, pasted, pageShows>>

DeadlinePasses ==
  /\ ~due /\ due' = TRUE
  /\ UNCHANGED <<node, closedOut, rows, metaRow, metaReplan, seen, lock, plan, intent, rowSpec, tgt, pend, out, tries,
                 ovr, crashes, offs, mgrOn, rung, replanAsk, pasted, pageShows>>

ManagerGoesOffline ==
  /\ ALLOW_OFFLINE /\ mgrOn /\ offs < MaxOffline /\ Idle("mgr") /\ Idle("rec")
  /\ mgrOn' = FALSE /\ offs' = offs + 1 /\ replanAsk' = FALSE
  /\ UNCHANGED <<node, closedOut, rows, metaRow, metaReplan, seen, lock, plan, intent, rowSpec, tgt, pend, out, tries,
                 ovr, crashes, due, rung, pasted, pageShows>>

ManagerComesOnline ==
  /\ ~mgrOn /\ mgrOn' = TRUE
  /\ UNCHANGED <<node, closedOut, rows, metaRow, metaReplan, seen, lock, plan, intent, rowSpec, tgt, pend, out, tries,
                 ovr, crashes, offs, due, rung, replanAsk, pasted, pageShows>>

\* The end states: the node is done, no call runs, nothing is left to repair, print or re-plan.
Finished ==
  /\ node = "done" /\ \A p \in Procs : Idle(p)
  /\ seen = Len(rows) /\ ~metaReplan /\ ~NeedsRepair
  /\ UNCHANGED vars

Next ==
  \/ \E p \in Answerers, c \in {"opt", "custom"} : Answer(p, c)
  \/ PageOverrides \/ ManagerReplans
  \/ RecordDefaults \/ RecordRepairs \/ RecordPicksUp \/ RecordReminds \/ ManagerPastesAnswer
  \/ \E p \in Procs : Enter(p) \/ Step(p) \/ Crash(p)
  \/ OutsideDone \/ WorkerReplans \/ DeadlinePasses \/ ManagerGoesOffline \/ ManagerComesOnline
  \/ Finished

Spec == Init /\ [][Next]_vars

\* live.cfg: calls in flight finish, record runs, the Manager comes back and re-plans when told.
\* The answerers, the owner's override, crashes, the outside close and going offline are not forced.
Fairness ==
  /\ \A p \in Procs : SF_vars(Enter(p)) /\ WF_vars(Step(p))
  /\ SF_vars(RecordRepairs) /\ SF_vars(RecordPicksUp) /\ SF_vars(RecordReminds) /\ SF_vars(RecordDefaults)
  /\ SF_vars(ManagerReplans) /\ WF_vars(ManagerComesOnline) /\ WF_vars(DeadlinePasses)

FairSpec == Spec /\ Fairness

\* ---------------------------------------------------------------- rules (7.6), in the reader's words

TypeOK ==
  /\ node \in {"open", "inprog", "done"} /\ Len(rows) <= MaxRows
  /\ metaRow \in 0..MaxRows /\ seen \in 0..MaxRows /\ lock \in Procs \cup {"none"}
  /\ \A p \in Procs : out[p] \in {"none", "recorded", "already", "defaulted", "closed", "refused", "crashed",
                                   "repaired", "nothing"}

\* A doorbell names only a row that exists, and record prints only rows that exist.
DeliveredImpliesRecorded ==
  /\ \A r \in rung : r \in 1..Len(rows) /\ (rows[r].k \in {"OVERRIDE"} \/ r = W)
  /\ seen <= Len(rows)

\* The winner never changes once it exists (an action property).
OneWinner == [][W # 0 => W' = W]_vars

\* The node is done by `decide` or `record` only after a winning row exists (an action property:
\* a step that closes the node, other than the outside close, happens only with a winner).
DoneOnlyWithRowOrOutside == [][(node # "done" /\ node' = "done" /\ ~(closedOut' /\ ~closedOut)) => W # 0]_vars

\* A DEFAULTED row is written only when no decision row is before it.
DefaultOnlyWhenUnanswered ==
  \A i \in DOMAIN rows : rows[i].k = "DEFAULTED" => \A j \in 1..(i - 1) : ~IsWin(rows[j])

\* Every `decide` call ends with a told result; a crash is exit 1 or a timeout, which the caller also sees.
LoserTold ==
  \A p \in Procs : Idle(p) /\ intent[p] # "none" =>
    out[p] \in {"recorded", "already", "defaulted", "closed", "refused", "crashed", "repaired", "nothing"}

\* A task blocked by the decision becomes ready (the node is done) only after a winning row exists,
\* unless the node was closed outside.
NoUnblockBeforeRecord == node = "done" => (W # 0 \/ closedOut)

\* While the winner is custom and no REPLANNED row exists, the node is not done (unless closed outside).
CustomKeepsBlocked == (WinCustom /\ ~HasReplanned /\ ~closedOut) => node # "done"

\* A REPLANNED row exists only after a custom winner, and only the Manager session writes it.
ReplannedOnlyAfterCustom ==
  \A i \in DOMAIN rows : rows[i].k = "REPLANNED" => (W # 0 /\ W < i /\ rows[W].ch = "custom" /\ rows[i].by = "mgr")

\* Added by the model. A decision closed outside stays closed: nothing moves it back to open or in
\* progress, so a task that became ready stays ready.
ClosedStaysClosed == [][node = "done" => node' = "done"]_vars

\* Added by the model. Meta decided_row, once written, names the winner.
MetaIsWinner == metaRow # 0 => metaRow = W

\* Added by the model. What `run.py answer --decision` pastes to the worker is the winning answer.
AnswerIsWinner == pasted # -1 => pasted = W

\* Added by the model. The card says "Not recorded" only when no row of the page's answer exists.
PageToldTruth == pageShows = "notRecorded" => \A i \in DOMAIN rows : rows[i].by # "page"

\* ---------------------------------------------------------------- liveness (live.cfg, FairSpec)

\* With the fixes a decision has at most three rows: the winner, one override (ovr < 1), one REPLANNED row
\* (FIX_REPLAN_GUARD). rows3.cfg checks it.
RowsAtMost3 == Len(rows) <= 3

\* Every row (the winner, an override, a REPLANNED row) is eventually printed to a Manager. Rows 1 to 3:
\* RowsAtMost3 holds with the fixes, and one branch per row keeps the temporal check short.
EventuallySeen == \A i \in 1..3 : [](Len(rows) >= i => <>(seen >= i))

\* A decision whose winner is an option or the default is eventually done (the repair).
EventuallyDone == [](W # 0 /\ ~WinCustom => <>(node = "done"))

\* A custom winner is eventually done, by the Manager's re-plan or an outside close.
EventuallyReplanned == [](WinCustom => <>(node = "done" /\ (HasReplanned \/ closedOut)))
=============================================================================
