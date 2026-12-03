Why: the project verify skill (`.claude/skills/verify/SKILL.md`) and its feature map (`.claude/skills/verify/features/`) drift from the product. A skill that no longer runs proves nothing, so this monthly task checks it against the code and drives it again. Read `skills/how` and `skills/why` of the plugin first. If the skill or its `features/` map does not exist yet (the note says "first run: create"), create them as the setup skill describes, then do the rest.

- [ ] The index `features/README.md` lists every feature file and has no dead entry.
- [ ] For each feature, one read-only subagent explains it from the source (`skills/how`) and cites where the feature file has drifted; each drift is fixed in the feature file.
- [ ] Every feature is driven live at least once, with Doctor run before the first drive and after each failed one; the evidence survives Cleanup.
- [ ] A product regression found while driving is a `found:` follow-up, never an edit of the documents to match it.
- [ ] The report's Summary says `clean` (nothing to change), `changed` (the skill or the map changed) or `blocked` (a step could not run, and why).
