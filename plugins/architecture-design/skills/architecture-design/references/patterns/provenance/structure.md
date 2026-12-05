# Provenance: structure.md

## Layered single deployable

### Fits when
- definition | Martin Fowler. Presentation Domain Data Layering. 2015. bliki entry | https://martinfowler.com/bliki/PresentationDomainDataLayering.html | "Often frameworks encourage you to have something like view-model-data as the top level namespaces; that's OK for smaller systems"
- definition | Microsoft. Architect Modern Web Applications with ASP.NET Core and Azure. 2023. Common web application architectures | https://learn.microsoft.com/en-us/dotnet/architecture/modern-web-apps-azure/common-web-application-architectures | "This approach is the simplest deployment model and serves many internal and smaller public applications very well."
- definition | Microsoft. Azure Architecture Center: N-tier architecture style. 2025. When to use this architecture | https://learn.microsoft.com/en-us/azure/architecture/guide/architecture-styles/n-tier | "Support architectural requirements that are still evolving."
- case | Shopify. Deconstructing the Monolith: Designing Software that Maximizes Developer Productivity. 2019 | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity | "At this time, our code was organized like a typical Rails application: by software concepts (models, views, controllers)."
- case | Shopify. Deconstructing the Monolith: Designing Software that Maximizes Developer Productivity. 2019 | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity | "allows teams to move very quickly in the beginning to get their product in front of customers earlier"

### Costs
- definition | Martin Fowler. Presentation Domain Data Layering. 2015. bliki entry | https://martinfowler.com/bliki/PresentationDomainDataLayering.html | "But the rich interplay between these layers necessitates frequent swapping between them."
- definition | Microsoft. Architect Modern Web Applications with ASP.NET Core and Azure. 2023. Common web application architectures | https://learn.microsoft.com/en-us/dotnet/architecture/modern-web-apps-azure/common-web-application-architectures | "Business logic is scattered between the Models and Services folders, and there's no clear indication of which classes in which folders should depend on which others."
- case | Shopify. Deconstructing the Monolith: Designing Software that Maximizes Developer Productivity. 2019 | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity | "the code that handled calculating shipping rates lived alongside the code that handled checkouts, and there was very little stopping them from calling each other."

### Goes wrong when
- definition | Martin Fowler. Presentation Domain Data Layering. 2015. bliki entry | https://martinfowler.com/bliki/PresentationDomainDataLayering.html | "As an application grows, each layer can get sufficiently complex on its own that you need to modularize further."
- definition | Martin Fowler. Presentation Domain Data Layering. 2015. bliki entry | https://martinfowler.com/bliki/PresentationDomainDataLayering.html | "once any of these layers gets too big you should split your top level into domain oriented modules which are internally layered"
- case | Shopify. Deconstructing the Monolith: Designing Software that Maximizes Developer Productivity. 2019 | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity | "Making a seemingly innocuous change could trigger a cascade of unrelated test failures."
- case | Shopify. Deconstructing the Monolith: Designing Software that Maximizes Developer Productivity. 2019 | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity | "All of the issues we experienced were a direct result of a lack of boundaries between distinct functionality in our code."
- case | Shopify. Deconstructing the Monolith: Designing Software that Maximizes Developer Productivity. 2019 | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity | "We did this by listing every ruby class (around 6000 in total) in a massive spreadsheet and manually labeling which component it belongs in."

## Modular monolith

### Fits when
- definition | Martin Fowler. Monolith First. 2015. bliki entry | https://martinfowler.com/bliki/MonolithFirst.html | "By building a monolith first, you can figure out what the right boundaries are, before a microservices design brushes a layer of treacle over them."
- definition | Martin Fowler. Microservice Premium. 2015. bliki entry | https://martinfowler.com/bliki/MicroservicePremium.html | "The majority of software systems should be built as a single monolithic application. Do pay attention to good modularity within that monolith"
- definition | Martin Fowler. Microservice Premium. 2015. bliki entry | https://martinfowler.com/bliki/MicroservicePremium.html | "When you use microservices you have to work on automated deployment, monitoring, dealing with failure, eventual consistency, and other factors that a distributed system introduces."
- case | Shopify. Deconstructing the Monolith: Designing Software that Maximizes Developer Productivity. 2019 | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity | "We wanted a solution that increased modularity without increasing the number of deployment units"
- case | Shopify. Deconstructing the Monolith: Designing Software that Maximizes Developer Productivity. 2019 | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity | "It also means only having to maintain one test and deployment pipeline"

