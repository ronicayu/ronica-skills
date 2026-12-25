# Line-Editing Checklist

The sentence-and-word pass, once the structure is sound and the text says the right thing. Each entry names a fault and its fix. When a fix breaks the link to the next sentence, write both sentences again.

Contents: [Flow](#flow) · [Clarity and precision](#clarity-and-precision) · [Concision](#concision) · [Sentence structure](#sentence-structure) · [Language quality](#language-quality) · [Audience awareness](#audience-awareness) · [Tells of machine-drafted prose](#tells-of-machine-drafted-prose) · [Swap table](#swap-table)

## Flow

**Connected sentences.** Read the text once, in order, at reading speed. Each sentence should pick up something the one before it established, and add to it. Where two neighbours are related, say how, with *because*, *so*, *but*, *when* or *which*, and keep them in one sentence if that is how you would say it aloud. A row of short sentences that each state one fact leaves the reader to work out how the facts belong together.

> "The export runs at midnight. It takes an hour. Orders placed during the export are not in it."
> → "The export runs at midnight and takes an hour, so orders placed in that hour appear in the next day's file."

**Connectives that are true.** *Therefore*, *however* and *because* make claims, so check each one. If sentence two does not follow from sentence one, a step is missing or the connective is wrong. *Additionally* and *furthermore* only say that more is coming.

**Weight at the end.** Open a sentence on what the reader already has and close on what is new. A sentence that ends on its source or a hedge spends its strongest place on its weakest part.

> "The pilot cut cost by 40%, according to finance's March figures."
> → "Finance's March figures show the pilot cut cost by 40%."

**Parallelism.** Parallel ideas take parallel grammar, and in a list every item is the same part of speech.

> "The service must: authenticate requests, rate limiting, and it should log failures."
> → "The service must authenticate requests, rate-limit them, and log failures."

**Word echoes.** The same distinctive word twice in a sentence is a stumble, as is an accidental rhyme. Cut one occurrence, and do not reach for a synonym, which implies a distinction that is not there. Key terms stay the same even when they echo.

## Clarity and precision

**Ambiguity.** If a sentence supports two readings, the reader picks one, sometimes the wrong one, and never tells you.

> "We will notify the team when the report is approved and the migration completes."
> → "Once the migration completes and the report is approved, we will notify the team."

**Orphan references.** *This*, *that*, *it* and *they* must point at one unmistakable noun. When they stand for a whole clause, add the noun: *this delay*, *this constraint*.

> "The service retries and the queue drains slowly. This causes duplicate charges."
> → "The retries cause duplicate charges."

**Misplaced modifiers.** A modifier attaches to whatever it sits next to, and an opening participle attaches to the subject that follows it.

> "We only reviewed the changes to the schema."
> → "We reviewed only the changes to the schema."

> "Running overnight, the report showed three failures."
> → "The overnight run produced three failures."

**Half comparisons.** *Faster*, *more reliable* and *better* need a second term the reader knows.

**Numbers that do not compare.** Numbers the reader must compare share a unit, a precision and a base, and sit next to each other. Round to what the decision needs, and when the comparison is the point, state it. A figure that follows by arithmetic from the stated ones is not an invented figure; any other new number is. Three or more numbers compared on two or more attributes go in a table.

> "Latency rose from 1,247 ms last quarter to 3.9 s after the change, affecting 18% of the 2,140 requests."
> → "After the change, latency rose from 1.2 s to 3.9 s, more than three times last quarter's figure. The rise affected 385 of 2,140 requests (18%)."

**Loose word choice.** Where a distinction carries weight, keep it: *may* is permission and *might* is possibility; *fewer* counts and *less* measures. Do not write *significant* for *large*, or *impact* where *effect* is meant.

## Concision

Concision removes what gives the reader nothing. It never removes the words that connect one idea to the next, or a part of the core meaning.

**Throat-clearing.** Openings that delay the sentence: *It should be noted that*, *It is important to understand that*, *As mentioned previously*, *Needless to say*, *In terms of*, *The fact that*, *What we found was that*, *It's worth noting*, *Notably*, *That said*, *Ultimately*, *At its core*. Start with the subject.

**Redundancy.** *Advance planning*, *end result*, *completely eliminate*, *currently ongoing*, *each and every*, *first and foremost*. One word survives.

**Buried lead.** A key idea surrounded by qualifications, provenance and asides gets missed. Move it to the front of its paragraph and drop what the reader did not ask for.

**Excess evidence.** Three examples where one carries it, or a restatement after the point is clear. Keep the strongest one and stop when the reader is convinced.

**Hedging.** *Somewhat*, *fairly*, *arguably*, *it seems*, *may potentially*. A hedge that says which cases it covers is honest (*under load above 200 TPS*). A hedge that only lowers confidence weakens the writer and tells the reader nothing, so say what would settle the claim.

**Filler intensifiers.** *Very*, *really*, *quite*, *actually*, *basically*, *essentially*, *truly*, *clearly*, *obviously*, *of course*. Most add nothing, and *clearly* and *obviously* often mark the spot where an argument is missing.

**Nominalization.** A verb buried inside a noun drags a weak verb and a preposition along with it. *Make a decision* is *decide*.

> "The implementation of the change resulted in a reduction in latency."
> → "The change reduced latency."

## Sentence structure

**Sentences that must be read twice.** There is no word limit outside procedure steps and warnings. A long sentence that runs in reading order is easy; a short one can still need a second look. When you have to reread one, look for one of the next three faults, then write it again in the order things happen.

**Subclause overload.** With more than two subordinate clauses the reader loses the main claim.

> "The batch service, which was originally designed for the legacy schema that predates the 2019 migration, cannot process the new format without changes to the parser, although a workaround exists."
> → "The batch service cannot process the new format, because its parser still expects the legacy schema. A workaround exists."

**Subject far from its verb.** The reader holds the subject in mind until the verb arrives, so move a long modifier after the verb or into its own sentence.

> "The migration, which the platform team scheduled after the vendor's audit closed and the second-wave budget was approved, starts on 3 November."
> → "The migration starts on 3 November. The platform team scheduled it after the vendor's audit closed and the second-wave budget was approved."

**Front-loaded openings.** A long clause before the subject delays the point: *Given the constraints described above, and in light of the timeline, the team will…*

**Passive voice.** The passive hides who acts, and in a design or a plan that is usually the point.

> "It was decided that the rollout would be deferred."
> → "The steering committee deferred the rollout."

The passive is right when the actor is unknown or does not matter: *the record is deleted after seven years*.

## Language quality

**Jargon and long words.** Terms the audience shares are precise and belong. Terms borrowed to sound expert do not, and neither do long words that mean the same as a short one; see the [swap table](#swap-table).

**Buzzwords and clichés.** *Leverage*, *holistic*, *robust*, *seamless*, *best-in-class*, *going forward*, *low-hanging fruit*, *move the needle*. Most are claims without evidence: *robust* and *seamless* need a number or a mechanism. Self-praise (*comprehensive*, *rigorous*, *best practice*) is a claim about the work that the work should make for itself.

**Tense.** Standing behaviour is in the present (*the service retries*), completed events in the past, planned work in the future or a modal. Drifting between them makes a plan read as a report.

**Pronouns.** Decide who *we* is and keep it. Use *they* for a singular person of unstated gender, and never infer pronouns from a name.

## Audience awareness

**Assumed agreement.** Writing that treats a contested position as settled loses a reader who does not share it. State the position, give the reason, and let the reader follow.

**Respect.** Do not explain what the audience knows, and do not skip what they do not. Where a reader's decision or work is criticised, address the substance and not the person.

## Tells of machine-drafted prose

None of these is a grammatical error, which is why the earlier passes leave them standing. A human notices them within two paragraphs, concludes that nobody wrote this, and discounts the rest. Removing them one by one does not make a text read well. When a passage shows several, write it again from the core meaning.

The numbers are stable IDs. Other skills cite them as *writing-editor tell N*. A removed tell leaves a gap, and a new tell takes the next free number. Numbers 6, 11, 13 to 18, 26 and 27 are retired; other entries here and in `SKILL.md` cover them.

### The five most common, with examples

**1. The rule of three, applied everywhere.** Three adjectives, three clauses, three bullets, whatever the subject actually has. Count the real points and use that number.

> "The design is clear, scalable, and maintainable."
> → "Each module owns one schema, so a change lands in one place."

**2. Not just X, but Y.** Also *It's not about X, it's about Y*, and *X, not Y* where nobody proposed Y. The frame promises a reversal and delivers emphasis.

> "This isn't just a migration — it's a re-architecture."
> → "The migration also replaces the scheduler."

**3. Heading echo.** The first sentence restates the heading in different words, and spends the most-read line in the section on nothing.

> "## Rollback is untested
> Rollback has not been tested end to end."
> → "## Rollback is untested
> The plan has been walked through on paper twice, but no one has run it against a restored database."

**4. A sentence that could be anywhere.** If it could appear unchanged in another project's documents, it says nothing about this one. Say what the reader can do or know, or cut it.

> "The query layer keeps SQL close at hand and easy to read."
> → "`.toSQL()` returns the exact string sent to the database."

**5. Clipped prose.** Dropped articles, verbless fragments, arrows, private abbreviations, and rows of short flat statements with nothing between them. It looks efficient, and the reader has to rebuild the sentences.

> "Parser rejects bad date → exit 2, no write."
> → "If a date is wrong, the parser rejects the file, exits with code 2, and writes nothing."

### The rest, one line each

**7. Sections padded to equal length.** An outline filled in, not an argument written. Let the section that matters run longer, and delete the one that exists for symmetry.

**8. A summary that adds nothing.** "In summary, the three factors above…" Keep a closing only when it states something new, such as who does what next.

**9. Emphasis inflation.** Bold on every third phrase, or em dashes as the only punctuation between clauses. Bold marks the one thing a skimmer must not miss.

**10. Inline-header lists.** A bold label and a colon that restate the line: "**Performance:** Performance improved…". Write it as prose. A bold lead-in that names the item and is followed by new detail is fine.

**12. Sweeping frames.** *In today's rapidly evolving landscape*, *As organizations increasingly…*, and closings about journeys and unlocking. Cut to the specific claim.

**19. Machine vocabulary.** *Delve*, *tapestry*, *pivotal*, *underscore*, *testament*, *intricate*, *crucial*, *vibrant*, *interplay*, *Additionally* to open a sentence. Use the plain word.

**20. Abstract metaphor nouns.** *Substrate*, *surface* (as in "API surface"), *primitive*, *harness*, *vector*, *wedge*, *locus*, *scaffolding*, *north star*, *flywheel*. They sound technical and name nothing. Use the real name of the thing.

**21. Mannered prose.** Aphorisms ("wire it or delete it"), fragments for effect, personified code ("the plan holds it"), figurative verbs ("rides along"). Say it literally.

**22. A fancy way to say "is".** *Serves as*, *stands as*, *boasts*, *features*. Write "is" or "has".

**23. A trailing -ing phrase.** "…, highlighting the need for…", "…, ensuring that…". Cut it, or make it a sentence with a subject and a source.

**24. A colon as a connector.** A colon belongs before a list, an example or a definition. Between two clauses, use the word that relates them, or a new sentence.

**25. False ranges.** "From X to Y" where X and Y sit on no real scale. List the items.

**28. Commentary on the text.** *Why this matters*, *Key takeaways*, *What this means for you*. A label tells the reader how to read. Put the consequence into the sentence that carries the fact, and leave the label out.

## Swap table

| Instead of | Write |
|---|---|
| utilize | use |
| facilitate | help, enable |
| commence, initiate | start, begin |
| demonstrate | show |
| approximately | about |
| methodology | method |
| functionality | features, *or what it does* |
| in the event that | if |
| prior to, in advance of | before |
| in order to | to |
| due to the fact that | because |
| a significant proportion of | most, *or the number* |
| has the ability to, is able to | can |
