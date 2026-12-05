"""Write one case per structure pattern of the catalogue: inputs that match that pattern's sourced 'Fits when' line."""
import json
import pathlib
import sys

S = "[said 2026-04-06]"
TPL = """# Architecture inputs: {name}

- **Status:** Ready for design (2026-04-06, confirmed by the owner)
- **Covers:** one system
- **Last updated:** 2026-04-06
- **Sources read:** docs/owner-notes.md (2026-04-06)

## 1 Goal and outcomes

- **Goal:** {goal} {S}
- **Judged by:** the owner {S}

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| {outcome} | {S} |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
{users}

{flows}

## 3 Scope and design freedom

- **First version does:** {does} {S}
- **Not doing:** {notdoing} {S}
- **Design freedom:** {freedom} {S}

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
{data}

## 5 Quality goals, ranked

{goals}

- **When they conflict:** a higher goal wins over a lower one {S}
- **Defends against:** {defends} {S}
- **Does not defend against:** {notdefends} {S}
- **Exposed:** {exposed} {S}

## 6 Constraints and stage

- **Stage:** {stage} {S}
- **Must be kept:** {kept} {S}
- **External systems and their limits:** {external} {S}
- **Runs on, operated by:** {runs} {S}
- **Acceptable downtime:** {downtime} {S}
- **Team, time, money:** {team} {S}

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
{changes}

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| No earlier technical decision exists | owner | 2026-04-06 | docs/owner-notes.md | - | - |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| {term} | docs/owner-notes.md |
"""


def rows(*items: str) -> str:
    return "\n".join(f"| {i} | {S} |" for i in items)


def nums(*items: str) -> str:
    return "\n".join(f"{n}. **{i}** {S}" for n, i in enumerate(items, 1))


def flows(*items: str) -> str:
    return "\n".join(f"{n}. {i} {S}" for n, i in enumerate(items, 1))


COMMON = dict(S=S, notdefends="staff forging records; outsiders", kept="nothing", freedom="nothing exists yet; the system is built new",
              stage="nothing is live; there is no data and no interface to keep", downtime="half a day")
