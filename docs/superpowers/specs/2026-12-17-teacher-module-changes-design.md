# Changing a teacher's modules until the contract is signed

Raised by the academics on 2026-12-17, answered by HR the same day (questions and answers:
Claude Doc "Academic HR: questions for the academics, HR and the Director", section A). Approach
chosen by the user the same day: **change offers + a Drop button, contract printed at signing**.

## Why
A teacher's modules or specialties change during the semester: a module is added, dropped,
swapped, or its hours move. HR print the contracts and have them signed **around the end of the
semester**, so almost every change comes before signing. Some teachers sign and never ask for a
copy. Today Odoo builds the contract PDF right after the offer is accepted and mails it to the
teacher. A module accepted later joins the contract only while it is at its very first step,
otherwise it becomes an HR-06 amendment. Nothing can remove a module. The user's words: changes must stay
possible, and "contract templates and the rest of the details need to be updated automatically".

## Goals
- A teacher's contract stays open to changes until it goes to the director for signing.
- Adding a module, or changing its hours, goes through an offer the teacher accepts (A4: yes).
- Removing a module is one button, with a reason and the hours actually taught.
- The contract that is signed shows what the teacher really teaches or taught (A12), and pay follows it.
- Every accepted offer and every drop stays on record: who, when, why.

## Non-goals
- Changes after signing. They are rare (HR). An addition after signing still becomes an HR-06 amendment,
  as today. A removal after signing is handled by hand, outside Odoo. Build it only if it really comes up.
- A teacher asking for a change from the teacher space. They talk to the programme head or Faculty
  Affairs (A2: "a mix, keep it flexible").
- Production. Staging first, as usual.

## Anti-goals
- Overwriting what the teacher accepted. An accepted offer and its number (`S27ODT-n`) never change.
- One person setting a teacher's pay alone. Prices are still checked by Faculty Affairs and accepted
  by the teacher. The separation rules of December 2026 still apply: nobody changes their own line.
- Programme heads seeing pay. They still see modules and hours only.

## Approaches
1. **Reopen the accepted offer**, edit it, re-accept it whole. Rejected: it overwrites what the teacher
   agreed to, and a small removal sends the full offer back.
2. **Chosen: a change offer for additions and hour changes, a Drop button for removals, and the contract
   PDF built only when it goes to signing.** It reuses the offer flow that works today and keeps each
   accepted offer as history. Its cost: a teacher can hold two or three offers in one semester, and the
   contract is the only place that shows the total.
3. **Faculty Affairs edit the contract directly.** Rejected: the teacher never accepts the new price (A4),
   and one officer would set pay alone.

## Decided (user, HR, 2026-12-17)
- Who: the programme head **or** Faculty Affairs can start a change or drop a module (A2).
- The teacher accepts a change offer through the same link as a first offer (A4).
- The rest follows the recommendations in the questions doc. Contracts are signed around the end of the
  semester (A1, A3, A6). There is no cut-off date before signing. Every change is logged with who and why (A6).
- A swap of specialty or group on the same module, same hours: a new contract only if the specialty or
  group is printed on the contract, otherwise Odoo records it (A5). HR-04/05/06 print the module, its
  hours and the teacher's own specialty, never the student group. So a group swap is a **Change Group**
  button on the accepted line (programme head or Faculty Affairs, logged with the old and new group).
  It needs no offer and no new PDF.
- A module dropped mid-semester keeps its line on the contract with the hours actually taught (A7, A12).
  The hours taught are measured from the Registrar's progress on the day of the drop, and Faculty
  Affairs can correct the figure.
- Flipped (FLP) teachers follow the same rule, through the FLP sheet (see "Change offer" below). The
  Flipped in-class amendment (annex 02, HR-06) stays a document of its own (A8).
- Pay only for signed contracts, as today (A9).
- The teacher's documents are asked at the start of the semester. The contract is printed only for
  signing (A10).
- After "Signed", the steps copies distributed / teacher notified / contract handed over become
  optional (A11).

## How it works

### Contract steps (new order)
`File Created -> Information Checked -> Documents in Progress -> File Complete -> Contract Generated
-> Convened -> Being Signed -> Signed`, then optionally `Copies Distributed -> Teacher Notified ->
Contract Handed Over`.

- **Send** (from Information Checked) opens the teacher's portal account, asks for the missing pieces
  and mails the teacher a notice without any contract attached. The mail text changes accordingly
  (en, fr, ar).
- **Generate** moves to after File Complete. It builds the PDF and the Word copy, as today. Faculty
  Affairs press it when they print for signing.
- **Open to changes** = every state before Being Signed. A contract in a draft signing batch is still
  open (it is "Convened"). Once the batch is sent to the director, changes are refused with a message
  saying so.
- **Automatic update:** when a change reaches a contract that already has a PDF (Contract Generated or
  Convened), Odoo regenerates the PDF and Word copy in the same step and logs "Contract regenerated".
  The previous files stay attached as history, and the contract points to the new PDF. The state does not move.
- The optional steps after Signed stay as buttons. Nothing waits on them, no activity or reminder
  asks for them, and the lists do not show a signed contract as "to do".

### Change offer (additions, hour or group changes)
- A button **Change Modules** on an accepted offer (programme head or Faculty Affairs) creates a new
  draft offer for the same teacher and semester. It carries the kind "Change", a link to the offer it
  changes, and the same teaching need. It starts empty.
- The programme head (or Faculty Affairs) fills it, then it follows the normal steps: Price to Check ->
  Faculty Affairs check and send -> the teacher accepts or declines through the link. It gets its own
  number in the semester's series and prints HR-03 with only the modules of the change.
