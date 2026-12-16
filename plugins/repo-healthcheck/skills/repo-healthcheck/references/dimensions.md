# Dimensions and level rules

`scripts/score.py` applies these rules to `detect.json`, `hotspots.json` and `ghfacts.json` (and tier 1 results when they exist) and writes `score.json`. The model does not set tier 0 levels by hand. It may override a level only with an `override_reason` that cites evidence the script cannot see; the report shows every override.

Each rule has an id (`tests.2`, `ci.3a`). `score.json` names the rule that set each level, so two runs on the same repository give the same levels and a rerun's ↑ ↓ reflects the repository, not the model.

## Terms

- **Blocking CI row**: a CI row for the tool, in a job that runs on pull requests (`pull_request` true, or `"push-default"` for CI systems that build every branch), and not `non_blocking`. A pre-commit hook alone is not blocking; `pre-commit run` in CI is.
- **The subproject's languages**: rows count only when their `language` is one of the subproject's languages, or `shared`.
- **Partial**: the guardrail covers some of what it should (some test suites, some languages, some ecosystems). A partial guardrail gets the lower level and a `partial: {covered, total, missing}` field; the report says "CI runs 2 of 4 test suites".
- **Unknown**: the fact that decides the level is not visible (a GitHub setting without admin access, a tier 1 count that did not run). Status `unknown`, level null, `needs`: what would decide it. Unknown is never scored as 0.
- **Profile** (from detect, hotspots, ghfacts): `solo` (one active author in 12 months), `team`; `public`, `private`, `unknown`; `application` or `library` (a library publishes a package and has no deploy target; a repo of standard-library scripts is `scripts`); `documents` when `detect.py` says so (`documents.profile`): the repository holds 5 or more document files, under 300 lines of code, and nothing that makes it a code project. A documents repository has its own rules: see "Guardrails of a documents repository".

## Guardrails (levels 0–3)

### lint (lint and format)
- `lint.0`: no linter config, script or CI row for any of the subproject's languages.
- `lint.1`: configured (config, package script, hook), but no blocking CI row. Partial when some languages have a linter and others none.
- `lint.2`: a blocking CI row runs the linter for every language of the subproject.
- `lint.3`: `lint.2`, a formatter check runs in blocking CI, suppressions are under 2 per 1,000 lines, and the tier 1 count is zero errors. Without the tier 1 count: level 2, `needs: tier 1 lint count`.

### types
- Python and TypeScript:
  - `types.0`: no mypy/pyright config; TypeScript files and no `tsconfig.json`.
  - `types.1`: configured, no blocking CI row (a bundler build does not check types).
  - `types.2`: blocking CI runs mypy, pyright or `tsc --noEmit` (or a build script that runs `tsc`).
  - `types.3`: `types.2` with a strictness fact (mypy strict or `disallow_untyped_defs`, pyright strict, tsconfig `strict`) and a tier 1 count of zero; without the count, level 2 with `needs`.
- Rust, Go, Java, Kotlin:
  - `types.1c`: no CI job builds the code.
  - `types.2c`: CI builds it (any blocking build or test row).
  - `types.3c`: warnings fail the build in CI: clippy `-D warnings` or `RUSTFLAGS=-Dwarnings`, `-Werror`, `allWarningsAsErrors`, `go vet` as a blocking row.

### static (security analysis)
- `static.0`: none of semgrep, CodeQL, SonarQube, bandit, gosec, SpotBugs, Error Prone, cargo-deny.
- `static.1`: configured, not blocking in CI.
- `static.2`: blocking in CI (a CodeQL workflow on pull requests, or GitHub default setup reported by ghfacts).
- `static.3`: `static.2` and ghfacts shows no open high or critical code-scanning alert; alerts not visible → level 2, `needs`.

### secrets
- `secrets.2g`: ghfacts shows secret scanning and push protection on.
- `secrets.2`: gitleaks or trufflehog is a blocking CI row (or `pre-commit run` in CI runs it).
- `secrets.1`: configured locally only.
- `secrets.3`: push protection on, and a scanner in blocking CI.
- No local scanner and the GitHub setting not visible → unknown. No local scanner and the setting visibly off → `secrets.0`.

### tests
- `tests.0`: no test files.
- `tests.1`: test files, no blocking CI row that runs them.
- `tests.1p` (partial): CI runs some test suites and not others. A suite is a folder of test files under one subproject or workspace member; a CI command covers a suite when it runs the whole subproject (`pytest`, `npm test`, `cargo test --workspace`, `go test ./...`, `mvn test`) or names the suite's path or member. List the suites CI misses, hottest first.
- `tests.2`: blocking CI runs every suite.
- `tests.3`: `tests.2`, and on the default branch ghfacts shows a pass rate of 90% or more over the last 50 completed runs and a re-run rate of 10% or less; or a tier 1 run passed in under 10 minutes. Neither available → level 2, `needs`.

### coverage
- `coverage.0`: no coverage config, flag or CI step.
- `coverage.1`: configured, not measured in blocking CI.
- `coverage.2`: blocking CI measures it.
- `coverage.3`: a threshold fails the build (`fail_under`, `--cov-fail-under`, jacoco rules, kover `minBound`, vitest `thresholds`, jest `coverageThreshold`) or a Codecov patch target.

### ci
- `ci.0`: no CI config.
- `ci.1`: CI exists, nothing runs on pull requests.
- `ci.2`: pull requests run the tests (`tests` at 1p or above).
- `ci.3`: `ci.2`, lint also runs, and ghfacts shows required status checks on the default branch (`ci.3a`). Protection not visible → level 2, `needs`. A `solo` repository reaches 3 without required checks when the default branch pass rate is 90% or more (`ci.3s`).

