---
name: blast-radius
description: "Use when you verify a high-risk change, or review a small diff that touches a shared format, schema, interface or lifecycle. Find what the change could break outside its diff, and prove the one fact it is safe because of by running real code."
disable-model-invocation: true
---

# Blast radius

Listing the callers is not the job; a grep does that. The job is the breakage
a grep does not show.

## How sure you are

For each fact the change's safety depends on, reach as far down this list as is
cheap, and say where you stopped:

1. Said so. Worth nothing alone.
2. Pointed at it: a real `path:line`, or the library's own source.
3. Walked the bad case step by step and showed it cannot happen.
4. Ran it: a script or test that calls the real code and fails loud if you are wrong.
5. Reproduced it in the running application.

## Steps

1. Read the change: what it adds, changes and deletes, and what it now does
   differently that the diff does not spell out.
2. Find the one fact it is safe because of (for example, "this call only drops
   cache entries that are already dead"). If it holds, most risks clear at once.
   Spend your time here.
3. Look where grep stops: the source and pinned version of a library it calls;
   when things run (startup, teardown, retries, concurrent runs); data that
   leaves the code (a JSON response, a DB column, a file or wire format, another
   language reading the same bytes, a feature flag, a consumer three hops away).
4. Judge each risk by how likely it is and what it costs. Cite a real
   `path:line`; a search that finds nothing is also an answer. Never invent a
   caller or an API.
5. Prove the one fact at level 4 or 5. Keep the script.

## Report

Write one line with the proof: `blast-radius: <the fact>: level <n>: <the
command and its result>`, or `unproven`. Each confirmed risk is a finding with
how it breaks, its `path:line` and the cheapest check that catches it. List what
you checked and cleared in one line.
