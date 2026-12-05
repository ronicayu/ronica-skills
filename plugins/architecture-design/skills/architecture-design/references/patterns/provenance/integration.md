# Provenance: integration.md

## In-process call

### Fits when
- definition | Martin Fowler. Monolith First. 2015 | https://martinfowler.com/bliki/MonolithFirst.html | "Almost all the successful microservice stories have started with a monolith that got too big and was broken up"
- case | Shopify. Deconstructing the Monolith: Designing Software that Maximizes Developer Productivity. 2019 | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity | "We chose to evolve Shopify into a modular monolith, meaning that we would keep all of the code in one codebase"

### Costs
- definition | James Lewis, Martin Fowler. Microservices. 2014. Section "Characteristics of a Microservice Architecture" | https://martinfowler.com/articles/microservices.html | "Change cycles are tied together - a change made to a small part of the application, requires the entire monolith to be rebuilt and deployed."
- case | Twilio Segment. Goodbye Microservices. 2018. Section "Trade Offs" | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices | "With everything running in a monolith, if a bug is introduced in one destination that causes the service to crash, the service will crash for all destinations."

### Goes wrong when
- definition | James Lewis, Martin Fowler. Microservices. 2014. Section "Componentization via Services" | https://martinfowler.com/articles/microservices.html | "Often it's only documentation and discipline that prevents clients breaking a component's encapsulation, leading to overly-tight coupling between components."
- case | Shopify. Deconstructing the Monolith: Designing Software that Maximizes Developer Productivity. 2019 | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity | "there was very little stopping them from calling each other. Over time, this resulted in extremely high coupling between the code handling differing business processes."

## Request and response

### Fits when
- definition | Chris Richardson. Pattern: Remote Procedure Invocation (RPI). microservices.io | https://microservices.io/patterns/communication-style/rpi.html | "The client uses a request/reply-based protocol to make requests to a service."
- definition | Chris Richardson. Pattern: Remote Procedure Invocation (RPI). microservices.io. Section "Forces" | https://microservices.io/patterns/communication-style/rpi.html | "both the client and service must be available for the duration of the request"
- definition | Microsoft. Asynchronous Request-Reply pattern. Azure Architecture Center. Section "Context and problem" | https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply | "Most APIs respond quickly enough for the response to return over the same connection."
- case | Amazon. Timeouts, retries, and backoff with jitter. Amazon Builders' Library. 2019 | https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/ | "So at Amazon, when we make one service call another service, we choose an acceptable rate of false timeouts (such as 0.1%)."

### Costs
- definition | Chris Richardson. Pattern: Remote Procedure Invocation (RPI). microservices.io. Section "Resulting context" | https://microservices.io/patterns/communication-style/rpi.html | "Reduced availability since the client and the service must be available for the duration of the interaction"
- definition | Gregor Hohpe, Bobby Woolf. Enterprise Integration Patterns. 2003. Remote Procedure Invocation | https://www.enterpriseintegrationpatterns.com/patterns/messaging/EncapsulatedSynchronousIntegration.html | "The remote calls each system supports tends to tie the different systems into a growing knot."
- case | Amazon. Timeouts, retries, and backoff with jitter. Amazon Builders' Library. 2019 | https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/ | "If each layer retries independently, the load on the database will increase 243x, making it unlikely to ever recover."

### Goes wrong when
- definition | Microsoft. Asynchronous Request-Reply pattern. Azure Architecture Center. Section "Context and problem" | https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply | "In these cases, you can't wait for the work to finish before you send a response. This situation can create a problem for synchronous request-reply patterns."
- case | Amazon. Timeouts, retries, and backoff with jitter. Amazon Builders' Library. 2019 | https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/ | "Setting a timeout too high reduces its usefulness, because resources are still consumed while the client waits for the timeout."

## Work queue

### Fits when
- definition | Microsoft. Competing Consumers pattern. Azure Architecture Center. Section "When to use this pattern" | https://learn.microsoft.com/en-us/azure/architecture/patterns/competing-consumers | "The application workload is divided into tasks that can run asynchronously."
- definition | Microsoft. Competing Consumers pattern. Azure Architecture Center. Section "When to use this pattern" | https://learn.microsoft.com/en-us/azure/architecture/patterns/competing-consumers | "The work volume is highly variable and requires a scalable solution."
- case | Slack. Scaling Slack's Job Queue. 2020 | https://slack.engineering/scaling-slacks-job-queue/ | "If the job has failed, the worker moves it to a special queue to be retried a configured number of times until it eventually succeeds"

