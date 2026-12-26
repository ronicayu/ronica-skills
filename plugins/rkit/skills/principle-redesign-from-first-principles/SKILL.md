---
name: principle-redesign-from-first-principles
description: "Use when a new requirement lands on an existing design: a spec, a data model, an interface or a module that was built without it. Design as if the requirement had been known from the start, instead of bolting it on, then deliver the change in steps."
disable-model-invocation: true
---

# Redesign from first principles

A requirement added as a special case to a structure that never expected it
leaves a design that fits neither the old world nor the new one. Each later
change pays for it.

1. **Read the design as it is**: every file, type and document the
   requirement touches, and why it has its shape today (`rkit:why`).
2. **Ask what you would build now**, if this requirement had been one of the
   starting assumptions. Write that design down, even when you will not
   build all of it.
3. **Compare it with the patch.** If the bolt-on is close to the redesign,
   take the bolt-on. If it is not, the redesign is the target; say what the
   patch would cost each later change.
4. **Carry it through every reference**: types, callers, tests, docs,
   examples and rationale sections. A redesign that leaves an old reference
   behind is a second bolt-on.
5. **Deliver it in steps.** Design the whole, then ship it in parts that each
   leave the system working. A large redesign is a plan, not one diff.