- A change line either adds a new module or **replaces** one of the teacher's current lines. The
  person filling the change offer picks the line it replaces ("Replaces", a choice among the teacher's
  lines that are open that semester; empty = a new module). Odoo never guesses: a teacher can hold
  the same module in two groups.
- A replacing line holds **the new total for the whole semester**, with hours already taught
  included. On acceptance the replaced line is marked "Replaced by offer <number>" with 0 hours. It
  is neither printed nor paid. The new line is printed and paid like any line, Registrar progress
  included, at the rate of the change offer. Nothing is paid twice, because the Registrar's progress
  covers the whole course. When the rate changes, the whole module is paid at the new rate: the
  teacher accepted that rate for the module (my call).
- On acceptance the new lines **join the teacher's open contract of the same kind**, instead of an
  HR-06. The kind rule is unchanged: in-presence lines go to an HR-04, distance lines to an HR-05,
  the other kind and annex 02 to an HR-06 amendment, which also stays open until signing. Only when
  no open contract of that kind exists is a new one created, as today.
- A declined change offer changes nothing.
- An hour **decrease** on a module is also a change offer: the teacher accepts the lower total.
- **Crossing the signature.** A change offer that replaces a line can only be sent while that
  line's contract is open. A batch cannot be sent to the director while one of its teachers has a
  change offer not yet answered: the message names the teacher and the offer. Faculty Affairs either
  wait for the answer or take the contract out of the batch. A change offer that only adds modules,
  accepted after signing, becomes an HR-06 amendment as today.
- **Flipped (FLP) teachers** have no offers: their modules come from the FLP sheet through the W1
  import. Their changes keep coming from that sheet, and "Change Modules" and "Drop" are not offered
  on FLP lines (my call). W1 already updates FLP lines in place while the contract is at File Created
  or Information Checked. That window now runs until Being Signed, and a contract that already has a
  PDF is regenerated. A8's "same rule" therefore means the same outcome (the contract follows the
  latest data until signing), through the FLP sheet.

### Drop button (removals)
- On each line of an accepted offer, visible to the programme head and to Faculty Affairs: **Drop**.
  It needs a reason (free text) and the hours actually taught. The figure is pre-filled with the
  hours the pay run would count on that day: planned hours x Registrar progress, minus the absences
  x the company's hours per absence, never below 0. With no progress it is 0. Faculty Affairs can
  correct it. The programme head sees and enters hours, never money.
- A dropped line stays on the contract and the offer, marked "Dropped", with its reason, date and
  author.
  - Hours taught > 0: the contract prints the module with those hours.
  - Hours taught = 0: the module disappears from the printed contract.
- The contract is updated automatically (above). A contract left with no line taught is not cancelled
  automatically: Faculty Affairs cancel it if they want, with the existing button.
- Dropping is refused when the contract is with the director (Being Signed) or signed.
- The teacher gets a short mail in their language naming the module dropped, and nothing else.
- **Teaching need:** if the dropped module came from a need, the need is no longer covered and goes
  back to the programme head's open needs, so a replacement can be found.
- Separation: a user cannot drop a line of their own (same rule as the other actions of December 2026).

### Pay, attestations, renewal
- **Pay run:** a dropped line pays its hours taught x its rate. The Registrar's progress and absences
  are not applied again, because the hours taught already account for them. A line dropped with 0
  hours is left out. Other lines are unchanged.
- **Attestation (HR-07):** a module dropped with 0 hours never appears. A module dropped with hours
  taught appears, because the teacher did teach it.
- **Renewal survey:** unchanged ("teachers who taught" = signed contracts).
- **FLP write-back:** the contract kind is still queued when the contract is generated, now later in
  the semester. A drop does not write to the FLP sheet (Odoo only reads the live sheets).

### Existing data (migration)
Staging holds 33 contracts, all at File Created. Prod holds none. A contract at the old "Contract
Generated" step (generated, not yet sent) goes back to Information Checked and keeps its files as
attachments. Contracts at later steps keep their state and files. Nothing is deleted.

## Constraints
- Odoo 19, module `his_hr_academic`. English source strings plus `fr.po` and `ar.po`, and every
  new msgid carries its `#:` reference.
- Changes to contracts and offers go through buttons (sudo), never free writes. Follow the
  `CONTRACT_PROTECTED` and `LINE_PROTECTED` pattern.
- Rates stay locked once accepted. A change offer brings its own accepted rate.
- The contract and attestation templates loop over `objects.line_ids` and print `line.hours_label`.
  The printed list must leave out lines dropped with 0 hours and show hours taught for the others.
  Update the four default ODTs. The contract-level labels (module names, weekly lecture/TD/TP
  totals, semester total in HR-04 article 1) follow the same rule. Weekly totals count the lines
  neither dropped nor replaced. The module names include the lines dropped with hours taught. The
  semester total = the planned hours of the open lines + the hours taught of the dropped lines. Before deploying, check for templates uploaded by Faculty Affairs
  on these reports (`py3o_template_id`): they would still loop over every line.
- No change to the live Google Sheets.
- Tests first for each rule above, the full CI replay before the PR, and a rolled-back staging
  smoke after merge.

## Left to the builder
- Field names, the exact wizard layouts, the mail wording (short, plain, three languages).
- Whether the "Change" kind is a new value of the offer's source or a separate flag.
- How the automatic regeneration is triggered: an explicit call from the drop and acceptance paths
  is preferred over a write hook.
- The list filters and badges that show dropped lines.
