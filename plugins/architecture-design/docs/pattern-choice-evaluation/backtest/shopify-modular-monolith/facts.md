# Shopify: modular monolith instead of microservices for the core Rails application, 2017 (reported 2019, revisited 2020)

## Sources
- Deconstructing the Monolith: Designing Software that Maximizes Developer Productivity (Kirsten Westeinde) | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity | 2019
- Under Deconstruction: The State of Shopify’s Monolith (Philip Müller) | https://shopify.engineering/shopify-monolith | 2020

## Context at the time of the choice
- Size and age of the codebase and team | "Shopify is one of the largest Ruby on Rails codebases in existence. It has been worked on for over a decade by more than a thousand developers." | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- What the system does: many business domains in one codebase | "It encapsulates a lot of diverse functionality from billing merchants, managing 3rd party developer apps, updating products, handling shipping and so on." | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- Starting structure: a monolith with no internal boundaries | "It was initially built as a monolith, meaning that all of these distinct functionalities were built into the same codebase with no boundaries between them." | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- When the problem showed | "This occurred at Shopify in 2016 and was evident by the constantly increasing challenge of building and testing new features." | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- Symptom: fragility from coupling | "The application was extremely fragile with new code having unexpected repercussions. Making a seemingly innocuous change could trigger a cascade of unrelated test failures." | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- Symptom: onboarding cost | "Developing in Shopify required a lot of context to make seemingly simple changes." | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- Diagnosis by the organisation | "All of the issues we experienced were a direct result of a lack of boundaries between distinct functionality in our code." | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- The decision was based on a developer survey | "a survey was sent out to all the developers working in our core system to identify the main pain points." | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- Size of the codebase (2020) | "Shopify’s core monolith has over 2.8 million lines of Ruby code and 500,000 commits." | https://shopify.engineering/shopify-monolith

## What was chosen
- Modular monolith: one codebase, enforced boundaries | "we would keep all of the code in one codebase, but ensure that boundaries were defined and respected between different components." | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- Explicit goal: modularity without more deployment units | "We wanted a solution that increased modularity without increasing the number of deployment units" | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- Microservices were considered and rejected | "While microservices would address the problems we experienced, they’d bring another whole suite of problems." | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- Start of the work | "In early 2017, a small but mighty team was put together to tackle this." | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- Components follow business domains (DDD subdomains) | "We defined components as implementations of subdomains of the domain of commerce, and moved the files into corresponding folders." | https://shopify.engineering/shopify-monolith

## What happened
- Kept; state in 2020 | "We currently have 37 components in our main monolith, each with public entrypoints covering large parts of its responsibilities." | https://shopify.engineering/shopify-monolith
- Enforcement only partly adopted | "Packwerk is used on about a third of the components to restrict their dependencies and protect the privacy of their internal implementation." | https://shopify.engineering/shopify-monolith
- Original direction kept, details changed | "We generally stand by the original ideas as described in Deconstructing the Monolith, but almost all of the details have changed." | https://shopify.engineering/shopify-monolith
- Observed benefit: a legacy subsystem could be replaced | "we were able to swap out our tax engine for a completely new tax calculation system." | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- Observed benefit: ownership | "with each component explicitly owned by a team, whole-codebase chores like Rails upgrades are easily distributed and collaboratively solved." | https://shopify.engineering/shopify-monolith
- Difficulty: dense, cyclic dependency graph | "it was very dense, to the point that every component depended on over half of all the other components. We also had lots of circular dependencies." | https://shopify.engineering/shopify-monolith
- Feature speed kept while modularising | "While feature development on the monolith is going on as fast as ever, many developers are making things more modular at the same time." | https://shopify.engineering/shopify-monolith
- Only a few parts became separate services, each for a named reason | "we split out storefront rendering because it’s a read-only use case with very high throughput" | https://shopify.engineering/shopify-monolith
- Second extraction reason: sensitive data | "Credit card vaulting is a separate service because it processes sensitive data that shouldn’t flow through other parts of the system." | https://shopify.engineering/shopify-monolith

## The organisation's stated reason
- Costs of microservices they wanted to avoid | "We’d have to maintain multiple different test & deployment pipelines and take on infrastructural overhead for each service" | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- Data access across services | "while not always having access to the data we need when we need it." | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- Network cost | "communicating between services means crossing the network, which adds latency and decreases reliability with every call." | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- Splitting only with a reason | "We are very deliberate about when to split functionality out into separate services, and we only do it for good reasons." | https://shopify.engineering/shopify-monolith
- Why the "draw lines first" approach suited them | "This vision of the future approach is good if well-defined ownership and a clearly visible partition of the app are most important for you" | https://shopify.engineering/shopify-monolith

## For the back-test
- Shape that the outcome supports: one deployable with domain components (modular monolith) and statically checked boundaries; separate services only for a part with a distinct scaling profile (read-only, high-throughput storefront) or distinct data sensitivity (card vault).
- Shape that the outcome speaks against, and the stated reason: splitting the core into microservices; it would add per-service pipelines and infrastructure, restrict data access, add network latency and unreliability, and make cross-service refactors tedious.
- Facts a reader would need to reach the supported shape from the context alone: the pain is coupling and onboarding, not scaling or deployment independence; hundreds to a thousand developers in one codebase; many domains share core entities (for example the shop) and data; one language and framework; a well-tested codebase; production scale is high but the parts that need separate scaling or isolation are few and identifiable.
- Facts missing from the public record that a designer would have asked for: number of teams and deploys per day at decision time; database topology (shared database versus per-component data) at decision time; measured build/test times before and after; how many developers moved to services outside the monolith.
- How recognisable the case is once names are removed: high; "one of the largest Ruby on Rails codebases", Packwerk, Wedge, the tax-engine swap and the commerce domains identify it. With framework and domain removed, "1000+ developers, decade-old single codebase, chose modular monolith" still points strongly here.
