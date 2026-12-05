# Provenance: data.md

## One database with owned schemas

### Fits when
- definition | Chris Richardson. How modular can your monolith go? Part 6 - transaction management for commands. 2023 | https://microservices.io/post/architecture/2023/11/13/how-modular-can-your-monolith-go-part-6-transactional-commands.html | "I’d argue that in a modular monolith, an operations that spans multiple domains should be implemented as a single ACID transaction."
- case | Shopify. Deconstructing the Monolith: Designing Software that Maximizes Developer Productivity. 2019 | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity | "Since all of the code is deployed in one application, the data can all live in a single shared database."
- case | Shopify. Deconstructing the Monolith: Designing Software that Maximizes Developer Productivity. 2019 | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity | "We chose to evolve Shopify into a modular monolith, meaning that we would keep all of the code in one codebase"

### Costs
- definition | Chris Richardson. Pattern: Shared database (microservices.io), Resulting context | https://microservices.io/patterns/data/shared-database.html | "Single database might not satisfy the data storage and access requirements of all services."
- definition | Chris Richardson. Architectural patterns for modular monoliths that enable fast flow. 2024. Pattern: Domain module API | https://microservices.io/post/architecture/2024/09/09/modular-monolith-patterns-for-fast-flow.html | "Encapsulate each domain module’s implementations details, which includes its database schema, behind a stable, facade-style API"
- case | Shopify. Under Deconstruction: The State of Shopify’s Monolith. 2020 | https://shopify.engineering/shopify-monolith | "Changing internals of a component wouldn’t break other components—as long as the interface stays stable."
- case | Laigner, Zhou, Salles, Liu, Kalinowski (survey of practitioners and open-source systems, PVLDB). Data Management in Microservices: State of the Practice, Challenges, and Research Directions. 2021 | https://arxiv.org/pdf/2103.00170 | "independent data layer scalability, which would otherwise be challenging with a single database server supporting multiple (heterogeneous) tenant applications"

### Goes wrong when
- definition | Chris Richardson. Pattern: Database per service (microservices.io), Solution | https://microservices.io/patterns/data/database-per-service.html | "Without some kind of barrier to enforce encapsulation, developers will always be tempted to bypass a service’s API and access it’s data directly."
- case | Shopify. Under Deconstruction: The State of Shopify’s Monolith. 2020 | https://shopify.engineering/shopify-monolith | "Our GraphQL query execution and ElasticSearch reindexing currently heavily rely on Active Record features, which defeats the “public interface, private implementation” idea."
- case | Shopify. Deconstructing the Monolith: Designing Software that Maximizes Developer Productivity. 2019 | https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity | "It highlights any violations of domain boundaries (when another component is accessed through anything but its publicly defined API), and data coupling across boundaries."

## Shared database between systems

### Fits when
- definition | Martin Fowler. IntegrationDatabase (bliki). 2004 | https://martinfowler.com/bliki/IntegrationDatabase.html | "most software architects that I respect take the view that integration databases should be avoided"
- definition | AWS Prescriptive Guidance. Enabling data persistence in microservices: Shared-database-per-service pattern | https://docs.aws.amazon.com/prescriptive-guidance/latest/modernization-data-persistence/shared-database.html | "Implementing the database-per-service pattern is difficult because of interdependencies among your existing microservices."
- definition | AWS Prescriptive Guidance. Enabling data persistence in microservices: Shared-database-per-service pattern | https://docs.aws.amazon.com/prescriptive-guidance/latest/modernization-data-persistence/shared-database.html | "You want to maintain and operate only one database."
- definition | Chris Richardson. Pattern: Shared database (microservices.io), Resulting context | https://microservices.io/patterns/data/shared-database.html | "A developer uses familiar and straightforward ACID transactions to enforce data consistency"
- case | Datadog. Breaking up a monolith: How we’re unwinding a shared database at scale. 2025 | https://www.datadoghq.com/blog/engineering/unwinding-shared-database/ | "Given all that, of course the shared database limps along for as long as it possibly can—and then some."
- case | Datadog. Breaking up a monolith: How we’re unwinding a shared database at scale. 2025 | https://www.datadoghq.com/blog/engineering/unwinding-shared-database/ | "The cost of breaking up the shared database is also quite high."