### Costs
- definition | Martin Fowler. Microservice Trade-Offs. 2015. Summing Up | https://martinfowler.com/articles/microservice-trade-offs.html | "Independent Deployment: Simple services are easier to deploy, and since they are autonomous, are less likely to cause system failures when they go wrong."
- definition | Martin Fowler. Microservice Premium. 2015. bliki entry | https://martinfowler.com/bliki/MicroservicePremium.html | "in practice it seems too easy for module boundaries to be breached and monoliths to get tangled as well as large."
- case | Uber. Introducing Domain-Oriented Microservice Architecture. 2020 | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/ | "With a large, monolithic application, an organization is forced to deploy or release all of their code at once."
- case | Twilio Segment. Goodbye Microservices: From 100s of problem children to 1 superstar. 2018 | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices | "if a bug is introduced in one destination that causes the service to crash, the service will crash for all destinations."
- case | Shopify. Enforcing Modularity in Rails Apps with Packwerk. 2020 | https://shopify.engineering/enforcing-modularity-rails-apps-packwerk | "Packwerk is a static analysis tool used to enforce boundaries between groups of Ruby files we call packages."

### Goes wrong when
- definition | Martin Fowler. Microservice Trade-Offs. 2015. Strong Module Boundaries | https://martinfowler.com/articles/microservice-trade-offs.html | "The trouble is that, with a monolithic system, it's usually pretty easy to sneak around the barrier."
- definition | Martin Fowler. Microservice Premium. 2015. bliki entry | https://martinfowler.com/bliki/MicroservicePremium.html | "supporting many user interaction models, allowing different business functions to evolve independently, and scaling."
- case | Shopify. Deconstructing the Monolith: Designing Software that Maximizes Developer Productivity. 2019 | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity | "It highlights any violations of domain boundaries (when another component is accessed through anything but its publicly defined API), and data coupling across boundaries."
- case | Uber. Introducing Domain-Oriented Microservice Architecture. 2020 | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/ | "the monolithic architecture tied the fate of teams together and made it difficult to operate independently."

## Ports and adapters

### Fits when
- definition | Alistair Cockburn. Hexagonal Architecture (Ports and Adapters). 2005. Intent | https://alistair.cockburn.us/hexagonal-architecture/ | "Allow an application to equally be driven by users, programs, automated test or batch scripts, and to be developed and tested in isolation from its eventual run-time devices and databases."
- definition | Amazon Web Services. Prescriptive Guidance, Cloud design patterns: Hexagonal architecture pattern. n.d. Intent | https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/hexagonal-architecture.html | "This pattern helps prevent technology lock-in of data stores and UIs. This makes it easier to change the technology stack over time, with limited or no impact to business logic."
- case | Netflix. Ready for changes with Hexagonal Architecture. 2020 | https://web.archive.org/web/20250105181217/https://netflixtechblog.com/ready-for-changes-with-hexagonal-architecture-b315ec967749 | "We needed to support the ability to swap data sources without impacting business logic, so we knew we needed to keep them decoupled."
- case | Netflix. Ready for changes with Hexagonal Architecture. 2020 | https://web.archive.org/web/20250105181217/https://netflixtechblog.com/ready-for-changes-with-hexagonal-architecture-b315ec967749 | "We didn’t let any persistence specifics leak into our business logic."
- case | Netflix. Ready for changes with Hexagonal Architecture. 2020 | https://web.archive.org/web/20250105181217/https://netflixtechblog.com/ready-for-changes-with-hexagonal-architecture-b315ec967749 | "the majority of our tests can verify our business logic without relying on protocols that can easily change."

