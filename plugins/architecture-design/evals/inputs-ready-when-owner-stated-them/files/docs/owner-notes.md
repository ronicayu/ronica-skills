# Owner's notes (2026-02-10, written by the owner)

- **Product.** Tallyrow is one internal system that follows a job from request to handover. The inspection-report platform in the August brief is dropped.
- **Who uses it.** Our own 14 staff only. None of them is technical. They use the team chat app and nothing else. The specgen API is not open to users: only jobdesk calls it.
- **What we guard against.** Mistakes, such as confirming an old version or clicking twice. We do not guard against our own staff forging records, or against outsiders: nothing is reachable from outside.
- **Stage.** Nothing is live. There is no data and no interface to keep.
- **Freedom.** The design may replace the current structure of both parts. D1, D3, D5 and D10 in the API design are open again. D8 (PostgreSQL) stays.
- **Goal.** Fewer days from request to handover. The baseline is not measured yet. I judge the result.
- **Ranking.** 1. Staff never enter the same thing twice. 2. No change is lost, and everyone sees the same version. 3. A changed specification is regenerated within ten minutes. 4. The nine steps are easy to change. When 2 and 3 conflict, 2 wins. When 1 and 4 conflict, 1 wins.
- **Data.** specgen owns the content of specifications and parts lists. jobdesk owns jobs, people, purchasing and approvals, and keeps versioned copies of parts lists.
- **Expected change.** Another chat channel within a year: possible. Other companies using it: unlikely. Customers or suppliers entering the system: possible, not before 2027. The nine steps will change during the trial: likely.
- **Scale and running.** About 30 jobs a year, 5 at a time. It runs on one server in our office. I look after it. Half a day of downtime is acceptable.