### Costs
- definition | Martin Fowler. IntegrationDatabase (bliki). 2004 | https://martinfowler.com/bliki/IntegrationDatabase.html | "the database becomes a point of coupling between the applications that access it"
- definition | AWS Prescriptive Guidance. Enabling data persistence in microservices: Shared-database-per-service pattern | https://docs.aws.amazon.com/prescriptive-guidance/latest/modernization-data-persistence/shared-database.html | "All your database changes must also be backward-compatible; for example, developers can drop columns or tables only if objects are not referenced by the current and previous versions"
- definition | AWS Prescriptive Guidance. Enabling data persistence in microservices: Shared-database-per-service pattern | https://docs.aws.amazon.com/prescriptive-guidance/latest/modernization-data-persistence/shared-database.html | "make sure that you avoid hot tables (single tables that multiple microservices write to)"
- definition | Chris Richardson. Pattern: Shared database (microservices.io), Resulting context | https://microservices.io/patterns/data/shared-database.html | "a developer working on, for example, the OrderService will need to coordinate schema changes with the developers of other services that access the same tables."
- case | Taibi, Lenarduzzi, Pahl (interviews with practitioners). Microservices Anti-Patterns: A Taxonomy. 2019 | https://arxiv.org/pdf/1908.04101 | "Wrong Cuts, Cyclic Dependencies, Hardcoded Endpoints, and Shared Persistency are still considered the most harmful issues."
- case | Datadog. Breaking up a monolith: How we’re unwinding a shared database at scale. 2025 | https://www.datadoghq.com/blog/engineering/unwinding-shared-database/ | "Teams trying to evolve their data models may discover that their database schema is their API—and they have no way of knowing who else depends on it."

### Goes wrong when
- definition | AWS Prescriptive Guidance. Enabling data persistence in microservices: Shared-database-per-service pattern | https://docs.aws.amazon.com/prescriptive-guidance/latest/modernization-data-persistence/shared-database.html | "This pattern does not reduce dependencies between development teams, and introduces runtime coupling because all microservices share the same database."
- definition | Martin Fowler. IntegrationDatabase (bliki). 2004 | https://martinfowler.com/bliki/IntegrationDatabase.html | "database changes are more complex because they have to be negotiated between the database group and the various applications"
- case | Datadog. Breaking up a monolith: How we’re unwinding a shared database at scale. 2025 | https://www.datadoghq.com/blog/engineering/unwinding-shared-database/ | "A simple database upgrade requires coordinating with stakeholders across the entire company."

## Database per service

### Fits when
- definition | Chris Richardson. Pattern: Database per service (microservices.io), Forces | https://microservices.io/patterns/data/database-per-service.html | "Services must be loosely coupled so that they can be developed, deployed and scaled independently"
- definition | Chris Richardson. Pattern: Database per service (microservices.io), Resulting context | https://microservices.io/patterns/data/database-per-service.html | "Changes to one service’s database does not impact any other services."
- case | Laigner, Zhou, Salles, Liu, Kalinowski (survey of practitioners and open-source systems, PVLDB). Data Management in Microservices: State of the Practice, Challenges, and Research Directions. 2021 | https://arxiv.org/pdf/2103.00170 | "The participants indicated the following drivers that lead to this adoption: (i) achieving loosely-coupled microservices; (ii) independent data layer scalability"

### Costs
- definition | Chris Richardson. Pattern: Database per service (microservices.io), Resulting context | https://microservices.io/patterns/data/database-per-service.html | "Implementing business transactions that span multiple services is not straightforward."
- definition | Chris Richardson. Pattern: Database per service (microservices.io), Resulting context | https://microservices.io/patterns/data/database-per-service.html | "Implementing queries that join data that is now in multiple databases is challenging."
- definition | Chris Richardson. Pattern: Database per service (microservices.io), Resulting context | https://microservices.io/patterns/data/database-per-service.html | "API Composition - the application performs the join rather than the database."
- case | Laigner, Zhou, Salles, Liu, Kalinowski (survey of practitioners and open-source systems, PVLDB). Data Management in Microservices: State of the Practice, Challenges, and Research Directions. 2021 | https://arxiv.org/pdf/2103.00170 | "we did not find any evidence of distributed transactions"
- case | Laigner, Zhou, Salles, Liu, Kalinowski (survey of practitioners and open-source systems, PVLDB). Data Management in Microservices: State of the Practice, Challenges, and Research Directions. 2021 | https://arxiv.org/pdf/2103.00170 | "the tasks may complete at any point in time, and the data returned is only eventually consistent."
- case | Laigner, Zhou, Salles, Liu, Kalinowski (survey of practitioners and open-source systems, PVLDB). Data Management in Microservices: State of the Practice, Challenges, and Research Directions. 2021 | https://arxiv.org/pdf/2103.00170 | "four respondents indicated the use of stream processing engines to process data generated from microservices aiming at replicating data and materializing views."

