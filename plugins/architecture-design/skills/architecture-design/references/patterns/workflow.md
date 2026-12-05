# Patterns: long tasks, approvals and multi-step flows

Read `../pattern-selection.md` first. The inputs that decide here are the key flows with their unhappy paths, who approves what, and how long a step may take.

Contents: do the work in the request · job with a status · central coordinator · reacting parts · steps with compensation · approval on a version · model proposes, code checks, person confirms

## Do the work in the request

- **Shape:** the caller waits while the work is done and gets the result back.
- **Fits when:** the work finishes in about a second; it either all happens or none of it does.
- **Costs:** the caller is blocked; a slow step makes everything behind it slow.
- **Goes wrong when:** the work grows: a generated document, a call to a slow outside system. Callers time out and retry, and the work runs twice.
- **Start with:** this, until a step is measured to be slow.

## Job with a status

- **Shape:** the request records a job and returns its id at once. A worker does the job. The caller asks for the status, or is told when it changes.
- **Fits when:** work takes seconds to hours; it must survive a restart; the same inputs must give the same outputs; the caller is a person or a chat channel that cannot hold a connection open.
- **Costs:** a job store, workers, a status the caller must understand; retries need the job to be safe to run twice.
- **Goes wrong when:** jobs change shared state as they go, so a retry or two jobs at once corrupt it. A job should read named inputs and write new outputs.
- **Start with:** one worker, a job table with states (queued, running, done, failed), and outputs written once under the job's id.

## Central coordinator

- **Shape:** one part holds the flow as an explicit state machine: it tells each step to run, waits, and decides what comes next. Also called orchestration.
- **Fits when:** the flow has a defined order, deadlines and unhappy paths (rejected, superseded, timed out); someone must be able to ask "where is this, and who is it waiting for"; the flow's rules change often.
- **Costs:** the coordinator knows every step, so it changes whenever the flow does; it must not become the place where each step's own rules live.
- **Goes wrong when:** steps start calling each other behind the coordinator's back, and its picture of the flow goes stale.
- **Start with:** a table of states and allowed moves, and one function that applies a move. Add a workflow engine only when the table stops being enough.

## Reacting parts

- **Shape:** no part holds the flow. Each reacts to the previous part's event and emits its own. Also called choreography.
- **Fits when:** parts belong to different teams; the flow is short and rarely changes; nobody needs a single view of it.
- **Costs:** the flow exists only in people's heads and in traces; a missing event stops it silently.
- **Goes wrong when:** the flow gains approvals, deadlines or compensation. Those need one owner.
- **Start with:** two parts and one event. Past three steps, reconsider a coordinator.

## Steps with compensation

- **Shape:** a flow across several owners runs as a series of local steps. When a later step fails, earlier ones are undone by explicit compensating steps. Also called a saga.
- **Fits when:** one business action changes data in several stores that cannot share a transaction.
- **Costs:** every step needs an undo that is itself safe to retry; the system is visibly inconsistent in between.
- **Goes wrong when:** a step cannot be undone (a message sent, goods ordered) and the design did not put it last or hold it behind an approval.
- **Start with:** avoid it by keeping the data in one store. Use it only where the split of stores is already decided.

## Approval on a version

- **Shape:** the system prepares a version of something and lists it as waiting for a named role. The person sees exactly that version and approves or rejects. The approval records who, when and which version, and is refused if the version has been superseded.
- **Fits when:** a person must take responsibility for a result; the thing approved can change while it waits; approvals arrive through a channel that may deliver twice or late.
- **Costs:** every approvable thing needs a version and a digest; superseded requests must be withdrawn; someone must decide what a rejection does.
- **Goes wrong when:** the approval names the thing but not its version, so a person approves what they did not see. Or when the only path drawn is "approved": rejected, superseded and two requests at once are the common cases.
- **Start with:** a digest over what the person is shown, checked on approval; one record per approval; idempotence on the channel's event id.

## Model proposes, code checks, person confirms

- **Shape:** a language model drafts or judges. Deterministic code validates the result against rules and data. A person confirms what matters. The confirmed result, not the model's raw output, is what later steps use.
- **Fits when:** part of the work is judgement over messy input; the rest is computable; a wrong result has a cost someone must own; outputs must be reproducible later.
- **Costs:** every model output needs a schema and a check; confirmed judgements must be stored so that a re-run does not ask the model again; evaluation sets to maintain.
- **Goes wrong when:** the model's output flows straight into results, or a re-run calls the model afresh and unrelated parts of the result change.
- **Start with:** store each judgement with its inputs, make later steps read the stored judgement, and test that a re-run with unchanged inputs changes nothing.
