# repo-healthcheck

Points at an existing repository (code, or documents such as PRDs or a handbook) and answers
"how do we make this better?".
It measures the repository's engineering guardrails and code health, then writes
a Markdown report with ranked recommendations and prints a short summary.
It reports and recommends; it changes no project file.

Run it with `/repo-healthcheck` (optionally a path or the dimensions to check). It
never starts on its own: Claude does not invoke it from a plain question.

Renamed from `repo-health` in 0.2.0: uninstall `repo-health@ronica-skills`, install
`repo-healthcheck@ronica-skills`, and rename an existing `.repo-health/` output folder to
`.repo-healthcheck/` to keep its decisions and history.

0.3.0 adds the `agents` dimension. A `score-*.json` written by 0.2.0 has no `agents` row, so the
first rerun shows the row as new.

0.3.0 also adds the `documents` profile. A repository with 5 or more document files (`.md`,
`.mdx`, `.markdown`, `.rst`, `.adoc`), under 300 lines of code in any language and no sign of a
code project (tests, a published or compiled package, a tool for code), such as a PRD repository
or a handbook, is no longer asked for unit tests, a type checker or a tech stack. It is asked for
a Markdown or prose linter (`lint`) and for links between its files that work (`static`):
`detect.py` checks the in-repository links itself, without the network, and lists the broken
ones. See "A documents repository" below. On the first rerun of a repository whose profile
changed to `documents`, the report says so, marks every row as new and lists no gap as closed:
the old rows and gaps meant other things.

0.3.0 removes the translations from the scripts. `score.json` has no `summary_zh` any more, and
`render.py` holds English only. A report in another language is produced by the model: it sets
`lang` in the findings file, asks `render.py <findings> --strings` for the English strings the
report will print (headings, labels, dimension names, the summaries of `score.json`), and puts
its translations into the findings file as `"text": {"<English string>": "<translation>"}`.
`render.py` uses a translation when there is one and English otherwise; an unknown key or a
translation that drops a `%s` is a warning, never an error. This works for any language.

0.4.0 adds the dimensions `deadcode`, `testdepth` and `evals`, the assurance signal, the seven
layers, and checks of how Claude Code loads the agent instructions: `CLAUDE.local.md`,
`.claude/rules/**/*.md` (a rule with `paths:` front matter loads only for matching files, so it
does not count toward the tech stack or the decisions pointer), `@import` chains up to 4 hops, and
the gaps `agents-md-not-loaded`, `broken-import`, `external-import`, `rule-frontmatter`,
`long-file`, `local-committed`, `stale-path` and `unenforced`. None of these changes the `agents`
level. A `score-*.json` written by 0.3.0 has no rows for the new dimensions, so the first rerun
shows them as new. Tier 2 `review` gets the lenses `shape` and `instructions`; `testquality` also
reports mock-heavy suites with no integration test over a hotspot flow.

0.5.0 adds the dimension `ci_speed` and the `contention` signal. With coding agents, writing code is no longer the limit: pull requests arrive in parallel but merge one by one, each after another full CI run, and they conflict when most of them edit the same file.

## Levels per dimension

"Is there a linter?" is the weak question. Each dimension gets a level, set by
`scripts/score.py` from the rules in `skills/repo-healthcheck/references/dimensions.md`
(every level names the rule that set it, so two runs on one repository agree):

| Level | Name | Meaning |
| --- | --- | --- |
| 0 | absent | No config, no tool, no tests |
| 1 | present | Configured, but nothing makes people follow it (or only some suites, languages or ecosystems are covered: "partial") |
| 2 | enforced | Runs in blocking CI on every pull request |
| 3 | effective | Enforced, and the results show it works: passing and fast tests, known coverage, strict types, few suppressions |

A fact the tools cannot see (a GitHub setting without admin access, a tier 1
count that did not run) gives `unknown`, never 0. A rule that does not fit the
repository (a lockfile for a library, coverage with no tests) gives `n/a`.
There is no overall score.

## Tiers and consent

| Tier | What it does | Asked first? |
| --- | --- | --- |
| 0 | Reads configs, CI files, file lists and git history (`detect.py`, `hotspots.py`) and, with an authenticated `gh`, CI outcomes and repository settings (`ghfacts.py`, read-only). | No |
| 1 | Runs tools: the project's lint, type and test commands, coverage, and its configured security tools when their data is stale. This executes project code and can download tools and take minutes. | Yes |
| 2 | An LLM reads code: `review` (structure and error handling) and `testquality`. Costs many tokens. | Yes, with a token estimate |

