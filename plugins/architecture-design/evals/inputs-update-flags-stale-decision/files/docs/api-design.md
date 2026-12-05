# specgen service API design (R3, 2025-11-15)

Nothing is deployed yet. There is one developer.

## Owner's answers (2025-11-15)

| # | Decision |
| --- | --- |
| D1 | Several contractor companies share one deployment. Isolation between companies is a hard requirement. |
| D3 | Username and password first. Login is pluggable, so single sign-on can come later. |
| D5 | A human confirmation needs a logged-in session and a preview of what is confirmed. |
| D8 | PostgreSQL. |
| D10 | specgen is independent. jobdesk is an optional caller. |

## Quality goals, ranked

1. Human confirmations cannot be forged.
2. Customer data stays separated between companies.
3. Rule sets can be swapped.
4. Simple to run.

## Storage

Confirmations are kept per project as an append-only log file with a hash chain. The chain heads are kept in the database. Specifications and parts lists are files in the project directory.
