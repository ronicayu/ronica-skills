---
name: principle-no-compat-layers
description: "Use when code replaces an API, path, format, name or schema while old callers exist. Move every caller and delete the old one in the same change or series; no shims, aliases or dual paths, unless outside users depend on the documented public interface."
disable-model-invocation: true
---

# No compatibility layers

When a new API replaces an old one, move every caller and delete the old one
in the same change, or in one series of changes whose last part deletes it.

- **No shims**: no forwarding adapter, alias, re-export, dual-path flag,
  fallback to the old format, or "deprecated" comment on code nobody outside
  uses. Until the deleting part lands, the old API stays as it was and
  nothing new builds on it.
- **Census first**: a committed script that also searches strings, docs,
  config, generated files and other languages. Rerun it at the end; it finds
  nothing.
- **Tests follow the new contract.** Delete tests that only protected old
  internals.
- **Planned breakage** between parts is allowed on working branches, never
  on the main branch.

**Outside users.** When people or systems outside the repository use the
documented public interface (a published package's API, a CLI, file
formats, endpoints), that interface keeps the old form for one release, and
a task to remove it is added. Everything else follows the rule. If you
cannot tell whether a name is public, ask first.
