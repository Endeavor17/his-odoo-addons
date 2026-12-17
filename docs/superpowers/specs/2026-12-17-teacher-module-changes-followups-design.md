# Teacher module changes: the points left after PR #161

PR #161 (spec `2026-12-17-teacher-module-changes-design.md`) shipped with eight minor points set aside
(ledger `.superpowers/sdd/2026-12-17-teacher-module-changes/progress.md`, "Final: minor (deferred)").
The user asked for all of them to be fixed, without being asked to choose: every call below is mine,
following the spec of PR #161 and the code as it is.

## Why
Each point is a place where the screens, the printed contract, the pay or a mail can disagree with what
the teacher really teaches after a change. None changes a rule of the spec; they finish it.

## Goals, one per point
1. **"Prepare a New Offer"** (after a contract is cancelled) copies the teacher's *current* teaching:
   the lines on the cancelled contracts and their amendments that are neither dropped nor replaced,
   accepted change lines included, FLP rows left out. Every offer whose lines were copied points to the
   new one, so the button shows once, not on each offer of the teacher.
2. **Wording.** The contract button "Send to the Teacher" becomes **"Ask for the Documents"**, the step
   log "Contract sent" becomes "Documents requested". The Drop reason's hint no longer says the teacher
   reads it (the teacher's mail names only the module). The old state "Contract Sent" keeps its name:
   only contracts of the old order hold it, and they were sent.
3. **Migration 19.0.1.6.0.** Contracts at Information Checked, Contract Sent, Documents in Progress or
   File Complete lose their pointer to a PDF printed under the old order (`pdf_id`): the teacher space
   no longer offers it, and the contract is printed again at "Generate". The files stay attached.
4. **FLP write-back.** A contract printed again because a FLP row joined it queues its kind for the
   FLP sheet, as "Generate" does. A key already queued or written with the same value is not queued again.
5. **Drop mail.** Sent like the offer mail: address = the application's email, else the person's;
   not tied to the line (the line has no mail thread); replies go to the officer. With no address,
   no mail, and the line's history says the teacher was not told.
6. **Contract totals.** The module list of the contract form sums the hours and amounts that count:
   planned for an open line, hours taught for a dropped one, nothing for a replaced one (the same
   figures as the printed contract and the planned amount). The annex 01 label follows the printed
   lines only.
7. **Rate of a replacing line.** A change line that replaces a line of the **same module** at the same
   rate domain starts from the replaced line's rate when that rate was an exception, with its reason
   ("Carried over from <offer>: <reason>"). Another module starts at the grid. Faculty Affairs still
   check the price and the teacher still accepts it.
8. **Edge cases.**
   - The teacher's answer on the public page runs in a savepoint: if the reprint (or anything) fails,
     nothing is recorded, the error is logged, and the page says the answer could not be recorded and
     to try again later or contact Faculty Affairs (en, fr, ar).
   - A change offer cannot be submitted or sent when every contract of the offer it changes is
     cancelled (message: prepare a new offer instead). A contract cannot be cancelled while a change
     offer for that teacher and semester waits for the teacher's answer (message: take it back first).
   - Tests for: sending a change offer whose replaced line's contract left the open window; a contract
     whose every line was dropped at 0 h still renders; the HTTP answer of a change offer that reprints.

## Non-goals
- Changes after signing, the renewal "next year" choice, the academics' form (other work).
- Renaming the stored state `sent`.

## Anti-goals
- Rewriting accepted offers or their rates; a carried rate is a starting point Faculty Affairs check.
- Losing a document: no attachment is deleted by the migration.

## Approaches
1. **Chosen: one branch, one PR, fixes in the shared code** (`_his_set_rates`, `_his_refresh_documents`,
   one teacher-email helper), test first for each point. Small diffs on code already reviewed.
2. One PR per point: eight merges and eight staging restarts for minor fixes. Rejected.
3. Leave the wording and test gaps for later: the user asked for every point. Rejected.

## Constraints
- Odoo 19, module `his_hr_academic`, version 19.0.1.6.0. English sources plus `fr.po` / `ar.po`, every
  new msgid with its `#:` reference.
- Through buttons and sudo as today; company rule and separation checks unchanged.
- Tests first, module run, full CI replay before the PR, rolled-back staging smoke after merge.
