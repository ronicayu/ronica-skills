---
name: principle-no-compat-layers
description: "Apply when code replaces an API, path, format or name while old callers exist. Move every caller and delete the old one in the same wave; no shims. [compat] external_users names the exception."
disable-model-invocation: true
---

# No compatibility layers

When a new API replaces an old one, move every caller and delete the old one in the same wave: one task, or one workflow instance whose last part deletes it.

- **No shims**: no forwarding adapter, alias, re-export, dual-path flag, or "deprecated" comment on code nobody outside uses. Until the deleting part lands, the old API stays as it was and nothing new builds on it.
- **Census first**: a committed script that also searches strings, docs, config, generated files and other languages. Rerun it at the end; it finds nothing.
- **Tests follow the new contract.** Delete tests that only protected old internals.
- **Planned breakage** between parts is allowed on the instance's branches, never on the target branch.

**External users.** When the brief's COMPAT line says `external_users = true`, the documented public interface (published package API, CLI, file formats, endpoints) keeps the old form for one release, and a removal task is added. Everything else follows the rule. If you cannot tell whether a name is public, ask first.
