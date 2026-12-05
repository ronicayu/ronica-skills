# Patterns: how parts and outside systems talk

Read `../pattern-selection.md` first. The inputs that decide here are the entry points, the limits of outside systems, and how fresh each read must be.

Contents: in-process call · request and response · work queue · publish and subscribe · pull by polling · push by callback · events over a connection you open · file or batch exchange · translating adapter · transactional outbox · replace piece by piece

## In-process call

- **Shape:** one module calls another's interface inside the same process.
- **Fits when:** both sides are in one deployable. It is the default until something forces a network between them.
- **Costs:** the two sides release together and fail together.
- **Goes wrong when:** the call reaches past the interface into the other module's data.
- **Start with:** this, always.

## Request and response

- **Shape:** the caller sends a request over the network and waits for the answer.
- **Fits when:** the caller needs the answer to continue; the callee is fast and usually up; the two are deployed separately.
- **Costs:** the caller is down when the callee is; a chain of such calls multiplies delay and failure.
- **Goes wrong when:** the work takes longer than a caller can reasonably wait, or the chain grows past two hops.
- **Start with:** a timeout, and a decision about what the caller does when the callee is down.

## Work queue

- **Shape:** the caller puts a message on a queue and moves on; one worker picks it up later.
- **Fits when:** the work is slow, bursty or may be retried; the caller does not need the result now.
- **Costs:** results arrive later and need a way back; duplicates and poison messages must be handled.
- **Goes wrong when:** the caller in fact needs the result at once and polls the queue in a loop.
- **Start with:** one queue, an idempotency key on each message, and a place for messages that keep failing.

## Publish and subscribe

- **Shape:** a part announces a fact; any number of subscribers receive it.
- **Fits when:** several consumers need the same fact; the producer should not know them.
- **Costs:** no single place shows the whole flow; ordering and replays need care.
- **Goes wrong when:** used to ask a question or to pass a command to one specific part.
- **Start with:** see event-driven in `structure.md`.

## Pull by polling

- **Shape:** the consumer asks the provider at intervals: "anything new for me?"
- **Fits when:** the consumer cannot receive calls (no public address, a client behind a firewall, a long-lived outbound connection only); a delay of seconds to minutes is acceptable; volume is low.
- **Costs:** delay up to one interval; calls that return nothing; the provider must keep a stable list of pending items.
- **Goes wrong when:** the interval is tuned ever shorter to hide the delay, or the pending list has no stable identifiers, so items are handled twice or lost.
- **Start with:** a list of pending items with stable ids, and an acknowledgement after each one is handled.

## Push by callback

- **Shape:** the provider calls the consumer when something happens. Also called a webhook.
- **Fits when:** the consumer has a reachable address; events should arrive within seconds; the provider can retry.
- **Costs:** the consumer must be up, must verify the caller, and must tolerate duplicates and reordering.
- **Goes wrong when:** the provider's callback deadline is shorter than the consumer's work. The consumer must acknowledge first and work afterwards.
- **Start with:** acknowledge at once, queue the work, and de-duplicate on the event id.

## Events over a connection you open

- **Shape:** the consumer opens a long-lived connection to the provider, and the provider sends events down it.
- **Fits when:** the consumer has no public address, or may not open one; the provider offers such a connection; events should arrive within seconds.
- **Costs:** a connection to keep alive and re-open; events sent while it is down are lost unless the provider replays them or the consumer catches up; usually one process holds the connection, so several copies need to agree which one.
- **Goes wrong when:** nothing covers the gap after a reconnect, and events are lost without a trace.
- **Start with:** acknowledge at once, de-duplicate on the event id, and pull what was missed after each reconnect.

## File or batch exchange

- **Shape:** one side writes a file or a batch; the other reads it later.
- **Fits when:** the data is naturally a document or a full set; people already exchange such files; hours of delay are acceptable; the two sides belong to different organisations.
- **Costs:** delay; partial files; no answer to "did they get it" without an extra step.
- **Goes wrong when:** the file's meaning is carried by its name or its place in a folder.
- **Start with:** an identifier and a version inside the file, and a receipt going back.

## Translating adapter

- **Shape:** a thin part at the boundary that translates an outside system's terms and calls into the system's own, in both directions. Also called an anti-corruption layer.
- **Fits when:** the outside system's model differs from yours; the inputs call a change of that system or channel likely; its identifiers must not spread through your data.
- **Costs:** a translation to maintain; one more place where a field can be dropped.
- **Goes wrong when:** rules about the business move into the adapter. It translates and reports who did what. It decides nothing.
- **Start with:** one adapter per outside system, holding only translation and identity.

## Transactional outbox

- **Shape:** a change and the message announcing it are written in one database transaction; a separate step sends the message.
- **Fits when:** a state change must always be followed by a message, and losing either is a defect.
- **Costs:** a table and a sender to run; messages may be sent twice.
- **Goes wrong when:** consumers cannot handle a duplicate.
- **Start with:** only where a lost message has a named consequence in the inputs.

## Replace piece by piece

- **Shape:** the new system takes over one flow at a time, in front of or beside the old one, until the old one is empty. Also called a strangler.
- **Fits when:** the product is live with users and data that must keep working; a big-bang cutover is too risky.
- **Costs:** two systems run together for the whole period; routing between them; data kept in step.
- **Goes wrong when:** it is planned for a product that is not live. With nothing to keep running, build the new shape directly.
- **Start with:** the one flow that hurts most and has the fewest ties to the rest.
