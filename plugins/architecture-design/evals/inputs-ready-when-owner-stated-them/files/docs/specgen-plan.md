# specgen plan (2025-10-03)

The main line is now specgen: from a site survey sheet to a work specification and a parts list. Rules do the work. An LLM makes judgment calls only.

## Decided by the user (2025-10-03)

- The only input is the survey sheet, plus project conventions the user confirms.
- Agents propose a design basis. Only the user confirms it.
- First deliverable: specifications for nine building types.
- The parts catalogue is shared across projects.

## Pipeline

Survey sheet → item selection → specification → check → parts list.

When two bases conflict, both are frozen and queued for the user. While anything is unconfirmed, the output is marked DRAFT and cannot be released.