Tier 0 runs first. Then one question lists every tier 1 and tier 2 step with its
cost. Nothing selected means the report covers tier 0 and lists the rest under
"Not checked".

Security tools (secret scanners, static security analysis, dependency audits) are
checked by config, CI rows and GitHub settings. When their data is older than 30 days
or has no visible run date, the skill says so and runs them only if the user agrees.

## Dimensions

| id | Dimension | Tier |
| --- | --- | --- |
| `lint` | Lint and formatting | 0, 1 |
| `types` | Type checking | 0, 1 |
| `static` | Static analysis and security | 0 |
| `secrets` | Secret scanning | 0 |
| `tests` | Tests (every suite, not just some) | 0, 1 |
| `coverage` | Coverage | 0 |
| `ci` | CI | 0 |
| `ci_speed` | CI speed: the median and p90 time a pull request waits for CI (level 2 at 10 minutes or less), and the levers: caching, cancelling old runs, affected-only runs, parallel tests, a merge queue (needs `gh`) | 0 |
| `setup` | Setup and reproducibility | 0 |
| `docs` | Docs (README commands are checked to exist) | 0 |
| `agents` | Agent instructions: `AGENTS.md` or `CLAUDE.md` states the tech stack and points to the architecture decisions (n/a under 300 lines of code) | 0 |
| `deps` | Dependencies (update bot per ecosystem, audit, lockfile age) | 0, 1 |
| `arch` | Architecture written down and enforced | 0 |
| `deadcode` | Dead code: a dead-code tool (vulture, knip, ts-prune, machete, deadcode, ...) that blocks in CI | 0 |
| `testdepth` | Test depth: mutation testing, property tests, fuzzing, snapshot and contract tests beyond example tests | 0 |
| `evals` | Evals for code that calls an LLM SDK (promptfoo, inspect-ai, deepeval, ragas, braintrust or an `evals/` folder) | 0 |

Hotspots (churn x indentation), merge contention (the files that most changes edit, such as a
version in a manifest, a changelog or a large module, with the fix by kind), CI health, the
assurance signal and the two tier 2 reviews give signals and findings, not levels. The assurance signal lists formal methods (TLA+, Lean, Coq,
Alloy, Dafny, Kani, loom, ...), runtime instrumentation (OpenTelemetry, Prometheus, Sentry, feature
flags, deterministic simulation) and hermetic builds (Nix, Bazel, devcontainer).

## Seven layers

Every dimension, gap and signal belongs to a guardrail layer. The scorecard is grouped by layer and
each recommendation shows its layer. Gaps of equal priority rank the lower layer first, and the
skill recommends the lowest layer that can decide a rule: a check before an instruction that asks
the agent to remember.

| Layer | Name | Holds |
| --- | --- | --- |
| 1 | Codebase shape | Tier 2 `shape` findings and merge contention (no level) |
| 2 | Static analysis | lint, types, static, secrets, deadcode, arch |
| 3 | Testing | tests, coverage, testdepth, hotspot gaps |
| 4 | Formal methods | assurance: formal |
| 5 | Runtime | assurance: runtime |
| 6 | Feedback loop | ci, ci_speed, setup, deps, evals, assurance: hermetic |
| 7 | Agent judgment | docs, agents |

An empty layer is not printed.

## A documents repository

When the profile is `documents`, the same ids mean what fits such a repository:

| id | In a documents repository |
| --- | --- |
| `lint` | A Markdown or prose linter: markdownlint, remark-lint, Vale, textlint, doc8, rstcheck, a spelling tool (cspell, typos, codespell), or a formatter run as a check (mdformat, Prettier). Levels 0 to 3 as for code; level 3 needs a tier 1 count of zero. |
| `static` | Links inside the repository. 0: no link checker; 1: configured, not blocking; 2: blocking in CI; 3: blocking, and `detect.py` found no broken in-repository link. Broken links are a gap of their own (`static:.:broken-links`) with the first five listed. External URLs are not checked and not scored. |
| `ci` | The Markdown lint stands where the tests stand, the link check where lint stands. |
| `tests`, `coverage`, `types`, `arch`, `agents` | n/a |
| `setup`, `deps`, `docs` | n/a without a manifest (`docs` still asks for a README); with one (`package.json` of a docs site, MkDocs with a requirements file) the rules for code apply. |
| `secrets` | As for code. |

