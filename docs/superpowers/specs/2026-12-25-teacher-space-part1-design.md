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

`his.acad.renewal._his_next_step()` returns `(step, note)`, computed from the real records, nothing stored:

| Real state | Step | Sentence (note) |
|---|---|---|
| `form_sent`, form open | answer | Answer the form (the deadline is the teacher's own) |
| `form_sent`, form closed | none | The form is closed and HIS has no answer from you |
| `answered`, yes | decision | HIS is studying your answer. You will receive an e-mail |
| any open state, **no** | none | You answered that you do not wish to continue |
| `ended`, `collected`, `archived` | none | The collaboration ends; the space stays open for the documents |
| `continue`/`assigned`, offer not sent | offer | HIS is preparing your teaching offer |
| offer `sent` | offer | Your offer waits for your answer, in "To do" |
| offer `declined` | none | You declined the offer |
| offer `accepted`, no contract, or contract before `generated` | contract | HIS is preparing your contract; a document to send is in "To do" |
| contract `generated`, `convened` | signature | The contract is signed by hand, on paper, at HIS |
| signed by the teacher, or `signing` | signature | You have signed; HIS still has to sign |
| contract `signed` or later | all done | Your contract is signed |
| every contract `cancelled` | none | Your contract was cancelled; contact HIS |

"None" = the five steps are not drawn at all, only the sentence.

Choices:
- **C1. A "no" never shows the steps**, even when HIS and the teacher later agree to continue (the programme head may decide
  so). In that rare case the sentence says that HIS confirmed the teaching. Reason: the rule was given without exception,
  and "you said no" would be false by then.
- **C2. No date**, except the teacher's own deadline to answer.
- **C3. Which offer**: the renewal's teaching sheet, followed through "New Offer" (`replaced_by_id`); without one, the newest
  offer of the same teacher for the next semester (not a change offer). Reason: an offer can also come from a teaching need
  or from the FLP sheet.
- **C4. Which contract**: of the offer's contracts not cancelled, the least advanced. Reason: never say "signed" while one
  still waits.
- **C5. The latest renewal only** gets the card; older ones become a short list, "Earlier answers", with their link.
- **C6. A draft offer is said to be "in preparation"**, without its content: the teacher was already told by mail that HIS
  continues.

## 4. Empty boxes
Contracts, attestations, file and teaching sheets are drawn only when they contain something. When none does, one sentence says
what to expect: contracts, documents and teaching sheets will appear here when they are ready. "To do" stays first.

## 5. Shorter renewal form
- **Yes opens the rest.** Department, modules, availability, hours and Campus+ show only after "Yes" (CSS `:has`, like the
  Campus+ questions). Before any answer the form is short too. *C7*: asked for "No" only; hiding until "Yes" is the same
  rule as Campus+ and shorter for everybody. A browser without `:has` shows everything, as today.
- **Nothing hidden may block sending.** No field of the hidden part is `required`; the weekly hours become a text box with the
  number keypad (`inputmode="numeric"`), because a browser refuses to send a hidden number box holding 50. The server
  already checks 1 to 40.
- **Modules of the chosen department.** A small static script (`static/src/js/renewal_form.js`, loaded directly, not in Odoo's
  bundle that arrives late on 3G) keeps in each list only the department's modules, and shows the lists once a department is
  chosen. Without the script: every module, grouped by department, as today. *C8*: a module of another department already in
  a saved or returned answer stays listed: the answer is never changed silently. When the teacher changes the
  department, choices of the former one are emptied. *C9*: a department without any module lists them all, or its
  teachers could not answer. *C10*: the Campus+ list is not filtered: online modules exist in a few departments only, and
  "yes" to Campus+ requires one.
- **Choices 2 and 3** are closed `<details>` ("Add a second choice", "Add a third choice"), open when they, or a later one,
  hold something. Renewal form only: the application form keeps its three choices visible.
- **Home university.** New field `his_acad_university_id` on `his.person` (no screen: staff screens do not change in this
  part; a private script loads it). *C11*, order: the teacher's last answered renewal (list or free text), then the person's
  field, then the latest application, as today. The teacher's own latest word wins. An archived university is not prefilled.
- **Nothing typed is lost after an error.** Today a choice whose module was forgotten loses its four answers and moves up; a
  weekly-hours text that is not a number becomes 0. The page shown after an error now takes every rank and the hours as typed.
  What is stored does not change.
- *C12*: a "no" keeps storing the half-days as it does today (the row does not show them): stored answers must not change.

## 6. Contact box
Four settings, administrators only (Settings > General Settings, "Teacher Space Contact"): name, phone, WhatsApp, e-mail. Stored as
system parameters `his_hr_academic.contact_*`, empty at installation. *C13*: one contact for the whole group, because only HIS
employs teachers; not in the HR Files settings, which HR Admin may also change.

- Shown at the bottom of every page of the space: `/my/teaching`, the renewal form, and the account pages of a teacher
  (`/my/home`, details, security). Never to a student or to staff outside the teaching pages.
- An empty field shows nothing; four empty fields show no box.
- Phone opens the dialler, e-mail the mail program, WhatsApp `https://wa.me/<number>`. WhatsApp wants the
  international number: `0…` becomes `213…`, `+` and `00` are removed.
- *C14*: not on the offer page (a personal link that works without login). Easy to add later.

## 7. Confirmation mail
New template `mail_template_acad_renewal_received`: we received your answer for <semester> (yes or no), you can change it until
<deadline>, HIS will come back to you. A link to the space.

- **Queued**, in the teacher's language, through `_his_mail` like the other renewal mails; the mail queue is woken, or it
  would wait up to an hour. Built in a savepoint: any failure is logged and the answer stays.
- **C15. The teacher changes the answer**: a new mail each time something really changed. The same answer sent twice (a
  double click) sends one mail. Reason: the last mail always tells what HIS holds.
- **C16. Faculty Affairs fill in the form**: the teacher gets the mail too, with "Faculty Affairs recorded this answer for
  you". Reason: it is the teacher's answer; they can check it and correct it.
- **C17. No address on file**: no mail, nothing else changes.
- **C18. Sender**: the company's address. Without one, Odoo would send it in the teacher's own name, because the teacher is the one
  logged in, and the mail server refuses that. On production the sender is set by the private script, as for the 15 others.

## 8. Tests
Python and HTTP tests per rule above, seen failing first: every row of the table in section 3; no steps after a "no"; empty boxes;
prefill order; retained answers after an error; contact box per page and per kind of user; mail once, again on a change, for
Faculty Affairs, without address, with a broken template, in the teacher's language; the sheet row unchanged; the application form
(personal link and `/jobs`) still posting. By eye in Chrome: Arabic at 320, 360 and 412 px and on a computer, French, English,
with and without JavaScript, script and hidden fields included.

## 9. Review
