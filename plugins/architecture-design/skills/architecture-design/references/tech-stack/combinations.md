# Tech stack: which choices force or exclude another

Read `../tech-stack.md` first. Check the set you are about to recommend against these rules (step 5). The reader does not have them, so say what a rule requires, not its number. Rules 1 to 6, 8, 11 and 12 rest on sources in the files of the layers. The others are judgement.

| # | If you choose | Then |
| --- | --- | --- |
| 1 | Shared types (tRPC) | The backend and every client are TypeScript, in one repository, released together |
| 2 | gRPC | HTTP/2 all the way, a balancer that spreads calls and not connections, and another way in for browsers |
| 3 | Connect | Protobuf in the build. Check first that the library for your language is stable |
| 4 | GraphQL | Reads are batched in the data layer, access is checked in the business rules and not at the route, and queries have a cost limit |
| 5 | Server-Sent Events or WebSocket | Hosting that keeps a connection open for as long as needed. Read the provider's time limit |
| 6 | A single-page application on a backend in another language | An OpenAPI or Protobuf contract, and a client generated from it |
| 7 | A full-stack framework when a backend already exists | One of the two owns the business rules. Name it, or both will |
| 8 | SQLite | One application server. Several copies, or serverless hosting, exclude it |
| 9 | Serverless hosting with PostgreSQL | A connection pool in front of the database, because each running copy opens its own connections |
| 10 | A second store (cache, search, vectors, analytics) | A named owner of the truth, a way to rebuild the copy, and a limit on how old it may be |
| 11 | Jobs in the database | Short transactions, and long reports on a copy |
| 12 | Rust or a large JVM build, with many agents on one machine | Disk and memory planned for each working copy, and a build cache that they may share safely |
| 13 | Two backend languages | A contract between them that both generate code from, and the full table of checks for each |
| 14 | A new major version, less than about six months old | The migration page in the agent instructions, and the version pinned. Check that lint, types and security tools support it before you upgrade |
| 15 | MCP beside an API | Both call the same core functions. Neither holds a rule of its own |

## Three plain sets *(judgement)*

Starting points, not recommendations: each must still pass the steps.

| Product | Set |
| --- | --- |
| A business application for a team, where one action changes many parts of the screen | TypeScript on both sides, React with Vite, OpenAPI or shared types, PostgreSQL with its jobs inside |
| A network service or gateway | Go, OpenAPI for outside callers, PostgreSQL through sqlc |
| Forms and lists on data that Python code produces, one page or piece at a time | Python with FastAPI or Django, pages rendered by the server with htmx, PostgreSQL |
