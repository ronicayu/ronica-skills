# Architecture inputs: Relaypoint

Status: Ready for design. The four answers were given by the owner, Ines, on 2026-12-01.

## 1. Goal and outcomes
- Forward each customer's API calls to one of several outside providers, count the use and bill it. [said 2026-12-01]

## 2. Users and key flows
- Customers' own programs, in any language, call it over the internet. We do not control when they update. [said 2026-12-01]
- An answer may be sent in pieces while the provider still produces it. [said 2026-12-01]
- About 50 calls a second at the peak in the first year. [said 2026-12-01]

## 3. Scope and design freedom
- Nothing is built. The shape is chosen: one program with modules, one database. The languages and tools are open. [said 2026-12-01]

## 4. Data and terms
- Accounts, balances, a record of each call. A call and its charge must be saved together. [said 2026-12-01]

## 5. Quality goals, ranked
1. No wrong or lost charge.
2. Agents can change the code safely, many at once, on one computer with 500 GB of disk.
3. Low cost to run.
- When they conflict, the lower number wins. [said 2026-12-01]
- Defends against: anyone on the internet who has, or steals, a customer key. [said 2026-12-01]

## 6. Constraints and stage
- Not live. One owner, who does not write code; coding agents write all of it. [said 2026-12-01]
- One server in a data centre that the owner rents. [said 2026-12-01]

## 7. Expected change
- More outside providers: likely, about one a month. [said 2026-12-01]

## 8. Decided and open
- Open: the interface for customers, the backend language, the database. [said 2026-12-01]
