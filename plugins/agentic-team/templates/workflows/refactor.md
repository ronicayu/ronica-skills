---
name: refactor
description: Change structure, not behaviour: reshape a module, move or replace an API, path or format, and update every caller. Behaviour is pinned by a test first; nothing a user can observe changes. Not for a defect or new behaviour.
stages:
  - {id: spec, optional: true}
  - {id: pin, after: [spec]}
  - {id: impl, after: [pin], split: true}
  - {id: test, after: [impl]}
---
## When to use
The work changes how code is built, not what it does: a rename, a move, a split or merge of
modules, a new API that replaces an old one. Not when behaviour changes (change, feature), for a
defect (fix, hotfix), or when the target shape is unclear (figure-it-out).

## Steps
1. Include `spec` when the target shape crosses a module boundary or changes a documented
   interface. The spec names the missing structure, the target shape and what it deletes.
2. No new behaviour. A bug or missing feature found on the way is a `found:` follow-up for its
   own instance; the refactor ships against the pinned contract.
3. At the pin approval, split impl along the pin's census: one part per caller wave. Apply
   no-compat-layers: the last part deletes the old API; no part adds a shim.
4. Subtract before you add: a part's first commit deletes dead code, one-caller wrappers and
   orphan references.
5. A part whose diff does not lower reader load (fewer branches, names or lines to follow) is
   a finding.

## Stage notes
### pin
Pin before any structure moves. Drive the public interface with real inputs and record the
outputs as a baseline the test stage replays. The census script searches strings, docs, config
and other languages, not only imports.
### impl
Keep the pin green after every commit. Move every caller in your wave, rerun the census script
and paste its output. Load `principles:no-compat-layers` with the Skill tool; the brief's COMPAT line says which
interfaces are public.
### test
Prove equivalence on the real artifact: run the pin, replay the baseline against the head and
diff the outputs, and rerun the census: no old name remains outside the CHANGELOG. Paste each
result.
