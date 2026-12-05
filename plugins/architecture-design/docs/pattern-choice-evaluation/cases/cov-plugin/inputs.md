# Architecture inputs: Paylark

- **Status:** Ready for design (2026-04-06, confirmed by the owner)
- **Covers:** one system
- **Last updated:** 2026-04-06
- **Sources read:** docs/owner-notes.md (2026-04-06)

## 1 Goal and outcomes

- **Goal:** accounting firms run payroll for every country we support, and a new country arrives without a new release of the product [said 2026-04-06]
- **Judged by:** the owner [said 2026-04-06]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Countries added faster | weeks from a signed partner to a country in use | about 20 | under 4 | [said 2026-04-06] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Payroll clerks at accounting firms | 2,000 | no | a web page | [said 2026-04-06] |
| Partner firms that write a country's rules | 25 firms | yes | they send their country's rules to us; today our developers build them in | [said 2026-04-06] |

1. **Run a payroll**: a clerk picks the employees and the month; the product works out each employee's pay, takes off what that employee's country requires, and produces the payslips and the country's filing. Only the deductions and the filing differ by country. Unhappy paths: a country's rules fail on one employee; a country changes its rules in the middle of a year. [said 2026-04-06]

## 3 Scope and design freedom

- **First version does:** the payroll run, and the way a country's rules are added to it [said 2026-04-06]
- **Not doing:** writing the countries' rules ourselves, beyond the first two [said 2026-04-06]
- **Design freedom:** may replace the existing structure [said 2026-04-06]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Employees, hours and payslips | this system | 400,000 payslips a month | 10 years | the employee's accounting firm | [said 2026-04-06] |

## 5 Quality goals, ranked

1. **A country's rules are added, changed or removed without a change to the product's own code and without a release of it** [said 2026-04-06]
2. **A fault in one country's rules does not stop or corrupt the payroll of another country** [said 2026-04-06]
3. **The payroll run behaves the same for every country, apart from the deductions and the filing** [said 2026-04-06]

- **When they conflict:** a higher goal wins over a lower one [said 2026-04-06]
- **Defends against:** faulty rules written by a partner; one accounting firm seeing another firm's employees [said 2026-04-06]
- **Does not defend against:** partners acting in bad faith; outsiders breaking in [said 2026-04-06]
- **Exposed:** the web page, on the internet; whatever partner firms use to hand over their rules [said 2026-04-06]

## 6 Constraints and stage

- **Stage:** live for four years as one application with the rules of 6 countries built into its code; the payslips already issued must stay readable [said 2026-04-06]
- **Must be kept:** the issued payslips and the employees' records [said 2026-04-06]
- **External systems and their limits:** none [said 2026-04-06]
- **Runs on, operated by:** the company's cloud account; two people operate it [said 2026-04-06]
- **Acceptable downtime:** half a day [said 2026-04-06]
- **Team, time, money:** one team of eight developers; partner firms write the rules for their countries and do not get the product's source code [said 2026-04-06]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| More countries: 6 today, about 30 wanted | likely | 5 to 10 a year | [said 2026-04-06] |
| A country changes its rules | likely | several times a year | [said 2026-04-06] |
| A firm uses only some of the countries | likely | already true | [said 2026-04-06] |
| A second product team with its own release days | unlikely | none | [said 2026-04-06] |
| Load that one server cannot carry | unlikely | none | [said 2026-04-06] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| No earlier technical decision exists | owner | 2026-04-06 | docs/owner-notes.md | - | - |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| country rules | the deductions and the filing format of one country | docs/owner-notes.md |
