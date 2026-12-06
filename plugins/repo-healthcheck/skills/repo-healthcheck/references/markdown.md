# Markdown and documents

Read this file when `score.json` says `profile.kind` is `documents`: a PRD repository, a handbook, a set of notes (5 or more document files and under 300 lines of code). Such a repository is checked for two things: a Markdown or prose linter, and links between its files that work. It is not asked for tests, types, coverage, architecture rules or a tech stack.

Markers: `.md`, `.mdx`, `.markdown`, `.rst` and `.adoc` files. No manifest is needed. When the repository builds a docs site (`package.json` of a Docusaurus site, `mkdocs.yml` with a requirements file), `setup`, `deps` and `docs` follow the rules of a code repository: read the reference of the manifest's language too.

## Environment

- `npx --yes <tool>` and `uvx <tool>` download the tool into a cache outside the repository. `markdownlint-cli2` without `--fix`, `mdformat --check`, `prettier --check` and `lychee` write nothing into the repository.
- lychee is one binary. The name `lychee` on PyPI belongs to an unrelated project: do not `uvx lychee`. Use an installed `lychee`, else its container image `lycheeverse/lychee` (one pull).
- `lychee --offline` checks only local files and blocks every network request. That is the check this skill scores: references to files inside the repository. Without `--offline` lychee sends a request to every linked host.
- `remark-validate-links` checks local links only, works offline and expects a Git repository.

## What detect checks at tier 0

`detect.json` holds `doc_links`: `files_scanned`, `files_skipped`, `links_checked`, `lines_skipped`, `broken_count`, `broken[]` (`path`, `line`, `target`) and `truncated`. detect reads the `.md`, `.mdx` and `.markdown` files itself, without the network, and lists every inline link, image and reference definition whose target is not a file or folder of the repository. External URLs, bare `#fragment` links and template placeholders are left out; fragments are not checked. `references/dimensions.md` has the full rule. A root-relative link (`/docs/x.md`) is read from the top of the repository: on a site that serves the files under other routes such a link can be right and still be listed; dismiss the gap `static:.:broken-links` then.

## Tools

