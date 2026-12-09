# Purchasing: separation of duties, stand-ins and Finance's accepted changes

Date: 2026-12-09. Decision record: `docs/decisions/2026-12-09-purchase-delegation-grid.md`.
Builds on `2026-11-22-purchase-finance-controls-design.md` and
`2026-11-24-purchase-finance-complement-design.md` (modules `his_purchase`,
`his_purchase_finance`, `his_access_base`).

## 1. Why

Finance replied to our purchasing defaults with a delegation grid in which one
person could request, approve, order, check the invoice and pay on the same
file, mostly through stand-ins. The Director decided a different grid on
2026-12-09, with hard separation-of-duties rules. We build it now and do not
wait for Finance's three open answers (weeks away): each gets a default that
is easy to change when the answer lands.

## 2. Goals, non-goals, anti-goals

Goals
- **No single person completes two incompatible steps of the same purchase
  file.** Odoo blocks it at the moment of the second step and says why and who
  else can act.
- Every controlled step leaves one line in a **step log**: file, step, person,
  date and time, decision, reason, and "done as a stand-in for X".
- **Stand-ins**: a dated record grants the holder's role to the stand-in for
  the absence and takes it back automatically.
- The grid of the decision record, step by step (section 4).
- Finance's accepted changes: supplier documents per kind, reservations lifted
  one by one, purchase category chosen first on the request, Copy Center raw
  material accounts.

Non-goals
- Finance's 3 open points (section 6): defaults only.
- Admin-editable rules (approach C, rejected): the incompatible pairs live in
  code.
- Budget control on investments (no budget module on Community or OCA 19.0).
- Backfilling the step log for files already in progress (prod is empty;
  staging data is test data). Rules only see logged steps.
- Stand-ins for anything other than roles (no "act as" another user).

Anti-goals (failure even if it works)
- A file that nobody is allowed to move on, without the screen saying who can.
- Stand-in rights that outlive the end date, or that the access audit flags
  as drift.
- Breaking the `his_finance_confirms` switch: off = old behaviour, everywhere
  this spec adds a block.
- Touching the POS finance flows (`his_pos_finance`) beyond moving the Finance
  Head group.
- A buyer who can no longer approve usual purchases himself (the directors
  want it, 2026-10-19).

## 3. Approaches

- **A. A check inside each step.** Each action stores its actor and checks
  the conflicting ones. Readable per step, but about 8 rules scattered over two
  modules and no single per-file history.
- **B. One step log per purchase file (chosen by the Director).** Every
  controlled step writes a line; the incompatible pairs sit in one constant;
  one helper checks before each step. Gives Finance their per-file trace and
  the stand-in review list for free. One new model.
- **C. B plus admin-editable pairs.** Rejected: one unticked box silently
  removes a control, and nobody asked to change the rules.

Stand-ins: **a dated stand-in record (chosen)** rather than editing job
posts by hand (rights forgotten after the absence, flagged as drift
meanwhile). OCA tier validation was checked: not available on 19.0 (no
module, no migration PR on 2026-12-09); Enterprise Approvals is not in
Community.

## 4. The grid as built

| Step (log code) | Who may do it | Where in Odoo today |
|---|---|---|
| Request approval (`request_approved`) | Purchasing officer (usual), Executive Director (investment) | `his.purchase.request.action_approve`, unchanged routing |
| Supplier created (`supplier_created`) | Purchasing (anyone with contact rights) | `res.partner` create |
| Supplier file validated (`supplier_validated`) | Finance, not the creator | `his_supplier_status` → validated |
| Bank account trusted (`bank_trusted`) | Finance, not the user who entered it | `res.partner.bank.allow_out_payment` → True |
| Quote approved by the Director (`quote_approved`) | Executive Director, **only from 100,000 DA excl. tax** | new reason in `purchase.order._his_director_reason` → routed approval ("to approve") |
| Order created (`order_created`) | Purchasing | `action_his_send_to_finance` (the buyer who sends it) |
| Order validated (`order_validated`) | Finance; **Finance Head from the order threshold** | `button_confirm` by Finance (`his_can_confirm`) |
| Receipt validated (`receipt_validated`) / service done (`service_done`) | Storekeeper / requesting department; **never Finance** | `stock.picking.button_validate`; existing service-done action |
| Bill checked (`bill_checked`) | Finance | bill check → validated, or Release of a bill on hold |
| Payment co-signed (`payment_cosigned`) | Executive Director, **from the payment threshold** | new action on `account.payment` before posting |
| Payment posted (`payment_posted`) | **Finance Head only** | `account.payment.action_post` (supplier, outbound) |

