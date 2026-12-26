# Tech stack: the interface

Read `../tech-stack.md` first. Checked: 2026-12-26. A line marked *(judgement)* has no published source.

These options answer three separate questions. Most systems need one answer to the first, and none or one to each of the others.

1. A caller asks and needs an answer: resource-style HTTP, operation-style HTTP, Connect, gRPC, GraphQL or shared types.
2. One side pushes to the other: Server-Sent Events, WebSocket, webhooks or message events.
3. An AI agent is the caller at run time: MCP.

**HTTP or REST is not a choice.** HTTP is the protocol and REST is a style on top of it. gRPC also runs on HTTP/2. The choice on HTTP is between resources ("an order") and operations ("recalculate the quote"). The backend language is a separate choice: most run in any common language. Connect is stable in a few, and shared types need TypeScript.

## Start here *(judgement)*

| Situation | Default | Leave it when |
| --- | --- | --- |
| Callers outside your control, or not known yet | Resource-style HTTP with an OpenAPI contract | Many kinds of client need different parts of connected data: GraphQL |
| The operation is a verb | Operation-style HTTP, with the same contract and tools | A read should be cached by shared caches: make it a GET |
| Your own services in several languages, or a typed contract that browsers also use | Connect | Your language's library is not stable yet |
| Your own services with a measured latency limit, two-way streams, or gRPC already in use | gRPC | A browser must call it directly |
| One TypeScript repository, client and server released together | Shared types (tRPC) | Another caller is likely |
| The server sends progress, tokens or notices | Server-Sent Events | The client must also send often |
| Both sides send all the time | WebSocket | One direction is enough |
| Tell another organisation's system that something happened | Webhook, plus an endpoint to fetch what was missed | The receiver needs a guaranteed order |
| Several of your own parts need the same fact, each in its own time | Message events | The caller needs the answer now |
| Customers already have programs written for another vendor's interface | That vendor's format, kept apart from your own core by one adapter | They would accept yours |
| AI agents use the product | An MCP server with a few task-level tools, on the same core functions as the API | The caller is ordinary code |

Resources and operations may live in one contract: things as resources, and the one action that is not a thing as an operation. Name the rule in the repository, so that agents do not mix them at random.

## Resource-style HTTP (what is usually called a REST API)