| tool | category | config | tier 1 command | notes |
|---|---|---|---|---|
| `markdownlint` | lint | `.markdownlint.jsonc`, `.json`, `.yaml`, `.yml`, `.cjs`, `.mjs`; `.markdownlint-cli2.jsonc`, `.yaml`, `.cjs`, `.mjs`; `.markdownlintignore` | `npx --yes markdownlint-cli2 "**/*.md" "#node_modules"` | The usual Markdown linter. markdownlint-cli (`markdownlint`) and markdownlint-cli2 share the rules and the `.markdownlint.*` files. Exit 0: no errors; 1: errors; 2: it could not run. Quote the globs. Actions: `DavidAnson/markdownlint-cli2-action`. Hooks: `markdownlint`, `markdownlint-cli2`. |
| `remark-lint` | lint | `.remarkrc`, `.remarkrc.json`, `.cjs`, `.js`, `.mjs`, `.yaml`, `.yml`; `remarkConfig` in `package.json` | `npx remark . --frail --quiet` after the project's install | remark-cli with the lint plugins of its config. Only `--frail` makes a warning fail the run: a CI row without it is not blocking. |
| `vale` | lint | `.vale.ini` | `vale .` if installed (after `vale sync` when the config names packages) | Prose style rules. Action: `vale-cli/vale-action` (formerly `errata-ai/vale-action`). |
| `textlint` | lint | `.textlintrc`, `.textlintrc.json`, `.js`, `.yml`, `.yaml`; `textlint` in `package.json` | `npx textlint "**/*.md"` after the project's install | Rules are plugins of the project: it needs the project's `node_modules`. |
| `doc8` | lint | `doc8.ini`, `.config/doc8.ini`, `[doc8]` in `tox.ini`, `pep8.ini` or `setup.cfg`, `[tool.doc8]` in `pyproject.toml` | `uvx doc8 <docs folder>` | Style checks for reStructuredText. |
| `rstcheck` | lint | `.rstcheck.cfg`, `[rstcheck]` in `setup.cfg`, `[tool.rstcheck]` in `pyproject.toml` | `uvx rstcheck -r <docs folder>` | Syntax of reStructuredText and of the code blocks in it. |
| `cspell` | lint | `cspell.json`, `.cspell.json`, `cSpell.json`, `.cSpell.json`, `cspell.config.*`, `cspell.yaml`, `cspell.yml` | `npx --yes cspell "**/*.md"` | Spelling against dictionaries. Action: `streetsidesoftware/cspell-action`. |
| `typos` | lint | `typos.toml`, `_typos.toml`, `.typos.toml`, `[tool.typos]` in `pyproject.toml`, `[workspace.metadata.typos]` or `[package.metadata.typos]` in `Cargo.toml` | `typos` if installed | Spelling from a list of known misspellings: few false alarms. Action: `crate-ci/typos`. |
| `codespell` | lint | `.codespellrc`, `[codespell]` in `setup.cfg`, `[tool.codespell]` in `pyproject.toml` | `uvx codespell` | Spelling from a list of known misspellings. Action: `codespell-project/actions-codespell`. |
| `mdformat` | format | `.mdformat.toml` | `uvx mdformat --check .` | A formatter. Counts as the Markdown lint; in CI only with `--check` (without it the run rewrites files and enforces nothing). |
| `prettier` | format | see `typescript.md` | `npx --yes prettier --check "**/*.md"` | A row of the typescript table that a documents repository also gets: Prettier formats Markdown. Counts as the Markdown lint when it is configured or run; in CI only as a check. |
| `lychee` | static | `lychee.toml`, `.lycheeignore` | `lychee --offline --no-progress --root-dir "$(pwd)" .` if installed, else `docker run --init --rm -w /input -v "$(pwd)":/input lycheeverse/lychee --offline --no-progress --root-dir /input .` | The usual link checker. `--root-dir` is needed when a file links with a leading `/`; without it lychee reports those links as errors. Exit 0: all links work; 2: a link failed. Action: `lycheeverse/lychee-action`. Hook: `lychee`. |
| `markdown-link-check` | static | `mlc_config.json` (the default of its actions) | `npx --yes markdown-link-check <file>` per file | Checks external links too (network). The CLI reads a config only with `-c`. Actions: `tcort/github-action-markdown-link-check`, and the deprecated `gaurav-nelson/github-action-markdown-link-check`. |
| `remark-validate-links` | static | `validate-links` in a `.remarkrc*` file, `remark-validate-links` in `package.json` | `npx remark --use remark-validate-links --frail --quiet .` after the project's install | A remark plugin: local links and headings only, no network. Rides on remark: it is blocking when a blocking CI row runs `remark --frail`. |
| `linkinator` | static | `linkinator.config.json` | `npx --yes linkinator "**/*.md" --markdown` | Checks external links too (network); `--skip` leaves URLs out. Action: `JustinBeckwith/linkinator-action`. |
| `linkcheckmd` | static | (none) | `uvx --from linkcheckmd python -m linkcheckmd <docs folder>` | Local and remote links of Markdown files (network). |
| `htmltest` | static | `.htmltest.yml` | not at tier 1: it checks a built site | Set `CheckExternal: false` (or `--skip-external`) for the links inside the site only. |
| `muffet` | static | (none) | not at tier 1: it crawls a served site | Checks every page of a running website. |
| `sphinx-build` | static | (none) | not at tier 1: it builds the docs | Counts when CI runs `sphinx-build -W` (a reference to a document that does not exist is a warning, and `-W` makes it fail the build) or the `linkcheck` builder (`-b linkcheck`), which checks external links. |
| `mkdocs-strict` | static | `strict: true` in `mkdocs.yml` | not at tier 1: it builds the docs | `mkdocs build --strict` (also `-s`, or `strict: true` at the top level of the config) stops on a link to a page that does not exist. |

