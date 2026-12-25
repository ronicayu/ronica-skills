---
name: c4-diagrams
description: "Keep the C4 diagrams of a long-lived architecture document as one model in Structurizr DSL (workspace.dsl) and export each view to an SVG without a browser (structurizr-cli, then Graphviz), with a check that fails when a diagram is older than the model. Use when a design has two or more C4 views (system context, containers, components, deployment) that must agree and will change with the system, when diagrams of one system have drifted apart, or when asked for C4 as code or Structurizr. Triggers: C4 model, Structurizr DSL, workspace.dsl, architecture as code, C4 图, 架构图. Not for one diagram in a single ADR or a short design: write that in Mermaid."
---

# C4 diagrams from one model

This skill keeps the C4 diagrams of one system in one model. The model is a Structurizr DSL file, `workspace.dsl`. Each diagram is a view of it, exported to an SVG. Change the model once and every view follows, so two diagrams cannot name the same part differently.

It does not replace the Mermaid diagrams of a design document: sequence, state and data diagrams stay in Mermaid.

## Decide first

Use the model when both are true:

- The document shows the system at two or more C4 levels, or the same level in two variants (today and planned).
- The document will be kept current as the system changes.

Otherwise write the diagram in Mermaid in the document. One diagram in one ADR does not need a model: the model costs more lines than the diagram, and the reader gains nothing.

Say which you chose and why, in one line.

## Tools

`structurizr-cli` (needs Java) and Graphviz (`dot`). The export script names the missing one and how to install it. No browser is needed for the SVG files. When a tool cannot be installed, say so and write Mermaid: do not hand-write an SVG.

## Write the model

Start from `references/workspace-template.dsl`. It exports as it stands.

- **One element, one definition.** Every person, system and container is defined once under `model`. A view never defines an element.
- **Names are roles.** "Order store", not the product name, unless the technology is the decision. The technology goes in the technology field.
- **A relationship has a description and a protocol.** `web -> orders "Places an order" "HTTPS"`. The description says what is asked for or sent. The protocol is drawn in brackets under it. "Uses" and "calls" say nothing. A line inside one process says "in-process call" in place of a protocol.
- **An arrow has one direction.** It points from the part that opens the exchange to the part it reaches. A reply needs no arrow. Write a second relationship only when the other part also opens an exchange, such as a webhook. When a line means something else, such as data that flows against the call, say so in a line under the diagram.
- **A higher-level view shows one line per pair.** When a person uses two containers of one system, the context view draws only the first of the two relationships. When the context view must say more, write the relationship to the system itself (`customer -> shop "Orders and tracks goods" "HTTPS"`) before the relationships to its containers: written after them, it adds a second line.
- **Where it runs is a deployment view.** A frame such as "one server" or "one user account" is not a system boundary. Put it in a `deploymentEnvironment` and add a `deployment` view.
- **Meaning by tag.** Give elements a tag (`"Store"`, `"External"`) and style the tag under `styles`. When colour carries meaning, say what each colour means in a line under the diagram: the SVG has no key.
- **One screen per view.** A view with more than about ten elements is hard to read. Split it with a second view that includes fewer elements.

### Today and planned

Keep the planned system in a second file that extends the first:

```
workspace extends workspace.dsl {
    model {
        !element shop {
            queue = container "Order queue" "Holds orders until they are handled." "Message broker" "Store"
        }
        shop.web -> shop.queue "Publishes 'order placed'" "AMQP"
    }
    views {
        container shop "containers-planned" "Planned" {
            include *
            autoLayout tb
        }
    }
}
```

The second file needs its own views: a view of the first file does not show what the second file adds. Export the second file only, and run the check on that file only; it writes the views of both. Do not keep both variants in one model with tags on every relationship: each view then needs a list of what to leave out, and one forgotten tag puts a planned line on today's diagram.

## Export

```
scripts/c4_export.py docs/architecture/workspace.dsl --out docs/architecture/diagrams
```

It writes one SVG per view, named after the view key (`containers.svg` for the view `"containers"`), and removes the SVG of a view that the model no longer has. It does not replace an SVG that it did not write. Each SVG records the hash of the model it came from: the workspace file and the local files it extends, includes or takes a script or theme from. Commit the model and the SVG files together. Never edit an SVG.

Embed a view with alt text that says what it shows:

```
![The web layer takes orders over HTTPS and passes them to the order service, which owns the order store](diagrams/containers.svg)
```

For an interactive copy (zoom, double-click into a container, tooltips), add `--site <folder>`. That folder is a static website to host or open in a browser. Do not commit it unless the project asks.

## Check

```
scripts/c4_export.py docs/architecture/workspace.dsl --out docs/architecture/diagrams --check
```

It exits 1 when a diagram is missing or older than the model, and names the file. It needs neither tool, so it can run in CI as it is. Offer to add it to the project's checks; a project that already has a place for such checks decides where.

## Before you hand over

The tools prove that the model parses. They do not prove that it is complete. Read each exported view once against the document:

1. Every element in a view has a row in the document's responsibility table, and every row appears in some view.
2. Every relationship that the text describes is in the model. A missing line passes every check.
3. Every arrow between two processes names its protocol. One that the design has not chosen says "open" and is listed under the open questions.
4. Each view fits one screen.

Then report: the path of the model, the views exported, the result of `--check`, and what the diagrams cannot show (below).

## What the export cannot show

- A person is drawn as a box, not a figure.
- There is no key. Explain colours and shapes under the diagram.
- A two-way exchange is one arrow, from the side that opens it.
- Layout is automatic (`autoLayout tb` or `lr`). You cannot place a box by hand.