`detect.py` decides the profile and says why not in `documents.why_not`: fewer than 5
document files (`CHANGELOG`, `LICENSE`, `CONTRIBUTING`, `SECURITY`, `CODE_OF_CONDUCT` and
`.github/` files are not counted), 300 or more lines of code (Terraform, shell, SQL, C#, Ruby
and every other source extension count, as do Dockerfiles and Makefiles; YAML, JSON, TOML and
XML do not), test files, a manifest that publishes a package, belongs to a compiled language or
declares a command, or a config, hook or CI row of a tool for code. Such a repository keeps the
rules for code.

Link checkers that count: lychee (`lychee --offline` is enough), markdown-link-check,
remark-validate-links, linkinator, linkcheckmd, htmltest, muffet, `sphinx-build -W` or
`-b linkcheck`, `mkdocs build --strict`. The first steps (a starting `.markdownlint-cli2.jsonc`,
the offline lychee command, a CI workflow) are in `skills/repo-healthcheck/references/markdown.md`.
Tier 2 code reading is not offered. In a code repository these tools are recorded as facts and
change no level.

## Output

Files go to `<repo>/.repo-healthcheck/`, named with a stamp `YYYY-MM-DDTHHMM` so two
runs on one day do not overwrite each other:

- `detect-<stamp>.json`, `hotspots-<stamp>.json`, `ghfacts-<stamp>.json`: the facts
- `score-<stamp>.json`: levels, gaps (ranked, with stable ids), profile, hotspots joined with guardrails, changes since the previous run
- `findings-<stamp>.json`: the model's recommendations (schema 2)
- `report-<stamp>.md`: the report
- `share-<stamp>.md`: at most 15 lines to paste into a pull request, issue or chat

The report starts with the conclusion and the top five actions (each with a first
step and a command that verifies it), then what changed since the previous run, a
scorecard, hotspots, evidence for the weak dimensions and what was not checked.
The skill does not edit `.gitignore`; ignore or commit the folder as you like.

## Gap ids and decisions

Every gap has a stable id, printed next to its recommendation, for example
`tests:.:missing-suite:plugins/agentic-team/tests`. To drop a gap from the
ranking, record a decision in `.repo-healthcheck/decisions.json`:

```json
{"tests:.:missing-suite:plugins/agentic-team/tests": {"status": "dismissed", "reason": "run by make ci", "date": "2026-11-10"}}
```

`status` is `dismissed` (the gap leaves the ranking and appears collapsed, with its
reason), `later` (it stays at half priority) or `done` (informational; if the gap is
detected again the report lists it as a regression). Or let the script edit the file
(it creates it, keeps the other entries and sorts the keys):

```sh
score.py decide 'tests:.:missing-suite:plugins/agentic-team/tests' --dismiss --reason "run by make ci"
```

The scripts also run by hand:

```sh
S=skills/repo-healthcheck/scripts
$S/detect.py REPO > detect.json                  # languages, tools, CI, setup, docs, agent instructions (JSON)
$S/hotspots.py REPO > hotspots.json              # hotspots, largest files, co-change, contention (JSON)
$S/ghfacts.py REPO > ghfacts.json                # CI outcomes and repository settings (needs gh)
$S/score.py --detect detect.json --hotspots hotspots.json [--ghfacts ghfacts.json] [--tier1 t1.json] \
            [--previous score-old.json] -o score.json
$S/render.py findings.json [-o report.md] [--share share.md]
```

## Safety

- Read-only for project files. The only writes are the files in `.repo-healthcheck/` (and `decisions.json` when you run `score.py decide`).
- Tier 1 never installs into the project: no `npm install`, no `pip install`
  into the project environment, no lockfile change. It uses ephemeral runners
  (`uvx`, `pipx run`, `npx`, `go run`) with a timeout per command.
- It never runs deploy, publish, release, migrate or `docker push` targets.
- A tool that fails to run is recorded as "not run", not as level 0.

## Languages

Python, TypeScript/JavaScript, Rust, Java, Go and Kotlin. Other languages (C#,
C/C++, Ruby, PHP, Swift, Scala) are counted by extension and listed under
"Not checked". The scripts and the report's fixed wording are English; a report in another
language takes its wording from the `text` object of the findings file (see the 0.3.0 note). Monorepos are split into subprojects by manifest, up to 10.

## Tests

The scripts use only the standard library and run on Python 3.9 or newer.

```sh
python3 -m unittest discover -s plugins/repo-healthcheck/tests
```

`test_consistency.py` checks that the tool names in `references/*.md` (the
`## Tools` tables) and the table in `detect.py` agree, so they cannot drift.
