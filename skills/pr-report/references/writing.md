# Writing for the person

This page covers everything the person reads: the report's title and summary, each point's title, text, finding,
question, answers and records, the skim reasons, the radar reasons, the checklist answers, the notes, the terms, the
reasons in `dropped`, and what you tell them in the conversation or on the page.

Write to help the person decide, never to show how much you saw. Explain it as you would out loud to a colleague who
has not read the change. They can read code, but they do not know this change, and their attention is what the
report saves.

## Seven rules

1. **Say first what it is about.** The report's title says what the change does, and its summary says what users can
   now do. A point's title states the finding. Its text says what the code does, its answer says what you found, and
   its question asks the one thing left for the person.
2. **Start with who does something, then the verb.** Write "The shop refunds the customer", not "Refund issuance
   depends on". Write whole sentences, titles included, never headline fragments.
3. **Use everyday words, and explain a thing before you name it.** Write "a flag the shop puts on an order that
   arrived late (`LATE_REFUND_DUE`)". A code name goes in backticks after the plain words, and only where the person
   needs it to find the code. File paths and line numbers belong in `proof`, not in the sentence. Keep code names
   out of titles and questions.
4. **Name the thing and state the finding.** Write the noun again rather than make the person look back for it: "the
   flag", not "that safeguard", and not "it" two sentences later. When you know the case, name it: "a guest who pays
   by bank transfer", not "some customers".
5. **Ask only what the person can answer without reading more code.** Ask one question about one thing. Each answer
   is about the matter itself, and its `record` says what follows from it.
6. **When a rule asks for a sentence, say what it means in this change.** The check asks for skim reasons, radar
   reasons, checklist answers and reasons for dropping a finding. Make each one tell the person something: what the
   lines do, and why they need no more than a skim. Do not repeat the measurement or the rule. When there is truly
   nothing more to say, say so in a few words, such as "These lines only import names."
7. **Cut what changes nothing for the person.** Keep real warnings. Keep each claim exactly as strong as it is.

Read each sentence aloud before you write it into the file. Rewrite any sentence you would have to repeat or explain.

## Habits that make a report dense

- A noun held open through several qualifications before anything happens to it. Split the sentence.
- A semicolon or a dash that carries the real point, where a full stop would do.
- A steady rhythm of "X, not Y". Keep a denial when it carries the information.
- A word that sends the person back to find its meaning, such as "that safeguard" or "meanwhile".
- Several facts in one sentence. Give one fact a sentence, and a number only where it changes what the person does.
- A closing line that sums up or reaches for a maxim.

## What plainer words must not lose

- **A denial is often the finding.** "The tests run against a fake courier, so they show the shop's side, not the
  courier's" stops the person from trusting the tests too far. Keep the second half.
- **Do not soften an absolute or harden a maybe.** "Never" does not become "rarely", and "can" does not become
  "does". "I could not find out" stays.
- **Do not turn a description into a claim.** "A new comment says only the customer changes the address here" is not
  "Only the customer changes the address here". Say what you checked: "I checked every caller."

## Examples

These come from a made-up parcel shop. Each pair is about the same finding.

- Opaque: "That check only runs after the first scan, so the case above slips through."
- Clear: "The shop weighs a parcel only when the courier first scans it. A parcel the courier never scans is never
  weighed, so the customer pays for the weight they typed in."

- Opaque: "Refund issuance now depends on `delivery.lateBy` being positive, where the old code refunded unconditionally
  on complaint."
- Clear: "The shop now refunds a customer only when the parcel arrived late. Before, it refunded every customer who
  complained."

- Opaque: "The remaining lines thread the quote through the controller into the response; a point covers what is
  persisted meanwhile."
- Clear: "The other lines only pass the price quote back to the checkout page. What the shop saves while the customer
  decides is a point of its own."

- Opaque: "Imports of the new error, the weight table and the quote shape."
- Clear: "These lines only import the new error, the weight table and the shape of a price quote."

- Opaque: "Courier holds are supported end to end, but only the courier double exercises them"
- Clear: "The courier's documentation allows a held parcel, and the tests try it only against a fake courier"

- Opaque, as a radar reason: "Reach is medium, as measured."
- Clear: "The checkout page and the courier service must go out together, or the page shows prices the service no
  longer gives."

- Opaque: "Is the fallback to the default carrier's SLA acceptable on the courier-timeout path?"
- Clear: "When the courier does not answer, should the shop still promise next-day delivery?"
