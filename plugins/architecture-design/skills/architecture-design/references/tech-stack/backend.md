# Tech stack: the backend language and framework

Read `../tech-stack.md` first. Checked: 2026-12-26. A line marked *(judgement)* has no published source.

**Do not choose by "models write X best".** The order changes with the test: Go is last for all 11 models [in one](https://arxiv.org/html/2606.12344), and best for one of the models [in another](https://arxiv.org/html/2608.09802v1). What separates the languages is how many mistakes the checks stop, and what one round of edit and check costs.

**Compiling is not proof.** When Anthropic moved an API from Python to Rust, mostly with an agent, a version that passed about 98 % of its tests matched [only about a quarter of the production inputs](https://anthropic.com/research/migrating-api-to-rust).

## Order of the decision *(judgement)*

1. **Does something force it?** A machine-learning library means Python. An existing Java estate means Java or Kotlin. Types shared with the screens mean TypeScript. A library of your own in one language weighs towards that language.
2. **Nothing forces it, and the part is a network service, a gateway or a command-line tool:** Go.
3. **A race, a missing value or memory use would cost more than build time and disk:** Rust.
4. **The interface and the screens change together, in one product:** TypeScript.

## Go

- **Fits when:** the code mostly waits for the network and the database; many agents work side by side.
- **For an agent:** one set of tools, one usual style, little hidden behaviour, a build cache [shared by all working copies](https://pkg.go.dev/cmd/go), and a promise that [version 1 code keeps compiling](https://go.dev/doc/go1compat).
- **Costs:** a nil value and an incomplete `switch` compile. Linters find part of it.
- **Goes wrong when:** the rules need types that allow only valid states, or a very large live memory meets a strict time limit: Discord [moved one such service to Rust](https://discord.com/blog/why-discord-is-switching-from-go-to-rust) in 2020, on an old Go runtime.
- **Framework:** the standard `net/http`, with chi for routes.

## Rust

- **Fits when:** a race or a missing value is expensive, input is hostile, or memory and processor time are measured limits.
- **For an agent:** the compiler refuses the most, and says why. "Hard to learn" does not count here.
- **Costs:** rebuild time and disk. 55 % of those asked wait [over ten seconds for a rebuild](https://blog.rust-lang.org/2025/09/10/rust-compiler-performance-survey-2025-results) of their most troublesome project. Working copies do not share build results: a common cache [is a goal, not a feature](https://goals.rust-lang.org/2026/cargo-cross-workspace-cache.html). Plan the disk for each agent.
- **Goes wrong when:** many agents build a large workspace on one machine, or the service is small and only reads and writes records.
- **Framework:** axum. It is before 1.0, with a breaking version about once a year.

## TypeScript (Node)

- **Fits when:** one product has its screens and its interface in one language, and the work is waiting, not computing.
- **For an agent:** one set of types from the database to the screen. Version 7 removed most of the wait for type checks.
- **Costs:** types disappear when the code runs, so every input needs a schema (zod). There is no built-in command that checks everything.
- **Goes wrong when:** heavy computing blocks all other requests, or the program must be installed without Node: OpenAI [moved its command-line tool to Rust](https://github.com/openai/codex/discussions/1174) for reasons like these.
- **Framework:** Fastify, or Hono: little hidden behaviour. NestJS adds injection and decorators.
- **Watch:** Node runs `.ts` files [without checking the types](https://nodejs.org/api/typescript.html).

## Python

- **Fits when:** the libraries for models or data exist only there; scripts and glue.
- **For an agent:** the libraries, no build step, and much public code.
- **Costs:** types are optional, and an outdated call fails only when it runs. The project must make its own single check command.
- **Goes wrong when:** request volume meets heavy computing, or a large codebase has no strict types.
- **Framework:** FastAPI, with its minor version pinned: it is before 1.0 and [a minor version may break](https://fastapi.tiangolo.com/deployment/versions/). Django when its administration pages and ORM are wanted.

## Java and Kotlin

- **Fits when:** a JVM estate or its integrations exist; a large system that lives long. Kotlin adds null checks by the compiler.
- **For an agent:** strong types and the best-known architecture test tool, ArchUnit.
- **Costs:** Spring decides much at start-up, from what is on the classpath. The source does not show it: give the agent the `--debug` start, which [prints what was configured](https://docs.spring.io/spring-boot/reference/using/auto-configuration.html). A `@Transactional` method called from its own class [runs without a transaction and without an error](https://docs.spring.io/spring-framework/reference/data-access/transaction/declarative/annotations.html).
- **Goes wrong when:** the containers are small and short-lived, or a Kotlin project moves to the newest compiler before its lint and security tools follow.
- **Framework:** Spring Boot; Ktor for Kotlin without a Spring estate.

## Checks

| Row | TypeScript | Python | Go | Rust | Java | Kotlin |
| --- | --- | --- | --- | --- | --- | --- |
| Format | Biome, Prettier | ruff | gofmt | rustfmt | Spotless | ktlint |
| Lint | ESLint with typescript-eslint, or Oxlint | ruff | golangci-lint | clippy | Error Prone, PMD | detekt |
| Types | `tsc`, strict | pyright, mypy or ty, strict | compiler | compiler | compiler with NullAway | compiler |
| Static analysis, security | CodeQL, Semgrep | CodeQL, Semgrep, bandit | CodeQL, Semgrep, gosec | CodeQL, Semgrep (fewer rules) | CodeQL, Semgrep, SpotBugs | CodeQL, Semgrep |
| **Architecture rules** | dependency-cruiser, eslint-plugin-boundaries | import-linter, tach | depguard, go-arch-lint, `internal/` | one crate for each layer | **ArchUnit**, Spring Modulith | Konsist, ArchUnit |
| Dead code | knip | vulture | deadcode | compiler, cargo-machete | PMD | detekt |
| Copied code | jscpd | jscpd | jscpd | jscpd | PMD CPD | PMD CPD |
| Vulnerable dependencies | npm audit, osv-scanner | pip-audit | govulncheck | cargo-deny | dependency-check | dependency-check |
| Unit tests, coverage | Vitest | pytest, coverage.py | `go test -cover` | nextest, cargo-llvm-cov | JUnit, JaCoCo | Kotest, Kover |
| Random input | fast-check | Hypothesis | rapid, `go test -fuzz` | proptest, cargo-fuzz | jazzer | kotest-property |
| Mutation tests | Stryker | mutmut | gremlins (before 1.0) | cargo-mutants | PIT | **none maintained and open** |
| Concurrency errors | **none found** | **none found** | `go test -race` | compiler, for data races; loom | jcstress, Lincheck | Lincheck |
| Queries checked at build time | pgtyped, Kysely | sqlc (beta) | sqlc | SQLx | jOOQ | SQLDelight, jOOQ |
| Contract from code, or code from contract | openapi-typescript | FastAPI | oapi-codegen, huma | utoipa | springdoc | springdoc |

- **Rust has no mature match for ArchUnit.** The compiler enforces rules between crates, not between modules of one crate. cargo-pup does, and needs a fixed nightly compiler.
- **Kotlin tools trail the compiler.** On the date above, stable detekt was built for Kotlin 2.0, and CodeQL listed Kotlin only up to 2.4, with 2.5 released. An upgrade on release day can remove a check without a message.
- **TypeScript 7 and typescript-eslint:** support was experimental. Oxlint [covers 60 of the 62](https://oxc.rs/docs/guide/usage/linter/type-aware.html) rules that need types.
- **Do not add jqwik** (Java) to a repository where agents work. Its own guide says that it [is not meant for AI agents](https://jqwik.net/docs/current/user-guide.html), and it prints text aimed at them.

## Ways around the checks, and what no check finds

| Language | Forbid or count | Not found by any standard check: cover it with tests |
| --- | --- | --- |
| TypeScript | `any`, `as`, `!`, `@ts-ignore` | Wrong data from outside; what a function throws; two async steps in the wrong order |
| Python | `Any`, `# type: ignore`, `cast` | Untyped libraries, attributes made at run time, races |
| Go | `any`, `_ =` on an error, `//nolint` | Nil; races that the tests do not run |
| Rust | `unwrap`, `expect`, `unsafe`, `#[allow]` | Deadlocks; panics; blocking calls inside async code |
| Java | `null`, unchecked casts, `@SuppressWarnings` | Wiring decided at start-up; data races |
| Kotlin | `!!`, `lateinit`, `@Suppress` | Null from Java code without annotations; races |

## One command

Go, Rust, and a configured Gradle or Maven build come with one command that checks nearly everything. **For Python and TypeScript the first task of a new repository is to write that script:** format, lint, types, architecture rules and fast tests, stopping at the first failure. Without it an agent can leave out a check and not notice.