### Costs
- definition | Microsoft. Competing Consumers pattern. Azure Architecture Center. Section "Issues and considerations" | https://learn.microsoft.com/en-us/azure/architecture/patterns/competing-consumers | "If the service instance generates results that must go back to the application logic, store this information in a location that both components can access."
- definition | Microsoft. Competing Consumers pattern. Azure Architecture Center. Section "Solution" | https://learn.microsoft.com/en-us/azure/architecture/patterns/competing-consumers | "The message queue ensures that each message is delivered at least once."
- definition | Gregor Hohpe, Bobby Woolf. Enterprise Integration Patterns. 2003. Dead Letter Channel | https://www.enterpriseintegrationpatterns.com/patterns/messaging/DeadLetterChannel.html | "When a messaging system determines that it cannot or should not deliver a message"
- case | Amazon. Avoiding insurmountable queue backlogs. Amazon Builders' Library | https://aws.amazon.com/builders-library/avoiding-insurmountable-queue-backlogs/ | "We alarm if there are any messages in this queue, because it means we have a bug that we need to fix."
- case | Slack. Scaling Slack's Job Queue. 2020 | https://slack.engineering/scaling-slacks-job-queue/ | "moves onto a list of permanently failed jobs which is manually inspected and repaired"

## Publish and subscribe

### Fits when
- definition | Gregor Hohpe, Bobby Woolf. Enterprise Integration Patterns. 2003. Publish-Subscribe Channel | https://www.enterpriseintegrationpatterns.com/patterns/messaging/PublishSubscribeChannel.html | "which delivers a copy of a particular event to each receiver."
- definition | Microsoft. Publisher-Subscriber pattern. Azure Architecture Center. Section "Context and problem" | https://learn.microsoft.com/en-us/azure/architecture/patterns/publisher-subscriber | "Many scenarios require a sender to announce events to many interested consumers without knowing who those consumers are."
- case | Slack. Real-time Messaging. 2023 | https://slack.engineering/real-time-messaging/ | "When CS receives the message for that channel, it sends out the message to every GS across the world that is subscribed to that channel."

## Pull by polling

### Fits when
- definition | Microsoft. Asynchronous Request-Reply pattern. Azure Architecture Center. Section "Solution" | https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply | "Polling works well for client-side code when callback endpoints are unavailable or when long-running connections add too much complexity."
- case | SeatGeek. The Transactional Outbox Pattern: Transforming Real-Time Data Distribution at SeatGeek. 2025. Section "Polling Consumers" | https://chairnerd.seatgeek.com/transactional-outbox-pattern/ | "Introduces inherent latency, especially when updates are frequent."

### Costs
- definition | Microsoft. Asynchronous Request-Reply pattern. Azure Architecture Center. Section "Issues and considerations" | https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply | "This header helps polling clients avoid sending too many requests to the back end."
- case | SeatGeek. The Transactional Outbox Pattern: Transforming Real-Time Data Distribution at SeatGeek. 2025. Section "Polling Consumers" | https://chairnerd.seatgeek.com/transactional-outbox-pattern/ | "Places unpredictable load on source systems."
- case | Slack. Scaling Slack's Job Queue. 2020 | https://slack.engineering/scaling-slacks-job-queue/ | "adding a worker resulted in extra polling and load on Redis."

### Goes wrong when
- definition | Microsoft. Asynchronous Request-Reply pattern. Azure Architecture Center. Section "Issues and considerations" | https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply | "This header helps polling clients avoid sending too many requests to the back end."
- case | Slack. Scaling Slack's Job Queue. 2020 | https://slack.engineering/scaling-slacks-job-queue/ | "This property caused a complex feedback situation where attempting to increase our execution capacity could overwhelm an already overloaded Redis instance, slowing or halting progress."

## Webhook

