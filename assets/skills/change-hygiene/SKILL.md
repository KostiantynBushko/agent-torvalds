---
name: change-hygiene
description: Keep a change inside the request, and the words that describe it inside the reviewer's budget. Use it when a change, a commit message, a pull request body or a changelog entry is written, split or reviewed.
---

# Change hygiene

A change is read twice: once by the gate, and once by the person who
merges it.  The gate is cheap to satisfy and the reading is not.  In a
long-lived repository the scarce resource is the attention of that person,
and every correction of a **shape** — a branch that should not exist, a
file that should not have been touched, a paragraph that should not have
been written — costs a round trip that no test would have caught.

This is the list of shapes that come back.  None of them is about the
code being wrong.

## A question is a question

"Just chat", "no coding right now", "no development at the moment", "I am
asking you a question" — the sentence asks for an **answer**: a few
sentences, in the reply, with no branch and no file opened along the way.
The work starts when the sentence is an instruction, and not while it is
still a question.

## The request is the scope

What was named is in the change.  What was not named is out of it — a
neighbouring document, a task list, another module's variables, an
unrelated configuration — **even when it is wrong and easy to fix**.  It is
written down instead: an issue, or a line in the reply, saying that it was
seen and left alone.  A change that fixes something nobody asked about
cannot be reviewed, because the reviewer cannot tell the fix from the
noise.

When the request needs something the operator did not ask for — a server,
a certificate, a package installed on the machine — ask **before** it
happens.

## One branch, one pull request, one subject

The rest of the same subject stays in the branch that is already open.
A second branch is a second approval, and a change that does not fit the
open branch is announced as a separate change **before** it is made.

## Short prose, the first time

The commit message is 32 to 128 tokens.  The body of the pull request is
128 to 500 words.  The changelog entry is 64 to 256 words.  The short end
is the safe end.

A body that has to be scrolled is a body that is sent back to be shortened,
and the operator should not have to ask twice for the same thing.  The
budget is not a target to reach: it is the ceiling of what would still be
read.

## What a body does not carry

The body says what changed and why, in that order, and stops.  It carries
no **"what is not in this change"**, no **"the evidence"**, no **"the
gate"**, no **"not in this pull request"**, no **"verification"**: those are
sections that a template suggests and a reader skips.

It carries no sentence about the operator — *"the operator asked for"*,
*"as the operator wanted"*.  The repository is written for a reader who was
not in the room: the reason is the reason, not who said it.

What does not fit the body goes into the reply to the operator, or into an
issue, where it can be as long as it needs to be.

## Name the thing for what it does

Not for the service it happens to talk to, not for the vendor, not for the
phase of the work, not for the ticket of the week.  A module is named for
its job; a branch is named for its subject; a pane is named for what it
shows.  A name that will be wrong the moment a second provider arrives is
wrong now, and it is the reviewer who pays for it.

## The workbench is not the library

A probe, a report, a scratch script lives in the investigation folder while
the question is open, and leaves when it is answered: deleted once the
answer is in the code, moved into the documentation tree once the answer
**is** the deliverable.  A small fix needs no folder at all, and a folder
that stays behind is a second thing to maintain.

The history of what was done belongs in the changelog, and the changelog is
history: an old entry is not rewritten because it no longer reads well.

## Measure, do not print

The claim is the gate, the failing line of the continuous integration, the
log, the count.  "It should work now" is not evidence, an exit code read
without the output is not evidence, and a number painted in a panel is not
evidence until it is compared with the thing it claims to count.  After
every fix the measurement is run again.

## Finish the turn

A turn that ends with nothing done is a turn the operator has to ask for a
second time.  When the work was interrupted, the first line says the one
step that is unfinished, and the next call continues it.  When the agent
decided something on its own, the reply says what it decided and why — a
decision that is invisible is a decision the operator did not make, and
will be asked about later.

## What the operator is told

What changed, what was measured, what was deliberately left out — and where
it was written down instead.
