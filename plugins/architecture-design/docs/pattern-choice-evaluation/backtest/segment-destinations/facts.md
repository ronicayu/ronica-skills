# Segment (Twilio Segment): one service per destination, later merged back into one service, 2018

## Sources
- Goodbye Microservices: From 100s of problem children to 1 superstar (Alexandra Noonan) | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices | 2018 (first published on segment.com/blog/goodbye-microservices/, which now redirects here)

## Context at the time of the choice
- What the system does: ingests events and forwards each to many partner APIs ("destinations") | "Twilio Segment’s customer data infrastructure ingests hundreds of thousands of events per second and forwards them to partner APIs, what we refer to as server-side destinations." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Number of integrations | "There are over one hundred types of these destinations, such as Google Analytics, Optimizely, or a custom webhook." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Starting structure: one API, one shared queue | "There was an API that ingested events and forwarded them to a distributed message queue." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- The problem that drove the split: head-of-line blocking in the shared queue | "if one destination slowed or went down, retries would flood the queue, resulting in delays across all our destinations." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Goal that mattered: delivery latency | "Customers rely on the timeliness of this delivery, so we can’t afford increases in wait times anywhere in our pipeline." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Team size: small | "Instead of enabling us to move faster, the small team found themselves mired in exploding complexity." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Growth rate of the thing being split | "the team adding three destinations per month on average, which meant more repos, more queues, and more services." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Load differs widely per destination | "Some services would handle a handful of events per day while others handled thousands of events per second." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices

## What was chosen
- A separate service and queue per destination, behind a router | "To solve the head-of-line blocking problem, the team created a separate service and queue for each destination." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Then one repo per destination, with shared libraries | "it was decided to break out the code for each destination into their own repos." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Microservices were adopted as a default practice | "Twilio Segment adopted this as a best practice early-on, which served us well in some cases, and, as you’ll soon learn, not so well in others." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices

## What happened
- Reversed: services consolidated into one | "The first item on the list was to consolidate the now over 140 services into a single service." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Before the reversal, upkeep consumed the team | "the team found themselves unable to make headway, with 3 full-time engineers spending most of their time just keeping the system alive." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Shared-library versions diverged across repos | "Eventually, all of them were using different versions of these shared libraries." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Per-destination queues were replaced by a new queueing system (Centrifuge) feeding the single service | "Centrifuge would replace all our individual queues and be responsible for sending events to the single monolithic service." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Code moved to a monorepo with one version per dependency | "For each of the 120 unique dependencies, we committed to having one version for all our destinations." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Measured result: more shared-library improvements | "When our microservice architecture was still in place, we made 32 improvements to our shared libraries. One year later, we’ve made 46 improvements." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Operational result | "The large worker pool can absorb spikes in load, so we no longer get paged for destinations that process small amounts of load." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Accepted cost: fault isolation lost | "if a bug is introduced in one destination that causes the service to crash, the service will crash for all destinations." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices

## The organisation's stated reason
- Operational overhead grew with every destination | "With our microservice architecture, our operational overhead increased linearly with each added destination." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Missing tooling for bulk changes | "We lacked the proper tooling for testing and deploying the microservices when bulk updates were needed. As a result, our developer productivity quickly declined." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Shared-library changes had to be deployed everywhere | "Making changes to improve our libraries, knowing we’d have to test and deploy dozens of services, was a risky proposition." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices
- Scoped verdict, not a general one | "In some parts of our infrastructure, microservices work well but our server-side destinations were a perfect example of how this popular trend can actually hurt productivity and performance." | https://www.twilio.com/en-us/blog/developers/best-practices/goodbye-microservices

## For the back-test
- Shape that the outcome supports: one deployable service for all destinations (monorepo, one dependency version each), with per-destination isolation kept in the queueing layer rather than in separate services.
- Shape that the outcome speaks against, and the stated reason: one service plus one queue plus one repo per destination; operational overhead grew linearly with the number of destinations, shared-library updates required redeploying dozens of services, and a small team lacked the tooling for bulk changes.
- Facts a reader would need to reach the supported shape from the context alone: one small team owns all destinations; the units are many near-identical adapters that share libraries and change together; their count grows about three per month; load per unit is very uneven; the real requirement is isolation of delivery (queues), not of code or deployment; tests call external endpoints and are flaky.
- Facts missing from the public record that a designer would have asked for: exact team size at the time of the split (only "small team" and "3 full-time engineers" later); the year of the split; deploy frequency and incident counts before and after; how fault isolation was eventually handled; how Centrifuge's own complexity compares with the per-destination queues it replaced.
- How recognisable the case is once names are removed: high; "Goodbye Microservices", 140+ destinations, Centrifuge, Traffic Recorder and the 32-versus-46 improvements are widely cited.