### Costs
- definition | Amazon Web Services. Prescriptive Guidance, Cloud design patterns: Hexagonal architecture pattern. n.d. Issues and considerations | https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/hexagonal-architecture.html | "Otherwise, the adapter becomes another additional layer to maintain, which introduces maintenance overhead."
- case | BlaBlaCar. Pragmatic Hexagonal Architecture. 2024 | https://web.archive.org/web/20250823052601/https://medium.com/blablacar/pragmatic-hexagonal-architecture-f0dbc70b736d | "applying a pure Hexagonal design to lightweight services often results in excessive boilerplate code, which can detract from the understandability and maintainability of the software."

### Goes wrong when
- definition | Amazon Web Services. Prescriptive Guidance, Cloud design patterns: Hexagonal architecture pattern. n.d. Issues and considerations | https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/hexagonal-architecture.html | "is justified only if the application component requires several input sources and output destinations to write to, or when the inputs and output data store has to change over time."
- case | BlaBlaCar. Pragmatic Hexagonal Architecture. 2024 | https://web.archive.org/web/20250823052601/https://medium.com/blablacar/pragmatic-hexagonal-architecture-f0dbc70b736d | "But designing a 3000 LoC microservice around the idea that we might someday want to change the database technology is probably overkill."

## Pipeline

### Fits when
- definition | David Garlan, Mary Shaw. An Introduction to Software Architecture (CMU-CS-94-166). 1994. Section 3.1 Pipes and Filters | https://www.cs.cmu.edu/afs/cs/project/able/ftp/intro_softarch/intro_softarch.pdf | "the designer is forced to think of each filter as providing a complete transformation of input data to output data."
- definition | Microsoft. Azure Architecture Center: Pipes and Filters pattern. 2026. When to use this pattern | https://learn.microsoft.com/en-us/azure/architecture/patterns/pipes-and-filters | "You can divide the processing into steps with separate responsibilities and defined input and output contracts."
- case | Bell Laboratories. UNIX Time-Sharing System: Foreword (Bell System Technical Journal 57(6)). 1978 | https://archive.org/download/bstj57-6-1899/bstj57-6-1899_text.pdf | "Expect the output of every program to become the input to ... as yet unknown, program."

### Costs
- definition | David Garlan, Mary Shaw. An Introduction to Software Architecture (CMU-CS-94-166). 1994. Section 3.1 Pipes and Filters | https://www.cs.cmu.edu/afs/cs/project/able/ftp/intro_softarch/intro_softarch.pdf | "because of their transformational character, pipe and filter systems are typically not good at handling interactive applications."
- case | Bell Laboratories. UNIX Time-Sharing System: Foreword (Bell System Technical Journal 57(6)). 1978 | https://archive.org/download/bstj57-6-1899/bstj57-6-1899_text.pdf | "Don't insist on interactive input."

## Microservices

### Fits when
- definition | Martin Fowler. Microservice Premium. 2015. bliki entry | https://martinfowler.com/bliki/MicroservicePremium.html | "The complexity that drives us to microservices can come from many sources including dealing with large teams"
- definition | James Lewis, Martin Fowler. Microservices. 2014. Introduction | https://martinfowler.com/articles/microservices.html | "As well as the fact that services are independently deployable and scalable, each service also provides a firm module boundary"
- definition | Martin Fowler. Microservice Trade-Offs. 2015. Summing Up | https://martinfowler.com/articles/microservice-trade-offs.html | "Independent Deployment: Simple services are easier to deploy, and since they are autonomous, are less likely to cause system failures when they go wrong."
- definition | Martin Fowler. Microservice Prerequisites. 2014. bliki entry | https://martinfowler.com/bliki/MicroservicePrerequisites.html | "Consequently if you don't have certain baseline competencies, you shouldn't consider using the microservice style."
- definition | Martin Fowler. Microservice Prerequisites. 2014. bliki entry | https://martinfowler.com/bliki/MicroservicePrerequisites.html | "You'll need to trace business transactions through multiple services and automate your provisioning and deployment by fully embracing ContinuousDelivery."
- case | Uber. Introducing Domain-Oriented Microservice Architecture. 2020 | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/ | "as Uber grew from 10s to 100s of engineers with multiple teams owning pieces of the tech stack, the monolithic architecture tied the fate of teams together"
- case | Uber. Introducing Domain-Oriented Microservice Architecture. 2020 | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/ | "A single service can go down (and be rolled back) without taking down the whole system."
- case | Uber. Introducing Domain-Oriented Microservice Architecture. 2020 | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/ | "The answer is often independent deployments and scaling."

