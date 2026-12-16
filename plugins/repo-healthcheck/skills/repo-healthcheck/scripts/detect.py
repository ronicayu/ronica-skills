#!/usr/bin/env python3
"""Tier 0 detection for the repo-healthcheck skill.

    detect.py [REPO] [--max-subprojects 10] [--pretty]

Prints one JSON document on stdout: languages and LOC, subprojects (workspace
members under their root) with the lint/format/type/static/test/coverage
configuration found, CI files with the tools their commands run, pre-commit
hooks, strictness and coverage threshold facts, setup files, README commands, docs
and suppression markers. It reads manifests, configs, CI files and the first
200 KB of each source file. It never writes, never runs project code (git runs
with the repository's own fsmonitor, signature, pager, diff and hook commands
switched off; noxfile.py is read as text) and never needs the network. Standard
library only; runs on Python 3.9 and newer.

The TOOLS table below is the single list of tools. The reference files of the
skill name the same tools; tests/test_consistency.py keeps the two in step.

Evidence matches have the shape
    {"tool", "category", "file", "line", "how"}   how = config|ci|precommit|script
with extra keys where useful ("language", "inherited_from", "via", "strict").
TOML section headers are found with a line scanner on every Python version, so
that matches carry line numbers. tomllib (Python 3.11+) only decides whether a
manifest is well formed ("parse_errors").

Top-level keys
    repo, git, git_root, subpath   a folder inside a git repository keeps git: files
                                   come from `git ls-files` of the folder, paths are
                                   relative to it, and CI files and configs above it
                                   are read too ("../x" paths, "inherited_from")
    commit, default_branch
    languages, other_languages     per language {files, loc, test_files, test_loc}
    subprojects[]                  {path, manifest, manifests, languages, stats,
                                   categories, dependencies, workspace, members,
                                   test_suites, publishable}. stats.typescript also has
                                   ts_files: files ending .ts, .tsx, .mts or .cts (the
                                   other "typescript" files are JavaScript); a workspace
                                   root counts its members' files, a nested subproject
                                   keeps its own.
                                   A workspace root (Cargo [workspace] members, Maven
                                   <modules>, Gradle include(), go.work use, npm and
                                   pnpm workspaces) is one subproject: workspace is
                                   {kind, manifest} and members[] are records of the
                                   same shape (own languages, categories, dependencies;
                                   members[].members is empty). The root's categories
                                   also list the rows of its members ("member": path).
                                   --max-subprojects counts roots only.
                                   test_suites[] is {path, language, files, loc}: test
                                   files grouped by the first folder named tests, test,
                                   __tests__ or spec below the subproject (or member);
                                   tests outside such a folder form one suite whose path
                                   is the subproject folder. A root lists its members'
                                   suites too. publishable is {kind, file} when a
                                   manifest makes the project a published package
                                   (npm, pypi, crate, maven), else null.
                                   test_techniques[] is {technique, tool, file, line, how}:
                                   technique property, fuzz, snapshot, contract or mutation,
                                   from dependency names in the manifests (DEPENDENCY_FACTS),
                                   config files of mutation tools, `__snapshots__/` and
                                   `testdata/*.golden` files, Go Fuzz functions and
                                   toMatchSnapshot calls in test files; how is dependency,
                                   config, folder or test. llm_sdks[] is {sdk, file, line}:
                                   the LLM SDKs the manifests list as dependencies.
                                   categories also hold, for every subproject, the rows of
                                   the documents tools (language "markdown" in TOOLS:
                                   Markdown and prose linters, spelling, link checkers,
                                   and Prettier): score.py reads them for a documents
                                   repository only.
    more_subprojects[]             {path, manifest, languages, loc} beyond the cap
    shared[]                       tool rows found at the repo root
    ci                             see below
    precommit                      {config, hooks[], husky[], lefthook[], tools[]}
    strictness[]                   {kind, how: config|ci|script, file, line, subproject,
                                   value?, command?}; kinds: mypy-strict,
                                   mypy-disallow-untyped-defs, pyright-strict,
                                   pyright-strict-paths, tsconfig-strict (value is
                                   true or false), cargo-lints-deny-warnings,
                                   javac-werror, kotlin-all-warnings-as-errors,
                                   clippy-deny-warnings and rustflags-deny-warnings
                                   (CI), go-vet (CI)
    coverage_thresholds[]          same shape; kinds: fail_under, cov-fail-under,
                                   jacoco-violation-rules, kover-min-bound,
                                   vitest-thresholds, jest-coverage-threshold,
                                   codecov-patch-target
    setup                          lockfiles[] ({file, ecosystem, subproject,
                                   last_commit}: committer date of the file's last
                                   commit, ISO 8601, null when not committed, no git
                                   or beyond the first 20), requirements_files,
                                   toolchain_pins[] ({kind, file, line, value?,
                                   subproject}: .python-version, .nvmrc, .node-version,
                                   package.json engines, packageManager and volta,
                                   requires-python, rust-toolchain(.toml), rust-version,
                                   go directive, go toolchain, java.toolchain, wrappers,
                                   .tool-versions, mise.toml, .sdkmanrc, .java-version),
                                   task_runners, devcontainer, dockerfiles, compose,
                                   update_bots[] ({tool: dependabot|renovate, file, line,
                                   ecosystems}: the ecosystems of dependabot's
                                   package-ecosystem lines, named python, typescript,
                                   rust, go, java, actions, docker; ["*"] for renovate)
    architecture_docs[]            {kind: architecture|readme-section, path,
                                   last_commit, line? (readme-section)}: see
                                   Detector.architecture_docs
    docs                           readme, headings[], install/run/test ({found, via,
                                   line}), contributing, adr_dirs, architecture_docs,
                                   docs_dir, and commands[] (below)
    agent_docs                     what the agent instruction files say: {files[], stack,
                                   decisions}, see "agent_docs" below
    evals[]                        {tool, file, line, how: dependency|config|folder, subproject,
                                   folder?}: promptfoo, inspect-ai, deepeval, ragas, braintrust
                                   and openai-evals dependencies, promptfooconfig.* files, and a
                                   folder named evals or eval at the top or directly under a
                                   subproject folder (tool "evals-folder")
    assurance                      {formal[], runtime[], hermetic[]}, items {kind, tool, file,
                                   line}: TLA+ (ci true when a CI file runs TLC), Lean, Coq,
                                   Alloy, Dafny, SMT and contract libraries, Kani; OpenTelemetry,
                                   Prometheus, Sentry, feature flags, simulation; Nix, Bazel,
                                   devbox and devcontainer files. A signal, scored by nothing.
    documents                      {files, code_lines, profile, why_not[]}: whether this is
                                   a documents repository, decided here once (score.py
                                   reads `profile`): see "documents" below
    doc_links                      the links between the files of a documents repository
                                   (documents.profile is true), else null: see "doc_links"
    suppressions                   per language {total, markers, top_files[]}
    excluded                       {skipped_dirs: [{path, files}], generated, vendored,
                                   migrations (each {count, examples[5]}), symlinks_outside[]}
    parse_errors[]

Exclusions: node_modules, vendor, .venv, venv, __pycache__, .git and similar match at
any depth; build, dist, target, out, bin and obj only at the repo root or at a folder
with a manifest. Source files are left out of LOC, suppression counts and hotspots
(one rule, shared with hotspots.py) when their path says generated (_pb2.py, .min.js,
.d.ts, ...), their first 5 lines say `Code generated ... DO NOT EDIT`, `@generated` or
`auto-generated`, .gitattributes marks them linguist-generated or linguist-vendored, or
they sit in a migrations folder (db/migrate, alembic/versions). A symlink whose target
is outside the repository is never read; it is listed in excluded.symlinks_outside.

ci.files[]
    {file, provider, pull_request, trigger_note, events, tools[], jobs[], installs[], speed,
     inherited_from?}
    pull_request is true, false or "push-default" (CircleCI, Travis, Buildkite, Azure
    Pipelines, Jenkins and Drone build branch pushes by default, as does GitLab with no
    merge request rule: trigger_note says so). For GitHub it comes from on: (pull_request,
    pull_request_target, merge_group) and each job's if: (`github.event_name !=
    'pull_request'`, `github.event_name == 'push'`, `github.ref == 'refs/heads/...'` and
    similar exclude pull requests); for GitLab from rules:, only: and workflow:rules;
    for Bitbucket from the pipelines section (pull-requests: true, default and branches:
    "push-default", custom and tags: false). The file value is the best of its jobs.
    events lists the GitHub triggers. jobs[] is {name, pull_request, rows[]}.
    installs[] is {line, command, manager, packages}: install commands are evidence of
    setup and never count as a run.
    speed is {cache[], cancel_in_progress[], affected_only[], test_parallel[], shard[], merge_group[]},
    each a list of {line, evidence, job?} (at most 10; job is the CI job it was found in): what makes this CI file fast, read from the
    file only. cache: actions/cache, Swatinem/rust-cache, a setup-node|python|go|java step
    with `cache:`, cache-dependency-path, GitLab `cache:`, CircleCI save_cache and
    restore_cache; also setup-go v4+ (caches unless `cache: false`), setup-uv with `enable-cache`,
    setup-ruby with `bundler-cache`, setup-gradle and gradle-build-action. cancel_in_progress:
    GitHub `cancel-in-progress` true (or any `${{ }}` expression), GitLab `interruptible: true`.
    affected_only: `paths` or
    `paths-ignore` under a pull_request trigger, dorny/paths-filter, tj-actions/changed-files,
    `nx affected`, `turbo --filter` with `[` or `...`, GitLab `rules: changes:`. test_parallel:
    `pytest -n` or --numprocesses, pytest-xdist, `cargo nextest` (parallel inside one machine).
    shard: `--shard`, and a strategy.matrix (GitHub), parallel (GitLab) or parallelism
    (CircleCI) in a job that runs tests (the tests spread over several machines). merge_group: the workflow triggers on merge_group.
    tools[] rows (merged over jobs by tool, via and writes):
        {tool, category, language, file, line, how: "ci", lines[], commands[],
         non_blocking, pull_request, jobs[], via?, via_file?, via_line?, writes?, dir?}
    dir is the folder the first run of the row happened in, relative to the repository:
    a step's or job's working-directory, or a `cd <dir> &&` before the command; absent for
    the repository root. A script file inside a test folder that a command runs
    (`python tests/run_all.py`) is a row of the tool "test-script" (category tests,
    language shared, via the script).
    A tool counts only when a command runs it. Commands are split on && || ; | newlines
    and line continuations; env assignments, env, sudo, time, exec, command and nohup
    are stripped; `$(...)` and `bash -c` texts are read. Runners are looked through
    (npx, pnpm exec|dlx, yarn, bunx, uvx, uv run, poetry run, pdm run, pipx run, hatch
    run, python -m, go run module@version, java -jar). cargo, mvn, gradle, ruff, biome and
    go sub-commands decide the row (`ruff format` is ruff-format, `mvn -B verify` runs
    tests unless -DskipTests or -Dmaven.test.skip, `gradle check` also runs the
    verification plugins of the build). npm, pnpm, yarn, bun, make and just names are
    resolved in package.json, Makefile and justfile (pre<name> and post<name> too);
    pnpm --filter, -r, yarn workspaces foreach, npm --workspaces, turbo, nx and lerna
    resolve in every workspace member. Followed files give rows a `via` (the script,
    target, "pre-commit", "tox:<env>", "nox:<session>", "gradle check" or a shell
    script path), `via_file` and `via_line`: pre-commit run reads the hooks of
    .pre-commit-config.yaml (all, or the named one, minus SKIP), tox the commands of its
    envs in tox.ini or pyproject legacy_tox_ini, nox the session.run calls of noxfile.py
    (read as text), shell scripts up to depth 3.
    writes is true for a formatter run that rewrites files or only prints (prettier
    --write, black without --check, gofmt -w, cargo fmt without --check): not a check.
    non_blocking is true when every run of the tool is swallowed: continue-on-error
    (GitHub step or job), allow_failure (GitLab), continueOnError (Azure), soft_fail
    (Buildkite), `|| true`, `|| :`, `|| exit 0`, `|| echo ...`, `; true`, `; exit 0`, or a
    never-fail flag (--exit-zero, --no-fail, --exit-code 0, --issues-exit-code=0).
ci.tools                           {tool: [files]}
ci.locked_installs[]               {kind, file, line, command}: npm ci, pnpm install
                                   --frozen-lockfile, yarn install --immutable or
                                   --frozen-lockfile, bun install --frozen-lockfile, uv
                                   sync --locked or --frozen, poetry install --sync (or
                                   with poetry check --lock), pip install -r of a file
                                   that pins every requirement (== or --hash), cargo
                                   build|test --locked, go mod verify, -mod=readonly

docs.commands[]
    {line, command, kind: install|run|test|lint|build|other, check: ok|missing|unknown,
     why}: commands from README fenced blocks (sh, bash, shell, zsh, console and
     untagged blocks with `$ ` lines or known programs) and inline code that starts with a
     known program, checked without running them: the npm, pnpm, yarn or bun script exists
     in the right package.json (after `cd`), the make target or just recipe exists, the
     repository paths a command names exist, python -m names a module of the repository,
     and the cargo, go, mvn or gradle sub-command is real. unknown means the check needs a
     run or a download.

documents
    files is the number of document files (.md, .mdx, .markdown, .rst, .adoc; skipped folders
    left out). The housekeeping files of a code repository are not documents: anything under
    .github/, and CHANGELOG, CHANGES, HISTORY, LICENSE, LICENCE, COPYING, NOTICE, CONTRIBUTING,
    SECURITY and CODE_OF_CONDUCT files (any case, any document extension; also LICENSE-MIT and
    the like).
    code_lines is the number of code lines: the supported languages with their tests, then the
    files of every other source extension (CODE_EXT: Terraform, shell, SQL, C, C#, Ruby, PHP,
    Swift, Vue and so on) and Dockerfiles and Makefiles by name. Generated and vendored files
    are left out. YAML, JSON, TOML and XML are data: not counted. Counting the other files stops
    once the total reaches DOCUMENTS_MAX_LOC (300), so a larger number is a lower bound.
    profile is true when files is DOCUMENTS_MIN_FILES (5) or more, code_lines is under
    DOCUMENTS_MAX_LOC, and nothing makes the repository a code project. why_not[] lists what
    does (empty when profile is true): too few documents, too many code lines, test files of a
    supported language, a manifest that publishes a package, a manifest of a compiled language
    (Cargo.toml, go.mod, go.work, pom.xml, build.gradle) or one that declares a command (`bin`
    in package.json, [project.scripts] in pyproject.toml), and a config, hook or CI row of a
    tool of a supported language (Prettier is not one: it formats Markdown).

doc_links
    {files_scanned, files_skipped, links_checked, lines_skipped, broken_count, broken[],
    truncated}; broken[] is {path, line, target}: the file, the line and the target as written
    (200 characters at most). Read-only and without the network: only references to files of
    the repository are checked. Scanned: the .md, .mdx and .markdown files, in path order
    (reStructuredText and AsciiDoc links are not scanned). A link is the target of a Markdown
    inline link or image (`[text](target)`, `[text](<target> "title")`) or of a reference
    definition (`[id]: target`, alone on its line or followed by a quoted title), outside
    fenced code, indented code, inline code and HTML comments. The "[" of an inline link starts
    the line or follows a character that is not an ASCII letter, digit or "_", so `array[i](x)`
    is no link. A target that is not in "<>" ends at white space, and ")" or a title must
    follow: `[a](my file.md)` is no link. Indented code is a line indented by four spaces or a
    tab after a blank line, outside a list (a list item's continuation is indented the same
    way; it is read).
    In scope: a relative target (from the folder of the file) and a target that starts with
    "/" (from the top of the repository). "#fragment", "?query" and the title are cut, then
    the path is percent-decoded. Out of scope, not counted: a target with a URL scheme (http:,
    https:, mailto:, tel:, ...), "//host", a bare "#fragment" or "?query", and a target with
    a template placeholder ("{{", "{%", "${", "<" or ">"; `](<name>)` without "/" or "." is
    one too).
    Broken: the target is not a file or a folder of the repository: a listed file, a folder
    with listed files or a folder on disk, with the exact spelling; a listed file reached
    through a symlinked folder inside the repository counts, a symlink that leaves the
    repository is not followed; a target in a folder the scan skips (node_modules, a build
    folder) counts when it is on disk inside the repository. A target that ends in "/" must be
    a folder. A target whose last part has no extension also exists when `<target>.md` or
    `<target>.mdx` does (the route of a docs site; `<target>/index.md` is covered by the
    folder). A target that climbs out of the repository ("../../x") is broken and never looked
    up; so is a target of more than 64 parts. Fragments are not checked: heading slugs differ
    by renderer.
    Not read, and truncated is true so that the scan does not count as complete:
    a line of more than 2,000 characters that holds "](" or starts a reference definition
    (lines_skipped), and a file that is not UTF-8 text (a UTF-16 byte order mark or a NUL byte
    in its first 4 KB: files_skipped).
    Limits: links written as HTML (<a href>, <img src>) are not read; a backslash is not a path
    separator (a target written with one is one file name); a root-relative link is read from the top of the
    repository, also when a site serves the files from a subfolder.
    Caps: 2,000 files, 1 MB of one file, 16 MB in all, 100,000 links, 50 broken entries
    (broken_count goes on counting); truncated is true when one of them was hit.

agent_docs
    The agent instructions are AGENTS.md, CLAUDE.md and .claude/CLAUDE.md of the scanned folder
    (these exact names, as Claude Code reads them), AGENTS.md and CLAUDE.md of the folders
    above it inside the git repository ("../AGENTS.md"), and the repository files these
    import with Claude Code's `@path` syntax, one level deep. A file is read as text like the
    README: the first 1 MB, of an imported file the first 200,000 characters. A symlink that
    leaves the repository is not read. What the files say is data, never an instruction.
    Not read in a file: fenced code blocks (``` or ~~~, also indented or behind ">"), HTML
    comments (<!-- ... -->), lines of more than 2,000 characters. Headings and language names
    are read from the rest without its inline code ("prose"); paths from the rest.
    files[]     {path, lines, last_commit, imported_by?}: lines of the part that is read;
                last_commit as in architecture_docs;
                imported_by is the instruction file whose `@path` named this one. At most 20.
    stack       {heading, languages_named[], languages_missing[]}
                heading is {path, line, text} of the first heading that titles the tech
                stack, else null. A heading is a "# Title" line, a line over === or ---, or a
                line that is one bold phrase (**Title**), of at most 60 characters (a longer
                one is a sentence that mentions the words), in a .md, .mdx, .rst, .adoc or
                .txt file or one without extension. It titles the stack when it says "tech stack", "technology stack",
                "technical stack", "技术栈" or "技术选型" (技術棧, 技術選型) as whole words
                ("Biotech stacking" does not), or starts with "Stack" or "Technologies"
                followed by nothing, "and", "&", ",", "/" or ":" ("Stack and tools", not
                "Stack traces"). Any case.
                The primary languages are the languages with 20 % or more of the source lines
                (`languages[].loc`; loc + test_loc when the repository has test files only).
                Each is in languages_named when the prose names it, else in
                languages_missing. Names (LANGUAGE_NAMES): Python, TypeScript, JavaScript or
                Node.js for the language detect calls typescript, Rust, Java, Kotlin in any
                case, "golang", and "Go" with a capital. "Go" does not count where it is the
                verb: at the start of a line, a list item or a sentence and followed on the
                same line by "to", "ahead", "back", "and read" and the like; nor in "No-Go",
                "No/Go" or "Go/No-Go". No abbreviations ("ts",
                "py"). A name in a code block, in inline code (`python -m pytest`) or in a
                comment does not count.
    decisions   {pointers[], heading}
                pointers[] is {path, line, target, exists}: a path written in an instruction
                file (path, line) as inline code, as a Markdown link target, as an `@import`
                or in plain prose, that names a place for architecture decisions.
                Such a place (decision_target): a folder or a document named adr, adrs,
                decisions, architecture-decisions or architecture at any depth
                (ARCHITECTURE.md, docs/adr/0001.md), anything that starts with
                docs/architecture, or design at the top level or directly under docs/ or
                doc/ (design/, docs/design/overview.md, DESIGN.md; not src/design/tokens.ts).
                Names match in any case. A file counts only as a document: extension .md,
                .mdx, .rst, .adoc, .txt or none; app/decisions/models.py, design/logo.svg and
                models/architecture.py are not pointers. Nothing in a folder the scan skips
                (node_modules, vendor, .repo-healthcheck, build output) is a pointer.
                How a path is read: inline code and prose from the scanned folder first,
                then from the folder of the instruction file; a link target, an `@import`,
                a path that starts with "./" and any path in an instruction file above the
                scanned folder the other way round; "../x" from the folder of the file only;
                a link target that starts with "/" from the top of the git repository (in
                inline code and prose a path that starts with "/" is no pointer); in a scan
                of a subfolder also from the top of the git repository, last. The first
                reading that exists counts. A path that leaves the repository is no pointer. A pattern (docs/adr/NNNN-title.md,
                docs/adr/*.md, docs/adr/<n>.md) points at the folder before it.
                target is relative to the scanned folder ("../docs/adr" above it). exists:
                the target is a listed file, a folder with listed files, or a folder on disk
                inside the repository (git lists no empty or ignored folder); the comparison
                is exact, so Docs/ADR is not docs/adr. A target that does not exist is a
                pointer (exists false) only when written as inline code, a link target or an
                `@import`, and only when its first folder exists in the repository or it is
                a bare file name such as ARCHITECTURE.md (`feature/architecture`, a branch,
                is none without a feature/ folder); it needs a "/" or a document extension,
                an `@import` the extension. A path in plain prose (a word with a "/" in it, without the
                punctuation around it; in a word with non-ASCII text the ASCII path inside
                it) is a pointer only when it exists. Not pointers: URLs, absolute and home
                paths, text with spaces.
                One entry per file and target (the first line). Of one file the first 500
                imports and paths with "adr", "decisions", "architecture" or "design" in them
                are read. At most 20 pointers are kept: those that do not exist first, then
                those that exist; they are listed in the order of the files and lines.
                heading is {path, line, text} of the first heading about architecture
                decisions ("Architecture decisions", "Design decisions", "Decision records",
                "ADRs", "架构决策", "设计决策", "决策记录"), else null; it sets no level.
"""

import argparse
import bisect
import difflib
import fnmatch
import json
import os
import posixpath
import re
import subprocess
import sys
import urllib.parse
from collections import defaultdict

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - depends on the interpreter
    tomllib = None

# --------------------------------------------------------------------------
# The tool table
# --------------------------------------------------------------------------
#
# One row per tool: language, tool, category, config evidence, CI words.
#
# Config evidence, each a string:
#   "ruff.toml"                   file glob relative to the subproject
#                                 (the repo root for shared tools); "*" and "?"
#                                 work, "{a,b}" expands, a trailing "/" means a
#                                 directory
#   "pyproject.toml::[tool.ruff]" section in a TOML or INI file; "[tool.ruff]"
#                                 also matches "[tool.ruff.lint]"; a name with
#                                 no closing bracket ("[tool.pylint") is a prefix
#   "package.json::eslintConfig"  key in package.json
#   ".editorconfig::~ktlint_"     file that contains the text
#   "mkdocs.yml::=strict: true"   file with this top-level `key: value` line (the key at
#                                 column 0; spaces after the colon and a trailing comment
#                                 are allowed, the value in any case)
#   "build::checkstyle"           word in pom.xml, build.gradle(.kts),
#                                 settings.gradle(.kts), gradle/libs.versions.toml
# CI words name the program of a command ("ruff", "cargo fmt"), an action in a
# `uses:` line or a pre-commit hook id. They are matched case-insensitively and
# never against the arguments of a command. Some programs (ruff, biome, cargo,
# go, mvn, gradle, pytest, jest, vitest, coverage, remark, sphinx-build, mkdocs, lychee,
# typos, codespell, vale) are read by CommandReader.
# Words in WHOLE_WORD match as whole words only, so "toxic" is not "tox".
#
# The rows of the language "markdown" are the tools of a documents repository: Markdown
# and prose linters and spelling (lint), mdformat (format), link checkers (static). It is
# not one of LANGUAGES: every subproject is asked for these rows, and score.py reads them
# for a documents repository only.

# Commands that run the tests of a Java or Kotlin build.
JVM_TEST_CI = [
    "mvn test", "mvnw test", "gradle test", "gradlew test", "mvn verify",
    "mvnw verify", "gradlew check", "gradle check", "gradlew build",
    "gradle build",
]

# A Kotlin project also gets these rows of the java language.
KOTLIN_FROM_JAVA = ("junit", "jacoco", "spotless", "dependency-check", "archunit", "pitest")

# The label of the documents tools in TOOLS, and the rows of the typescript language that
# a documents repository also gets (Prettier formats Markdown).
DOCUMENT_LANGUAGE = "markdown"
MARKDOWN_FROM_TYPESCRIPT = ("prettier",)

WHOLE_WORD = {"tsc", "pmd", "nox", "tox", "c8", "nyc", "jest", "black", "ruff", "knip", "vale", "typos", "remark"}

# Rows with neither config evidence nor CI words: only CommandReader finds them, by the flags of a run.
COMMAND_ONLY = ("sphinx-build",)

# Container images that are one tool: `docker run <image> <args>` is read as `<tool> <args>`.
DOCKER_IMAGES = {"lycheeverse/lychee": "lychee"}

# pre-commit hook ids that name a tool and check nothing (vale-sync downloads Vale's style packages).
HOOKS_THAT_CHECK_NOTHING = ("vale-sync",)

CATEGORIES = ("lint", "format", "types", "static", "secrets", "tests",
              "coverage", "deps_audit", "deps_bot", "deadcode", "arch", "mutation", "evals", "hooks")

TOOLS = [
    # language    tool                  category      config evidence                                                                                                  CI words
    ("python",     "ruff",               "lint",       ["ruff.toml", ".ruff.toml", "pyproject.toml::[tool.ruff]"],                                                      ["ruff"]),
    ("python",     "ruff-format",        "format",     ["pyproject.toml::[tool.ruff.format]"],                                                                          ["ruff format"]),
    ("python",     "flake8",             "lint",       [".flake8", "setup.cfg::[flake8]", "tox.ini::[flake8]"],                                                         ["flake8"]),
    ("python",     "pylint",             "lint",       [".pylintrc", "pylintrc", "pyproject.toml::[tool.pylint"],                                                       ["pylint"]),
    ("python",     "black",              "format",     ["pyproject.toml::[tool.black]"],                                                                                ["black"]),
    ("python",     "isort",              "format",     [".isort.cfg", "pyproject.toml::[tool.isort]"],                                                                  ["isort"]),
    ("python",     "mypy",               "types",      ["mypy.ini", ".mypy.ini", "setup.cfg::[mypy]", "pyproject.toml::[tool.mypy]"],                                   ["mypy"]),
    ("python",     "pyright",            "types",      ["pyrightconfig.json", "pyproject.toml::[tool.pyright]"],                                                        ["pyright"]),
    ("python",     "bandit",             "static",     [".bandit", "pyproject.toml::[tool.bandit]"],                                                                    ["bandit"]),
    ("python",     "pytest",             "tests",      ["pytest.ini", "conftest.py", "pyproject.toml::[tool.pytest.ini_options]", "setup.cfg::[tool:pytest]", "tox.ini::[pytest]"], ["pytest"]),
    ("python",     "unittest",           "tests",      [],                                                                                                              ["unittest"]),
    ("python",     "tox",                "tests",      ["tox.ini"],                                                                                                     ["tox"]),
    ("python",     "nox",                "tests",      ["noxfile.py"],                                                                                                  ["nox"]),
    ("python",     "coverage.py",        "coverage",   [".coveragerc", "pyproject.toml::[tool.coverage", "setup.cfg::[coverage:"],                                      ["coverage", "--cov"]),
    ("python",     "pip-audit",          "deps_audit", [],                                                                                                              ["pip-audit"]),
    ("python",     "vulture",            "deadcode",   ["pyproject.toml::[tool.vulture]"],                                                                              ["vulture"]),
    ("python",   "import-linter",        "arch",       [".importlinter", "setup.cfg::[importlinter]", "pyproject.toml::[tool.importlinter]"],["lint-imports"]),
    ("python",   "tach",                 "arch",       ["tach.toml"],                                              ["tach check"]),
    ("python",   "pytestarch",           "arch",       ["pyproject.toml::~pytestarch", "requirements{,-dev,_dev,-test}.txt::~pytestarch", "dev-requirements.txt::~pytestarch"],[]),
    ("python",     "mutmut",             "mutation",   ["mutmut_config.py", "pyproject.toml::[tool.mutmut]", "setup.cfg::[mutmut]"],                                    ["mutmut"]),
    ("python",     "cosmic-ray",         "mutation",   ["cosmic-ray.toml", "pyproject.toml::[tool.cosmic-ray"],                                                         ["cosmic-ray", "cosmic_ray"]),

    ("typescript", "eslint",             "lint",       ["eslint.config.{js,mjs,cjs,ts,mts,cts}", ".eslintrc", ".eslintrc.{js,cjs,json,yml,yaml}", "package.json::eslintConfig"], ["eslint"]),
    ("typescript", "biome",              "lint",       ["biome.json", "biome.jsonc"],                                                                                   ["biome"]),
    ("typescript", "oxlint",             "lint",       [".oxlintrc.json"],                                                                                              ["oxlint"]),
    ("typescript", "prettier",           "format",     [".prettierrc", ".prettierrc.*", "prettier.config.*", "package.json::prettier"],                                 ["prettier"]),
    ("typescript", "dprint",             "format",     ["dprint.json", ".dprint.json"],                                                                                 ["dprint"]),
    ("typescript", "tsc",                "types",      ["tsconfig.json"],                                                                                               ["tsc", "typecheck", "type-check"]),
    ("typescript", "jest",               "tests",      ["jest.config.*", "package.json::jest"],                                                                         ["jest"]),
    ("typescript", "vitest",             "tests",      ["vitest.config.*", "vitest.workspace.*"],                                                                       ["vitest"]),
    ("typescript", "mocha",              "tests",      [".mocharc", ".mocharc.*"],                                                                                      ["mocha"]),
    ("typescript", "playwright",         "tests",      ["playwright.config.*"],                                                                                         ["playwright"]),
    ("typescript", "vitest-coverage",    "coverage",   ["vitest.config.{ts,mts,cts,js,mjs,cjs}::~coverage:", "vite.config.{ts,mts,cts,js,mjs,cjs}::~coverage:"],      []),
    ("typescript", "jest-coverage",      "coverage",   ["jest.config.{ts,js,mjs,cjs}::~collectCoverage: true", "jest.config.json::~\"collectCoverage\": true", "package.json::~\"collectCoverage\": true"], []),
    ("typescript", "biome-format",       "format",     ["biome.json::formatter", "biome.jsonc::formatter"],                                                             []),
    ("typescript", "c8",                 "coverage",   [".c8rc", ".c8rc.json"],                                                                                         ["c8"]),
    ("typescript", "nyc",                "coverage",   [".nycrc", ".nycrc.*"],                                                                                          ["nyc"]),
    ("typescript", "npm-audit",          "deps_audit", [],                                                                                                              ["npm audit", "pnpm audit", "yarn audit", "yarn npm audit"]),
    ("typescript", "knip",               "deadcode",   ["knip.json", "knip.jsonc", ".knip.json", "knip.config.*"],                                                      ["knip"]),
    ("typescript","dependency-cruiser",   "arch",       [".dependency-cruiser.{js,cjs,mjs,json}"],                  ["depcruise"]),
    ("typescript","eslint-plugin-boundaries","arch",       ["eslint.config.{js,mjs,cjs,ts,mts,cts}::~boundaries/", ".eslintrc.{js,cjs,json,yml,yaml}::~boundaries/", ".eslintrc::~boundaries/"],[]),
    ("typescript","nx-module-boundaries", "arch",       ["eslint.config.{js,mjs,cjs,ts,mts,cts}::~enforce-module-boundaries", ".eslintrc.{js,cjs,json,yml,yaml}::~enforce-module-boundaries", ".eslintrc::~enforce-module-boundaries"],[]),
    ("typescript", "stryker",            "mutation",   ["stryker.conf.{js,mjs,cjs,json,ts}", ".stryker.conf.{js,mjs,cjs,json,ts}", "stryker.config.{js,mjs,cjs,json,ts}"], ["stryker"]),

    ("rust",       "clippy",             "lint",       ["clippy.toml", ".clippy.toml", "Cargo.toml::[lints.clippy]", "Cargo.toml::[workspace.lints.clippy]"],           ["clippy"]),
    ("rust",       "rustfmt",            "format",     ["rustfmt.toml", ".rustfmt.toml"],                                                                               ["cargo fmt", "rustfmt"]),
    ("rust",       "cargo-test",         "tests",      [],                                                                                                              ["cargo test"]),
    ("rust",       "nextest",            "tests",      [".config/nextest.toml"],                                                                                        ["nextest"]),
    ("rust",       "cargo-llvm-cov",     "coverage",   [],                                                                                                              ["llvm-cov"]),
    ("rust",       "tarpaulin",          "coverage",   ["tarpaulin.toml", ".tarpaulin.toml"],                                                                           ["tarpaulin"]),
    ("rust",       "cargo-deny",         "static",     ["deny.toml"],                                                                                                   ["cargo deny", "cargo-deny"]),
    ("rust",       "cargo-audit",        "deps_audit", [".cargo/audit.toml"],                                                                                           ["cargo audit", "cargo-audit", "audit-check"]),
    ("rust",       "cargo-machete",      "deadcode",   [],                                                                                                              ["machete"]),
    ("rust",       "cargo-udeps",        "deadcode",   [],                                                                                                              ["udeps"]),
    ("rust",       "cargo-mutants",      "mutation",   [".cargo/mutants.toml"],                                                                                         []),

    ("java",       "checkstyle",         "lint",       ["checkstyle.xml", "config/checkstyle/*.xml", "build::checkstyle"],                                              ["checkstyle"]),
    ("java",       "pmd",                "lint",       ["build::pmd"],                                                                                                  ["pmd"]),
    ("java",       "spotless",           "format",     ["build::spotless"],                                                                                             ["spotless"]),
    ("java",       "google-java-format", "format",     ["build::google-java-format"],                                                                                   ["google-java-format"]),
    ("java",       "javac-strict",       "types",      ["build::-Werror", "build::-Xlint"],                                                                             []),
    ("java",       "spotbugs",           "static",     ["spotbugs-exclude.xml", "build::spotbugs"],                                                                     ["spotbugs"]),
    ("java",       "error-prone",        "static",     ["build::errorprone"],                                                                                           ["errorprone"]),
    ("java",       "junit",              "tests",      ["build::junit"],                                                                                                JVM_TEST_CI),
    ("java",       "testng",             "tests",      ["build::testng"],                                                                                               JVM_TEST_CI),
    ("java",       "jacoco",             "coverage",   ["build::jacoco"],                                                                                               ["jacoco"]),
    ("java",       "dependency-check",   "deps_audit", ["build::dependency-check"],                                                                                     ["dependency-check"]),
    ("java",     "archunit",             "arch",       ["build::archunit"],                                        []),
    ("java",     "spring-modulith",      "arch",       ["build::spring-modulith"],                                 []),
    ("java",       "pitest",             "mutation",   ["build::pitest"],                                                                                               ["pitest"]),

    ("go",         "golangci-lint",      "lint",       [".golangci.yml", ".golangci.yaml", ".golangci.toml", ".golangci.json"],                                         ["golangci"]),
    ("go",         "staticcheck",        "lint",       ["staticcheck.conf"],                                                                                            ["staticcheck"]),
    ("go",         "go-vet",             "lint",       [],                                                                                                              ["go vet"]),
    ("go",         "gofmt",              "format",     [],                                                                                                              ["gofmt"]),
    ("go",         "goimports",          "format",     [],                                                                                                              ["goimports"]),
    ("go",         "gofumpt",            "format",     [],                                                                                                              ["gofumpt"]),
    ("go",         "gosec",              "static",     [],                                                                                                              ["gosec"]),
    ("go",         "govulncheck",        "deps_audit", [],                                                                                                              ["govulncheck"]),
    ("go",         "go-test",            "tests",      [],                                                                                                              ["go test"]),
    ("go",         "go-cover",           "coverage",   [],                                                                                                              ["-cover", "-coverprofile"]),
    ("go",         "deadcode",           "deadcode",   [],                                                                                                              ["deadcode"]),
    ("go",       "depguard",             "arch",       [".golangci.{yml,yaml,toml}::~depguard"],                   []),
    ("go",       "go-arch-lint",         "arch",       [".go-arch-lint.yml"],                                      ["go-arch-lint"]),
    ("go",         "gremlins",           "mutation",   [".gremlins.yaml", ".gremlins.yml"],                                                                             ["gremlins"]),
    ("go",         "go-mutesting",       "mutation",   [],                                                                                                              ["go-mutesting"]),

    ("kotlin",     "detekt",             "lint",       ["detekt.yml", "detekt-config.yml", "config/detekt/*.yml", "build::detekt"],                                     ["detekt"]),
    ("kotlin",     "ktlint",             "lint",       [".editorconfig::~ktlint_", "build::ktlint"],                                                                    ["ktlint"]),
    ("kotlin",     "ktfmt",              "format",     ["build::ktfmt"],                                                                                                ["ktfmt"]),
    ("kotlin",     "kotlin-strict",      "types",      ["build::allWarningsAsErrors"],                                                                                  []),
    ("kotlin",     "kotest",             "tests",      ["build::kotest"],                                                                                               JVM_TEST_CI),
    ("kotlin",     "kover",              "coverage",   ["build::kover"],                                                                                                ["kover"]),
    ("kotlin",   "konsist",              "arch",       ["build::konsist"],                                         []),

    ("markdown",   "markdownlint",       "lint",       [".markdownlint.{json,jsonc,yaml,yml,cjs,mjs}", ".markdownlint-cli2.{jsonc,yaml,cjs,mjs}", ".markdownlintignore"], ["markdownlint"]),
    ("markdown",   "remark-lint",        "lint",       [".remarkrc::~lint", ".remarkrc.{cjs,json,js,mjs,yaml,yml}::~lint", "package.json::~remark-lint", "package.json::~remark-preset-lint"], ["remark"]),
    ("markdown",   "vale",               "lint",       [".vale.ini"],                                                                                                   ["vale"]),
    ("markdown",   "textlint",           "lint",       [".textlintrc", ".textlintrc.{js,json,yml,yaml}", "package.json::textlint"],                                     ["textlint"]),
    ("markdown",   "doc8",               "lint",       ["doc8.ini", ".config/doc8.ini", "tox.ini::[doc8]", "pep8.ini::[doc8]", "setup.cfg::[doc8]", "pyproject.toml::[tool.doc8]"], ["doc8"]),
    ("markdown",   "rstcheck",           "lint",       [".rstcheck.cfg", "setup.cfg::[rstcheck]", "pyproject.toml::[tool.rstcheck]"],                                   ["rstcheck"]),
    ("markdown",   "cspell",             "lint",       ["cspell.json", ".cspell.json", "cSpell.json", ".cSpell.json", "cspell.jsonc", ".cspell.jsonc", "cspell.config.*", ".cspell.config.*", "cspell.{yaml,yml}", ".cspell.yaml", "package.json::cspell"], ["cspell"]),
    ("markdown",   "typos",              "lint",       ["typos.toml", "_typos.toml", ".typos.toml", "pyproject.toml::[tool.typos]", "Cargo.toml::[workspace.metadata.typos]", "Cargo.toml::[package.metadata.typos]"], ["typos"]),
    ("markdown",   "codespell",          "lint",       [".codespellrc", "setup.cfg::[codespell]", "pyproject.toml::[tool.codespell]"],                                  ["codespell"]),
    ("markdown",   "mdformat",           "format",     [".mdformat.toml"],                                                                                              ["mdformat"]),
    ("markdown",   "lychee",             "static",     ["lychee.toml", ".lycheeignore"],                                                                                ["lychee"]),
    ("markdown",   "markdown-link-check", "static",    ["mlc_config.json"],                                                                                             ["markdown-link-check"]),
    ("markdown",   "remark-validate-links", "static",  [".remarkrc::~validate-links", ".remarkrc.{cjs,json,js,mjs,yaml,yml}::~validate-links", "package.json::~remark-validate-links"], []),
    ("markdown",   "linkinator",         "static",     ["linkinator.config.json"],                                                                                      ["linkinator"]),
    ("markdown",   "linkcheckmd",        "static",     [],                                                                                                              ["linkcheckmd"]),
    ("markdown",   "htmltest",           "static",     [".htmltest.yml"],                                                                                               ["htmltest"]),
    ("markdown",   "muffet",             "static",     [],                                                                                                              ["muffet"]),
    ("markdown",   "sphinx-build",       "static",     [],                                                                                                              []),
    ("markdown",   "mkdocs-strict",      "static",     ["mkdocs.yml::=strict: true"],                                                                                   []),

    ("shared",     "semgrep",            "static",     [".semgrep.yml", ".semgrep.yaml", ".semgrep/"],                                                                  ["semgrep"]),
    ("shared",     "codeql",             "static",     [".github/workflows/*codeql*"],                                                                                  ["codeql-action", "codeql"]),
    ("shared",     "sonarqube",          "static",     ["sonar-project.properties", "build::sonarqube"],                                                                ["sonar"]),
    ("shared",     "promptfoo",          "evals",      ["promptfooconfig.{yaml,yml,json,js,ts,mjs,cjs}"],                                                               ["promptfoo"]),
    ("shared",     "inspect-ai",         "evals",      [],                                                                                                              ["inspect eval", "inspect eval-set", "inspect-ai"]),
    ("shared",     "deepeval",           "evals",      [],                                                                                                              ["deepeval"]),
    ("shared",     "ragas",              "evals",      [],                                                                                                              ["ragas"]),
    ("shared",     "braintrust",         "evals",      [],                                                                                                              ["braintrust eval"]),
    ("shared",     "gitleaks",           "secrets",    [".gitleaks.toml", ".gitleaksignore"],                                                                           ["gitleaks"]),
    ("shared",     "trufflehog",         "secrets",    [],                                                                                                              ["trufflehog"]),
    ("shared",     "dependabot",         "deps_bot",   [".github/dependabot.yml", ".github/dependabot.yaml"],                                                           []),
    ("shared",     "renovate",           "deps_bot",   ["renovate.json", "renovate.json5", ".github/renovate.json", ".github/renovate.json5", ".renovaterc", ".renovaterc.json"], []),
    ("shared",     "pre-commit",         "hooks",      [".pre-commit-config.yaml"],                                                                                     ["pre-commit"]),
    ("shared",     "husky",              "hooks",      [".husky/"],                                                                                                     []),
    ("shared",     "lefthook",           "hooks",      ["lefthook.yml", "lefthook.yaml", ".lefthook.yml"],                                                              []),
]

# Suppression markers counted per language (a marker is a plain substring).
SUPPRESSIONS = {
    "python": ["# noqa", "# type: ignore", "# pylint: disable", "# pragma: no cover"],
    "typescript": ["eslint-disable", "@ts-ignore", "@ts-expect-error", "@ts-nocheck", "biome-ignore"],
    "rust": ["#[allow(", "#![allow("],
    "java": ["@SuppressWarnings", "@Suppress(", "NOPMD", "CHECKSTYLE:OFF"],
    "kotlin": ["@SuppressWarnings", "@Suppress(", "NOPMD", "CHECKSTYLE:OFF"],
    "go": ["//nolint", "#nosec"],
}

# --------------------------------------------------------------------------
# Constants for files and languages
# --------------------------------------------------------------------------

# Match at any depth.
SKIP_DIRS = {
    "node_modules", "vendor", ".venv", "venv", ".git",
    "third_party", "__pycache__", ".tox", ".nox", ".eggs", ".mypy_cache",
    ".ruff_cache", ".pytest_cache", ".gradle", ".idea", "site-packages",
    "generated", "__generated__", ".next", ".nuxt", ".repo-healthcheck",
}

# Build output folders: skipped only at the repo root or at a subproject root
# (a folder with a manifest), so "internal/build/" of a Go module stays.
ROOT_ONLY_SKIP_DIRS = {"build", "dist", "target", "out", "bin", "obj"}

# Source files that are generated, by name.
GENERATED_NAME = re.compile(
    r"(\.min\.js|\.d\.ts|\.pb\.go|_pb2\.py|_pb2_grpc\.py|\.generated\.[a-z]+|_generated\.[a-z]+)$")

EXT_LANG = {
    ".py": "python",
    ".ts": "typescript", ".tsx": "typescript", ".js": "typescript",
    ".jsx": "typescript", ".mjs": "typescript", ".cjs": "typescript", ".mts": "typescript", ".cts": "typescript",
    ".rs": "rust",
    ".java": "java",
    ".go": "go",
    ".kt": "kotlin", ".kts": "kotlin",
}

# Languages the skill does not cover; counted by extension and listed.
OTHER_EXT = {
    ".cs": "csharp", ".c": "c/c++", ".h": "c/c++", ".cc": "c/c++",
    ".cpp": "c/c++", ".cxx": "c/c++", ".hpp": "c/c++", ".rb": "ruby",
    ".php": "php", ".swift": "swift", ".scala": "scala",
}

LANGUAGES = ("python", "typescript", "rust", "java", "go", "kotlin")

MANIFESTS = {
    "pyproject.toml": "python", "setup.py": "python", "package.json": "typescript",
    "Cargo.toml": "rust", "pom.xml": "java", "build.gradle": "java",
    "build.gradle.kts": "java", "go.mod": "go", "go.work": "go",
}

BUILD_FILES = ("pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle",
               "settings.gradle.kts", "gradle/libs.versions.toml")

READ_LIMIT = 200 * 1024
DEFAULT_MAX_SUBPROJECTS = 10

SECTION_RE = re.compile(r"^\s*\[\[?\s*([^\]\[]+?)\s*\]\]?\s*(#.*)?$")


# --------------------------------------------------------------------------
# Table helpers
# --------------------------------------------------------------------------

def expand_braces(pattern):
    """'a.{js,ts}' -> ['a.js', 'a.ts']."""
    m = re.search(r"\{([^{}]*)\}", pattern)
    if not m:
        return [pattern]
    out = []
    for alt in m.group(1).split(","):
        out.extend(expand_braces(pattern[:m.start()] + alt + pattern[m.end():]))
    return out


def glob_to_regex(pattern):
    out = []
    for ch in pattern:
        if ch == "*":
            out.append("[^/]*")
        elif ch == "?":
            out.append("[^/]")
        else:
            out.append(re.escape(ch))
    return re.compile("^" + "".join(out) + "$")


def attr_pattern_regex(pattern):
    """Regex for a .gitattributes pattern, matched against a path relative to that file's folder."""
    anchored = "/" in pattern.rstrip("/")
    directory = pattern.endswith("/")
    pattern = pattern.strip("/")
    out = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    body = "".join(out) + ("/.*" if directory else "")
    return re.compile(("^" if anchored else "^(?:.*/)?") + body + "$")


def word_regex(word, whole):
    """Regex for a CI or build word.

    Words made of word characters must not start inside another word, so
    "go test" is not found in "cargo test". Whole words must not end inside one
    either. A space in a word also matches a hyphen ("ruff format", "ruff-format").
    A word that starts with "-" is a flag and must not follow another "-" or a
    word character ("-cover" is not found in "--coverage").
    """
    body = r"[ \-]".join(re.escape(part) for part in word.split(" "))
    if word.startswith("-"):
        return r"(?<![\w-])" + body
    start = r"(?<![A-Za-z0-9_])"
    return start + body + (r"(?![A-Za-z0-9_])" if whole else "")


def build_ci_regex(words):
    parts = [word_regex(w.lower(), w.lower() in WHOLE_WORD) for w in words]
    return re.compile("|".join(parts)) if parts else None


class Tool(object):
    """One row of TOOLS, with its patterns prepared."""

    def __init__(self, row):
        self.language, self.name, self.category, specs, ci_words = row
        self.specs = []
        for spec in specs:
            self.specs.extend(expand_braces(spec))
        self.ci_words = list(ci_words)
        self.ci_regex = build_ci_regex(self.ci_words)

    def ci_match(self, text_lower):
        return bool(self.ci_regex and self.ci_regex.search(text_lower))


ALL_TOOLS = [Tool(row) for row in TOOLS]

# Not in TOOLS (no config evidence, no CI words): a script file inside a test folder that a CI
# command runs (`python tests/run_all.py`, `bash tests/run.sh`, `./tests/run`) is a test run.
TEST_SCRIPT_TOOL = Tool(("shared", "test-script", "tests", [], []))

# Architecture tools that run inside another tool; rows carry rides_on so score.py can
# ask whether the host runs in blocking CI.
RIDES_ON = {"pytestarch": "tests", "archunit": "tests", "spring-modulith": "tests", "konsist": "tests",
            "eslint-plugin-boundaries": "eslint", "nx-module-boundaries": "eslint", "depguard": "golangci-lint",
            "remark-validate-links": "remark-lint"}


def tools_for_language(language):
    """The tool rows that apply to a subproject of the given language."""
    out = []
    for tool in ALL_TOOLS:
        if tool.language == language:
            out.append(tool)
        elif language == "kotlin" and tool.language == "java" and tool.name in KOTLIN_FROM_JAVA:
            out.append(tool)
        elif language == DOCUMENT_LANGUAGE and tool.language == "typescript" and tool.name in MARKDOWN_FROM_TYPESCRIPT:
            out.append(tool)
    return out


def tool_names_by_language():
    result = defaultdict(set)
    for tool in ALL_TOOLS:
        result[tool.language].add(tool.name)
    return dict(result)


# --------------------------------------------------------------------------
# Repository access
# --------------------------------------------------------------------------

# A repository's own config can name commands (core.fsmonitor, gpg.program with
# log.showSignature, diff.external, hooks). Never let a repository under review run one.
GIT_SAFE = ["-c", "core.fsmonitor=false", "-c", "log.showSignature=false", "-c", "core.pager=cat",
            "-c", "diff.external=", "-c", "core.hooksPath=/dev/null"]


def run_git(root, args):
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_PAGER"] = "cat"
    env.pop("GIT_EXTERNAL_DIFF", None)
    try:
        proc = subprocess.run(["git"] + GIT_SAFE + args, cwd=root, env=env, timeout=120,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def git_toplevel(root):
    """Real path of the work tree that contains root, or None."""
    out = run_git(root, ["rev-parse", "--show-toplevel"])
    if not out:
        return None
    top = out.decode("utf-8", "replace").strip()
    return os.path.realpath(top) if top else None


def inside(path, fence):
    return path == fence or path.startswith(fence.rstrip(os.sep) + os.sep)


def dir_of(rel):
    return posixpath.dirname(rel) or "."


def join(d, name):
    return name if d == "." else d + "/" + name


def count_files(path, cap=200000):
    total = 0
    for _dirpath, _dirnames, filenames in os.walk(path):
        total += len(filenames)
        if total >= cap:
            return cap
    return total


# Folders above a scanned subfolder that still govern it: their CI files and configs.
ABOVE_CI_DIRS = (".github/workflows", ".gitlab", ".circleci", ".buildkite", "azure-pipelines",
                 ".azure-pipelines")


def ancestors(d):
    """['a/b', 'a', '.'] for 'a/b'."""
    chain = [d]
    while d != ".":
        d = dir_of(d)
        chain.append(d)
    return chain


class Repo(object):
    """The files of a repository or of a folder inside one.

    Paths are relative to the scanned folder. When the folder is inside a larger
    git repository, git still lists the files (git_root, subpath), and the CI files
    and the files directly in the folders above it are reachable as "../x" paths
    (self.above); they govern the folder but are not part of its sources.
    """

    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.git_root = git_toplevel(self.root)
        self.is_git = self.git_root is not None
        real = os.path.realpath(self.root)
        self.subpath = "."
        if self.is_git:
            relative = os.path.relpath(real, self.git_root)
            self.subpath = "." if relative == "." else relative.replace(os.sep, "/")
        self.fence = self.git_root or real
        self.skipped = defaultdict(int)
        self.symlinks_outside = []
        self.above = []
        self.files = self._list_files()
        self.file_set = set(self.files) | set(self.above)
        self.by_dir = defaultdict(set)
        self.by_name = defaultdict(list)
        self.dirs = set()
        for rel in self.files + self.above:
            d = dir_of(rel)
            self.by_dir[d].add(posixpath.basename(rel))
            self.by_name[posixpath.basename(rel)].append(rel)
        for rel in self.files:
            d = dir_of(rel)
            while d not in self.dirs:
                self.dirs.add(d)
                if d == ".":
                    break
                d = dir_of(d)
        self.parse_errors = {}
        self._text = {}
        self._json = {}
        self._sections = {}
        self._attr_rules = None

    # -- listing --------------------------------------------------------

    def top_rel(self, rel):
        """The path of a file relative to the git root (or to the folder without git)."""
        return posixpath.normpath(posixpath.join(self.subpath, rel))

    def up_dirs(self):
        """['..', '../..', ...] up to the git root."""
        count = 0 if self.subpath == "." else len(self.subpath.split("/"))
        return ["/".join([".."] * (i + 1)) for i in range(count)]

    def ancestor_dirs(self, d):
        """Like ancestors(d), continuing above the folder up to the git root."""
        chain = ancestors(d)
        if chain[-1] == ".":
            chain.extend(self.up_dirs())
        return chain

    def _list_files(self):
        names = None
        if self.is_git:
            names = self._git_names()
        if names is None:
            names = self._walk_names()
        manifest_dirs = {"."} | {dir_of(n) for n in names
                                 if posixpath.basename(n) in MANIFESTS and self._skip_dir(n, {"."}) is None}
        seen = set()
        files = []
        for rel in names:
            if rel in seen:
                continue
            seen.add(rel)
            hit = self._skip_dir(rel, manifest_dirs)
            if hit is not None:
                self.skipped[hit] += 1
                continue
            if self._usable(rel):
                files.append(rel)
        return files

    @staticmethod
    def _skip_dir(rel, manifest_dirs):
        """The skipped folder that holds rel, or None."""
        parts = rel.split("/")[:-1]
        for i, part in enumerate(parts):
            if part in SKIP_DIRS or part.endswith(".egg-info"):
                return "/".join(parts[:i + 1])
            if part in ROOT_ONLY_SKIP_DIRS and ("/".join(parts[:i]) or ".") in manifest_dirs:
                return "/".join(parts[:i + 1])
        return None

    def _usable(self, rel):
        """True for a regular file; a symlink that leaves the repository is recorded and refused."""
        full = os.path.join(self.root, rel)
        if os.path.islink(full):
            if not inside(os.path.realpath(full), self.fence):
                self.symlinks_outside.append(rel)
                return False
        return os.path.isfile(full)

    def _git_names(self):
        sub = self.subpath
        spec = []
        if sub != ".":
            spec = ["--", sub]
            parent = sub
            while parent != ".":
                parent = dir_of(parent)
                spec.append(":(glob)*" if parent == "." else ":(glob)%s/*" % parent)
            spec.extend(":(glob)%s/**" % d for d in ABOVE_CI_DIRS)
        out = run_git(self.git_root, ["ls-files", "-z", "--cached", "--others", "--exclude-standard"] + spec)
        if out is None:
            return None
        names = []
        for name in out.decode("utf-8", "replace").split("\0"):
            if not name:
                continue
            if sub == ".":
                names.append(name)
            elif name.startswith(sub + "/"):
                names.append(name[len(sub) + 1:])
            else:
                self.above.append(self._relative_above(name))
        if sub != "." and not names:
            return None
        return names

    def _relative_above(self, top_name):
        """'../..' style path from the folder to a git-root-relative path."""
        up = len(self.subpath.split("/"))
        common = 0
        parts = top_name.split("/")
        sub_parts = self.subpath.split("/")
        while common < min(len(parts) - 1, len(sub_parts)) and parts[common] == sub_parts[common]:
            common += 1
        return "/".join([".."] * (up - common) + parts[common:])

    def _walk_names(self):
        names = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            relative = os.path.relpath(dirpath, self.root)
            rel_dir = "." if relative == "." else relative.replace(os.sep, "/")
            is_project = rel_dir == "." or any(f in MANIFESTS for f in filenames)
            keep = []
            for d in dirnames:
                child = join(rel_dir, d)
                full = os.path.join(dirpath, d)
                if os.path.islink(full):
                    if not inside(os.path.realpath(full), self.fence):
                        self.symlinks_outside.append(child)
                elif d in SKIP_DIRS or d.endswith(".egg-info") or (d in ROOT_ONLY_SKIP_DIRS and is_project):
                    count = count_files(full)
                    if count:
                        self.skipped[child] += count
                else:
                    keep.append(d)
            dirnames[:] = keep
            for name in filenames:
                names.append(join(rel_dir, name))
        return names

    # -- excluded files --------------------------------------------------

    def attr_rules(self):
        """[(directory, regex, attribute, value)] from every .gitattributes, outer folders first."""
        if self._attr_rules is None:
            rules = []
            found = sorted(self.by_name.get(".gitattributes", []), key=lambda r: (-r.count("../"), r))
            for rel in found:
                base = dir_of(self.top_rel(rel))
                base = "" if base == "." else base
                for line in self.text(rel).splitlines():
                    parts = line.split()
                    if len(parts) < 2 or parts[0].startswith("#"):
                        continue
                    for token in parts[1:]:
                        m = re.match(r"^([-!]?)(linguist-(?:generated|vendored))(?:=(\w+))?$", token)
                        if m:
                            value = not m.group(1) and (m.group(3) is None or m.group(3).lower() in ("true", "1"))
                            rules.append((base, attr_pattern_regex(parts[0]), m.group(2), value))
                        elif re.match(r"^merge(?:=\S*)?$", token):
                            rules.append((base, attr_pattern_regex(parts[0]), "merge-union", token == "merge=union"))
                        elif re.match(r"^[-!]merge$", token):
                            rules.append((base, attr_pattern_regex(parts[0]), "merge-union", False))
            self._attr_rules = rules
        return self._attr_rules

    def attribute(self, rel, name):
        top = self.top_rel(rel)
        value = False
        for base, regex, attr, flag in self.attr_rules():
            if attr != name:
                continue
            if base:
                if not top.startswith(base + "/"):
                    continue
                relative = top[len(base) + 1:]
            else:
                relative = top
            if regex.match(relative):
                value = flag
        return value

    def exclusion_kind(self, rel, head=b""):
        """'vendored', 'generated', 'migrations' or None for a source file.

        head is the start of the file; the generated markers are looked for in
        its first 5 lines. One rule for LOC, suppressions and hotspots.
        """
        if self.attribute(rel, "linguist-vendored"):
            return "vendored"
        if GENERATED_NAME.search(rel) or self.attribute(rel, "linguist-generated"):
            return "generated"
        text = "\n".join(head.decode("utf-8", "replace").splitlines()[:5])
        low = text.lower()
        if ("Code generated" in text and "DO NOT EDIT" in text) or "@generated" in low or "auto-generated" in low:
            return "generated"
        dirs = rel.split("/")[:-1]
        if "migrations" in dirs or dirs[-2:] == ["db", "migrate"] or dirs[-2:] == ["alembic", "versions"]:
            return "migrations"
        return None

    # -- file contents --------------------------------------------------

    def text(self, rel, limit=1024 * 1024):
        if rel not in self._text:
            try:
                with open(os.path.join(self.root, rel), "rb") as handle:
                    data = handle.read(limit)
                self._text[rel] = data.decode("utf-8", "replace")
            except OSError:
                self._text[rel] = ""
        return self._text[rel]

    def json_file(self, rel):
        """(object or None, error or None); records parse errors once."""
        if rel not in self._json:
            text = self.text(rel)
            try:
                self._json[rel] = (json.loads(text), None)
            except ValueError as exc:
                msg = str(exc)
                self._json[rel] = (None, msg)
                self.parse_errors[rel] = msg
        return self._json[rel]

    def check_toml(self, rel):
        if tomllib is None:
            return
        try:
            tomllib.loads(self.text(rel))
        except (tomllib.TOMLDecodeError, ValueError) as exc:
            self.parse_errors[rel] = str(exc)

    def sections(self, rel):
        """[(normalised header name, line)] for a TOML or INI file."""
        if rel not in self._sections:
            found = []
            for number, line in enumerate(self.text(rel).splitlines(), 1):
                m = SECTION_RE.match(line)
                if m:
                    found.append((re.sub(r"\s+", "", m.group(1)), number))
            self._sections[rel] = found
        return self._sections[rel]

    # -- config evidence ------------------------------------------------

    def match_spec(self, spec, d):
        """Look for one evidence spec in directory d. -> (file, line) or None."""
        if spec.startswith("build::"):
            return self._match_build(spec[len("build::"):], d)
        if "::" in spec:
            fname, rest = spec.split("::", 1)
            rel = join(d, fname)
            if rel not in self.file_set:
                return None
            if rest.startswith("["):
                return self._match_section(rel, rest)
            if rest.startswith("~"):
                return self._match_contains(rel, rest[1:])
            if rest.startswith("="):
                return self._match_top_line(rel, rest[1:])
            return self._match_json_key(rel, rest)
        if spec.endswith("/"):
            target = join(d, spec.rstrip("/"))
            return (target + "/", 1) if target in self.dirs else None
        dir_part, base = posixpath.split(spec)
        target = join(d, dir_part) if dir_part else d
        names = self.by_dir.get(target)
        if not names:
            return None
        if "*" in base or "?" in base:
            regex = glob_to_regex(base)
            for name in sorted(names):
                if regex.match(name):
                    return (join(target, name), 1)
            return None
        return (join(target, base), 1) if base in names else None

    def _match_section(self, rel, spec):
        closed = spec.endswith("]")
        name = re.sub(r"\s+", "", spec[1:-1] if closed else spec[1:])
        for header, line in self.sections(rel):
            if closed and (header == name or header.startswith(name + ".")):
                return (rel, line)
            if not closed and header.startswith(name):
                return (rel, line)
        return None

    def _match_contains(self, rel, needle):
        for number, line in enumerate(self.text(rel).splitlines(), 1):
            if needle in line:
                return (rel, number)
        return None

    def _match_top_line(self, rel, wanted):
        """A top-level `key: value` line of a YAML file (see the spec forms above TOOLS)."""
        key, _colon, value = wanted.partition(":")
        value = value.strip().lower()
        for number, line in enumerate(self.text(rel).splitlines(), 1):
            if line.startswith(key + ":"):
                found = line[len(key) + 1:]
                if found[:1] in ("", " ", "\t") and found.split(" #", 1)[0].strip().lower() == value:
                    return (rel, number)
        return None

    def _match_json_key(self, rel, key):
        obj, error = self.json_file(rel)
        pattern = re.compile(r'^\s*"' + re.escape(key) + r'"\s*:', re.M)
        if error is None:
            if not isinstance(obj, dict) or key not in obj:
                return None
        m = pattern.search(self.text(rel))
        if m:
            return (rel, self.text(rel).count("\n", 0, m.start()) + 1)
        return (rel, 1) if error is None else None

    def _match_build(self, word, d):
        whole = word.lower() in WHOLE_WORD or word == "pmd"
        regex = re.compile(word_regex(word, whole), re.I)
        for name in BUILD_FILES:
            rel = join(d, name)
            if rel not in self.file_set:
                continue
            for number, line in enumerate(self.text(rel).splitlines(), 1):
                if regex.search(line):
                    return (rel, number)
        return None


# --------------------------------------------------------------------------
# YAML and shell text: command lines
# --------------------------------------------------------------------------

CMD_KEYS = {
    "run", "uses", "script", "before_script", "after_script", "command",
    "commands", "cmd", "cmds", "bash", "powershell", "pwsh", "entrypoint",
}
KEY_RE = re.compile(r"^(?P<pre>\s*(?:-\s+)*)(?P<key>[A-Za-z_][\w-]*)\s*:(?:\s+(?P<val>.*))?$")


def yaml_commands(text, keys=CMD_KEYS):
    """[(line, command text)] taken from the command keys of a YAML file.

    A scalar value, a block scalar (run: |) and a list under script: all count.
    This is a line scanner, not a YAML parser.
    """
    out = []
    block_col = None
    for number, raw in enumerate(text.splitlines(), 1):
        if not raw.strip():
            continue
        stripped = raw.lstrip(" ")
        indent = len(raw) - len(stripped)
        if block_col is not None:
            if indent > block_col or (indent == block_col and stripped.startswith("- ")):
                if not stripped.startswith("#"):
                    out.append((number, stripped.strip()))
                continue
            block_col = None
        if stripped.startswith("#"):
            continue
        m = KEY_RE.match(raw)
        if not m or m.group("key") not in keys:
            continue
        col = len(m.group("pre"))
        value = (m.group("val") or "").strip()
        if value and value[0] not in "|>":
            out.append((number, value))
        else:
            block_col = col
    return out


def shell_commands(text):
    out = []
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if stripped and not stripped.startswith(("#", "//")):
            out.append((number, stripped))
    return out


def make_recipes(text, is_just=False):
    """{target: (line, [command lines], [prerequisites])} for a Makefile or justfile."""
    targets = {}
    current = None
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0] in " \t":
            if current is not None:
                targets[current][1].append(line.strip())
            continue
        m = re.match(r"^([A-Za-z0-9_.\-/]+)(?:\s+[^:=]*)?:(?!=)\s*(.*)$", line)
        if m and not line.startswith("."):
            current = m.group(1)
            deps = [d for d in m.group(2).split() if re.match(r"^[A-Za-z0-9_.\-/]+$", d)]
            targets[current] = (number, [], deps)
        else:
            current = None
    return targets


# --------------------------------------------------------------------------
# A small YAML reader (CI files only)
# --------------------------------------------------------------------------

class YStr(str):
    """A scalar; .line is the line of its first character (of the first content line for | and >)."""
    line = 0


class YMap(dict):
    """A mapping; .lines[key] is the line of the key."""
    lines = {}  # type: dict


class YSeq(list):
    """A sequence; .lines[i] is the line of item i."""
    lines = []  # type: list


BLOCK_HEADER = re.compile(r"^[|>][+\-0-9]*\s*(#.*)?$")


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def split_key(content):
    """(key, rest) of a `key: rest` line, or None when the line is not a mapping entry."""
    if content[0] in "\"'":
        quote = content[0]
        i = 1
        while i < len(content):
            if content[i] == "\\" and quote == '"':
                i += 2
                continue
            if content[i] == quote:
                if quote == "'" and content[i + 1:i + 2] == "'":
                    i += 2
                    continue
                break
            i += 1
        else:
            return None
        m = re.match(r"^\s*:(?:\s+(.*))?$", content[i + 1:])
        return (content[1:i], m.group(1) or "") if m else None
    if content[0] in "[{&*!%@`|>#?-":
        return None
    m = re.search(r":(?:\s|$)", content)
    if not m:
        return None
    key = content[:m.start()].strip()
    if not key or " #" in key:
        return None
    return key, content[m.end():].strip()


def _unquote(text):
    """(value, rest after the closing quote) of text that starts with a quote, or None."""
    quote = text[0]
    out = []
    i = 1
    while i < len(text):
        ch = text[i]
        if quote == '"' and ch == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            out.append({"n": "\n", "t": "\t"}.get(nxt, nxt))
            i += 2
            continue
        if ch == quote:
            if quote == "'" and text[i + 1:i + 2] == "'":
                out.append("'")
                i += 2
                continue
            return "".join(out), text[i + 1:]
        out.append(ch)
        i += 1
    return None


class _YamlReader(object):
    def __init__(self, text):
        self.raw = text.replace("\r", "").split("\n")
        self.n = len(self.raw)
        self.i = 0

    def _skip(self):
        while self.i < self.n:
            stripped = self.raw[self.i].strip()
            if stripped == "" or stripped.startswith("#") or stripped in ("---", "...") or stripped.startswith("%"):
                self.i += 1
            else:
                return True
        return False

    def _scalar(self, text, line):
        node = YStr(text)
        node.line = line
        return node

    def parse(self):
        if not self._skip():
            return YMap()
        return self.block(_indent(self.raw[self.i]), -1)

    def block(self, ind, parent):
        line = self.raw[self.i]
        content = line.strip()
        if content.startswith("- ") or content == "-":
            return self.seq(ind)
        if split_key(content):
            return self.mapping(ind)
        lineno = self.i + 1
        self.i += 1
        return self.value(content, parent, lineno)

    def mapping(self, ind):
        node = YMap()
        node.lines = {}
        while self._skip():
            line = self.raw[self.i]
            current = _indent(line)
            if current < ind:
                break
            content = line.strip()
            if current > ind:
                self.i += 1
                continue
            if content.startswith("- ") or content == "-":
                break
            pair = split_key(content)
            if pair is None:
                self.i += 1
                continue
            lineno = self.i + 1
            self.i += 1
            node[pair[0]] = self.value(pair[1], ind, lineno)
            node.lines[pair[0]] = lineno
        return node

    def seq(self, ind):
        node = YSeq()
        node.lines = []
        while self._skip():
            line = self.raw[self.i]
            content = line.strip()
            if _indent(line) != ind or not (content.startswith("- ") or content == "-"):
                break
            lineno = self.i + 1
            body = content[1:]
            text = body.lstrip(" ")
            if text == "" or text.startswith("#"):
                self.i += 1
                if self._skip() and _indent(self.raw[self.i]) > ind:
                    item = self.block(_indent(self.raw[self.i]), ind)
                else:
                    item = self._scalar("", lineno)
            else:
                column = ind + 1 + len(body) - len(text)
                self.raw[self.i] = " " * column + text
                item = self.block(column, ind)
            node.append(item)
            node.lines.append(lineno)
        return node

    def value(self, rest, ind, lineno):
        """The value after `key:` (or a bare sequence item); the line has been consumed."""
        rest = re.sub(r"^(?:[&!]\S+\s*)+", "", rest)
        if rest == "" or rest.startswith("#"):
            if self._skip():
                following = self.raw[self.i]
                content = following.strip()
                if _indent(following) > ind:
                    return self.block(_indent(following), ind)
                if _indent(following) == ind and (content.startswith("- ") or content == "-"):
                    return self.seq(ind)
            return self._scalar("", lineno)
        if BLOCK_HEADER.match(rest):
            return self.block_scalar(rest[0], ind)
        if rest[0] in "[{":
            text = rest
            while self._unbalanced(text) and self.i < self.n:
                text += " " + self.raw[self.i].strip()
                self.i += 1
            return self._flow(text, 0, lineno)[0]
        if rest[0] in "\"'":
            text = rest
            parsed = _unquote(text)
            while parsed is None and self.i < self.n:
                text += " " + self.raw[self.i].strip()
                self.i += 1
                parsed = _unquote(text)
            return self._scalar(parsed[0] if parsed else text, lineno)
        text = re.sub(r"\s+#.*$", "", rest)
        while self.i < self.n and self.raw[self.i].strip() and _indent(self.raw[self.i]) > ind \
                and not self.raw[self.i].strip().startswith("#"):
            text += " " + re.sub(r"\s+#.*$", "", self.raw[self.i].strip())
            self.i += 1
        return self._scalar(text, lineno)

    @staticmethod
    def _unbalanced(text):
        depth = 0
        quote = None
        for ch in text:
            if quote:
                if ch == quote:
                    quote = None
            elif ch in "\"'":
                quote = ch
            elif ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
        return depth > 0

    def _flow(self, text, i, lineno):
        while i < len(text) and text[i] == " ":
            i += 1
        if i >= len(text):
            return self._scalar("", lineno), i
        if text[i] == "[":
            node = YSeq()
            node.lines = []
            i += 1
            while i < len(text):
                while i < len(text) and text[i] in " ,":
                    i += 1
                if i >= len(text) or text[i] == "]":
                    i += 1
                    break
                before = i
                item, i = self._flow(text, i, lineno)
                if i == before:
                    i += 1
                    continue
                node.append(item)
                node.lines.append(lineno)
            return node, i
        if text[i] == "{":
            node = YMap()
            node.lines = {}
            i += 1
            while i < len(text):
                while i < len(text) and text[i] in " ,":
                    i += 1
                if i >= len(text) or text[i] == "}":
                    i += 1
                    break
                before = i
                key, i = self._flow_scalar(text, i, ":,}")
                while i < len(text) and text[i] == " ":
                    i += 1
                if i == before:
                    i += 1
                    continue
                if i < len(text) and text[i] == ":":
                    item, i = self._flow(text, i + 1, lineno)
                else:
                    item = self._scalar("", lineno)
                node[key] = item
                node.lines[key] = lineno
            return node, i
        value, i = self._flow_scalar(text, i, ",]}")
        return self._scalar(value, lineno), i

    @staticmethod
    def _flow_scalar(text, i, stops):
        if text[i] in "\"'":
            parsed = _unquote(text[i:])
            if parsed:
                return parsed[0], len(text) - len(parsed[1])
        start = i
        while i < len(text) and text[i] not in stops:
            i += 1
        return text[start:i].strip(), i

    def block_scalar(self, style, parent):
        start = self.i
        lines = []
        content_indent = None
        while self.i < self.n:
            line = self.raw[self.i]
            if line.strip() == "":
                lines.append("")
                self.i += 1
                continue
            current = _indent(line)
            if content_indent is None:
                if current <= parent:
                    break
                content_indent = current
            if current < content_indent:
                break
            lines.append(line[content_indent:])
            self.i += 1
        while lines and lines[-1] == "":
            lines.pop()
        if style == ">":
            parts = []
            words = []
            for item in lines:
                if item == "":
                    parts.append(" ".join(words))
                    words = []
                else:
                    words.append(item.strip())
            parts.append(" ".join(words))
            text = "\n".join(parts)
        else:
            text = "\n".join(lines)
        return self._scalar(text, start + 1)


def parse_yaml(text):
    """A tolerant reading of the YAML subset CI files use: nested maps and lists, scalars,
    block scalars and one-line flow lists. Never raises; anchors and tags are ignored."""
    try:
        return _YamlReader(text).parse()
    except (IndexError, RecursionError, ValueError):
        return YMap()


# --------------------------------------------------------------------------
# Shell text: simple commands
# --------------------------------------------------------------------------

SHELL_KEYWORDS = {"if", "then", "else", "elif", "fi", "do", "done", "while", "until", "for", "case", "esac",
                  "{", "}", "(", ")", "!", "select", "function"}
REDIRECT_RE = re.compile(r"^\d*(?:>>?|<|&>>?|>&)(?:&?\d+|-)?$|^\d*(?:>>?|<|&>>?)&?\S+$")
REDIRECT_TAKES_NEXT = re.compile(r"^\d*(?:>>?|<|&>>?|>&)$")


class Unit(object):
    """One simple command: its words, its line offset in the text, whether its failure is swallowed."""

    def __init__(self, argv, line, swallowed):
        self.argv = argv
        self.line = line
        self.swallowed = swallowed


def _balanced_end(text, i):
    """Index after the ")" that closes the "(" at text[i], or len(text)."""
    depth = 0
    quote = None
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\" and quote == '"':
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return len(text)


def shell_tokens(text):
    """[(kind, text, line)] with kind "w" (a word) or "op" (&&, ||, |, ; or a newline)."""
    tokens = []
    word = []
    word_line = 0
    line = 0
    i = 0
    n = len(text)
    heredocs = []
    state = {"delimiter": False}

    def flush():
        if not word:
            return
        value = "".join(word)
        del word[:]
        if state["delimiter"]:
            heredocs.append(value.strip("'\""))
            state["delimiter"] = False
            return
        m = re.match(r"^\d*<<-?(?!<)(.*)$", value)
        if m:
            if m.group(1):
                heredocs.append(m.group(1).strip("'\""))
            else:
                state["delimiter"] = True
            return
        tokens.append(("w", value, word_line))

    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            if text[i + 1] == "\n":
                i += 2
                line += 1
                continue
            if not word:
                word_line = line
            word.append(text[i + 1])
            i += 2
            continue
        if ch in " \t":
            flush()
            i += 1
            continue
        if ch == "#" and not word:
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "\n":
            flush()
            tokens.append(("op", "\n", line))
            line += 1
            i += 1
            for delimiter in heredocs:
                while i < n:
                    end = text.find("\n", i)
                    end = n if end < 0 else end
                    current = text[i:end]
                    i = end + 1
                    line += 1
                    if current.strip() == delimiter:
                        break
            del heredocs[:]
            continue
        if ch in ";&|":
            previous = text[i - 1] if i else ""
            if ch == "&" and ((previous and previous in "<>") or text[i + 1:i + 2] == ">"):
                if not word:
                    word_line = line
                word.append(ch)
                i += 1
                continue
            flush()
            pair = text[i:i + 2]
            if pair in ("&&", "||"):
                tokens.append(("op", pair, line))
                i += 2
            elif pair in ("|&", ";;"):
                tokens.append(("op", pair[0], line))
                i += 2
            else:
                tokens.append(("op", "|" if ch == "|" else ";", line))
                i += 1
            continue
        if not word:
            word_line = line
        if ch == "'":
            end = text.find("'", i + 1)
            end = n if end < 0 else end
            word.append(text[i + 1:end])
            line += text.count("\n", i, end)
            i = end + 1
        elif ch == '"':
            j = i + 1
            chunk = []
            while j < n and text[j] != '"':
                if text[j] == "\\" and j + 1 < n:
                    chunk.append(text[j:j + 2] if text[j + 1] in "$`" else text[j + 1])
                    j += 2
                elif text[j] == "$" and text[j + 1:j + 2] == "(":
                    end = _balanced_end(text, j + 1)
                    chunk.append(text[j:end])
                    j = end
                else:
                    chunk.append(text[j])
                    j += 1
            word.append("".join(chunk))
            line += text.count("\n", i, j)
            i = j + 1
        elif ch == "$" and text[i + 1:i + 2] == "(":
            end = _balanced_end(text, i + 1)
            word.append(text[i:end])
            line += text.count("\n", i, end)
            i = end
        elif ch == "`":
            end = text.find("`", i + 1)
            end = n if end < 0 else end + 1
            word.append(text[i:end])
            i = end
        else:
            word.append(ch)
            i += 1
    flush()
    return tokens


def _clean_words(words):
    """Drop redirections, shell keywords and grouping parentheses from the words of one command."""
    out = []
    skip = False
    for word in words:
        if skip:
            skip = False
            continue
        if REDIRECT_RE.match(word):
            skip = bool(REDIRECT_TAKES_NEXT.match(word))
            continue
        out.append(word)
    while out and out[0] in SHELL_KEYWORDS:
        out.pop(0)
    if out and out[0].startswith("(") and not out[0].startswith("$("):
        out[0] = out[0].lstrip("(")
        if not out[0]:
            out.pop(0)
    if out and out[-1].endswith(")") and "(" not in out[-1]:
        out[-1] = out[-1].rstrip(")")
        if not out[-1]:
            out.pop()
    while out and out[-1] in ("}", "fi", "done"):
        out.pop()
    return out


def _is_benign(argv, after_or):
    head = argv[0]
    if head in ("true", ":"):
        return True
    if head == "exit":
        return len(argv) > 1 and argv[1] == "0"
    return after_or and head in ("echo", "printf")


def split_commands(text):
    """The simple commands of a shell text, as Unit objects.

    A command is swallowed when `|| true`, `|| :`, `|| echo ...` or `|| exit 0`
    follows it in its list, or when `; true`, `; :` or `; exit 0` follows the list.
    """
    lists = []  # [(separator before the list, [[argv, line, operator before]])]
    state = {"current": [], "segment": [], "line": 0, "op": "", "separator": ""}

    def end_segment():
        argv = _clean_words(state["segment"])
        if argv:
            state["current"].append([argv, state["line"], state["op"]])
        state["segment"] = []

    for kind, value, line in shell_tokens(text):
        if kind == "w":
            if not state["segment"]:
                state["line"] = line
            state["segment"].append(value)
            continue
        end_segment()
        if value in ("&&", "||", "|"):
            state["op"] = value
        else:
            if state["current"]:
                lists.append((state["separator"], state["current"]))
            state["current"] = []
            state["separator"] = value
            state["op"] = ""
    end_segment()
    if state["current"]:
        lists.append((state["separator"], state["current"]))
    units = []
    for index, (_separator, entries) in enumerate(lists):
        after = lists[index + 1] if index + 1 < len(lists) else None
        swallowed_list = bool(after and after[0] == ";" and len(after[1]) == 1
                              and _is_benign(after[1][0][0], False))
        for position, (argv, line, _before) in enumerate(entries):
            swallowed = swallowed_list or any(
                later[2] == "||" and _is_benign(later[0], True) for later in entries[position + 1:])
            units.append(Unit(argv, line, swallowed))
    return units


def substitutions(word):
    """The texts inside $( ... ) and backticks of one word."""
    out = []
    i = 0
    while i < len(word):
        if word.startswith("$(", i):
            end = _balanced_end(word, i + 1)
            out.append(word[i + 2:end - 1])
            i = end
        elif word[i] == "`":
            end = word.find("`", i + 1)
            if end < 0:
                break
            out.append(word[i + 1:end])
            i = end + 1
        else:
            i += 1
    return out


# --------------------------------------------------------------------------
# Reading commands: which tool does a command run?
# --------------------------------------------------------------------------

JVM_TEST_TOOLS = ("junit", "testng", "kotest")

# Facts a command can show that are coverage thresholds, not strictness.
COVERAGE_FACT_KINDS = {"fail_under", "cov-fail-under", "jest-coverage-threshold", "vitest-thresholds"}
MAX_FOLLOW_DEPTH = 3

# Flags after which a tool does not fail the build.
NEVER_FAIL_FLAGS = {"--exit-zero", "--no-fail", "--exit-code=0", "--issues-exit-code=0"}

# Formatters: the flags that turn a run into a check. Without one the command
# rewrites files (or only prints), so it enforces nothing.
FORMAT_CHECK_FLAGS = {
    "black": {"--check", "--diff"}, "isort": {"--check", "--check-only", "-c", "--diff"},
    "ruff-format": {"--check", "--diff"}, "prettier": {"--check", "-c", "--list-different", "-l"},
    "gofmt": {"-l", "-d"}, "goimports": {"-l", "-d"}, "gofumpt": {"-l", "-d"},
    "rustfmt": {"--check"}, "ktfmt": {"--dry-run", "--set-exit-if-changed"},
    "google-java-format": {"--dry-run", "-n", "--set-exit-if-changed"},
    "mdformat": {"--check"},
}

INSTALL_SUBS = {"install", "i", "ci", "add", "isntall", "it", "install-test", "install-ci-test", "cit"}
NPM_VALUE_FLAGS = {"--prefix", "--userconfig", "--registry", "--cache", "--tag", "--otp", "--loglevel", "-C"}
PNPM_VALUE_FLAGS = {"--dir", "-C", "--workspace-concurrency", "--reporter", "--loglevel", "--filter-prod",
                    "--changed-files-ignore-pattern", "--test-pattern"}
YARN_VALUE_FLAGS = {"--cwd", "--mutex", "--registry", "--use-yarnrc"}
BUN_VALUE_FLAGS = {"--cwd", "--filter", "-c", "--config"}
YARN_FOREACH_VALUE_FLAGS = {"--include", "--exclude", "-j", "--jobs", "--since", "--worktree"}
PNPM_BUILTINS = {
    "add", "install", "i", "update", "up", "upgrade", "remove", "rm", "link", "unlink", "import", "rebuild",
    "prune", "fetch", "install-test", "it", "audit", "outdated", "list", "ls", "why", "licenses", "publish", "pack",
    "env", "setup", "store", "root", "bin", "config", "c", "doctor", "init", "create", "dlx", "exec", "run", "test",
    "t", "start", "deploy", "patch", "patch-commit", "self-update", "cache", "help", "version", "recursive", "m",
    "multi", "server",
}
YARN_BUILTINS = {
    "add", "install", "remove", "up", "upgrade", "link", "unlink", "set", "config", "info", "init", "pack",
    "publish", "cache", "constraints", "dedupe", "explain", "node", "plugin", "rebuild", "version", "why", "dlx",
    "exec", "run", "workspace", "workspaces", "npm", "audit", "help", "list", "outdated", "global", "bin",
}
BUN_BUILTINS = {"install", "i", "add", "remove", "rm", "update", "link", "unlink", "pm", "init", "create", "x", "run",
                "test", "build", "upgrade", "repl", "dev", "help", "publish", "outdated", "audit"}
MVN_VALUE_FLAGS = {"-pl", "--projects", "-f", "--file", "-P", "--activate-profiles", "-T", "--threads", "-s",
                   "--settings", "-gs", "--global-settings", "-rf", "--resume-from", "-l", "--log-file", "-t",
                   "--toolchains", "-b", "--builder", "-e"}
MVN_TEST_PHASES = {"test", "verify", "install", "package", "deploy", "integration-test", "post-integration-test"}
MVN_PHASES = MVN_TEST_PHASES | {
    "validate", "initialize", "generate-sources", "process-sources", "generate-resources", "process-resources",
    "compile", "process-classes", "generate-test-sources", "process-test-sources", "generate-test-resources",
    "process-test-resources", "test-compile", "process-test-classes", "prepare-package", "pre-integration-test",
    "clean", "site", "pre-site", "post-site", "site-deploy", "pre-clean", "post-clean",
}
MVN_PLUGIN_TOOLS = {"checkstyle": "checkstyle", "spotbugs": "spotbugs", "pmd": "pmd", "spotless": "spotless",
                    "jacoco": "jacoco", "dependency-check": "dependency-check", "sonar": "sonarqube"}
GRADLE_VALUE_FLAGS = {"-p", "--project-dir", "-b", "--build-file", "-c", "--settings-file", "-g", "--gradle-user-home",
                      "-I", "--init-script", "--include-build", "--max-workers", "--tests", "--console",
                      "--project-cache-dir", "--warning-mode", "--configuration-cache-problems"}
GRADLE_TASK_TOOLS = [
    (re.compile(r"^checkstyle"), "checkstyle"), (re.compile(r"^pmd"), "pmd"), (re.compile(r"^spotbugs"), "spotbugs"),
    (re.compile(r"^detekt"), "detekt"), (re.compile(r"^ktlint"), "ktlint"), (re.compile(r"^spotless"), "spotless"),
    (re.compile(r"^jacoco"), "jacoco"), (re.compile(r"^kover"), "kover"),
    (re.compile(r"^dependencyCheck"), "dependency-check"), (re.compile(r"^sonar"), "sonarqube"),
    (re.compile(r"^pitest"), "pitest"),
]
GRADLE_VERIFICATION_WORDS = ("checkstyle", "pmd", "spotbugs", "detekt", "ktlint", "spotless")
RUFF_OTHER_SUBS = {"clean", "server", "rule", "config", "linter", "version", "help", "analyze", "completion",
                   "generate-shell-completion"}
PIP_VALUE_FLAGS = {"-r", "--requirement", "-c", "--constraint", "-e", "--editable", "-i", "--index-url",
                   "--extra-index-url", "-f", "--find-links", "-t", "--target", "--prefix", "--root", "--python",
                   "--platform", "--python-version", "--implementation", "--abi", "--src", "--upgrade-strategy"}
UV_RUN_VALUE_FLAGS = {"--with", "--with-requirements", "--with-editable", "-p", "--python", "--group", "--extra",
                      "--package", "--project", "--directory", "--env-file", "--index", "--default-index",
                      "--index-url", "--no-install-package", "--only-group", "--no-group", "--isolated-from"}
UVX_VALUE_FLAGS = UV_RUN_VALUE_FLAGS | {"--from"}
NPX_VALUE_FLAGS = {"-p", "--package", "-c", "--call", "--registry", "--cache"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}


class Hit(object):
    """A tool that a command runs."""

    def __init__(self, tool, line, writes, non_blocking, command, via=None, via_file=None, via_line=None, cwd=None):
        self.cwd = cwd
        self.tool = tool
        self.line = line
        self.writes = writes
        self.non_blocking = non_blocking
        self.command = command
        self.via = via
        self.via_file = via_file
        self.via_line = via_line


class Outcome(object):
    def __init__(self):
        self.hits = []
        self.installs = []   # {"line", "command", "manager", "packages"}
        self.facts = []      # {"kind", "line", "command", ...} strictness and threshold facts seen in commands
        self.locks = []      # {"kind", "line", "command"}


class Ctx(object):
    """Where a command is read: following depth, the script it came from, and the caller's line."""

    def __init__(self, follow=True, depth=0, stack=(), via=None, nb=False, command="", base_line=None, env=None,
                 probe=None, cwd=None):
        self.cwd = cwd            # folder the command runs in (working-directory or `cd`), repo-relative; None: root
        self.probe = probe        # a list: script and target references are recorded there, not followed
        self.follow = follow
        self.depth = depth
        self.stack = stack
        self.via = via            # (name, file, line)
        self.nb = nb
        self.command = command
        self.base_line = base_line
        self.env = env or {}

    def but(self, **changes):
        copy = Ctx(self.follow, self.depth, self.stack, self.via, self.nb, self.command, self.base_line, self.env,
                   self.probe, self.cwd)
        for key, value in changes.items():
            setattr(copy, key, value)
        return copy


def first_positional(args, value_flags=()):
    """The first argument that is not a flag (or the value of a flag that takes one)."""
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            return args[i + 1] if i + 1 < len(args) else None
        if a.startswith("-"):
            if a in value_flags:
                i += 1
        else:
            return a
        i += 1
    return None


def drop_flags(args, value_flags=()):
    """args from the first non-flag argument on (the program a runner starts)."""
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            return args[i + 1:]
        if a.startswith("-"):
            name = a.split("=", 1)[0]
            if name in value_flags and "=" not in a:
                i += 1
        else:
            return args[i:]
        i += 1
    return []


def has_flag(args, *names):
    return any(a.split("=", 1)[0] in names for a in args)


def flag_value(args, *names):
    for i, a in enumerate(args):
        name, eq, value = a.partition("=")
        if name in names:
            if eq:
                return value
            if i + 1 < len(args):
                return args[i + 1]
    return None


def flag_on(args, *names):
    """True when a boolean flag is given and not set to false."""
    for a in args:
        name, eq, value = a.partition("=")
        if name in names and (not eq or value.lower() not in ("false", "0")):
            return True
    return False


def format_writes(name, args):
    """True when a formatter run rewrites files, or only prints, instead of checking."""
    if name == "dprint":
        return "check" not in args
    flags = FORMAT_CHECK_FLAGS.get(name)
    if flags is None:
        return False
    if name in ("gofmt", "goimports", "gofumpt") and "-w" in args:
        return True
    return not any(a.split("=", 1)[0] in flags for a in args)


def never_fails(args):
    if any(a in NEVER_FAIL_FLAGS for a in args):
        return True
    return any(a == "--exit-code" and i + 1 < len(args) and args[i + 1] == "0" for i, a in enumerate(args))


def maven_plugin(goal):
    """(plugin, goal) of a Maven goal such as checkstyle:check or org.x:maven-pmd-plugin:check."""
    parts = goal.split(":")
    if len(parts) < 2:
        return None, None
    plugin = parts[-2]
    plugin = re.sub(r"^maven-|-maven-plugin$|-maven$|-plugin$", "", plugin)
    return plugin, parts[-1]


class CommandReader(object):
    """Reads a shell text and says which of the TOOLS rows its commands run.

    A tool counts only when the command runs it: install commands do not, and
    `ruff format` is not `ruff`. Runners (npx, uv run, poetry run, python -m, ...)
    are looked through; npm scripts, make targets, workspace runners, pre-commit,
    tox, nox and repository shell scripts are followed with a depth limit.
    """

    HANDLERS = {}  # type: dict

    def __init__(self, detector):
        self.detector = detector
        self.repo = detector.repo
        self.tools = {tool.name: tool for tool in ALL_TOOLS}
        self.tools[TEST_SCRIPT_TOOL.name] = TEST_SCRIPT_TOOL
        self.tools[EVAL_SCRIPT_TOOL.name] = EVAL_SCRIPT_TOOL
        self._remark_config = None

    # -- entry points ----------------------------------------------------

    def read(self, text, line=1, follow=True, nb=False, cwd=None):
        out = Outcome()
        self.read_into(out, text, line, Ctx(follow=follow, nb=nb, cwd=cwd))
        return out

    def read_uses(self, text, line, nb=False):
        """A GitHub `uses:` value: an action, matched by name."""
        out = Outcome()
        ctx = Ctx(nb=nb, command=text[:200])
        if re.search(r"(^|/)pre-commit/action", text):
            self.precommit(out, ["run", "--all-files"], line, ctx)
        else:
            self.by_words(out, text, line, ctx)
            out.hits = [h for h in out.hits if h.tool.name not in JVM_TEST_TOOLS]   # "gradle-build-action" runs nothing
        return out

    def read_into(self, out, text, line, ctx):
        for unit in split_commands(text):
            where = line + unit.line
            if unit.argv and unit.argv[0] == "cd" and len(unit.argv) == 2 and "$" not in unit.argv[1]:
                ctx = ctx.but(cwd=posixpath.normpath(posixpath.join(ctx.cwd or ".", unit.argv[1])))
                continue
            here = ctx.but(nb=ctx.nb or unit.swallowed, command=" ".join(unit.argv)[:200])
            self.command(out, unit.argv, where, here)
            for word in unit.argv:
                if "$(" in word or "`" in word:
                    for inner in substitutions(word):
                        self.read_into(out, inner, where, here)

    # -- recording --------------------------------------------------------

    def hit(self, out, name, line, ctx, args=(), writes=None, via=None):
        tool = self.tools.get(name)
        if tool is None:
            return
        if writes is None:
            writes = format_writes(name, args)
        via_name, via_file, via_line = via or ctx.via or (None, None, None)
        if ctx.base_line is not None:
            via_line = via_line or line
            line = ctx.base_line
        out.hits.append(Hit(tool, line, writes, ctx.nb or never_fails(args), ctx.command,
                            via_name, via_file, via_line, ctx.cwd))

    def where(self, line, ctx):
        return ctx.base_line if ctx.base_line is not None else line

    def install(self, out, manager, packages, line, ctx):
        out.installs.append({"line": self.where(line, ctx), "command": ctx.command, "manager": manager,
                             "packages": packages})

    def lock(self, out, kind, line, ctx):
        out.locks.append({"kind": kind, "line": self.where(line, ctx), "command": ctx.command})

    def fact(self, out, kind, line, ctx, **extra):
        item = {"kind": kind, "line": self.where(line, ctx), "command": ctx.command}
        item.update(extra)
        out.facts.append(item)

    # -- one command ------------------------------------------------------

    def command(self, out, argv, line, ctx):
        env = {}
        argv = self.strip_wrappers(argv, env)
        if not argv:
            return
        if env:
            merged = dict(ctx.env)
            merged.update(env)
            ctx = ctx.but(env=merged)
            self.env_facts(out, env, line, ctx)
        prog = re.sub(r"@[^@/]*$", "", posixpath.basename(argv[0]))
        args = argv[1:]
        handler = self.HANDLERS.get(prog)
        if handler is None and re.match(r"^python[0-9.]*$", prog):
            handler = CommandReader.python
        if handler is None and re.match(r"^pip[0-9.]*$", prog):
            handler = CommandReader.pip
        if handler is not None:
            handler(self, out, args, line, ctx)
            return
        if "/" in argv[0]:
            self.test_script(out, argv[0], line, ctx)
            if self.follow_script(out, argv[0], args, line, ctx):
                return
        self.tool_command(out, prog, args, line, ctx)

    def env_facts(self, out, env, line, ctx):
        if re.search(r"-D\s?warnings|--deny[ =]warnings", env.get("RUSTFLAGS", "")):
            self.fact(out, "rustflags-deny-warnings", line, ctx)
        if "-mod=readonly" in env.get("GOFLAGS", ""):
            self.lock(out, "go -mod=readonly", line, ctx)

    def export(self, out, args, line, ctx):
        env = dict(a.split("=", 1) for a in args if re.match(r"^[A-Za-z_]\w*=", a))
        self.env_facts(out, env, line, ctx)

    @staticmethod
    def strip_wrappers(argv, env):
        argv = list(argv)
        while argv:
            m = re.match(r"^([A-Za-z_]\w*)=(.*)$", argv[0])
            if m:
                env[m.group(1)] = m.group(2)
                argv.pop(0)
            elif argv[0] == "env":
                argv.pop(0)
                while argv and (argv[0].startswith("-") or re.match(r"^[A-Za-z_]\w*=", argv[0])):
                    m = re.match(r"^([A-Za-z_]\w*)=(.*)$", argv[0])
                    if m:
                        env[m.group(1)] = m.group(2)
                    argv.pop(0)
            elif argv[0] == "sudo":
                argv.pop(0)
                while argv and argv[0].startswith("-"):
                    flag = argv.pop(0)
                    if flag in ("-u", "-g", "-h", "-p", "-C") and argv:
                        argv.pop(0)
            elif argv[0] in ("time", "exec", "command", "nohup"):
                argv.pop(0)
            else:
                break
        return argv

    # -- tools with no special reading -------------------------------------

    def tool_command(self, out, prog, args, line, ctx):
        heads = [prog]
        if args and re.match(r"^[A-Za-z][\w\-]*$", args[0]):
            heads.append(prog + " " + args[0])
        names = []
        for tool in ALL_TOOLS:
            if any(tool.ci_match(head.lower()) for head in heads):
                names.append(tool.name)
        for name in names:
            self.hit(out, name, line, ctx, args)

    def by_words(self, out, text, line, ctx, via=None):
        low = text.lower()
        for tool in ALL_TOOLS:
            if tool.ci_match(low):
                self.hit(out, tool.name, line, ctx, via=via)

    # -- tools whose flags or sub-commands decide what they do ------------------

    def ruff(self, out, args, line, ctx):
        sub = first_positional(args)
        if has_flag(args, "--version", "--help", "-h") or sub in RUFF_OTHER_SUBS:
            return
        self.hit(out, "ruff-format" if sub == "format" else "ruff", line, ctx, args)

    def biome(self, out, args, line, ctx):
        sub = first_positional(args)
        writes = has_flag(args, "--write", "--fix", "--apply")
        if sub == "format":
            self.hit(out, "biome-format", line, ctx, args, writes=writes)
        elif sub == "lint":
            self.hit(out, "biome", line, ctx, args)
        elif sub == "check":
            self.hit(out, "biome", line, ctx, args)
            self.hit(out, "biome-format", line, ctx, args, writes=writes)
        elif sub == "ci":
            self.hit(out, "biome", line, ctx, args)
            self.hit(out, "biome-format", line, ctx, args, writes=False)

    def remark(self, out, args, line, ctx):
        """remark-cli. It runs the plugins that --use names, else those of its config: lint plugins
        make it a linter, remark-validate-links a link check. Only --frail (-f, also inside a
        bundle such as -qf) makes a warning fail the run, so a run without it enforces nothing."""
        if has_flag(args, "--version", "--help", "-h"):
            return
        used = []
        for index, arg in enumerate(args):
            name, eq, value = arg.partition("=")
            if name in ("--use", "-u"):
                used.append(value if eq else (args[index + 1] if index + 1 < len(args) else ""))
        frail = has_flag(args, "--frail", "-f") or any(
            len(a) <= 12 and re.match(r"^-[A-Za-z]{2,}$", a) and "f" in a for a in args)
        here = ctx if frail else ctx.but(nb=True)
        if used:
            links, lint = any("validate-links" in name for name in used), any("lint" in name for name in used)
        else:
            links, lint = self.remark_config()
        if links:
            self.hit(out, "remark-validate-links", line, here, args)
        if lint:
            self.hit(out, "remark-lint", line, here, args)

    def remark_config(self):
        """(the remark configs of the repository name remark-validate-links, they name a lint plugin).
        With no config that names either, the plugins are not known: remark counts as the linter."""
        if self._remark_config is None:
            folders = sorted({dir_of(rel) for name, rels in self.repo.by_name.items()
                              if name.startswith(".remarkrc") or name == "package.json" for rel in rels})[:200]
            found = [any(self.repo.match_spec(spec, folder) for folder in folders for spec in self.tools[name].specs)
                     for name in ("remark-validate-links", "remark-lint")]
            self._remark_config = (found[0], found[1] or not found[0])
        return self._remark_config

    def sphinx(self, out, args, line, ctx):
        """sphinx-build as a link check: the linkcheck builder, or a build that fails on a warning
        (a reference to a document that does not exist is one)."""
        if flag_value(args, "-b", "--builder", "-M") == "linkcheck" or has_flag(args, "-W", "--fail-on-warning"):
            self.hit(out, "sphinx-build", line, ctx, args)

    def mkdocs(self, out, args, line, ctx):
        """mkdocs build --strict (-s), or mkdocs build where a mkdocs.yml sets `strict: true`: a link
        to a page that does not exist stops the build."""
        if first_positional(args, ("-f", "--config-file", "-d", "--site-dir", "-t", "--theme")) != "build":
            return
        strict = has_flag(args, "--strict", "-s") or any(
            self.repo.match_spec(spec, dir_of(rel)) for rel in self.repo.by_name.get("mkdocs.yml", [])
            for spec in self.tools["mkdocs-strict"].specs)
        if strict:
            self.hit(out, "mkdocs-strict", line, ctx, args)

    def lychee(self, out, args, line, ctx):
        """lychee checks links, unless the run only prints them (--dump), its version or its help."""
        if not has_flag(args, "--dump", "--version", "--help"):
            self.hit(out, "lychee", line, ctx, args)

    def spelling(self, out, name, args, line, ctx):
        """typos and codespell check, unless -w (--write-changes) makes the run rewrite the files."""
        if not has_flag(args, "--version", "--help"):
            self.hit(out, name, line, ctx, args, writes=True if has_flag(args, "-w", "--write-changes") else None)

    def vale(self, out, args, line, ctx):
        """vale lints prose; `vale sync` only downloads the style packages."""
        if first_positional(args, ("--config", "--glob", "--output", "--minAlertLevel", "--ext", "--filter")) != "sync" \
                and not has_flag(args, "--version", "--help"):
            self.hit(out, "vale", line, ctx, args)

    def docker(self, out, args, line, ctx):
        """docker run <image> <args>: an image of DOCKER_IMAGES is the tool it holds."""
        if first_positional(args) == "run":
            for index, arg in enumerate(args[:40]):
                image = arg.split("@", 1)[0].split(":", 1)[0].lower()
                for name, prog in DOCKER_IMAGES.items():
                    if image == name or image.endswith("/" + name):
                        return self.command(out, [prog] + args[index + 1:], line, ctx)
        self.tool_command(out, "docker", args, line, ctx)

    def pytest(self, out, args, line, ctx):
        self.hit(out, "pytest", line, ctx, args)
        if any(re.match(r"^--cov($|=|-)", a) for a in args):
            self.hit(out, "coverage.py", line, ctx, args)
        threshold = flag_value(args, "--cov-fail-under")
        if threshold:
            self.fact(out, "cov-fail-under", line, ctx, value=threshold)

    def coverage(self, out, args, line, ctx):
        self.hit(out, "coverage.py", line, ctx, args)
        sub = first_positional(args)
        if sub == "run":
            rest = args[args.index("run") + 1:]
            if "-m" in rest:
                self.command(out, rest[rest.index("-m") + 1:], line, ctx)
        elif sub in ("report", "xml", "html", "json", "lcov"):
            threshold = flag_value(args, "--fail-under")
            if threshold:
                self.fact(out, "fail_under", line, ctx, value=threshold)

    def jest(self, out, args, line, ctx):
        self.hit(out, "jest", line, ctx, args)
        if flag_on(args, "--coverage", "--collectCoverage", "--collect-coverage"):
            self.hit(out, "jest-coverage", line, ctx, args)
        if has_flag(args, "--coverageThreshold"):
            self.fact(out, "jest-coverage-threshold", line, ctx)

    def vitest(self, out, args, line, ctx):
        self.hit(out, "vitest", line, ctx, args)
        if flag_on(args, "--coverage") or any(a.startswith("--coverage.") for a in args):
            self.hit(out, "vitest-coverage", line, ctx, args)
        if any(a.startswith("--coverage.thresholds") for a in args):
            self.fact(out, "vitest-thresholds", line, ctx)

    def coverage_wrapper(self, out, prog, args, line, ctx):
        self.hit(out, prog, line, ctx, args)
        self.command(out, drop_flags(args, {"-r", "--reporter", "--reports-dir", "-n", "--include", "-x", "--exclude",
                                            "--temp-directory", "-t", "--lines", "--functions", "--branches",
                                            "--statements"}), line, ctx)

    def c8(self, out, args, line, ctx):
        self.coverage_wrapper(out, "c8", args, line, ctx)

    def nyc(self, out, args, line, ctx):
        self.coverage_wrapper(out, "nyc", args, line, ctx)

    def java(self, out, args, line, ctx):
        if "-jar" in args and args.index("-jar") + 1 < len(args):
            jar = posixpath.basename(args[args.index("-jar") + 1])
            self.tool_command(out, jar, args[args.index("-jar") + 2:], line, ctx)

    def system_install(self, out, manager, args, line, ctx):
        if "install" in args:
            packages = [a for a in args[args.index("install") + 1:] if not a.startswith("-")]
            self.install(out, manager, packages, line, ctx)

    # -- python ------------------------------------------------------------

    def python(self, out, args, line, ctx):
        i = 0
        while i < len(args):
            a = args[i]
            if a == "-m" and i + 1 < len(args):
                self.command(out, args[i + 1:], line, ctx)
                return
            if a in ("-W", "-X"):
                i += 1
            elif a == "-c":
                return
            elif not a.startswith("-"):
                self.test_script(out, a, line, ctx)
                return
            i += 1

    def test_script(self, out, path, line, ctx):
        """A command that runs a script file inside a test folder counts as a test run."""
        rel = self.detector.repo_path(path)
        if rel is None or rel not in self.repo.file_set:
            return
        if any(part in TEST_DIR_NAMES for part in rel.split("/")[:-1]):
            self.hit(out, "test-script", line, ctx, via=(rel, rel, None))
        if any(part in EVAL_DIR_NAMES for part in rel.split("/")[:-1]):
            self.hit(out, "eval-script", line, ctx, via=(rel, rel, None))

    def pip(self, out, args, line, ctx):
        if first_positional(args, PIP_VALUE_FLAGS) != "install":
            return
        self.record_pip_install(out, "pip", args[args.index("install") + 1:], line, ctx)

    def record_pip_install(self, out, manager, args, line, ctx):
        packages = []
        requirements = []
        i = 0
        while i < len(args):
            a = args[i]
            if a in ("-r", "--requirement") and i + 1 < len(args):
                requirements.append(args[i + 1])
                i += 1
            elif a.startswith("--requirement="):
                requirements.append(a.split("=", 1)[1])
            elif a.startswith("-r") and len(a) > 2 and not a.startswith("--"):
                requirements.append(a[2:])
            elif a.startswith("-"):
                if a in PIP_VALUE_FLAGS:
                    i += 1
            else:
                packages.append(a)
            i += 1
        self.install(out, manager, packages, line, ctx)
        if requirements and not packages and (has_flag(args, "--require-hashes")
                                              or all(self.detector.pinned_requirements(r) for r in requirements)):
            self.lock(out, "pip install -r pinned", line, ctx)

    # -- uv, poetry, pipx and the other runners ------------------------------

    def uv(self, out, args, line, ctx):
        sub = first_positional(args, UV_RUN_VALUE_FLAGS)
        rest = args[args.index(sub) + 1:] if sub in args else []
        if sub == "run":
            self.command(out, drop_flags(rest, UV_RUN_VALUE_FLAGS), line, ctx)
        elif sub == "pip":
            if first_positional(rest) == "install":
                self.record_pip_install(out, "uv pip", rest[rest.index("install") + 1:], line, ctx)
        elif sub == "sync":
            self.install(out, "uv", [], line, ctx)
            if has_flag(args, "--locked", "--frozen"):
                self.lock(out, "uv sync --locked", line, ctx)
        elif sub == "add":
            self.install(out, "uv", [a for a in rest if not a.startswith("-")], line, ctx)
        elif sub == "tool":
            action = first_positional(rest, UV_RUN_VALUE_FLAGS)
            if action == "run":
                self.command(out, drop_flags(rest[rest.index("run") + 1:], UVX_VALUE_FLAGS), line, ctx)
            elif action == "install":
                self.install(out, "uv tool", [a for a in rest[rest.index("install") + 1:] if not a.startswith("-")],
                             line, ctx)

    def uvx(self, out, args, line, ctx):
        self.command(out, drop_flags(args, UVX_VALUE_FLAGS), line, ctx)

    def npx(self, out, args, line, ctx):
        self.command(out, drop_flags(args, NPX_VALUE_FLAGS), line, ctx)

    def poetry(self, out, args, line, ctx):
        sub = first_positional(args)
        rest = args[args.index(sub) + 1:] if sub in args else []
        if sub == "run":
            self.command(out, rest, line, ctx)
        elif sub == "install":
            self.install(out, "poetry", [], line, ctx)
            if has_flag(args, "--sync"):
                self.lock(out, "poetry install --sync", line, ctx)
        elif sub == "check" and has_flag(rest, "--lock"):
            self.fact(out, "poetry-check-lock", line, ctx)
        elif sub == "lock" and has_flag(rest, "--check"):
            self.fact(out, "poetry-check-lock", line, ctx)

    def pdm(self, out, args, line, ctx):
        sub = first_positional(args)
        rest = args[args.index(sub) + 1:] if sub in args else []
        if sub == "run":
            self.command(out, rest, line, ctx)
        elif sub in ("install", "sync"):
            self.install(out, "pdm", [], line, ctx)

    def pipx(self, out, args, line, ctx):
        sub = first_positional(args, {"--spec", "--python"})
        rest = args[args.index(sub) + 1:] if sub in args else []
        if sub == "run":
            self.command(out, drop_flags(rest, {"--spec", "--python", "--index-url", "--pip-args"}), line, ctx)
        elif sub == "install":
            self.install(out, "pipx", [a for a in rest if not a.startswith("-")], line, ctx)

    def hatch(self, out, args, line, ctx):
        if first_positional(args) == "run":
            rest = args[args.index("run") + 1:]
            self.command(out, drop_flags(rest, {"-e", "--env"}), line, ctx)

    # -- go ----------------------------------------------------------------

    def go(self, out, args, line, ctx):
        sub = first_positional(args, {"-C"})
        rest = args[args.index(sub) + 1:] if sub in args else []
        readonly = has_flag(args, "-mod") and flag_value(args, "-mod") == "readonly"
        if sub == "run":
            target = drop_flags(rest, {"-exec", "-tags", "-ldflags", "-gcflags", "-p"})
            if target and not target[0].startswith((".", "/")):
                program = re.sub(r"@.*$", "", target[0]).rstrip("/").split("/")[-1]
                self.command(out, [program] + target[1:], line, ctx)
        elif sub == "vet":
            self.hit(out, "go-vet", line, ctx, args)
            self.fact(out, "go-vet", line, ctx)
        elif sub == "test":
            self.hit(out, "go-test", line, ctx, args)
            if any(re.match(r"^-{1,2}cover(profile|mode|pkg)?(=|$)", a) for a in args):
                self.hit(out, "go-cover", line, ctx, args)
        elif sub == "mod":
            action = first_positional(rest)
            if action == "verify":
                self.lock(out, "go mod verify", line, ctx)
        elif sub in ("install", "get"):
            self.install(out, "go", [a for a in rest if not a.startswith("-")], line, ctx)
            return
        if readonly and sub in ("build", "test", "vet", "run", "list"):
            self.lock(out, "go -mod=readonly", line, ctx)

    # -- cargo -------------------------------------------------------------

    def cargo(self, out, args, line, ctx):
        i = 0
        while i < len(args) and args[i].startswith(("+", "-")):
            if args[i] in ("--manifest-path", "-C", "--config", "-Z"):
                i += 1
            i += 1
        sub = args[i] if i < len(args) else None
        rest = args[i + 1:] if sub else []
        locked = has_flag(args, "--locked", "--frozen")
        if sub == "clippy":
            self.hit(out, "clippy", line, ctx, args)
            after = rest[rest.index("--") + 1:] if "--" in rest else []
            denied = any(a in ("-Dwarnings", "--deny=warnings") for a in after) or any(
                a in ("-D", "--deny") and j + 1 < len(after) and after[j + 1] == "warnings"
                for j, a in enumerate(after))
            if denied:
                self.fact(out, "clippy-deny-warnings", line, ctx)
        elif sub == "fmt":
            self.hit(out, "rustfmt", line, ctx, rest)
        elif sub in ("test", "t"):
            self.hit(out, "cargo-test", line, ctx, rest)
        elif sub == "nextest":
            self.hit(out, "nextest", line, ctx, rest)
        elif sub == "llvm-cov":
            self.hit(out, "cargo-llvm-cov", line, ctx, rest)
            if first_positional(rest) == "nextest":
                self.hit(out, "nextest", line, ctx, rest)
        elif sub == "tarpaulin":
            self.hit(out, "tarpaulin", line, ctx, rest)
        elif sub == "deny":
            self.hit(out, "cargo-deny", line, ctx, rest)
        elif sub == "audit":
            self.hit(out, "cargo-audit", line, ctx, rest)
        elif sub == "machete":
            self.hit(out, "cargo-machete", line, ctx, rest)
        elif sub == "udeps":
            self.hit(out, "cargo-udeps", line, ctx, rest)
        elif sub == "mutants":
            self.hit(out, "cargo-mutants", line, ctx, rest)
        elif sub == "install":
            self.install(out, "cargo", [a for a in rest if not a.startswith("-")], line, ctx)
            return
        if locked and sub in ("build", "b", "test", "t", "check", "c", "clippy", "nextest", "run", "r"):
            self.lock(out, "cargo --locked", line, ctx)

    # -- maven and gradle ----------------------------------------------------

    def maven(self, out, args, line, ctx):
        goals = []
        skip_tests = False
        i = 0
        while i < len(args):
            a = args[i]
            if a.startswith("-D"):
                key, _eq, value = a[2:].partition("=")
                if key in ("skipTests", "maven.test.skip"):
                    skip_tests = value.lower() != "false"
            elif a in MVN_VALUE_FLAGS:
                i += 1
            elif not a.startswith("-"):
                goals.append(a)
            i += 1
        runs_tests = False
        for goal in goals:
            if goal in MVN_TEST_PHASES:
                runs_tests = True
            elif ":" in goal:
                plugin, action = maven_plugin(goal)
                if plugin in ("surefire", "failsafe") and action in ("test", "integration-test"):
                    runs_tests = True
                elif plugin == "pitest":
                    self.hit(out, "pitest", line, ctx, writes=False)
                elif plugin in MVN_PLUGIN_TOOLS:
                    name = MVN_PLUGIN_TOOLS[plugin]
                    if plugin == "spotless":
                        self.hit(out, name, line, ctx, writes=(action == "apply"))
                    elif action in ("check", "report", "sonar", "cpd-check"):
                        self.hit(out, name, line, ctx, writes=False)
        if runs_tests and not skip_tests:
            for name in JVM_TEST_TOOLS:
                self.hit(out, name, line, ctx, writes=False)

    def gradle(self, out, args, line, ctx):
        tasks = []
        excluded = set()
        i = 0
        while i < len(args):
            a = args[i]
            if a in ("-x", "--exclude-task") and i + 1 < len(args):
                excluded.add(args[i + 1].split(":")[-1])
                i += 1
            elif a in GRADLE_VALUE_FLAGS:
                i += 1
            elif not a.startswith("-"):
                tasks.append(a.split(":")[-1])
            i += 1
        tasks = [t for t in tasks if t not in excluded]
        runs_tests = False
        verifies = False
        for task in tasks:
            if task in ("test", "check", "build"):
                if "test" not in excluded:
                    runs_tests = True
                if task in ("check", "build"):
                    verifies = True
            else:
                for regex, name in GRADLE_TASK_TOOLS:
                    if regex.match(task):
                        self.hit(out, name, line, ctx, writes=bool(re.search(r"(Format|Apply)$", task)))
                        break
        if runs_tests:
            for name in JVM_TEST_TOOLS:
                self.hit(out, name, line, ctx, writes=False)
        if verifies:
            for name, build_file, build_line in self.detector.gradle_verification():
                self.hit(out, name, line, ctx, writes=False, via=("gradle check", build_file, build_line))

    # -- package managers and workspace runners ------------------------------

    def package_manager(self, out, prog, args, line, ctx):
        value_flags = {"npm": NPM_VALUE_FLAGS, "pnpm": PNPM_VALUE_FLAGS, "yarn": YARN_VALUE_FLAGS,
                       "bun": BUN_VALUE_FLAGS}[prog]
        workspace = False
        filters = []
        positional = []
        i = 0
        while i < len(args):
            a = args[i]
            if a == "--":
                break
            if a.startswith("-"):
                name, eq, value = a.partition("=")
                if prog in ("pnpm", "bun") and name in ("--filter", "-F"):
                    filters.append(value if eq else (args[i + 1] if i + 1 < len(args) else ""))
                    workspace = True
                    i += 0 if eq else 1
                elif name in ("-r", "--recursive", "--workspaces", "-ws") or (name in ("-w", "--workspace")
                                                                              and prog == "npm"):
                    workspace = True
                    if name in ("-w", "--workspace") and prog == "npm":
                        filters.append(value if eq else (args[i + 1] if i + 1 < len(args) else ""))
                        i += 0 if eq else 1
                elif name in value_flags and not eq:
                    i += 1
            else:
                positional.append((a, i))
            i += 1
        scope = {"workspace": workspace, "filters": filters}
        if not positional:
            if prog in ("yarn",):
                self.install(out, "yarn", [], line, ctx)
            return
        sub, sub_index = positional[0]
        rest = args[sub_index + 1:]
        names = [p[0] for p in positional]
        if sub in INSTALL_SUBS and prog != "yarn" or (prog == "yarn" and sub in ("install", "add")):
            self.package_install(out, prog, sub, args, line, ctx)
            return
        if prog == "npm":
            if sub in ("run", "run-script", "rum", "urn") and len(names) > 1:
                self.run_script(out, "npm", names[1], scope, line, ctx)
            elif sub in ("test", "t", "tst"):
                self.run_script(out, "npm", "test", scope, line, ctx)
            elif sub in ("start", "stop", "restart"):
                self.run_script(out, "npm", sub, scope, line, ctx)
            elif sub == "audit":
                self.hit(out, "npm-audit", line, ctx, args)
            elif sub in ("exec", "x"):
                self.command(out, drop_flags(rest, NPX_VALUE_FLAGS), line, ctx)
            return
        if prog == "pnpm":
            if sub in ("run", "run-script") and len(names) > 1:
                self.run_script(out, "npm", names[1], scope, line, ctx)
            elif sub in ("test", "t"):
                self.run_script(out, "npm", "test", scope, line, ctx)
            elif sub == "start":
                self.run_script(out, "npm", "start", scope, line, ctx)
            elif sub == "audit":
                self.hit(out, "npm-audit", line, ctx, args)
            elif sub in ("exec", "dlx"):
                self.command(out, drop_flags(rest, NPX_VALUE_FLAGS), line, ctx)
            elif sub in ("recursive", "multi", "m") and len(names) > 1:
                scope = {"workspace": True, "filters": filters}
                self.run_script(out, "npm", names[2] if names[1] == "run" and len(names) > 2 else names[1],
                                scope, line, ctx)
            elif sub not in PNPM_BUILTINS:
                self.run_script(out, "npm", sub, scope, line, ctx, explicit=False)
            return
        if prog == "yarn":
            if sub == "run" and len(names) > 1:
                self.run_script(out, "npm", names[1], scope, line, ctx)
            elif sub == "workspace" and len(names) > 2:
                inner = names[3] if names[2] == "run" and len(names) > 3 else names[2]
                self.run_script(out, "npm", inner, {"workspace": True, "filters": [names[1]]}, line, ctx)
            elif sub == "workspaces":
                self.yarn_workspaces(out, rest, line, ctx)
            elif sub == "npm" and len(names) > 1 and names[1] == "audit" or sub == "audit":
                self.hit(out, "npm-audit", line, ctx, args)
            elif sub in ("dlx", "exec"):
                self.command(out, drop_flags(rest, NPX_VALUE_FLAGS), line, ctx)
            elif sub not in YARN_BUILTINS:
                self.run_script(out, "npm", sub, scope, line, ctx, explicit=False)
            return
        if prog == "bun":
            if sub == "run" and len(names) > 1:
                self.run_script(out, "npm", names[1], scope, line, ctx)
            elif sub == "x":
                self.command(out, drop_flags(rest, NPX_VALUE_FLAGS), line, ctx)
            elif sub not in BUN_BUILTINS:
                self.run_script(out, "npm", sub, scope, line, ctx, explicit=False)

    def yarn_workspaces(self, out, rest, line, ctx):
        action = first_positional(rest)
        filters = []
        if action == "run":
            tail = rest[rest.index("run") + 1:]
            script = first_positional(tail)
        elif action == "foreach":
            tail = rest[rest.index("foreach") + 1:]
            filters = [a.split("=", 1)[1] if "=" in a else tail[i + 1] for i, a in enumerate(tail)
                       if a.split("=", 1)[0] == "--include" and ("=" in a or i + 1 < len(tail))]
            tail = drop_flags(tail, YARN_FOREACH_VALUE_FLAGS)
            if tail and tail[0] == "run":
                tail = drop_flags(tail[1:], YARN_FOREACH_VALUE_FLAGS)
            script = tail[0] if tail else None
        else:
            return
        if script:
            self.run_script(out, "npm", script, {"workspace": True, "filters": filters}, line, ctx)

    def package_install(self, out, prog, sub, args, line, ctx):
        packages = [a for a in args[args.index(sub) + 1:] if not a.startswith("-")]
        self.install(out, prog, packages if sub in ("add",) else [], line, ctx)
        if prog == "npm" and sub in ("ci", "cit", "install-ci-test"):
            self.lock(out, "npm ci", line, ctx)
        elif prog == "pnpm" and has_flag(args, "--frozen-lockfile"):
            self.lock(out, "pnpm install --frozen-lockfile", line, ctx)
        elif prog == "yarn" and has_flag(args, "--immutable", "--frozen-lockfile"):
            self.lock(out, "yarn install --immutable", line, ctx)
        elif prog == "bun" and has_flag(args, "--frozen-lockfile"):
            self.lock(out, "bun install --frozen-lockfile", line, ctx)

    def turbo(self, out, args, line, ctx):
        tasks = []
        sub = first_positional(args, {"--filter", "--cache-dir", "--concurrency", "--token", "--team"})
        tail = args[args.index(sub) + 1:] if sub in args else []
        if sub == "run":
            candidates = tail
        else:
            candidates = [sub] + tail if sub else []
        i = 0
        while i < len(candidates):
            a = candidates[i]
            if a == "--":
                break
            if a.startswith("-"):
                if a in ("--filter", "--cache-dir", "--concurrency", "--token", "--team"):
                    i += 1
            else:
                tasks.append(a)
            i += 1
        for task in tasks:
            self.run_script(out, "npm", task, {"workspace": True, "filters": []}, line, ctx)

    def nx(self, out, args, line, ctx):
        sub = first_positional(args)
        targets = []
        if sub == "run":
            spec = args[args.index("run") + 1:]
            if spec and ":" in spec[0]:
                targets.append(spec[0].split(":")[1])
        elif sub in ("run-many", "affected", "run-many"):
            i = 0
            while i < len(args):
                a = args[i]
                name, eq, value = a.partition("=")
                if name in ("-t", "--target", "--targets"):
                    values = [value] if eq else []
                    j = i + 1
                    while not eq and j < len(args) and not args[j].startswith("-"):
                        values.append(args[j])
                        j += 1
                    for chunk in values:
                        targets.extend(t for t in chunk.split(",") if t)
                    i = j - 1 if not eq else i
                i += 1
        for target in targets:
            self.run_script(out, "npm", target, {"workspace": True, "filters": []}, line, ctx)

    def lerna(self, out, args, line, ctx):
        if first_positional(args) == "run":
            script = first_positional(args[args.index("run") + 1:], {"--scope", "--ignore", "--concurrency"})
            if script:
                self.run_script(out, "npm", script, {"workspace": True, "filters": []}, line, ctx)

    def run_npm_all(self, out, args, line, ctx):
        names = [a for a in args if not a.startswith("-")]
        for pattern in names:
            regex = glob_to_regex(pattern.replace(":*", ":*"))
            matches = [n for n in self.detector.scripts.get("npm", {}) if regex.match(n)] or [pattern]
            for name in matches:
                self.run_script(out, "npm", name, {"workspace": False, "filters": []}, line, ctx)

    # -- make, just --------------------------------------------------------

    def make(self, out, args, line, ctx):
        directory = flag_value(args, "-C", "--directory")
        targets = []
        i = 0
        while i < len(args):
            a = args[i]
            if a in ("-C", "--directory", "-f", "--file", "--makefile", "-I", "-o", "-W", "-l"):
                i += 1
            elif not a.startswith("-") and "=" not in a:
                targets.append(a)
            i += 1
        for target in targets:
            self.run_script(out, "make", target, {"directory": directory}, line, ctx)

    def just(self, out, args, line, ctx):
        recipe = first_positional(args, {"--justfile", "-f", "--working-directory", "-d", "--set"})
        if recipe and "=" not in recipe:
            self.run_script(out, "just", recipe, {"directory": None}, line, ctx)

    # -- following -----------------------------------------------------------

    def run_script(self, out, kind, name, scope, line, ctx, explicit=True):
        if ctx.probe is not None:
            ctx.probe.append((kind, name, scope, explicit))
            return
        if not ctx.follow:
            return
        entries = self.detector.scripts_for(kind, name, scope)
        if kind == "npm" and not name.startswith(("pre", "post")):
            entries = (self.detector.scripts_for(kind, "pre" + name, scope) + entries
                       + self.detector.scripts_for(kind, "post" + name, scope))
        if not entries:
            if kind == "npm":
                self.by_words(out, name, line, ctx)
            return
        for entry in entries:
            key = (kind, entry["file"], entry["name"])
            if key in ctx.stack or ctx.depth >= MAX_FOLLOW_DEPTH:
                continue
            inner = ctx.but(depth=ctx.depth + 1, stack=ctx.stack + (key,),
                            via=(entry["name"], entry["file"], entry["line"]),
                            base_line=self.where(line, ctx))
            self.read_into(out, entry["body"], 1, inner)

    def follow_text(self, out, text, line, ctx, via):
        """Read the commands of a followed file (tox env, nox session, shell script)."""
        key = ("text", via[1], via[0])
        if key in ctx.stack or ctx.depth >= MAX_FOLLOW_DEPTH:
            return
        inner = ctx.but(depth=ctx.depth + 1, stack=ctx.stack + (key,), via=via,
                        base_line=self.where(line, ctx))
        self.read_into(out, text, 1, inner)

    def follow_argv(self, out, argv, line, ctx, via):
        """Read one command of a followed file (a nox session.run call)."""
        key = ("argv", via[1], via[0], via[2])
        if key in ctx.stack or ctx.depth >= MAX_FOLLOW_DEPTH:
            return
        inner = ctx.but(depth=ctx.depth + 1, stack=ctx.stack + (key,), via=via, base_line=self.where(line, ctx),
                        command=" ".join(argv)[:200])
        self.command(out, argv, via[2] or 1, inner)

    def follow_script(self, out, path, args, line, ctx):
        if not ctx.follow:
            return False
        rel = self.detector.repo_path(path)
        if rel is None or rel not in self.repo.file_set:
            return False
        text = self.repo.text(rel)
        first = text.splitlines()[0] if text else ""
        if not (rel.endswith((".sh", ".bash")) or re.match(r"^#!.*\b(ba|z|da|k)?sh\b", first)):
            return False
        self.follow_text(out, text, line, ctx, (rel, rel, None))
        return True

    def shell(self, out, args, line, ctx):
        i = 0
        while i < len(args):
            a = args[i]
            if a == "-c" and i + 1 < len(args):
                self.read_into(out, args[i + 1], line, ctx)
                return
            if a.startswith("-"):
                i += 1
                continue
            self.test_script(out, a, line, ctx)
            self.follow_script(out, a, args[i + 1:], line, ctx)
            return

    def node(self, out, args, line, ctx):
        for arg in args:
            if not arg.startswith("-"):
                self.test_script(out, arg, line, ctx)
                return

    def tox(self, out, args, line, ctx):
        self.hit(out, "tox", line, ctx)
        if ctx.follow:
            self.detector.follow_tox(self, out, args, line, ctx)

    def nox(self, out, args, line, ctx):
        self.hit(out, "nox", line, ctx)
        if ctx.follow:
            self.detector.follow_nox(self, out, args, line, ctx)

    def precommit(self, out, args, line, ctx):
        self.hit(out, "pre-commit", line, ctx)
        if not ctx.follow:
            return
        sub = first_positional(args, {"-c", "--config"})
        if sub == "run":
            rest = args[args.index("run") + 1:]
            hook = first_positional(rest, {"--from-ref", "--to-ref", "--files", "--hook-stage", "-c", "--config",
                                           "-s", "--source", "-o", "--origin", "--commit-msg-filename",
                                           "--remote-name", "--remote-url", "--checkout-type", "--is-squash-merge",
                                           "--rewrite-command", "--prepare-commit-message-source", "--color"})
            self.detector.follow_precommit(self, out, hook, ctx.env.get("SKIP", ""), line, ctx)


CommandReader.HANDLERS.update({
    "node": CommandReader.node, "deno": CommandReader.node,
    "npx": CommandReader.npx, "bunx": CommandReader.npx, "pnpx": CommandReader.npx,
    "uvx": CommandReader.uvx, "uv": CommandReader.uv,
    "poetry": CommandReader.poetry, "pdm": CommandReader.pdm, "pipx": CommandReader.pipx,
    "hatch": CommandReader.hatch,
    "go": CommandReader.go, "cargo": CommandReader.cargo,
    "mvn": CommandReader.maven, "mvnw": CommandReader.maven, "mvnd": CommandReader.maven,
    "gradle": CommandReader.gradle, "gradlew": CommandReader.gradle,
    "turbo": CommandReader.turbo, "nx": CommandReader.nx, "lerna": CommandReader.lerna,
    "run-s": CommandReader.run_npm_all, "run-p": CommandReader.run_npm_all,
    "npm-run-all": CommandReader.run_npm_all, "npm-run-all2": CommandReader.run_npm_all,
    "make": CommandReader.make, "gmake": CommandReader.make, "just": CommandReader.just,
    "tox": CommandReader.tox, "nox": CommandReader.nox,
    "ruff": CommandReader.ruff, "biome": CommandReader.biome,
    "pytest": CommandReader.pytest, "py.test": CommandReader.pytest, "coverage": CommandReader.coverage,
    "jest": CommandReader.jest, "vitest": CommandReader.vitest, "c8": CommandReader.c8, "nyc": CommandReader.nyc,
    "java": CommandReader.java, "export": CommandReader.export,
    "pre-commit": CommandReader.precommit, "prek": CommandReader.precommit,
    "remark": CommandReader.remark, "remark-cli": CommandReader.remark,
    "sphinx-build": CommandReader.sphinx, "sphinx": CommandReader.sphinx, "mkdocs": CommandReader.mkdocs,
    "lychee": CommandReader.lychee, "vale": CommandReader.vale, "docker": CommandReader.docker,
    "typos": lambda self, out, args, line, ctx: self.spelling(out, "typos", args, line, ctx),
    "codespell": lambda self, out, args, line, ctx: self.spelling(out, "codespell", args, line, ctx),
})
for _shell in SHELLS:
    CommandReader.HANDLERS[_shell] = CommandReader.shell
for _installer in ("apt-get", "apt", "brew", "gem"):
    CommandReader.HANDLERS[_installer] = (lambda manager: lambda self, out, args, line, ctx:
                                          self.system_install(out, manager, args, line, ctx))(_installer)
for _manager in ("npm", "pnpm", "yarn", "bun"):
    CommandReader.HANDLERS[_manager] = (lambda manager: lambda self, out, args, line, ctx:
                                        self.package_manager(out, manager, args, line, ctx))(_manager)


# --------------------------------------------------------------------------
# CI files: jobs, steps, triggers
# --------------------------------------------------------------------------

CI_CMD_KEYS = {
    "run", "uses", "script", "before_script", "after_script", "command", "commands", "cmd", "cmds", "bash",
    "powershell", "pwsh", "entrypoint", "install", "before_install",
}
NON_BLOCKING_KEYS = ("continue-on-error", "allow_failure", "continueOnError", "soft_fail")
PR_EVENTS = ("pull_request", "pull_request_target", "merge_group")
PR_RANK = {False: 0, "push-default": 1, True: 2}
PUSH_DEFAULT_NOTE = {
    "circleci": "CircleCI runs on every branch push by default; a pull request is checked when its branch is pushed.",
    "travis": "Travis CI builds every branch push by default and reports the build on the pull request.",
    "buildkite": "Buildkite builds on branch pushes by default; pull request builds depend on the pipeline settings.",
    "azure": "Azure Pipelines run on branch pushes by default; a `pr:` trigger is not read.",
    "jenkins": "Jenkins multibranch pipelines build pushed branches; pull request builds depend on the job settings.",
    "drone": "Drone builds branch pushes by default; pull request builds depend on the repository settings.",
    "gitlab": "Branch pipelines run on push and show on the merge request; no job names merge requests.",
    "bitbucket": "Only branch pipelines (default, branches) run; there is no pull-requests pipeline.",
}
GITLAB_RESERVED = {"stages", "variables", "default", "include", "workflow", "image", "services", "cache",
                   "before_script", "after_script"}


def better(a, b):
    """The stronger of two pull_request values (True > "push-default" > False)."""
    return a if PR_RANK[a] >= PR_RANK[b] else b


def truthy(node):
    return isinstance(node, str) and node.strip().lower() in ("true", "yes", "on")


def flat_strings(node):
    """Every scalar of a YAML node, as plain strings."""
    if isinstance(node, str):
        return [str(node)]
    if isinstance(node, dict):
        out = []
        for key, value in node.items():
            out.append(str(key))
            out.extend(flat_strings(value))
        return out
    if isinstance(node, list):
        return [s for item in node for s in flat_strings(item)]
    return []


def walk_yaml(node):
    """(key, value) of every mapping entry, depth first."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield key, value
            for pair in walk_yaml(value):
                yield pair
    elif isinstance(node, list):
        for item in node:
            for pair in walk_yaml(item):
                yield pair


def excludes_pull_request(expr):
    """True when a GitHub `if:` expression keeps a job or step from running on a pull request."""
    low = " ".join(str(expr).lower().split())
    if re.search(r"event_name\s*==\s*['\"](pull_request|pull_request_target|merge_group)", low):
        return False
    if re.search(r"event_name\s*!=\s*['\"]pull_request", low):
        return True
    if "pull_request" in low and "||" in low:
        return False
    if re.search(r"event_name\s*==\s*['\"](push|schedule|workflow_dispatch|release|workflow_run|create|delete)['\"]",
                 low):
        return True
    return bool(re.search(r"github\.ref\s*==\s*['\"]refs/(heads|tags)/|startswith\(\s*github\.ref\s*,\s*"
                          r"['\"]refs/(heads|tags)/|github\.ref_name\s*==", low))


class CIStep(object):
    def __init__(self, line, text, kind, pull_request, non_blocking, workdir=None):
        self.workdir = workdir
        self.line = line
        self.text = text
        self.kind = kind                # "run" or "uses"
        self.pull_request = pull_request
        self.non_blocking = non_blocking
        self.outcome = None
        self.job = None


def collect_steps(node, pull_request, non_blocking, steps, github=False, workdir=None):
    if isinstance(node, dict):
        defaults = node.get("defaults")
        for candidate in (defaults.get("run") if isinstance(defaults, dict) else None, node):
            value = candidate.get("working-directory") if isinstance(candidate, dict) else None
            if isinstance(value, str) and value.strip() and "$" not in value:
                workdir = posixpath.normpath(value.strip())
        local_nb = non_blocking or any(truthy(node.get(key)) for key in NON_BLOCKING_KEYS)
        local_pr = pull_request
        condition = node.get("if")
        if github and isinstance(condition, str) and excludes_pull_request(condition):
            local_pr = False
        for key, value in node.items():
            if key in CI_CMD_KEYS:
                emit_steps(key, value, local_pr, local_nb, steps, workdir)
            elif isinstance(value, (dict, list)):
                collect_steps(value, local_pr, local_nb, steps, github, workdir)
    elif isinstance(node, list):
        for item in node:
            collect_steps(item, pull_request, non_blocking, steps, github, workdir)


def emit_steps(key, value, pull_request, non_blocking, steps, workdir=None):
    if isinstance(value, str):
        if str(value).strip():
            steps.append(CIStep(value.line, str(value), "uses" if key == "uses" else "run", pull_request,
                                non_blocking, workdir))
    elif isinstance(value, list):
        for item in value:
            emit_steps(key, item, pull_request, non_blocking, steps, workdir)
    elif isinstance(value, dict):
        collect_steps(value, pull_request, non_blocking, steps, False, workdir)


def gitlab_pull_request(job, workflow_merge_requests):
    rules = job.get("rules")
    if isinstance(rules, list):
        conditions = [str(r.get("if")) for r in rules if isinstance(r, dict) and r.get("if") is not None]
        if any(re.search(r"merge_request_event|CI_MERGE_REQUEST", c) for c in conditions):
            return True
        pinned = re.compile(r"CI_COMMIT_TAG|CI_DEFAULT_BRANCH|CI_COMMIT_(BRANCH|REF_NAME)\s*==|"
                            r"CI_PIPELINE_SOURCE\s*==\s*[\"']?(schedule|web|api|trigger)")
        if conditions and all(pinned.search(c) for c in conditions):
            return False
        return "push-default"
    if "only" in job or "except" in job:
        only = flat_strings(job.get("only"))
        if any("merge_request" in s for s in only):
            return True
        if any("merge_request" in s for s in flat_strings(job.get("except"))):
            return "push-default"
        if only and all(s in ("tags", "main", "master", "schedules", "web", "api", "triggers", "refs") for s in only):
            return False
        return "push-default"
    return True if workflow_merge_requests else "push-default"


def jenkins_steps(text):
    """sh and bat steps of a Jenkinsfile, with the line of each."""
    steps = []
    pattern = re.compile(r"\b(?:sh|bat|powershell|pwsh)\s*\(?\s*(?:script\s*:\s*)?('''|\"\"\"|'|\")(.*?)\1", re.S)
    for m in pattern.finditer(text):
        body = m.group(2)
        first = text.count("\n", 0, m.start(2)) + 1
        steps.append(CIStep(first, body, "run", "push-default", False))
    return steps


def ci_structure(provider, text):
    """What a CI file runs and when: {"events", "pull_request", "jobs": [(name, pull_request, steps)], "tree"}."""
    if provider == "jenkins":
        steps = jenkins_steps(text)
        return {"events": [], "pull_request": "push-default", "jobs": [(None, "push-default", steps)], "tree": None}
    tree = parse_yaml(text)
    if not isinstance(tree, dict):
        return {"events": [], "pull_request": False, "jobs": [], "tree": None}
    jobs = []
    events = []
    if provider == "github":
        on = tree.get("on")
        if isinstance(on, str):
            events = [str(on)]
        elif isinstance(on, list):
            events = [str(e) for e in on]
        elif isinstance(on, dict):
            events = [str(e) for e in on]
        file_pr = any(e in PR_EVENTS for e in events)
        section = tree.get("jobs")
        for name, job in (section.items() if isinstance(section, dict) else []):
            if not isinstance(job, dict):
                continue
            pr = file_pr and not (isinstance(job.get("if"), str) and excludes_pull_request(job.get("if")))
            steps = []
            collect_steps(job, pr, False, steps, github=True)
            jobs.append((str(name), pr, steps))
        if not jobs:
            return {"events": events, "pull_request": file_pr, "jobs": [], "tree": tree}
    elif provider == "gitlab":
        workflow = tree.get("workflow")
        wf_rules = workflow.get("rules") if isinstance(workflow, dict) else None
        wf_mr = any(re.search(r"merge_request_event|CI_MERGE_REQUEST", s) for s in flat_strings(wf_rules))
        for name, job in tree.items():
            if name in GITLAB_RESERVED or str(name).startswith(".") or not isinstance(job, dict):
                continue
            if not any(k in job for k in ("script", "trigger", "extends")):
                continue
            pr = gitlab_pull_request(job, wf_mr)
            steps = []
            collect_steps(job, pr, False, steps)
            extends = job.get("extends")
            for template in ([str(extends)] if isinstance(extends, str) else [str(t) for t in extends or []]):
                base = tree.get(template)
                if isinstance(base, dict) and "script" not in job:
                    collect_steps(base, pr, False, steps)
            jobs.append((str(name), pr, steps))
    elif provider == "bitbucket":
        pipelines = tree.get("pipelines")
        for section, body in (pipelines.items() if isinstance(pipelines, dict) else []):
            pr = True if section == "pull-requests" else "push-default" if section in ("default", "branches") \
                else False
            groups = body.items() if isinstance(body, dict) else [(None, body)]
            for pattern, items in groups:
                steps = []
                collect_steps(items, pr, False, steps)
                jobs.append((str(section) + (":" + str(pattern) if pattern else ""), pr, steps))
    elif provider == "circleci":
        section = tree.get("jobs")
        for name, job in (section.items() if isinstance(section, dict) else []):
            steps = []
            collect_steps(job, "push-default", False, steps)
            jobs.append((str(name), "push-default", steps))
    elif provider == "azure" and isinstance(tree.get("jobs"), list):
        for index, job in enumerate(tree["jobs"]):
            name = str(job.get("job") or job.get("deployment") or index) if isinstance(job, dict) else str(index)
            steps = []
            collect_steps(job, "push-default", False, steps)
            jobs.append((name, "push-default", steps))
    if not jobs:
        steps = []
        pr = "push-default"
        collect_steps(tree, pr, False, steps)
        jobs.append((None, pr, steps))
    file_pr = False
    for name, pr, steps in jobs:
        file_pr = better(file_pr, pr)
        for step in steps:
            step.job = name
    return {"events": events, "pull_request": file_pr, "jobs": jobs, "tree": tree}


# --------------------------------------------------------------------------
# CI speed facts: caches, cancelled runs, affected-only runs, parallel tests
# --------------------------------------------------------------------------

SPEED_KINDS = ("cache", "cancel_in_progress", "affected_only", "test_parallel", "shard", "merge_group")
SPEED_CAP = 10                  # entries per kind and CI file
SETUP_ACTION_RE = re.compile(r"^actions/setup-(?:node|python|go|java)$")
AFFECTED_ACTIONS = ("dorny/paths-filter", "tj-actions/changed-files")
SPEED_RUN_PATTERNS = (
    ("affected_only", re.compile(r"(?<![\w./-])nx\s+affected\b"), "nx affected"),
    ("affected_only", re.compile(r"(?<![\w./-])turbo\b[^\n]*--filter[= ]\s*\S*(?:\[|\.\.\.)"), "turbo --filter with [ or ..."),
    ("test_parallel", re.compile(r"\bpytest\b[^\n]*\s(?:-n\s*\w+|--numprocesses[=\s]+\S+)"), "pytest -n"),
    ("test_parallel", re.compile(r"\bpytest-xdist\b|(?<!no:)\bxdist\b"), "pytest-xdist"),
    ("shard", re.compile(r"--shard\b"), "--shard"),
    ("test_parallel", re.compile(r"\bcargo\s+(?:\+\S+\s+)?nextest\b"), "cargo nextest"),
)
CIRCLE_CACHE_RE = re.compile(r"^\s*-?\s*(save_cache|restore_cache)\b", re.M)
CANCEL_VALUE_RE = re.compile(r"^\s*(?:true|\$\{\{.*\}\})\s*$", re.I | re.S)


def speed_entries(node):
    """(map, key, value, line) of every mapping entry of a YAML tree, depth first."""
    if isinstance(node, dict):
        lines = getattr(node, "lines", None)
        for key, value in node.items():
            yield node, key, value, lines.get(key) if isinstance(lines, dict) else None
            for item in speed_entries(value):
                yield item
    elif isinstance(node, list):
        for item in node:
            for found in speed_entries(item):
                yield found


def ci_speed(provider, structure, text, test_jobs):
    """What makes a CI file fast: {kind: [{line, evidence}]} for the five SPEED_KINDS.

    test_jobs is the set of job names that run tests (for strategy.matrix, parallel and parallelism).
    """
    found = {kind: [] for kind in SPEED_KINDS}

    def add(kind, line, evidence, job=None):
        item = {"line": line if isinstance(line, int) else 1, "evidence": evidence}
        if job is not None:
            item["job"] = str(job)
        if len(found[kind]) < SPEED_CAP and item not in found[kind]:
            found[kind].append(item)

    tree = structure.get("tree")
    if provider == "circleci":
        for m in CIRCLE_CACHE_RE.finditer(text):
            add("cache", text.count("\n", 0, m.start(1)) + 1, m.group(1))
    if isinstance(tree, dict):
        for node, key, value, line in speed_entries(tree):
            key = str(key)
            if provider == "github":
                if key == "uses" and isinstance(value, str):
                    action = value.split("@")[0].strip().lower()
                    with_map = node.get("with")
                    version = re.match(r"v?(\d+)", value.split("@", 1)[1].strip()) if "@" in value else None
                    options = with_map if isinstance(with_map, dict) else {}

                    def option(name):
                        return str(options.get(name, "")).strip().lower()

                    if action.startswith("actions/cache") or action == "swatinem/rust-cache":
                        add("cache", line, action)
                    elif action == "actions/setup-go" and version and int(version.group(1)) >= 4 \
                            and option("cache") not in ("false", "0"):
                        add("cache", line, "actions/setup-go (caches by default from v4)")
                    elif action == "astral-sh/setup-uv" and option("enable-cache") not in ("", "false", "0"):
                        add("cache", line, "astral-sh/setup-uv with enable-cache")
                    elif action == "ruby/setup-ruby" and option("bundler-cache") not in ("", "false", "0"):
                        add("cache", line, "ruby/setup-ruby with bundler-cache")
                    elif action in ("gradle/actions/setup-gradle", "gradle/gradle-build-action") \
                            and option("cache-disabled") not in ("true", "1"):
                        add("cache", line, "%s (caches by default)" % action)
                    elif SETUP_ACTION_RE.match(action) and option("cache") not in ("", "false", "0"):
                        add("cache", with_map.lines.get("cache"), "%s with cache: %s" % (action, with_map["cache"]))
                    elif action in AFFECTED_ACTIONS:
                        add("affected_only", line, action)
                elif key == "cache-dependency-path":
                    add("cache", line, "cache-dependency-path")
                elif key == "cancel-in-progress" and isinstance(value, str) and CANCEL_VALUE_RE.match(value):
                    add("cancel_in_progress", line, "cancel-in-progress: %s" % value.strip()[:60])
            elif provider == "gitlab":
                if key == "cache" and isinstance(value, (dict, list)) and value:
                    add("cache", line, "cache:")
                elif key == "interruptible" and truthy(value):
                    add("cancel_in_progress", line, "interruptible: true")
                elif key == "rules" and isinstance(value, list):
                    for item in value:
                        if isinstance(item, dict) and "changes" in item:
                            add("affected_only", item.lines.get("changes"), "rules: changes:")
        if provider == "github":
            on = tree.get("on")
            if isinstance(on, dict):
                for event in ("pull_request", "pull_request_target"):
                    body = on.get(event)
                    for key in ("paths", "paths-ignore"):
                        if isinstance(body, dict) and key in body:
                            add("affected_only", body.lines.get(key), "%s: under %s" % (key, event))
                if "merge_group" in on:
                    add("merge_group", on.lines.get("merge_group"), "merge_group trigger")
            elif "merge_group" in structure.get("events", []):
                add("merge_group", 1 + next((n for n, row in enumerate(text.split("\n")) if "merge_group" in row), 0),
                    "merge_group trigger")
            jobs = tree.get("jobs")
            for name, job in (jobs.items() if isinstance(jobs, dict) else []):
                strategy = job.get("strategy") if isinstance(job, dict) else None
                if isinstance(strategy, dict) and "matrix" in strategy and str(name) in test_jobs:
                    add("shard", strategy.lines.get("matrix"), "strategy.matrix in job %s" % name, name)
        elif provider in ("gitlab", "circleci"):
            parallel = "parallel" if provider == "gitlab" else "parallelism"
            for name, job in tree.items():
                if isinstance(job, dict) and parallel in job and str(name) in test_jobs:
                    add("shard", job.lines.get(parallel), "%s in job %s" % (parallel, name), name)
            if provider == "circleci" and isinstance(tree.get("jobs"), dict):
                for name, job in tree["jobs"].items():
                    if isinstance(job, dict) and "parallelism" in job and str(name) in test_jobs:
                        add("shard", job.lines.get("parallelism"), "parallelism in job %s" % name, name)
    for _name, _pr, steps in structure.get("jobs", []):
        for step in steps:
            if step.kind != "run":
                continue
            for kind, pattern, label in SPEED_RUN_PATTERNS:
                for m in pattern.finditer(step.text):
                    add(kind, step.line + step.text.count("\n", 0, m.start()), label, step.job)
    return found


# --------------------------------------------------------------------------
# Files a CI command points at: tox.ini, noxfile.py
# --------------------------------------------------------------------------

def parse_ini(text, base_line=1):
    """{section: {key: [(line, text)]}} of an INI text; the first piece of a value may be empty."""
    sections = {}
    current = None
    key = None
    for number, raw in enumerate(text.splitlines(), base_line):
        if not raw.strip() or raw.lstrip().startswith(("#", ";")):
            continue
        m = re.match(r"^\[(.+?)\]\s*$", raw)
        if m and raw[0] not in " \t":
            current = m.group(1).strip()
            sections.setdefault(current, {})
            key = None
            continue
        if current is None:
            continue
        if raw[0] in " \t" and key is not None:
            sections[current][key].append((number, raw.strip()))
            continue
        m = re.match(r"^([^\s=:][^=:]*?)\s*[=:]\s*(.*)$", raw)
        if m:
            key = m.group(1)
            sections[current][key] = [(number, m.group(2))]
    return sections


def expand_env_list(names):
    out = []
    for name in re.split(r",(?![^{]*\})|\n", names):
        name = name.strip()
        if name:
            out.extend(expand_braces(name))
    return out


TOX_SUBSTITUTIONS = [
    (re.compile(r"\{envpython\}"), "python"), (re.compile(r"\{envbindir\}/?"), ""),
    (re.compile(r"\{toxinidir\}/?"), "./"), (re.compile(r"\{posargs[^}]*\}"), ""),
    (re.compile(r"\{(?:envdir|envtmpdir|envsitepackagesdir|homedir)\}/?"), ""),
]


def tox_commands(sections, env):
    """[(line, command)] of an environment: commands_pre, commands, commands_post."""
    section = sections.get("testenv:" + env)
    if section is None:
        for name, body in sections.items():
            if name.startswith("testenv:") and env in expand_braces(name[len("testenv:"):]):
                section = body
                break
    base = sections.get("testenv", {})
    section = section if section is not None else {}
    factors = env.split("-")
    out = []
    for key in ("commands_pre", "commands", "commands_post"):
        pieces = section.get(key) or base.get(key) or []
        merged = []
        for number, text in pieces:
            m = re.match(r"^\{\[([^\]]+)\]([\w]+)\}$", text.strip())
            if m:
                merged.extend(sections.get(m.group(1), {}).get(m.group(2), []))
            else:
                merged.append((number, text))
        pending = None
        for number, text in merged:
            for pattern, replacement in TOX_SUBSTITUTIONS:
                text = pattern.sub(replacement, text)
            text = text.strip()
            if not text:
                continue
            if pending is not None:
                number, text = pending[0], pending[1] + " " + text
                pending = None
            if text.endswith("\\"):
                pending = (number, text[:-1].strip())
                continue
            m = re.match(r"^([!\w.,\-]+):\s+(.+)$", text)
            if m:
                tokens = m.group(1).split(",")
                include = any((t[1:] not in factors) if t.startswith("!") else (t in factors) for t in tokens)
                if not include:
                    continue
                text = m.group(2)
            if text.startswith("-"):
                text = text[1:].strip() + " || true"
            elif text.startswith("!"):
                text = text[1:].strip()
            out.append((number, text))
    return out


def nox_arguments(text):
    """Positional arguments of a session.run(...) call; a name or expression becomes "$VAR"."""
    parts = []
    depth = 0
    quote = None
    current = []
    for ch in text:
        if quote:
            current.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append("".join(current).strip())
            current = []
            continue
        current.append(ch)
    parts.append("".join(current).strip())
    argv = []
    for part in parts:
        if not part:
            continue
        if re.match(r"^[A-Za-z_]\w*\s*=(?!=)", part):
            break
        m = re.match(r"""^[fFrRbB]*(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)")$""", part)
        argv.append((m.group(1) if m.group(1) is not None else m.group(2)) if m else "$VAR")
    return argv


def parse_nox(text):
    """[{"name", "line", "runs": [(line, argv)]}] of the sessions of a noxfile, read as text only."""
    lines = text.splitlines()
    sessions = []
    decorator = None
    i = 0
    while i < len(lines):
        raw = lines[i]
        if re.match(r"^@(?:nox\.)?session\b", raw):
            end = _balanced_end("\n".join(lines[i:]), raw.find("(")) if "(" in raw else 0
            decorator = "\n".join(lines[i:])[:end] if end else raw
            i += max(1, decorator.count("\n") + 1)
            continue
        m = re.match(r"^def\s+(\w+)\s*\(", raw)
        if m and decorator is not None:
            name = m.group(1)
            named = re.search(r"""\bname\s*=\s*['"]([^'"]+)['"]""", decorator)
            if named:
                name = named.group(1)
            j = i + 1
            while j < len(lines) and (not lines[j].strip() or lines[j][0] in " \t" or lines[j].startswith("#")):
                j += 1
            body = "\n".join(lines[i + 1:j])
            runs = []
            for call in re.finditer(r"\bsession\.run(?:_always)?\(", body):
                end = _balanced_end(body, call.end() - 1)
                argv = nox_arguments(body[call.end():end - 1])
                if argv:
                    runs.append((i + 2 + body.count("\n", 0, call.start()), argv))
            sessions.append({"name": name, "line": i + 1, "runs": runs})
            decorator = None
            i = j
            continue
        if raw.strip() and not raw.startswith(("@", " ", "\t", "#")):
            decorator = None
        i += 1
    return sessions


# --------------------------------------------------------------------------
# Languages, test files, suppressions
# --------------------------------------------------------------------------

def language_of(rel):
    base = posixpath.basename(rel)
    if base.endswith(".gradle.kts"):
        return None
    ext = posixpath.splitext(base)[1].lower()
    return EXT_LANG.get(ext)


def is_test_path(language, rel):
    parts = rel.split("/")
    base = parts[-1]
    dirs = parts[:-1]
    if language == "python":
        return (base.startswith("test_") and base.endswith(".py")) or base.endswith("_test.py") \
            or base == "conftest.py" or "tests" in dirs or "test" in dirs
    if language == "typescript":
        return bool(re.search(r"\.(test|spec)\.[cm]?[jt]sx?$", base)) \
            or "__tests__" in dirs or "tests" in dirs or "test" in dirs
    if language == "rust":
        return "tests" in dirs
    if language in ("java", "kotlin"):
        return bool(re.search(r"(^|/)src/[A-Za-z]*[Tt]est/", rel))
    if language == "go":
        return base.endswith("_test.go")
    return False


def count_loc(data, file_size):
    """Non-blank lines; scaled up when only the start of the file was read."""
    loc = sum(1 for line in data.split(b"\n") if line.strip())
    if file_size > len(data) and len(data) > 0:
        loc = int(loc * (file_size / float(len(data))))
    return loc


TEST_DIR_NAMES = ("tests", "test", "__tests__", "spec")


def test_suite_path(rel, sub):
    """The folder of the test suite a test file belongs to.

    The first folder named tests, test, __tests__ or spec below the subproject
    (or workspace member) folder; a test file outside such a folder (a Go
    `_test.go`, a TypeScript `.test.ts` next to its source) belongs to the
    suite of the whole subproject, whose path is the subproject folder.
    """
    base = sub if sub not in (".", "") else ""
    below = rel[len(base) + 1:] if base and rel.startswith(base + "/") else rel
    dirs = below.split("/")[:-1]
    for index, name in enumerate(dirs):
        if name in TEST_DIR_NAMES:
            return "/".join(([base] if base else []) + dirs[:index + 1])
    return sub


def new_stats():
    return {"files": 0, "loc": 0, "test_files": 0, "test_loc": 0}


# --------------------------------------------------------------------------
# Subprojects
# --------------------------------------------------------------------------

def workspace_globs(repo, d):
    """Workspace member globs declared in directory d (package.json or pnpm-workspace.yaml)."""
    globs = []
    pkg = join(d, "package.json")
    if pkg in repo.file_set:
        obj, error = repo.json_file(pkg)
        if error is None and isinstance(obj, dict):
            ws = obj.get("workspaces")
            if isinstance(ws, dict):
                ws = ws.get("packages")
            if isinstance(ws, list):
                globs.extend(str(g) for g in ws if isinstance(g, str))
    pnpm = join(d, "pnpm-workspace.yaml")
    if pnpm in repo.file_set:
        in_packages = False
        for line in repo.text(pnpm).splitlines():
            if re.match(r"^packages\s*:", line):
                in_packages = True
            elif in_packages:
                m = re.match(r"^\s*-\s*['\"]?([^'\"#]+?)['\"]?\s*(#.*)?$", line)
                if m:
                    globs.append(m.group(1))
                elif line.strip() and not line.startswith((" ", "\t")):
                    in_packages = False
    return globs


def workspace_glob_regex(glob):
    glob = glob.strip()
    while glob.startswith("./"):
        glob = glob[2:]
    glob = glob.rstrip("/")
    out = []
    i = 0
    while i < len(glob):
        if glob.startswith("**", i):
            out.append(".*")
            i += 2
        elif glob[i] == "*":
            out.append("[^/]*")
            i += 1
        else:
            out.append(re.escape(glob[i]))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def npm_workspaces(repo):
    """{root dir: [member dirs]} of the package.json and pnpm workspaces."""
    package_dirs = [dir_of(rel) for rel in repo.by_name.get("package.json", []) if not rel.startswith("../")]
    result = {}
    for d in package_dirs:
        members = set()
        for glob in workspace_globs(repo, d):
            if glob.startswith("!"):
                continue
            regex = workspace_glob_regex(glob)
            for other in package_dirs:
                if other == d or (d != "." and not other.startswith(d + "/")):
                    continue
                if regex.match(other if d == "." else other[len(d) + 1:]):
                    members.add(other)
        if members:
            result[d] = sorted(members)
    return result


def toml_array_strings(text, section, key):
    """The quoted items of `key = [...]` inside [section]; None when the key is absent."""
    in_section = False
    collecting = False
    items = []
    found = False
    for line in text.splitlines():
        line = re.sub(r"\s#.*$", "", line)
        if not collecting:
            m = SECTION_RE.match(line)
            if m:
                in_section = m.group(1).strip() == section
                continue
            if not in_section:
                continue
            m = re.match(r"^\s*" + re.escape(key) + r"\s*=\s*\[(.*)$", line)
            if not m:
                continue
            found = True
            collecting = True
            line = m.group(1)
        items.extend(a or b for a, b in re.findall(r"\"([^\"]+)\"|'([^']+)'", line))
        bare = re.sub(r"\"[^\"]*\"|'[^']*'", "", line)
        if "]" in bare:
            collecting = False
    return items if found else None


def declared_members(repo, d, found):
    """(kind, manifest, [member dirs]) of the workspace rooted at d, or None.

    Cargo [workspace] members, Maven <modules>, Gradle include() in settings,
    Go go.work use, and package.json or pnpm workspaces.
    """
    def under(path):
        return path if d == "." else d + "/" + path

    cargo = join(d, "Cargo.toml")
    if cargo in repo.file_set:
        text = repo.text(cargo)
        members = toml_array_strings(text, "workspace", "members")
        if members is not None:
            excluded = [workspace_glob_regex(g) for g in toml_array_strings(text, "workspace", "exclude") or []]
            result = []
            for glob in members:
                regex = workspace_glob_regex(glob)
                for other, entry in found.items():
                    relative = other if d == "." else other[len(d) + 1:]
                    if other != d and (d == "." or other.startswith(d + "/")) and regex.match(relative) \
                            and join(other, "Cargo.toml") in entry["manifests"] \
                            and not any(e.match(relative) for e in excluded):
                        result.append(other)
            return "cargo", cargo, result
    pom = join(d, "pom.xml")
    if pom in repo.file_set:
        modules = re.findall(r"<module>\s*([^<\s]+)\s*</module>", repo.text(pom))
        if modules:
            result = []
            for module in modules:
                module = posixpath.normpath(under(posixpath.dirname(module) if module.endswith(".xml") else module))
                if module in repo.dirs and module != d:
                    result.append(module)
            return "maven", pom, result
    for name in ("settings.gradle", "settings.gradle.kts"):
        settings = join(d, name)
        if settings in repo.file_set:
            result = []
            for call in re.finditer(r"\binclude\s*\(?\s*((?:['\"][^'\"]+['\"]\s*,?\s*)+)", repo.text(settings)):
                for name_ in re.findall(r"['\"]([^'\"]+)['\"]", call.group(1)):
                    member = posixpath.normpath(under(name_.strip(":").replace(":", "/")))
                    if member in repo.dirs and member != d:
                        result.append(member)
            if result:
                return "gradle", settings, result
    work = join(d, "go.work")
    if work in repo.file_set:
        text = repo.text(work)
        used = re.findall(r"^\s*use\s+(\S+)\s*$", text, re.M)
        for block in re.findall(r"^\s*use\s*\(([^)]*)\)", text, re.M | re.S):
            used.extend(re.sub(r"\s*//.*$", "", l).strip() for l in block.splitlines()
                        if re.sub(r"\s*//.*$", "", l).strip())
        result = [posixpath.normpath(under(u.strip("\"'"))) for u in used]
        result = [m for m in result if m in repo.dirs and m != d]
        if result:
            return "go", work, result
    members = set()
    for glob in workspace_globs(repo, d):
        if glob.startswith("!"):
            continue
        regex = workspace_glob_regex(glob)
        for other in found:
            relative = other if d == "." else other[len(d) + 1:]
            if other != d and (d == "." or other.startswith(d + "/")) and regex.match(relative):
                members.add(other)
    if members:
        kind = "pnpm" if join(d, "pnpm-workspace.yaml") in repo.file_set else "npm"
        return kind, join(d, "package.json"), sorted(members)
    return None


def find_subprojects(repo):
    """({dir: {"manifests": [rel...], "languages": set}}, {root: workspace}) from the manifest files.

    A workspace root is one subproject; its members are listed in the workspace
    ({"kind", "manifest", "members": [dirs], "entries": {dir: entry}}) and are not
    subprojects of their own.
    """
    found = {}
    for name, language in MANIFESTS.items():
        for rel in repo.by_name.get(name, []):
            if rel.startswith("../"):
                continue
            d = dir_of(rel)
            entry = found.setdefault(d, {"manifests": [], "languages": set()})
            entry["manifests"].append(rel)
            entry["languages"].add(language)
            if name in ("build.gradle", "build.gradle.kts", "pom.xml"):
                entry["languages"].discard("java")
                text = repo.text(rel)
                entry["languages"].add("kotlin" if re.search(r"kotlin", text, re.I) else "java")
    workspaces = {}
    for d in sorted(found, key=lambda x: (x.count("/"), x)) + sorted(
            {dir_of(r) for n in ("settings.gradle", "settings.gradle.kts") for r in repo.by_name.get(n, [])
             if not r.startswith("../") and dir_of(r) not in found}):
        declared = declared_members(repo, d, found)
        if declared is None:
            continue
        kind, manifest, members = declared
        workspaces[d] = {"kind": kind, "manifest": manifest, "members": sorted(set(members))}
        if d not in found:
            found[d] = {"manifests": [manifest], "languages": set()}
    claimed = {}
    for root in sorted(workspaces, key=lambda x: (x.count("/"), x)):
        if root in claimed:
            outer = claimed[root]
            workspaces[outer]["members"] = sorted(set(workspaces[outer]["members"]) | set(workspaces[root]["members"]))
            for member in workspaces[root]["members"]:
                claimed[member] = outer
            continue
        for member in workspaces[root]["members"]:
            claimed.setdefault(member, root)
    for root in [r for r in workspaces if r in claimed]:
        del workspaces[root]
    for root, workspace in workspaces.items():
        workspace["members"] = [m for m in workspace["members"] if claimed.get(m) == root and m != root]
        workspace["entries"] = {m: found.get(m, {"manifests": [], "languages": set()}) for m in workspace["members"]}
    for member in claimed:
        found.pop(member, None)
    return found, workspaces


README_KNOWN_PROGRAMS = {
    "npm", "pnpm", "yarn", "bun", "npx", "pnpx", "bunx", "pip", "pip3", "python", "python3", "pytest", "uv", "uvx",
    "poetry", "pdm", "pipx", "hatch", "tox", "nox", "make", "gmake", "just", "cargo", "go", "mvn", "mvnw", "gradle",
    "gradlew", "pre-commit", "ruff", "black", "isort", "mypy", "pyright", "flake8", "pylint", "eslint", "prettier",
    "biome", "tsc", "jest", "vitest", "docker", "docker-compose", "node", "deno", "golangci-lint", "gofmt", "bundle",
    "rake",
}
README_IGNORED = {"echo", "export", "source", ".", "true", "false", ":", "exit", "set", "unset", "alias", "read",
                  "printf", "test", "[", "ls", "cat", "mkdir", "cp", "mv", "rm", "touch", "chmod", "sleep", "pwd",
                  "open", "tee", "grep", "sed", "head", "tail"}
README_PLACEHOLDER = re.compile(r"<[A-Za-z][\w\- ]*>|(?<![\w./])\.\.\.(?![\w./])|…")
README_STANDALONE = {"pytest", "tox", "nox", "make", "pre-commit", "mypy", "ruff", "eslint", "prettier", "tsc", "jest",
                     "vitest"}
CARGO_BUILTIN = {
    "add", "bench", "build", "b", "check", "c", "clean", "clippy", "doc", "d", "fetch", "fix", "fmt",
    "generate-lockfile", "help", "init", "install", "locate-project", "login", "logout", "metadata", "miri", "new",
    "owner", "package", "pkgid", "publish", "read-manifest", "remove", "report", "run", "r", "rustc", "rustdoc",
    "search", "test", "t", "tree", "uninstall", "update", "vendor", "verify-project", "version", "yank",
}
CARGO_PLUGINS = {
    "nextest", "llvm-cov", "tarpaulin", "deny", "audit", "machete", "udeps", "expand", "watch", "make", "outdated",
    "bloat", "fuzz", "insta", "release", "edit", "hack", "geiger", "vet", "careful", "semver-checks", "binstall",
    "zigbuild", "leptos", "tauri", "component", "generate", "xtask", "mutants", "shear", "dist", "sqlx", "diesel",
}
GO_SUBCOMMANDS = {"bug", "build", "clean", "doc", "env", "fix", "fmt", "generate", "get", "install", "list", "mod",
                  "work", "run", "telemetry", "test", "tool", "version", "vet", "help"}
GRADLE_STANDARD_TASKS = {
    "assemble", "build", "check", "clean", "test", "jar", "javadoc", "run", "bootRun", "tasks", "help", "dependencies",
    "projects", "properties", "wrapper", "init", "classes", "testClasses", "compileJava", "compileKotlin", "bootJar",
    "publish", "publishToMavenLocal", "installDist", "distZip", "dependencyInsight", "buildEnvironment", "components",
    "outgoingVariants", "resolvableConfigurations",
}
PYTHON_STDLIB_MODULES = {
    "pip", "venv", "http", "unittest", "json", "timeit", "cProfile", "profile", "pdb", "doctest", "zipapp", "ensurepip",
    "compileall", "py_compile", "site", "this", "sqlite3", "tarfile", "zipfile", "tokenize", "trace", "calendar",
    "uuid", "base64", "webbrowser", "pydoc", "pickle", "platform", "sysconfig", "wsgiref", "xml", "asyncio", "ast",
    "dis", "gzip", "glob", "shlex", "tkinter", "turtle", "cmd", "code", "codecs", "csv",
}

# --------------------------------------------------------------------------
# Dependencies
# --------------------------------------------------------------------------

def toml_array_count(text, section, key):
    """Quoted items in `key = [...]` inside [section]; None when the key is absent."""
    in_section = False
    collecting = False
    count = 0
    found = False
    for line in text.splitlines():
        line = re.sub(r"\s#.*$", "", line)
        if not collecting:
            m = SECTION_RE.match(line)
            if m:
                in_section = m.group(1).strip() == section
                continue
            if not in_section:
                continue
            m = re.match(r"^\s*" + re.escape(key) + r"\s*=\s*\[(.*)$", line)
            if not m:
                continue
            found = True
            collecting = True
            line = m.group(1)
        count += len(re.findall(r"\"[^\"]+\"|'[^']+'", line))
        bare = re.sub(r"\"[^\"]*\"|'[^']*'", "", line)
        if "]" in bare:
            collecting = False
    return count if found else None


def toml_section_entries(text, section_prefix):
    """Number of `name = ...` lines in [section] plus [section.name] tables."""
    count = 0
    in_section = False
    for line in text.splitlines():
        m = SECTION_RE.match(line)
        if m:
            header = m.group(1).strip()
            if header == section_prefix:
                in_section = True
            elif header.startswith(section_prefix + "."):
                in_section = False
                count += 1
            else:
                in_section = False
            continue
        if in_section and re.match(r"^\s*[A-Za-z0-9_\-]+\s*=", line):
            count += 1
    return count


def count_dependencies(repo, d, manifests):
    direct = 0
    dev = 0
    files = []
    for rel in manifests:
        base = posixpath.basename(rel)
        text = repo.text(rel)
        if base == "pyproject.toml":
            n = toml_array_count(text, "project", "dependencies")
            if n is not None:
                direct += n
                files.append(rel)
        elif base == "package.json":
            obj, error = repo.json_file(rel)
            if error is None and isinstance(obj, dict):
                direct += len(obj.get("dependencies") or {})
                dev += len(obj.get("devDependencies") or {})
                files.append(rel)
        elif base == "Cargo.toml":
            direct += toml_section_entries(text, "dependencies")
            dev += toml_section_entries(text, "dev-dependencies")
            files.append(rel)
        elif base == "go.mod":
            block = False
            for line in text.splitlines():
                stripped = line.strip()
                if stripped.startswith("require ("):
                    block = True
                elif block and stripped == ")":
                    block = False
                elif (block or stripped.startswith("require ")) and stripped and \
                        not stripped.startswith("//") and "// indirect" not in stripped:
                    direct += 1
            files.append(rel)
        elif base == "pom.xml":
            body = re.sub(r"<dependencyManagement>.*?</dependencyManagement>", "", text, flags=re.S)
            deps = re.findall(r"<dependency>.*?</dependency>", body, flags=re.S)
            for dep in deps:
                if re.search(r"<scope>\s*test\s*</scope>", dep):
                    dev += 1
                else:
                    direct += 1
            files.append(rel)
        elif base in ("build.gradle", "build.gradle.kts"):
            for line in text.splitlines():
                m = re.match(r"^\s*(implementation|api|compileOnly|runtimeOnly|kapt|annotationProcessor"
                             r"|testImplementation|testRuntimeOnly|testCompileOnly)\b", line)
                if m:
                    if m.group(1).startswith("test"):
                        dev += 1
                    else:
                        direct += 1
            files.append(rel)
    reqs = [r for r in sorted(repo.by_dir.get(d, [])) if re.match(r"^requirements[\w.\-]*\.txt$", r)]
    for name in reqs:
        rel = join(d, name)
        n = sum(1 for line in repo.text(rel).splitlines()
                if line.strip() and not line.strip().startswith(("#", "-")))
        if "dev" in name or "test" in name:
            dev += n
        else:
            direct += n
        files.append(rel)
    return {"direct": direct, "dev": dev, "files": files}


# --------------------------------------------------------------------------
# The detection pass
# --------------------------------------------------------------------------

def strip_jsonc(text):
    """Remove // and /* */ comments and trailing commas outside strings."""
    out = []
    i = 0
    n = len(text)
    in_str = False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 1
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
            out.append(ch)
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
            continue
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 1
        else:
            out.append(ch)
        i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def tsconfig_info(repo, rel):
    text = repo.text(rel)
    info = {"strict": None, "extends": None}
    try:
        obj = json.loads(strip_jsonc(text))
        if isinstance(obj, dict):
            options = obj.get("compilerOptions")
            if isinstance(options, dict) and isinstance(options.get("strict"), bool):
                info["strict"] = options["strict"]
            ext = obj.get("extends")
            if isinstance(ext, (str, list)):
                info["extends"] = ext
        return info
    except ValueError:
        if re.search(r'"strict"\s*:\s*true', text):
            info["strict"] = True
        return info


# --------------------------------------------------------------------------
# Documents: the document files of a repository and the links between them (doc_links)
# --------------------------------------------------------------------------

DOCUMENT_EXTENSIONS = (".md", ".mdx", ".markdown", ".rst", ".adoc")
LINKED_EXTENSIONS = (".md", ".mdx", ".markdown")   # the files whose links are read
ROUTE_EXTENSIONS = (".md", ".mdx")                 # `guide` also names guide.md: the route of a docs site
# Files of these names (any case, any extension) and everything under .github/ are the
# housekeeping of a code repository, not documents.
HOUSEKEEPING_NAMES = ("changelog", "changes", "history", "license", "licence", "copying", "notice",
                      "contributing", "security", "code_of_conduct")
DOCUMENTS_MIN_FILES = 5         # fewer document files: not a documents repository
DOCUMENTS_MAX_LOC = 300         # this many code lines or more: a code repository
# Source files beyond the six languages: code for the documents rule. Data and config formats
# (YAML, JSON, TOML, XML) are not here.
CODE_EXT = frozenset(OTHER_EXT) | frozenset((
    ".tf", ".tfvars", ".hcl", ".sh", ".bash", ".zsh", ".ps1", ".sql", ".lua", ".dart", ".r", ".m", ".pl", ".ex",
    ".exs", ".erl", ".hs", ".clj", ".groovy", ".scala", ".swift", ".php", ".rb", ".cs", ".c", ".h", ".cc", ".cpp",
    ".hpp", ".vue", ".svelte"))
CODE_NAMES = ("Dockerfile", "Makefile", "GNUmakefile", "makefile")
COMPILED_MANIFESTS = ("Cargo.toml", "go.mod", "go.work", "pom.xml", "build.gradle", "build.gradle.kts")
COMMAND_SPECS = ("package.json::bin", "pyproject.toml::[project.scripts]")
WHY_NOT_CAP = 10
DOC_LINK_FILES = 2000
DOC_LINK_FILE_BYTES = 1024 * 1024
DOC_LINK_BYTES = 16 * 1024 * 1024
DOC_LINK_MAX = 100000
DOC_LINK_BROKEN_CAP = 50
DOC_LINK_TARGET_CHARS = 200
DOC_LINK_PARTS = 64             # a target of more parts is not looked up
SCHEME_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+.-")
WORD_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")


def is_document(rel):
    """rel is a document file: by extension, and not the housekeeping of a code repository."""
    stem, ext = posixpath.splitext(posixpath.basename(rel))
    if ext.lower() not in DOCUMENT_EXTENSIONS:
        return False
    stem = stem.lower().replace("-", "_")
    return not (rel.startswith(".github/") or stem in HOUSEKEEPING_NAMES or stem.startswith(("license", "licence")))


def is_code_file(rel):
    """rel is a source file for the documents rule, in a language beyond the six."""
    base = posixpath.basename(rel)
    return posixpath.splitext(base)[1].lower() in CODE_EXT or base in CODE_NAMES or base.startswith("Dockerfile.")


def link_destination(line, start, closes, inline=True):
    """(target or None, the position after it, whether a ">" may still follow) for a link
    destination that starts at `start`.

    `<target>` may hold spaces; it is a destination only when it has a "/" or a "." (else it is
    a placeholder such as <url>). Any other target ends at white space or at the ")" that
    closes the link; "(" and ")" inside it pair up. After the destination comes the ")" of an
    inline link or a title in quotes or brackets; a reference definition (inline false) may
    also end with its line. Anything else, `[a](my file.md)` or `[note]: see below`, is no link.
    """
    size = len(line)
    while start < size and line[start] in " \t":
        start += 1
    if start >= size:
        return None, size, closes
    if line[start] == "<":
        end = line.find(">", start + 1) if closes else -1
        if end < 0:
            return None, start + 1, False
        inner = line[start + 1:end]
        end += 1
        if "/" not in inner and "." not in inner:
            return None, end, closes
    else:
        depth = 0
        end = start
        while end < size:
            ch = line[end]
            if ch in " \t":
                break
            if ch == "(":
                depth += 1
            elif ch == ")":
                if depth == 0:
                    break
                depth -= 1
            end += 1
        inner = line[start:end]
    after = end
    while after < size and line[after] in " \t":
        after += 1
    if inline:
        follows = after < size and (line[after] == ")" or (after > end and line[after] in "\"'("))
    else:
        follows = after >= size or (after > end and line[after] in "\"'(")
    return (inner or None) if follows else None, end, closes


def markdown_link_targets(prose):
    """The link targets of one prose line of markdown_prose, as written: of the inline links and
    images (`[text](target)`), or of a reference definition (`[id]: target`; `[^1]:` is a footnote).

    One pass over the line, no regular expression: linear in the line. The brackets are paired
    with a stack, so the "[" of each "](" is known: a "[" straight after an ASCII letter, a digit
    or "_" (`array[i](x)`) opens no link, and neither does "](" with no "[" before it.
    """
    lead = len(prose) - len(prose.lstrip(" "))
    if lead <= 3 and prose.startswith("[", lead) and not prose.startswith("[^", lead):
        close = prose.find("]", lead)
        if close > lead + 1 and prose.startswith("]:", close):
            target = link_destination(prose, close + 2, True, inline=False)[0]
            return [target] if target else []
    out = []
    stack = []
    closes = True
    opens = prose.find("[")
    at = prose.find("]")
    while at >= 0:
        if 0 <= opens < at:
            stack.append(opens)
            opens = prose.find("[", opens + 1)
            continue
        opener = stack.pop() if stack else -1
        if opener >= 0 and prose.startswith("(", at + 1):
            before = opener - 1 if opener > 0 and prose[opener - 1] == "!" else opener
            if before == 0 or prose[before - 1] not in WORD_CHARS:
                target, _end, closes = link_destination(prose, at + 2, closes)
                if target:
                    out.append(target)
        at = prose.find("]", at + 1)
    return out


def indented_code_lines(lines):
    """The numbers (from 1) of the lines that are indented code: indented by four spaces or a tab,
    after a blank line (or after another such line), outside a list. A list starts at a line
    with a list marker and ends at a line that is indented less than two spaces after a blank
    line. Linear; an approximation of CommonMark that reads a list item's continuation as prose."""
    out = set()
    in_list = False
    in_code = False
    blank = True
    for number, raw in enumerate(lines, 1):
        text = raw.lstrip(" \t")
        if not text:
            blank = True
            continue
        lead = raw[:len(raw) - len(text)]
        indent = 4 if "\t" in lead else len(lead)
        if indent >= 4 and not in_list and (blank or in_code):
            out.add(number)
            in_code = True
        else:
            in_code = False
            marker = text[:2] in ("- ", "* ", "+ ")
            if not marker and text[0].isdigit():
                digits = len(text[:10]) - len(text[:10].lstrip("0123456789"))
                marker = text[digits:digits + 2] in (". ", ") ")
            if marker:
                in_list = True
            elif blank and indent < 2:
                in_list = False
        blank = False
    return out


def link_path(target):
    """The path that a link target names inside the repository, or None when it is out of scope.

    Out of scope: a URL scheme (http:, mailto:, tel:), "//host", a bare "#fragment" or "?query"
    and a template placeholder ("{{", "{%", "${", "<", ">"). The fragment and the query are cut,
    then the path is percent-decoded.
    """
    if target.startswith(("#", "//")) or any(mark in target for mark in ("{{", "{%", "${", "<", ">")):
        return None
    colon = target.find(":")
    if colon > 0 and target[0].isalpha() and all(ch in SCHEME_CHARS for ch in target[:colon]):
        return None
    cut = len(target)
    for mark in "#?":
        at = target.find(mark)
        if 0 <= at < cut:
            cut = at
    return urllib.parse.unquote(target[:cut]) or None


# --------------------------------------------------------------------------
# Agent instructions (agent_docs): Markdown as text, language names, decision targets
# --------------------------------------------------------------------------

AGENT_LINE_MAX = 2000           # a longer line is not prose; it is not read
AGENT_HEADING_MAX = 60          # a longer heading is a sentence, not a section title
AGENT_LIST_CAP = 20             # pointers
AGENT_STALE_SCAN_CAP = 2000     # inline code spans checked for stale paths
AGENT_IMPORT_CAP = 200          # recorded @imports
AGENT_PATHS_PER_FILE = 500      # imports and candidate pointers read from one file
AGENT_IMPORT_CHARS = 200000     # of an imported file; the other files as far as Repo.text reads (1 MB)
DOC_EXTENSIONS = ("", ".md", ".mdx", ".rst", ".adoc", ".txt")
FENCE_RE = re.compile(r"^[ \t>]*(`{3,}|~{3,})")


def split_inline_code(line):
    """(the line with each inline code span replaced by a space, [the code texts]).

    Backtick runs pair with the next run of the same length, as in CommonMark. One pass over
    the runs: linear in the line.
    """
    if "`" not in line:
        return line, []
    runs = [(m.start(), m.end()) for m in re.finditer(r"`+", line)]
    closer = [None] * len(runs)
    later = {}
    for index in range(len(runs) - 1, -1, -1):
        length = runs[index][1] - runs[index][0]
        closer[index] = later.get(length)
        later[length] = index
    prose, code, pos, index = [], [], 0, 0
    while index < len(runs):
        end = closer[index]
        if end is None:
            index += 1
            continue
        prose.append(line[pos:runs[index][0]])
        code.append(line[runs[index][1]:runs[end][0]].strip())
        pos = runs[end][1]
        index = end + 1
    prose.append(line[pos:])
    return " ".join(prose), code


def markdown_prose(text, skipped=None):
    """[(line number, line, prose, [inline code])] for the lines of a Markdown text that are read.
    The lines that are too long are appended to `skipped` when it is a list.

    Left out: fenced code blocks (``` or ~~~, also indented or behind ">"; an unclosed fence
    runs to the end), HTML comments (<!-- ... -->, over several lines too; an unclosed one runs
    to the end) and lines longer than AGENT_LINE_MAX. line is the text without comments, prose
    is line without its inline code. Linear in the text.
    """
    out = []
    fence = None
    in_comment = False
    if text.startswith("﻿"):
        text = text[1:]
    for number, raw in enumerate(text.splitlines(), 1):
        if not raw or raw.isspace():
            continue
        if in_comment:
            end = raw.find("-->")
            if end < 0:
                continue
            raw = raw[end + 3:]
            in_comment = False
        else:
            m = FENCE_RE.match(raw)
            if fence is not None:
                if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and not raw[m.end():].strip():
                    fence = None
                continue
            if m:
                fence = m.group(1)
                continue
        if "<!--" in raw:
            kept = []
            pos = 0
            while True:
                start = raw.find("<!--", pos)
                if start < 0:
                    kept.append(raw[pos:])
                    break
                kept.append(raw[pos:start])
                end = raw.find("-->", start + 4)
                if end < 0:
                    in_comment = True
                    break
                pos = end + 3
            raw = " ".join(kept)
        if len(raw) > AGENT_LINE_MAX:
            if skipped is not None:
                skipped.append(raw)
            continue
        prose, code = split_inline_code(raw)
        out.append((number, raw, prose, code))
    return out


def markdown_headings(lines):
    """[{line, text}] from markdown_prose lines: ATX headings (# Title), setext headings (a line
    over === or ---) and a line that is one bold phrase (**Title**), each at most
    AGENT_HEADING_MAX characters."""
    out = []
    for index, (number, raw, _prose, _code) in enumerate(lines):
        text = None
        m = re.match(r"^ {0,3}#{1,6}\s+(.*)$", raw)
        stripped = raw.strip()
        if m:
            text = m.group(1).rstrip().rstrip("#").rstrip()
        elif stripped and index + 1 < len(lines) and lines[index + 1][0] == number + 1 and \
                re.match(r"^ {0,3}(={3,}|-{3,})[ \t]*$", lines[index + 1][1]) and \
                not re.match(r"^(={3,}|-{3,})$", stripped):
            text = stripped
        else:
            bold = stripped.rstrip(":：")
            for mark in ("**", "__"):
                if len(bold) > 4 and bold.startswith(mark) and bold.endswith(mark) and mark not in bold[2:-2]:
                    text = bold[2:-2].rstrip(":：").strip()
        if text and len(text) <= AGENT_HEADING_MAX:
            out.append({"line": number, "text": text})
    return out


STACK_HEAD = re.compile(r"(?<![A-Za-z])tech(?:nology|nical)?[ -]?stacks?(?![A-Za-z])|技术栈|技術棧|技术选型|技術選型", re.I)
STACK_HEAD_START = re.compile(r"^(?:stack|technologies)(?:$|\s*(?:and(?![A-Za-z])|[&,/:：]|与|和|及))", re.I)
DECISIONS_HEAD = re.compile(
    r"architectur(?:e|al) decisions?|design decisions?|decision (?:records?|log)|"
    r"(?<![A-Za-z0-9])adrs?(?![A-Za-z0-9])|架构决策|架構決策|设计决策|設計決策|决策记录|決策記錄", re.I)


def stack_heading(text):
    """A heading text that titles the tech stack: says "tech stack" (technology, technical, 技术栈,
    技术选型), or starts with "Stack" or "Technologies" and goes on with nothing, "and", "&", ",", "/" or ":"."""
    plain = re.sub(r"^[\W\d_]+|[\W_]+$", "", text[:AGENT_HEADING_MAX])
    return bool(STACK_HEAD.search(plain) or STACK_HEAD_START.match(plain))


# How the prose of an agent instruction file names a language. The names are whole ASCII words, so
# they also count next to Chinese text. No abbreviations (ts, js, py). "go" is an English verb:
# see go_named.
LANGUAGE_NAMES = {
    "python": r"(?i:python)[\d.]*",
    "typescript": r"(?i:typescript|javascript|node\.?js)",
    "rust": r"(?i:rust)",
    "java": r"(?i:java)[\d.]*",
    "go": r"(?i:golang)",
    "kotlin": r"(?i:kotlin)",
}
LANGUAGE_NAME_RES = {lang: re.compile(r"(?<![A-Za-z0-9_])(?:%s)(?![A-Za-z0-9_])" % names)
                     for lang, names in LANGUAGE_NAMES.items()}
GO_WORD = re.compile(r"(?<![A-Za-z0-9_\-])Go(?![A-Za-z0-9_])")
NO_SLASH = re.compile(r"(?<![A-Za-z])[Nn][Oo]/$")
GO_VERB = re.compile(r"[ \t]+(?:to|ahead|back|through|into|over|straight|read|check|see|look|find|ask|"
                     r"and[ \t]+(?:read|check|see|look|find|ask|run|open|get|then))(?![A-Za-z0-9_])")
SENTENCE_END = ".!?:;。！？：；"
PRIMARY_LANGUAGE_SHARE = 0.2


def go_named(text):
    """The text names Go the language: "Go" with a capital as a word.

    Not the verb: "Go" that opens a line, a list item or a sentence and is followed on the same
    line by "to", "ahead", "back", "and read" and the like. Not in "No-Go", "No/Go" or
    "Go/No-Go"; "Python/Go" and "Go/Python" name it.
    """
    for line in text.splitlines():
        for found in GO_WORD.finditer(line):
            before = line[:found.start()].rstrip(" \t")
            after = line[found.end():]
            if after[:3].lower() == "/no" or NO_SLASH.search(line[:found.start()]):
                continue
            opens = not before or before[-1] in SENTENCE_END or \
                bool(re.match(r"^[ \t>]*(?:[-*+]|\d{1,3}[.)])?$", before))
            if opens and GO_VERB.match(after):
                continue
            return True
    return False


def primary_languages(languages):
    """The languages with PRIMARY_LANGUAGE_SHARE or more of the source lines (of all lines when only tests exist)."""
    for keys in (("loc",), ("loc", "test_loc")):
        lines = {lang: sum((languages.get(lang) or {}).get(key, 0) for key in keys) for lang in LANGUAGES}
        total = sum(lines.values())
        if total:
            return [lang for lang in LANGUAGES if lines[lang] and lines[lang] >= PRIMARY_LANGUAGE_SHARE * total]
    return []


def languages_named(text, languages):
    """[(language, True when the text names it)] for the given languages. text is prose: no code."""
    return [(lang, bool(LANGUAGE_NAME_RES[lang].search(text)) or (lang == "go" and go_named(text)))
            for lang in languages]


# Where architecture decisions are recorded, by name (agent_docs.decisions.pointers). "design" is
# also the name of UI code (src/design/tokens.ts): it counts only at the top level and directly
# under a docs folder.
DECISION_SEGMENTS = ("adr", "adrs", "decisions", "architecture-decisions", "architecture")
DECISION_WORDS = ("adr", "decisions", "architecture", "design")     # one is in every such path
DESIGN_PARENTS = ("docs", "doc")


def decision_target(target, folder=False):
    """The path is named like the place where architecture decisions are recorded.

    A folder or file named adr, adrs, decisions, architecture-decisions or architecture at any
    depth, docs/architecture*, or design at the top level or directly under docs/ or doc/. A file
    counts by its name without the extension, and only as a document (DOC_EXTENSIONS or no
    extension): app/decisions/models.py and design/logo.svg are not such places. folder says
    that the path is a folder, whatever its name ends with.
    """
    low = target.lower().strip("/")
    parts = low.split("/")
    stem, extension = (parts[-1], "") if folder else posixpath.splitext(parts[-1])
    if extension not in DOC_EXTENSIONS:
        return False
    names = parts[:-1] + [stem]
    if low.startswith("docs/architecture") or any(name in DECISION_SEGMENTS for name in names):
        return True
    below = names[1:] if names[0] in DESIGN_PARENTS else names
    return bool(below) and below[0] == "design"


# --------------------------------------------------------------------------
# Dependency facts: test techniques, LLM SDKs, evals and the assurance signal
# --------------------------------------------------------------------------

# (group, kind, tool, ecosystem, name). A name that ends in "*" or "/" is a prefix. Python names are
# lower case with "-" for "_" and ".", Rust names lower case with "-" for "_", Go module paths lower case,
# npm names exact. Java and Kotlin: the name is a text that starts a word of a build file.
DEPENDENCY_FACTS = [
    ("technique", "property", "hypothesis", "py", "hypothesis"),
    ("technique", "property", "fast-check", "npm", "fast-check"),
    ("technique", "property", "proptest", "cargo", "proptest"),
    ("technique", "property", "quickcheck", "cargo", "quickcheck*"),
    ("technique", "property", "jqwik", "jvm", "jqwik"),
    ("technique", "property", "kotest-property", "jvm", "kotest-property"),
    ("technique", "property", "gopter", "go", "github.com/leanovate/gopter"),
    ("technique", "property", "rapid", "go", "pgregory.net/rapid"),
    ("technique", "fuzz", "atheris", "py", "atheris"),
    ("technique", "fuzz", "cargo-fuzz", "cargo", "libfuzzer-sys"),
    ("technique", "fuzz", "cargo-fuzz", "cargo", "cargo-fuzz"),
    ("technique", "fuzz", "jazzer", "jvm", "jazzer"),
    ("technique", "fuzz", "jazzer-js", "npm", "@jazzer.js/"),
    ("technique", "snapshot", "syrupy", "py", "syrupy"),
    ("technique", "snapshot", "pytest-snapshot", "py", "pytest-snapshot"),
    ("technique", "snapshot", "snapshottest", "py", "snapshottest"),
    ("technique", "snapshot", "approvaltests", "py", "approvaltests"),
    ("technique", "snapshot", "insta", "cargo", "insta"),
    ("technique", "snapshot", "approvaltests", "jvm", "approvaltests"),
    ("technique", "contract", "pact", "py", "pact-python"),
    ("technique", "contract", "pact", "npm", "@pact-foundation/"),
    ("technique", "contract", "pact", "cargo", "pact-consumer"),
    ("technique", "contract", "pact", "cargo", "pact-verifier"),
    ("technique", "contract", "pact", "jvm", "au.com.dius.pact"),
    ("technique", "contract", "pact", "go", "github.com/pact-foundation/pact-go"),
    ("technique", "mutation", "mutmut", "py", "mutmut"),
    ("technique", "mutation", "cosmic-ray", "py", "cosmic-ray"),
    ("technique", "mutation", "stryker", "npm", "@stryker-mutator/"),
    ("technique", "mutation", "pitest", "jvm", "pitest"),
    ("llm", "sdk", "anthropic", "py", "anthropic"),
    ("llm", "sdk", "openai", "py", "openai"),
    ("llm", "sdk", "google-genai", "py", "google-genai"),
    ("llm", "sdk", "google-generativeai", "py", "google-generativeai"),
    ("llm", "sdk", "litellm", "py", "litellm"),
    ("llm", "sdk", "mistralai", "py", "mistralai"),
    ("llm", "sdk", "cohere", "py", "cohere"),
    ("llm", "sdk", "langchain", "py", "langchain*"),
    ("llm", "sdk", "llama-index", "py", "llama-index*"),
    ("llm", "sdk", "@anthropic-ai/sdk", "npm", "@anthropic-ai/sdk"),
    ("llm", "sdk", "openai", "npm", "openai"),
    ("llm", "sdk", "@google/genai", "npm", "@google/genai"),
    ("llm", "sdk", "ai", "npm", "ai"),
    ("llm", "sdk", "@ai-sdk", "npm", "@ai-sdk/"),
    ("llm", "sdk", "langchain", "npm", "langchain"),
    ("llm", "sdk", "@langchain", "npm", "@langchain/"),
    ("llm", "sdk", "anthropic-sdk-go", "go", "github.com/anthropics/anthropic-sdk-go"),
    ("llm", "sdk", "go-openai", "go", "github.com/sashabaranov/go-openai"),
    ("llm", "sdk", "openai-go", "go", "github.com/openai/openai-go"),
    ("llm", "sdk", "async-openai", "cargo", "async-openai"),
    ("llm", "sdk", "anthropic-java", "jvm", "com.anthropic"),
    ("llm", "sdk", "openai-java", "jvm", "com.openai"),
    ("eval", "dependency", "inspect-ai", "py", "inspect-ai"),
    ("eval", "dependency", "deepeval", "py", "deepeval"),
    ("eval", "dependency", "ragas", "py", "ragas"),
    ("eval", "dependency", "braintrust", "py", "braintrust"),
    ("eval", "dependency", "braintrust", "py", "autoevals"),
    ("eval", "dependency", "openai-evals", "py", "evals"),
    ("eval", "dependency", "promptfoo", "npm", "promptfoo"),
    ("eval", "dependency", "braintrust", "npm", "braintrust"),
    ("eval", "dependency", "braintrust", "npm", "autoevals"),
    ("formal", "smt", "z3", "py", "z3-solver"),
    ("formal", "smt", "z3", "npm", "z3-solver"),
    ("formal", "smt", "z3", "cargo", "z3"),
    ("formal", "smt", "z3", "jvm", "com.microsoft.z3"),
    ("formal", "contracts", "crosshair", "py", "crosshair-tool"),
    ("formal", "contracts", "crosshair", "py", "crosshair"),
    ("formal", "contracts", "icontract", "py", "icontract"),
    ("formal", "contracts", "deal", "py", "deal"),
    ("formal", "rust-verifier", "prusti", "cargo", "prusti-contracts"),
    ("formal", "rust-verifier", "creusot", "cargo", "creusot-contracts"),
    ("formal", "concurrency-model", "loom", "cargo", "loom"),
    ("formal", "concurrency-model", "shuttle", "cargo", "shuttle"),
    ("runtime", "observability", "opentelemetry", "py", "opentelemetry*"),
    ("runtime", "observability", "opentelemetry", "npm", "@opentelemetry/"),
    ("runtime", "observability", "opentelemetry", "cargo", "opentelemetry*"),
    ("runtime", "observability", "opentelemetry", "cargo", "tracing-opentelemetry"),
    ("runtime", "observability", "opentelemetry", "go", "go.opentelemetry.io/"),
    ("runtime", "observability", "opentelemetry", "jvm", "io.opentelemetry"),
    ("runtime", "metrics", "prometheus", "py", "prometheus-client"),
    ("runtime", "metrics", "prometheus", "npm", "prom-client"),
    ("runtime", "metrics", "prometheus", "cargo", "prometheus"),
    ("runtime", "metrics", "prometheus", "cargo", "metrics-exporter-prometheus"),
    ("runtime", "metrics", "prometheus", "go", "github.com/prometheus/client_golang"),
    ("runtime", "metrics", "prometheus", "jvm", "io.prometheus"),
    ("runtime", "metrics", "prometheus", "jvm", "micrometer-registry-prometheus"),
    ("runtime", "errors", "sentry", "py", "sentry-sdk"),
    ("runtime", "errors", "sentry", "npm", "@sentry/"),
    ("runtime", "errors", "sentry", "cargo", "sentry"),
    ("runtime", "errors", "sentry", "cargo", "sentry-*"),
    ("runtime", "errors", "sentry", "go", "github.com/getsentry/sentry-go"),
    ("runtime", "errors", "sentry", "jvm", "io.sentry"),
    ("runtime", "feature-flags", "launchdarkly", "py", "launchdarkly-server-sdk"),
    ("runtime", "feature-flags", "launchdarkly", "npm", "launchdarkly-*"),
    ("runtime", "feature-flags", "launchdarkly", "npm", "@launchdarkly/"),
    ("runtime", "feature-flags", "launchdarkly", "cargo", "launchdarkly-server-sdk"),
    ("runtime", "feature-flags", "launchdarkly", "go", "github.com/launchdarkly/"),
    ("runtime", "feature-flags", "launchdarkly", "jvm", "com.launchdarkly"),
    ("runtime", "feature-flags", "unleash", "py", "unleashclient"),
    ("runtime", "feature-flags", "unleash", "npm", "unleash-client"),
    ("runtime", "feature-flags", "unleash", "npm", "unleash-proxy-client"),
    ("runtime", "feature-flags", "unleash", "cargo", "unleash-api-client"),
    ("runtime", "feature-flags", "unleash", "go", "github.com/unleash/unleash-client-go"),
    ("runtime", "feature-flags", "unleash", "jvm", "io.getunleash"),
    ("runtime", "feature-flags", "flagsmith", "py", "flagsmith"),
    ("runtime", "feature-flags", "flagsmith", "npm", "flagsmith*"),
    ("runtime", "feature-flags", "flagsmith", "cargo", "flagsmith"),
    ("runtime", "feature-flags", "flagsmith", "go", "github.com/flagsmith/"),
    ("runtime", "feature-flags", "flagsmith", "jvm", "com.flagsmith"),
    ("runtime", "feature-flags", "openfeature", "py", "openfeature-sdk"),
    ("runtime", "feature-flags", "openfeature", "npm", "@openfeature/"),
    ("runtime", "feature-flags", "openfeature", "cargo", "open-feature"),
    ("runtime", "feature-flags", "openfeature", "go", "github.com/open-feature/"),
    ("runtime", "feature-flags", "openfeature", "jvm", "dev.openfeature"),
    ("runtime", "feature-flags", "growthbook", "py", "growthbook"),
    ("runtime", "feature-flags", "growthbook", "npm", "@growthbook/"),
    ("runtime", "feature-flags", "growthbook", "go", "github.com/growthbook/"),
    ("runtime", "feature-flags", "growthbook", "jvm", "io.growthbook"),
    ("runtime", "simulation", "madsim", "cargo", "madsim*"),
    ("runtime", "simulation", "turmoil", "cargo", "turmoil"),
    ("runtime", "simulation", "antithesis", "py", "antithesis"),
    ("runtime", "simulation", "antithesis", "npm", "@antithesis/"),
    ("runtime", "simulation", "antithesis", "cargo", "antithesis-sdk"),
    ("runtime", "simulation", "antithesis", "go", "github.com/antithesishq/antithesis-sdk-go"),
    ("runtime", "simulation", "antithesis", "jvm", "com.antithesis"),
]

PYTHON_MANIFESTS = ("pyproject.toml", "setup.py", "setup.cfg", "Pipfile", "tox.ini")
JVM_MANIFESTS = ("pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts",
                 "libs.versions.toml")
REQUIREMENTS_NAME = re.compile(r"(?:^|[-_.])requirements(?:[-_.][\w.\-]+)?\.(?:txt|in)$|^requirements/[\w.\-]+\.(?:txt|in)$")
ASSURANCE_ITEMS = 10            # per kind of the assurance signal and per file pattern
TEST_TECHNIQUE_CAP = 40         # test_techniques of one subproject
GO_FUZZ_RE = re.compile(r"^func\s+Fuzz\w*\s*\(\s*\w+\s+\*testing\.F\s*\)", re.M)
SNAPSHOT_CALL_RE = re.compile(r"\.(?:toMatchSnapshot|toMatchInlineSnapshot|toMatchFileSnapshot)\s*\(")
KANI_RE = re.compile(r"#\[kani::proof")
TLC_RE = re.compile(r"tla2tools|tlc2\.TLC|(?<![A-Za-z0-9_])tlc(?![A-Za-z0-9_])", re.I)
EVAL_DIR_NAMES = ("evals", "eval")
EVAL_SCRIPT_TOOL = Tool(("shared", "eval-script", "evals", [], []))
PY_TOKEN = re.compile(r"([A-Za-z0-9][A-Za-z0-9._\-]*)(?:\[[^\]]*\])?")


def dependency_ecosystem(rel):
    """py, npm, cargo, go or jvm for a manifest or requirements file, else None."""
    base = posixpath.basename(rel)
    if base in PYTHON_MANIFESTS or REQUIREMENTS_NAME.search(rel):
        return "py"
    if base == "package.json":
        return "npm"
    if base == "Cargo.toml":
        return "cargo"
    if base == "go.mod":
        return "go"
    if base in JVM_MANIFESTS:
        return "jvm"
    return None


def requirement_names(line, number):
    """[(canonical name, line)] of the requirement strings of one line of a requirements file or array."""
    out = []
    line = re.split(r"\s#", line, maxsplit=1)[0]
    for m in PY_TOKEN.finditer(line):
        before = line[:m.start()].rstrip()
        if before and before[-1] not in "\"'[,-(":
            continue
        after = line[m.end():].lstrip()
        if after and after[0] not in "<>=!~;,\"'])#@":
            continue
        out.append((re.sub(r"[-_.]+", "-", m.group(1).lower()), number))
    return out


PY_ARRAY_KEYS = {"pyproject.toml": {"project": ("dependencies",), "tool.uv": ("dev-dependencies",)},
                 "setup.cfg": {"options": ("install_requires", "tests_require", "setup_requires")},
                 "setup.py": {"": ("install_requires", "tests_require", "setup_requires", "extras_require")}}
PY_ARRAY_SECTIONS = {"pyproject.toml": ("project.optional-dependencies", "dependency-groups",
                                        "tool.pdm.dev-dependencies", "tool.uv.dev-dependencies"),
                     "setup.cfg": ("options.extras_require",)}
PY_KEY_SECTIONS = {"pyproject.toml": re.compile(r"^tool\.poetry\.(?:dependencies|dev-dependencies|group\.[^.]+\.dependencies)$"),
                   "Pipfile": re.compile(r"^(?:packages|dev-packages)$")}


def python_dependency_names(text, base=""):
    """[(canonical name, line)] of the names a Python manifest or requirements file lists as dependencies.

    A requirements file is read whole. A manifest is read in its dependency places only: pyproject
    [project] dependencies, [project.optional-dependencies], [dependency-groups], the poetry tables,
    [tool.uv] and [tool.pdm] dev-dependencies, setup.cfg install_requires, tests_require and
    extras_require, setup.py install_requires and extras_require, Pipfile packages, tox deps. A
    keyword, a pytest path or a script name is not a dependency.
    """
    out = []
    if base not in PYTHON_MANIFESTS:
        for number, line in enumerate(text.splitlines(), 1):
            if not line.lstrip().startswith("#"):
                out += requirement_names(line, number)
        return out
    section = ""
    key = None                    # the key whose value (an array or indented lines) is being read
    depth = 0
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m = SECTION_RE.match(line) if base != "setup.py" and not (key and depth > 0) else None
        if m:
            section = re.sub(r"\s+", "", m.group(1))
            key, depth = None, 0
            continue
        assign = re.match(r"^\s*([A-Za-z0-9_.\-\"']+)\s*[=:]\s*(.*)$", line)
        indented = line[:1] in (" ", "\t")
        if base in ("setup.py",):
            assign = re.search(r"\b(install_requires|tests_require|setup_requires|extras_require)\s*=\s*(.*)$", line)
            if assign:
                key, depth = assign.group(1), 0
                rest = assign.group(2)
                depth = rest.count("[") + rest.count("{") - rest.count("]") - rest.count("}")
                out += requirement_names(rest, number)
                if depth <= 0:
                    key = key if rest.strip() == "" else None
                continue
            if key:
                depth += line.count("[") + line.count("{") - line.count("]") - line.count("}")
                out += requirement_names(line, number)
                if depth <= 0:
                    key = None
            continue
        if base == "tox.ini":
            if assign and not indented:
                key = assign.group(1).strip().lower()
                if key == "deps":
                    out += requirement_names(assign.group(2), number)
                continue
            if key == "deps" and indented:
                out += requirement_names(stripped, number)
            continue
        if base == "Pipfile":
            if PY_KEY_SECTIONS["Pipfile"].match(section) and assign:
                out.append((re.sub(r"[-_.]+", "-", assign.group(1).strip("\"'").lower()), number))
            continue
        arrays = PY_ARRAY_KEYS.get(base, {}).get(section, ())
        whole = section in PY_ARRAY_SECTIONS.get(base, ())
        table = PY_KEY_SECTIONS.get(base)
        if table and table.match(section) and assign and not indented:
            out.append((re.sub(r"[-_.]+", "-", assign.group(1).strip("\"'").lower()), number))
            continue
        if assign and not (key and depth > 0):
            name = assign.group(1).strip("\"'")
            rest = assign.group(2)
            if base == "setup.cfg" and not indented:
                key = name if (name in arrays or whole) else None
                if key:
                    out += requirement_names(rest, number)
                continue
            if name in arrays or whole:
                key = name
                depth = rest.count("[") - rest.count("]")
                out += requirement_names(rest, number)
                if depth <= 0:
                    key, depth = None, 0
            else:
                key = None
            continue
        if key:
            if base == "setup.cfg":
                if indented:
                    out += requirement_names(stripped, number)
                else:
                    key = None
            else:
                depth += line.count("[") - line.count("]")
                out += requirement_names(line, number)
                if depth <= 0:
                    key, depth = None, 0
    return out


def cargo_dependency_names(text):
    """[(name, line)] of the crates under a [*dependencies] table, plus "cargo-fuzz" for `cargo-fuzz = true`."""
    out = []
    section = ""
    for number, line in enumerate(text.splitlines(), 1):
        m = SECTION_RE.match(line)
        if m:
            section = re.sub(r"\s+", "", m.group(1))
            named = re.match(r"^(?:[\w.\-'\"()=,]+\.)?(?:dev-|build-)?dependencies\.([\w\-]+)$", section)
            if named:
                out.append((named.group(1).lower().replace("_", "-"), number))
            continue
        if re.match(r"^\s*cargo-fuzz\s*=\s*true\b", line):
            out.append(("cargo-fuzz", number))
        elif section.endswith("dependencies"):
            key = re.match(r"^\s*([A-Za-z0-9_\-]+)\s*(?:=|\.)", line)
            if key and not line.lstrip().startswith("#"):
                out.append((key.group(1).lower().replace("_", "-"), number))
    return out


def go_dependency_names(text):
    out = []
    for number, line in enumerate(text.splitlines(), 1):
        m = re.match(r"^\s*(?:require\s+)?([A-Za-z0-9][\w.\-]*\.[\w.\-]+/[^\s]+)\s+v", line)
        if m:
            out.append((m.group(1).lower(), number))
    return out


def npm_dependency_names(obj, text):
    out = []
    if not isinstance(obj, dict):
        return out
    for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
        table = obj.get(key)
        for name in sorted(table) if isinstance(table, dict) else []:
            m = re.search(r'^\s*"' + re.escape(name) + r'"\s*:', text, re.M)
            out.append((name, text.count("\n", 0, m.start()) + 1 if m else 1))
    return out


def _dependency_tables():
    tables = {}
    for group, kind, tool, eco, name in DEPENDENCY_FACTS:
        exact, prefixes = tables.setdefault(eco, ({}, []))
        row = (group, kind, tool)
        if name.endswith(("*", "/")):
            prefixes.append((name.rstrip("*"), row))
        else:
            exact.setdefault(name, []).append(row)
    return tables


DEPENDENCY_TABLES = _dependency_tables()


def match_dependency(eco, name):
    """The DEPENDENCY_FACTS rows (group, kind, tool) that one dependency name matches."""
    exact, prefixes = DEPENDENCY_TABLES[eco]
    found = list(exact.get(name, []))
    for prefix, row in prefixes:
        if name.startswith(prefix):
            found.append(row)
    if eco == "go":
        for key, rows in exact.items():
            if name.startswith(key + "/"):
                found.extend(rows)
    return found


def jvm_dependency_hits(text):
    """[(group, kind, tool, line)] for the names of the jvm rows that start a word in a build file."""
    out = []
    names = [(name.rstrip("*/"), (group, kind, tool)) for group, kind, tool, eco, name in DEPENDENCY_FACTS
             if eco == "jvm"]
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith(("//", "#")):
            continue
        for name, (group, kind, tool) in names:
            if re.search(r"(?<![A-Za-z0-9_])" + re.escape(name), line):
                out.append((group, kind, tool, number))
    return out


# --------------------------------------------------------------------------
# Claude Code's instruction files: rule front matter, imports and tool names
# --------------------------------------------------------------------------

AGENT_FILE_CAP = 50             # instruction files, rules and imports together
AGENT_MAX_HOPS = 4              # Claude Code follows an @import to this depth
AGENT_STALE_CAP = 20            # stale paths and tool mentions kept
CLAUDE_HOOK_CAP = 50
MENTION_CATEGORIES = ("lint", "format", "types", "static", "secrets", "deadcode", "arch")
# Names that are also ordinary English words: an instruction file names the tool only when it writes it as code.
MENTION_NEEDS_CODE = frozenset(("black", "vale", "spotless", "biome", "deadcode", "bandit", "vulture", "prettier",
                                "error-prone"))
MENTION_PER_TOOL = 3


def mention_regex():
    names = sorted({tool.name for tool in ALL_TOOLS if tool.category in MENTION_CATEGORIES
                    and tool.language != DOCUMENT_LANGUAGE}, key=lambda n: (-len(n), n))
    body = "|".join(re.escape(name).replace("\\-", "[ \\-]") for name in names)
    return re.compile(r"(?<![A-Za-z0-9_\-./@])(?:%s)(?![A-Za-z0-9_\-/@])" % body, re.I)


MENTION_RE = mention_regex()


def tool_mentions(text, in_code, context=None):
    """The names of lint, format, type, static, secret, dead-code and architecture tools that a text names.

    text is prose (no code spans) or the text of one code span. A name that is also an English word
    (MENTION_NEEDS_CODE) counts only in code, and so does a name of several words written with a
    space ("import linter", "go vet"). "ruff format" is `ruff-format`, not also `ruff`. context is the
    whole line: a name in a sentence that says no, not, never or without is left out.
    """
    found = []
    for m in MENTION_RE.finditer(text):
        name = re.sub(r"\s+", "-", m.group(0).lower())
        if (name in MENTION_NEEDS_CODE or re.search(r"\s", m.group(0))) and not in_code:
            continue
        if context is not None:
            at = context.lower().find(m.group(0).lower())
            if at >= 0 and negated(context, at):
                continue
        found.append(name)
    return found


def strict_frontmatter(text):
    """Read the front matter of a rule file without a YAML library.

    -> {status: none|ok|invalid, paths: [globs], reason: text or None, line: number or None}.
    none: the file does not start with `---`. Lines that may stand in the block: blank, a comment
    (# ...), `key: value` and `- item`. `paths` takes a string of globs separated by commas, a flow
    list [a, b] or `- item` lines. invalid: the block is not closed, a line has another shape,
    `paths` has no value, a quote, [ ] or { } of a glob is not balanced, or a glob starts with `*`
    without a quote (YAML reads it as an alias).
    """
    lines = text.lstrip("﻿").splitlines()
    if not lines or lines[0].rstrip() != "---":
        return {"status": "none", "paths": [], "reason": None, "line": None}

    def bad(number, why):
        return {"status": "invalid", "paths": [], "reason": why, "line": number}

    end = next((i for i in range(1, len(lines)) if lines[i].rstrip() in ("---", "...")), None)
    if end is None:
        return bad(1, "the front matter is opened with --- and never closed")
    paths = []
    key = None
    paths_line = None
    block = False                 # inside a `key: >` or `key: |` block scalar
    for index in range(1, end):
        number, line = index + 1, lines[index].strip()
        indented = lines[index][:1] in (" ", "\t")
        if block and (not line or indented):
            if line and key == "paths":
                for part in split_globs(line):
                    problem = glob_problem(part)
                    if problem:
                        return bad(number, problem)
                    paths.append(unquote_glob(part))
            continue
        block = False
        if not line or line.startswith("#"):
            continue
        if indented and key is not None and key != "paths" and not line.startswith("- "):
            continue                                      # the next line of a value over several lines
        item = re.match(r"^-(?:\s+(.*))?$", line)
        if item:
            value = (item.group(1) or "").strip()
            if key is None:
                return bad(number, "a list item that belongs to no key")
            if not value:
                return bad(number, "a list item with no value")
            if key == "paths":
                problem = glob_problem(value)
                if problem:
                    return bad(number, problem)
                paths.append(unquote_glob(value))
            continue
        pair = re.match(r"^([A-Za-z_][\w\-]*)\s*:(?:\s+(.*))?$", line)
        if not pair:
            return bad(number, "the line is not `key: value`, `- item` or a comment")
        key, value = pair.group(1), (pair.group(2) or "").strip()
        if key != "paths":
            block = bool(re.match(r"^[>|][+\-0-9]*$", value))
            continue
        paths_line = number
        if re.match(r"^[>|][+\-0-9]*$", value):
            block = True
            continue
        if value.startswith("#"):
            value = ""
        if value:
            if value.startswith("["):
                if not value.endswith("]"):
                    return bad(number, "the list of paths is not closed with ]")
                value = value[1:-1]
            elif len(value) > 1 and value[0] in "\"'" and value[-1] == value[0] and value[1:-1].count(value[0]) == 0:
                if not glob_balanced(value[1:-1]):
                    return bad(number, "[ ] or { } in a glob are not balanced")
                value = value[1:-1]                      # one quoted string of globs separated by commas
            for part in split_globs(value):
                problem = glob_problem(part)
                if problem:
                    return bad(number, problem)
                paths.append(unquote_glob(part))
    if paths_line is not None and not paths:
        return bad(paths_line, "paths has no values")
    return {"status": "ok", "paths": paths, "reason": None, "line": None}


def split_globs(value):
    """Split a string of globs at the commas that are outside quotes and { }."""
    parts, depth, quote, current = [], 0, None, []
    for ch in value:
        if quote:
            current.append(ch)
            quote = None if ch == quote else quote
            continue
        if ch in "\"'" and not current:
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == "," and depth <= 0:
            parts.append("".join(current).strip())
            current = []
            continue
        current.append(ch)
    parts.append("".join(current).strip())
    return [p for p in parts if p]


def glob_problem(glob):
    """Why one glob of a `paths` value cannot be read, or None."""
    if glob[0] in "\"'":
        if len(glob) < 2 or glob[-1] != glob[0]:
            return "a quote of a glob is not closed"
        return None if glob_balanced(glob[1:-1]) else "[ ] or { } in a glob are not balanced"
    if glob[0] == "*":
        return "a glob that starts with * must be quoted (YAML reads it as an alias)"
    if "\"" in glob or "'" in glob:
        return "a quote in a glob is not balanced"
    return None if glob_balanced(glob) else "[ ] or { } in a glob are not balanced"


def glob_balanced(glob):
    for opener, closer in ("[]", "{}"):
        depth = 0
        for ch in glob:
            depth += (ch == opener) - (ch == closer)
            if depth < 0:
                return False
        if depth:
            return False
    return True


def unquote_glob(glob):
    return glob[1:-1] if len(glob) > 1 and glob[0] in "\"'" and glob[-1] == glob[0] else glob


def frontmatter_end(text):
    """The number of lines the front matter of a rule file takes (the lines of `---` included), 0 when it has none."""
    lines = text.lstrip("﻿").splitlines()
    if not lines or lines[0].rstrip() != "---":
        return 0
    for index in range(1, len(lines)):
        if lines[index].rstrip() in ("---", "..."):
            return index + 1
    return 0


IMPORT_EXTENSIONS = frozenset(("md", "mdx", "txt", "rst", "adoc", "json", "yaml", "yml", "toml", "cfg", "ini", "xml",
                               "html", "css", "csv", "sql", "py", "ts", "tsx", "js", "jsx", "mjs", "cjs", "sh", "bash",
                               "zsh", "rb", "go", "rs", "java", "kt", "swift", "c", "h", "cpp"))
NEGATION_RE = re.compile(r"\b(?:no|not|never|don'?t|do not|without)\b|不|勿|别|禁止|避免|无需|没有", re.I)


def import_looks_like_file(target):
    """An @target that names a file: a known file extension, or a path of 3 parts or more, or one with a
    leading ~/, / or ./ . `@types/node` (an npm scope), `@pytest.fixture` and `@alice` are not files."""
    last = target.rstrip("/").rsplit("/", 1)[-1]
    if "." in last.strip(".") and last.rsplit(".", 1)[-1].lower() in IMPORT_EXTENSIONS:
        return True
    if "." in last.strip("."):
        return False                                       # a dotted name whose end is not a file extension
    if target.startswith(("~/", "/", "./", "../")):
        return "/" in target[1:] and len(last) > 0
    return target.count("/") >= 2


def negated(line, start):
    """The sentence of line before position start says no, not, never, don't, do not or without."""
    before = line[:start]
    cut = max((m.end() for m in re.finditer(r"[.!?](?:\s|$)|[。！？]", before)), default=0)
    return bool(NEGATION_RE.search(before[cut:]))


PROJECT_DIR_RE = re.compile(r"\$\{CLAUDE_PROJECT_DIR\}|\$CLAUDE_PROJECT_DIR\b")


class Detector(object):
    def __init__(self, root, max_subprojects):
        self.repo = Repo(root)
        self.max_subprojects = max_subprojects
        self.scripts = {}
        self.script_commands = []                # (file, line, text)
        self.script_hits = []                    # (file, line, owner, [tool names])
        self.package_names = {}
        self.npm_workspaces = {}
        self.hook_defs = []
        self.ci_facts = []
        self.script_facts = []
        self.suites = {}
        self._gradle_verification = None
        self._agent_lines = {}
        self._agent_imported = set()
        self._agent_imports = []
        self._agent_kinds = {}
        self._sorted_files = None
        self._in_repository = {}
        self._listings = {}
        self._fenced_listings = {}
        self._link_steps = {}
        self._link_exists = {}
        self.real_root = os.path.realpath(self.repo.root)
        self.code_files = []            # source files beyond the six languages (CODE_EXT, CODE_NAMES)
        self.reader = CommandReader(self)

    # ---- languages, suppressions, per-subproject stats ----------------

    def scan_sources(self, subproject_dirs):
        repo = self.repo
        languages = {lang: new_stats() for lang in LANGUAGES}
        for lang in languages:
            if lang == "rust":
                languages[lang]["inline_test_files"] = 0
        other = defaultdict(int)
        excluded = defaultdict(list)
        supp = {lang: {"total": 0, "markers": defaultdict(int), "files": defaultdict(int)}
                for lang in SUPPRESSIONS}
        per_sub = defaultdict(lambda: {lang: new_stats() for lang in LANGUAGES})
        suites = defaultdict(dict)
        cache = {}
        for rel in repo.files:
            ext = posixpath.splitext(rel)[1].lower()
            lang = language_of(rel)
            if lang is None:
                if ext in OTHER_EXT:
                    other[OTHER_EXT[ext]] += 1
                if is_code_file(rel):
                    self.code_files.append(rel)
                continue
            path = os.path.join(repo.root, rel)
            try:
                size = os.path.getsize(path)
                with open(path, "rb") as handle:
                    data = handle.read(READ_LIMIT)
            except OSError:
                continue
            kind = repo.exclusion_kind(rel, data[:2048])
            if kind:
                excluded[kind].append(rel)
                continue
            loc = count_loc(data, size)
            test = is_test_path(lang, rel)
            sub = self.owner(dir_of(rel), subproject_dirs, cache)
            for stats in (languages[lang], per_sub[sub][lang] if sub is not None else None):
                if stats is None:
                    continue
                if test:
                    stats["test_files"] += 1
                    stats["test_loc"] += loc
                else:
                    stats["files"] += 1
                    stats["loc"] += loc
                if lang == "typescript" and ext in (".ts", ".tsx", ".mts", ".cts"):
                    stats["ts_files"] = stats.get("ts_files", 0) + 1
            if test and sub is not None:
                entry = suites[sub].setdefault((test_suite_path(rel, sub), lang), {"files": 0, "loc": 0})
                entry["files"] += 1
                entry["loc"] += loc
            if lang == "rust" and not test and b"#[cfg(test)]" in data:
                languages["rust"]["inline_test_files"] += 1
            for marker in SUPPRESSIONS[lang]:
                n = data.count(marker.encode("utf-8"))
                if n:
                    supp[lang]["total"] += n
                    supp[lang]["markers"][marker] += n
                    supp[lang]["files"][rel] += n
        suppressions = {}
        for lang, info in supp.items():
            if not info["total"]:
                continue
            top = sorted(info["files"].items(), key=lambda kv: (-kv[1], kv[0]))[:5]
            suppressions[lang] = {
                "total": info["total"],
                "markers": dict(sorted(info["markers"].items())),
                "top_files": [{"file": f, "count": c} for f, c in top],
            }
        return languages, dict(other), suppressions, per_sub, excluded, suites

    def other_lines(self, rel):
        """The code lines of a source file beyond the six languages (0 when generated or vendored)."""
        path = os.path.join(self.repo.root, rel)
        try:
            size = os.path.getsize(path)
            with open(path, "rb") as handle:
                data = handle.read(READ_LIMIT)
        except OSError:
            return 0
        return 0 if self.repo.exclusion_kind(rel, data[:2048]) else count_loc(data, size)

    @staticmethod
    def owner(d, subproject_dirs, cache):
        if d in cache:
            return cache[d]
        result = None
        for candidate in ([] if d.startswith("..") else ancestors(d)):
            if candidate in subproject_dirs:
                result = candidate
                break
        cache[d] = result
        return result

    # ---- scripts, runners and followed files ---------------------------

    def collect_scripts(self):
        """package.json scripts, Makefile and justfile recipes, Taskfile commands."""
        repo = self.repo
        self.scripts = {"npm": defaultdict(list), "make": defaultdict(list), "just": defaultdict(list)}
        self.script_commands = []                # (file, line, text)
        self.package_names = {}
        for rel in repo.by_name.get("package.json", []):
            obj, error = repo.json_file(rel)
            if error is not None or not isinstance(obj, dict):
                continue
            if isinstance(obj.get("name"), str):
                self.package_names[dir_of(rel)] = obj["name"]
            if not isinstance(obj.get("scripts"), dict):
                continue
            text = repo.text(rel)
            start = text.find('"scripts"')
            for name, command in obj["scripts"].items():
                if not isinstance(command, str):
                    continue
                m = re.compile(r'^\s*"' + re.escape(name) + r'"\s*:', re.M).search(text, max(start, 0))
                line = text.count("\n", 0, m.start()) + 1 if m else 1
                self.scripts["npm"][name].append({"name": name, "file": rel, "line": line, "body": command,
                                                  "dir": dir_of(rel)})
                self.script_commands.append((rel, line, command))
        for names, kind in ((("Makefile", "GNUmakefile", "makefile"), "make"),
                            (("justfile", "Justfile", ".justfile"), "just")):
            for name in names:
                for rel in repo.by_name.get(name, []):
                    for target, (line, commands, deps) in make_recipes(repo.text(rel)).items():
                        commands = [c.lstrip("@-+ ") for c in commands]
                        body = "\n".join(commands + [kind + " " + dep for dep in deps])
                        self.scripts[kind][target].append({"name": target, "file": rel, "line": line, "body": body,
                                                           "dir": dir_of(rel)})
                        for offset, command in enumerate(commands):
                            self.script_commands.append((rel, line + offset + 1, command))
        for name in ("Taskfile.yml", "Taskfile.yaml"):
            for rel in repo.by_name.get(name, []):
                for line, command in yaml_commands(repo.text(rel)):
                    self.script_commands.append((rel, line, command))

    def scripts_for(self, kind, name, scope):
        entries = list(self.scripts.get(kind, {}).get(name, []))
        if kind == "npm" and scope.get("workspace"):
            members = self.workspace_dirs_for(scope.get("filters") or [])
            if members is not None:
                entries = [e for e in entries if e["dir"] in members]
        elif scope.get("directory"):
            directory = posixpath.normpath(scope["directory"])
            entries = [e for e in entries if e["dir"] == directory]
        return entries

    def workspace_dirs_for(self, filters):
        """Directories a workspace runner reaches: every member, or the ones a filter names."""
        everything = set()
        for root, members in self.npm_workspaces.items():
            everything.add(root)
            everything.update(members)
        if not everything:
            return None
        patterns = [re.sub(r"^\.\.\.|\.\.\.$", "", f.strip("{}'\"")).lstrip("!") for f in filters if f]
        if not patterns:
            return everything
        matched = set()
        for d in everything:
            name = self.package_names.get(d, "")
            for pattern in patterns:
                path = pattern[2:] if pattern.startswith("./") else pattern
                if fnmatch.fnmatchcase(name, pattern) or fnmatch.fnmatchcase(d, path):
                    matched.add(d)
        return matched or everything

    def repo_path(self, path):
        """A path named in a CI command, as a path of the scanned folder; None when it leaves the repository."""
        if not path or "$" in path or path.startswith(("/", "~")):
            return None
        norm = posixpath.normpath(path)
        if norm.startswith(".."):
            return None
        repo = self.repo
        if repo.subpath == ".":
            return norm
        if norm.startswith(repo.subpath + "/"):
            return norm[len(repo.subpath) + 1:]
        return repo._relative_above(norm)

    def pinned_requirements(self, path):
        """True when every requirement of a requirements file is pinned with == or a hash."""
        rel = self.repo_path(path)
        if rel is None or rel not in self.repo.file_set:
            return False
        for line in self.repo.text(rel).replace("\\\n", " ").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith(("-e", "--editable")):
                return False
            if line.startswith("-"):
                continue
            if "==" not in line and "--hash" not in line:
                return False
        return True

    def gradle_verification(self):
        """[(tool, build file, line)] of the verification plugins a Gradle `check` or `build` runs."""
        if self._gradle_verification is None:
            repo = self.repo
            files = [f for f in repo.files if f.endswith((".gradle", ".gradle.kts", "libs.versions.toml"))][:200]
            texts = [(f, repo.text(f)) for f in files]
            found = []
            for name in GRADLE_VERIFICATION_WORDS:
                regex = re.compile(word_regex(name, name == "pmd"), re.I)
                for f, text in texts:
                    hit = next((n for n, line in enumerate(text.splitlines(), 1) if regex.search(line)), None)
                    if hit:
                        found.append((name, f, hit))
                        break
            for name, marker in (("jacoco", "violationRules"), ("kover", "minBound")):
                for f, text in texts:
                    if name in text.lower() and marker in text:
                        found.append((name, f, text.count("\n", 0, text.index(marker)) + 1))
                        break
            self._gradle_verification = found
        return self._gradle_verification

    def follow_precommit(self, reader, out, hook, skip, line, ctx):
        skipped = set(skip.split(","))
        for definition in self.hook_defs:
            if (hook and definition["id"] != hook) or definition["id"] in skipped:
                continue
            for name in definition["tools"]:
                reader.hit(out, name, line, ctx, writes=False,
                           via=("pre-commit", definition["file"], definition["line"]))

    def follow_tox(self, reader, out, args, line, ctx):
        environments = []
        config = "tox.ini"
        i = 0
        while i < len(args):
            a = args[i]
            name, eq, value = a.partition("=")
            if name in ("-e", "--env"):
                environments.extend(expand_env_list(value if eq else (args[i + 1] if i + 1 < len(args) else "")))
                i += 0 if eq else 1
            elif name in ("-c", "--conf"):
                config = value if eq else (args[i + 1] if i + 1 < len(args) else config)
                i += 0 if eq else 1
            elif name in ("-f", "--factor", "--skip-env", "-x", "--override", "--workdir", "--root"):
                i += 0 if eq else 1
            i += 1
        rel = self.repo_path(config)
        sections = None
        if rel and rel in self.repo.file_set:
            sections = parse_ini(self.repo.text(rel))
        elif "pyproject.toml" in self.repo.file_set:
            text = self.repo.text("pyproject.toml")
            m = re.search(r'legacy_tox_ini\s*=\s*(?:"""|\'\'\')(.*?)(?:"""|\'\'\')', text, re.S)
            if m:
                rel = "pyproject.toml"
                sections = parse_ini(m.group(1), text.count("\n", 0, m.start(1)) + 1)
        if not sections:
            return
        if not environments:
            environments = expand_env_list(",".join(p[1] for p in sections.get("tox", {}).get("envlist", []))) or [""]
        for env in environments:
            for number, command in tox_commands(sections, env):
                reader.follow_text(out, command, line, ctx, ("tox:" + (env or "testenv"), rel, number))

    def follow_nox(self, reader, out, args, line, ctx):
        path = "noxfile.py"
        selected = []
        i = 0
        while i < len(args):
            a = args[i]
            name, eq, value = a.partition("=")
            if name in ("-s", "-e", "--session", "--sessions", "--session-name"):
                if eq:
                    selected.append(value)
                while not eq and i + 1 < len(args) and not args[i + 1].startswith("-"):
                    selected.append(args[i + 1])
                    i += 1
            elif name in ("-f", "--noxfile"):
                path = value if eq else (args[i + 1] if i + 1 < len(args) else path)
                i += 0 if eq else 1
            elif name in ("-p", "--python", "-t", "--tags", "-k", "--keywords", "--force-python", "--extra-python"):
                i += 0 if eq else 1
            i += 1
        rel = self.repo_path(path)
        if rel is None or rel not in self.repo.file_set:
            return
        text = self.repo.text(rel)
        sessions = parse_nox(text)
        if not selected:
            m = re.search(r"nox\.options\.sessions\s*=\s*\[([^\]]*)\]", text)
            if m:
                selected = re.findall(r"""['"]([^'"]+)['"]""", m.group(1))
        for session in sessions:
            if selected and not any(session["name"] == s or session["name"].startswith(s + "-")
                                    or s.startswith(session["name"] + "-") for s in selected):
                continue
            for run_line, argv in session["runs"]:
                reader.follow_argv(out, argv, line, ctx, ("nox:" + session["name"], rel, run_line))

    # ---- CI -------------------------------------------------------------

    CI_FILE_RES = [
        ("github", re.compile(r"^\.github/workflows/[^/]+\.ya?ml$")),
        ("gitlab", re.compile(r"^(\.gitlab-ci\.yml|\.gitlab/ci/[^/]+\.ya?ml)$")),
        ("jenkins", re.compile(r"(^|/)Jenkinsfile[^/]*$")),
        ("circleci", re.compile(r"^\.circleci/[^/]+\.ya?ml$")),
        ("azure", re.compile(r"^(azure-pipelines\.ya?ml|\.?azure-pipelines/[^/]+\.ya?ml)$")),
        ("buildkite", re.compile(r"^\.buildkite/[^/]+\.ya?ml$|^buildkite\.ya?ml$")),
        ("bitbucket", re.compile(r"^bitbucket-pipelines\.yml$")),
        ("travis", re.compile(r"^\.travis\.yml$")),
        ("drone", re.compile(r"^\.drone\.yml$")),
    ]

    def ci_rows(self, rel, steps):
        """Tool rows of a list of CI steps, merged by (tool, via, writes)."""
        merged = {}
        for step in steps:
            for hit in step.outcome.hits:
                key = (hit.tool.name, hit.via, hit.writes)
                row = merged.get(key)
                if row is None:
                    row = merged[key] = {
                        "tool": hit.tool.name, "category": hit.tool.category, "language": hit.tool.language,
                        "file": rel, "line": hit.line, "how": "ci", "lines": [], "commands": [],
                        "non_blocking": True, "pull_request": False, "jobs": [], "_seen": set()}
                    if hit.via:
                        row["via"] = hit.via
                        row["via_file"] = hit.via_file
                        row["via_line"] = hit.via_line
                    if hit.writes:
                        row["writes"] = True
                    if hit.cwd:
                        row["dir"] = hit.cwd
                if (hit.line, hit.command) not in row["_seen"]:
                    row["_seen"].add((hit.line, hit.command))
                    row["lines"].append(hit.line)
                    row["commands"].append(hit.command.strip()[:200])
                row["non_blocking"] = row["non_blocking"] and hit.non_blocking
                row["pull_request"] = better(row["pull_request"], step.pull_request)
                if step.job is not None and step.job not in row["jobs"]:
                    row["jobs"].append(step.job)
        rows = []
        for row in merged.values():
            del row["_seen"]
            rows.append(row)
        rows.sort(key=lambda r: (r["line"], r["tool"]))
        return rows

    def detect_ci(self):
        repo = self.repo
        reader = self.reader
        files = []
        by_tool = defaultdict(list)
        locked = []
        facts = []
        for rel in repo.files + repo.above:
            provider = None
            top = re.sub(r"^(\.\./)+", "", rel)
            for name, regex in self.CI_FILE_RES:
                if regex.search(top):
                    provider = name
                    break
            if provider is None:
                continue
            structure = ci_structure(provider, repo.text(rel))
            all_steps = [step for _name, _pr, steps in structure["jobs"] for step in steps]
            installs = []
            file_locks = []
            for step in all_steps:
                if step.kind == "uses":
                    step.outcome = reader.read_uses(step.text, step.line, step.non_blocking)
                else:
                    step.outcome = reader.read(step.text, step.line, nb=step.non_blocking, cwd=step.workdir)
                installs.extend(step.outcome.installs)
                file_locks.extend(step.outcome.locks)
                for fact in step.outcome.facts:
                    if not fact["kind"].startswith("poetry-"):
                        facts.append(dict(fact, how="ci", file=rel))
            if any(f["kind"] == "poetry-check-lock" for step in all_steps for f in step.outcome.facts):
                file_locks.extend({"kind": "poetry install + poetry check --lock", "line": i["line"],
                                   "command": i["command"]} for i in installs if i["manager"] == "poetry")
            if structure["tree"] is not None:
                for key, value in walk_yaml(structure["tree"]):
                    if key == "RUSTFLAGS" and isinstance(value, str) and re.search(r"-D\s?warnings|--deny[ =]warnings",
                                                                                   value):
                        facts.append({"kind": "rustflags-deny-warnings", "how": "ci", "file": rel,
                                      "line": value.line, "command": str(value)[:200]})
            locked.extend(dict(lock, file=rel) for lock in file_locks)
            rows = self.ci_rows(rel, all_steps)
            pull_request = structure["pull_request"]
            job_entries = [{"name": name, "pull_request": pr, "rows": self.ci_rows(rel, steps)}
                           for name, pr, steps in structure["jobs"]]
            test_jobs = {str(j["name"]) for j in job_entries
                         if j["name"] is not None and any(r["category"] == "tests" for r in j["rows"])}
            entry = {"file": rel, "provider": provider, "pull_request": pull_request,
                     "trigger_note": PUSH_DEFAULT_NOTE.get(provider) if pull_request == "push-default" else None,
                     "events": structure["events"], "tools": rows, "jobs": job_entries,
                     "installs": installs, "speed": ci_speed(provider, structure, repo.text(rel), test_jobs)}
            if rel.startswith("../"):
                entry["inherited_from"] = dir_of(rel)
            files.append(entry)
            for row in rows:
                if rel not in by_tool[row["tool"]]:
                    by_tool[row["tool"]].append(rel)
        self.ci_facts = facts
        return {"files": files, "tools": {k: v for k, v in sorted(by_tool.items())}, "locked_installs": locked}

    def match_tools(self, text, tools):
        low = text.lower()
        return [t for t in tools if t.ci_match(low)]

    # ---- pre-commit, husky, lefthook ------------------------------------

    def detect_precommit(self):
        repo = self.repo
        hooks = []
        rows = {}
        config = None
        self.hook_defs = []
        for rel in repo.by_name.get(".pre-commit-config.yaml", []):
            config = config or rel
            repo_url = None
            rev = None
            current = None
            text = repo.text(rel)
            for number, line in enumerate(text.splitlines(), 1):
                if line.lstrip().startswith("#"):
                    continue
                m = re.match(r"^\s*-?\s*repo\s*:\s*(\S+)", line)
                if m:
                    repo_url, rev = m.group(1), None
                    continue
                m = re.match(r"^\s*rev\s*:\s*(\S+)", line)
                if m:
                    rev = m.group(1).strip("'\"")
                    continue
                m = re.match(r"^\s*-?\s*id\s*:\s*(\S+)", line)
                if m:
                    hooks.append({"id": m.group(1), "repo": repo_url, "rev": rev, "line": number})
                    current = {"id": m.group(1), "file": rel, "line": number, "tools": []}
                    self.hook_defs.append(current)
                    matched = [] if m.group(1).strip("'\"") in HOOKS_THAT_CHECK_NOTHING else \
                        self.match_tools(m.group(1), ALL_TOOLS)
                    for tool in matched:
                        rows.setdefault((tool.name, rel), self.precommit_row(tool, rel, number))
                        if not (tool.name == "ruff" and any(t.name == "ruff-format" for t in matched)):
                            current["tools"].append(tool.name)
                    continue
                m = re.match(r"^\s*entry\s*:\s*(.+)$", line)
                if m:
                    for hit in self.reader.read(m.group(1), follow=False).hits:
                        rows.setdefault((hit.tool.name, rel), self.precommit_row(hit.tool, rel, number))
                        if current is not None and hit.tool.name not in current["tools"]:
                            current["tools"].append(hit.tool.name)
        husky = sorted(f for f in repo.files if f.startswith(".husky/") and "/_/" not in f
                       and not f.startswith(".husky/_"))
        lefthook = [f for name in ("lefthook.yml", "lefthook.yaml", ".lefthook.yml")
                    for f in repo.by_name.get(name, [])]
        for rel in husky:
            for number, command in shell_commands(repo.text(rel)):
                for hit in self.reader.read(command, follow=False).hits:
                    rows.setdefault((hit.tool.name, rel), self.precommit_row(hit.tool, rel, number))
        for rel in lefthook:
            for number, command in yaml_commands(repo.text(rel)):
                for hit in self.reader.read(command, follow=False).hits:
                    rows.setdefault((hit.tool.name, rel), self.precommit_row(hit.tool, rel, number))
        return {"config": config, "hooks": hooks[:200], "husky": husky, "lefthook": lefthook,
                "tools": sorted(rows.values(), key=lambda r: (r["file"], r["line"], r["tool"]))}

    @staticmethod
    def precommit_row(tool, rel, line):
        return {"tool": tool.name, "category": tool.category, "language": tool.language,
                "file": rel, "line": line, "how": "precommit"}

    # ---- setup ----------------------------------------------------------

    LOCKFILES = {
        "uv.lock": "python", "poetry.lock": "python", "Pipfile.lock": "python", "pdm.lock": "python",
        "package-lock.json": "typescript", "npm-shrinkwrap.json": "typescript",
        "yarn.lock": "typescript", "pnpm-lock.yaml": "typescript", "bun.lockb": "typescript",
        "bun.lock": "typescript", "Cargo.lock": "rust", "go.sum": "go", "gradle.lockfile": "java",
    }
    PINS = (".python-version", ".nvmrc", ".node-version", "rust-toolchain", "rust-toolchain.toml",
            ".tool-versions", "mise.toml", ".mise.toml", ".sdkmanrc", ".java-version", "gradlew",
            "mvnw", "runtime.txt")
    RUNNERS = {"Makefile": "make", "GNUmakefile": "make", "makefile": "make", "justfile": "just",
               "Justfile": "just", "Taskfile.yml": "task", "Taskfile.yaml": "task",
               "noxfile.py": "nox", "tox.ini": "tox"}

    @staticmethod
    def pin_value(name, text):
        """The version a one-value pin file names."""
        if name in (".python-version", ".nvmrc", ".node-version", ".java-version", "rust-toolchain", "runtime.txt"):
            for line in text.splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    return line
        if name == "rust-toolchain.toml":
            m = re.search(r"^channel\s*=\s*[\"']([^\"']+)", text, re.M)
            return m.group(1) if m else None
        return None

    def lockfile_age(self, lockfiles):
        """Add last_commit (the committer date of the file's last commit) to up to 20 lockfiles."""
        repo = self.repo
        for index, lock in enumerate(lockfiles):
            lock["last_commit"] = None
            if not repo.is_git or index >= 20:
                continue
            out = run_git(repo.git_root, ["log", "-1", "--no-show-signature", "--format=%cI", "--",
                                          repo.top_rel(lock["file"])])
            if out:
                lock["last_commit"] = out.decode("utf-8", "replace").strip() or None

    def detect_setup(self, subproject_dirs):
        repo = self.repo
        cache = {}

        def sub_of(rel):
            return self.owner(dir_of(rel), subproject_dirs, cache)

        lockfiles = []
        for name, eco in self.LOCKFILES.items():
            for rel in repo.by_name.get(name, []):
                lockfiles.append({"file": rel, "ecosystem": eco, "subproject": sub_of(rel)})
        requirements = sorted(f for f in repo.files if re.match(r"^requirements[\w.\-]*\.txt$", posixpath.basename(f)))
        pins = []
        for name in self.PINS:
            for rel in repo.by_name.get(name, []):
                pin = {"kind": name, "file": rel, "line": 1, "subproject": sub_of(rel)}
                value = self.pin_value(name, repo.text(rel))
                if value:
                    pin["value"] = value
                pins.append(pin)
        for rel in ("gradle/wrapper/gradle-wrapper.properties", ".mvn/wrapper/maven-wrapper.properties"):
            for f in repo.files:
                if f == rel or f.endswith("/" + rel):
                    pins.append({"kind": posixpath.basename(f), "file": f, "line": 1, "subproject": sub_of(f)})
        for rel in repo.by_name.get("go.mod", []):
            m = re.search(r"^go\s+(\S+)", repo.text(rel), re.M)
            if m:
                line = repo.text(rel).count("\n", 0, m.start()) + 1
                pins.append({"kind": "go directive", "file": rel, "line": line, "value": m.group(1),
                             "subproject": sub_of(rel)})
        for rel in repo.by_name.get("go.mod", []):
            m = re.search(r"^toolchain\s+(\S+)", repo.text(rel), re.M)
            if m:
                line = repo.text(rel).count("\n", 0, m.start()) + 1
                pins.append({"kind": "go toolchain", "file": rel, "line": line, "value": m.group(1),
                             "subproject": sub_of(rel)})
        for rel in repo.by_name.get("package.json", []):
            obj, error = repo.json_file(rel)
            if error is not None or not isinstance(obj, dict) or rel.startswith("../"):
                continue
            engines = obj.get("engines")
            if isinstance(engines, dict):
                hit = repo.match_spec("package.json::engines", dir_of(rel))
                pin = {"kind": "package.json engines", "file": rel, "line": hit[1] if hit else 1,
                       "subproject": sub_of(rel)}
                if isinstance(engines.get("node"), str):
                    pin["value"] = engines["node"]
                pins.append(pin)
            for key in ("packageManager", "volta"):
                hit = repo.match_spec("package.json::" + key, dir_of(rel))
                if hit:
                    value = obj[key] if isinstance(obj[key], str) else (obj[key].get("node")
                                                                       if isinstance(obj[key], dict) else None)
                    pin = {"kind": "package.json " + key, "file": rel, "line": hit[1], "subproject": sub_of(rel)}
                    if isinstance(value, str):
                        pin["value"] = value
                    pins.append(pin)
        for rel in repo.by_name.get("Cargo.toml", []):
            m = re.search(r"^rust-version\s*=\s*[\"']([^\"']+)", repo.text(rel), re.M)
            if m:
                line = repo.text(rel).count("\n", 0, m.start()) + 1
                pins.append({"kind": "rust-version", "file": rel, "line": line, "value": m.group(1),
                             "subproject": sub_of(rel)})
        for rel in repo.files:
            if rel.endswith((".gradle", ".gradle.kts")):
                m = re.search(r"jvmToolchain\s*\(\s*(\d+)|JavaLanguageVersion\.of\(\s*(\d+)|\btoolchain\s*\{", repo.text(rel))
                if m:
                    line = repo.text(rel).count("\n", 0, m.start()) + 1
                    pin = {"kind": "java.toolchain", "file": rel, "line": line, "subproject": sub_of(rel)}
                    version = re.search(r"jvmToolchain\s*\(\s*(\d+)|JavaLanguageVersion\.of\(\s*(\d+)", repo.text(rel))
                    if version:
                        pin["value"] = version.group(1) or version.group(2)
                    pins.append(pin)
        for rel in repo.by_name.get("pyproject.toml", []):
            m = re.search(r"^requires-python\s*=\s*(.+)$", repo.text(rel), re.M)
            if m:
                line = repo.text(rel).count("\n", 0, m.start()) + 1
                pins.append({"kind": "requires-python", "file": rel, "line": line,
                             "value": m.group(1).strip().strip("\"'"), "subproject": sub_of(rel)})
        runners = []
        for name, kind in self.RUNNERS.items():
            for rel in repo.by_name.get(name, []):
                targets = []
                if kind in ("make", "just"):
                    targets = list(make_recipes(repo.text(rel)))
                runners.append({"kind": kind, "file": rel, "targets": targets[:40], "subproject": sub_of(rel)})
        for rel in repo.by_name.get("package.json", []):
            obj, error = repo.json_file(rel)
            if error is None and isinstance(obj, dict) and isinstance(obj.get("scripts"), dict):
                runners.append({"kind": "npm scripts", "file": rel, "targets": list(obj["scripts"])[:40],
                                "subproject": sub_of(rel)})
        devcontainer = sorted(f for f in repo.files if f == ".devcontainer.json"
                              or re.match(r"^\.devcontainer/(.+/)?devcontainer\.json$", f))
        dockerfiles = sorted(f for f in repo.files if re.match(r"^(Dockerfile(\..+)?|.+\.Dockerfile)$", posixpath.basename(f)))
        compose = sorted(f for f in repo.files
                         if re.match(r"^(docker-compose.*|compose)\.ya?ml$", posixpath.basename(f)))
        lockfiles.sort(key=lambda r: r["file"])
        self.lockfile_age(lockfiles)
        return {"lockfiles": lockfiles,
                "update_bots": self.update_bots(),
                "requirements_files": requirements,
                "toolchain_pins": sorted(pins, key=lambda r: (r["file"], r["kind"])),
                "task_runners": sorted(runners, key=lambda r: r["file"]),
                "devcontainer": devcontainer, "dockerfiles": dockerfiles[:20], "compose": compose[:20]}

    DEPENDABOT_ECOSYSTEMS = {
        "pip": "python", "uv": "python", "poetry": "python", "pipenv": "python", "npm": "typescript",
        "yarn": "typescript", "pnpm": "typescript", "bun": "typescript", "cargo": "rust", "gomod": "go",
        "maven": "java", "gradle": "java", "github-actions": "actions", "docker": "docker",
        "docker-compose": "docker",
    }

    def update_bots(self):
        """Dependency update bots: {tool, file, line, ecosystems}.

        dependabot lists the ecosystems of its `package-ecosystem:` lines, named like
        the languages of detect.py (python, typescript, rust, go, java; kotlin
        builds are java) plus "actions" and "docker". Renovate covers every
        ecosystem by default: ["*"].
        """
        repo = self.repo
        bots = []
        for name in (".github/dependabot.yml", ".github/dependabot.yaml"):
            for rel in repo.files:
                if rel == name or rel.endswith("/" + name):
                    ecosystems = set()
                    first = 1
                    for number, line in enumerate(repo.text(rel).splitlines(), 1):
                        m = re.match(r"^\s*-?\s*package-ecosystem\s*:\s*[\"']?([\w\-]+)", line)
                        if m:
                            first = first if ecosystems else number
                            ecosystems.add(self.DEPENDABOT_ECOSYSTEMS.get(m.group(1), m.group(1)))
                    bots.append({"tool": "dependabot", "file": rel, "line": first, "ecosystems": sorted(ecosystems)})
        for tool in ALL_TOOLS:
            if tool.name != "renovate":
                continue
            for spec in tool.specs:
                hit = repo.match_spec(spec, ".")
                if hit:
                    bots.append({"tool": "renovate", "file": hit[0], "line": hit[1], "ecosystems": ["*"]})
                    break
        return sorted(bots, key=lambda b: (b["file"], b["tool"]))

    # ---- strictness and coverage thresholds --------------------------------

    def section_lines(self, rel, headers):
        """(line number, text) of the lines under the section headers of a TOML or INI file."""
        current = None
        for number, raw in enumerate(self.repo.text(rel).splitlines(), 1):
            m = SECTION_RE.match(raw)
            if m:
                current = re.sub(r"\s+", "", m.group(1))
            elif current in headers:
                yield number, raw

    def line_of(self, rel, regex, flags=0):
        """(line, match) of the first match of regex in a file, or None."""
        text = self.repo.text(rel)
        m = re.search(regex, text, flags)
        return (text.count("\n", 0, m.start()) + 1, m) if m else None

    def detect_facts(self, subproject_dirs):
        """(strictness, coverage_thresholds) read from configuration files, CI and scripts."""
        repo = self.repo
        cache = {}
        strictness = []
        thresholds = []

        def add(target, kind, rel, line, **extra):
            item = {"kind": kind, "how": "config", "file": rel, "line": line,
                    "subproject": self.owner(dir_of(rel), subproject_dirs, cache)}
            item.update(extra)
            target.append(item)

        def on(value):
            return bool(re.match(r"^\s*(true|yes|on|1)\b", value, re.I))

        for name, headers in (("mypy.ini", {"mypy"}), (".mypy.ini", {"mypy"}), ("setup.cfg", {"mypy"}),
                              ("pyproject.toml", {"tool.mypy"})):
            for rel in repo.by_name.get(name, []):
                for number, raw in self.section_lines(rel, headers):
                    m = re.match(r"^\s*(strict|disallow_untyped_defs)\s*[=:]\s*(.*)$", raw)
                    if m and on(m.group(2)):
                        add(strictness, "mypy-" + m.group(1).replace("_", "-"), rel, number, value=True)
        for rel in repo.by_name.get("pyrightconfig.json", []):
            try:
                obj = json.loads(strip_jsonc(repo.text(rel)))
            except ValueError:
                obj = None
            if isinstance(obj, dict):
                if obj.get("typeCheckingMode") == "strict":
                    hit = self.line_of(rel, r'"typeCheckingMode"')
                    add(strictness, "pyright-strict", rel, hit[0] if hit else 1, value="strict")
                if isinstance(obj.get("strict"), list) and obj["strict"]:
                    hit = self.line_of(rel, r'"strict"\s*:')
                    add(strictness, "pyright-strict-paths", rel, hit[0] if hit else 1, value=obj["strict"])
        for rel in repo.by_name.get("pyproject.toml", []):
            for number, raw in self.section_lines(rel, {"tool.pyright"}):
                if re.match(r"^\s*typeCheckingMode\s*=\s*[\"']strict[\"']", raw):
                    add(strictness, "pyright-strict", rel, number, value="strict")
                elif re.match(r"^\s*strict\s*=\s*\[\s*[\"']", raw):
                    add(strictness, "pyright-strict-paths", rel, number)
        for rel in repo.files + repo.above:
            base = posixpath.basename(rel)
            if re.match(r"^tsconfig[\w.\-]*\.json$", base):
                info = tsconfig_info(repo, rel)
                if info["strict"] is not None:
                    hit = self.line_of(rel, r'"strict"\s*:')
                    add(strictness, "tsconfig-strict", rel, hit[0] if hit else 1, value=info["strict"])
        for rel in repo.by_name.get("Cargo.toml", []):
            for number, raw in self.section_lines(rel, {"lints.rust", "workspace.lints.rust"}):
                if re.match(r"^\s*warnings\s*=\s*[\"']deny[\"']", raw):
                    add(strictness, "cargo-lints-deny-warnings", rel, number, value="deny")
        for rel in repo.files:
            if posixpath.basename(rel) in ("pom.xml", "build.gradle", "build.gradle.kts"):
                hit = self.line_of(rel, r"-Werror\b|<failOnWarning>\s*true")
                if hit:
                    add(strictness, "javac-werror", rel, hit[0])
                hit = self.line_of(rel, r"allWarningsAsErrors\s*(=\s*true|\.set\(\s*true\s*\))")
                if hit:
                    add(strictness, "kotlin-all-warnings-as-errors", rel, hit[0])
        for fact in self.ci_facts + self.script_facts:
            strictness.append(dict(fact, subproject=self.owner(dir_of(fact["file"]), subproject_dirs, cache)))
        strictness = [f for f in strictness if f["kind"] not in COVERAGE_FACT_KINDS]

        for name in (".coveragerc", "setup.cfg", "tox.ini", "pyproject.toml"):
            for rel in repo.by_name.get(name, []):
                hit = self.line_of(rel, r"^\s*fail_under\s*[=:]\s*([\d.]+)", re.M)
                if hit:
                    add(thresholds, "fail_under", rel, hit[0], value=hit[1].group(1))
        for name in ("pyproject.toml", "pytest.ini", "setup.cfg", "tox.ini"):
            for rel in repo.by_name.get(name, []):
                hit = self.line_of(rel, r"--cov-fail-under[= ]\s*([\d.]+)")
                if hit:
                    add(thresholds, "cov-fail-under", rel, hit[0], value=hit[1].group(1))
        for rel in repo.files:
            base = posixpath.basename(rel)
            if base in ("pom.xml", "build.gradle", "build.gradle.kts"):
                text = repo.text(rel)
                if "jacoco" in text.lower():
                    hit = self.line_of(rel, r"<minimum>\s*([\d.]+)|violationRules")
                    if hit:
                        add(thresholds, "jacoco-violation-rules", rel, hit[0], value=hit[1].group(1))
                hit = self.line_of(rel, r"minBound\s*\(?\s*(\d+)?")
                if hit:
                    add(thresholds, "kover-min-bound", rel, hit[0], value=hit[1].group(1))
            elif re.match(r"^(vitest|vite)\.config\.[mc]?[jt]s$", base):
                hit = self.line_of(rel, r"\bthresholds\b")
                if hit:
                    add(thresholds, "vitest-thresholds", rel, hit[0])
            elif re.match(r"^jest\.config\.(json|[mc]?[jt]s)$", base) or base == "package.json":
                hit = self.line_of(rel, r"\bcoverageThreshold\b")
                if hit:
                    add(thresholds, "jest-coverage-threshold", rel, hit[0])
            elif base in ("codecov.yml", ".codecov.yml", "codecov.yaml", ".codecov.yaml"):
                tree = parse_yaml(repo.text(rel))
                for key, value in walk_yaml(tree):
                    if key == "patch":
                        for inner_key, inner in walk_yaml(value):
                            if inner_key == "target":
                                add(thresholds, "codecov-patch-target", rel, getattr(inner, "line", 1),
                                    value=str(inner))
                                break
        for fact in self.ci_facts + self.script_facts:
            if fact["kind"] in COVERAGE_FACT_KINDS:
                thresholds.append(dict(fact, subproject=self.owner(dir_of(fact["file"]), subproject_dirs, cache)))
        key = lambda r: (r["file"], r["line"], r["kind"])
        return sorted(strictness, key=key), sorted(thresholds, key=key)

    # ---- docs -----------------------------------------------------------

    INSTALL_HEAD = re.compile(r"\b(install(ation)?|set ?up|getting started|quick ?start)\b", re.I)
    RUN_HEAD = re.compile(r"\b(usage|run(ning)?|start(ing)?|quick ?start|getting started)\b", re.I)
    TEST_HEAD = re.compile(r"\b(tests?|testing)\b", re.I)
    INSTALL_CMD = re.compile(
        r"\b(pip3? install|uv (sync|pip install|add)|poetry install|(npm|pnpm|yarn|bun) (install|ci)|"
        r"cargo (build|install)|go (install|get|mod download)|mvn (install|package|compile)|"
        r"\./?gradlew? (build|assemble)|gradle build|brew install|conda install|bundle install)\b")
    RUN_CMD = re.compile(
        r"\b(python3? (-m )?\S+|node \S+|(npm|pnpm|yarn|bun) (start|dev|run)|cargo run|go run|"
        r"\./?gradlew? run|mvn exec|java -jar|uv run|docker (compose )?up|make run)\b")
    TEST_CMD = re.compile(
        r"\b(pytest|python3? -m (unittest|pytest)|unittest|tox|nox|(npm|pnpm|yarn|bun) (run )?test|"
        r"jest|vitest|cargo (test|nextest)|go test|mvn (test|verify)|\./?gradlew? (test|check)|"
        r"gradle (test|check)|make test|just test)\b")

    def detect_docs(self):
        repo = self.repo
        readme = None
        for rel in sorted(repo.by_dir.get(".", [])):
            if re.match(r"^readme(\.[a-z]+)?$", rel, re.I):
                readme = rel
                break
        docs = {"readme": readme, "headings": [], "commands": [], "install": None, "run": None, "test": None,
                "contributing": None, "adr_dirs": [], "architecture_docs": [], "docs_dir": None}
        if readme:
            text = repo.text(readme)
            headings = self.headings(text, readme)
            docs["headings"] = headings[:80]
            docs["commands"] = self.readme_commands(text, readme)
            lines = text.splitlines()
            for key, head_re, cmd_re in (("install", self.INSTALL_HEAD, self.INSTALL_CMD),
                                         ("run", self.RUN_HEAD, self.RUN_CMD),
                                         ("test", self.TEST_HEAD, self.TEST_CMD)):
                docs[key] = self.find_section(headings, lines, head_re, cmd_re)
        for rel in repo.files:
            low = rel.lower()
            if docs["contributing"] is None and re.match(r"^((\.github|docs?)/)?contributing(\.[a-z]+)?$", low):
                docs["contributing"] = rel
            base = posixpath.basename(low)
            if re.match(r"^(architecture|design)(\.[a-z]+)?$", base) and len(docs["architecture_docs"]) < 10:
                docs["architecture_docs"].append(rel)
        for d in sorted(repo.dirs):
            low = d.lower()
            if posixpath.basename(low) in ("adr", "adrs", "decisions", "architecture-decisions") \
                    and len(docs["adr_dirs"]) < 10:
                docs["adr_dirs"].append(d)
            if posixpath.basename(low) in ("architecture",) and len(docs["architecture_docs"]) < 10:
                docs["architecture_docs"].append(d + "/")
        for name in ("docs", "doc"):
            if name in repo.dirs:
                docs["docs_dir"] = name
                break
        return docs

    GIT_DATE_CAP = 20

    def architecture_docs(self, docs):
        """architecture_docs[]: {kind, path, last_commit, line?}.

        kinds: architecture (ARCHITECTURE.md at the root or in docs/, docs/architecture*,
        a docs/architecture folder once) and readme-section (a README heading with
        "Architecture", with its line; last_commit is the README's). last_commit is the
        committer date of the newest commit, null without git. At most 20 git calls.
        """
        repo = self.repo
        rows = []
        folder_seen = False
        for rel in sorted(repo.files):
            low = rel.lower()
            if low in ("architecture.md", "docs/architecture.md") or re.match(r"^docs/architecture[^/]*$", low):
                rows.append({"kind": "architecture", "path": rel})
            elif low.startswith("docs/architecture/") and not folder_seen:
                folder_seen = True
                rows.append({"kind": "architecture", "path": "docs/architecture"})
        for heading in docs.get("headings") or []:
            if re.search(r"architecture", heading["text"], re.I) and docs.get("readme"):
                rows.append({"kind": "readme-section", "path": docs["readme"], "line": heading["line"]})
                break
        for index, row in enumerate(rows):
            row["last_commit"] = None
            if not repo.is_git or index >= self.GIT_DATE_CAP:
                continue
            out = run_git(repo.git_root, ["log", "-1", "--no-show-signature", "--format=%cI", "--",
                                          repo.top_rel(row["path"])])
            if out:
                row["last_commit"] = out.decode("utf-8", "replace").strip() or None
        return rows

    # ---- agent instructions (AGENTS.md, CLAUDE.md) --------------------------

    AGENT_FILES = ("AGENTS.md", "CLAUDE.md")
    PATH_PLACEHOLDER = re.compile(r"[*?<>{}\[\]$|]|(?<![A-Za-z])(N{3,}|X{3,}|Y{4})(?![A-Za-z])")
    PATH_CHARS = re.compile(r"^[\w.@+~\-/*?<>{}\[\]$|]+$")
    IMPORT_RE = re.compile(r"(?<![\w@/.\-])@((?:~/|/|\.{1,2}/)?(?:[\w.\-]|\\ )+(?:/(?:[\w.\-]|\\ )+)*/?)")
    STALE_PATH_CHARS = re.compile(r"^[\w.@+\-/]+$")
    LINK_RE = re.compile(r"\]\(\s*<?([^)\s>]+)|^\s{0,3}\[[^\]]+\]:\s*<?([^\s>]+)")
    PROSE_OPEN = "([{<*\"'（【《“‘"
    PROSE_CLOSE = ".,;:!?)]}>*\"'。，；：！？）】》”’、"

    def commit_date(self, rel):
        """The committer date of the newest commit of a path, ISO 8601; None when not committed or no git."""
        repo = self.repo
        if not repo.is_git:
            return None
        out = run_git(repo.git_root, ["log", "-1", "--no-show-signature", "--format=%cI", "--", repo.top_rel(rel)])
        return (out.decode("utf-8", "replace").strip() or None) if out else None

    def agent_text(self, rel):
        """The text of an instruction file: the first 1 MB, of an imported file the first AGENT_IMPORT_CHARS."""
        text = self.repo.text(rel)
        return text[:AGENT_IMPORT_CHARS] if rel in self._agent_imported else text

    def agent_lines(self, rel):
        """markdown_prose of an instruction file, made once. The front matter of a rule file is not prose."""
        if rel not in self._agent_lines:
            text = self.agent_text(rel)
            if self._agent_kinds.get(rel) == "rule":
                skip = frontmatter_end(text)
                if skip:
                    text = "\n" * skip + "\n".join(text.lstrip("﻿").splitlines()[skip:])
            self._agent_lines[rel] = markdown_prose(text)
        return self._agent_lines[rel]

    def in_repository(self, rel):
        """rel names a file or a folder of the repository.

        A listed file, a folder with listed files, or a folder on disk (git does not list an
        empty or ignored folder). Above the scanned folder, where files are not listed: what is
        on disk. Nothing whose real path leaves the repository counts.
        """
        if rel not in self._in_repository:
            repo = self.repo
            found = rel in repo.file_set or rel in repo.dirs
            if not found:
                real = os.path.realpath(os.path.join(repo.root, rel))
                if inside(real, repo.fence) and self.spelled_on_disk(rel):
                    found = os.path.exists(real) if rel.startswith("../") else os.path.isdir(real)
            self._in_repository[rel] = found
        return self._in_repository[rel]

    def spelled_on_disk(self, rel):
        """Every part of rel is a directory entry with exactly this spelling (a file system that
        ignores case would take any)."""
        here = self.repo.root
        for part in rel.split("/"):
            if part != "..":
                if here not in self._listings:
                    try:
                        self._listings[here] = set(os.listdir(here))
                    except OSError:
                        self._listings[here] = set()
                if part not in self._listings[here]:
                    return False
            here = os.path.join(here, part)
        return True

    def is_folder(self, rel):
        return rel not in self.repo.file_set and os.path.isdir(os.path.join(self.repo.root, rel))

    def readable(self, rel):
        """rel is a listed file that may be read: above the scanned folder only when its real path stays inside."""
        repo = self.repo
        if rel not in repo.file_set:
            return False
        if not rel.startswith("../"):
            return True
        real = os.path.realpath(os.path.join(repo.root, rel))
        return inside(real, repo.fence) and os.path.isfile(real)

    def skipped_target(self, rel):
        """rel is in a folder the scan leaves out (node_modules, .repo-healthcheck, a build folder)."""
        parts = [p for p in rel.split("/") if p != ".."]
        return any(p in SKIP_DIRS or p.endswith(".egg-info") for p in parts) or \
            any(rel == s or rel.startswith(s + "/") for s in self.repo.skipped)

    def scanned_path(self, path):
        """A path relative to the scanned folder, normalised; None when it leaves the repository or is its root."""
        repo = self.repo
        top = posixpath.normpath(posixpath.join(repo.subpath, path))
        if top in (".", repo.subpath) or top.startswith(".."):
            return None
        return self.repo_path(top)

    def written_path(self, source, raw, how):
        """A path written in an instruction file as (repository path, exists), or None when it is not one.

        how is code or prose (inline code, plain text: read from the repository root first), link
        or import (read from the folder of the file first). A link target that starts with "/"
        is read from the top of the git repository. A pattern points at the folder before it.
        Only a target named like a decisions place (decision_target) outside the skipped folders
        is returned. A target that does not exist is returned for code, link and import when its
        first folder exists (or it is a file name at the root); a prose path only when it exists.
        """
        repo = self.repo
        raw = raw.strip().strip("<>")
        if how == "link":
            cut = min([i for i in (raw.find("#"), raw.find("?")) if i >= 0] or [len(raw)])
            raw = raw[:cut]
        raw = re.sub(r":\d+(-\d+)?$", "", raw).rstrip(".,;:!")
        if not raw or "://" in raw or raw.startswith(("~", "#", "mailto:", "//", "@")) or not self.PATH_CHARS.match(raw):
            return None
        rooted = raw.startswith("/")
        if rooted and how != "link":
            return None
        folder = raw.endswith("/")
        parts = [p for p in raw.strip("/").split("/") if p]
        for index, part in enumerate(parts):
            if self.PATH_PLACEHOLDER.search(part):
                parts = parts[:index]
                folder = True
                break
        if not parts:
            return None
        dotted = parts[0] == "."
        written = posixpath.normpath("/".join(parts))
        parts = written.split("/")
        named = [p for p in parts if p != ".."]             # the path as written, without the way up
        low = written.lower()
        if not named or written == "." or not any(word in low for word in DECISION_WORDS):
            return None
        from_file = self.scanned_path(posixpath.join(dir_of(source), written))
        from_root = self.scanned_path(written)
        from_top = self.repo_path(posixpath.normpath(written)) if repo.subpath != "." else None
        if rooted:
            options = [from_top if repo.subpath != "." else from_root]
        elif parts[0] == "..":
            options = [from_file]
        elif dotted or how in ("link", "import") or source.startswith("../"):
            options = [from_file, from_root, from_top]
        else:
            options = [from_root, from_file, from_top]
        options = [o for i, o in enumerate(options) if o and o not in options[:i] and not self.skipped_target(o)]
        for option in options:
            if self.in_repository(option) and decision_target(
                    repo.top_rel(option) if option.startswith("../") else option, self.is_folder(option)):
                return option, True
        if how == "prose":
            return None
        has_extension = bool(re.search(r"\.[A-Za-z0-9]{1,8}$", named[-1])) and not folder
        if not has_extension and (how == "import" or len(named) == 1):
            return None
        for option in options:
            segments = option.split("/")
            first = "/".join(segments[:len(segments) - len(named) + 1])
            if len(named) > 1 and not self.in_repository(first):
                continue                                    # `feature/architecture`: a branch, not a path
            if not self.in_repository(option) and decision_target(
                    repo.top_rel(option) if option.startswith("../") else option, folder or not has_extension):
                return option, False
        return None

    def written_paths(self, rel):
        """(line, raw text, how) of what an instruction file writes that may be an import or a pointer.

        how is code (inline code), link (a link target), import (`@path`) or prose (a word of
        the plain text with a "/" in it; from a word with non-ASCII text also the ASCII paths
        inside it). Every `@path`, and of the others those with one of DECISION_WORDS in them;
        the first AGENT_PATHS_PER_FILE of a file.
        """
        left = AGENT_PATHS_PER_FILE
        for number, _raw, prose, code in self.agent_lines(rel):
            found = [(text, "code") for text in code]
            found += [(m.group(1) or m.group(2), "link") for m in self.LINK_RE.finditer(prose)]
            found += [(m.group(1), "import") for m in self.IMPORT_RE.finditer(prose)]
            for word in prose.split():
                word = word.lstrip(self.PROSE_OPEN).rstrip(self.PROSE_CLOSE)
                if "/" not in word or "://" in word or word.startswith("@"):
                    continue
                found.append((word, "prose"))
                if not word.isascii():
                    found += [(inner.rstrip(self.PROSE_CLOSE), "prose")
                              for inner in re.findall(r"[A-Za-z0-9_.\-/]+", word) if "/" in inner]
            for text, how in found:
                low = text.lower()
                if how != "import" and not any(word in low for word in DECISION_WORDS):
                    continue
                if left <= 0:
                    return
                left -= 1
                yield number, text, how

    def agent_files(self):
        """The instruction files, then the files they import, breadth first to AGENT_MAX_HOPS hops.

        Roots, in this order: AGENTS.md and CLAUDE.md of the scanned folder, .claude/CLAUDE.md,
        CLAUDE.local.md, every .claude/rules/**/*.md, then AGENTS.md, CLAUDE.md and CLAUDE.local.md of the
        folders above it (inside the git repository). Each entry is {path, kind, hops, imported_by?}
        with kind agents, claude, local, rule or import. self._agent_imports gets one record for every
        @import written in a file at fewer than AGENT_MAX_HOPS hops.
        """
        repo = self.repo
        files, seen = [], set()
        self._agent_imports = []
        self._agent_kinds = {}

        reals = {}
        self._agent_aliases = {}

        def add(rel, kind, **extra):
            if rel in seen or len(files) >= AGENT_FILE_CAP:
                return None
            if "\x00" in repo.text(rel):                       # a binary file is not instructions
                seen.add(rel)
                return None
            real = os.path.realpath(os.path.join(repo.root, rel))
            if real in reals:                                  # a symlink to a file that is already read
                self._agent_aliases[rel] = (reals[real], kind)
                seen.add(rel)
                return None
            reals[real] = rel
            seen.add(rel)
            self._agent_kinds[rel] = kind
            entry = dict({"path": rel, "kind": kind}, **extra)
            files.append(entry)
            return entry

        kinds = {"AGENTS.md": "agents", "CLAUDE.md": "claude", "CLAUDE.local.md": "local"}
        for name in ("AGENTS.md", "CLAUDE.md"):
            if name in repo.by_dir.get(".", ()):
                add(name, kinds[name], hops=0)
        if "CLAUDE.md" in repo.by_dir.get(".claude", ()):
            add(".claude/CLAUDE.md", "claude", hops=0)
        if "CLAUDE.local.md" in repo.by_dir.get(".", ()):
            add("CLAUDE.local.md", "local", hops=0)
        for rel in sorted(f for f in repo.files if f.startswith(".claude/rules/") and f.endswith(".md")):
            add(rel, "rule", hops=0)
        for up in repo.up_dirs():
            for name in ("AGENTS.md", "CLAUDE.md", "CLAUDE.local.md"):
                if self.readable(up + "/" + name):
                    add(up + "/" + name, kinds[name], hops=0)
        queue = [(entry["path"], 0) for entry in files]
        while queue:
            rel, level = queue.pop(0)
            if level >= AGENT_MAX_HOPS:
                continue
            for number, raw, how in self.written_paths(rel):
                if how != "import" or len(self._agent_imports) >= AGENT_IMPORT_CAP:
                    continue
                target = raw.rstrip(".,;:!").replace("\\ ", " ")
                if not import_looks_like_file(target):
                    continue                                  # `@alice`, `@pytest.fixture`, `@types/node`
                kind = "home" if target.startswith("~/") else ("absolute" if target.startswith("/") else "repo")
                resolved = None
                if kind == "repo":
                    candidate = self.scanned_path(posixpath.join(dir_of(rel), target))
                    if candidate and self.readable(candidate):
                        resolved = candidate
                        if resolved in self._agent_aliases:
                            resolved = self._agent_aliases[resolved][0]
                self._agent_imports.append({"path": rel, "line": number, "target": target, "kind": kind,
                                            "resolved": resolved, "exists": (resolved is not None) if kind == "repo"
                                            else None, "hops": level + 1})
                if resolved and resolved not in seen:
                    entry = add(resolved, "import", imported_by=rel, hops=level + 1)
                    if entry:
                        self._agent_imported.add(resolved)
                        queue.append((resolved, level + 1))
        return files

    def closure(self, roots):
        """The files reached from roots by the recorded @imports (the roots included)."""
        reached = set(roots)
        grown = True
        while grown:
            grown = False
            for item in self._agent_imports:
                if item["path"] in reached and item["resolved"] and item["resolved"] not in reached:
                    reached.add(item["resolved"])
                    grown = True
        return reached

    def stale_path(self, source, raw):
        """The path an instruction file writes as inline code when its first folder exists and it does not.

        A path has a "/", only letters, digits and _ . @ + - /, no URL scheme, and two parts or more. A
        place for architecture decisions is a pointer (agent_docs.decisions), never a stale path.
        """
        text = re.sub(r":\d+(-\d+)?$", "", raw.strip().strip("<>")).rstrip(".,;:!")
        if not text or "/" not in text or "://" in text or text.startswith(("/", "~", "#", "@", "-")) \
                or not self.STALE_PATH_CHARS.match(text):
            return None
        parts = [p for p in text.strip("/").split("/") if p]
        if not parts or not (text.endswith("/") or re.search(r"\.\w+$", parts[-1])):
            return None
        dotted = parts[0] == "."
        written = posixpath.normpath("/".join(parts))
        parts = written.split("/")
        named = [p for p in parts if p != ".."]
        if len(named) < 2 or written == ".":
            return None
        if self.written_path(source, raw, "code") is not None:
            return None
        repo = self.repo
        from_file = self.scanned_path(posixpath.join(dir_of(source), written))
        from_root = self.scanned_path(written)
        from_top = self.repo_path(posixpath.normpath(written)) if repo.subpath != "." else None
        if parts[0] == "..":
            options = [from_file]
        elif dotted or source.startswith("../"):
            options = [from_file, from_root, from_top]
        else:
            options = [from_root, from_file, from_top]
        options = [o for i, o in enumerate(options) if o and o not in options[:i] and not self.skipped_target(o)]
        if not options or any(self.in_repository(o) or self.name_starts(o) for o in options):
            return None
        for option in options:
            segments = option.split("/")
            if self.in_repository("/".join(segments[:len(segments) - len(named) + 1])):
                return text
        return None

    def name_starts(self, rel):
        """Some listed file or folder has a path that starts with rel (`docs/02` for `docs/02-x.md`)."""
        if self._sorted_files is None:
            self._sorted_files = sorted(self.repo.file_set)
        stem = rel.rstrip("/")
        i = bisect.bisect_left(self._sorted_files, stem)
        return i < len(self._sorted_files) and self._sorted_files[i].startswith(stem)

    def claude_hooks(self):
        """The commands of the hooks in .claude/settings.json: {file, line, event, command, tools[]}."""
        repo = self.repo
        rel = ".claude/settings.json"
        if rel not in repo.file_set:
            return []
        obj, error = repo.json_file(rel)
        hooks = obj.get("hooks") if error is None and isinstance(obj, dict) else None
        if not isinstance(hooks, dict):
            return []
        found = []

        def walk(node, event):
            if isinstance(node, dict):
                command = node.get("command")
                if isinstance(command, str) and command.strip():
                    found.append((event, command))
                for value in node.values():
                    walk(value, event)
            elif isinstance(node, list):
                for item in node:
                    walk(item, event)

        for event in sorted(hooks):
            walk(hooks[event], event)
        text = repo.text(rel)
        out = []
        for event, command in found[:CLAUDE_HOOK_CAP]:
            at = text.find(json.dumps(command)[1:41])
            names = sorted({hit.tool.name for hit in self.reader.read(PROJECT_DIR_RE.sub(".", command)).hits})
            out.append({"file": rel, "line": text.count("\n", 0, at) + 1 if at >= 0 else 1, "event": event,
                        "command": command[:200], "tools": names})
        return out

    def agent_docs(self, languages):
        """agent_docs: {files, stack, decisions, ...}; the module docstring has the shape and the rules."""
        files = self.agent_files()
        entries = {entry["path"]: entry for entry in files}
        for entry in files:
            if entry["kind"] == "rule":
                found = strict_frontmatter(self.agent_text(entry["path"]))
                entry["scope"] = "scoped" if found["status"] == "ok" and found["paths"] else "unscoped"
                entry["frontmatter"] = {"status": found["status"], "paths": found["paths"][:AGENT_STALE_CAP],
                                        "reason": found["reason"], "line": found["line"]}
        counting = self.closure([e["path"] for e in files if e["kind"] in ("agents", "claude", "local")
                                 or (e["kind"] == "rule" and e["scope"] == "unscoped")])
        claude = self.closure([e["path"] for e in files if e["kind"] in ("claude", "local", "rule")])
        heads = {"stack": None, "decisions": None}
        seen = set()
        kept = {True: [], False: []}
        prose = []
        stale, mentions, scanned = [], defaultdict(list), 0
        for order, entry in enumerate(files):
            rel = entry["path"]
            lines = self.agent_lines(rel)
            text = self.agent_text(rel)
            entry["lines"] = len(text.splitlines())
            entry["chars"] = len(text)
            entry["last_commit"] = self.commit_date(rel)
            entry["counts"] = rel in counting
            if entry["kind"] != "import":
                for number, _raw, line_prose, code in lines:
                    for span in code if len(stale) < AGENT_STALE_CAP and scanned < AGENT_STALE_SCAN_CAP else ():
                        scanned += 1
                        at = _raw.find(span)
                        target = None if at >= 0 and negated(_raw, at) else self.stale_path(rel, span)
                        if target and not any(
                                s["path"] == rel and s["target"] == target for s in stale):
                            stale.append({"path": rel, "line": number, "target": target})
                    for name, how in ([(n, "prose") for n in tool_mentions(line_prose, False, _raw)] +
                                      [(n, "code") for span in code for n in tool_mentions(span, True, _raw)]):
                        if len(mentions[name]) < MENTION_PER_TOOL and not any(
                                m["path"] == rel and m["line"] == number for m in mentions[name]):
                            mentions[name].append({"tool": name, "path": rel, "line": number, "how": how})
            if rel not in counting:
                continue
            prose.extend(line[2] for line in lines)
            if posixpath.splitext(rel)[1].lower() in DOC_EXTENSIONS:
                for heading in markdown_headings(lines):
                    where = {"path": rel, "line": heading["line"], "text": heading["text"]}
                    if heads["stack"] is None and stack_heading(heading["text"]):
                        heads["stack"] = where
                    if heads["decisions"] is None and DECISIONS_HEAD.search(heading["text"]):
                        heads["decisions"] = where
            for number, raw, how in self.written_paths(rel):
                found = self.written_path(rel, raw, how)
                if not found or (rel, found[0]) in seen:
                    continue
                seen.add((rel, found[0]))
                if len(kept[found[1]]) < AGENT_LIST_CAP:
                    kept[found[1]].append((order, number, len(seen),
                                           {"path": rel, "line": number, "target": found[0], "exists": found[1]}))
        pointers = sorted(kept[False] + kept[True][:AGENT_LIST_CAP - len(kept[False])], key=lambda p: p[:3])
        named = languages_named("\n".join(prose), primary_languages(languages))
        agents_md = [e["path"] for e in files if e["kind"] == "agents"]
        aliases = self._agent_aliases
        linked = any(target in agents_md and kind in ("claude", "local") for target, kind in aliases.values())
        claude_roots = [e["path"] for e in files if e["kind"] in ("claude", "local")] + sorted(
            p for p, (target, kind) in aliases.items() if kind in ("claude", "local"))
        local_tracked = []
        for entry in files:
            if entry["kind"] == "local" and self.repo.is_git:
                out = run_git(self.repo.git_root, ["ls-files", "--", self.repo.top_rel(entry["path"])])
                if out and out.strip():
                    local_tracked.append(entry["path"])
        return {"files": files,
                "stack": {"heading": heads["stack"], "languages_named": [lang for lang, ok in named if ok],
                          "languages_missing": [lang for lang, ok in named if not ok]},
                "decisions": {"pointers": [p[3] for p in pointers], "heading": heads["decisions"]},
                "imports": self._agent_imports,
                "agents_md": {"paths": agents_md,
                              "claude_roots": claude_roots,
                              "imported": linked or any(i["resolved"] in agents_md and i["path"] in claude
                                              for i in self._agent_imports)},
                "local_tracked": local_tracked,
                "stale_paths": stale,
                "tool_mentions": [m for name in sorted(mentions) for m in mentions[name]],
                "hooks": self.claude_hooks()}

    @staticmethod
    def headings(text, rel):
        out = []
        lines = text.splitlines()
        in_fence = False
        for number, line in enumerate(lines, 1):
            if line.lstrip().startswith(("```", "~~~")):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            m = re.match(r"^(#{1,6})\s+(.*)$", line)
            if m:
                out.append({"level": len(m.group(1)), "text": m.group(2).rstrip().rstrip("#").rstrip(),
                            "line": number})
            elif rel.lower().endswith(".rst") and number < len(lines) and line.strip() \
                    and re.match(r"^([=\-~^])\1{2,}\s*$", lines[number]):
                out.append({"level": 1, "text": line.strip(), "line": number})
        return out

    @staticmethod
    def find_section(headings, lines, head_re, cmd_re):
        for h in headings:
            if head_re.search(h["text"]):
                return {"found": True, "via": "heading", "line": h["line"]}
        for number, line in enumerate(lines, 1):
            if cmd_re.search(line):
                return {"found": True, "via": "command", "line": number}
        return {"found": False, "via": None, "line": None}

    # ---- README commands --------------------------------------------------

    README_SHELL = {"sh", "bash", "shell", "zsh", "console", "shell-session", "terminal", "shellsession"}

    @staticmethod
    def readme_blocks(text):
        """([(language, [(line, text)])] fenced blocks, [(line, text)] inline code spans)."""
        blocks = []
        inline = []
        fence = None
        for number, raw in enumerate(text.splitlines(), 1):
            m = re.match(r"^\s{0,3}(`{3,}|~{3,})\s*([\w+\-.]*)", raw)
            if fence is None:
                if m:
                    fence = (m.group(1), m.group(2).lower(), [])
                    blocks.append(fence)
                    continue
                for span in re.finditer(r"(`+)([^`\n]+?)\1", raw):
                    inline.append((number, span.group(2).strip()))
            elif m and m.group(1)[0] == fence[0][0] and len(m.group(1)) >= len(fence[0]) and not m.group(2):
                fence = None
            else:
                fence[2].append((number, raw))
        return [(b[1], b[2]) for b in blocks], inline

    def readme_commands(self, text, readme):
        """Shell commands of the README with what can be checked without running them."""
        base = dir_of(readme)
        blocks, inline = self.readme_blocks(text)
        found = []
        seen = set()

        def add(number, argv, cwd):
            record = self.check_command(argv, cwd)
            key = (number, record["command"])
            if key not in seen and len(found) < 200:
                seen.add(key)
                record["line"] = number
                found.append(record)

        for language, lines in blocks:
            cwd = [base]
            if language in self.README_SHELL and language not in ("console", "shell-session", "shellsession"):
                body = "\n".join("" if README_PLACEHOLDER.search(text_) else re.sub(r"^(\s*)[$>] ", r"\1", text_)
                                 for _n, text_ in lines)
                self.readme_units(body, lines[0][0] if lines else 1, cwd, add)
            elif language in self.README_SHELL or language == "":
                for number, raw in lines:
                    stripped = raw.strip()
                    if README_PLACEHOLDER.search(stripped):
                        continue
                    if stripped.startswith("$ "):
                        self.readme_units(stripped[2:], number, cwd, add)
                    elif language == "" and posixpath.basename(stripped.split(" ")[0]) in README_KNOWN_PROGRAMS:
                        self.readme_units(stripped, number, cwd, add)
        for number, span in inline:
            words = span.split()
            if README_PLACEHOLDER.search(span) or not words or posixpath.basename(words[0]) not in README_KNOWN_PROGRAMS:
                continue
            if len(words) == 1 and words[0] not in README_STANDALONE:
                continue
            self.readme_units(span, number, [base], add)
        found.sort(key=lambda r: r["line"])
        return found

    def readme_units(self, body, first_line, cwd, add):
        for unit in split_commands(body):
            argv = unit.argv
            if not argv or argv[0].startswith(("<", "{", "[")) or posixpath.basename(argv[0]) in README_IGNORED:
                continue
            if argv[0] in ("sh", "bash", "zsh") and len(argv) == 1:
                continue
            if argv[0] == "cd":
                target = argv[1] if len(argv) > 1 else "."
                joined = posixpath.normpath(posixpath.join(cwd[0], target)) if cwd[0] is not None and \
                    not target.startswith(("/", "~", "$")) else None
                cwd[0] = joined if joined is not None and not joined.startswith("..") else None
                continue
            add(first_line + unit.line, argv, cwd[0])

    def check_command(self, argv, cwd):
        """{"command", "kind", "check", "why"} of one README command."""
        probe = []
        out = Outcome()
        self.reader.command(out, argv, 0, Ctx(follow=False, probe=probe))
        env = {}
        stripped = self.reader.strip_wrappers(argv, env)
        command = " ".join(argv)[:200]
        if not stripped:
            return {"command": command, "kind": "other", "check": "unknown", "why": "nothing to check"}
        prog = re.sub(r"@[^@/]*$", "", posixpath.basename(stripped[0]))
        args = stripped[1:]
        results = []
        if cwd is None:
            results.append(("unknown", "the directory is not known after `cd`"))
        else:
            for kind, name, scope, explicit in probe:
                results.append(self.check_script(kind, name, scope, explicit, cwd))
            if prog in ("make", "gmake", "just") and not probe:
                results.append(self.check_bare_runner(prog, args, cwd))
            results.extend(self.check_paths(stripped, prog, args, cwd))
            results.extend(self.check_tool_command(prog, args, cwd))
        missing = [r for r in results if r[0] == "missing"]
        ok = [r for r in results if r[0] == "ok"]
        unknown = [r for r in results if r[0] == "unknown"]
        if missing:
            check, why = missing[0]
        elif unknown:
            check, why = unknown[0]
        elif ok:
            check, why = ok[0]
        else:
            check, why = "unknown", "not checkable without running it"
        return {"command": command, "kind": self.readme_kind(prog, args, out, probe), "check": check, "why": why}

    def find_up(self, cwd, names):
        """First existing file of names in cwd or a folder above it (inside the scanned folder)."""
        for d in ancestors(cwd):
            for name in names:
                if join(d, name) in self.repo.file_set:
                    return join(d, name)
        return None

    def check_script(self, kind, name, scope, explicit, cwd):
        if kind == "npm":
            if scope.get("workspace"):
                dirs = self.workspace_dirs_for(scope.get("filters") or [])
                if dirs is None:
                    return "unknown", "no workspace found"
                dirs = set(dirs)
            else:
                package = self.find_up(cwd, ["package.json"])
                if package is None:
                    return "missing", "no package.json in %s or above" % cwd
                dirs = {dir_of(package)}
            if any(e["dir"] in dirs for e in self.scripts["npm"].get(name, [])):
                return "ok", "script `%s` exists in package.json" % name
            if name == "start" and join(cwd, "server.js") in self.repo.file_set:
                return "ok", "`npm start` runs server.js"
            if not explicit:
                return "unknown", "`%s` is not a script; it may be a binary or a built-in command" % name
            return "missing", "package.json has no script `%s`" % name
        label = "Makefile" if kind == "make" else "justfile"
        directory = posixpath.normpath(posixpath.join(cwd, scope["directory"])) if scope.get("directory") else cwd
        files = [f for f in (self.repo.by_dir.get(directory) or []) if f in
                 (("Makefile", "GNUmakefile", "makefile") if kind == "make" else ("justfile", "Justfile", ".justfile"))]
        if not files:
            return "missing", "no %s in %s" % (label, directory)
        if any(e["dir"] == directory for e in self.scripts[kind].get(name, [])):
            return "ok", "%s has the %s `%s`" % (label, "target" if kind == "make" else "recipe", name)
        if kind == "make" and re.search(r"^-?include\b", self.repo.text(join(directory, files[0])), re.M):
            return "unknown", "target `%s` may come from an included makefile" % name
        return "missing", "%s has no %s `%s`" % (label, "target" if kind == "make" else "recipe", name)

    def check_bare_runner(self, prog, args, cwd):
        kind = "just" if prog == "just" else "make"
        names = ("justfile", "Justfile", ".justfile") if kind == "just" else ("Makefile", "GNUmakefile", "makefile")
        if any(join(cwd, n) in self.repo.file_set for n in names):
            return "ok", "%s exists" % (names[0])
        return "missing", "no %s in %s" % (names[0], cwd)

    PATH_FLAGS = {"-f": {"make", "gmake", "docker", "docker-compose", "mvn", "mvnw"}, "--file": {"make", "docker",
                  "docker-compose", "mvn", "mvnw"}, "-r": {"pip", "pip3", "uv"}, "--requirement": {"pip", "pip3", "uv"},
                  "-c": {"pip", "pip3"}, "--constraint": {"pip", "pip3"}, "--manifest-path": {"cargo"},
                  "-b": {"gradle", "gradlew"}}
    INTERPRETERS = {"bash", "sh", "zsh", "python", "python3", "node", "deno", "ruby", "perl", "ts-node", "tsx"}

    def check_paths(self, argv, prog, args, cwd):
        """Existence of the repository paths a command names."""
        results = []

        def look(path):
            if (not path or path.startswith(("-", "/", "~", "http")) or re.search(r"[*?\[\]{}<>$|;=]|\.\.\.|://", path)
                    or path in (".", "..")):
                return
            rel = posixpath.normpath(posixpath.join(cwd, path))
            if rel.startswith(".."):
                return
            if rel in self.repo.file_set or rel in self.repo.dirs:
                results.append(("ok", "%s exists" % path))
            else:
                results.append(("missing", "%s does not exist" % path))

        if "/" in argv[0]:
            look(argv[0])
        base = re.sub(r"[0-9.]+$", "", prog) if prog.startswith("python") else prog
        if base in self.INTERPRETERS or prog in self.INTERPRETERS:
            i = 0
            while i < len(args):
                a = args[i]
                if a == "-m" or a == "-c" or a == "-e":
                    break
                if not a.startswith("-"):
                    if "/" in a or re.search(r"\.(sh|py|js|mjs|cjs|ts|rb|pl)$", a):
                        look(a)
                    break
                i += 1
        previous_flag = False
        for index, a in enumerate(args):
            if a == "--":
                break
            if a.startswith("-"):
                flag, eq, value = a.partition("=")
                if prog in self.PATH_FLAGS.get(flag, ()):
                    target = value if eq else (args[index + 1] if index + 1 < len(args) else "")
                    look(target)
                previous_flag = not eq
                continue
            if previous_flag:
                previous_flag = False
                continue
            if "/" in a and re.search(r"\.[A-Za-z0-9]{1,5}$", a) and prog in README_KNOWN_PROGRAMS \
                    and prog not in self.INTERPRETERS:
                look(a)
        return results

    def check_tool_command(self, prog, args, cwd):
        results = []
        sub = first_positional(args)
        if prog.startswith("python") and "-m" in args and args.index("-m") + 1 < len(args):
            results.append(self.check_python_module(args[args.index("-m") + 1], cwd))
        elif prog == "cargo":
            sub = next((a for a in args if not a.startswith(("+", "-"))), None)
            if sub:
                if sub in CARGO_BUILTIN:
                    results.append(("ok", "`cargo %s` is a cargo command" % sub))
                elif sub in CARGO_PLUGINS:
                    results.append(("ok", "`cargo %s` is a common cargo plugin" % sub))
                else:
                    close = difflib.get_close_matches(sub, sorted(CARGO_BUILTIN), 1, 0.75)
                    results.append(("missing", "`cargo %s` is not a cargo command (did you mean `%s`?)" % (sub, close[0]))
                                   if close else ("unknown", "`cargo %s` is not built in; it may be a plugin" % sub))
        elif prog == "go":
            if sub:
                if sub in GO_SUBCOMMANDS:
                    results.append(("ok", "`go %s` is a go command" % sub))
                else:
                    results.append(("missing", "`go %s` is not a go command" % sub))
        elif prog in ("mvn", "mvnw", "mvnd"):
            goals = [a for a in args if not a.startswith("-")]
            for goal in goals:
                if ":" in goal:
                    results.append(("unknown", "`%s` is a plugin goal" % goal))
                elif goal in MVN_PHASES:
                    results.append(("ok", "`%s` is a Maven phase" % goal))
                else:
                    results.append(("missing", "`%s` is not a Maven phase" % goal))
        elif prog in ("gradle", "gradlew"):
            for task in [a for a in args if not a.startswith("-")]:
                name = task.split(":")[-1]
                if name in GRADLE_STANDARD_TASKS:
                    results.append(("ok", "`%s` is a standard Gradle task" % name))
                elif any(re.search(r"\b" + re.escape(name) + r"\b", self.repo.text(f)) for f in self.repo.files
                         if f.endswith((".gradle", ".gradle.kts"))):
                    results.append(("ok", "`%s` appears in the build files" % name))
                else:
                    results.append(("unknown", "`%s` is not a standard task and is not in the build files" % name))
        return results

    def check_python_module(self, module, cwd):
        module = module.split(" ")[0]
        path = module.replace(".", "/")
        roots = [cwd, posixpath.join(cwd, "src")] if cwd != "." else [".", "src"]
        for root in roots:
            for candidate in (join(root, path + ".py"), join(root, path + "/__init__.py"),
                              join(root, path + "/__main__.py")):
                if candidate in self.repo.file_set:
                    return "ok", "module `%s` is in the repository" % module
        top = module.split(".")[0]
        if top in PYTHON_STDLIB_MODULES:
            return "ok", "`%s` is in the standard library" % module
        for rel in self.repo.by_name.get("pyproject.toml", []):
            m = re.search(r"^name\s*=\s*[\"']([^\"']+)", "\n".join(t for _n, t in self.section_lines(rel, {"project"})), re.M)
            if m and m.group(1).replace("-", "_").lower() == top.lower():
                return "missing", "the project `%s` has no module `%s` in the repository" % (m.group(1), module)
        return "unknown", "`%s` is not in the repository; it may be an installed package" % module

    @staticmethod
    def kind_from_name(name):
        low = name.lower()
        if re.search(r"(^|[:\-_])(test|tests|spec|e2e|unit|integration|coverage|cov)($|[:\-_])", low):
            return "test"
        if re.search(r"lint|format|fmt|typecheck|type-check|check|style|prettier|eslint|mypy|types", low):
            return "lint"
        if re.search(r"build|compile|dist|bundle|package|release", low):
            return "build"
        if re.search(r"^(dev|start|serve|watch|run|preview|up|storybook)($|[:\-_])", low):
            return "run"
        if re.search(r"install|^ci$|setup|bootstrap|sync|^deps", low):
            return "install"
        return "other"

    def readme_kind(self, prog, args, out, probe):
        if out.installs:
            return "install"
        if probe:
            return self.kind_from_name(probe[0][1])
        kind = self.build_tool_kind(prog, args)
        if kind:
            return kind
        categories = {hit.tool.category for hit in out.hits}
        if categories & {"tests", "coverage"}:
            return "test"
        if categories & {"lint", "format", "types", "static", "deps_audit", "secrets", "hooks"}:
            return "lint"
        if prog in ("make", "gmake", "just"):
            return "run" if not args else "other"
        if prog == "docker" or prog == "docker-compose":
            return "run" if "up" in args or "run" in args else "build" if "build" in args else "other"
        if prog.startswith("python") or prog in ("node", "deno", "uvicorn", "gunicorn", "flask", "ruby"):
            return "run"
        return "other"

    @staticmethod
    def build_tool_kind(prog, args):
        """The kind of a cargo, go, Maven or Gradle command, or None for another program."""
        sub = first_positional(args)
        if prog == "cargo":
            sub = next((a for a in args if not a.startswith(("+", "-"))), None)
            return {"test": "test", "t": "test", "nextest": "test", "build": "build", "b": "build", "run": "run",
                    "r": "run", "clippy": "lint", "fmt": "lint", "check": "lint", "fetch": "install",
                    "install": "install"}.get(sub or "")
        if prog == "go":
            return {"test": "test", "build": "build", "run": "run", "vet": "lint", "fmt": "lint", "get": "install",
                    "install": "install"}.get(sub or "")
        goals = [a for a in args if not a.startswith("-")]
        if prog in ("mvn", "mvnw", "mvnd"):
            if any(g in ("test", "verify") for g in goals):
                return "test"
            if any(g in ("package", "compile", "install", "clean", "deploy") for g in goals):
                return "build"
            return "run" if any(g.startswith(("exec:", "spring-boot:run")) for g in goals) else None
        if prog in ("gradle", "gradlew"):
            if any(g in ("build", "assemble", "clean", "jar") for g in goals):
                return "build"
            if any(g in ("test", "check") for g in goals):
                return "test"
            return "run" if any(g in ("run", "bootRun") for g in goals) else None
        return None

    # ---- assembly -------------------------------------------------------

    # ---- documents ------------------------------------------------------

    def documents(self, languages, records, subprojects, ci, precommit):
        """(the `documents` fact, the files whose links are read). The module docstring has the rule."""
        repo = self.repo
        files = [rel for rel in repo.files if is_document(rel)]
        lines = sum(stats["loc"] + stats["test_loc"] for stats in languages.values())
        for rel in self.code_files:
            if lines >= DOCUMENTS_MAX_LOC:
                break                                           # enough to decide: the rest is not read
            lines += self.other_lines(rel)
        why = []
        if len(files) < DOCUMENTS_MIN_FILES:
            why.append("%d document files, under %d" % (len(files), DOCUMENTS_MIN_FILES))
        if lines >= DOCUMENTS_MAX_LOC:
            why.append("%d or more code lines" % DOCUMENTS_MAX_LOC)
        tests = sum(stats["test_files"] for stats in languages.values())
        if tests:
            why.append("%d test files" % tests)
        rows = list(precommit.get("tools") or [])
        for folder, entry, _langs, _stats, _loc in records:
            found = self.publishable(entry["manifests"])
            if found:
                why.append("%s publishes a package" % found["file"])
            for rel in entry["manifests"]:
                if posixpath.basename(rel) in COMPILED_MANIFESTS:
                    why.append("%s is the manifest of a compiled language" % rel)
            for spec in COMMAND_SPECS:
                hit = repo.match_spec(spec, folder)
                if hit:
                    why.append("%s declares a command" % hit[0])
        for record in subprojects:
            rows += [row for group in record["categories"].values() for row in group]
        for item in ci.get("files") or []:
            rows += [dict(row, file=item["file"]) for row in item.get("tools") or []]
        language = {tool.name: tool.language for tool in ALL_TOOLS}
        tools = sorted({(row["tool"], row.get("file"), row.get("line")) for row in rows
                        if language.get(row["tool"]) in LANGUAGES and row["tool"] not in MARKDOWN_FROM_TYPESCRIPT},
                       key=lambda t: (t[0], str(t[1]), t[2] or 0))
        why += ["%s is a tool for code (%s:%s)" % tool for tool in tools]
        fact = {"files": len(files), "code_lines": lines, "profile": not why, "why_not": why[:WHY_NOT_CAP]}
        linked = sorted(rel for rel in repo.files if posixpath.splitext(rel)[1].lower() in LINKED_EXTENSIONS)
        return fact, linked

    def link_exists(self, source, path, route=True):
        """A link path written in the file `source` names a file or a folder of the repository.

        A path that leaves the repository is not looked up, and nothing outside the repository
        is listed or followed. The module docstring ("doc_links") has the rule.
        """
        repo = self.repo
        if any(ord(ch) < 32 for ch in path):
            return False
        if path.startswith("/"):
            top = posixpath.normpath(path.lstrip("/") or ".")
        else:
            top = posixpath.normpath(posixpath.join(repo.subpath, dir_of(source), path))
        if top == ".." or top.startswith("../"):
            return False
        if top in (".", repo.subpath):
            return True
        if repo.subpath == ".":
            rel = top
        elif top.startswith(repo.subpath + "/"):
            rel = top[len(repo.subpath) + 1:]
        else:
            rel = repo._relative_above(top)
        key = (rel, path.endswith("/"))
        if key not in self._link_exists:
            self._link_exists[key] = self.target_exists(rel, key[1])
        if self._link_exists[key]:
            return True
        bare = path.rstrip("/")
        if route and bare and "." not in posixpath.basename(bare):
            return any(self.link_exists(source, bare + ext, False) for ext in ROUTE_EXTENSIONS)
        return False

    def target_exists(self, rel, folder_only):
        """rel (normalised, relative to the scanned folder) is a folder, or a file unless folder_only."""
        repo = self.repo
        if rel in repo.dirs or (rel in repo.file_set and not folder_only):
            return True
        real = self.on_disk(rel)
        if real is None:
            return False
        if os.path.isdir(real):                 # git lists no empty or ignored folder; a symlinked folder
            return True
        if folder_only:
            return False
        # A file that is not listed under this name: one in a folder the scan skips, one above the
        # scanned folder, or a listed file reached through a symlinked folder. An ignored file is
        # no file of the repository.
        if rel.startswith("../") or self.skipped_target(rel):
            return True
        return inside(real, self.real_root) and \
            os.path.relpath(real, self.real_root).replace(os.sep, "/") in repo.file_set

    def fenced_listing(self, folder):
        """The names in a real folder inside the repository (nothing for a file). One listing is
        kept per real folder, so a symlink loop adds none."""
        if folder not in self._fenced_listings:
            names = frozenset()
            try:
                names = frozenset(os.listdir(folder))
            except OSError:
                pass
            self._fenced_listings[folder] = names
        return self._fenced_listings[folder]

    def on_disk(self, rel):
        """The real path of rel when it is on disk inside the repository with exactly this spelling, else None.

        The walk goes from real folder to real folder and ends at the first part that is not
        there, so a long path that does not exist costs one lookup. Every step stays inside the
        repository; a step through a symlink is resolved once and remembered. A path of more than
        DOC_LINK_PARTS parts is not walked.
        """
        parts = rel.split("/")
        if len(parts) > DOC_LINK_PARTS:
            return None
        fence = self.repo.fence
        here = self.real_root
        for part in parts:
            if part == "..":
                here = os.path.dirname(here)
                if not inside(here, fence):
                    return None
                continue
            if part not in self.fenced_listing(here):
                return None
            key = (here, part)
            if key not in self._link_steps:
                real = os.path.realpath(os.path.join(here, part))
                self._link_steps[key] = real if inside(real, fence) and os.path.exists(real) else None
            here = self._link_steps[key]
            if here is None:
                return None
        return here

    def doc_links(self, documents):
        """doc_links: the references between the files of a documents repository; the module
        docstring has the shape and the rules. Linear in what is read; the caps bound that."""
        repo = self.repo
        out = {"files_scanned": 0, "files_skipped": 0, "links_checked": 0, "lines_skipped": 0, "broken_count": 0,
               "broken": [], "truncated": False}
        budget = DOC_LINK_BYTES
        for rel in documents:
            if posixpath.splitext(rel)[1].lower() not in LINKED_EXTENSIONS:
                continue
            if out["files_scanned"] >= DOC_LINK_FILES or budget <= 0 or out["links_checked"] >= DOC_LINK_MAX:
                out["truncated"] = True
                break
            limit = min(DOC_LINK_FILE_BYTES, budget)
            try:
                with open(os.path.join(repo.root, rel), "rb") as handle:
                    data = handle.read(limit + 1)
            except OSError:
                continue
            budget -= min(len(data), limit)
            if len(data) > limit:
                data = data[:limit]
                data = data[:data.rfind(b"\n") + 1]             # a cut line could hold half a link
                out["truncated"] = True
            if data.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in data[:4096]:
                out["files_skipped"] += 1               # UTF-16 or binary: not Markdown text that can be read
                out["truncated"] = True
                continue
            out["files_scanned"] += 1
            text = data.decode("utf-8", "replace")
            long_lines = []
            lines = markdown_prose(text, long_lines)
            for raw in long_lines:
                if "](" in raw or (raw.lstrip(" ").startswith("[") and "]:" in raw):
                    out["lines_skipped"] += 1
                    out["truncated"] = True
            code = indented_code_lines(text[1:].splitlines() if text.startswith("\ufeff") else text.splitlines()) \
                if "\n    " in text or "\n\t" in text or text.startswith(("    ", "\t")) else ()
            for number, _raw, prose, _code in lines:
                if ("](" not in prose and "]:" not in prose) or number in code:
                    continue
                for target in markdown_link_targets(prose):
                    path = link_path(target)
                    if path is None:
                        continue
                    if out["links_checked"] >= DOC_LINK_MAX:
                        out["truncated"] = True
                        break
                    out["links_checked"] += 1
                    if self.link_exists(rel, path):
                        continue
                    out["broken_count"] += 1
                    if len(out["broken"]) < DOC_LINK_BROKEN_CAP:
                        out["broken"].append({"path": rel, "line": number, "target": target[:DOC_LINK_TARGET_CHARS]})
                    else:
                        out["truncated"] = True
        return out

    # ---- dependency facts: test techniques, LLM SDKs, evals, assurance ----------

    def read_source(self, rel):
        """The first READ_LIMIT bytes of a file, as text; nothing when it cannot be read."""
        try:
            with open(os.path.join(self.repo.root, rel), "rb") as handle:
                return handle.read(READ_LIMIT).decode("utf-8", "replace")
        except OSError:
            return ""

    def scan_dependency_facts(self, subproject_dirs):
        """Facts read from manifests (dependency names), test files, folders and config files.

        Sets self.fact_hits: [{group, kind, tool, file, line, how, owner}] where group is technique, llm,
        eval, formal or runtime, and owner is the subproject folder that holds the file (None above all).
        """
        repo = self.repo
        hits = []
        seen = set()
        owners = {}

        def owner_of(rel):
            folder = dir_of(rel)
            if posixpath.basename(rel) == "Cargo.toml" and posixpath.basename(folder) == "fuzz":
                folder = dir_of(folder)                      # cargo-fuzz keeps its crate in fuzz/
            return self.owner(folder, subproject_dirs, owners)

        def add(group, kind, tool, rel, line, how, once=None):
            key = (group, kind, tool, owner_of(rel), None) if once else (group, kind, tool, rel, how)
            if key in seen:
                return
            seen.add(key)
            hits.append({"group": group, "kind": kind, "tool": tool, "file": rel, "line": line, "how": how,
                         "owner": owner_of(rel)})

        for rel in repo.files:
            base = posixpath.basename(rel)
            ecosystem = dependency_ecosystem(rel)
            if ecosystem:
                text = repo.text(rel)
                if ecosystem == "jvm":
                    for group, kind, tool, line in jvm_dependency_hits(text):
                        add(group, kind, tool, rel, line, "dependency")
                    continue
                if ecosystem == "py":
                    names = python_dependency_names(text, base)
                elif ecosystem == "cargo":
                    names = cargo_dependency_names(text)
                elif ecosystem == "go":
                    names = go_dependency_names(text)
                else:
                    obj, error = repo.json_file(rel)
                    names = npm_dependency_names(obj if error is None else None, text)
                for name, line in names:
                    for group, kind, tool in match_dependency(ecosystem, name):
                        add(group, kind, tool, rel, line, "dependency")
                continue
            language = language_of(rel)
            if "__snapshots__" in rel.split("/")[:-1]:
                add("technique", "snapshot", "snapshot-files", rel, 1, "folder", once=True)
            if language == "go" and rel.endswith("_test.go"):
                m = GO_FUZZ_RE.search(self.read_source(rel))
                if m:
                    add("technique", "fuzz", "go-fuzz", rel, 1, "test", once=True)
            elif rel.endswith(".golden") and "testdata" in rel.split("/")[:-1]:
                add("technique", "snapshot", "golden-files", rel, 1, "folder", once=True)
            elif language == "typescript" and is_test_path(language, rel):
                text = self.read_source(rel)
                m = SNAPSHOT_CALL_RE.search(text)
                if m:
                    add("technique", "snapshot", "jest-snapshot", rel, text.count("\n", 0, m.start()) + 1, "test",
                        once=True)
            elif language == "rust":
                text = self.read_source(rel)
                m = KANI_RE.search(text)
                if m:
                    add("formal", "rust-verifier", "kani", rel, text.count("\n", 0, m.start()) + 1, "source",
                        once=True)
        self.fact_hits = hits
        self.fact_owners = owners

    def sub_hits(self, group, paths):
        return [h for h in self.fact_hits if h["group"] == group and h["owner"] in paths]

    def test_techniques(self, categories, paths):
        """test_techniques of one subproject: hits of its folder (and members), plus mutation tool configs."""
        out = {}
        for hit in self.sub_hits("technique", paths):
            out.setdefault((hit["kind"], hit["tool"], hit["file"]), {
                "technique": hit["kind"], "tool": hit["tool"], "file": hit["file"], "line": hit["line"],
                "how": hit["how"]})
        for row in categories.get("mutation") or []:
            out.setdefault(("mutation", row["tool"], row["file"]), {
                "technique": "mutation", "tool": row["tool"], "file": row["file"], "line": row["line"],
                "how": row["how"]})
        ordered = sorted(out.values(), key=lambda t: (t["technique"], t["tool"], t["file"], t["line"]))
        return ordered[:TEST_TECHNIQUE_CAP]

    def llm_sdks(self, paths):
        out = {}
        for hit in self.sub_hits("llm", paths):
            out.setdefault((hit["tool"], hit["file"]), {"sdk": hit["tool"], "file": hit["file"], "line": hit["line"]})
        return sorted(out.values(), key=lambda s: (s["sdk"], s["file"], s["line"]))

    def detect_evals(self, subproject_dirs):
        """evals[]: {tool, file, line, how: dependency|config|folder, subproject, folder?} of the eval
        tools and eval folders of the repository."""
        repo = self.repo
        cache = {}
        found = {}

        def add(item):
            found.setdefault((item["tool"], item["file"]), item)

        for hit in self.fact_hits:
            if hit["group"] == "eval":
                add({"tool": hit["tool"], "file": hit["file"], "line": hit["line"], "how": "dependency",
                     "subproject": hit["owner"]})
        for name, rels in repo.by_name.items():
            if re.match(r"^promptfooconfig\.(?:ya?ml|json|js|ts|mjs|cjs)$", name):
                for rel in rels:
                    if not rel.startswith("../"):
                        add({"tool": "promptfoo", "file": rel, "line": 1, "how": "config",
                             "subproject": self.owner(dir_of(rel), subproject_dirs, cache)})
        folders = {}
        for rel in repo.files:
            parts = rel.split("/")
            for index, part in enumerate(parts[:-1]):
                parent = "/".join(parts[:index]) or "."
                if part in EVAL_DIR_NAMES and (parent == "." or parent in subproject_dirs):
                    folder = "/".join(parts[:index + 1])
                    if folder not in folders or rel < folders[folder]:
                        folders[folder] = rel
        for folder, rel in folders.items():
            add({"tool": "evals-folder", "file": rel, "line": 1, "how": "folder", "folder": folder,
                 "subproject": self.owner(dir_of(folder), subproject_dirs, cache)})
        return sorted(found.values(), key=lambda e: (e["tool"], e["file"], e["line"]))

    FORMAL_FILES = {".tla": ("tla", "tla+"), ".als": ("alloy", "alloy"), ".dfy": ("dafny", "dafny")}
    FORMAL_NAMES = {"lakefile.lean": ("lean", "lean"), "lakefile.toml": ("lean", "lean"),
                    "lean-toolchain": ("lean", "lean"), "_CoqProject": ("coq", "coq"),
                    "_RocqProject": ("coq", "coq")}
    HERMETIC_NAMES = {"flake.nix": ("nix", "nix"), "shell.nix": ("nix", "nix"), "default.nix": ("nix", "nix"),
                      "MODULE.bazel": ("bazel", "bazel"), "WORKSPACE": ("bazel", "bazel"),
                      "WORKSPACE.bazel": ("bazel", "bazel"), "devbox.json": ("devbox", "devbox")}

    def detect_assurance(self, ci):
        """assurance: {formal[], runtime[], hermetic[]}, items {kind, tool, file, line}; a TLA+ item has `ci`:
        true when a CI file runs the TLC model checker."""
        repo = self.repo
        tlc = any(TLC_RE.search(repo.text(f["file"])) for f in ci["files"])
        formal, per_kind = [], defaultdict(int)

        def add_formal(kind, tool, rel, line=1, **extra):
            if per_kind[kind] < ASSURANCE_ITEMS:
                per_kind[kind] += 1
                formal.append(dict({"kind": kind, "tool": tool, "file": rel, "line": line}, **extra))

        for rel in sorted(repo.files):
            base = posixpath.basename(rel)
            ext = posixpath.splitext(rel)[1]
            if ext in self.FORMAL_FILES:
                kind, tool = self.FORMAL_FILES[ext]
                add_formal(kind, tool, rel, **({"ci": tlc} if kind == "tla" else {}))
            elif base in self.FORMAL_NAMES:
                add_formal(*self.FORMAL_NAMES[base], rel)
            elif base == "dune-project" and re.search(r"\((?:using\s+)?(?:coq|rocq)\b", repo.text(rel)):
                add_formal("coq", "coq", rel)
        seen = {(i["kind"], i["tool"], i["file"]) for i in formal}
        runtime = []
        for hit in self.fact_hits:
            item = {"kind": hit["kind"], "tool": hit["tool"], "file": hit["file"], "line": hit["line"]}
            if hit["group"] == "formal" and (item["kind"], item["tool"], item["file"]) not in seen:
                seen.add((item["kind"], item["tool"], item["file"]))
                formal.append(item)
            elif hit["group"] == "runtime":
                runtime.append(item)
        hermetic = []
        for name, (kind, tool) in sorted(self.HERMETIC_NAMES.items()):
            if name in repo.by_dir.get(".", ()):
                hermetic.append({"kind": kind, "tool": tool, "file": name, "line": 1})
        if ".devcontainer" in repo.dirs or ".devcontainer.json" in repo.by_dir.get(".", ()):
            first = sorted(f for f in repo.files if f.startswith(".devcontainer/") or f == ".devcontainer.json")
            if first:
                hermetic.append({"kind": "devcontainer", "tool": "devcontainer", "file": first[0], "line": 1})
        key = lambda i: (i["kind"], i["tool"], i["file"], i["line"])
        return {"formal": sorted(formal, key=key), "runtime": sorted(runtime, key=key)[:ASSURANCE_ITEMS * 4],
                "hermetic": sorted(hermetic, key=key)}

    def run(self):
        repo = self.repo
        subs, workspaces = find_subprojects(repo)
        member_dirs = {m for w in workspaces.values() for m in w["members"]}
        for rel in repo.files:
            if posixpath.basename(rel) in ("pyproject.toml", "Cargo.toml"):
                repo.check_toml(rel)
        # Source files outside every manifest directory belong to an implicit root project.
        cache = {}
        orphans = any(language_of(rel) and self.owner(dir_of(rel), set(subs) | member_dirs, cache) is None
                      for rel in repo.files)
        if "." not in subs and (orphans or not subs):
            subs["."] = {"manifests": [], "languages": set()}
        subproject_dirs = set(subs) | member_dirs
        languages, other, suppressions, per_sub, excluded, suites = self.scan_sources(subproject_dirs)
        self.scan_dependency_facts(subproject_dirs)
        self.suites = suites
        self.collect_scripts()
        self.npm_workspaces = npm_workspaces(repo)
        owner_cache = {}
        self.script_hits = []
        self.script_facts = []
        for rel, line, command in self.script_commands:
            outcome = self.reader.read(command, follow=False)
            self.script_hits.append((rel, line, self.owner(dir_of(rel), subproject_dirs, owner_cache),
                                     {hit.tool.name for hit in outcome.hits}))
            self.script_facts.extend(dict(fact, how="script", file=rel, line=line) for fact in outcome.facts
                                     if not fact["kind"].startswith("poetry-"))
        precommit = self.detect_precommit()
        ci = self.detect_ci()

        # shared tools, relative to the repo root
        shared = []
        for tool in ALL_TOOLS:
            if tool.language != "shared":
                continue
            found = None
            for spec in tool.specs:
                for candidate in repo.ancestor_dirs("."):
                    hit = repo.match_spec(spec, candidate)
                    if hit:
                        extra = {"inherited_from": candidate} if candidate != "." else {}
                        found = self.row(tool, hit, "config", **extra)
                        break
                if found:
                    break
            if found:
                shared.append(found)

        records = []
        for d, entry in subs.items():
            stats = per_sub.get(d, {lang: new_stats() for lang in LANGUAGES})
            members = workspaces.get(d, {}).get("members", [])
            if members:
                stats = {lang: dict(stat) for lang, stat in stats.items()}
                for member in members:
                    for lang, stat in per_sub.get(member, {}).items():
                        for key, value in stat.items():
                            stats[lang][key] = stats[lang].get(key, 0) + value
            langs = set(entry["languages"])
            for member in members:
                langs |= workspaces[d]["entries"][member]["languages"]
            for lang, s in stats.items():
                if s["files"] or s["test_files"]:
                    langs.add(lang)
            ordered = [lang for lang in LANGUAGES if lang in langs]
            loc = sum(s["loc"] for s in stats.values())
            records.append((d, entry, ordered, stats, loc))
        records.sort(key=lambda r: (-r[4], r[0]))
        kept, more = records[:self.max_subprojects], records[self.max_subprojects:]
        kept.sort(key=lambda r: r[0])

        subprojects = []
        for d, entry, langs, stats, loc in kept:
            subprojects.append(self.subproject_record(d, entry, langs, stats, shared,
                                                      self.member_records(workspaces.get(d), per_sub),
                                                      workspaces.get(d)))
        more_subprojects = [{"path": d, "manifest": (entry["manifests"] or [None])[0],
                             "languages": langs, "loc": loc} for d, entry, langs, stats, loc in more]

        has_git = repo.is_git
        commit = None
        branch = None
        if has_git:
            out = run_git(repo.git_root, ["rev-parse", "HEAD"])
            commit = out.decode().strip() if out else None
            out = run_git(repo.root, ["symbolic-ref", "--short", "refs/remotes/origin/HEAD"])
            if out:
                branch = out.decode().strip().split("/", 1)[-1]
            else:
                for name in ("main", "master"):
                    if run_git(repo.root, ["rev-parse", "--verify", "--quiet", "refs/heads/" + name]):
                        branch = name
                        break
        strictness, thresholds = self.detect_facts(subproject_dirs)
        docs = self.detect_docs()
        documents, linked = self.documents(languages, records, subprojects, ci, precommit)
        evals = self.detect_evals(subproject_dirs)
        assurance = self.detect_assurance(ci)
        return {
            "repo": repo.root,
            "git": has_git,
            "git_root": repo.git_root,
            "subpath": repo.subpath if has_git else None,
            "commit": commit,
            "default_branch": branch,
            "languages": languages,
            "other_languages": other,
            "subprojects": subprojects,
            "more_subprojects": more_subprojects,
            "shared": shared,
            "ci": ci,
            "precommit": precommit,
            "setup": self.detect_setup(subproject_dirs),
            "docs": docs,
            "architecture_docs": self.architecture_docs(docs),
            "agent_docs": self.agent_docs(languages),
            "documents": documents,
            "evals": evals,
            "assurance": assurance,
            "doc_links": self.doc_links(linked) if documents["profile"] else None,
            "suppressions": suppressions,
            "strictness": strictness,
            "coverage_thresholds": thresholds,
            "excluded": self.excluded_summary(excluded),
            "parse_errors": [{"file": f, "parse_error": e} for f, e in sorted(repo.parse_errors.items())],
        }

    def excluded_summary(self, excluded):
        repo = self.repo
        skipped = sorted(({"path": path, "files": files} for path, files in repo.skipped.items()),
                         key=lambda r: (-r["files"], r["path"]))[:30]
        summary = {"skipped_dirs": skipped}
        for kind in ("generated", "vendored", "migrations"):
            files = sorted(excluded.get(kind, []))
            summary[kind] = {"count": len(files), "examples": files[:5]}
        summary["symlinks_outside"] = sorted(repo.symlinks_outside)
        return summary

    @staticmethod
    def row(tool, hit, how, **extra):
        row = {"tool": tool.name, "category": tool.category, "file": hit[0], "line": hit[1], "how": how}
        if tool.name in RIDES_ON:
            row["rides_on"] = RIDES_ON[tool.name]
        row.update(extra)
        return row

    def member_records(self, workspace, per_sub):
        """Records of the members of a workspace: their own languages, tool rows and dependencies."""
        if not workspace:
            return []
        records = []
        for member in workspace["members"]:
            entry = workspace["entries"][member]
            stats = per_sub.get(member, {lang: new_stats() for lang in LANGUAGES})
            langs = set(entry["languages"])
            for lang, stat in stats.items():
                if stat["files"] or stat["test_files"]:
                    langs.add(lang)
            ordered = [lang for lang in LANGUAGES if lang in langs]
            records.append(self.subproject_record(member, entry, ordered, stats, []))
        return records

    def subproject_record(self, d, entry, langs, stats, shared, members=(), workspace=None):
        repo = self.repo
        categories = {c: [] for c in CATEGORIES if c != "hooks"}
        tool_rows = []
        seen = set()
        for lang in list(langs) + [DOCUMENT_LANGUAGE]:
            for tool in tools_for_language(lang):
                if tool.name in seen:
                    continue
                seen.add(tool.name)
                tool_rows.append(tool)
        for tool in tool_rows:
            found = None
            for spec in tool.specs:
                for candidate in repo.ancestor_dirs(d):
                    hit = repo.match_spec(spec, candidate)
                    if hit:
                        extra = {}
                        if candidate != d:
                            extra["inherited_from"] = candidate
                        if tool.name == "tsc" and hit[0].endswith("tsconfig.json"):
                            extra.update(tsconfig_info(repo, hit[0]))
                        found = self.row(tool, hit, "config", **extra)
                        break
                if found:
                    break
            if found:
                categories[tool.category].append(found)
        # package.json scripts and Makefile or justfile recipes that belong to this subproject
        owned = {}
        for rel, line, owner, names in self.script_hits:
            if owner != d:
                continue
            for tool in tool_rows:
                if tool.name in names and (tool.name, rel) not in owned:
                    owned[(tool.name, rel)] = self.row(tool, (rel, line), "script")
        for row in owned.values():
            categories[row["category"]].append(row)
        for row in shared:
            if row["category"] in categories:
                categories[row["category"]].append(row)
        dependencies = count_dependencies(repo, d, entry["manifests"])
        for member in members:
            for category, rows in member["categories"].items():
                have = {(r["tool"], r["file"], r["line"], r["how"]) for r in categories[category]}
                for row in rows:
                    if (row["tool"], row["file"], row["line"], row["how"]) not in have:
                        categories[category].append(dict(row, member=member["path"]))
            for key in ("direct", "dev"):
                dependencies[key] += member["dependencies"][key]
            dependencies["files"].extend(member["dependencies"]["files"])
        owners = {d} | {m["path"] for m in members}
        suites = {}
        for owner in [d] + [m["path"] for m in members]:
            for (path, lang), counts in self.suites.get(owner, {}).items():
                found = suites.setdefault((path, lang), {"files": 0, "loc": 0})
                found["files"] += counts["files"]
                found["loc"] += counts["loc"]
        record = {
            "path": d,
            "manifest": (entry["manifests"] or [None])[0],
            "manifests": [{"file": m, "parse_error": repo.parse_errors.get(m)} for m in entry["manifests"]],
            "languages": langs,
            "stats": {lang: stats[lang] for lang in langs},
            "categories": categories,
            "dependencies": dependencies,
            "workspace": {"kind": workspace["kind"], "manifest": workspace["manifest"]} if workspace else None,
            "members": list(members),
            "test_suites": [{"path": path, "language": lang, "files": c["files"], "loc": c["loc"]}
                            for (path, lang), c in sorted(suites.items())],
            "publishable": self.publishable(entry["manifests"]),
            "test_techniques": self.test_techniques(categories, owners),
            "llm_sdks": self.llm_sdks(owners),
        }
        return record

    def publishable(self, manifests):
        """The first manifest that makes this project a published package, else None.

        package.json with a name and no "private": true; pyproject.toml with a
        [project] table and a [build-system] table; Cargo.toml with a [package]
        table and no `publish = false`; a pom.xml or Gradle file that names
        maven-publish, distributionManagement or a publishing block.
        """
        repo = self.repo
        for rel in manifests:
            base = posixpath.basename(rel)
            text = repo.text(rel)
            if base == "package.json":
                obj, error = repo.json_file(rel)
                if error is None and isinstance(obj, dict) and obj.get("name") and obj.get("private") is not True:
                    return {"kind": "npm", "file": rel}
            elif base == "pyproject.toml":
                if re.search(r"^\[project\]", text, re.M) and re.search(r"^\[build-system\]", text, re.M):
                    return {"kind": "pypi", "file": rel}
            elif base == "Cargo.toml":
                if re.search(r"^\[package\]", text, re.M) and not re.search(r"^\s*publish\s*=\s*false", text, re.M):
                    return {"kind": "crate", "file": rel}
            elif base in ("pom.xml", "build.gradle", "build.gradle.kts"):
                if re.search(r"maven-publish|distributionManagement|\bpublishing\s*\{", text):
                    return {"kind": "maven", "file": rel}
        return None


def main(argv=None):
    parser = argparse.ArgumentParser(description="Detect languages, tools, CI and setup of a repository.")
    parser.add_argument("repo", nargs="?", default=".")
    parser.add_argument("--max-subprojects", type=int, default=DEFAULT_MAX_SUBPROJECTS)
    parser.add_argument("--pretty", action="store_true", help="indent the JSON")
    args = parser.parse_args(argv)
    if not os.path.isdir(args.repo):
        sys.stderr.write("detect.py: not a directory: %s\n" % args.repo)
        return 2
    result = Detector(args.repo, args.max_subprojects).run()
    if args.pretty:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(json.dumps(result, separators=(",", ":"), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