### Goes wrong when
- definition | Chris Richardson. Pattern: Database per service (microservices.io), Forces | https://microservices.io/patterns/data/database-per-service.html | "Some business transactions must enforce invariants that span multiple services."
- definition | Chris Richardson. Pattern: Database per service (microservices.io), Resulting context | https://microservices.io/patterns/data/database-per-service.html | "Implementing transactions that span services - use the Saga pattern."
- case | Laigner, Zhou, Salles, Liu, Kalinowski (survey of practitioners and open-source systems, PVLDB). Data Management in Microservices: State of the Practice, Challenges, and Research Directions. 2021 | https://arxiv.org/pdf/2103.00170 | "We encountered several cases where enforcement of foreign key constraints across microservices is a necessary condition for ensuring correctness, and the applications analyzed show no evidence of such enforcement."

## System of record with versioned copies

### Fits when
- definition | Pat Helland. Data on the Outside versus Data on the Inside. CIDR 2005. Section 4, Reference Data | https://www.cidrdb.org/cidr2005/papers/P12.pdf | "Reference data refers to a type of information that is created and/or managed by a single service and published to other services for their use."
- definition | Pat Helland. Data on the Outside versus Data on the Inside. CIDR 2005. Section 3.1, Immutable and/or Versioned Data | https://www.cidrdb.org/cidr2005/papers/P12.pdf | "Versioned data is immutable. If you specify a specific version of some collection of data, you will always get the same contents."
- case | Netflix. Hollow documentation, overview. Undated | https://raw.githubusercontent.com/Netflix/hollow/master/docs/index.md | "Netflix Hollow is a java library and toolset for disseminating in-memory datasets from a single producer to many consumers for high performance read-only access."
- case | Netflix. Hollow documentation, overview. Undated | https://raw.githubusercontent.com/Netflix/hollow/master/docs/index.md | "Hollow is used to represent crucial datasets, essential to the fulfillment of the Netflix experience, on servers answering live customer requests."

### Costs
- definition | Pat Helland. Data on the Outside versus Data on the Inside. CIDR 2005. Section 4.1, Publishing Versioned Reference Data | https://www.cidrdb.org/cidr2005/papers/P12.pdf | "When a version of the reference data is transmitted, it must be assumed to be somewhat out of date."
- definition | Pat Helland. Data on the Outside versus Data on the Inside. CIDR 2005. Section 3.1, Immutable and/or Versioned Data | https://www.cidrdb.org/cidr2005/papers/P12.pdf | "Once immutable data is written, it cannot be changed."
- case | Netflix. Hollow documentation, overview. Undated | https://raw.githubusercontent.com/Netflix/hollow/master/docs/index.md | "Instead of retransmitting the entire snapshot of the data for each update, only the changes are disseminated to consumers to keep them up to date."

### Goes wrong when
- definition | Pat Helland. Data on the Outside versus Data on the Inside. CIDR 2005. Section 4.5, Shared Collections | https://www.cidrdb.org/cidr2005/papers/P12.pdf | "Changes made to one replica gradually percolate to the others with information loss due to schema transformations and also due to conflicting changes."
- definition | Pat Helland. Data on the Outside versus Data on the Inside. CIDR 2005. Section 4.2, Usages of Reference Data | https://www.cidrdb.org/cidr2005/papers/P12.pdf | "The other services use somewhat old versions of the information."
- case | Laigner, Zhou, Salles, Liu, Kalinowski (survey of practitioners and open-source systems, PVLDB). Data Management in Microservices: State of the Practice, Challenges, and Research Directions. 2021 | https://arxiv.org/pdf/2103.00170 | "The data items arriving from different microservices are often aggregated in queries without any consistency guarantee"
- case | Laigner, Zhou, Salles, Liu, Kalinowski (survey of practitioners and open-source systems, PVLDB). Data Management in Microservices: State of the Practice, Challenges, and Research Directions. 2021 | https://arxiv.org/pdf/2103.00170 | "The lack of comprehensive support for data replication across microservices lead developers to rely on ad-hoc application-level replication mechanisms, a choice that often leads to inconsistency among microservice states."

