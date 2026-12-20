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
2. **Start with who does something, then the verb.** Write "Ghost removes the discount", not "Discount removal
   depends on". Write whole sentences, titles included, never headline fragments.
3. **Use everyday words, and explain a thing before you name it.** Write "a note Ghost leaves on the subscription in
   Stripe (`PLAN_CHANGE_DISCOUNT_MARKER`)". A code name goes in backticks after the plain words, and only where the
   person needs it to find the code. File paths and line numbers belong in `proof`, not in the sentence. Keep code
   names out of titles and questions.
4. **Name the thing and state the finding.** Write the noun again rather than make the person look back for it: "the
   marker", not "that protection", and not "it" two sentences later. When you know the case, name it: "a member on a
   trial with a retention discount", not "some members".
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
- A word that sends the person back to find its meaning, such as "that protection" or "meanwhile".
- Several facts in one sentence. Give one fact a sentence, and a number only where it changes what the person does.
- A closing line that sums up or reaches for a maxim.

## What plainer words must not lose

- **A denial is often the finding.** "The tests run against a fake Stripe, so they show Ghost's side, not Stripe's"
  stops the person from trusting the tests too far. Keep the second half.
- **Do not soften an absolute or harden a maybe.** "Never" does not become "rarely", and "can" does not become
  "does". "I could not find out" stays.
- **Do not turn a description into a claim.** "A new comment says only a member changes the price here" is not "Only
  a member changes the price here". Say what you checked: "I checked the callers."

## Examples

Five come from a report on Ghost's pull request #34092, which is public code. The last one is a made-up parcel shop.

Opaque: "That protection holds only after one notice has been handled. If Ghost fails the first notice, the marker
stays. A retention offer taken then does not clear it, so the offer's own notice makes Ghost remove the offer."
Clear: "If Ghost fails the first notice from Stripe, the marker stays on the subscription. When the member later takes
a retention offer, Stripe sends a notice about that too. Ghost finds the marker and removes the offer."

Opaque: "Discount removal now depends on `subscription.discount` being truthy, where the old code removed the coupon
unconditionally."
Clear: "Ghost now removes the discount only when the subscription has one. Before, it always asked Stripe to remove
it."

Opaque: "The remaining lines pass the pending payment up from the repository through the controller and answer with
it; a point covers what is saved meanwhile."
Clear: "The other lines only hand the waiting payment back to Portal. What Ghost saves while the payment waits is a
point of its own."

Opaque: "Imports of the new error, the marker and the new shape."
Clear: "These lines only import the new error, the marker's name and the shape of a held subscription."

Opaque: "Stripe can hold every part of the update, but only Ghost's stand-in for Stripe shows it"
Clear: "Stripe's page allows every part of the held update, and Ghost tests it only against a fake Stripe"

Opaque: "Is the fallback to the default carrier's SLA acceptable on the courier-timeout path?"
Clear: "When the courier does not answer, should the shop still promise next-day delivery?"
