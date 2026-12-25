# Case E: a pull request that adds a feature with commands

Rewrites of the description of [pull request #235](https://github.com/ronicayu/ronica-skills/pull/235). The operator read three versions, found none good enough, and then accepted E3. None of them is in the pull request. The case is not part of the test runs in [results.md](../results.md).

**Core meaning.** All C4 views of a long-lived design come from one model and are exported to SVG without a browser. The export is a step that somebody has to run, and a check finds diagrams that are out of date.

```text E-reader
An engineer who works on this project, or uses its plugins, and opens the pull request to use the change or to review it. They know C4 diagrams, Mermaid, SVG and CI. They have not read the code.
```

## Source

Excerpts from the description of the pull request, then the lines of the new skill that the commands come from.

```text E-source
Adds a third skill, `c4-diagrams`, to the `architecture-design` plugin. It keeps the C4 views of a long-lived design as one Structurizr DSL model and exports each view to an SVG. `architecture-design` points to it for a document that is kept current and has two or more C4 views. Mermaid stays the default for everything else.

Export: `structurizr-cli export -f dot`, then `dot -Tsvg` per view. One SVG per view, named after the view key. The SVG of a view that no longer exists is removed; files the script did not write are left alone.
`--check`: needs neither tool. Exit 1 and the file names when an SVG is missing or older than the model. Fit for CI.
A missing tool gives exit 2 with how to install it. A parse error fails although `structurizr-cli` exits 0 for it.

Why DOT and Graphviz. Mermaid: unusable, one view about 3,500 px tall, labels drawn on the lines. C4-PlantUML: tidy, but the model's own colours are lost. PlantUML with Structurizr styles: colours kept, one view about 3,800 px wide. Static site: best to explore, but needs a browser to get an image. DOT, then Graphviz: no browser, colours and shapes kept, readable.

Known limits. A person is drawn as a box. There is no key. A two-way exchange is one arrow. Layout is automatic. The export needs Java (`structurizr-cli`) and Graphviz on the author's machine. The check needs nothing.

Tests. 131 pass. The 16 new ones run the script through `main()` with stand-in tools on PATH; one runs the real tools on the template and is skipped where they are not installed (it ran here). `scripts/validate.sh`: all checks passed. An invalid model gives exit 2 with the parser's message.

From the files of the skill:
Start from `references/workspace-template.dsl`. It exports as it stands.
install it with `brew install structurizr-cli`; install Graphviz with `brew install graphviz`
scripts/c4_export.py docs/architecture/workspace.dsl --out docs/architecture/diagrams
scripts/c4_export.py docs/architecture/workspace.dsl --out docs/architecture/diagrams --check
Commit the model and the SVG files together.
```

## Versions

**E1.** One version had this in its first paragraph. Operator: superfluous. The fault is that each detail is explained, and the reader needs none of them at that point.

```text E1
The export needs Java, structurizr-cli and Graphviz on your machine. If the model changes and nobody exports again, the export script run with --check fails and names the outdated images. The check needs none of those tools, so it can run in CI.
```

**E2.** The best of the three. Operator: a good first paragraph, but the rest does not read as written for technical people. The operator accepted this reading of the fault together with E3: the headings are full sentences, the text walks through the files that the diff already shows, and every item has the same weight, so that the behaviour to watch in review is buried. Two of its headings show the first point.

```text E2
The plugin gains a skill, a script, and a template
All 131 tests and scripts/validate.sh pass
```

A shorter rewrite with topic headings came next. Operator: much better, but commands should be written step by step, the way ordinary help docs do.

**E3.** Accepted, a model text. `references/technical-docs.md` shows it as the model for a PR description.

````text E3
Adds `c4-diagrams`, which keeps all C4 views of a design in one Structurizr DSL model and exports each view to SVG without a browser. `architecture-design` uses it for documents that are kept current and have two or more C4 views. Everything else stays on Mermaid.

**Export the diagrams**

1. Install the tools:
   ```
   brew install structurizr-cli graphviz
   ```
2. Copy `references/workspace-template.dsl` to `docs/architecture/workspace.dsl` and describe your system in it.
3. Export the views. You get one SVG per view:
   ```
   scripts/c4_export.py docs/architecture/workspace.dsl --out docs/architecture/diagrams
   ```
4. Commit the model and the SVGs together.

**Catch stale diagrams in CI**

Run the same command with `--check`. It fails and names the file if an SVG is missing or older than the model:
```
scripts/c4_export.py docs/architecture/workspace.dsl --out docs/architecture/diagrams --check
```

**Worth checking in review**

- Export deletes the SVG of a view that no longer exists. It leaves files it didn't write alone.
- `structurizr-cli` exits 0 on a parse error. The script exits 2 and prints the parser's message.

**Why DOT**

It was the only format we tried that kept the model's colours, stayed readable and needed no browser. Mermaid drew labels over the lines, C4-PlantUML dropped the colours, and styled PlantUML made one view 3,800 px wide. The static site needs a browser to produce an image.

**Limits**

Layout is automatic and there is no key. People are drawn as boxes, and a two-way exchange is a single arrow.

**Tests**

131 pass, 16 of them new. The new tests use stand-in tools, except one that runs the real ones and is skipped where they aren't installed (it ran here).
````