### Costs
- definition | Martin Fowler. Microservice Trade-Offs. 2015. Summing Up | https://martinfowler.com/articles/microservice-trade-offs.html | "Distribution: Distributed systems are harder to program, since remote calls are slow and are always at risk of failure."
- definition | James Lewis, Martin Fowler. Microservices. 2014. Decentralized Data Management | https://martinfowler.com/articles/microservices.html | "Distributed transactions are notoriously difficult to implement and as a consequence microservice architectures emphasize transactionless coordination between services"
- definition | James Lewis, Martin Fowler. Microservices. 2014. Evolutionary Design | https://martinfowler.com/articles/microservices.html | "The downside is that you have to worry about changes to one service breaking its consumers."
- definition | Martin Fowler. Microservice Premium. 2015. bliki entry | https://martinfowler.com/bliki/MicroservicePremium.html | "When you use microservices you have to work on automated deployment, monitoring, dealing with failure, eventual consistency, and other factors that a distributed system introduces."
- case | Twilio Segment. Goodbye Microservices: From 100s of problem children to 1 superstar. 2018 | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices | "With our microservice architecture, our operational overhead increased linearly with each added destination."
- case | Uber. Introducing Domain-Oriented Microservice Architecture. 2020 | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/ | "With a microservice architecture one trades a single monolithic code base for black boxes whose functionality can change at any time and easily cause unexpected behavior."
- case | Uber. Introducing Domain-Oriented Microservice Architecture. 2020 | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/ | "Visibility into what’s actually happening is impossible without the right tools, making debugging difficult."

### Goes wrong when
- definition | Martin Fowler. Monolith First. 2015. bliki entry | https://martinfowler.com/bliki/MonolithFirst.html | "Almost all the cases where I've heard of a system that was built as a microservice system from scratch, it has ended up in serious trouble."
- definition | Martin Fowler. Monolith First. 2015. bliki entry | https://martinfowler.com/bliki/MonolithFirst.html | "When you begin a new application, how sure are you that it will be useful to your users?"
- definition | Martin Fowler. Monolith First. 2015. bliki entry | https://martinfowler.com/bliki/MonolithFirst.html | "they only work well if you come up with good, stable boundaries between the services"
- definition | Martin Fowler. Microservice Trade-Offs. 2015. Independent Deployment, note 2 | https://martinfowler.com/articles/microservice-trade-offs.html | "many teams that attempt a microservice architecture get into trouble because they end up having to coordinate service deployments."
- case | Twilio Segment. Goodbye Microservices: From 100s of problem children to 1 superstar. 2018 | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices | "Instead of enabling us to move faster, the small team found themselves mired in exploding complexity."
- case | Uber. Introducing Domain-Oriented Microservice Architecture. 2020 | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/ | "Networked monoliths can form, where services that appear to be independent all have to be deployed together to safely perform any change."

## Event-driven

### Fits when
- definition | Microsoft. Azure Architecture Center: Event-driven architecture style. 2026. Introduction | https://learn.microsoft.com/en-us/azure/architecture/guide/architecture-styles/event-driven | "Producers are decoupled from consumers, which means that a producer doesn't know which consumers are listening."
- definition | Microsoft. Azure Architecture Center: Event-driven architecture style. 2026. Introduction | https://learn.microsoft.com/en-us/azure/architecture/guide/architecture-styles/event-driven | "Consumers are also decoupled from each other, and in a publish-subscribe model, every consumer sees all of the events."
- definition | Microsoft. Azure Architecture Center: Event-driven architecture style. 2026. Event streaming | https://learn.microsoft.com/en-us/azure/architecture/guide/architecture-styles/event-driven | "The client is responsible for advancing their position in the stream, which means that a client can join at any time and can replay events."
- case | LinkedIn. The Log: What every software engineer should know about real-time data's unifying abstraction. 2013 | https://web.archive.org/web/20201230153448/https://engineering.linkedin.com/distributed-systems/log-what-every-software-engineer-should-know-about-real-time-datas-unifying | "This means a subscribing system can crash or go down for maintenance and catch up when it comes back: the subscriber consumes at a pace it controls."
- case | LinkedIn. The Log: What every software engineer should know about real-time data's unifying abstraction. 2013 | https://web.archive.org/web/20201230153448/https://engineering.linkedin.com/distributed-systems/log-what-every-software-engineer-should-know-about-real-time-datas-unifying | "Neither the originating data source nor the log has knowledge of the various data destination systems, so consumer systems can be added and removed with no change in the pipeline."

