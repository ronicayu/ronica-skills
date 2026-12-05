# Basecamp (37signals): one integrated Rails application ("majestic monolith") kept since 2003, reported 2016

## Sources
- The Majestic Monolith (DHH, Signal v. Noise, February 29, 2016), including the author's reply in the comments on May 20, 2019 | https://signalvnoise.com/svn3/the-majestic-monolith/ | 2016

## Context at the time of the choice
- Team size | "Basecamp is a small team. As I mentioned, we have just 12 programmers, and many of those are busy keeping the systems we’ve been creating over the last decade operational." | https://signalvnoise.com/svn3/the-majestic-monolith/
- Designers | "In addition, we have just 7 designers (counting Jason, my partner and our CEO)." | https://signalvnoise.com/svn3/the-majestic-monolith/
- Size of the application | "Basecamp is a large application. There are literally hundreds of screens of various kinds under its domain." | https://signalvnoise.com/svn3/the-majestic-monolith/
- Code size | "We have 200 controllers with a total of 900 methods! This combined with a model of 190 classes with some 1473 methods." | https://signalvnoise.com/svn3/the-majestic-monolith/
- Platforms | "Basecamp is available on 6 platforms: Web + iOS + Android + Mac + Windows + Email." | https://signalvnoise.com/svn3/the-majestic-monolith/
- Scale and long-term commitments | "Basecamp has millions of users and a back catalogue of many apps we’ve committed to maintaining until The End of the Internet." | https://signalvnoise.com/svn3/the-majestic-monolith/
- Summary of the constraints in their words | "So a very broad scope, deep commitments, and a very small budget, all comparably speaking." | https://signalvnoise.com/svn3/the-majestic-monolith/

## What was chosen
- One integrated application, since 2003 | "I’ve been writing Basecamp as a majestic monolith since 2003." | https://signalvnoise.com/svn3/the-majestic-monolith/
- Version 3 serves all platforms from the same application | "The latest iteration, version 3, takes this pattern to new heights and renders under its domain not just the web, but all of our native platforms as well." | https://signalvnoise.com/svn3/the-majestic-monolith/
- Definition they used | "It’s an integrated system that collapses as many unnecessary conceptual models as possible." | https://signalvnoise.com/svn3/the-majestic-monolith/
- Few separate services exist, e.g. shared authentication | "We’ve had that happen for the few external, shared services we do have, like Basecamp ID (shared authentication for all generations of the Basecamp app)." | https://signalvnoise.com/svn3/the-majestic-monolith/

## What happened
- Kept as of 2019, by the same author | "Integrate your systems until it’s impossible for one person to hold it all in their head. We still haven’t gotten there with Basecamp or any of our apps." | https://signalvnoise.com/svn3/the-majestic-monolith/
- Observed downside of the separate services they did have: knowledge silos | "It’s much easier to silo knowledge and responsibilities with a proliferation of smaller systems." | https://signalvnoise.com/svn3/the-majestic-monolith/

## The organisation's stated reason
- Small team, many platforms | "And I believe the only possible way to do so with a small team of ~12 programmers is do explicitly choose and commit to The Majestic Monolith" | https://signalvnoise.com/svn3/the-majestic-monolith/
- Microservices are too labour-intensive for their situation | "The necessity of this situation simply isn’t compatible with a highly labour intensive pattern like M/SOA." | https://signalvnoise.com/svn3/the-majestic-monolith/
- Distribution cost | "Every time you extract a collaboration between objects to a collaboration between systems, you’re accepting a world of hurt with a myriad of liabilities and failure states." | https://signalvnoise.com/svn3/the-majestic-monolith/
- When they think services fit | "If you’re Amazon or Google or any other software organization with thousands of developers, it’s a wonderful way to parallelize opportunities for improvement." | https://signalvnoise.com/svn3/the-majestic-monolith/

## For the back-test
- Shape that the outcome supports: one integrated deployable serving web, native apps (hybrid) and email, with a very small number of shared services (authentication) outside it.
- Shape that the outcome speaks against, and the stated reason: micro/service-oriented architecture; with about 12 programmers, six platforms and long maintenance commitments, it is too labour-intensive, adds failure states and migration coordination, and silos knowledge.
- Facts a reader would need to reach the supported shape from the context alone: about 12 programmers, many of them on operations of older products; one team, not several; a broad product (hundreds of screens) on six platforms; millions of users but a conventional web workload; old product generations maintained indefinitely; one framework and language.
- Facts missing from the public record that a designer would have asked for: traffic and data volumes; deploy frequency; incident history; how the older Basecamp generations are run (separate applications or not); whether any part was ever extracted and brought back.
- How recognisable the case is once names are removed: high; "majestic monolith", the 12-programmer team, the six platforms and the 2003 start are well known. The author's strong public stance makes the source opinion-led rather than a neutral report; the case has no measured outcome beyond "kept".