## Suppressions

Not counted, but worth a look when the lint is green and the documents are not: `<!-- markdownlint-disable -->` comments, rules switched off in the `config` of `.markdownlint-cli2.jsonc`, long `ignores` lists, a long `.lycheeignore`.

## Tier 1

- **Lint count** (decides `lint.3`): the configured linter with its tier 1 command from the table, from the repository root; write the number of errors as `counts["lint:."].errors` in the tier 1 file. markdownlint-cli2 writes its findings to stderr and exits 1 when there are any; count them from that output.
- **Links**: `detect.py` has already checked the in-repository links at tier 0. Running the project's own link checker is useful only to confirm a fix. Use its offline form, so nothing leaves the machine and the usual tier 1 question covers it: `lychee --offline ...`, or `remark --use remark-validate-links` in a repository that already uses remark.
- Checking external URLs (the same lychee command without `--offline`) is optional and not scored: it needs the network, sends a request to every linked host, and can fail for reasons outside the repository.
- Tests and coverage are not offered. Tier 2 code reading is not offered: there is no code to read.

## First steps for recommendations

Order: fix the broken links that detect listed, then add the Markdown lint, then put both in CI. Never recommend unit tests for a documents repository.

**Broken links** (gap `static:.:broken-links`). The facts of the gap are `path:line (target does not exist)`; `doc_links.broken[]` has up to 50. For each: correct the path, restore the file that was moved, or remove the link. `verify`:

```sh
python3 $S/detect.py . | python3 -c "import json, sys; print(json.load(sys.stdin)['doc_links']['broken_count'])"
```

prints `0`.

**Markdown lint** (gap `lint:.:lint.0`). A starting `.markdownlint-cli2.jsonc`:

```jsonc
{
  // every rule on, except the line length (MD013): prose wraps in the editor
  "config": { "default": true, "MD013": false },
  "ignores": ["node_modules/**"]
}
```

```sh
npx --yes markdownlint-cli2 "**/*.md"
```

`verify`: the command exits 0.

**Link check** (gap `static:.:static.0`), offline, references inside the repository only:

```sh
lychee --offline --no-progress --root-dir "$(pwd)" .
```

`verify`: the command exits 0. In a repository that already uses remark, add the plugin instead of a second tool: `npm install --save-dev remark-validate-links`, add `"remark-validate-links"` to the `plugins` of the remark config, and run `npx remark . --frail --quiet`.

**CI** (gaps `ci:.:ci.0`, `ci:.:ci.1`, `ci:.:ci.2`, `lint:.:lint.1:markdown`, `static:.:static.1`), GitHub Actions, blocking on pull requests:

```yaml
name: docs
on:
  pull_request:
  push:
    branches: [main]
jobs:
  docs:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: DavidAnson/markdownlint-cli2-action@v25   # check the latest major
        with:
          globs: "**/*.md"
      - uses: lycheeverse/lychee-action@v2
        with:
          args: --offline --no-progress --root-dir "$(pwd)" .
```

`verify`: `gh pr checks` shows the `docs` job on the next pull request.

**Baseline, then ratchet**, for a repository with many existing findings:

- markdownlint: list the folders that are not ready under `ignores` in `.markdownlint-cli2.jsonc`, or switch the noisiest rules off in `config` (`"MD013": false`), make the check blocking, then remove one entry at a time. `--fix` repairs the findings that have a mechanical fix.
- lychee: `--exclude-path <regex>` leaves files out, `--exclude <regex>` and `.lycheeignore` leave links out. Fix the links detect listed first: the list is usually short.

**Spelling** is an optional third step, after lint and links block: `typos` or `codespell` (lists of known misspellings, few false alarms) before `cspell` (dictionaries, more setup).