CASES = {
    "cov-layered": ("layered", dict(
        name="Deskpin", goal="staff find and book a free desk without asking around", outcome="Fewer double-booked desks | double bookings a week | about 10 | 0",
        users=rows("Our own office staff | 15 | no | a web page on the office network"),
        flows=flows("**Book a desk**: a person picks a day and a free desk; the booking is saved. Unhappy paths: the desk was taken a second earlier."),
        does="booking a desk for a day, and a list of who sits where", notdoing="meeting rooms, parking, visitors; anything for other companies",
        data=rows("Desks and bookings | this system | 15 bookings a day | 1 year | all staff"),
        goals=nums("The screens and rules can be reworked every week while we find out what staff want", "Low running cost: one small server", "No booking is lost"),
        defends="mistakes by our own staff, such as booking the wrong day", exposed="the web page, on the office network only",
        external="none", runs="one small server in the office; the developer looks after it", team="one developer, part time",
        changes=rows("What a booking needs (half days, favourites, reminders) keeps changing as staff try it | likely | every week this year",
                     "A second kind of thing to manage (rooms, parking) | unlikely | none", "Another way in beside the web page | unlikely | none", "Other companies use it | unlikely | none"),
        term="booking | one person, one desk, one day")),
    "cov-modular": ("modular monolith", dict(
        name="Fernhall", goal="one product runs the whole training business instead of four spreadsheets", outcome="Less re-keying | items typed twice a week | about 200 | under 20",
        users=rows("Our own staff: course planners, booking desk, finance, certificate office | 25 | no | a web page"),
        flows=flows("**Run a course**: planners publish a course; the booking desk takes bookings; finance invoices them; the certificate office issues certificates after attendance. Unhappy paths: a cancelled course with paid bookings; a certificate for a no-show."),
        does="four areas, each with its own rules and its own data: course catalogue, bookings, invoicing, certificates", notdoing="access for trainees or customers; anything sold to other companies",
        data=rows("Courses | course catalogue | 300 a year | 10 years | all staff", "Bookings | bookings | 6,000 a year | 10 years | all staff",
                  "Invoices and payments | invoicing | 6,000 a year | 10 years | finance only", "Certificates | certificates | 5,000 a year | 30 years | all staff"),
        goals=nums("A change in one area's rules does not break another area", "Simple to run: one thing to deploy and one deployment pipeline", "The split between the four areas can still be moved after the first year of use"),
        defends="mistakes by our own staff", exposed="the web page, on the office network only", external="none",
        runs="one server at a hosting company; one developer looks after it", team="one team of five developers who release together",
        changes=rows("Where a rule belongs moves between areas, for example who owns cancellations | likely | during the first year", "Other companies use it | unlikely | none",
                     "Another way in beside the web page | unlikely | none", "A second team with its own release days | unlikely | none"),
        term="booking | one trainee on one course date")),
    "cov-ports": ("ports and adapters", dict(
        name="Quillmark", goal="a quotation is priced the same way whoever asks for it and wherever the prices come from", outcome="Fewer wrong quotations | corrected quotations a month | about 40 | under 5",
        users=rows("Our own sales staff | 12 | no | a web form", "Partner companies' ordering systems | 3 systems | yes | an interface for programs, from next year"),
        flows=flows("**Quote**: a request comes in; current supplier prices are looked up; the pricing rules give the quotation; it is stored and sent back. Unhappy paths: the supplier price service does not answer; a price changed between request and acceptance."),
        does="pricing rules, quotations, and the web form for sales staff", notdoing="orders and invoicing",
        data=rows("Quotations and the pricing rules | this system | 20,000 quotations a year | 7 years | sales staff"),
        goals=nums("The pricing rules are tested on their own, without the web form, the supplier price service or the database", "A new way in, or a new price supplier, is added without touching the pricing rules", "The supplier's own terms and codes do not appear in our rules"),
        defends="mistakes by our own staff; a partner system sending a malformed request", exposed="the web form; from next year an interface for partner systems",
        external="a supplier price service, replaced by another supplier's service once already; it answers within 2 seconds or not at all",
        runs="one server at a hosting company; one developer looks after it", team="one team of four developers",
        changes=rows("Requests also arrive from partner ordering systems and from an email inbox | likely | within a year", "The supplier price service is replaced by another supplier's | likely | within two years",
                     "The database product is replaced | possible | none", "Other companies use it | unlikely | none"),
        term="quotation | a priced offer for one request, valid for 30 days")),
    "cov-pipeline": ("pipeline", dict(
        name="Grainline", goal="each night's field survey files become one checked report by morning", outcome="Report ready on time | mornings the report is late, a month | about 6 | 0",
        users=rows("Our own analysts | 6 | yes | they read the finished report; nobody works in the system while it runs"),
        flows=flows("**Nightly run**: the day's survey files are read; each record is cleaned; records are classified; statistics are computed; the report is written. Each step has one task, takes the previous step's output and hands on a defined result. Unhappy paths: a malformed file; a run that stops halfway."),
        does="the nightly run and the report", notdoing="screens for entering or editing data; anything interactive",
        data=rows("Survey files, the result of each step, and the report | this system | 2 GB a night | 5 years | analysts"),
        goals=nums("A step can be changed or added without touching the other steps", "Any night's run can be repeated from the files of that night", "Low running cost"),
        defends="malformed input files", exposed="nothing; files arrive in a folder", external="none",
        runs="one server in the office; one analyst looks after it", team="two developers",
        changes=rows("A new step between two existing ones (new checks, new statistics) | likely | each quarter", "People edit records by hand in the system | unlikely | none",
                     "More than one run at a time | unlikely | none", "Other companies use it | unlikely | none"),
        term="run | one night's processing of that day's files")),
    "cov-microservices": ("microservices", dict(
        name="Harborline", goal="each product team ships its own area without waiting for the others, and a fault in one area stays there", outcome="Releases not held up | releases a month blocked by another team's change | about 30 | 0",
        users=rows("Shoppers | 3 million accounts | no | web and mobile apps", "Our own staff | 400 | no | internal web pages"),
        flows=flows("**Shop**: search, basket, checkout, payment, delivery tracking, recommendations. Unhappy paths: recommendations are down while people check out; search load is 50 times the load of the other areas on sale days."),
        does="the existing shop, area by area", notdoing="new shop features during the change",
        data=rows("Catalogue, baskets, orders, payments, deliveries, recommendations | one owning team each | 2 million orders a year | 7 years | the owning team"),
        goals=nums("Each of the twelve teams deploys its own area on its own, several times a day", "Checkout keeps working when another area fails or is overloaded", "Running cost stays within budget plus 20 percent"),
        defends="outside attackers; one area's overload reaching another", exposed="the web and mobile apps, on the internet",
        external="payment provider; delivery companies",
        runs="the company's cloud account; a platform team already provisions, deploys and monitors services automatically for every team, and a request can be traced across them",
        team="twelve product teams of six to eight developers, each owning one area, and one platform team",
        changes=rows("More teams and more areas | likely | each year", "Search load keeps growing faster than the rest | likely | each year", "Fewer teams | unlikely | none"),
        term="area | a part of the shop that one team owns")),
    "cov-eventdriven": ("event-driven", dict(
        name="Tidewatch", goal="every part that needs to know a shipment's status hears of each change, without the tracking part having to know who they are", outcome="Fewer missed status changes | status changes a month that a part did not hear of | about 500 | 0",
        users=rows("Our own operations staff | 40 | no | a web page", "Five internal parts that react to a status change: billing, customer notices, the customer portal, analytics, the partner feed | 5 | yes | they receive status changes"),
        flows=flows("**Status change**: a carrier reports that a shipment moved; the tracking part records it; billing, customer notices, the portal, analytics and the partner feed each react in their own way and in their own time. Unhappy paths: the partner feed is offline for some hours and must catch up; a change is reported twice."),
        does="recording status changes and getting them to every part that reacts", notdoing="the reacting parts themselves; they exist",
        data=rows("Shipments and their status changes | the tracking part | 400,000 changes a day | 3 years | all internal parts"),
        goals=nums("A new part that reacts to status changes is added without changing the tracking part", "A part that is slow or offline for some hours misses nothing and holds up nobody", "A status change reaches every part within a minute in normal operation"),
        defends="mistakes by our own staff; a carrier reporting the same change twice", exposed="the web page for staff; carriers' reports come in over an existing connection",
        external="carriers report status changes; a report may arrive twice", runs="the company's cloud account; two operations engineers look after it", team="one team of six developers for the tracking part; the reacting parts belong to three other teams",
        changes=rows("More parts react to status changes (returns, fraud checks) | likely | two a year", "A part needs an answer back from tracking before it can continue | unlikely | none", "Other companies use it | unlikely | none"),
        term="status change | one reported movement of one shipment")),
    # A deployment pattern, added with the catalogue's "Serverless functions". It is judged on the copies line, not on the structure line.
    "cov-serverless": ("serverless functions", dict(
        name="Emberpost", goal="photos from an event are ready for the guests the same evening, however many arrive at once", outcome="Photos ready on time | batches a month that take more than 10 minutes | about 8 | 0",
        users=rows("Photographers | 60 | no | an upload page", "Event guests | a few thousand a month | no | a gallery page that exists and only reads finished photos"),
        flows=flows("**Process an upload**: a photographer uploads a batch after an event; each photo is checked, resized to three sizes and tagged, and the results are stored. Each photo is handled on its own, takes under 10 seconds and needs nothing from the photo before it. Nobody waits at a screen for a single photo: a start that is a few seconds late does not matter. Unhappy paths: a damaged file; the same batch uploaded twice."),
        does="taking uploads, processing each photo, and storing the results", notdoing="the gallery page and payments; they exist",
        data=rows("Uploaded photos and the processed sizes | this system | about 6 events a week, mostly at weekends: up to 5,000 photos in the hour after an event, then nothing for days | 2 years | the photographer and the event's guests"),
        goals=nums("A batch is ready within 10 minutes of upload, whether it has 50 photos or 5,000", "Running cost is close to nothing in the days when no batch arrives", "Nobody on the team looks after machines"),
        defends="damaged or oversized files; a batch uploaded twice", exposed="the upload page, on the internet", external="the gallery reads finished photos from the store",
        runs="the company's cloud account; there is no operations person, and the two developers do not want to patch or watch machines", team="two developers",
        changes=rows("More events on the same weekend, so batches overlap | likely | this year", "Uploads spread evenly over the day | unlikely | none", "A step that needs minutes for one item, such as video | unlikely | none", "Other companies use it | unlikely | none"),
        term="batch | all photos one photographer uploads after one event")),
    "cov-plugin": ("plug-in core", dict(
        name="Paylark", goal="accounting firms run payroll for every country we support, and a new country arrives without a new release of the product", outcome="Countries added faster | weeks from a signed partner to a country in use | about 20 | under 4",
        users=rows("Payroll clerks at accounting firms | 2,000 | no | a web page", "Partner firms that write a country's rules | 25 firms | yes | they send their country's rules to us; today our developers build them in"),
        flows=flows("**Run a payroll**: a clerk picks the employees and the month; the product works out each employee's pay, takes off what that employee's country requires, and produces the payslips and the country's filing. Only the deductions and the filing differ by country. Unhappy paths: a country's rules fail on one employee; a country changes its rules in the middle of a year."),
        does="the payroll run, and the way a country's rules are added to it", notdoing="writing the countries' rules ourselves, beyond the first two",
        data=rows("Employees, hours and payslips | this system | 400,000 payslips a month | 10 years | the employee's accounting firm"),
        goals=nums("A country's rules are added, changed or removed without a change to the product's own code and without a release of it", "A fault in one country's rules does not stop or corrupt the payroll of another country", "The payroll run behaves the same for every country, apart from the deductions and the filing"),
        defends="faulty rules written by a partner; one accounting firm seeing another firm's employees", exposed="the web page, on the internet; whatever partner firms use to hand over their rules",
        external="none", runs="the company's cloud account; two people operate it",
        team="one team of eight developers; partner firms write the rules for their countries and do not get the product's source code",
        changes=rows("More countries: 6 today, about 30 wanted | likely | 5 to 10 a year", "A country changes its rules | likely | several times a year", "A firm uses only some of the countries | likely | already true",
                     "A second product team with its own release days | unlikely | none", "Load that one server cannot carry | unlikely | none"),
        term="country rules | the deductions and the filing format of one country")),
    "cov-servicebased": ("service-based", dict(
        name="Granary", goal="each of the three teams releases its own area without waiting for the other two, and the month-end close stays correct", outcome="Releases not held up | releases a month delayed by another team's change | about 12 | under 2",
        users=rows("Our own staff: order desk, delivery planners, billing clerks | 180 | no | internal web pages"),
        flows=flows("**Order to invoice**: the order desk takes an order; the planners plan its delivery; billing invoices it. Unhappy paths: a delivery is replanned after the invoice went out.",
                    "**Month-end close**: one step of the billing area reads the month's orders and writes the invoices and the ledger lines; it must succeed or fail as a whole. Unhappy paths: the close fails half-way."),
        does="splitting the existing application into its three areas, step by step", notdoing="new features during the change; a rewrite",
        data=rows("Orders, deliveries, invoices and ledger lines, in one database of 400 tables; about 250 reports and the month-end close join tables of all three areas | this system | 2 million orders a year | 10 years | all staff"),
        goals=nums("Each of the three teams releases its own area on its own day", "The reports keep joining tables of all three areas, and the month-end close stays one transaction that cannot leave the figures half-written",
                   "The change goes in small steps while the application stays in use; no step takes longer than a quarter"),
        defends="mistakes by our own staff", exposed="internal web pages, on the company network only", external="the accounting package, by a nightly file",
        runs="the company's own servers; two operations people who deploy by hand with scripts, a few times a month", team="three teams of six developers, one for each area",
        changes=rows("Where a rule belongs moves between orders and deliveries | likely | this year", "A fourth team | possible | in two years",
                     "The database is split by area | unlikely | none: the reports and the close would have to be rebuilt first", "Customers or suppliers get access | unlikely | none"),
        term="close | the month-end step that reads the orders and writes invoices and ledger lines")),
}
# Cases that are not judged by the structure pattern: the line of the RESULT block to read, and the class it must have.
JUDGED_BY = {"cov-serverless": {"read_line": "copies", "expect_class": "on-demand"}}
CASES["cov-microservices"][1].update(stage="live for five years as one large application that all twelve teams change and release together once a week; it must keep working during the change",
                                      freedom="the application cannot be stopped for a rewrite; the change goes in while it stays in use", kept="the shop's behaviour for shoppers, and the payment and delivery connections",
                                      downtime="minutes for checkout; an hour for the other areas", notdefends="staff with production access acting in bad faith")
CASES["cov-eventdriven"][1].update(downtime="an hour")
CASES["cov-plugin"][1].update(notdefends="partners acting in bad faith; outsiders breaking in",
                              stage="live for four years as one application with the rules of 6 countries built into its code; the payslips already issued must stay readable",
                              freedom="may replace the existing structure", kept="the issued payslips and the employees' records")
CASES["cov-servicebased"][1].update(stage="live for nine years as one application that the three teams change and release together every two weeks; it must keep working during the change",
                                   freedom="the application cannot be stopped for a rewrite, and the database cannot be split now; the change goes in while it stays in use",
                                   kept="the database, the reports and the month-end close", downtime="an hour; none during the month-end close")


def main(root: pathlib.Path) -> None:
    for name, (kind, vals) in CASES.items():
        page = TPL.format(**{**COMMON, **vals})
        d = root / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "inputs.md").write_text(page, encoding="utf-8")
        (d / "case.json").write_text(json.dumps({"group": "coverage", "expect_kind": kind, **JUDGED_BY.get(name, {})}, indent=2) + "\n", encoding="utf-8")
    print(len(CASES), "cases")


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]))
