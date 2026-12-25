# Teacher space, part 1

Requested by the user on 2026-12-25. Choices taken without asking, as told; each one is listed with its reason.
Design reviewed before building (section 9).

## 1. Intent
A teacher should never have to call HIS to know where they stand. Teachers use phones, read Arabic, and many are not at
ease with computers. Two pages change: the teacher space (`/my/teaching`) and the renewal form
(`/my/teaching/renewal/<id>`).

**Goals**: the way to the next contract, no empty box, a shorter form, somebody to contact, a mail that confirms the answer.

**Not in this part**: attestation request button, payments view, timetable, grades, staff screens other than the contact
settings, production.

**It would be a failure if**: the page promised something HIS has not decided, an answer were lost, the 125-cell sheet row
or a stored answer changed for the same choices, the application form for new teachers broke, or a contact appeared that
nobody typed in the settings.

**Constraints**: no name, phone or address in this public repository; access rules unchanged; source in English with
`fr.po` and `ar.po`; sharp corners, HIS navy and teal; everything works without JavaScript.

## 2. Approaches
1. **Chosen: server-rendered pages, CSS and `<details>` for what opens and closes, one small script for the module list.**
   Works at once on a slow phone and without JavaScript. The rule "Campus+ questions after a yes" already works this way.
2. A step-by-step wizard in JavaScript: nicer on a phone, but an answer half typed lives in the browser, it does not work
   without JavaScript, and Odoo's scripts take about 5 s on 3G. Rejected.
3. Server round trips (choose the department, press Next, get the modules): works everywhere, but one more page to load and
   a half answer to keep somewhere. Rejected.

## 3. What happens next
A card on `/my/teaching`, and on the renewal page once an answer exists. Five steps: **Your answer, HIS decision, Teaching
offer, Contract, Signature**. Each step is done, current ("You are here") or to come; one sentence explains the current one.

`his.acad.renewal._his_next_step()` returns `{"steps": [(key, mark)], "note": key}`, computed from the real records, nothing
stored. **Offers and contracts are looked at first, the renewal's own state after**: an offer or an FLP contract can exist while
the renewal still waits, and the card must not contradict the page around it.

What is looked at, for the same teacher and the next semester: *contracts* = every contract or amendment not cancelled; *offer* =
the one waiting for an answer, else the newest, among sheets that are neither FLP rows nor change offers nor replaced by a new
offer. As long as HIS has not decided to continue, a contract file that comes from the FLP sheet and that the teacher cannot see yet
does not count: nobody decided anything. *Live* = a contract, an offer waiting, or an accepted offer whose contract is not made yet.

In this order:

| Real state | Current step | Sentence (note) |
|---|---|---|
| offer waiting | offer | Your offer waits for your answer |
| a contract, before `generated` | contract | HIS is preparing your contract |
| a contract `generated`, `convened` | signature | The contract is signed by hand, on paper, at HIS |
| signed by the teacher, or `signing` | signature | You have signed; HIS still has to sign |
| every contract `signed` or later | all done | Your contract is signed |
| offer accepted, no contract yet | contract | HIS is preparing your contract |
| `ended`, `collected`, `archived` | no steps | You will not teach at HIS in <semester>; the space stays open for your documents |
| `form_sent`, form open | answer | Answer the form (the deadline is the teacher's own) |
| `form_sent`, form closed | no steps | The form is closed and HIS has no answer from you |
| `answered`, yes | decision | HIS is studying your answer. You will receive an e-mail |
| decided, contracts exist and all are cancelled, no newer offer | no steps | Your contract was cancelled; contact HIS |
| decided, offer `declined` | no steps | You declined the offer |
| decided, otherwise | offer | HIS is preparing your teaching offer |

After a **no**, never any step, and the sentence is, in this order: the offer waits for your answer (one waits); HIS has confirmed
that you will teach in <semester> (live, or decided to continue); you will not teach (ended); your contract was cancelled; you declined
the offer; else "you answered that you do not wish to continue".

"Your answer" is done when there is one, else "No answer yet". "HIS decision" is done as soon as an offer or a contract is reached.

Choices:
- **C1. A "no" never shows the steps**, even when HIS and the teacher later agree to continue (the programme head may decide
  so). Reason: the rule was given without exception.
- **C2. No date**, except the teacher's own deadline to answer.
- **C3. Several contracts: the least advanced counts**, amendments included. Reason: never say "signed" while one waits.
- **C4. What waits for the teacher** (an offer, a change offer, a document) is said in one extra line that points to "To do", only
  when "To do" really holds an offer or a document.
- **C5. A step that did not happen is not marked done**: decided without an answer, step 1 reads "No answer yet"; a teacher
  with FLP courses only never received an offer, so that step is left out.
- **C6. The latest renewal only** gets the card, with its button once there is an answer: "Change my answer" while the form is
  open (also after a "no"), else "View my answer". Older ones are listed under "Earlier answers" with their link. The card also goes there once the
  teacher has an offer sent or accepted for a later semester: "you will not teach" would otherwise stay for ever.
- **C7. An offer in preparation is announced**, without its content: the teacher already knows by mail that HIS continues.
- **C8. A teacher without any renewal** (a new hire) has no card: the path starts with the renewal form.

## 4. Empty boxes
Contracts, attestations, file and teaching sheets are drawn only when they contain something. When none does, one sentence says
what to expect: contracts, documents and teaching sheets will appear here when they are ready. Not after a "no", an end or any
card without steps (it would promise a contract), nor for an account without a teaching file. "To do" stays first.

## 5. Shorter renewal form
- **Yes opens the rest.** Department, modules, availability, hours and Campus+ show only after "Yes" (CSS `:has`, like the
  Campus+ questions). Before any answer the form is short too. *C9*: asked for "No" only; hiding until "Yes" is the same
  rule as Campus+ and shorter for everybody. A browser without `:has` shows everything, as today.
- **Nothing hidden may block sending.** No field of the hidden part is `required`; the weekly hours become a text box with the
  number keypad (`inputmode="numeric"`), because a browser refuses to send a hidden number box holding 50. The server
  already checks 1 to 40.
- **Modules of the chosen department.** A small static script (`static/src/js/renewal_form.js`, loaded directly with the module
  version in its address, not in Odoo's bundle that arrives late on 3G) keeps in each list only the department's modules
  (option groups are taken out of the page and put back: iPhones ignore hidden options), and shows the lists once a department
  is chosen. Without the script: every module, grouped by department, as today.
  - *C10*: a module of another department already in a saved or returned answer stays listed: nothing is changed silently.
    Only when the teacher changes the department are the choices outside it emptied, with the four answers under them (they
    would stick to the next module), and a visible line says so.
  - *C11*: a department without any module lists them all, or its teachers could not answer (one exists today).
  - *C12*: the Campus+ list is not filtered: a department may have no online module, and "yes" to Campus+ requires one.
  - The filter runs again on `pageshow`: a browser may restore the department after Back.
- **Choices 2 and 3** are closed `<details>` ("Add a second choice", "Add a third choice"), open when they, or a later one,
  hold something. Renewal form only: the application form keeps its three choices visible.
- **Home university.** New field `his_acad_university_id` on `his.person` (no screen: staff screens do not change in this
  part; a private script loads it; readable by whoever reads persons already). *C13*, first source that has one: the teacher's
  last answered renewal, their latest application, the person's field. The teacher's own word comes before HIS's record. An
  archived university is skipped. The contract's "home university" is not used: it is free text for the printed contract, and
  would arrive as "not in the list".
- **Nothing typed is lost after an error.** Today a choice whose module was forgotten loses its four answers and moves up; a
  weekly-hours text that is not a number becomes 0. The error page now gets its own copy of the answers, with every rank
  (classroom and Campus+) and the hours as typed. The values checked and stored are built as today.
- The comment box gets `maxlength="2000"`: the server already cuts there, silently.
- *C14*: a "no" keeps storing the half-days as it does today (the row does not show them): stored answers must not change.

## 6. Contact box
Four settings, administrators only (Settings > General Settings, "Teacher Space Contact"): name, phone, WhatsApp, e-mail. Stored as
system parameters `his_hr_academic.contact_*`, empty at installation. The fields are named `his_teacher_contact_*`: HR Admin may change
every setting whose name starts with `his_hr_`. *C15*: one contact for the whole group, because only HIS
employs teachers; not in the HR Files settings, which HR Admin may also change.

- Shown at the bottom of every page of the space: `/my/teaching`, the renewal form, and the account pages of a teacher
  (`/my/home`, details, security). Never to a student, who reaches `/my/teaching` from the site's footer, nor to staff outside the
  teaching pages.
- An empty field shows nothing; four empty fields show no box.
- Phone opens the dialler, e-mail the mail program, WhatsApp `https://wa.me/<number>`. WhatsApp wants the
  international number: `0…` becomes `213…`, `+`, `00` and the `(0)` of `+213 (0)5…` are removed.
- *C16*: not on the offer page (a personal link that works without login). Easy to add later.

## 7. Confirmation mail
New template `mail_template_acad_renewal_received`: we received your answer for <semester> (yes or no), you can change it until
<deadline>, HIS will come back to you. A link to the space.

- *C17*: "you can change it until <deadline>" is followed by "as long as HIS has not decided yet" on the page (the mail had it
  too; the user found it redundant there on 2026-12-25 and it was removed):
  the programme head may decide before the deadline, and the form then closes.
- **Queued**, in the teacher's language, like the other renewal mails; the mail queue is woken, or it would wait up to an hour.
  Built in a savepoint: a failure is logged and the answer stays. A database conflict is let through, Odoo replays the
  request (same as the offer page).
- **C18. The teacher changes the answer**: a new mail each time something really changed, that is when what the form shows
  (`_his_survey_values()`) differs before and after. The same answer sent twice sends one mail. Reason: the last mail always
  tells what HIS holds.
- **C19. Faculty Affairs fill in the form**: the teacher gets the mail too, with "Faculty Affairs recorded this answer for
  you". Reason: it is the teacher's answer; they can check it and correct it. An officer who answers their own form is a
  teacher like the others (mail and decision log).
- **C20. No address on file**: no mail, nothing else changes.
- **C21. Sender**: the company of the teacher's employee record, else the current one. This is the template's own sender, so the
  one set on production wins. When the sender comes out empty, no mail and a line in the log: Odoo would otherwise send it in the teacher's own name. On production the private script sets sender and
  reply address, as for the 15 others.

## 8. Tests
Python and HTTP tests per rule above, seen failing first: every row of the table in section 3; no steps after a "no"; empty boxes;
prefill order; retained answers after an error; contact box per page and per kind of user; mail once, again on a change, for
Faculty Affairs, without address, with a broken template, in the teacher's language; the sheet row unchanged; the application form
(personal link and `/jobs`) still posting. By eye in Chrome: Arabic at 320, 360 and 412 px and on a computer, French, English,
with and without JavaScript, script and hidden fields included.

## 9. Review
Reviewed by Fable 5.2 (high effort) on 2026-12-25, against the code. Verdict: sound approach, nine points to fix first. All 18
findings are settled above. Taken as proposed: offers and contracts before the renewal's state, amendments and change offers, FLP
rows, no promise after a "no", the "Change my answer" button, "as long as HIS has not decided", settings names, a separate copy
for the error page, the four behaviours of the script, what "changed" means, database conflicts, missing sender, officers who
teach, wording for staff who teach, step 1 without an answer, script version, comment length. Taken differently: finding 17,
application before the person's field without comparing dates, and the contract's free text left out (reason in section 5).

The plan was then reviewed by Opus 5.6 (reviewer named by the user on 2026-12-25). It corrected the sentences after a "no", the sender
rule, the marks of the first two steps and the cancelled FLP contract; these are in the text above.

The finished code was reviewed by Opus 5.6: the two rules above (students on `/my/teaching`, contract files nobody decided) come
from that review, with smaller fixes.
