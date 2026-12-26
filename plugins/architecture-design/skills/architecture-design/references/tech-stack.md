# Choosing the tech stack

How to go from a chosen shape to named technologies: languages, frameworks, interfaces, stores and their checks. Do this after `pattern-selection.md`. A shape decides what kind of part is needed ("one deployable, a job with a status"); this file decides what to build it with.

Each layer has its own questions, so each has its own file. Read only the files of the layers that are open.

| Layer | What decides it | File |
| --- | --- | --- |
| Interface between parts and to outside callers | Who calls, and can both sides be released together? | `tech-stack/api.md` |
| Backend language and framework | What does the code wait for, which libraries must it use, and how many mistakes are caught before it runs? | `tech-stack/backend.md` |
| Frontend | Content or application? Must search engines, offline users or phones be served? | `tech-stack/frontend.md` |
| Database and other stores | How are the data related, what must commit together, and how are they queried? | `tech-stack/database.md` |
| Which choices force or exclude another | | `tech-stack/combinations.md` |

A layer with no file here (background jobs, sign-in, hosting, monitoring) follows the same steps, with facts you look up. Say that the options are yours and not the catalogue's.

## Two different questions

Ask first which one it is. They have different answers.

- **Nothing exists yet:** which option fits best? Follow all the steps.
- **Something exists:** is it worth replacing? The existing choice wins unless a measurement shows that it is the limit. Name the limit, the number that shows it, what the replacement would change about that number, and what the rewrite puts at risk. "The other one would have been better" does not pay for a rewrite. Improving the slow part, or using the other technology for one new and separate part, comes first.

## Step 1: Knock out

An option is out when it breaks one of these. Give the reason in one line and keep the option in the record.

- A fixed constraint: a law, a place where it must run, a technology the owner marked fixed, a licence the product cannot accept.
- It is not maintained: archived, no security fixes, or no release for a time that its own project would call unusual.
- A library that the product cannot do without does not exist for it.
- Nobody can judge a failure in production. The person who answers for the system must be able to read what went wrong, with an agent's help. They need not be able to write the code by hand.

## Step 2: Compare by what it costs an agent

Assume that coding agents write and change most of the code, unless the inputs say otherwise. A steep learning curve, long code and slow typing then cost little. These cost a lot:

| Cost | Ask |
| --- | --- |
| Mistakes found late | What do the compiler and the checks stop, and what shows only when the code runs? |
| The length of one round | How long do a build and the fast tests take after a small edit? An agent pays this many times for each task |
| Wrong or outdated code | Is there one usual way to write it? Did a recent major version change it? Is there a published standard to follow? |
| Hidden behaviour | Does code run that the changed file does not show: annotations, injection, patching at run time? |
| Checking alone | Does one command start it and test it, with errors that name the cause and no person at the screen? |
| Many agents at once | How much processor time, memory and disk does each working copy need for a build? |

What a person still pays for stays in the comparison: hosting, licences, running it at night, and the time to review a decision.

Then compare against the scenarios of `pattern-selection.md`, step 3, in rank order. **Performance is one of them only when an input gives a number.** An option that meets the number passes; being faster than needed earns nothing. Where a system mostly waits for its database, a faster language changes little: measure where the time goes first.

## Step 3: Fill in the checks

A technology without checks costs more than a table of features shows. For each option on the shortlist, name the tool for each row, or write "none":

format · lint · types · static analysis and security · secrets in the code · **architecture rules (which part may use which)** · dead code · copied code · vulnerable dependencies and their licences · unit tests · coverage · random-input tests · mutation tests · concurrency errors · queries checked against the schema · contract checked for breaking changes

Three more facts decide what a row is worth:

1. **Does it block?** A check that only warns does not count. It must be able to fail the build.
2. **What is the way around it?** Every checker has one: `any`, `# type: ignore`, `unwrap()`, `//nolint`. An agent that cannot pass a check may reach for it. Say how it is forbidden or counted.
3. **What can no check find here?** Name it, and name the test that covers it.

The rows chosen here are the list of what a new repository installs on its first day. If the `repo-healthcheck` plugin is installed, it can later measure whether each one is present and blocks.

## Step 4: Weigh by the cost to undo

| Hard to undo: compare fully and write an ADR | Easy to undo: take the project's or the ecosystem's default |
| --- | --- |
| The database, the contract with outside callers, sign-in and identity, the main backend language, a hosting provider's own interfaces | Formatter, linter, test runner, a small library, internal calls inside one repository |

## Step 5: Recommend

- **At most three options for each layer.** One of them is the plain choice: what the project already uses, or the most common one.
- **Fewer kinds of things.** A second language, a second store or a second interface style needs a scenario that the first cannot meet. When two options are close, take the one already in the system.
- **Check the set** against `tech-stack/combinations.md`.
- **Name the version.** Where a recent major version changed how code is written, say so in the repository's agent instructions, with a link to the migration page. Models write what they remember.
- **Say what would change the answer**, as a check that can run and fail.
- **When an answer the choice rests on is missing** (how many agents, how much data may be lost), use a default, say what it is, and ask. The recommendation is firm only where no plausible answer would change it.
- Hand it over as `pattern-selection.md`, step 7 says: the answer first, plain words, the user chooses, then the record. The reply shows, for each layer, the choice, what it loses, the closest rejected option with its reason, and the checks of the chosen option only. The comparison and the checks of the other options are your working: offer them, or put them in the record. When you cannot ask, give the short form first and the comparison after it.

## These files go out of date

Shapes last for decades and versions for months. A line marked *(judgement)* in a layer's file has no published source. Each file says when it was checked. When that is more than six months ago, or an option had a major release since, open the official page before you recommend, and say that you did. Never state a version, a licence or a maintenance status from memory.

There is no fair measurement of "models know X better than Y" for most choices. Where a file has no source for such a claim, it says that it is a judgement. If the choice is large and close, test it: give the same small task to an agent several times in each option, and compare how often the first try passes, how long it takes and what it uses.
