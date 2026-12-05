# Provenance: combinations.md

## 1. One deployable (modular monolith): modules run in one process and share one database, in which each module keeps its data in its own schema and no module reads another's tables. A database server per module is not needed; schema-per-module is the light form of "database per service", not its absence.

- definition | Grzybek. Modular Monolith with DDD (reference implementation, author's repository README). n.d. §3.1 "Key assumptions" | https://raw.githubusercontent.com/kgrzybek/modular-monolith-with-ddd/master/README.md | "Each Module **has it's own data** in a separate schema - shared data is not allowed"
- definition | Richardson. Pattern: Database per service. n.d. "Solution" | https://microservices.io/patterns/data/database-per-service.html | "Schema-per-service – each service has a database schema that’s private to that service"
- case | Shopify (Westeinde). Deconstructing the Monolith: Designing Software that Maximizes Developer Productivity. 2019 | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity | "A modular monolith is a system where all of the code powers a single application and there are strictly enforced boundaries between different domains."

## 2. Microservices: each service keeps its data private and reachable only through its API. A database shared between services couples them at development time (schema changes must be coordinated) and at run time (one service's transactions can block another's).

- definition | Richardson. Pattern: Database per service. n.d. "Solution" | https://microservices.io/patterns/data/database-per-service.html | "Keep each microservice’s persistent data private to that service and accessible only via its API."
- definition | Richardson. Pattern: Shared database. n.d. drawbacks | https://microservices.io/patterns/data/shared-database.html | "Development time coupling - a developer working on, for example, the OrderService will need to coordinate schema changes with the developers of other services that access the same tables."
- case | Stitch Fix. Unsharing the Database. 2016 | https://multithreaded.stitchfix.com/blog/2016/05/03/un-sharing-the-database/ | "Finally, and most importantly, the shared database has become a coupling point between teams, slowing down our ability to make changes."

## 3. Database per service: no ACID transaction spans two services. A business transaction that spans two becomes a saga: a sequence of local transactions with compensating transactions that undo completed steps, plus countermeasures for the isolation a saga lacks.

- definition | Richardson. Pattern: Saga. n.d. "Solution" | https://microservices.io/patterns/data/saga.html | "the changes made by the completed steps are undone by compensating transactions."
- definition | Richardson. Pattern: Saga. n.d. "Resulting context" | https://microservices.io/patterns/data/saga.html | "consequently, a saga developer must typical use countermeasures, which are design techniques that implement isolation."

## 4. Separately deployed services that share one database, as Service-based may: allowed only when no table is written by more than one service; every schema change must stay backward-compatible with the current and previous versions of all services, and schema changes still need coordinating between them.

- definition | AWS. Prescriptive Guidance: Shared-database-per-service pattern. n.d. | https://docs.aws.amazon.com/prescriptive-guidance/latest/modernization-data-persistence/shared-database.html | "make sure that you avoid hot tables (single tables that multiple microservices write to). All your database changes must also be backward-compatible"
- definition | AWS. Prescriptive Guidance: Shared-database-per-service pattern. n.d. | https://docs.aws.amazon.com/prescriptive-guidance/latest/modernization-data-persistence/shared-database.html | "developers can drop columns or tables only if objects are not referenced by the current and previous versions"
- case | Datadog. Breaking up a monolith: How we’re unwinding a shared database at scale. 2025 | https://www.datadoghq.com/blog/engineering/unwinding-shared-database/ | "Teams trying to evolve their data models may discover that their database schema is their API—and they have no way of knowing who else depends on it."

## 5. Event sourcing: queries need a read model (CQRS) built from the events.

- definition | Richardson. Pattern: Event sourcing. n.d. "Resulting context" | https://microservices.io/patterns/data/event-sourcing.html | "As a result, the application must use Command Query Responsibility Segregation (CQRS) to implement queries."

## 6. Publish and subscribe from a part that also writes a database: without a transactional outbox (or event sourcing), an event can be lost, or sent for a change that was rolled back.

- definition | Richardson. Pattern: Transactional outbox. n.d. "Forces" | https://microservices.io/patterns/data/transactional-outbox.html | "If the database transaction commits then the messages must be sent. Conversely, if the database rolls back, the messages must not be sent"
- definition | Richardson. Pattern: Transactional outbox. n.d. "Related patterns" | https://microservices.io/patterns/data/transactional-outbox.html | "The Event sourcing is an alternative solution"
- case | SeatGeek. The Transactional Outbox Pattern: Transforming Real-Time Data Distribution at SeatGeek. 2025 | https://chairnerd.seatgeek.com/transactional-outbox-pattern/ | "we settled on the transactional outbox pattern for its simplicity and effectiveness in addressing the dual-write problem while ensuring data integrity."

## 7. Webhook: the consumer needs an address the provider can reach. Where nothing may be exposed, the consumer polls a status endpoint or holds a connection it opened (long polling, WebSockets).

- definition | Microsoft. Asynchronous Request-Reply pattern (Azure Architecture Center). 2026. "When to use this pattern" | https://learn.microsoft.com/en-us/azure/architecture/patterns/asynchronous-request-reply | "You call a service that uses only the HTTP protocol and the return service can't send callbacks because of firewall restrictions on the client side."
- definition | Microsoft. Asynchronous Request-Reply pattern. 2026. "Solution" | https://learn.microsoft.com/en-us/azure/architecture/patterns/asynchronous-request-reply | "Polling works well for client-side code when callback endpoints are unavailable or when long-running connections add too much complexity."

## 8. Do the work in the request only when the slowest step fits inside the caller's deadline. Otherwise accept the request, return a status location, and let the caller check the status (a job with a status).

- definition | Microsoft. Asynchronous Request-Reply pattern. 2026. "Context and problem" | https://learn.microsoft.com/en-us/azure/architecture/patterns/asynchronous-request-reply | "the back end does long-running background work for minutes or for extended periods. In these cases, you can't wait for the work to finish before you send a response."

## 9. Work queue or job with retries: the work must be safe to run twice (idempotent), because a broker or relay may deliver a message more than once.

- definition | Richardson. Pattern: Transactional outbox. n.d. "Resulting context" | https://microservices.io/patterns/data/transactional-outbox.html | "since message Consumers usually need to be idempotent (because a message broker can deliver messages more than once) this is typically not a problem."
- definition | Microsoft. Competing Consumers pattern (Azure Architecture Center). 2026. "Problems and considerations" | https://learn.microsoft.com/en-us/azure/architecture/patterns/competing-consumers | "it might need to implement the operations that those service instances perform as idempotent to minimize the effects when it retrieves and processes a single message more than once."
- case | Stripe. Designing robust and predictable APIs with idempotency. 2017 | https://stripe.com/blog/idempotency | "accidentally calling it twice would lead to the customer being double-charged, which is very bad."

## 10. Several stateless copies: no state in the process; sessions, jobs and files live in a shared backing store.

- definition | Wiggins. The Twelve-Factor App. 2017 (last updated). "VI. Processes" | https://12factor.net/processes | "Twelve-factor processes are stateless and share-nothing. Any data that needs to persist must be stored in a stateful backing service, typically a database."
- definition | Wiggins. The Twelve-Factor App. 2017. "VI. Processes" | https://12factor.net/processes | "Sticky sessions are a violation of twelve-factor and should never be used or relied upon."

## 11. Shared copy with a tenant column: every request, background job and message must carry the tenant context, and every access to a pooled resource (table, cache, queue) must be checked against the tenant boundary, or data crosses tenants.

- definition | AWS. Well-Architected SaaS Lens, SEC 2: How are you ensuring that tenant resources are protected from cross-tenant access? n.d. | https://wa.aws.amazon.com/saas.question.SEC_2.en.html | "For pooled compute resources, each attempt to access a tenant resource is challenged by policy that validates that the request does not cross a tenant boundary."
- definition | AWS. Well-Architected SaaS Lens, SEC 2. n.d. | https://wa.aws.amazon.com/saas.question.SEC_2.en.html | "Each request is accompanied by tenant context that is used to acquire tenant-scoped credentials that are used to access resources associated with that tenant."
- definition | Microsoft. Architectural approaches for storage and data in multitenant solutions. 2026 | https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/approaches/storage-data | "Instead, consider using a single set of multitenant tables with a tenant identifier column."

## 12. Choreography suits simple flows with few participants. Once a flow is complex, must have its state tracked in one place, or needs compensation, it needs orchestration.

- definition | Microsoft. Saga Design Pattern (Azure Architecture Center). 2025. "Choreography" / "Orchestration" | https://learn.microsoft.com/en-us/azure/architecture/patterns/saga | "The orchestrator performs saga requests, stores and interprets the states of each task, and handles failure recovery by using compensating transactions."
- definition | Microsoft. Saga Design Pattern. 2025. "Choreography" | https://learn.microsoft.com/en-us/azure/architecture/patterns/saga | "Good for simple workflows that have few services and don't need a coordination logic."
- definition | Fowler. What do you mean by "Event-Driven"? 2017. "Event Notification" | https://martinfowler.com/articles/201701-event-driven.html | "The danger is that it's very easy to make nicely decoupled systems with event notification, without realizing that you're losing sight of that larger-scale flow"
- case | Netflix. Conductor documentation, "Why not peer to peer choreography?" n.d. | https://raw.githubusercontent.com/Netflix/conductor/main/docs/docs/gettingstarted/intro.md | "With peer to peer task choreography, we found it was harder to scale with growing business needs and complexities."

## 13. CQRS: readers may see stale data, and a decision taken on read-model data must detect and handle that staleness.

- definition | Microsoft. CQRS pattern (Azure Architecture Center). 2025. "Problems and considerations" | https://learn.microsoft.com/en-us/azure/architecture/patterns/cqrs | "This delay results in stale data. Ensuring that the read model store stays up-to-date with changes in the write model store can be challenging."
- definition | Microsoft. CQRS pattern. 2025. "Problems and considerations" | https://learn.microsoft.com/en-us/azure/architecture/patterns/cqrs | "Also, detecting and handling scenarios where a user acts on stale data requires careful consideration."

## 14. Strangler fig: needs one place in front, a proxy or an interface all callers use, that routes each request or call to the old or the new system.

- definition | Microsoft. Strangler Fig pattern (Azure Architecture Center). 2026. "Solution" | https://learn.microsoft.com/en-us/azure/architecture/patterns/strangler-fig | "A façade (proxy) intercepts requests that go to the back-end legacy system. The façade routes these requests either to the legacy application or to the new services."
- case | Shopify. Refactoring Legacy Code with the Strangler Fig Pattern. 2020 | https://shopify.engineering/refactoring-legacy-code-strangler-fig-pattern | "Any objects sending messages to Shop to ask about locked settings will now direct their messages to the methods we’ve defined in Capital::SettingsToLock."

## 15. Serverless functions: no state in the process between calls, and no step longer than the provider's time limit. Longer work is split into steps that keep their state in a store, or runs on a long-running copy.

- definition | Mike Roberts. Serverless Architectures. martinfowler.com, 2018. "State" | https://martinfowler.com/articles/serverless.html | "FaaS functions have significant restrictions when it comes to local (machine/instance-bound) state"
- definition | Mike Roberts. Serverless Architectures. martinfowler.com, 2018. "Execution duration" | https://martinfowler.com/articles/serverless.html | "you may need to create several different coordinated FaaS functions, whereas in a traditional environment you may have one long-duration task performing both coordination and execution"
- case | Unkey (Andreas Thomas). Why We're Leaving Serverless. 2025 | https://www.unkey.com/blog/serverless-exit | "In serverless, you have to flush on every single function invocation because the function might disappear after handling the request."
