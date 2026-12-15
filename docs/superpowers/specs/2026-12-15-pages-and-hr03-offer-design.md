# One HIS look for public pages and surveys; HR-03 as a priced offer

Requested by the Director on 2026-12-15 (screenshots of a job page, the portal home and the
teacher space; "surveys are in a bad shape too"; "changes should be universal"). Approved the same
day, option A. Two PRs: pages first, then HR-03.

## Why
A teacher meets HIS through these pages, from the job offer to the contract. They looked like
unstyled Odoo, and HR-03, the real offer document of Faculty Affairs, was not in the workflow.

## Non-goals
PDF user guides (told not to update), the FLP document list, e-mails, the back office, the host
screens of live survey sessions, production.

## Approaches
1. Style each page or survey one by one: rejected, the request is universal.
2. **Chosen:** one style sheet for every website/portal page (`his_website`) and one for every survey
   page (`his_hr_lifecycle`), with no list of pages or surveys to maintain.
3. A new design module shared by both: rejected, the tokens already live in `his_theme`.

## PR 1: pages
- **Every website and portal page:** title band (navy, breadcrumb, title), light ground, white square
  cards, readable header menu, no rounded corner, usable at 390 px and in Arabic.
- **Job page:** one band (All Jobs, title, place, Apply). The short description shows when the web page
  has no content; the second Apply only when there is content. No address = HIS campus, never "Remote".
- **Teacher space:** "To do" first (documents to send, renewal to answer), then contracts,
  attestations, file, teaching sheets, as rows with a coloured status that stack on a phone.
- **Surveys:** the HIS look for every survey, present and future, on every page built on Odoo's survey
  layout (start, questions, thank you, closed, refused, print, results). The `his_branded` switch and its
  data files go. Printing stays white.
- **Tickets:** Arabic for the portal pages of the vendored helpdesk module.

## PR 2: HR-03
- **Document:** Faculty Affairs' Arabic Word file, as is, filled by Odoo, for every teacher whatever
  their language. Number in their own series (`F26ODT-n`, `S27ODT-n`) on the dashed line under the
  semester (our reading of that line). Clause 1 prints the rate; with several rates it refers to
  the table.
- **Steps:** programme head completes modules and hours -> **Price to check** -> Faculty Affairs checks
  and sends -> **Waiting for the answer** -> **Accepted** or **Declined**.
- **Pay stays private:** programme heads neither see nor print prices, and no longer send.
- **Rate:** from the grid when the programme head hands over. A different rate is an exception:
  Faculty Affairs type it and must give the reason (said by Faculty Affairs on 2026-12-15:
  "sometimes they get situations like this and they treat them as exceptions"). Reason kept in Decisions.
- **Answer:** the e-mail carries the PDF and a personal link: Accept, or Decline with a reason; no
  account needed. Faculty Affairs can record an answer given by phone.
- **Acceptance opens the contract file**, with the accepted rate, frozen. A need is covered by accepted
  sheets. A decline alerts Faculty Affairs, who can revise and send again.
- **Existing data:** sheets already sent count as accepted; FLP sheets are created accepted.

## Constraints
English source, full `fr.po` and `ar.po`; navy `#003874`, teal `#00acc0` as a rule, never as text on
white; radius 0; `his_theme` not edited; no xpath on translatable text; no external request.