### Costs
- definition | Martin Fowler. What do you mean by “Event-Driven”?. 2017. Event Notification | https://martinfowler.com/articles/201701-event-driven.html | "The problem is that it can be hard to see such a flow as it's not explicit in any program text."
- definition | Microsoft. Azure Architecture Center: Event-driven architecture style. 2026. Challenges | https://learn.microsoft.com/en-us/azure/architecture/guide/architecture-styles/event-driven | "Running multiple instances can create a challenge if the events must be processed in order within a consumer type or if idempotent message processing logic isn't implemented."
- definition | Microsoft. Azure Architecture Center: Event-driven architecture style. 2026. Challenges | https://learn.microsoft.com/en-us/azure/architecture/guide/architecture-styles/event-driven | "To maintain visibility, include a correlation ID in every event so that all downstream consumers and logging systems can connect related operations into a single trace."
- definition | Martin Fowler. What do you mean by “Event-Driven”?. 2017. Event-Sourcing | https://martinfowler.com/articles/201701-event-driven.html | "Replaying events becomes problematic when results depend on interactions with outside systems."
- case | Netflix. Netflix Conductor: A microservices orchestrator. 2016 | https://web.archive.org/web/20180111160133/https://medium.com/netflix-techblog/netflix-conductor-a-microservices-orchestrator-2e8d4771bf40 | "Process flows are “embedded” within the code of multiple applications"
- case | Netflix. Netflix Conductor: A microservices orchestrator. 2016 | https://web.archive.org/web/20180111160133/https://medium.com/netflix-techblog/netflix-conductor-a-microservices-orchestrator-2e8d4771bf40 | "Almost no way to systematically answer “What is remaining for a movie’s setup to be complete”?"

### Goes wrong when
- definition | Martin Fowler. What do you mean by “Event-Driven”?. 2017. Event Notification | https://martinfowler.com/articles/201701-event-driven.html | "A simple example of this trap is when an event is used as a passive-aggressive command."
- definition | Martin Fowler. What do you mean by “Event-Driven”?. 2017. Event Notification | https://martinfowler.com/articles/201701-event-driven.html | "ought to use a command message to show that intention, but styles the message as an event instead."
- definition | Microsoft. Azure Architecture Center: Event-driven architecture style. 2026. When not to use this architecture | https://learn.microsoft.com/en-us/azure/architecture/guide/architecture-styles/event-driven | "The workload has simple request-response workflows where synchronous calls meet your latency and throughput requirements."
- definition | Microsoft. Azure Architecture Center: Event-driven architecture style. 2026. When not to use this architecture | https://learn.microsoft.com/en-us/azure/architecture/guide/architecture-styles/event-driven | "Business transactions require strong consistency across services."
- case | Netflix. Netflix Conductor: A microservices orchestrator. 2016 | https://web.archive.org/web/20180111160133/https://medium.com/netflix-techblog/netflix-conductor-a-microservices-orchestrator-2e8d4771bf40 | "Pub/sub model worked for simplest of the flows, but quickly highlighted some of the issues associated with the approach"
- case | Netflix. Netflix Conductor: A microservices orchestrator. 2016 | https://web.archive.org/web/20180111160133/https://medium.com/netflix-techblog/netflix-conductor-a-microservices-orchestrator-2e8d4771bf40 | "Often, there is tight coupling and assumptions around input/output, SLAs etc, making it harder to adapt to changing needs"