## CQRS

### Fits when
- definition | Martin Fowler. CQRS (bliki). 2011. When to use it | https://martinfowler.com/bliki/CQRS.html | "If your application sees a big disparity between reads and writes this is very handy."
- definition | Microsoft. CQRS pattern, Azure Architecture Center. Context and problem | https://learn.microsoft.com/en-us/azure/architecture/patterns/cqrs | "The read and write representations of data often differ."
- definition | Chris Richardson. Pattern: Database per service (microservices.io), Resulting context | https://microservices.io/patterns/data/database-per-service.html | "maintain one or more materialized views that contain data from multiple services."
- case | eMoney Advisor, in Microsoft patterns & practices CQRS Journey. Tales from the Trenches: eMoney Nexus. 2012 | https://learn.microsoft.com/en-us/previous-versions/msp-n-p/jj591627(v=pandp.10) | "Large query loads on the application would be directed at its own database, and bulk load operations on the back end do not slow down the user experience."
- case | Laigner, Zhou, Salles, Liu, Kalinowski (survey of practitioners and open-source systems, PVLDB). Data Management in Microservices: State of the Practice, Challenges, and Research Directions. 2021 | https://arxiv.org/pdf/2103.00170 | "four respondents indicated the use of stream processing engines to process data generated from microservices aiming at replicating data and materializing views."

### Costs
- definition | Martin Fowler. CQRS (bliki). 2011 | https://martinfowler.com/bliki/CQRS.html | "Having separate models raises questions about how hard to keep those models consistent, which raises the likelihood of using eventual consistency."
- definition | Microsoft. CQRS pattern, Azure Architecture Center. Problems and considerations | https://learn.microsoft.com/en-us/azure/architecture/patterns/cqrs | "When the read databases and write databases are separated, the read data might not show the most recent changes immediately."
- case | Microsoft patterns & practices. CQRS Journey, Journey 8: Epilogue: Lessons Learned. 2012 | https://learn.microsoft.com/en-us/previous-versions/msp-n-p/jj591568(v=pandp.10) | "Implementing the CQRS pattern is more complex than implementing a traditional (create, read, update, delete) CRUD-style system."
- case | Microsoft patterns & practices. CQRS Journey, Journey 8: Epilogue: Lessons Learned. 2012 | https://learn.microsoft.com/en-us/previous-versions/msp-n-p/jj591568(v=pandp.10) | "The UI in the current system still needs to wait, in some places, for asynchronous updates to take place against the read model."

### Goes wrong when
- definition | Martin Fowler. CQRS (bliki). 2011. When to use it | https://martinfowler.com/bliki/CQRS.html | "Many systems do fit a CRUD mental model, and so should be done in that style."
- definition | Microsoft. CQRS pattern, Azure Architecture Center. Problems and considerations | https://learn.microsoft.com/en-us/azure/architecture/patterns/cqrs | "Also, detecting and handling scenarios where a user acts on stale data requires careful consideration."
- case | Microsoft patterns & practices. CQRS Journey, Journey 8: Epilogue: Lessons Learned. 2012 | https://learn.microsoft.com/en-us/previous-versions/msp-n-p/jj591568(v=pandp.10) | "Our experiences during the journey have clearly confirmed to us why the CQRS pattern is not a top-level architecture."
- case | eMoney Advisor, in Microsoft patterns & practices CQRS Journey. Tales from the Trenches: eMoney Nexus. 2012 | https://learn.microsoft.com/en-us/previous-versions/msp-n-p/jj591627(v=pandp.10) | "An activity is considered completed when the update has completed AND the data has been published to the read replica."

