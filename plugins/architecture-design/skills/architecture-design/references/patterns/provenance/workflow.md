# Provenance: workflow.md

## Do the work in the request

### Fits when
- definition | Microsoft. Asynchronous Request-Reply pattern (Azure Architecture Center). 2026. Context and problem | https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply | "Most APIs respond quickly enough for the response to return over the same connection."
- case | Microsoft. Track asynchronous Azure operations (Azure Resource Manager). 2026 | https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/async-operations | "Some Azure REST operations run asynchronously because the operation can't be completed quickly."

### Goes wrong when
- definition | Microsoft. Asynchronous Request-Reply pattern (Azure Architecture Center). 2026. Context and problem | https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply | "In these cases, you can't wait for the work to finish before you send a response. This situation can create a problem for synchronous request-reply patterns."
- definition | Microsoft. Asynchronous Request-Reply pattern (Azure Architecture Center). 2026. Problems and considerations | https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply | "This approach protects against network failures that cause the client to retry a POST that the server already accepted."
- case | Amazon Web Services (Malcolm Featonby). Making retries safe with idempotent APIs (Amazon Builders' Library). n.d. | https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/ | "However, for some reason, perhaps due to a network timeout, the provisioning process receives no response."
- case | Amazon Web Services (Malcolm Featonby). Making retries safe with idempotent APIs (Amazon Builders' Library). n.d. | https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/ | "Simply retrying the request could result in multiple workloads, which could have dire consequences."
- case | Stripe (Brandur Leach). Designing robust and predictable APIs with idempotency. 2017 | https://stripe.com/blog/idempotency | "The call could succeed, but the connection break before the server can tell its client about it."

## Job with a status

### Fits when
- definition | Microsoft. Asynchronous Request-Reply pattern (Azure Architecture Center). 2026. Context and problem | https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply | "In other scenarios, the back end does long-running background work for minutes or for extended periods."
- definition | Microsoft. Background jobs (Azure Architecture Center). 2026 | https://learn.microsoft.com/en-us/azure/architecture/best-practices/background-jobs | "Background tasks must gracefully handle restarts without corrupting data or introducing inconsistency into the application."
- definition | Microsoft. Asynchronous Request-Reply pattern (Azure Architecture Center). 2026. Solution | https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply | "Polling works well for client-side code when callback endpoints are unavailable or when long-running connections add too much complexity."
- definition | Slack. Events API (Slack developer docs). n.d. Retries | https://docs.slack.dev/apis/events-api/ | "http_timeout: Your server took longer than 3 seconds to respond to the previous event delivery attempt."
- case | Microsoft. Track asynchronous Azure operations (Azure Resource Manager). 2026 | https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/async-operations | "Some Azure REST operations run asynchronously because the operation can't be completed quickly."
- case | Airbnb (Ricardo Gamba, Andriy Sergiyenko). Skipper, Airbnb's embedded workflow engine, is now open source. 2026 | https://airbnb.tech/open-source/skipper-airbnbs-embedded-workflow-engine-is-now-open-source/ | "When a server restarts, it must know what has already happened, what (if anything) should be retried, and what is still awaiting processing."

### Costs
- definition | Microsoft. Asynchronous Request-Reply pattern (Azure Architecture Center). 2026. Problems and considerations | https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply | "The status resource and any stored results consume storage and compute."
- definition | Microsoft. Asynchronous Request-Reply pattern (Azure Architecture Center). 2026. Solution | https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply | "The status response body should include enough information for the client to understand the current state of the operation."
- definition | Microsoft. Background jobs (Azure Architecture Center). 2026. Design for idempotency | https://learn.microsoft.com/en-us/azure/architecture/best-practices/background-jobs | "Background jobs are especially prone to running more than once for the same logical work item."
- case | Airbnb (Ricardo Gamba, Andriy Sergiyenko). Skipper, Airbnb's embedded workflow engine, is now open source. 2026 | https://airbnb.tech/open-source/skipper-airbnbs-embedded-workflow-engine-is-now-open-source/ | "Even then, a downstream effect and its checkpoint are not one atomic operation, so side effects remain at least once."
- case | GitLab. Sidekiq idempotent jobs (GitLab development guidelines). n.d. | https://docs.gitlab.com/development/sidekiq/idempotent_jobs/ | "which is why Sidekiq encourages jobs to be idempotent and transactional."

### Goes wrong when
- definition | Microsoft. Background jobs (Azure Architecture Center). 2026. Design for idempotency | https://learn.microsoft.com/en-us/azure/architecture/best-practices/background-jobs | "Queues deliver messages at least once, schedulers can overlap if a job runs longer than the timer interval, and infrastructure restarts can replay partially completed work."
- definition | Microsoft. Background jobs (Azure Architecture Center). 2026 | https://learn.microsoft.com/en-us/azure/architecture/best-practices/background-jobs | "This concurrent access can result in resource contention, which can affect service availability and data integrity."
- case | Airbnb (Ricardo Gamba, Andriy Sergiyenko). Skipper, Airbnb's embedded workflow engine, is now open source. 2026. Recovery through checkpoints and replay | https://airbnb.tech/open-source/skipper-airbnbs-embedded-workflow-engine-is-now-open-source/ | "This reduces database writes, but a crash before that batch is persisted can require several previously completed actions to execute again."
- case | Amazon Web Services (Malcolm Featonby). Making retries safe with idempotent APIs (Amazon Builders' Library). n.d. | https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/ | "it would be undesirable for the EC2 instance launch workflow to retry a failed call to create an EBS volume and end up with two EBS volumes."

## Central coordinator

### Fits when
- definition | Microsoft. Saga distributed transactions pattern (Azure Architecture Center). 2025. Orchestration | https://learn.microsoft.com/en-us/azure/architecture/patterns/saga | "Better suited for complex workflows or when you add new services."
- definition | Microsoft. Saga distributed transactions pattern (Azure Architecture Center). 2025. Orchestration | https://learn.microsoft.com/en-us/azure/architecture/patterns/saga | "The orchestrator performs saga requests, stores and interprets the states of each task, and handles failure recovery by using compensating transactions."
- definition | Microsoft. Choreography pattern (Azure Architecture Center). 2026. Context and problem | https://learn.microsoft.com/en-us/azure/architecture/patterns/choreography | "One benefit of this approach is that the orchestrator can consolidate the status of a transaction based on the results of individual operations that the downstream services conduct."
- case | Airbnb (Ricardo Gamba, Andriy Sergiyenko). Skipper, Airbnb's embedded workflow engine, is now open source. 2026. Why we developed Skipper | https://airbnb.tech/open-source/skipper-airbnbs-embedded-workflow-engine-is-now-open-source/ | "A process that spans multiple services, waits for human input, or involves a mix of synchronous and asynchronous steps, needs persistent storage for recording its progress."
- case | Airbnb (Ricardo Gamba, Andriy Sergiyenko). Skipper, Airbnb's embedded workflow engine, is now open source. 2026. A workflow is a class | https://airbnb.tech/open-source/skipper-airbnbs-embedded-workflow-engine-is-now-open-source/ | "If approval never arrives, the timer allows the workflow to complete and deliver a negative result."
- case | Netflix. Conductor documentation home page (Netflix/conductor repository, docs/docs/index.md). n.d. Observability | https://raw.githubusercontent.com/Netflix/conductor/main/docs/docs/index.md | "Fine grain operational control over workflows with the ability to pause, resume, restart, retry and terminate"

## Reacting parts

### Costs
- definition | Martin Fowler. What do you mean by "Event-Driven"? 2017. Event Notification | https://martinfowler.com/articles/201701-event-driven.html | "The problem is that it can be hard to see such a flow as it's not explicit in any program text."
- definition | Martin Fowler. What do you mean by "Event-Driven"? 2017. Event Notification | https://martinfowler.com/articles/201701-event-driven.html | "Often the only way to figure out this flow is from monitoring a live system. This can make it hard to debug and modify such a flow."
- definition | Microsoft. Choreography pattern (Azure Architecture Center). 2026. Issues and considerations | https://learn.microsoft.com/en-us/azure/architecture/patterns/choreography | "Without a central orchestrator holding the full transaction state, no single component has a complete view of an in-flight business operation."
- case | Netflix. Conductor documentation home page (Netflix/conductor repository, docs/docs/index.md). n.d. Why Conductor? Service Choreography | https://raw.githubusercontent.com/Netflix/conductor/main/docs/docs/index.md | "Process flows are implicitly defined across multiple service implementations, often with"
- case | Netflix. Conductor documentation home page (Netflix/conductor repository, docs/docs/index.md). n.d. Why Conductor? Service Choreography | https://raw.githubusercontent.com/Netflix/conductor/main/docs/docs/index.md | "pub/sub models limit observability around process progress and capacity."

### Goes wrong when
- definition | Microsoft. Saga distributed transactions pattern (Azure Architecture Center). 2025. Choreography | https://learn.microsoft.com/en-us/azure/architecture/patterns/saga | "Workflow can be confusing when you add new steps. It's difficult to track which commands each saga participant responds to."
- definition | Microsoft. Choreography pattern (Azure Architecture Center). 2026. Issues and considerations | https://learn.microsoft.com/en-us/azure/architecture/patterns/choreography | "This pattern presents challenges if the number of services grows rapidly."
- case | Netflix. Conductor documentation home page (Netflix/conductor repository, docs/docs/index.md). n.d. Why Conductor? Service Choreography | https://raw.githubusercontent.com/Netflix/conductor/main/docs/docs/index.md | "pub/sub models limit observability around process progress and capacity."

## Steps with compensation

### Fits when
- definition | Chris Richardson. Pattern: Saga (microservices.io). n.d. Context | https://microservices.io/patterns/data/saga.html | "Since Orders and Customers are in different databases owned by different services the application cannot simply use a local ACID transaction."
- definition | Microsoft. Compensating Transaction pattern (Azure Architecture Center). 2026. When to use this pattern | https://learn.microsoft.com/en-us/azure/architecture/patterns/compensating-transaction | "A business operation spans multiple steps, services, or data stores and must be undone if a later step fails."
- case | Airbnb (Ricardo Gamba, Andriy Sergiyenko). Skipper, Airbnb's embedded workflow engine, is now open source. 2026. Recovery through checkpoints and replay | https://airbnb.tech/open-source/skipper-airbnbs-embedded-workflow-engine-is-now-open-source/ | "Skipper also supports Saga-style compensation when a process needs explicit recovery actions for previously completed steps."

## Approval on a version

### Goes wrong when
- definition | GitHub. About protected branches (GitHub Docs). n.d. Require pull request reviews before merging | https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches | "the approving review is dismissed as stale, and the pull request cannot be merged until someone approves the work again."
- definition | GitHub. About protected branches (GitHub Docs). n.d. Require pull request reviews before merging | https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches | "where unapproved content is added to approved pull requests"
- case | Safe Ecosystem Foundation. Statement by the Safe Ecosystem Foundation (incl. Safe{Wallet} Team Statement on Targeted Attack on Bybit). 2025 | https://safe.global/blog/safe-ecosystem-foundation-statement | "this attack targeted to the Bybit Safe was achieved through a compromised Safe{Wallet} developer machine resulting in the proposal of a disguised malicious transaction."
- case | Safe Ecosystem Foundation. Statement by the Safe Ecosystem Foundation (incl. Safe{Wallet} Team Statement on Targeted Attack on Bybit). 2025 | https://safe.global/blog/safe-ecosystem-foundation-statement | "Safe commits to lead an industry-wide initiative to increase verifiability of transactions, which is an ecosystem-wide challenge."

## Model proposes, code checks, person confirms

### Fits when
- definition | Anthropic (Erik Schluntz, Barry Zhang). Building effective agents. 2024. Appendix 1: Agents in practice | https://www.anthropic.com/engineering/building-effective-agents | "agents add the most value for tasks that require both conversation and action, have clear success criteria, enable feedback loops, and integrate meaningful human oversight."
- case | Anthropic. Building effective agents. 2024. Appendix 1: Coding agents (Anthropic's own implementation) | https://www.anthropic.com/engineering/building-effective-agents | "However, whereas automated testing helps verify functionality, human review remains crucial for ensuring solutions align with broader system requirements."

### Costs
- definition | Anthropic (Erik Schluntz, Barry Zhang). Building effective agents. 2024. Workflow: Prompt chaining | https://www.anthropic.com/engineering/building-effective-agents | "You can add programmatic checks"
- definition | Anthropic (Erik Schluntz, Barry Zhang). Building effective agents. 2024. Summary | https://www.anthropic.com/engineering/building-effective-agents | "Start with simple prompts, optimize them with comprehensive evaluation, and add multi-step agentic systems only when simpler solutions fall short."
- case | Anthropic. A postmortem of three recent issues. 2025. Why detection was difficult | https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues | "The evaluations we ran simply didn't capture the degradation users were reporting, in part because Claude often recovers well from isolated mistakes."
- case | Anthropic. A postmortem of three recent issues. 2025. What we're changing | https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues | "We’ll keep improving these evaluations to keep a closer eye on model quality."

### Goes wrong when
- definition | Horace He (Thinking Machines Lab). Defeating Nondeterminism in LLM Inference. 2025. Introduction | https://thinkingmachines.ai/blog/defeating-nondeterminism-in-llm-inference/ | "For example, you might observe that asking ChatGPT the same question multiple times provides different results."
- case | Anthropic. A postmortem of three recent issues. 2025. A closer look at the XLA compiler bug | https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues | "The same prompt might work perfectly on one request and fail on the next."
- case | Anthropic. A postmortem of three recent issues. 2025. A closer look at the XLA compiler bug | https://www.anthropic.com/engineering/a-postmortem-of-three-recent-issues | "In December 2024, we discovered our TPU implementation would occasionally drop the most probable token when temperature was zero."
