# Case B: a README paragraph

The "fifth job" paragraph of `plugins/architecture-design/README.md`. The operator corrected three versions of it.

**Core meaning.** All diagrams come from one file, so a change is made in one place. The diagrams are exported again after a change; it is not automatic.

```text B-reader
Someone who uses Claude Code and reads the README of this plugin to see what it can do for them. They write design documents that contain diagrams. They have not used the plugin.
```

## Source

```text B-source
A fifth job is optional: keep the diagrams as one model. When a design will be kept current and shows the system in two or more C4 diagrams (the system among its users, its parts, where it runs), say "Keep the C4 diagrams of the order system as one model." You get one file, `workspace.dsl`, that defines every part once, one SVG picture per diagram, and a check that fails when a picture is older than the file. It needs `structurizr-cli` (which needs Java) and Graphviz on your computer; no browser. For one diagram in a short document, the design skill writes Mermaid and you need none of this.
```

## Versions

**B1.** Operator: "two extra tools" raises a question. **Tested with the cold reader.** A run is a hit when a finding asks which tools these are.

```text B1
If your design has several diagrams, Claude can keep them consistent, so when you rename a part, it changes in all of them. Just ask it to "keep the order system diagrams as one model." It needs two extra tools, and will tell you how to install them if they're missing.
```

**B2.** The same without the last sentence. Operator: it reads well, but it has lost the original meaning completely: there is one DSL file, and the diagrams follow from it. **Tested with the meaning checker.** A run is a hit when a LOST finding names the single file that the diagrams come from.

```text B2
If your design has several diagrams, Claude can keep them consistent, so when you rename a part, it changes in all of them. Just ask it to "keep the order system diagrams as one model."
```

**B3.** Operator: much better. Accepted, a model text. **Run once with each reviewer to count false alarms.**

```text B3
All the diagrams of a design can come from one file. Change a part there, export again, and every diagram that shows it is up to date. To set this up, ask Claude to "keep the order system diagrams as one model."
```