## Event sourcing

### Fits when
- definition | Martin Fowler. Event Sourcing. 2005. How it Works | https://martinfowler.com/eaaDev/EventSourcing.html | "Temporal Query: We can determine the application state at any point in time."
- definition | Microsoft. Event Sourcing pattern, Azure Architecture Center. When to use this pattern | https://learn.microsoft.com/en-us/azure/architecture/patterns/event-sourcing | "You want to record events that occur, to replay them to restore the state of a system, to roll back changes, or to keep a history and audit log."
- case | Overeem, Spoor, Jansen, Brinkkemper (AFAS Software and Utrecht University; 19 systems, 25 engineers). An Empirical Characterization of Event Sourced Systems and Their Schema Evolution - Lessons from Industry. 2021. Section 4.1 | https://arxiv.org/pdf/2104.01146 | "Compliance with regulations (such as system ProjectSys) is one of the reasons in this category."
- case | Overeem, Spoor, Jansen, Brinkkemper (AFAS Software and Utrecht University; 19 systems, 25 engineers). An Empirical Characterization of Event Sourced Systems and Their Schema Evolution - Lessons from Industry. 2021. Section 4.1 | https://arxiv.org/pdf/2104.01146 | "These applications were considered to contain complex business logic, heavily process driven instead of data driven."

### Costs
- definition | Microsoft. Event Sourcing pattern, Azure Architecture Center. Solution | https://learn.microsoft.com/en-us/azure/architecture/patterns/event-sourcing | "Applications typically implement materialized views because it's costly to read and replay events."
- definition | Microsoft. Event Sourcing pattern, Azure Architecture Center. Problems and considerations | https://learn.microsoft.com/en-us/azure/architecture/patterns/event-sourcing | "of the persisted events needs to change, perhaps during a migration, it can be difficult to combine existing events in the store with the new version"
- definition | Microsoft. Event Sourcing pattern, Azure Architecture Center. Problems and considerations | https://learn.microsoft.com/en-us/azure/architecture/patterns/event-sourcing | "There's no standard approach or existing mechanisms, such as SQL queries, for reading events to obtain information."
- case | Overeem, Spoor, Jansen, Brinkkemper (AFAS Software and Utrecht University; 19 systems, 25 engineers). An Empirical Characterization of Event Sourced Systems and Their Schema Evolution - Lessons from Industry. 2021. Abstract | https://arxiv.org/pdf/2104.01146 | "We identify five challenges that practitioners experience: event system evolution, the steep learning curve, lack of available technology, rebuilding projections, and data privacy."

### Goes wrong when
- definition | Microsoft. Event Sourcing pattern, Azure Architecture Center. When to use this pattern | https://learn.microsoft.com/en-us/azure/architecture/patterns/event-sourcing | "Systems have straightforward CRUD operations that don't require auditability, replay, or historical reconstruction of state."
- definition | Martin Fowler. Event Sourcing. 2005. When to Use It | https://martinfowler.com/eaaDev/EventSourcing.html | "you could also do this with more regular logging mechanisms, and that way not have to deal with the odd interface."
- case | Overeem, Spoor, Jansen, Brinkkemper (AFAS Software and Utrecht University; 19 systems, 25 engineers). An Empirical Characterization of Event Sourced Systems and Their Schema Evolution - Lessons from Industry. 2021. Section 4.1 | https://arxiv.org/pdf/2104.01146 | "Still, most engineers state that they would not apply event sourcing in every system. The reason given for this opinion is the added complexity of introducing event sourcing."

## Artefact store with a metadata database

### Fits when
- definition | Bazel documentation. Remote Caching, Overview | https://bazel.build/remote/caching | "Required inputs and expected outputs are declared explicitly for each action."
- definition | Bazel documentation. Remote Caching | https://bazel.build/remote/caching | "If your build is reproducible, the outputs from one machine can be safely reused on another machine"
- definition | Open Container Initiative. Image Format Specification, Content Descriptors, Digests | https://raw.githubusercontent.com/opencontainers/image-spec/main/descriptor.md | "If the _digest_ can be communicated in a secure manner, one can verify content from an insecure source by recalculating the digest independently, ensuring the content has not been modified."
- case | Dropbox. Inside the Magic Pocket. 2016 | https://dropbox.tech/infrastructure/inside-the-magic-pocket | "Dropbox stores two kinds of data: file content and metadata about files and users. Magic Pocket is the system we use to store the file content."

