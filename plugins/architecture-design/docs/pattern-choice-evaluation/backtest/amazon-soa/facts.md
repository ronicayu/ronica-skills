# Amazon.com: two-tier monolith with shared databases replaced by services that own their data, decided around 2001 (reported 2006)

## Sources
- A Conversation with Werner Vogels (interview by Jim Gray), ACM Queue vol. 4 no. 4, June 30, 2006 | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065 | 2006
- Note: the live page https://queue.acm.org/detail.cfm?id=1142065 refused the download (HTTP 403); the quotes were taken from the Internet Archive copy above, captured 2017-01-26. The source text is hard-wrapped; quotes below join wrapped lines with one space.

## Context at the time of the choice
- Starting structure | "Amazon.com started 10 years ago as a monolithic application, running on a Web server, talking to a database on the back end." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065
- What it held | "evolved to hold all the business logic, all the display logic, and all the functionality that Amazon eventually became famous for" | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065
- When the problem became clear | "This went on until 2001 when it became clear that the front-end application couldn’t scale anymore." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065
- The front end could not evolve, no isolation or ownership | "The parts that needed to scale independently were tied into sharing resources with other unknown code paths. There was no isolation and, as a result, no clear ownership." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065
- Shared databases | "Databases—and by that time we were using several databases—were a shared resource, which made it very hard to scale-out the overall business." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065
- Many teams on shared code and data | "So both the front-end and back-end processes were restricted in their evolution because they were shared by many different teams and processes." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065
- Business goal: continuing growth with availability | "A large part of Amazon.com’s technology evolution has been driven to enable this continuing growth, to be ultra-scalable while maintaining availability and performance." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065

## What was chosen
- Service orientation with data encapsulated per service | "For us service orientation means encapsulating the data with the business logic that operates on the data, with the only access through a published service interface." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065
- No shared database | "No direct database access is allowed from outside the service, and there’s no data sharing among the services." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065
- One team owns and runs each service | "Each service has a team associated with it, and that team is completely responsible for the service—from scoping out the functionality, to architecting it, to building it, and operating it." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065

## What happened
- Kept and grown | "Over time, this grew into hundreds of services and a number of application servers that aggregate the information from the services." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065
- Fan-out per page | "If you hit the Amazon.com gateway page, the application calls more than 100 services to collect data and construct the page for you." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065
- Described as a strategic advantage | "we have now reached a point where it has become one of our main strategic advantages." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065
- Stated results | "We can scale our operation independently, maintain unparalleled system availability, and introduce new services quickly without the need for massive reconfiguration." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065
- It was costly to build | "A lot of innovation was necessary to make this happen, as we were one of the first to take this approach." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065

## The organisation's stated reason
- Isolation to build components independently | "concluded that a service-oriented architecture would give us the level of isolation that would allow us to build many software components rapidly and independently." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065
- Lesson on ownership | "If applied, strict service orientation is an excellent technique to achieve isolation; you come to a level of ownership and control that was not seen before." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065
- Lesson on the database rule | "by prohibiting direct database access by clients, you can make scaling and reliability improvements to your service state without involving your clients." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065
- Operational ownership | "Not at Amazon. You build it, you run it." | https://web.archive.org/web/20170126132535/https://queue.acm.org/detail.cfm?id=1142065

## For the back-test
- Shape that the outcome supports: many services, each owning its data behind a published interface (no shared database, no direct database access), each built and operated by one team, with aggregating application servers for pages and APIs.
- Shape that the outcome speaks against, and the stated reason: a two-tier monolith over shared databases; components that needed to scale independently shared resources with unknown code paths, the shared databases blocked scale-out, and many teams sharing code and data meant no isolation and no clear ownership.
- Facts a reader would need to reach the supported shape from the context alone: many teams change the same application and databases; parts of the system need different scaling; the databases are already split but still shared by many teams; growth on many axes (catalogue, customers, sellers, international sites, third-party platform use) with availability as a primary goal; the organisation is willing to build its own infrastructure.
- Facts missing from the public record that a designer would have asked for: number of engineers and teams in 2001; how long the migration took and what it cost; outage data before and after; what tooling had to be built first; what happened to the original monolith code.
- How recognisable the case is once names are removed: high; "Obidos", "you build it, you run it", the 2001 date and "100 services per page" are widely quoted. Even anonymised, "large online retailer, two-tier monolith, 2001, moved to service-oriented architecture" points here.
