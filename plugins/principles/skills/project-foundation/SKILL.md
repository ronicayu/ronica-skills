---
name: project-foundation
description: "Use when a new project or repository starts, before its first feature, and when the user asks to scaffold, bootstrap or set up a project (新项目, 打底, 脚手架, 初始化项目). Write a half-page design, then install the layers, one check command, the test harness and CI, and prove that each check refuses bad code. Not for a throwaway prototype, and not for an existing repository: measure that one first, with repo-healthcheck when it is installed."
---

# Project foundation

A project that starts without layers and checks gets them later at the price of
a rewrite. Installing them on an empty repository takes minutes. After it, a
change that breaks the structure cannot pass.

**Skip it for a throwaway prototype.** When the prototype has answered its
question, start the real project here; do not grow the prototype.

## 1. Design, half a page

- Read what the user gave. Ask only for what decides the structure and is
  missing, at most three questions, each with your default: what data there is
  and who may change it, who uses it and from where, what must never go wrong.
- Fill in `assets/design.md` as `docs/design.md`. What you guessed goes under
  "Assumed".
- Choose the stack: what the user named, else what their other projects use, else
  the plain choice for this kind of program. Use the `architecture-design` skill,
  if it is installed, when two choices are close and a wrong one means a rewrite.
- Show the user the design, short, and get their agreement before you install.
  In a run where you cannot ask, continue with your defaults and list them.

## 2. Install

Python and TypeScript have a tested starting set in `assets/python` and
`assets/typescript`, with hidden files such as `.github`. Copy with
`cp -R <set>/. <project>/`. The set holds an example named `shop`, about prices.
Rename it, and replace the example and its tests with the first real rule.

- **Python:** move the folder `src/shop`, and change the name in `pyproject.toml`,
  `scripts/check` and the imports. Then `uv sync`, and commit `uv.lock`.
- **TypeScript:** change the name in `package.json`. Set `engines` to the Node
  version that production runs, else the newest long-term one. Then `npm install
  --save-dev typescript @types/node@<that major version> @biomejs/biome
  dependency-cruiser vitest @vitest/coverage-v8 knip jscpd`, `npm run format`,
  and commit `package-lock.json`.
- **A web page or a server** is an entry point like the command line in the
  example: it reads the request, calls adapters and rules, and shows the answer.
  Its integration test starts it on port 0 and stops it at the end.
- **Another language, or a framework with its own layout:** keep the framework's
  layout and install the same things from the table with that language's tools.

| What | The rule it enforces |
| --- | --- |
| Layers | The rules import no adapter, and no module for processes, network, files or databases |
| Unit tests | They start no process and open no connection. The whole set has a limit of processor time, not of wall time, so a busy machine does not fail it |
| Integration tests | A few whole flows, in a folder and a CI job of their own |
| Static checks | Format, lint, strict types, unused code, copied code (not in tests) |
| Ways around a check | An ignore comment with no code or reason, and `any`, are errors. In Python, so is a catch of every exception |
| Coverage | Every line and branch of the rules. No limit on adapters: it buys tests with fakes |
| Security | Secrets, vulnerable dependencies, a static scan |
| **One command** | It runs every fast check and stops at the first failure. CI runs the same command |

Then:

- Write a README with the install, check, test and run commands.
- Fill in `assets/AGENTS.md`. Claude Code reads `CLAUDE.md`: make one that holds
  the line `@AGENTS.md`.
- Look up the current version of each action and tool in the CI file. The ones
  in the set are from 2026-12-26.
- Add nothing that the design does not need: no database, container, queue or
  settings module for later.

## 3. Prove that the checks refuse

A check that was never red is not known to work. Commit, then run:

```sh
python3 <this skill's folder>/scripts/plant.py <project>
```

It plants about 15 faults, one at a time, each in a temporary copy: a rule that
imports an adapter or reaches a process or the network, a unit test that starts a
process, wrong types, copied code, an untested branch, a test that never ends. It
says for each whether the check refused it **for the right reason**. It takes
about a minute. When one passes, repair the check and run it again.

- **Another layout or language:** the script does not fit. Plant the same faults by
  hand, one at a time. Format the planted code and make something use it, or an
  earlier check stops first and hides the one you test.
- **Each line under "Must never go wrong"** in the design gets a test, now or with
  the feature. Break the protection once, for example remove the lock, and see
  that test fail.

The checks of the sets do not see these. Look for them in review:

- An ignore comment that has a code or a reason.
- An error of one kind that is caught and dropped, and in Python
  `suppress(Exception)`.
- A rule that reads the clock or a random number. Pass the value in.
- Copied code in tests.

## 4. Hand over

- Commit, and push if the user wants a remote. When CI has run, see it green.
  Without a remote, run the commands of the other CI jobs here, and say that CI
  itself has not run.
- Two settings are the owner's to agree: make the CI jobs required on the main
  branch, and turn on secret scanning with push protection.
- If `repo-healthcheck` is installed, tell the user to run `/repo-healthcheck`.
  Lint, types, tests, static scan and secrets must read "enforced". It judges
  architecture rules only from 3,000 lines on, so step 3 is the proof for those.
- Report in a few lines: the design in one sentence, the command, how many planted
  faults were refused, what the checks do not see, and what you assumed.

## Later

The checks hold the layers. They do not see the design go out of date. Stop and
propose a redesign when testing one rule needs the whole system, when one rule
changes in several places, or when the time limit of the unit tests is reached.