- **Fits when:** callers are unknown or outside your control; the product is mostly things that are created, read, changed and removed.
- **Costs:** fixed answers return too much, or need several calls. GitHub's REST API caused over 60 % of the requests to its database tier, and its users still needed several calls ([GitHub, 2016](https://github.blog/developer-skills/github/the-github-graphql-api/)).
- **Goes wrong when:** every verb is forced into a resource, or a field is renamed under callers who cannot be updated.
- **Why agents do well with it:** one `curl` line reproduces a failure, and generic tools lint, compare and fuzz the contract.
- **Follow:** RFC 9110 for methods and status codes, RFC 9457 for error bodies, RFC 9111 for caching, and one published style guide, named in the repository: [Zalando](https://opensource.zalando.com/restful-api-guidelines/) or [Google AIP](https://google.aip.dev/general). Pagination has no RFC: take the guide's rule, and have it from the first version.

## Operation-style HTTP

- **Fits when:** the interface is a list of actions, each with its own permission. Slack calls its Web API ["HTTP RPC-style methods"](https://docs.slack.dev/apis/web-api/).
- **Costs:** more endpoints. A cached POST answer never serves another POST (RFC 9110, section 9.3.3), and the method no longer says what is safe to repeat.
- **Goes wrong when:** a retried action runs twice. Accept an idempotency key on every action that changes something. The `Idempotency-Key` header is still an IETF draft, and Stripe uses it in practice.

## Connect

- **Fits when:** you want one strict contract (Protobuf) for services and browsers. It serves gRPC clients, and also plain JSON over HTTP with real status codes, [without a proxy](https://connectrpc.com/docs/introduction/).
- **Costs:** Protobuf in the build. Maturity differs: Go, TypeScript, Swift and Dart are stable; Python and Kotlin are beta; Rust is before 1.0.
- **Goes wrong when:** no public first-hand failure was found, which may only mean that it is young.
- **Outdated code:** version 2 of connect-go removed the generic request and response types of version 1. Put the migration page in the agent instructions.

## gRPC

- **Fits when:** calls between your own services have a measured latency limit, stream in both directions, or already use it. Uber's 99th-percentile write latency for one store fell from 34.1 to 13.6 ms, and it [kept REST beside it](https://www.uber.com/us/en/blog/high-performance-grpc/) "for compatibility and operational simplicity".
- **Costs:** [a browser cannot call it directly](https://learn.microsoft.com/en-us/aspnet/core/grpc/comparison); messages are binary, so an agent needs extra tools to read them; gRPC-Web's roadmap [plans no new features](https://github.com/grpc/grpc-web/blob/master/doc/roadmap.md) and points to gRPC-Gateway.
- **Goes wrong when:** the balancer works per connection. One long HTTP/2 connection then sends [every call to one copy](https://kubernetes.io/blog/2018/11/07/grpc-load-balancing-on-kubernetes-without-tears/).
- **Check that the gain is gRPC's:** LinkedIn kept its HTTP framework, changed only JSON to Protobuf, and got [up to 60 % lower latency on large payloads](https://www.linkedin.com/blog/engineering/infrastructure/linkedin-integrates-protocol-buffers-with-rest-li-for-improved-m).

## GraphQL

- **Fits when:** many kinds of client read different parts of connected data.
- **Costs:** access is checked for each relation, not once for each call; queries need limits on depth and cost, because the caller writes them ([graphql.org](https://graphql.org/learn/security/)).
- **Goes wrong when:** one query becomes hundreds of database reads. sennder [left it after three years](https://www.sennder.com/blog/the-rise-and-fall-of-graphql-at-sennder) for this and for access rules, and went to operation-style endpoints.

## Shared types (tRPC)

- **Fits when:** client and server are TypeScript, in one repository, released together. A changed type then fails the caller's build, with no generated code.
- **Costs:** TypeScript on both sides, and no contract that another language can read. Its OpenAPI export [is alpha](https://trpc.io/docs/openapi).
- **Goes wrong when:** an old browser tab or a phone app still runs last week's client. The build cannot see it: only add fields, or force a reload.

## Server-Sent Events

- **Fits when:** only the server sends. It is an ordinary HTTP answer. A browser's `EventSource` reconnects by itself; a program that sends a POST and reads the stream does not.
- **Costs:** replay after a reconnect is your work. Without HTTP/2 a browser opens [at most six connections for each domain](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events).
- **Goes wrong when:** a proxy holds the stream back, or closes it when idle. Turn buffering off, send a comment line about every 15 seconds, and test through the real proxy.
- **Say how a stream ends:** send a last message that means "complete", and one that means "failed". A caller that sees neither knows that the answer broke off.

## WebSocket

- **Fits when:** both sides send often over a long session: shared editing, chat, live control.
- **Costs:** you define requests, errors and versions yourself; each connection holds state on one copy; a deploy must drain the connections ([Compose, 2025](https://dev.to/atuljalan/lessons-from-scaling-websockets-3ll4)).
- **Goes wrong when:** all clients reconnect at once after a deploy. Spread the reconnects.
- "Serverless cannot serve WebSocket" is no longer true everywhere, but connections end at a time limit. Read the provider's page.

## Webhook

- **Fits when:** the receiver is another organisation and can offer an HTTPS address.
- **Costs:** the sender runs retries, a list of failed deliveries and replay. The receiver verifies the signature, removes duplicates and answers at once.
- **Goes wrong when:** nobody watches the failures. Follow [Standard Webhooks](https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md) for ids and signatures.
- See also "Webhook" in `../patterns/integration.md`.

## Message events

- **Fits when:** several consumers need the same fact, and must fail and deploy apart from the producer.
- **Costs:** messages arrive more than once; saving and sending must be one step ("Transactional outbox" in `../patterns/integration.md`); a broker to run.
- **Goes wrong when:** one slow message blocks all behind it in its partition. Uber [built a proxy for this](https://www.uber.com/en-US/blog/kafka-async-queuing-with-consumer-proxy/).
- **Follow:** CloudEvents for the envelope, AsyncAPI for the contract.

## MCP

- **Fits when:** AI agents of other people use the product and should find its tools by themselves.
- **Costs:** tool definitions fill the agent's context. Offer a few tools that each finish a task; [one tool for each endpoint is a common error](https://www.anthropic.com/engineering/writing-tools-for-agents).
- **Goes wrong when:** the code follows an older protocol version. The version of 2026-07-28 has no `initialize` step and no sessions. State the version in the agent instructions.

## The contract and its checks

| Option | Contract | Lint | Breaking change | Behaviour matches the contract |
| --- | --- | --- | --- | --- |
| Resource or operation style | OpenAPI 3.1 | Spectral, Redocly or vacuum | `oasdiff breaking --fail-on ERR` | Schemathesis on the running service |
| gRPC, Connect | Protobuf | `buf lint` | `buf breaking` | Generated server types; Schemathesis for gRPC |
| GraphQL | Schema | graphql-eslint | `graphql-inspector diff` | Schemathesis |
| Shared types | The TypeScript types | TypeScript strict | The compiler, inside one repository only | Compiler and tests |
| WebSocket, message events | AsyncAPI | Spectral | `@asyncapi/diff`, or the schema registry's rule | Validate each message against its schema |
| Webhook | OpenAPI `webhooks` | OpenAPI linter | oasdiff: test first that it covers `webhooks` | Tests with a bad signature, a duplicate and a retry |
| MCP | JSON Schema of each tool | Conformance suite | No established tool found: keep a copy of the tool list and compare it | Task tests with a model |

- **Write OpenAPI 3.1, not 3.2.** The linters read 3.2, but openapi-generator did not on the date above.
- **Optic is archived.** Use oasdiff.
- **Compare with the released contract,** not with the last commit of the branch.

## Contract first, or code first

- An interface with a separate or outside caller: write the contract first, in its own commit, and check it before any handler exists.
- Inside one repository: code first is fine when CI exports the contract, commits it and compares it.
- Generate the client. Do not let an agent write calls to your own API by hand: guessed endpoints and arguments are a measured weak point. No open model solved more than 40 % of the calls to public web interfaces in [one benchmark](https://arxiv.org/abs/2509.20172), and output limited to what the OpenAPI file allows [had no illegal address, method or argument](https://arxiv.org/abs/2607.05936). Neither tested an agent with your contract in its repository.
- No controlled study compares contract first with code first for coding agents. The advice above is a judgement.