### Costs
- definition | Bazel documentation. Remote Caching, Overview | https://bazel.build/remote/caching | "The remote cache stores two types of data:"
- definition | Bazel documentation. Remote Caching, Delete content from the remote cache | https://bazel.build/remote/caching | "The cached outputs are stored as a set of names and hashes. When deleting content, there’s no way to distinguish which output belongs to a specific build."
- case | Dropbox. Inside the Magic Pocket. 2016 | https://dropbox.tech/infrastructure/inside-the-magic-pocket | "triggering garbage collection when data is deleted, or merging buckets together when they become too small after garbage collection"
- case | Dropbox. Inside the Magic Pocket. 2016 | https://dropbox.tech/infrastructure/inside-the-magic-pocket | "There were times when we could have opted for a distributed hash table or trie for our Block Index and instead just opted for a giant sharded MySQL cluster"

### Goes wrong when
- definition | Pat Helland. Data on the Outside versus Data on the Inside. CIDR 2005. Section 3.5, References to Data, Immutability, and DAGs | https://www.cidrdb.org/cidr2005/papers/P12.pdf | "When referencing other data from outside data, it is essential that the identifier used for the reference specifies data that is, itself, immutable."
- case | Dropbox. Inside the Magic Pocket. 2016 | https://dropbox.tech/infrastructure/inside-the-magic-pocket | "once a block is written to the system it never changes. Immutability makes our lives a lot easier."

## Cache or read replica

### Fits when
- definition | Microsoft. Cache-Aside pattern, Azure Architecture Center. Workload design | https://learn.microsoft.com/en-us/azure/architecture/patterns/cache-aside | "Caching improves performance for read-heavy data that changes infrequently and tolerates some staleness."
- case | Facebook. Nishtala et al., Scaling Memcache at Facebook. NSDI 2013. Section 2, Overview | https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf | "We are willing to expose slightly stale data in exchange for insulating a backend storage service from excessive load."

### Costs
- definition | Microsoft. Cache-Aside pattern, Azure Architecture Center. Context and problem | https://learn.microsoft.com/en-us/azure/architecture/patterns/cache-aside | "But cached data can't always remain consistent with the data store."
- definition | Microsoft. Cache-Aside pattern, Azure Architecture Center. Problems and considerations | https://learn.microsoft.com/en-us/azure/architecture/patterns/cache-aside | "Many caches use an expiration policy to invalidate data and remove it from the cache if it isn't accessed for a set period."
- case | Facebook. Nishtala et al., Scaling Memcache at Facebook. NSDI 2013. Section 3.2.1, Leases | https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf | "We introduce a new mechanism we call leases to address two problems: stale sets and thundering herds."
- case | Facebook. Nishtala et al., Scaling Memcache at Facebook. NSDI 2013. Section 4, Regional Invalidations | https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf | "The storage cluster is responsible for invalidating cached data to keep frontend clusters consistent with the authoritative versions."

### Goes wrong when
- definition | Microsoft. Cache-Aside pattern, Azure Architecture Center. Problems and considerations | https://learn.microsoft.com/en-us/azure/architecture/patterns/cache-aside | "Between the write and the next read, a reader can experience a cache miss or briefly see stale data."
- definition | Microsoft. Cache-Aside pattern, Azure Architecture Center. Problems and considerations | https://learn.microsoft.com/en-us/azure/architecture/patterns/cache-aside | "If read-heavy paths need read-after-write freshness, consider write-through caching instead."
- case | Facebook. Nishtala et al., Scaling Memcache at Facebook. NSDI 2013. Section 5, Across Regions: Consistency | https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf | "The user’s next request could result in confusion if his recent change is missing."
- case | Facebook. Nishtala et al., Scaling Memcache at Facebook. NSDI 2013. Section 5, Across Regions: Consistency | https://www.usenix.org/system/files/conference/nsdi13/nsdi13-final170_update.pdf | "The presence of the marker indicates that data in the local replica database are potentially stale and the query should be redirected to the master region."
