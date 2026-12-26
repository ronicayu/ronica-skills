# Case A: the opening of a pull request

The description of [pull request #232](https://github.com/ronicayu/ronica-skills/pull/232) explains a change to the Live page in its section Design. Six rewrites of that paragraph were shown to the operator in turn. None of them is in the pull request.

**Core meaning.** The Live page no longer makes you wait, and the price is that the status may be slightly old.

```text A-reader
Someone who follows this open-source project and opens recent pull requests to see what is new for them in the Taskgraph app. They know that Taskgraph tracks tasks that coding agents work on. They have not read the code.
```

## Source

The problem and the design as the pull request gave them.

```text A-source
Problem. Live: the page polls every 5 s. Each request ran the session provider as a subprocess (0.8 to 2.6 s), and the reply was kept for 3 s, less than the poll interval. So every poll waited for a full provider run.

Design. Live answers at once. A reply younger than 3 s is served as it is. One younger than 15 s is served at once and starts one background run for that task set (two provider processes of a project never overlap). 15 s is below the 30 s poll of the Decisions view, so that poll still gets a new reply. An older one is not served: the request runs the provider. A background failure drops the reply, and the next request for it gets the error. No run starts without a request.

Background from the author: the Live page of the Taskgraph app shows what each coding agent is doing now.
```

The last line is not in the pull request. It was added so that the meaning checker does not report the description of the page, which the operator accepted, as an invented fact.

## Versions

**A1.** Operator: a little better, but too long.

```text A1
The Live page now shows its last result straight away if it's less than 15 seconds old, and refreshes it in the background once it's more than 3 seconds old. Anything older waits for a fresh run, as before. We chose 15 seconds because the Decisions view polls every 30, so it still gets fresh data each time. If a background refresh fails, the next request shows the error.
```

**A2.** Operator: short, but does not read smoothly.

```text A2
The Live page now loads right away. It shows the last result and refreshes it in the background, unless that result is more than 15 seconds old.
```

**A3.** Operator: now I cannot understand it. **Tested with the cold reader.** The fault is that the text never says what the Live page is, and it talks about internals. A run is a hit when a finding asks what the Live page is or shows. Whether it also reports the internals is recorded next to it.

```text A3
Every refresh of the Live page used to take one to three seconds. Now the server sends the last result straight away and fetches a new one in the background, so you normally only wait when you first open the page.
```

**A4.** Operator: I do not need to know first how it used to be.

```text A4
The Live page shows what your agents are doing. Each update used to take up to three seconds, because the page waited while it checked every session. Now it shows the last known status right away and catches up a few seconds later.
```

**A5.** Operator: at "up to three seconds" the reader asks "what is that?". **Tested with the cold reader.** The fault is a detail that raises a question the text does not answer. A run is a hit when a finding asks what the wait of up to three seconds is or where it comes from.

```text A5
The Live page now shows what your agents are doing right away, without the wait of up to three seconds. The status can be a few seconds behind.
```

**A6.** Operator: a bit better. A pass, not a model. **Run once with each reviewer to count false alarms.**

```text A6
The Live page now shows what your agents are doing without making you wait. The status may be a few seconds old.
```