### ci_speed (how long a pull request waits for CI; layer 6, weight 6)
With coding agents, pull requests arrive in parallel and merge one by one, each after it catches up with the default branch and waits for CI again, so throughput is about 1 / CI time.
- Wall time of a pull request: from ghfacts `pr_ci`, the last `--runs` runs of the `pull_request` event grouped by head SHA. Only first attempts (`attempt` 1) that succeeded count. A run is skipped, and tallied in `pr_ci.skipped`, when it is a rerun (`reruns`), when it did not succeed (`not_success`: a run GitHub closed hours later, a cancelled run, a failure) or when it was created more than 10 minutes after the first run of its SHA (`late`: a later label or reopen). A SHA's wall time is the newest `updatedAt` minus the oldest `createdAt` over its counted runs (workflows run in parallel). `pr_ci` holds the number of SHAs, `counted` runs, `skipped`, the median, the p90 (nearest rank) and the slowest job of the run of the SHA nearest the median; the row's facts say what was counted and skipped.
- Constants in `score.py`: `CI_SPEED_LEVEL2_S` = 600, `CI_SPEED_LEVEL1_S` = 1800, `CI_SPEED_P90_S` = 1200.
- `ci_speed.na`: no CI (`ci.0`).
- Unknown: no `pr_ci` wall time (no ghfacts, or `shas` 0). The median of the default-branch runs (`runs.overall.median_duration_s`) stands in and the summary says so (this never gives level 3: it has no p90). With neither: status `unknown`, `needs`: ghfacts pull request runs.
- `ci_speed.0`: median over 30 minutes (1,800 s).
- `ci_speed.1`: median over 10 minutes (600 s) and at most 30 minutes.
- `ci_speed.2`: median at most 10 minutes.
- `ci_speed.3`: `ci_speed.2`, and p90 at most 20 minutes (1,200 s).
- The summary gives the median, the p90 and the slowest job, for example "Median 29 min, p90 96 min; slowest job agentic-team (40 min).".
- Facts of a CI file (`detect.json` `ci.files[].speed`, lists of `{line, evidence}`, plus `job` where the entry sits in a named job): `cache` (actions/cache, a setup-node|python|go|java step with `cache:` other than false, setup-go v4 or later unless `cache: false`, setup-uv with `enable-cache`, setup-ruby with `bundler-cache`, setup-gradle and gradle-build-action unless `cache-disabled`, `cache-dependency-path`, Swatinem/rust-cache, GitLab `cache:`, CircleCI save_cache/restore_cache), `cancel_in_progress` (GitHub `cancel-in-progress: true` or any `${{ }}` expression, GitLab `interruptible: true`), `affected_only` (`paths` or `paths-ignore` under a `pull_request` trigger, dorny/paths-filter, tj-actions/changed-files, `nx affected`, `turbo --filter` with `[` or `...`, GitLab `rules: changes:`), `test_parallel` (in one machine: `pytest -n` or `--numprocesses`, pytest-xdist (`-p no:xdist` is not), `cargo nextest`), `shard` (over several machines: `--shard`, a `strategy.matrix`, GitLab `parallel` or CircleCI `parallelism` in a job that runs tests), `merge_group` (the workflow triggers on `merge_group`).
- ghfacts `branch_protection` also gives `merge_queue_depth` and `merge_queue_group` (the queue rule's parameters, null when not known), `strict_up_to_date` (classic `required_status_checks.strict`, or a ruleset `required_status_checks` rule with `strict_required_status_checks_policy`) and `merge_queue` (a ruleset rule of type `merge_queue`), each true, false or null.

Merge queue throughput. When `merge_queue` is true and the default-branch pass rate is known, the summary and the facts give E, the merges per CI cycle: with depth k (`merge_queue_depth`, the rule's `max_entries_to_build`; 5 and marked "assumed" when ghfacts does not give it) and p = 1 − pass rate, E = (1−p)·(1−(1−p)^k)/p, and E = k when p is 0, rounded to one decimal (k = 10, p = 0.1 gives 5.9). The estimate is left out when the pass rate is unknown. ghfacts also records `merge_queue_group` (`max_entries_to_merge`). The queue does not remove textual conflicts: a pull request that conflicts with the entries ahead of it is ejected, so contention (layer 1) is still the limit.

Lever gaps, effort `enforce` (except `queue-failures`) (a configuration change, ×1.5). All but the first appear when the level is under 3 or unknown, and only when detect gave `speed` facts:

| Gap | When |
|---|---|
| `ci_speed:.:serial-merge` | `strict_up_to_date` is true and `merge_queue` is not true: every pull request must catch up and rerun CI before it merges, so merges are serial and each one waits a full CI run. A merge queue tests queued pull requests in parallel, on top of each other, so up to its depth merges per CI run. Priority ×2. Appears at any level, because it limits throughput even when CI is fast. |
| `ci_speed:.:queue-failures` | `merge_queue` is true and the default-branch failure rate p (1 minus `runs.overall.pass_rate`, rounded to 3 decimals) is 0.10 or more. p comes from the `merge_group` runs (ghfacts `merge_group`, first attempts that ended in a verdict; one more `run list --event merge_group` call, made only when a queue exists); without them it is the default branch's failure rate, and the text and facts say so. Each failure in the queue rebuilds every entry behind it. The text gives p, the depth, E and the workflow with the lowest pass rate, and says to fix the flaky or failing tests first. Effort `add`. Appears at any level. |
| `ci_speed:.:no-cache` | No CI file that runs tests has a `cache` entry, and the repository has a lockfile or a dependency that needs an install. |
| `ci_speed:.:no-cancel` | No workflow that runs on pull requests has `cancel_in_progress`. |
| `ci_speed:.:no-affected` | 2 or more subprojects or workspace members, and no `affected_only` entry. |
| `ci_speed:.:no-test-parallel` | Slowest job known and matched (workflow path from ghfacts plus job name, equal to a CI job id or starting with it and a space and `(`): the gap fires when that job is a test job (its name matches test, pytest, spec, unit, e2e or integration, or its CI job runs a test tool) and has no `shard` entry of its own. A matrix in another job does not count. A `test_parallel` entry does not count: it stays on one machine. Text: split the slowest job over several jobs. Slowest job unknown, or not matched (the facts say so): the gap fires when no CI file has a `test_parallel` or `shard` entry, and a test row exists. |

The gap texts name the slowest job when it is known.

### setup
- Lockfile rule by profile: `application` needs a lockfile per ecosystem; `library` and `scripts` do not, and the summary says so.
- `setup.0`: none of: lockfile (when needed), toolchain pin, task entry (Makefile, justfile, package scripts, Taskfile, tox/nox, a script CI or the README runs).
- `setup.1`: one or two of the three.
- `setup.2`: all three.
- `setup.3`: `setup.2`, and CI installs from the lockfile (a locked-install fact), or a devcontainer exists.

### deps
- `deps.0`: no lockfile and no update bot.
- `deps.1`: lockfile, no bot and no audit in CI.
- `deps.1p` (partial): a bot that misses an ecosystem present in the repo (GitHub Actions counts when workflows exist).
- `deps.2`: a bot covering every ecosystem, or an audit as a blocking CI row.
- `deps.3`: `deps.2`, and every lockfile changed in the last 90 days (lockfile age), or a tier 1 audit run in this session (`security_runs`, dimension `deps`) with no high and no critical finding.

### docs
- `docs.0`: no README.
- `docs.1`: a README with no development command a reader can run, or one or more README commands that do not exist (`docs.commands[].check == "missing"`). A wrong command ranks above a missing one: list each.
- `docs.2`: the README gives commands to install, run and test, and every checkable command exists.
- `docs.3`: `docs.2` and a CONTRIBUTING file or a development section that also gives the lint command.

### agents (agent instructions state the stack and point to the decisions)
- Facts: `agent_docs`. The agent instructions are `AGENTS.md`, `CLAUDE.md`, `.claude/CLAUDE.md`, `CLAUDE.local.md` and every `.claude/rules/**/*.md` at the root (these exact names; in a scan of a subfolder also `AGENTS.md`, `CLAUDE.md` and `CLAUDE.local.md` of the folders above it), and the repository files these import with `@path`, up to 4 hops deep (as Claude Code does; at most 50 files); each has `kind` (`agents`, `claude`, `local`, `rule`, `import`), `hops`, `lines`, `chars`, `counts` and `last_commit`. A git-ignored `CLAUDE.local.md` is not in the repository file list and is not read. A rule file with valid `paths:` front matter is scoped: Claude Code loads it only for matching files, so it and the files only it imports have `counts` false and give no stack heading, language or decisions pointer. An unscoped rule counts. An import is resolved from the folder of the importing file only, as Claude Code does (`@AGENTS.md` in `.claude/CLAUDE.md` is `.claude/AGENTS.md`). It counts as a file only with a known file extension (md, mdx, txt, rst, adoc, json, yaml, yml, toml, py, ts, js, sh and similar), or as a path of 3 parts or more, or one that starts with `~/`, `/`, `./` or `../`. `@"x"` (quoted), `@alice`, `@pytest.fixture`, `@app.route`, `@types/node`, `@scope/pkg` and an `@` inside a word or in code are not imports. A file that is a symbolic link to a file already read (`CLAUDE.md` linked to `AGENTS.md`) is read once and counts as loading it. A file with a NUL byte is skipped. A rule's front matter may hold block scalars (`key: >`) and indented continuation lines. Fenced code blocks, HTML comments and lines of more than 2,000 characters are not read. Scored once for the repository.
- Stack heading (`stack.heading`): a heading of at most 60 characters (`# Title`, a line over `===` or `---`, or a line that is one bold phrase) that says "Tech stack", "Technology stack", "Technical stack", "技术栈" or "技术选型", or starts with "Stack" or "Technologies" followed by nothing, "and", "&", ",", "/" or ":" ("Stack and tools", not "Stack traces").
- Languages (`stack.languages_named`, `languages_missing`): the primary languages (20% or more of the source lines) that the prose names or does not name. Prose only: a name in a code block, in inline code (`python -m pytest`) or in a comment does not count. Names: Python, TypeScript, JavaScript or Node.js, Rust, Java, Kotlin, golang, and "Go" with a capital where it is not the verb ("Go to docs/") and not part of "No-Go" or "No/Go".
- Decisions pointer (`decisions.pointers[]`): a path written as inline code, a Markdown link target, an `@import` or in plain prose that names a place for architecture decisions: a folder or document named `adr`, `adrs`, `decisions`, `architecture-decisions` or `architecture` at any depth (also `ARCHITECTURE.md`, `docs/architecture*`), or `design` at the top level or directly under `docs/` or `doc/` (`design/…`, `docs/design/…`, `DESIGN.md`, `docs/design.md`; not `src/design/tokens.ts`). A file counts only as a document (`.md`, `.mdx`, `.rst`, `.adoc`, `.txt` or no extension): `app/decisions/models.py` and `design/logo.svg` are not pointers. Nothing in a skipped folder (`node_modules`, `.repo-healthcheck`) and no URL is a pointer.
- `exists`: the target is a file or folder of the repository (a folder on disk counts, also when it is empty or git-ignored); the comparison is exact. A target that does not exist is a wrong pointer only when it is written as inline code, a link target or an `@import`, and its first folder exists in the repository or it is a bare file name such as `ARCHITECTURE.md` (`feature/architecture`, a branch name, is not a pointer when there is no `feature/` folder). A path in plain prose (a word with a `/` in it, without the punctuation around it) counts only when it exists, so it is never a wrong pointer.
- Known false alarm: an instruction that names a place in order to forbid it ("Do not create `ARCHITECTURE.md`") reads as a wrong pointer. Dismiss the gap `agents:.:dangling-pointer:<target>` with `score.py decide`.
- `agents.na`: the subprojects hold under 300 lines of code in the supported languages, source and test lines together (a subproject beyond detect's cap counts with its source lines only): status `not_applicable`, summary says why, no gap. A documents repository (it may hold a helper script) needs no tech stack or decisions pointer; with the `documents` profile the summary is "Documents repository.". A code repository under the 3,000 lines of `arch.na` is still scored. Checked first, before unknown.
- Unknown: a `detect.json` without `agent_docs`.
- `agents.0`: no `AGENTS.md` or `CLAUDE.md`. Gap `agents:.:agents.0`.
- `agents.1`: instructions exist, but the tech stack is not stated (stated: a stack heading, or every primary language named in prose, at least one; gap `agents:.:agents.1:stack`), or no pointer to the architecture decisions (gap `agents:.:agents.1:decisions`; its text says to create an ADR folder when the repository has neither one nor an architecture doc), or one or more pointers whose target does not exist (one gap `agents:.:dangling-pointer:<target>` per target; a target over 60 characters is cut and ends in a hash). A wrong pointer ranks above a missing one: list each.
- `agents.2`: the stack is stated, at least one decisions pointer exists, and every pointer's target exists.
- `agents.3`: `agents.2`, every primary language is named, and an instruction file changed in the last 12 months (365 days). When no file is that recent: if a file has no commit date (no git, not committed), level 2 with `needs` naming it and no gap; if every file has a date, level 2 and the gap `agents:.:agents.2`.
- Claude Code loading gaps. They show how the files are loaded; **none of them changes the agents level**. They are listed only when instruction files exist. All have effort `enforce` (x1.5) except `long-file` (`add`). Each can be dismissed with `score.py decide <gap id> --dismiss --reason "..."`.
  - `agents:.:agents-md-not-loaded`: `AGENTS.md` and a Claude file (`CLAUDE.md`, `.claude/CLAUDE.md`, `CLAUDE.local.md`) both exist, and no file Claude loads imports `AGENTS.md` (also through another file). Claude Code reads `CLAUDE.md`, not `AGENTS.md`. Fix: a line `@AGENTS.md` in `CLAUDE.md`. `CLAUDE.md` or `.claude/CLAUDE.md` that is a symbolic link to `AGENTS.md` counts as loading it. Known false alarm: a team that uses only tools that read `AGENTS.md` and keeps a stub `CLAUDE.md` on purpose.
  - `agents:.:broken-import:<target>`: an `@path` import of a repository file that does not exist (a missing file is silently dropped by Claude Code). Known false alarm: an import of a file that a setup step generates.
  - `agents:.:external-import:<target>`: an import of `~/...` or an absolute path. Teammates and CI do not have that file. Counts for a `team` profile only; in a `solo` repository it is listed under `not_applicable`. The `~/` target is written `home/...` in the id.
  - `agents:.:rule-frontmatter:<file>`: the front matter of a rule file is not valid for Claude Code (not closed, a line that is not `key: value`, empty `paths`, an unbalanced quote or bracket, an unquoted glob that starts with `*`). The rule then loads for every file instead of the scoped files. Known false alarm: a front matter key this check does not know that uses other YAML syntax.
  - `agents:.:long-file:<file>`: an instruction file (not an imported file) of over 200 lines, or any loaded file of over 40,000 characters. Long instructions are followed less well. Known false alarm: a generated or reference file that is long on purpose.
  - `agents:.:local-committed`: `CLAUDE.local.md` is tracked by git. It holds personal instructions; add it to `.gitignore`.
  - `agents:.:stale-path:<target>`: an instruction file writes a path as inline code (not in a fence), its first folder exists, and the target does not (at most 20, from the first 2,000 code spans). It is flagged only when its last part has a file extension or it ends with `/`; a target that is the start of an existing path (`docs/02` for `docs/02-x.md`) and a target in a sentence that says no, not, never, don't, do not or without before it are skipped. A place for architecture decisions is a pointer with its own gap `dangling-pointer`, never a stale path. Known false alarm: a path the agent is told to create, or a generated one.
  - `agents:.:unenforced:<tool>`: an instruction file names a lint, format, type, static, secrets, dead-code or architecture tool (in prose or as code; a name that is also an English word, such as `black`, and a name of several words written with a space, such as "import linter", count only as code; a sentence that says no, not, never, don't, do not or without before the name does not count; only tools of a language the repository has, or shared tools; imported files do not count), and no blocking CI row runs it (a tool that rides on a host tool uses the host) and no Claude hook in `.claude/settings.json` runs it (a hook that runs a script is followed; `$CLAUDE_PROJECT_DIR` is the repository root). The advice is to enforce the tool and then delete the sentence. Known false alarm: an instruction that tells the agent not to use the tool, or a tool that a pre-commit hook runs.
- `agents:.:unnamed-languages`: a stack heading exists and a primary language is not named (one gap, listing them; at level 1 or 2).

### arch (architecture written down and enforced)
- Facts: `architecture_docs[]` (`ARCHITECTURE.md` at the root or in `docs/`, `docs/architecture*`, and a README section headed "Architecture"), each with `last_commit`. ADRs and C4 models do not count; and rule tools in the `arch` category (ArchUnit, Spring Modulith, Konsist, import-linter, tach, pytestarch, dependency-cruiser, eslint-plugin-boundaries, Nx module boundaries, depguard, go-arch-lint).
- `arch.na`: profile `scripts`, or a subproject under 3,000 source lines: status `not_applicable`, summary says why.
- `arch.0`: no architecture doc and no rule tool.
- `arch.1`: an architecture doc exists, or a rule tool is configured but not run by blocking CI.
- `arch.2`: architecture rules run in blocking CI. A CLI tool (`lint-imports`, `tach check`, `depcruise`, `go-arch-lint`) needs its own blocking row. A tool that runs inside the tests (ArchUnit, Spring Modulith, Konsist, pytestarch) counts when CI runs the suite that holds its tests. A linter plugin (eslint-plugin-boundaries, Nx module boundaries, depguard) counts when its host linter has a blocking row. Rust: a Cargo workspace of two or more member crates counts, because the compiler rejects a dependency the manifest does not declare.
- `arch.3`: `arch.2`, and an architecture doc changed in the last 12 months.

### deadcode (dead code; layer 2)
- Facts: the rows of the `deadcode` category: vulture (Python), knip (TypeScript and JavaScript), cargo-machete and cargo-udeps (Rust), deadcode (Go). Java and Kotlin have no well-known tool: they are left out of "every language" of the rules below, and a subproject whose languages are all Java or Kotlin is `deadcode.na` ("No well-known dead-code tool for ...").
- `deadcode.na`: profile `scripts`, or a subproject under 3,000 source lines (the `arch.na` rule).
- `deadcode.0`: no dead-code tool for any of the subproject's languages.
- `deadcode.1`: configured (config, package script, hook), but no blocking CI row. Effort `enforce`.
- `deadcode.2`: a blocking CI row for some of the subproject's languages. Partial: `missing` lists the others. Effort `enforce` when a missing language already has a configured tool, else `add`.
- `deadcode.3`: a blocking CI row for every language that has a tool.

### testdepth (test depth; layer 3)
- Facts: `test_techniques[]` of each subproject, `{technique, tool, file, line, how}` with `technique` property, fuzz, snapshot, contract or mutation. They come from dependency names in the manifests, read only in their dependency places (pyproject `[project] dependencies`, `[project.optional-dependencies]`, `[dependency-groups]`, the poetry, uv and pdm tables, setup.cfg `install_requires` and `extras_require`, Pipfile packages, tox `deps`; a keyword, a pytest path or a script name is not read) (`pyproject.toml`, requirements files, `package.json`, `Cargo.toml`, `go.mod`, Maven and Gradle files), config files, folders and test files:
  - property: hypothesis, fast-check, proptest, quickcheck, jqwik, kotest-property, gopter, rapid.
  - fuzz: atheris, cargo-fuzz (`libfuzzer-sys` or `cargo-fuzz = true` in `fuzz/Cargo.toml`; the technique belongs to the crate above `fuzz/`), a Go `func Fuzz...(f *testing.F)` in a `_test.go` file, jazzer, `@jazzer.js/*`.
  - snapshot: syrupy, pytest-snapshot, snapshottest, insta, approvaltests, `__snapshots__/` folders, `toMatchSnapshot`, `toMatchInlineSnapshot` and `toMatchFileSnapshot` in JavaScript or TypeScript tests, Go `testdata/*.golden`.
  - contract: pact (pact-python, `@pact-foundation/*`, pact_consumer, `au.com.dius.pact`, pact-go).
  - mutation: mutmut, cosmic-ray, Stryker (`@stryker-mutator/*`, `stryker.conf.*`), cargo-mutants (`.cargo/mutants.toml`), PIT (pitest), gremlins, go-mutesting. The mutation tools are rows of the `mutation` category, so CI rows say whether a run exists.
- A dependency is read where a manifest lists it as a dependency: a name inside a description or a comment is not one.
- `testdepth.na`: as `deadcode.na`.
- `testdepth.0`: no technique.
- `testdepth.1`: a technique is present, but not in a suite that blocking CI runs; or only mutation testing is present. The file of a technique is in the deepest suite whose folder holds it; a manifest or config file counts as in every suite of the subproject.
- `testdepth.2`: a property, fuzz, snapshot or contract technique is in a suite that blocking CI runs.
- `testdepth.3`: `testdepth.2`, and a mutation tool runs in any CI row of the subproject's languages (a scheduled workflow counts; it need not block pull requests).

### evals (layer 6)
- Applies only to a subproject that depends on an LLM SDK (`llm_sdks[]`): Python anthropic, openai, google-genai, google-generativeai, litellm, mistralai, cohere, `langchain*`, `llama-index*`; npm `@anthropic-ai/sdk`, `openai`, `@google/genai`, `ai`, `@ai-sdk/*`, `langchain`, `@langchain/*`; Go anthropic-sdk-go, go-openai, openai-go; Rust async-openai; Java and Kotlin `com.anthropic`, `com.openai`. `langchain-openai` is a LangChain package, not the OpenAI SDK.
- Facts: `evals[]` of detect, `{tool, file, line, how, subproject, folder?}`: promptfoo (`promptfooconfig.*` or the dependency), inspect_ai, deepeval, ragas, braintrust and autoevals, OpenAI evals (the `evals` dependency), and a folder named `evals/` or `eval/` that holds files, at the top or directly under a subproject folder. langsmith is out of scope. Evidence at the top of the repository applies to every subproject; evidence in another subproject does not.
- A CI row runs an eval fact when it is a row of the same tool (`promptfoo eval`, `inspect eval`, `deepeval test run`, `braintrust eval`), or, for a folder, a script row of a file inside it (`python evals/run.py`) or any row whose command names the folder (`pytest evals/`).
- `evals.na`: no LLM SDK dependency ("No LLM SDK dependency."), no gap.
- `evals.0`: an SDK and no evidence. A CI row of an eval tool (category `evals`, such as `npx promptfoo eval -c x.yaml`) is evidence by itself, and it is the CI row that runs it.
- `evals.1`: evidence, no CI row runs it.
- `evals.2`: a CI row runs it, but not on pull requests (a scheduled run counts).
- `evals.3`: a blocking CI row runs it on pull requests.

## Guardrails of a documents repository

A PRD repository or a handbook is not asked for unit tests or a tech stack. It is asked for a Markdown or prose linter and for links that work. These rules apply when the profile is `documents`; the rule ids and the gap ids keep their scheme. The rows of the documents tools carry the language `markdown` in `detect.json` (config rows in every subproject's `categories`, pre-commit rows, CI rows). In a code repository they are recorded as facts only: no rule reads them, a link checker is not security analysis, and nothing in a code repository's levels, gaps or report changes.

### The profile
`detect.py` decides once and `score.py` reads the decision (`detect.json` `documents`: `{files, code_lines, profile, why_not[]}`). `profile` is true when all of these hold; `why_not` lists the ones that do not:
- **5 or more document files** (`files`): `.md`, `.mdx`, `.markdown`, `.rst`, `.adoc`, skipped folders left out. Not counted, because every code repository has them: anything under `.github/`, and `CHANGELOG`, `CHANGES`, `HISTORY`, `LICENSE` (also `LICENCE`, `LICENSE-MIT`), `COPYING`, `NOTICE`, `CONTRIBUTING`, `SECURITY` and `CODE_OF_CONDUCT` files.
- **Under 300 lines of code** (`code_lines`), in any language: the six supported languages with their tests, and the files of every other source extension (Terraform `.tf` `.tfvars` `.hcl`, shell `.sh` `.bash` `.zsh`, `.ps1`, `.sql`, `.lua`, `.dart`, `.r`, `.m`, `.pl`, `.ex` `.exs`, `.erl`, `.hs`, `.clj`, `.groovy`, `.scala`, `.swift`, `.php`, `.rb`, `.cs`, `.c` `.h` `.cc` `.cpp` `.cxx` `.hpp`, `.vue`, `.svelte`), plus `Dockerfile` and `Makefile` by name. Generated and vendored files are left out. YAML, JSON, TOML and XML are data and are not counted. Counting stops at 300, so `code_lines` of 300 means "300 or more".
- **No test files** of a supported language.
- **No manifest of a code project**: one that publishes a package (detect's `publishable`: a `package.json` with a name and no `"private": true`, a `pyproject.toml` with `[project]` and `[build-system]`), one of a compiled language (`Cargo.toml`, `go.mod`, `go.work`, `pom.xml`, `build.gradle`), or one that declares a command (`bin` in `package.json`, `[project.scripts]` in `pyproject.toml`). A private `package.json` of a docs site and a `requirements.txt` for MkDocs are not such manifests.
- **No tool for code**: no config, hook or CI row of a tool of a supported language (ruff, ESLint, `tsc`, pytest, `go vet`). Prettier does not count: it formats Markdown. Shared tools (semgrep, gitleaks, pre-commit) do not count.

A repository that fails one of these keeps the rules of a code repository, exactly as before this profile existed.

On the first run after the profile became `documents` or stopped being it, `changes` compares nothing: every row is `new`, no gap is listed as closed or still open, and `changes.profile_changed` holds `{before, after}`. The rows and gap ids of the two profiles mean different things.

### lint (Markdown and prose)
- One row for the repository (subproject `.`). Tools: markdownlint (markdownlint-cli, markdownlint-cli2), remark-lint, Vale, textlint, doc8 and rstcheck for reStructuredText; the spelling tools cspell, typos and codespell; and the formatters mdformat and Prettier, where a CI run counts as blocking only as a check (`mdformat --check`, `prettier --check`), not when it rewrites.
- What does not count: a remark config that names no lint plugin (one with only `remark-validate-links` is a link check); `vale sync` and the `vale-sync` hook (they download style packages); a run that rewrites files (`typos -w`, `codespell -w`, `mdformat` without `--check`, `prettier --write`) is recorded with `writes` and is not blocking.
- `lint.0`: none of them has a config, a package script, a hook or a CI row. Gap `lint:.:lint.0:markdown`.
- `lint.1`: configured or run, but no blocking CI row (`remark` without `--frail` or `-f` never fails: not blocking). Gap `lint:.:lint.1:markdown`.
- `lint.2`: a blocking CI row runs one of them. Gap `lint:.:lint.2:markdown` until the tier 1 count is zero.
- `lint.3`: `lint.2` and the tier 1 count `lint:.` is zero errors. Without the count: level 2, `needs: tier 1 lint count`. The formatter and suppression conditions of a code repository do not apply.

### static (links inside the repository)
- Scope: references to files inside the repository. External URLs are out of scope and not scored.
- Facts: `doc_links` `{files_scanned, files_skipped, links_checked, lines_skipped, broken_count, broken[], truncated}`, which `detect.py` makes at tier 0 without the network. It reads the `.md`, `.mdx` and `.markdown` files, the housekeeping files included (reStructuredText and AsciiDoc links are not scanned).
- A link is an inline link or image target (`[text](target)`) or a reference definition (`[id]: target`, alone on its line or followed by a quoted title; `[note]: see below` is none), outside fenced code, indented code, inline code and HTML comments. The `[` starts the line or follows a character that is not an ASCII letter, digit or `_`: `array[i](x)` is no link. A target outside `<>` holds no space: `[a](my file.md)` is no link. Indented code is a line indented by four spaces or a tab after a blank line and outside a list; the continuation of a list item is indented the same way and is read as prose.
- In scope: relative targets and targets that start with `/` (from the top of the repository), after `#fragment`, `?query` and the title are cut and the path is percent-decoded. Not counted: a URL scheme (`http:`, `mailto:`, `tel:`), `//host`, a bare `#fragment`, a template placeholder (`{{ }}`, `{% %}`, `${ }`, `< >`).
- Broken: the target is not a file or a folder of the repository, with the exact spelling. A folder counts as existing; a target that ends in `/` must be a folder. A target whose last part has no extension also exists when `<target>.md` or `<target>.mdx` does (the route of a docs site; `<target>/index.md` is covered by the folder). A listed file reached through a symlinked folder inside the repository exists; a symlink that leaves the repository is not followed; a path that climbs out of the repository, or has more than 64 parts, is broken and never looked up. A git-ignored file is no file of the repository. Fragments are not checked: heading slugs differ by renderer.
- Not read, and then `truncated` is true so the scan does not count as complete: a line of more than 2,000 characters that holds `](` or starts a reference definition (`lines_skipped`), and a file that is not UTF-8 text, such as UTF-16 (`files_skipped`). Caps, which also set `truncated`: 2,000 files, 1 MB of one file, 16 MB in all, 100,000 links, 50 listed entries.
- Limits: links written as HTML (`<a href>`, `<img src>`) are not read. A backslash is not a path separator. A root-relative link is read from the top of the repository, also when a site serves the files from a subfolder: such a link can be right and still be listed (dismiss `static:.:broken-links` then, or write the link relative).
- Tools: a link checker that covers references inside the repository: lychee (`lychee --offline` is enough; also as `docker run lycheeverse/lychee`; `lychee --dump` only prints the links and does not count), markdown-link-check, remark-validate-links (a remark plugin: it counts as blocking when a blocking CI row runs `remark --frail`), linkinator, linkcheckmd, htmltest, muffet, `sphinx-build -W` or `sphinx-build -b linkcheck`, `mkdocs build --strict` or `-s` (or a top-level `strict: true` line in `mkdocs.yml`; the words in a comment or under another key do not count).
- `static.0`: no link checker. Gap `static:.:static.0:links`.
- `static.1`: configured or run, but no blocking CI row. Gap `static:.:static.1:links`.
- `static.2`: a blocking CI row runs it.
- `static.3`: `static.2`, and `doc_links` scanned at least one file, found no broken link and is not `truncated`. Without that fact (an older `detect.json`, no Markdown file, a cap, a skipped line or file): level 2 with `needs`, and no gap.
- Broken links raise their own gap at any level: `static:.:broken-links` (no count in the id), with the count in its text and the first five as facts (`path:line (target does not exist)`; a path or target with characters beyond letters, digits and `._/-~#?%=&+@:,` and the space is written as a JSON string, and cut at 80 characters). It is a quick fix (effort `enforce`), so it ranks above the gap that adds the tool, as a wrong README command ranks above a missing one. No file scanned or no `doc_links`: no such gap.

### ci
- `ci.0` and `ci.1` (nothing runs on pull requests) as in a code repository.
- `ci.1`: CI runs on pull requests, but the Markdown lint is not blocking there (`lint` under 2). The Markdown lint stands where the tests stand in a code repository. Gap `ci:.:ci.1:markdown-lint`.
- `ci.2`: the Markdown lint blocks on pull requests; the link check does not (`static` under 2; gap `ci:.:ci.2:links`), or it does and the checks are not required (gap `ci:.:ci.2`, as in a code repository).
- `ci.3`: both block, and ghfacts shows required status checks (`ci.3a`), or the repository is `solo` and the default branch pass rate is 90% or more (`ci.3s`). Protection not visible → level 2, `needs`.

### tests, coverage, types, arch, agents, deadcode, testdepth, evals
- Not applicable: rule `<dimension>.na`, summary "Documents repository.", no gap. A helper script in the repository changes nothing. No hotspot gap asks for tests.

### setup, deps, docs
- Without a manifest (no subproject manifest and no requirements file: nothing is installed or built): not applicable, rule `<dimension>.na`, summary "Documents repository without a manifest.", no gap. `docs` still asks for a README (`docs.0`): the gap `docs:.:docs.0:documents` asks for one that says what the documents are and where to start, not for install, run and test commands.
- With a manifest (`package.json` of a Docusaurus site, MkDocs with a requirements file): the rules of a code repository.

### Gap ids
A gap whose rule means something else in a documents repository carries a detail in its id (`:markdown`, `:links`, `:markdown-lint`, `:documents`, as listed above), so a dismissal made under one profile does not silence a different piece of advice under the other.

### secrets, hotspots, ci_health
- As in a code repository. Security analysis (semgrep, CodeQL) is not scored in a documents repository: `static` is the link check there.

## Signals (no level)

### hotspots
From `hotspots.json`: the top files by commits × indent complexity, their size, authors and top-author share; co-change pairs; size buckets; files over 1,000 lines. `score.py` joins each hotspot with its guardrails: is it under a test suite CI runs, its suppressions, whether its language has a blocking linter. A hotspot with no CI-run tests, or with a top-author share of 0.9 or more in a `team` repository, becomes a gap.

### ci_health
From ghfacts: default-branch pass rate, median duration, re-run rate, last failure, per workflow; median time to merge and the share of PRs merged with no review (`team` only). `pr_ci` (the wall time of a pull request's CI) feeds `ci_speed`. These feed `tests.3`, `ci.3s` and gaps (a pass rate under 80% is a gap of its own: a red main teaches people to ignore CI).

### contention (layer 1, weight 5; no level)
Which files most changes edit, so that parallel pull requests conflict. Measured on one repository over 60 days: `.claude-plugin/marketplace.json` changed in 109 of 122 commits on main (mostly version bumps), a 13,600-line `run.py` in 61, a changelog in 27.
- Facts (`hotspots.json` `contention`, from git only): the window is `--contention-days` (90). A change is one commit of the first-parent history of HEAD, counted back from the committer date of HEAD (not the clock, so the output does not change from day to day); the root commit is not a change; a merge commit is read against its first parent; a commit that touches more than 50 files (a bulk edit) is skipped. Every tracked file counts, not only source files. `{window_days, changes, min_changes: 20, files[]}`. With fewer than 20 changes `files` is empty and `note` says why (and says so when the clone is shallow). `files` holds up to 15 files with a share of 0.10 or more, most changed first, then by path: `{path, changes, share, kind, additive_share, version_only_share, union_merge}`.
- `additive_share`: the share of changes that only add lines. `version_only_share`: the share whose changed lines are all version lines (`"version": "…"`, `version = "…"`, `__version__ = "…"`, `<version>…</version>`, a bare semver in a `VERSION` file). `union_merge`: `.gitattributes` gives the file `merge=union`.
- `kind`, the first that applies: `version` (`version_only_share` of 0.6 or more), `changelog` (CHANGELOG, CHANGES, HISTORY or NEWS, any extension), `lockfile` (the names `detect.py` knows), `generated` (`detect.py`'s generated rule, or `linguist-generated`), `registry` (`index.ts|js|tsx|mjs`, `__init__.py`, `mod.rs`, `lib.rs`, a name that holds routes, urls, registry or events, a JSON, YAML or TOML file that is not a package manifest; a file under `.github`, a CI file and a tool config file such as `.eslintrc*`, `tsconfig*.json`, `*.config.*` or `.pre-commit-config.yaml` are `other`), `large_module` (a source file, a test file too, of 1,000 non-blank lines or more), `docs` (`.md`, `.rst`, `.adoc`), `other`.
- Gaps: every listed file with a share of 0.30 or more and at least 10 changes gets `contention:.:<kind>:<target_slug(path)>` (layer 1, weight 5, ×2 at a share of 0.6 or more). Shares are compared on whole numbers. Advice by kind:
  - `version`: bump versions when releasing, not in each pull request (changesets, release-please, semantic-release, or a version computed in CI). Effort `add`.
  - `changelog`: one fragment file per change (changesets, towncrier, scriv, changie), joined at release. Effort `add`.
  - `registry`: let the code find its entries (a glob or an import scan), or keep one file per entry. Effort `add`.
  - `generated`: generate the file in CI and do not commit it, or give it a merge driver. Effort `add`.
  - `large_module`: split the file along its co-change clusters; the co-change pairs from hotspots are named when they exist. Effort `large` (×0.7).
  - `docs`: split the file per area, or generate the part that every change edits. Effort `add`.
  - `lockfile` and `other`: no gap; they show in the signal only.
- Additive files: when `additive_share` is 0.8 or more and `union_merge` is not set, for any kind except `lockfile` and `generated`, and never for a JSON, YAML, TOML or XML file (structured formats break under union merge), the gap adds "Changes only add lines: `merge=union` in .gitattributes removes most conflicts until the file is split." and its effort becomes `enforce`.
- `score.json` copies the signal to `contention`; the report prints at most 8 rows under layer 1.

### security_freshness
One entry per security dimension that has a tool configured (static, secrets, deps; nothing configured → no entry, the gap covers it): tools, last data date and its source, age. The last data is the newest of the last completed run of a workflow that holds a CI row of the dimension's tool, the newest code scanning analysis (static) and a tier 1 security run; a lockfile commit is not audit data. It is stale when older than 30 days or when no date is visible ("no run date visible"); GitHub secret scanning or push protection on makes secrets continuous, never stale. It sets no level. A stale entry makes the skill offer to re-run the configured security tools.

### assurance (formal methods, runtime, hermetic builds; layers 4 to 6)
`detect.json` `assurance` is `{formal[], runtime[], hermetic[]}` of items `{kind, tool, file, line}`. `score.json` copies it with the layer of each group: formal 4, runtime 5, hermetic 6. It sets no level and no gap; the report lists it in one short section.
- formal: `*.tla` (TLA+; `ci: true` when a CI file runs TLC: `tla2tools.jar`, `tlc2.TLC` or the word TLC), Lean (`lakefile.lean`, `lakefile.toml`, `lean-toolchain`), Coq or Rocq (`_CoqProject`, `_RocqProject`, a `dune-project` that uses coq), Alloy `*.als`, Dafny `*.dfy`, z3 (z3-solver, the z3 crate), crosshair, icontract, deal, Kani (`#[kani::proof]`), prusti, creusot, loom, shuttle.
- runtime: OpenTelemetry (any `opentelemetry` package), a Prometheus client, the Sentry SDK, feature flags (LaunchDarkly, Unleash, Flagsmith, OpenFeature, GrowthBook), deterministic simulation (madsim, turmoil, Antithesis).
- hermetic: `flake.nix`, `shell.nix`, `default.nix`, `MODULE.bazel`, `WORKSPACE`, `WORKSPACE.bazel`, `devbox.json` and a `.devcontainer/` folder, at the top.

## Tier 2 reviews (no level)

- `review`: one reader with four lenses: structure (boundaries, layering, cycles, god modules), error handling (swallowed errors, broad catches, missing context, unbounded retries, secrets in logs), shape (layer 1 of the report: types that allow states the domain forbids, shallow pass-through modules, two APIs for one job, a stateful core with no model and no property tests) and instructions (agent instruction files, at most 8,000 characters: text that repeats the code, procedures that belong in a skill, area-specific text that belongs in a path-scoped rule, contradictions, vague rules). Its recommendations may set `layer`; shape ones use 1.
- `testquality`: do the tests of the top hotspots check behaviour; mocks, missing edge cases, flaky patterns; also mock-heavy suites with no integration or end-to-end test over a hotspot flow.

Each finding cites `path:line`. See `tier2-prompts.md`.

## Layers

Each dimension, gap and assurance item has a `layer` in `score.json`; the report groups the scorecard under the layer names and prints a layer on every recommendation. Names: 1 Codebase shape, 2 Static analysis, 3 Testing, 4 Formal methods, 5 Runtime, 6 Feedback loop, 7 Agent judgment.

| Layer | Holds |
| --- | --- |
| 1 | Tier 2 `shape` findings and the `contention` signal; no dimension, no level. Shown only when the `review` found some shape findings or `contention` lists a file. |
| 2 | lint, types, static, secrets, deadcode, arch |
| 3 | tests, coverage, testdepth, the hotspot gaps |
| 4 | assurance: formal (shown only when found) |
| 5 | assurance: runtime (shown only when found) |
| 6 | ci, ci_speed, setup, deps, evals, ci_health, assurance: hermetic |
| 7 | docs, agents |

An empty layer is not printed. A recommendation from a tier 2 finding (`extra:<slug>`) may set `layer` (1–7). Gaps of equal priority rank the lower layer first, then the dimension order, then the id.

## Gaps and ranking

`score.py` turns every level under 3, every partial and every hotspot gap into a gap with a stable `id` (`<dimension>:<subproject>:<rule or slug>`), the facts that caused it, and a `priority`:

1. Weight by dimension: tests 10, ci 9, lint 7, types 6, ci_speed 6, secrets 6 (public) or 3 (private), contention 5, coverage 4, setup 4, deps 4, evals 4, static 3, docs 3, agents 3, arch 3, deadcode 3, testdepth 3.
2. Times the hotspot factor: 2 when the gap covers one of the top 5 hotspots (a missing suite that holds a hotspot, a hotspot's language without a linter), 1.5 for the top 15, 1 otherwise.
3. Times the effort factor: 1.5 when an existing tool only needs to move into CI or block (enforce, not add) or a written command, pointer or link only needs correcting, 1 otherwise, 0.7 for a large change.
3a. Times 2 for `ci_speed:.:serial-merge` and for a `contention` gap with a share of 0.6 or more.
4. Times 0 when the profile makes the advice moot (required reviews in a `solo` repo, a lockfile for a `library`), and the gap is listed under "Not applicable" instead.
5. A gap whose id is `dismissed` in `.repo-healthcheck/decisions.json` drops out of the ranking and appears once, collapsed, with its reason.

The model writes recommendations for the top gaps in this order. It may reorder only with a reason in the recommendation.
