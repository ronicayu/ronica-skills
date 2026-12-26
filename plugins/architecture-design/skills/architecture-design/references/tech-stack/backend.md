# Tech stack: the backend language and framework

Read `../tech-stack.md` first. Checked: 2026-12-26. A line marked *(judgement)* has no published source.

**Do not choose by "models write X best".** The order changes with the test: Go is last for all 11 models [in one](https://arxiv.org/html/2606.12344), and ahead of Python, Java, TypeScript and Rust for one model [in another](https://arxiv.org/html/2608.09802v1). What separates the languages is how many mistakes the checks stop, and what one round of edit and check costs.

**Compiling is not proof.** When Anthropic moved an API from Python to Rust, mostly with an agent, a version that passed about 98 % of its tests matched [only about a quarter of the production inputs](https://anthropic.com/research/migrating-api-to-rust).

## Order of the decision *(judgement)*

1. **Does something force it?** A machine-learning library means Python. An existing Java estate means Java or Kotlin, and an existing .NET, PHP or Ruby system means staying there: this file has no facts on those, so fill in the list of `../tech-stack.md`, step 3, yourself. Types shared with the screens mean TypeScript. A library of your own in one language weighs towards that language.
2. **Nothing forces it, and the part is a network service, a gateway or a command-line tool:** Go.
3. **Memory use, hostile input, or a mistake that a compiler can refuse (a missing value, a forgotten case, two threads on one memory) would cost more than build time and disk:** Rust, also for a network service.
4. **The interface and the screens change together, in one product:** TypeScript.

**"No mistake with money" does not by itself mean Rust.** A repeated call, two requests that spend one balance, and a crash between two steps are races in the database and the network. No compiler finds them. Unique keys, transactions and tests that repeat, overlap and interrupt do, in every language.

## Go

- **Fits when:** the code mostly waits for the network and the database; many agents work side by side.
- **For an agent:** one set of tools, one usual style, little hidden behaviour, a build cache that shares dependencies between working copies, and your own packages too when built with `-trimpath` ([Go source](https://github.com/golang/go/blob/master/src/cmd/go/internal/work/exec.go)), and a promise that [version 1 code keeps compiling](https://go.dev/doc/go1compat).
- **Costs:** a nil value and an incomplete `switch` compile. golangci-lint's `exhaustive` finds the `switch`; NilAway finds part of the nil values, with false alarms.
- **Goes wrong when:** the rules need types that allow only valid states, or a very large live memory meets a strict time limit: Discord [moved one such service to Rust](https://discord.com/blog/why-discord-is-switching-from-go-to-rust) in 2020, on an old Go runtime.
- **Framework:** the standard `net/http`, with chi for routes *(judgement)*.

## Rust

- **Fits when:** a race or a missing value is expensive, input is hostile, or memory and processor time are measured limits.
- **For an agent:** of the six, its compiler refuses the most kinds of mistake *(judgement)*, and says why. "Hard to learn" does not count here.
- **Costs:** rebuild time and disk. 55 % of those asked wait [over ten seconds for a rebuild](https://blog.rust-lang.org/2025/09/10/rust-compiler-performance-survey-2025-results) of their most troublesome project. Cargo does not share build results between working copies; that [is a goal, not a feature](https://goals.rust-lang.org/2026/cargo-cross-workspace-cache.html). [sccache](https://github.com/mozilla/sccache) can share library crates between git worktrees, with limits. Plan the disk for each agent.
- **Goes wrong when:** many agents build a large workspace on one machine, or the service is small and only reads and writes records.
- **Framework:** axum *(judgement)*. It is before 1.0; its last breaking version was in January 2025.

## TypeScript (Node)

- **Fits when:** one product has its screens and its interface in one language, and the work is waiting, not computing.
- **For an agent:** one set of types from the database to the screen. Version 7 removed most of the wait for type checks.
- **Costs:** types disappear when the code runs, so every input needs a schema (zod). There is no built-in command that checks everything.
- **Goes wrong when:** heavy computing blocks all other requests, or the program must be installed without Node: OpenAI [moved its command-line tool to Rust](https://github.com/openai/codex/discussions/1174) for reasons like these.
- **Framework:** Fastify: little hidden behaviour *(judgement)*. Hono is similar, but version 5 (2026-12-08) is weeks old and [breaks older code](https://github.com/honojs/hono/blob/main/docs/MIGRATION.md). NestJS adds injection and decorators.
- **Watch:** Node runs `.ts` files [without checking the types](https://nodejs.org/api/typescript.html).

## Python

- **Fits when:** the libraries for models or data exist only there; scripts and glue.
- **For an agent:** the libraries, no build step, and much public code.
- **Costs:** types are optional, and an outdated call fails only when it runs. The project must make its own single check command.
- **Goes wrong when:** request volume meets heavy computing, or a large codebase has no strict types.
- **Framework:** FastAPI *(judgement)*, with its minor version pinned: it is before 1.0 and [a minor version may break](https://fastapi.tiangolo.com/deployment/versions/). Django when its administration pages and ORM are wanted.

## Java and Kotlin

- **Fits when:** a JVM estate or its integrations exist; a large system that lives long. Kotlin adds null checks by the compiler.
- **For an agent:** strong types and the best-known architecture test tool, ArchUnit.
- **Costs:** Spring decides much at start-up, from what is on the classpath. The source does not show it: give the agent the `--debug` start, which [prints what was configured](https://docs.spring.io/spring-boot/reference/using/auto-configuration.html). A `@Transactional` method called from its own class [runs without a transaction and without an error](https://docs.spring.io/spring-framework/reference/data-access/transaction/declarative/annotations.html).
- **Goes wrong when:** the containers are small and short-lived, or a Kotlin project moves to the newest compiler before its lint and security tools follow.
- **Framework:** Spring Boot; Ktor for Kotlin without a Spring estate *(judgement)*.

## Small or large framework

In [one controlled test](https://arxiv.org/html/2605.06445), weaker models did best with small frameworks (Express, Koa, Flask: 64 to 70 % of checks passed) and worst with Django, FastAPI and Hono (25 to 37 %). For the two strongest models that order was gone. So it matters when cheaper models write much of the code.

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
| Secrets in the code | gitleaks | gitleaks | gitleaks | gitleaks | gitleaks | gitleaks |
| Vulnerable dependencies | npm audit, osv-scanner | pip-audit | govulncheck | cargo-deny | dependency-check | dependency-check |
| Unit tests, coverage | Vitest | pytest, coverage.py | `go test -cover` | nextest, cargo-llvm-cov | JUnit, JaCoCo | Kotest, Kover |
| Random input | fast-check | Hypothesis | rapid, `go test -fuzz` | proptest, cargo-fuzz | jazzer | kotest-property |
| Mutation tests | Stryker | mutmut | gremlins (before 1.0) | cargo-mutants | PIT | mutflow (young) |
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

**The first task of a new repository is to write one script that runs every fast check:** format, lint, types, architecture rules and fast tests, stopping at the first failure. Without it an agent can leave out a check and not notice. Go and Rust need fewer tools in it; Python and TypeScript need the most. A Gradle or Maven build can hold it as `check` or `verify`.