The Director's quote approval comes after Finance's confirmation, through the
existing routed approval (order "to approve"). Both happen before the order
reaches the supplier. My call: reordering core confirm/approve is not worth it.

### Incompatible pairs (one person cannot do both on the same file)

```
order_created     x order_validated, receipt_validated, bill_checked
order_validated   x bill_checked, payment_posted*
bill_checked      x payment_posted
receipt_validated x bill_checked
request_approved  x order_validated, payment_posted*
quote_approved    x order_validated, payment_posted*
supplier_created  x supplier_validated        (per supplier, not per file)
bank entered      x bank_trusted              (per bank account; native create_uid)
```

`*` waived when the payment carries a co-signature by **another** person (my
call: otherwise the Finance Head could never pay an order they validated above
the threshold, which the decided grid requires). The co-signer may be the
Director who approved the request or quote: co-signing is a second pair of
eyes, not a step done alone.

Request approval and order creation by the same buyer stays allowed (usual
purchases, directors' wish).

**Dropped by the Director (2026-12-09):** the decision record's "within
Finance, the same user cannot do two of supplier validation, order validation,
invoice check on the same file" is reduced to the pairs above. Supplier
validation is per supplier and would follow it into every file; not worth the
complexity. The validator of a supplier may confirm its orders and check its
bills.

**Stand-in rule (decision record):** a user who holds an active stand-in
record cannot log two steps of the same file at all, whatever the pairs say
(example: a buyer standing in as Finance Head cannot pay an order he created).
The message names the holders who can act instead.

**Who counts as "bill checked"** (my call): the Finance user who posts the bill
when the automatic check passes, or who releases or validates it by hand.
Automatic re-checks triggered by someone else (service done, anomaly declared
or closed) are not a check and log nothing under that user. So posting a bill
is blocked for the order's creator and validator.

**Co-signature below the threshold** (my call): optional at any amount,
required from the threshold. It is the way out when the pairs would leave a
file with nobody allowed to pay (absences in a team of three accountants plus
the Finance Head, as listed in Finance's reply).

**Payment threshold measured on the bill** (my call), incl. tax, not per
payment: paying a large bill in small instalments does not avoid the
co-signature. A payment with no bill is measured on its own amount.

## 5. Data model

**`his.purchase.step`** (in `his_purchase_finance`), read-only for everyone,
written by code only (sudo), never deleted:
- `step` (selection, codes above), `user_id`, `date` (datetime), `decision`
  (done / approved / rejected / on hold / released), `reason`.
- File links, all optional: `request_id`, `order_id`, `picking_id`, `move_id`,
  `payment_id`, `partner_id` (supplier), `bank_id`.
- `standin_id` (the stand-in record active for that user and role at that
  moment) and `standin_for_id` (the holder), set automatically.
- Read: Finance, Finance Head, Director, Purchase managers. List and pivot
  views; a "Done by stand-ins" filter for the holder's review on return.
- Shown on the order, request, bill and payment as a "Steps" tab.

**The file of a record**: an order and its requests, receipts, bills and the
payments reconciled with those bills. A bill without an order is its own file
with its payments. One helper `_his_file_steps(record)` returns the logged
lines of the file; one helper `_his_check_step(record, step)` raises a
`UserError` naming the conflicting step, its date and who else holds the
right.

**Thresholds** (company settings, in DA, shown in Purchase settings):
- `his_director_quote_threshold`: default 100,000 (excl. tax).
- `his_finance_head_order_threshold`: default 1,000,000 (excl. tax).
- `his_payment_cosign_threshold`: default 1,000,000 (incl. tax).
The decision record says "set by senior management": the two 1,000,000
defaults are my proposal until they give figures.

**`his.standin`** (in `his_access_base`, generic):
- `holder_id` (user), `standin_id` (user), `role_ids` (his.role, default:
  the holder's post roles), `date_from`, `date_to`, `designation` (attachment
  of the written designation, required to activate), `note`, `state`
  (draft / active / ended / cancelled).
- Activation grants the roles' groups to the stand-in; the access sync treats
  them as legitimate (no drift) while the record is active. A daily cron
  activates on `date_from` and ends on `date_to`; ending re-syncs the
  stand-in's groups from their post.
- Created and activated by access administrators (`base.group_erp_manager`);
  holder and stand-in are notified.
- Rule from the decision: a stand-in record that would give a Purchasing role
  to a Finance user is refused.

**Finance Head group**: moves from `his_pos_finance` to `his_purchase_finance`
(keep the xmlid working: rename the `ir.model.data` module in a migration),
because supplier payments now need it.

## 6. Finance's open points: defaults

| Open point | Default now | When Finance answers |
|---|---|---|
| Stock entry scheme | Odoo 19 standard: purchase at the bill, stock variation at closing (603). Nothing built. | Separate accounting project if they want an entry per movement. |
| Class 6 sub-accounts per service type | A documented table (README) of service product categories → l10n_dz class 6 account (613 rent, 615 maintenance, 622 fees...). A migration sets it only where a category has no expense account. | Finance edits the categories in the UI. Config only. |
| One item, two uses (coffee) | Account follows the product category; the accountant changes the account on the bill line during the check. Nothing built. | If they want it automatic: a separate small feature. |

## 7. Finance's accepted changes

- **Supplier kind** on the supplier file: company / individual /
  auto-entrepreneur (company follows `is_company`). Required documents:
  - company: RC **or** licence, NIF, NIS, tax existence certificate, RIB/RIP,
    manager's ID;
  - individual: NIF, NIS, ID, RIB/RIP, tax existence certificate;
  - auto-entrepreneur: NIF, ID, RIB/RIP, tax existence certificate,
    auto-entrepreneur or artisan card; NIS optional.
  New document type "Auto-Entrepreneur or Artisan Card"; RIB relabelled
  "Bank Details (RIB / RIP)"; the certificate's reference field holds the tax
  article.
- **Reservations**: `his.supplier.reserve` (supplier, description, raised
  by/on, lifted by/on, lift note). A file cannot be validated while one is
  open; every raise and lift is tracked.
- **Purchase category first** on the request: stock / services / fixed
  assets, required before lines; fixed assets ⇒ purchase type Investment
  (Director approval), the others ⇒ Usual. The purchasing officer can correct
  the category until approval (existing type lock applies after). Line products
  filtered by the category (storable / service / durable goods): builder's
  call on the exact domain.
- **Copy Center raw material accounts** 310100, 381100, 601100 added to the
  accounts hook, plus a migration for existing databases.

## 8. Constraints

- Odoo 19 Community, no core edits. English source + `i18n/fr.po` (+ `ar.po`
  where the module has one). Sharp-corner UI. New module code goes in the
  existing modules; `his_access_base` gains the stand-in model.
- Model changes come with migrations, access rights, record rules and tests
  run under the real roles (`with_user`), never only as superuser.
- `his_finance_confirms` off = no new block anywhere.
- The access-rule changes (Finance Head on payments, Finance off receipts,
  stand-in grants) are approved by this design.

## 9. Left to the builder

- Split into PRs (suggested: step log + rules + thresholds + co-sign; then
  stand-ins; then the accepted Finance changes).
- Exact product domains per purchase category; where the "Steps" tab sits on
  each form; wording of the blocking messages (they must name who can act).
