# Design: <project>

<One sentence: who uses it, and what they can do with it that they could not do before.>

## Must never go wrong

<At most three things, the worst first. Each one names the test that watches it.>

## Data

| Data | Who may change it | Where it is stored | How long it is kept |
| --- | --- | --- | --- |

<For data that two actors change (two users, a retry, a job and a request): what happens when both do it at once.>

## Parts

| Part | Holds | May use |
| --- | --- | --- |
| Rules (`domain`) | Plain functions that take data and return data | Nothing outside itself |
| Adapters | One thin module for each thing outside: database, network, files, processes | Rules |
| Entry point | Reads the request, calls the adapters and the rules, shows the answer | Both |

## Tests

<Which rules get a unit test. Which few flows get an integration test.>

## Hard to change later

| Choice | Why this one | What would change it |
| --- | --- | --- |

## Assumed

<What nobody has confirmed, and what changes when it is wrong.>

## Not built

<What somebody may expect and this version does not do.>
