# project-foundation

One skill, `/project-foundation:start`, that sets up a new repository before its first feature: a half-page design, layers that a check enforces, unit tests that cannot start a process, one command for every fast check, and CI that runs the same command. It then plants faults in a copy of the project and proves that each check refuses its fault. It has a tested set for Python and one for TypeScript.

Claude also loads the skill by itself when you start a new project. It is not for a throwaway prototype, nor for a repository that exists: measure that one first with [repo-healthcheck](../repo-healthcheck).

## Install

```text
/plugin install project-foundation@ronica-skills
```
