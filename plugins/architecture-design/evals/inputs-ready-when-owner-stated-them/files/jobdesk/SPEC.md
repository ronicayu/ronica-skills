# jobdesk v0 spec (internal trial build)

People do everything in the team chat app: a group per job, tables, tasks and cards. There is no web front end.

## People

One table of people. Roles: sales, project lead, surveyor, purchasing, workshop, quality, finance. A person may have several. There is no organisation field.

## Nine steps

Quote → kickoff → specification and release → purchasing → work → inspection → customer acceptance → handover → close.

## Releases

Three approvals, each by a button in the chat app: purchase order (finance), release of the specification (a second surveyor), handover (quality and the project lead, both).

## AI

AI suggests only. Approvals, spending and messages to customers go through a person's button.

## Data

Jobs, parts lines (imported from an xlsx parts list), purchase orders, issues, changes, releases and a log, all in chat-app tables.

## Status

Tested against a fake chat API. The live API has not been tried.
