# Uber: two monoliths split into microservices (circa 2012-2013), later grouped into domains (DOMA), reported 2020

## Sources
- Introducing Domain-Oriented Microservice Architecture (Adam Gluck, Uber Engineering, July 23, 2020) | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/ | 2020
- Note: the live page https://www.uber.com/blog/microservice-architecture/ refused the download (HTTP 406); the quotes were taken from the Internet Archive copy above, captured 2023-12-27.

## Context at the time of the choice
- Starting structure and date | "At Uber, we adopted a microservice architecture because we had (circa 2012-2013) primarily two monolithic services and ran into many of the operational issues that microservices solve." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/
- Availability risk of the monolith | "A single regression within a monolithic code base can bring the whole system (in this case, all of Uber) down." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/
- Deployment pain | "Risky, expensive deployments. These were painful and time consuming to perform with the frequent need for rollbacks." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/
- Growth stage and team count | "as Uber grew from 10s to 100s of engineers with multiple teams owning pieces of the tech stack, the monolithic architecture tied the fate of teams together" | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/
- Growth rate | "In an exponential growth environment, expediency sometimes led to poor boundaries between logic and components." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/

## What was chosen
- Microservices | "As a result, we adopted a microservice architecture. Ultimately our systems became more flexible, which allowed teams to be more autonomous." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/
- Later (about 2018-2020): domains, layers, gateways and extensions on top of the microservices | "Instead of orienting around single microservices, we oriented around collections of related microservices. We call these domains." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/

## What happened
- The split is credited with enabling growth | "It’s not an exaggeration to say that Uber would not have been able to accomplish the scale and quality of execution that we maintain today without a microservice architecture." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/
- Scale reached | "As Uber has grown to around 2,200 critical microservices, we experienced these tradeoffs first hand." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/
- Complexity at 1000s of engineers | "as the company grew even larger, 100s of engineers to 1000s, we began to notice a set of issues associated with greatly increased system complexity." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/
- Debugging cost | "engineers had to work through around 50 services across 12 different teams in order to investigate the root cause of the problem." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/
- Coupled deployments appeared | "Networked monoliths can form, where services that appear to be independent all have to be deployed together to safely perform any change." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/
- Kept, not reversed; restructured into domains | "we were able to classify 2200 microservices into 70 domains. Roughly 50% of which have been implemented" | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/
- Measured effect of the restructuring | "platforms were able to reduce onboarding time by 25-50%." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/
- Churn of services | "we calculated that the half-life of a microservice was 1.5 years, which means that every 1.5 years 50% of our microservices churn." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/

## The organisation's stated reason
- Why split: team independence | "Independent deployments + clearer lines of ownership unlock autonomous execution by various product and platform teams." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/
- Why split: reliability | "A single service can go down (and be rolled back) without taking down the whole system." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/
- Why not reverse | "For organizations that have already adopted a microservice architecture there is no turning back." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/
- Size condition they state | "In small organizations, the operational benefit likely does not offset the increase in architectural complexity." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/
- When microservices become useful, in their words | "Once a company becomes midsized with multiple teams and the clear separation of concerns becomes hazy between different features and platforms, microservice architectures become more obviously useful." | https://web.archive.org/web/20231227174807/https://www.uber.com/en-FR/blog/microservice-architecture/

## For the back-test
- Shape that the outcome supports: services split by team ownership, for independent deployment and failure containment, once there are hundreds of engineers in multiple teams; at thousands of engineers, those services grouped into domains with one gateway each and layered dependency rules.
- Shape that the outcome speaks against, and the stated reason: two shared monoliths for a fast-growing organisation of hundreds of engineers (one regression could take everything down, deployments were risky and needed frequent rollbacks, teams' fates were tied together); and, later, ungrouped fine-grained microservices (cross-service features, deep call chains, "networked monoliths").
- Facts a reader would need to reach the supported shape from the context alone: engineering headcount growing from tens to hundreds with multiple teams; whole-company outage risk from a single regression; frequent rollbacks; exponential business growth; a real-time system where availability matters; later, 1000s of engineers and multiple lines of business sharing core platforms.
- Facts missing from the public record that a designer would have asked for: exact engineer and team counts at the 2012-2013 decision; deployment frequency and outage data before and after the split; how many services existed per team; cost of the platform infrastructure needed to run microservices; whether a modular monolith was considered.
- How recognisable the case is once names are removed: high; "2,200 microservices", "70 domains", ride-sharing and food-delivery lines of business and the DOMA name give it away. Without them, "fast-growing marketplace, two monoliths, 10s to 100s of engineers" is medium.