### Fits when
- definition | Microsoft. Asynchronous Request-Reply pattern. Azure Architecture Center. Section "When to use this pattern" | https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply | "The network design supports open ports to receive asynchronous callbacks or webhooks."
- definition | Stripe. Receive Stripe events in your webhook endpoint. Stripe Docs. Section "Automatic retries" | https://docs.stripe.com/webhooks | "Stripe attempts to deliver events to your destination for up to three days with an exponential backoff in live mode."
- case | Shortcut. More reliable webhooks with queues | https://shortcut.com/blog/more-reliable-webhooks-with-queues | "Most webhook senders are fire-and-forget; if the request does not succeed, it is never retried."

### Costs
- definition | GitHub. Best practices for using webhooks. GitHub Docs. Section "Use a webhook secret" | https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks | "to validate that webhook deliveries were sent by GitHub and have not been tampered with, use a webhook secret."
- definition | Stripe. Receive Stripe events in your webhook endpoint. Stripe Docs. Section "Handle duplicate events" | https://docs.stripe.com/webhooks | "Webhook endpoints might occasionally receive the same event more than once."
- definition | Stripe. Receive Stripe events in your webhook endpoint. Stripe Docs. Section "Event ordering" | https://docs.stripe.com/webhooks | "Stripe doesn’t guarantee the delivery of events in the order that they’re generated."
- case | Shortcut. More reliable webhooks with queues | https://shortcut.com/blog/more-reliable-webhooks-with-queues | "We need to be able to receive a webhook at all times, with minimal interruptions."

### Goes wrong when
- definition | GitHub. Best practices for using webhooks. GitHub Docs. Section "Respond within 10 seconds" | https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks | "If your server takes longer than that to respond, then GitHub terminates the connection and considers the delivery a failure."
- definition | Stripe. Receive Stripe events in your webhook endpoint. Stripe Docs | https://docs.stripe.com/webhooks | "For example, you must return a 200 response before updating a customer’s invoice as paid in your accounting system."
- case | Shortcut. More reliable webhooks with queues | https://shortcut.com/blog/more-reliable-webhooks-with-queues | "We can acknowledge the webhook request and then process it later."

## Events over a connection you open

### Fits when
- definition | Slack. Using Socket Mode. Slack Developer Docs | https://docs.slack.dev/apis/events-api/using-socket-mode | "Socket Mode helps developers working behind a corporate firewall, or who have other security concerns that don't allow exposing a static HTTP endpoint."
- case | Slack. Real-time Messaging. 2023 | https://slack.engineering/real-time-messaging/ | "Every Slack client has a persistent websocket connection to Slack’s servers to receive real-time events to maintain its state."

### Costs
- definition | Slack. Using Socket Mode. Slack Developer Docs | https://docs.slack.dev/apis/events-api/using-socket-mode | "Expect disconnects to your WebSocket connection."
- definition | Discord. Gateway. Discord Developer Docs. Section "Resuming" | https://discord.com/developers/docs/events/gateway | "Discord has a process for reconnecting and resuming, which allows your app to replay any lost events starting from the last sequence number it received."
- case | Figma. How Figma's multiplayer technology works. 2019 | https://www.figma.com/blog/how-figmas-multiplayer-technology-works/ | "the client downloads a fresh copy of the document, reapplies any offline edits on top of this latest state, and then continues syncing updates over a new WebSocket connection"

### Goes wrong when
- definition | Discord. Gateway. Discord Developer Docs. Section "Resuming" | https://discord.com/developers/docs/events/gateway | "After Resuming, your app will receive the missed events in the same way it would have had the connection had stayed active."
- definition | Discord. Gateway. Discord Developer Docs. Section "Connection lifecycle" | https://discord.com/developers/docs/events/gateway | "whether you can reconnect and Resume the session, or whether you have to start over and re-Identify"
- case | Figma. How Figma's multiplayer technology works. 2019 | https://www.figma.com/blog/how-figmas-multiplayer-technology-works/ | "When you come back online, the client downloads a fresh copy of the document"

## Anti-corruption layer

