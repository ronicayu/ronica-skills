# <project>

<Language and version, package manager, test runner, type checker, linter.>

- Run `<the check command>` before you call a change done. It must end with exit code 0.
- Run `<the integration test command>` when you change an adapter or the entry point.
- Rules go in `<the domain folder>`: plain functions, with no process, file, network or database. The checks refuse anything else.
- When a check refuses a change, change the code. Do not loosen the check, raise a limit or add an ignore without the owner's agreement.
- The design is in `docs/design.md`. Change it in the same commit as the structure.
