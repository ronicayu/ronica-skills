# Patterns: long tasks, approvals and multi-step flows

Read `../pattern-selection.md` first. The inputs that decide here are the key flows with their unhappy paths, who approves what, and how long a step may take.

Contents: do the work in the request · job with a status · central coordinator · reacting parts · steps with compensation · approval on a version · model proposes, code checks, person confirms

## Do the work in the request

- **Shape:** the caller waits while the work is done and gets the result back.
- **Fits when:** the work finishes quickly enough for the result to come back over the same connection.
- **Goes wrong when:** the work grows to seconds or more, or the response is lost on the way back. Callers time out and retry, and unless the work is safe to repeat it runs twice.
- **Start with:** this, until a step is measured to be slow.

## Job with a status

- **Shape:** the request records a job and returns its id at once. A worker does the job. The caller asks for the status, or is told when it changes.
- **Fits when:** work takes seconds to hours; it must survive a restart; the caller cannot hold a connection open for it, such as a browser, or a chat channel that gives up after a few seconds and retries.
- **Costs:** a job store, workers, a status the caller must understand; retries need the job to be safe to run twice.
- **Goes wrong when:** a job is not safe to run again. Queues deliver more than once and restarts replay finished work, so side effects repeat; jobs that touch the same data at once can corrupt it.
- **Start with:** one worker, a job table with states (queued, running, done, failed), and outputs written once under the job's id.

## Central coordinator

- **Shape:** one part holds the flow: it tells each step what to run, stores and reads the state of each step, decides what comes next, and handles recovery when a step fails. Also called orchestration.
- **Fits when:** the flow is complex: several steps, waits for people or timers, and unhappy paths such as an answer that never arrives; someone must be able to see the state of each run and pause, resume or retry it.
- **Start with:** a table of states and allowed moves, and one function that applies a move. Add a workflow engine only when the table stops being enough.

## Reacting parts

- **Shape:** no part holds the flow. Each reacts to the previous part's event and emits its own. Also called choreography.
- **Costs:** the flow is written down in no single place; often the only way to see it is to watch the running system, which makes it hard to debug and to change.
- **Goes wrong when:** the flow gains steps and parts: it becomes hard to track which part reacts to what, and the progress of a run is hard to see.
- **Start with:** two parts and one event. Past three steps, reconsider a coordinator.

## Steps with compensation

- **Shape:** a flow across several owners runs as a series of local steps. When a later step fails, earlier ones are undone by explicit compensating steps. Also called a saga.
- **Fits when:** one business action changes data in several stores that cannot share a transaction.
- **Start with:** avoid it by keeping the data in one store. Use it only where the split of stores is already decided.

## Approval on a version

- **Shape:** the system prepares a version of something and lists it as waiting for a named role. The person sees exactly that version and approves or rejects. The approval records who, when and which version, and is refused if the version has been superseded.
- **Goes wrong when:** the approval is not tied to exactly what the person was shown, so content changed or disguised after review gets approved.
- **Start with:** a digest over what the person is shown, checked on approval; one record per approval; idempotence on the channel's event id.

## Model proposes, code checks, person confirms

- **Shape:** a language model drafts or judges. Deterministic code validates the result against rules and data. A person confirms what matters. The confirmed result, not the model's raw output, is what later steps use.
- **Fits when:** part of the work is judgement; the result can be checked by code, such as tests; a person must still review what the checks cannot settle.
- **Costs:** every model output needs a check; evaluation sets to maintain, sensitive enough to catch a drop in quality.
- **Goes wrong when:** a re-run calls the model afresh: the same input can give a different result.
- **Start with:** store each judgement with its inputs, make later steps read the stored judgement, and test that a re-run with unchanged inputs changes nothing.