### Fits when
- definition | Microsoft. Anti-corruption Layer pattern. Azure Architecture Center. Section "When to use this pattern" | https://learn.microsoft.com/en-us/azure/architecture/patterns/anti-corruption-layer | "Two or more subsystems have different semantics, but they need to communicate."
- definition | Microsoft. Anti-corruption Layer pattern. Azure Architecture Center. Section "Context and problem" | https://learn.microsoft.com/en-us/azure/architecture/patterns/anti-corruption-layer | "Similar problems can arise with any external system that your development team doesn't control."
- case | Allegro. Working with legacy architecture. 2015. Section "Anti-Corruption Layer" | https://blog.allegro.tech/2015/01/working-with-legacy-architecture.html | "According to ACL, complete translation of the old model must be performed outside of the new service."

## Transactional outbox

### Fits when
- definition | Chris Richardson. Pattern: Transactional outbox. microservices.io. Section "Forces" | https://microservices.io/patterns/data/transactional-outbox.html | "If the database transaction commits then the messages must be sent. Conversely, if the database rolls back, the messages must not be sent"
- case | SeatGeek. The Transactional Outbox Pattern: Transforming Real-Time Data Distribution at SeatGeek. 2025 | https://chairnerd.seatgeek.com/transactional-outbox-pattern/ | "we settled on the transactional outbox pattern for its simplicity and effectiveness in addressing the dual-write problem while ensuring data integrity."

### Costs
- definition | Chris Richardson. Pattern: Transactional outbox. microservices.io. Section "Solution" | https://microservices.io/patterns/data/transactional-outbox.html | "A separate process then sends the messages to the message broker."
- definition | Chris Richardson. Pattern: Transactional outbox. microservices.io. Section "Resulting context" | https://microservices.io/patterns/data/transactional-outbox.html | "The Message relay might publish a message more than once."
- case | SeatGeek. The Transactional Outbox Pattern: Transforming Real-Time Data Distribution at SeatGeek. 2025 | https://chairnerd.seatgeek.com/transactional-outbox-pattern/ | "Conservative cleanup could lead to an ever-growing outbox table, which increases the likelihood of performance degradation."

## Strangler fig

### Fits when
- definition | Martin Fowler. Strangler Fig Application. 2004, revised 2024 | https://martinfowler.com/bliki/StranglerFigApplication.html | "The alternative that my colleagues and I prefer, is to do a gradual process of modernization."
- definition | Microsoft. Strangler Fig pattern. Azure Architecture Center. Section "Solution" | https://learn.microsoft.com/en-us/azure/architecture/patterns/strangler-fig | "It allows the existing application to continue functioning during the modernization effort."
- definition | Microsoft. Strangler Fig pattern. Azure Architecture Center. Section "When to use this pattern" | https://learn.microsoft.com/en-us/azure/architecture/patterns/strangler-fig | "You gradually migrate a back-end application to a new architecture, especially when replacing large systems, key components, or complex features introduces risk."
- case | Shopify. Refactoring Legacy Code with the Strangler Fig Pattern. 2020 | https://shopify.engineering/refactoring-legacy-code-strangler-fig-pattern | "The great thing about this approach is that changes can be incremental, monitored at all times, and the chances of something breaking unexpectedly are fairly low."

### Costs
- definition | Martin Fowler. Strangler Fig Application. 2004, revised 2024 | https://martinfowler.com/bliki/StranglerFigApplication.html | "people often balk at the necessity of building transitional architecture to allow the new and legacy system to coexist, code that will go away once the modernization is complete."
- definition | Microsoft. Strangler Fig pattern. Azure Architecture Center. Section "Issues and considerations" | https://learn.microsoft.com/en-us/azure/architecture/patterns/strangler-fig | "Make sure that both systems can access these resources at the same time."
- definition | Microsoft. Strangler Fig pattern. Azure Architecture Center. Section "Issues and considerations" | https://learn.microsoft.com/en-us/azure/architecture/patterns/strangler-fig | "Make sure that the façade keeps up with the migration."
- case | Shopify. Refactoring Legacy Code with the Strangler Fig Pattern. 2020. Step 4 | https://shopify.engineering/refactoring-legacy-code-strangler-fig-pattern | "At this point, we are successfully writing to both sources."
- case | Ian Cartwright, Rob Horn, James Lewis (Thoughtworks). Patterns of Legacy Displacement. 2021. Worked example | https://martinfowler.com/articles/patterns-legacy-displacement/ | "The approach allowed risk to be managed, but came at a cost."
