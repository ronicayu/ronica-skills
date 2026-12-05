# Provenance: deployment.md

## Single node

### Fits when
- definition | SQLite. Appropriate Uses For SQLite. Undated web page. Websites | https://www.sqlite.org/whentouse.html | "SQLite works great as the database engine for most low to medium traffic websites (which is to say, most websites)."
- definition | Amazon Web Services. Disaster Recovery of Workloads on AWS: Recovery in the Cloud. Undated web edition. Disaster recovery options in the cloud | https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-options-in-the-cloud.html | "four approaches, ranging from the low cost and low complexity of making backups to more complex strategies using multiple active Regions."
- definition | Amazon Web Services. Disaster Recovery of Workloads on AWS: Recovery in the Cloud. Undated web edition. Disaster recovery options in the cloud | https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-options-in-the-cloud.html | "Use your RTO and RPO needs to help you choose between these approaches."
- case | SQLite. Appropriate Uses For SQLite (the project's own website, as of 2015). Undated web page | https://www.sqlite.org/whentouse.html | "This setup runs on a single VM that shares a physical server with 23 others"

### Costs
- definition | Microsoft. Azure Well-Architected Framework: Architecture strategies for designing for redundancy. 2025 | https://learn.microsoft.com/en-us/azure/well-architected/reliability/redundancy | "When you build your workload without infrastructure redundancy, there's a high risk of extended downtime because of potential failures."
- definition | Amazon Web Services. Disaster Recovery of Workloads on AWS: Recovery in the Cloud. Undated web edition. Disaster recovery options in the cloud | https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-options-in-the-cloud.html | "Your backup strategy must include testing your backups."
- case | GitLab. Postmortem of database outage of January 31. 2017 | https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/ | "This incident caused the GitLab.com service to be unavailable for many hours."
- case | GitLab. Postmortem of database outage of January 31. 2017 | https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/ | "This means we were never aware of the backups failing, until it was too late."

### Goes wrong when
- definition | Google. Site Reliability Engineering, edited by Betsy Beyer. Online edition, undated. Chapter 26, Data Integrity: What You Read Is What You Wrote | https://sre.google/sre-book/data-integrity/ | "No one really wants to make backups; what people really want are restores."
- definition | Google. Site Reliability Engineering, edited by Betsy Beyer. Online edition, undated. Chapter 26, Data Integrity: What You Read Is What You Wrote | https://sre.google/sre-book/data-integrity/ | "Continuously test the recovery process as part of your normal operations"
- case | GitLab. Postmortem of database outage of January 31. 2017 | https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/ | "Why was the backup procedure not tested on a regular basis? - Because there was no ownership, as a result nobody was responsible for testing this procedure."

## Standby copy

### Fits when
- definition | Amazon Web Services. Disaster Recovery of Workloads on AWS: Recovery in the Cloud. Undated web edition. Business Continuity Plan (BCP) | https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/business-continuity-plan-bcp.html | "Given the business’ objectives, the DR strategies Pilot Light or Warm Standby will satisfy both the RTO and the cost criteria."
- definition | Microsoft. Azure Well-Architected Framework: Architecture strategies for designing for redundancy. 2025 | https://learn.microsoft.com/en-us/azure/well-architected/reliability/redundancy | "This approach balances reliability and cost, which makes it ideal for workloads that can tolerate brief recovery times without the complexity or expense of active-active deployments."
- case | GitLab. Postmortem of database outage of January 31. 2017 | https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/ | "GitLab.com currently uses a single primary and a single secondary in hot-standby mode."
- case | GitLab. Postmortem of database outage of January 31. 2017 | https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/ | "However, when using a host in a different storage account the procedure can take hours if not days to complete."

### Costs
- definition | PostgreSQL Global Development Group. PostgreSQL 19 Documentation. 2026. Section 26.2, Log-Shipping Standby Servers | https://www.postgresql.org/docs/current/warm-standby.html | "An important health indicator of streaming replication is the amount of WAL records generated in the primary, but not yet applied in the standby."
- definition | PostgreSQL Global Development Group. PostgreSQL 19 Documentation. 2026. Section 26.2, Log-Shipping Standby Servers | https://www.postgresql.org/docs/current/warm-standby.html | "It is usually wise to create the primary and standby servers so that they are as similar as possible, at least from the perspective of the database server."
- definition | Amazon Web Services. Disaster Recovery of Workloads on AWS: Recovery in the Cloud. Undated web edition. Disaster recovery options in the cloud | https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-options-in-the-cloud.html | "It is critical to regularly assess and test your disaster recovery strategy so that you have confidence in invoking it, should it become necessary."
- definition | Microsoft. Azure Well-Architected Framework: Architecture strategies for designing for redundancy. 2025 | https://learn.microsoft.com/en-us/azure/well-architected/reliability/redundancy | "Trade-offs: More workload redundancy equates to more costs."
- case | GitLab. Postmortem of database outage of January 31. 2017 | https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/ | "Due to the increased load, our PostgreSQL secondary's replication process started to lag behind."
- case | GitHub. October 21 post-incident analysis. 2018 | https://github.blog/news-insights/company-news/oct21-post-incident-analysis/ | "To bolster those efforts, we will also begin a systemic practice of validating failure scenarios before they have a chance to affect you."

### Goes wrong when
- definition | PostgreSQL Global Development Group. PostgreSQL 19 Documentation. 2026. Section 26.2, Log-Shipping Standby Servers | https://www.postgresql.org/docs/current/warm-standby.html | "As a result, there is a window for data loss should the primary server suffer a catastrophic failure; transactions not yet shipped will be lost."
- definition | Amazon Web Services. Disaster Recovery of Workloads on AWS: Recovery in the Cloud. Undated web edition. Disaster recovery options in the cloud | https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-options-in-the-cloud.html | "It is critical to regularly assess and test your disaster recovery strategy so that you have confidence in invoking it, should it become necessary."
- case | GitLab. Postmortem of database outage of January 31. 2017 | https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/ | "The replication failed as WAL segments needed by the secondary were already removed from the primary."
- case | GitLab. Postmortem of database outage of January 31. 2017 | https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/ | "Unfortunately this was not clearly documented in our engineering runbooks"
- case | GitHub. October 21 post-incident analysis. 2018 | https://github.blog/news-insights/company-news/oct21-post-incident-analysis/ | "until this incident we have never needed to fully rebuild an entire cluster from backup and had instead been able to rely on other strategies such as delayed replicas."

## Several stateless copies

### Fits when
- definition | Adam Wiggins. The Twelve-Factor App. Last updated 2017. VIII. Concurrency | https://12factor.net/concurrency | "But an individual VM can only grow so large (vertical scale), so the application must also be able to span multiple processes running on multiple physical machines."
- definition | Adam Wiggins. The Twelve-Factor App. Last updated 2017. IX. Disposability | https://12factor.net/disposability | "This facilitates fast elastic scaling, rapid deployment of code or config changes, and robustness of production deploys."
- case | Stack Overflow (Nick Craver). Stack Overflow: The Architecture - 2016 Edition. 2016 | https://nickcraver.com/blog/2016/02/17/stack-overflow-the-architecture-2016-edition/ | "I’ll go into why we’re so overprovisioned in future posts, but the highlight items are: rolling builds, headroom, and redundancy."

### Costs
- definition | Adam Wiggins. The Twelve-Factor App. Last updated 2017. VI. Processes | https://12factor.net/processes | "The twelve-factor app never assumes that anything cached in memory or on disk will be available on a future request or job"
- definition | Adam Wiggins. The Twelve-Factor App. Last updated 2017. VI. Processes | https://12factor.net/processes | "Session state data is a good candidate for a datastore that offers time-expiration, such as Memcached or Redis."
- case | Stack Overflow (Nick Craver). Stack Overflow: The Architecture - 2016 Edition. 2016 | https://nickcraver.com/blog/2016/02/17/stack-overflow-the-architecture-2016-edition/ | "We use this mechanism to clear L1 caches on other servers when one web server does a removal for consistency"

## Several regions

### Fits when
- definition | Amazon Web Services. Disaster Recovery of Workloads on AWS: Recovery in the Cloud. Undated web edition. Business Continuity Plan (BCP) | https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/business-continuity-plan-bcp.html | "For highly critical workloads, you might consider deploying infrastructure across multiple Regions with data replication and continuous backups in place to minimize business impact."
- definition | Amazon Web Services. Disaster Recovery of Workloads on AWS: Recovery in the Cloud. Undated web edition. Disaster recovery options in the cloud | https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-options-in-the-cloud.html | "If your definition of a disaster goes beyond the disruption or loss of a physical data center to that of a Region or if you are subject to regulatory requirements"
- case | Atlassian. How we build Data Residency for Atlassian Cloud. 2021 | https://www.atlassian.com/blog/atlassian-engineering/how-we-build-data-residency-for-atlassian-cloud | "we also needed to ensure that User Generated Content (UGC) on customers’ Jira and Confluence sites would only reside within data centres in specific geographic regions."
- case | GitHub. October 21 post-incident analysis. 2018 | https://github.blog/news-insights/company-news/oct21-post-incident-analysis/ | "This project has the goal of supporting N+1 redundancy at the facility level."

### Costs
- definition | Amazon Web Services. Disaster Recovery of Workloads on AWS: Recovery in the Cloud. Undated web edition. Disaster recovery options in the cloud | https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-options-in-the-cloud.html | "This approach is the most complex and costly approach to disaster recovery"
- definition | Amazon Web Services. Disaster Recovery of Workloads on AWS: Recovery in the Cloud. Undated web edition. Disaster recovery options in the cloud | https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-options-in-the-cloud.html | "The difference with active/active is designing how data consistency with writes to each active Region are handled."
- definition | Microsoft. Azure Well-Architected Framework: Architecture strategies for designing for redundancy. 2025 | https://learn.microsoft.com/en-us/azure/well-architected/reliability/redundancy | "Advanced operational strategies are required to manage multiple live environments, ensure data consistency, and coordinate updates across all instances."
- case | GitHub. October 21 post-incident analysis. 2018 | https://github.blog/news-insights/company-news/oct21-post-incident-analysis/ | "the database clusters in both data centers now contained writes that were not present in the other data center"
- case | GitHub. October 21 post-incident analysis. 2018 | https://github.blog/news-insights/company-news/oct21-post-incident-analysis/ | "Leader-election within a region is generally safe, but the sudden introduction of cross-country latency was a major contributing factor during this incident."

## Installed at the customer

### Fits when
- definition | Microsoft (Downs, Kittel, Salvatori, Vladimirskiy). Tenancy models for a multitenant solution. Azure Architecture Center. 2025. Hosting and management models | https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenancy-models | "The tenant deploys and operates the solution from artifacts that you provide."
- definition | Microsoft (Downs, Kittel, Salvatori, Vladimirskiy). Tenancy models for a multitenant solution. Azure Architecture Center. 2025. Hosting and management models | https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenancy-models | "Disconnected environments or requirements that prohibit provider access."
- case | Sourcegraph. Why Sourcegraph switched from cloud SaaS to on-premises, self-hosted software. 2019 | https://sourcegraph.com/blog/from-saas-to-on-premises | "they didn't want to push their private code base to an external software provider, no matter how many benefits we would provide them."

### Costs
- definition | Microsoft (Downs, Kittel, Salvatori, Vladimirskiy). Tenancy models for a multitenant solution. Azure Architecture Center. 2025. Hosting and management models | https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenancy-models | "Customer-hosted and hybrid deployments reduce your control over the runtime environment."
- definition | Microsoft (Downs, Kittel, Salvatori, Vladimirskiy). Tenancy models for a multitenant solution. Azure Architecture Center. 2025. Hosting and management models | https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenancy-models | "Define how long tenants can defer updates, how many versions you support, and how you detect unsupported configuration drift."
- case | Lago. Why building a self-hosted SaaS is a headache (and how we make it easier). 2025 | https://getlago.com/blog/self-hosted-saas | "But with self-hosted customers, we have zero visibility."
- case | Lago. Why building a self-hosted SaaS is a headache (and how we make it easier). 2025 | https://getlago.com/blog/self-hosted-saas | "When customers manually self-serve updates, it means they control which version they’re on."

### Goes wrong when
- definition | Microsoft (Downs, Kittel, Salvatori, Vladimirskiy). Tenancy models for a multitenant solution. Azure Architecture Center. 2025. Design for supportability | https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenancy-models | "Design these models so that you can diagnose problems without requiring unrestricted access."
- case | Sourcegraph. Why Sourcegraph switched from cloud SaaS to on-premises, self-hosted software. 2019 | https://sourcegraph.com/blog/from-saas-to-on-premises | "One of the challenges of dealing with customer hosted software is that the debugging process requires access to their error logs, alerts, local configuration, deployment environment, and more."

## One copy per organisation

### Fits when
- definition | Microsoft (Downs, Kittel, Salvatori, Vladimirskiy). Tenancy models for a multitenant solution. Azure Architecture Center. 2025 | https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenancy-models | "if you expect that your business will have only a few customers, you might want to consider using single-tenant resources that are dedicated to each customer."
- definition | Microsoft (Downs, Kittel, Salvatori, Vladimirskiy). Tenancy models for a multitenant solution. Azure Architecture Center. 2025 | https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenancy-models | "Also, if your customers' isolation requirements are high, a single-tenant infrastructure approach might be appropriate even though it's more costly."
- definition | Microsoft (Downs, Kittel, Salvatori, Vladimirskiy). Tenancy models for a multitenant solution. Azure Architecture Center. 2025 | https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenancy-models | "When you deploy infrastructure that's dedicated to one tenant, you might be able to adapt the configuration for the resources to that specific tenant's requirements."
- definition | Microsoft (Downs, Kittel, Salvatori, Vladimirskiy). Tenancy models for a multitenant solution. Azure Architecture Center. 2025. Automated single-tenant deployments | https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenancy-models | "Updates and changes can be rolled out progressively across tenants, which reduces the likelihood of a system-wide outage."
- case | Mattermost (Joram Wilander). Building a SaaS Architecture with a Single Tenant Application. 2022 | https://mattermost.com/blog/building-a-saas-architecture-with-a-single-tenant-application | "Improved data isolation between customers."
- case | Mattermost (Joram Wilander). Building a SaaS Architecture with a Single Tenant Application. 2022 | https://mattermost.com/blog/building-a-saas-architecture-with-a-single-tenant-application | "Ability to roll out new changes more slowly across all the different deployments to test new changes that are not just limited to features."

### Costs
- definition | Microsoft (Downs, Kittel, Salvatori, Vladimirskiy). Tenancy models for a multitenant solution. Azure Architecture Center. 2025. Automated single-tenant deployments | https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenancy-models | "If a single tenant requires a specific infrastructure cost, 100 tenants probably require 100 times that cost."
- definition | Microsoft (Downs, Kittel, Salvatori, Vladimirskiy). Tenancy models for a multitenant solution. Azure Architecture Center. 2025. Automated single-tenant deployments | https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenancy-models | "Also, ongoing maintenance, like applying new configuration or software updates, can be time consuming."
- case | Mattermost (Joram Wilander). Building a SaaS Architecture with a Single Tenant Application. 2022 | https://mattermost.com/blog/building-a-saas-architecture-with-a-single-tenant-application | "Rolling upgrading thousands of workspaces and deployments."
- case | Mattermost (Joram Wilander). Building a SaaS Architecture with a Single Tenant Application. 2022 | https://mattermost.com/blog/building-a-saas-architecture-with-a-single-tenant-application | "Driving costs per workspace low enough to be economical."

### Goes wrong when
- definition | Microsoft (Downs, Kittel, Salvatori, Vladimirskiy). Tenancy models for a multitenant solution. Azure Architecture Center. 2025. Automated single-tenant deployments | https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenancy-models | "Consider automating your operational processes, and consider applying changes progressively through your environments."
- definition | Microsoft. Multitenant SaaS database tenancy patterns (Azure SQL Database). 2025. Summary table, standalone app, operational complexity | https://learn.microsoft.com/en-us/azure/azure-sql/database/saas-tenancy-app-design-patterns | "Low-High. Individually simple, complex at scale."
- case | Mattermost (Joram Wilander). Building a SaaS Architecture with a Single Tenant Application. 2022 | https://mattermost.com/blog/building-a-saas-architecture-with-a-single-tenant-application | "Addressed by clever installation group management and automation."

## Shared copy, tenant column

### Fits when
- definition | Microsoft. Multitenant SaaS database tenancy patterns (Azure SQL Database). 2025. E. Multitenant app with multitenant databases | https://learn.microsoft.com/en-us/azure/azure-sql/database/saas-tenancy-app-design-patterns | "In general, multitenant databases have the lowest per-tenant cost."
- definition | Microsoft. Multitenant SaaS database tenancy patterns (Azure SQL Database). 2025. G. Multitenant app with sharded multitenant databases | https://learn.microsoft.com/en-us/azure/azure-sql/database/saas-tenancy-app-design-patterns | "Multitenant databases are advantageous when there are a large number of relatively inactive tenants."
- definition | Microsoft (Downs, Kittel, Salvatori, Vladimirskiy). Tenancy models for a multitenant solution. Azure Architecture Center. 2025. Fully multitenant deployments | https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenancy-models | "You can simplify maintenance by using a single deployment because you only have to update one set of resources."
- case | Salesforce. Platform Multitenant Architecture. Salesforce Architects. Undated web page | https://architect.salesforce.com/fundamentals/platform-multitenant-architecture | "A single shared multitenant database with a single schema that stores tenant-specific metadata and data."
- case | Salesforce. Platform Multitenant Architecture. Salesforce Architects. Undated web page | https://architect.salesforce.com/fundamentals/platform-multitenant-architecture | "And every org-specific record in shared database tables has an OrgID."

### Costs
- definition | Microsoft. Multitenant SaaS database tenancy patterns (Azure SQL Database). 2025. E. Multitenant app with multitenant databases | https://learn.microsoft.com/en-us/azure/azure-sql/database/saas-tenancy-app-design-patterns | "The schema of a multitenant database must have one or more tenant identifier columns so that the data from any given tenant can be selectively retrieved."
- definition | Microsoft. Multitenant SaaS database tenancy patterns (Azure SQL Database). 2025. E. Multitenant app with multitenant databases | https://learn.microsoft.com/en-us/azure/azure-sql/database/saas-tenancy-app-design-patterns | "During development, ensure that queries never expose data from more than one tenant."
- definition | Microsoft (Downs, Kittel, Salvatori, Vladimirskiy). Tenancy models for a multitenant solution. Azure Architecture Center. 2025 | https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenancy-models | "be sure to test your solution to verify that one tenant's data isn't accidentally leaked to another"
- case | Vanta. Root Cause Analysis (RCA) of Product Bug (Inc-868). 2025 | https://www.vanta.com/resources/rca-inc-868 | "The code change removed a domain ID filter applied during these API calls, which the team believed wasn’t needed since Vanta was passing a globally unique resource ID."
- case | Vanta. Root Cause Analysis (RCA) of Product Bug (Inc-868). 2025 | https://www.vanta.com/resources/rca-inc-868 | "We have added a suite of tests verifying domain isolation when our applications query, add, update, or delete data from third-party integrations."
- case | Lago. Why building a self-hosted SaaS is a headache (and how we make it easier). 2025 | https://getlago.com/blog/self-hosted-saas | "We recently added organization_id to every table."

## Shared application, separate data

### Fits when
- definition | Microsoft. Multitenant SaaS database tenancy patterns (Azure SQL Database). 2025. D. Multitenant app with database-per-tenant | https://learn.microsoft.com/en-us/azure/azure-sql/database/saas-tenancy-app-design-patterns | "Like the standalone app pattern, the use of single-tenant databases gives strong tenant isolation."
- definition | Microsoft. Multitenant SaaS database tenancy patterns (Azure SQL Database). 2025. D. Multitenant app with database-per-tenant | https://learn.microsoft.com/en-us/azure/azure-sql/database/saas-tenancy-app-design-patterns | "This restore has no impact on other tenants, which confirms that management operations are at the finely granular level of each individual tenant."
- definition | Microsoft. Multitenant SaaS database tenancy patterns (Azure SQL Database). 2025. D. Multitenant app with database-per-tenant | https://learn.microsoft.com/en-us/azure/azure-sql/database/saas-tenancy-app-design-patterns | "Azure SQL Database has many management features designed to manage large numbers of databases at scale, such as well over 100,000 databases."
- case | Atlassian. Migrating the Jira Database Platform to AWS Aurora. 2025 | https://www.atlassian.com/blog/atlassian-engineering/migrating-jira-database-platform-to-aws-aurora | "One database per tenant is an uncommon architecture, and we’ve opted for it in order to maximize isolation, scalability, and operational control at Atlassian’s massive scale."
- case | Atlassian. Migrating the Jira Database Platform to AWS Aurora. 2025 | https://www.atlassian.com/blog/atlassian-engineering/migrating-jira-database-platform-to-aws-aurora | "It makes it much easier to ensure that data from one tenant cannot accidentally or maliciously be accessed by another"

### Costs
- definition | Microsoft. Multitenant SaaS database tenancy patterns (Azure SQL Database). 2025. D. Multitenant app with database-per-tenant | https://learn.microsoft.com/en-us/azure/azure-sql/database/saas-tenancy-app-design-patterns | "A new database is provisioned for each new tenant."
- definition | Microsoft. Multitenant SaaS database tenancy patterns (Azure SQL Database). 2025. D. Multitenant app with database-per-tenant | https://learn.microsoft.com/en-us/azure/azure-sql/database/saas-tenancy-app-design-patterns | "The application vendor must design procedures to carefully manage schema customizations at scale."
- case | Atlassian. Migrating the Jira Database Platform to AWS Aurora. 2025 | https://www.atlassian.com/blog/atlassian-engineering/migrating-jira-database-platform-to-aws-aurora | "each with their own unique connection endpoint and credentials."

### Goes wrong when
- definition | Microsoft. Multitenant SaaS database tenancy patterns (Azure SQL Database). 2025. D. Multitenant app with database-per-tenant | https://learn.microsoft.com/en-us/azure/azure-sql/database/saas-tenancy-app-design-patterns | "This type of index management customization would be impractical at the database-per-tenant scale if this huge management task had to be done manually."
- case | Atlassian. Migrating the Jira Database Platform to AWS Aurora. 2025 | https://www.atlassian.com/blog/atlassian-engineering/migrating-jira-database-platform-to-aws-aurora | "our clusters host up to about 4,000 databases each, with each database representing a unique Jira tenant."
- case | Atlassian. Migrating the Jira Database Platform to AWS Aurora. 2025 | https://www.atlassian.com/blog/atlassian-engineering/migrating-jira-database-platform-to-aws-aurora | "The more files one had, the longer the process would take, and the higher the likelihood of hitting this startup timeout threshold."
