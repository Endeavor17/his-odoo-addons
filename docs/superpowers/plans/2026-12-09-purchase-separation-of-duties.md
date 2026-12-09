# Purchasing Separation of Duties Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One person can no longer complete two incompatible steps of a purchase file; stand-ins get dated rights; Finance's accepted changes are in.

**Architecture:** A read-only step log (`his.purchase.step`) in `his_purchase_finance` records every controlled step; one constant lists the incompatible pairs and one helper checks them before each step. A dated stand-in record (`his.standin`) in `his_access_base` feeds the existing role sync. Three PRs, each shippable alone: Part 1 (log, rules, thresholds, payments), Part 2 (stand-ins), Part 3 (Finance's accepted changes).

**Tech Stack:** Odoo 19.0 Community (pinned image), Python, XML views, `odoo.tests.TransactionCase` (POST_INSTALL like the existing suites), ruff 0.16.7, pylint-odoo.

**Spec:** `docs/superpowers/specs/2026-12-09-purchase-separation-of-duties-design.md` (approved 2026-12-09). Decision record: `docs/decisions/2026-12-09-purchase-delegation-grid.md`.

## Global Constraints

- No Odoo core edits; inherit only. English source strings + complete `i18n/fr.po` in every touched module (CI language test in `his_access_base` fails otherwise, including labels of new models and redeclared fields).
- `his_finance_confirms` off on the company = none of the new blocks apply (old behaviour).
- Tests exercise rights under the real roles with `with_user(...)` (never only superuser); `env.su` never blocks and never logs a step.
- Thresholds are company settings in company currency: quote 100,000 excl. tax, Finance Head order 1,000,000 excl. tax, payment co-sign 1,000,000 incl. tax (measured on the bill).
- Blocking messages name the step already done, by whom and when, and the users who can act instead.
- Step log lines are never edited or deleted by anyone (no write/unlink access; code writes with sudo).
- Bump the module version for every model change; migrations under `<module>/migrations/<version>/`.
- Sharp corners on any new UI (radius 0 on controls), HIS style classes already used in the module's views.
- A new test file is imported in the module's `tests/__init__.py`; no new module is created (CI `MODULES` unchanged).

## Review Focus

1. **Nobody left to act** (absences, three accountants + one Finance Head): the blocking message must list who can still act, and an optional co-signature must unblock a payment the Finance Head could not post alone. Test in Task 4 (`test_cosign_waives_order_validated_pair`) and Task 2 (`test_block_message_names_who_can_act`).
2. **`his_finance_confirms` off**: confirm, post, pay and receive by the "wrong" person all pass. Test in Task 2 (`test_switch_off_no_block`).
3. **Bill without an order**: it is its own file; checker ≠ payer still applies. Test in Task 4 (`test_bill_without_order_checker_cannot_pay`).
4. **Automatic re-checks and sudo** (service done, anomaly closed, cron): they never log `bill_checked` under the triggering user and never block. Test in Task 2 (`test_recheck_by_service_done_logs_nothing`).
5. **Foreign currency and instalments**: thresholds compare company-currency amounts; a 1,200,000 DA bill paid in two 600,000 DA payments still needs a co-signature. Test in Task 4 (`test_instalments_still_need_cosign`) and Task 3 (`test_threshold_in_company_currency`).

---

## Part 1 — Step log and rules (PR 1, branch `feature/purchase-sod-log`)

### Task 1: Step log model and file helpers

**Files:**
- Create: `his_purchase_finance/models/his_purchase_step.py`
- Create: `his_purchase_finance/views/his_purchase_step_views.xml`
- Modify: `his_purchase_finance/models/__init__.py`, `__manifest__.py` (version `19.0.1.2.0`, view file), `security/ir.model.access.csv`
- Modify: `his_purchase_finance/views/purchase_order_views.xml`, `account_move_views.xml` (a "Steps" page listing the file's lines on orders, bills and supplier payments)
- Create: `his_purchase_finance/views/his_purchase_request_views.xml` (same "Steps" page on the request form)
- Test: `his_purchase_finance/tests/test_steps.py`

**Interfaces:**
- Produces, in `his_purchase_step.py`:
  - `STEPS` (selection list) with codes: `request_approved, supplier_created, supplier_validated, bank_trusted, quote_approved, order_created, order_validated, receipt_validated, service_done, bill_checked, payment_cosigned, payment_posted`.
  - `INCOMPATIBLE: frozenset[frozenset[str]]` built from the spec's pairs (file-level only; supplier and bank pairs are handled in Task 2).
  - `COSIGN_WAIVED = {"order_validated", "request_approved", "quote_approved"}` (pairs with `payment_posted` waived by a co-signature from another user).
  - Model `his.purchase.step`, `_order = "date desc, id desc"`, fields: `step`, `user_id`, `date` (Datetime, default now), `decision` (selection `done, approved, rejected, on_hold, released`, default `done`), `reason` (Text), `request_id`, `order_id`, `picking_id`, `move_id`, `payment_id`, `partner_id`, `bank_id` (all Many2one, `index=True`, `ondelete="set null"`: the log outlives the records).
  - `@api.model _his_log(self, step: str, records, decision="done", reason=False) -> his.purchase.step` — no-op returning an empty recordset when `self.env.su` or the company switch is off; otherwise creates one line with sudo, `user_id = self.env.user`, links set from `records` by model (`his.purchase.request`, `purchase.order`, `stock.picking`, `account.move`, `account.payment`, `res.partner`, `res.partner.bank`).
  - `@api.model _his_file_steps(self, record) -> his.purchase.step` — the file of `record` per spec §5: from an order: its requests (`order._his_requests()`), pickings (`order.picking_ids`), bills (`order.invoice_ids`), payments reconciled with those bills (`bill.matched_payment_ids` or reconciled payments); from a request: its orders then as above; from a picking/bill/payment: climb to the order, else the bill alone with its payments.
- Access: read for `group_finance` (the Finance Head implies it, Task 3), `his_purchase.group_purchase_director`, `purchase.group_purchase_manager`; no create/write/unlink for anyone.

- [ ] **Step 1: Write the failing tests**

```python
class TestSteps(HisFinanceCase):
    def test_log_links_the_record(self):
        order = self._offer()
        line = self.env["his.purchase.step"].with_user(self.buyer)._his_log("order_created", order)
        self.assertEqual((line.step, line.user_id, line.order_id), ("order_created", self.buyer, order))

    def test_sudo_logs_nothing(self):
        self.assertFalse(self.env["his.purchase.step"].sudo()._his_log("order_created", self._offer()))

    def test_file_spans_request_order_bill_payment(self):
        order = self._confirmed()  # helper from tests/common.py
        bill, payment = self._bill_and_pay(order)  # new helper in tests/common.py
        Step = self.env["his.purchase.step"].with_user(self.finance)
        for record in (order, bill, payment):
            Step._his_log("bill_checked", record)
        self.assertEqual(len(Step._his_file_steps(order)), 3)
        self.assertEqual(Step._his_file_steps(payment), Step._his_file_steps(order))
        self.assertEqual(Step._his_file_steps(bill), Step._his_file_steps(order))

    def test_nobody_can_edit_or_delete(self):
        line = self.env["his.purchase.step"].with_user(self.finance)._his_log("order_created", self._offer())
        with self.assertRaises(AccessError):
            line.with_user(self.finance).write({"reason": "x"})
        with self.assertRaises(AccessError):
            line.with_user(self.finance).unlink()
```

- [ ] **Step 2: Run, expect FAIL** (`KeyError: 'his.purchase.step'`)

Run the module tests as in `docs/HANDOFF.md` §3 (local CI replay), tag `/his_purchase_finance:TestSteps`.

- [ ] **Step 3: Implement the model, helpers, access, views and the `_bill_and_pay(order) -> (bill, payment)` test helper** (helper posts a bill from the order as Finance and pays it with the register wizard as superuser).

- [ ] **Step 4: Run, expect PASS**

- [ ] **Step 5: Commit** — `[ADD] his_purchase_finance : journal des etapes d'un dossier d'achat`

### Task 2: Log each step and block incompatible pairs

**Files:**
- Modify: `his_purchase_finance/models/his_purchase_step.py` (add `_his_check`)
- Modify: `his_purchase_finance/models/purchase_order.py` (`action_his_send_to_finance`, `button_confirm`; replace the existing "sender ≠ confirmer" check with the generic one)
- Create: `his_purchase_finance/models/his_purchase_request.py` (inherit `action_approve` → `request_approved`)
- Modify: `his_purchase_finance/models/stock_move.py` (`StockPicking.button_validate` → `receipt_validated` on incoming pickings of an order; Finance users refused)
- Modify: `his_purchase_finance/models/purchase_order_service.py` (service done → `service_done`)
- Modify: `his_purchase_finance/models/account_move.py` (`_post` → `bill_checked` when the check ends `validated` and not `env.su`; `_his_decide(decision, reason)` → `bill_checked` with `released`/`rejected`)
- Modify: `his_purchase_finance/models/res_partner.py` (`create` → `supplier_created`; status → validated: `supplier_validated`, refused when the user created the partner)
- Create: `his_purchase_finance/models/res_partner_bank.py` (`allow_out_payment` → True: `bank_trusted`, refused when `create_uid == env.user`)
- Test: `his_purchase_finance/tests/test_sod_rules.py`

**Interfaces:**
- Consumes: `_his_log`, `_his_file_steps`, `INCOMPATIBLE` (Task 1).
- Produces: `@api.model _his_check(self, step: str, record) -> None` on `his.purchase.step` — raises `UserError` if the current user already logged a step incompatible with `step` in the file of `record` (ignores `payment_posted` pairs in `COSIGN_WAIVED`; Task 4 handles those). Message: `"You already did “%(done)s” on this file (%(date)s): another person must do “%(step)s”. Can act: %(users)s."` where `users` = active users holding the right for `step` minus the current user (`_his_users_for(step) -> res.users`, a dict step → group xmlid).
- Call order in every hook: `Step._his_check(step, record)` before `super()`, `Step._his_log(step, record)` after it succeeds.

- [ ] **Step 1: Write the failing tests** (one per pair, under the real roles)

```python
def test_sender_cannot_confirm(self):            # order_created x order_validated
def test_confirmer_cannot_check_bill(self):      # order_validated x bill_checked
def test_creator_cannot_receive(self):           # order_created x receipt_validated
def test_finance_cannot_validate_receipt(self):  # UserError for a Finance user, any file
def test_receiver_cannot_check_bill(self):       # receipt_validated x bill_checked
def test_supplier_creator_cannot_validate(self):
def test_bank_creator_cannot_trust(self):
def test_buyer_approves_and_orders(self):        # request_approved + order_created by the buyer: allowed
def test_block_message_names_who_can_act(self):  # message contains another Finance user's name
def test_switch_off_no_block(self):              # company.his_finance_confirms = False: all of the above pass
def test_recheck_by_service_done_logs_nothing(self):  # department confirms service done -> no bill_checked line for them
```

Each blocking test: `with self.assertRaisesRegex(UserError, "another person must do")`.

- [ ] **Step 2: Run, expect FAIL**
- [ ] **Step 3: Implement `_his_check`, `_his_users_for` and the hooks listed above**
- [ ] **Step 4: Run the whole module suite, expect PASS** (existing tests in `test_send_confirm.py` that asserted the old message are updated to the new one)
- [ ] **Step 5: Commit** — `[IMP] his_purchase_finance : chaque etape est journalisee, les paires incompatibles sont bloquees`

### Task 3: Thresholds, Finance Head on large orders, Director on quotes

**Files:**
- Modify: `his_purchase_finance/security/his_purchase_finance_security.xml` (add `group_finance_head` "Finance Head", implies `group_finance`)
- Create: `his_purchase_finance/migrations/19.0.1.2.0/pre-migrate.py` (rename the `ir_model_data` row `his_pos_finance.group_finance_head` to module `his_purchase_finance`, if present, so the existing group and its members are kept)
- Modify: `his_pos_finance/security/his_pos_finance_security.xml` (remove the group record), every `his_pos_finance.group_finance_head` reference in `his_pos_finance` code and tests → `his_purchase_finance.group_finance_head`; `his_pos_finance/__manifest__.py` version `19.0.1.0.3`
- Modify: `his_purchase_finance/models/res_company.py`, `res_config_settings.py`, `views/res_config_settings_views.xml` (three Monetary fields, company currency, defaults 100,000 / 1,000,000 / 1,000,000)
- Modify: `his_purchase_finance/models/purchase_order.py` (`_compute_his_can_confirm` and `button_confirm`: from `his_finance_head_order_threshold` excl. tax only the Finance Head confirms; override `_his_director_reason()` to add the quote reason; `button_approve` logs `quote_approved` when the approver is the Director and the quote reason applied)
- Test: `his_purchase_finance/tests/test_thresholds.py`

**Interfaces:**
- Produces: company fields `his_director_quote_threshold`, `his_finance_head_order_threshold`, `his_payment_cosign_threshold`; `purchase.order._his_amount_company() -> float` already exists (excl. tax, company currency) and is reused.
- Produces: group xmlid `his_purchase_finance.group_finance_head` (used by Tasks 4 and 6).
- Director quote reason text: `"%s is 100,000 DA or more excl. tax: the executive director approves the chosen quote."` with the amount formatted from the setting.

- [ ] **Step 1: Failing tests**

```python
def test_accountant_cannot_confirm_large_order(self):   # 1,000,000 excl. tax -> UserError for group_finance only
def test_finance_head_confirms_large_order(self):
def test_quote_from_100k_waits_for_director(self):      # after Finance confirms: state == "to approve"
def test_quote_below_100k_goes_through(self):           # 99,999 -> state == "purchase"
def test_director_approval_logs_quote_approved(self):
def test_threshold_in_company_currency(self):           # EUR order converted above the DA threshold is caught
def test_pos_finance_head_still_works(self):            # a his_pos_finance flow with the moved group (reuse its test helper)
```

- [ ] **Step 2: Run, expect FAIL**
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run `his_purchase_finance` + `his_purchase` + `his_pos_finance` suites, expect PASS**
- [ ] **Step 5: Commit** — `[IMP] his_purchase_finance : seuils, Responsable Finance sur les grosses commandes, Directeur sur les devis`

### Task 4: Finance Head pays, Director co-signs

**Files:**
- Modify: `his_purchase_finance/models/account_move.py` (fields `his_cosigned_by_id`, `his_cosigned_on`; `action_his_cosign()` for `his_purchase.group_purchase_director`)
- Modify: `his_purchase_finance/models/account_payment.py` (same two fields + `action_his_cosign()` for payments without a bill; `action_post`: supplier outbound payments only by the Finance Head; log `payment_posted`)
- Modify: `his_purchase_finance/wizard/account_payment_register.py` (`_create_payments`: for each bill, require a co-signature when the bill total incl. tax ≥ threshold; run `_his_check("payment_posted", bill)` waiving `COSIGN_WAIVED` when the bill is co-signed by another user; log `payment_posted` per bill)
- Modify: `views/account_move_views.xml` (Co-sign button + fields on vendor bills)
- Test: `his_purchase_finance/tests/test_payment_cosign.py`

**Interfaces:**
- Produces: `account.move.action_his_cosign()`, `account.payment.action_his_cosign()`; logs `payment_cosigned` with the bill or payment.
- Co-sign rules: Director only; the co-signer is never the payment poster; optional below the threshold.

- [ ] **Step 1: Failing tests**

```python
def test_accountant_cannot_post_supplier_payment(self):
def test_finance_head_posts_payment(self):
def test_large_bill_needs_cosign(self):                  # 1,000,000 incl. tax, no co-sign -> UserError
def test_instalments_still_need_cosign(self):            # 1,200,000 bill, register 600,000 -> UserError
def test_cosign_waives_order_validated_pair(self):       # Finance Head confirmed the order (large), Director co-signed -> pays
def test_checker_cannot_pay(self):                       # bill_checked x payment_posted, never waived
def test_bill_without_order_checker_cannot_pay(self):
def test_director_who_approved_may_cosign(self):
```

- [ ] **Step 2: Run, expect FAIL**
- [ ] **Step 3: Implement fields, actions, wizard**
- [ ] **Step 4: Run `his_purchase_finance` + `his_pos_finance` suites, expect PASS**; replay the full CI locally (all modules) before pushing
- [ ] **Step 5: `fr.po` for every new term, lint (ruff check + format, pylint-odoo), commit** — `[IMP] his_purchase_finance : seul le Responsable Finance paie, cosignature du Directeur au-dela du seuil`
- [ ] **Step 6: Push, PR, watch CI, independent review, merge on green; staging smoke per role (buyer, accountant, Finance Head, Director) on one file**

---

## Part 2 — Stand-ins (PR 2, branch `feature/purchase-sod-standins`)

### Task 5: Stand-in record in `his_access_base`

**Files:**
- Create: `his_access_base/models/his_standin.py`, `his_access_base/views/his_standin_views.xml`, `his_access_base/data/his_standin_cron.xml`
- Modify: `his_access_base/models/res_users.py` (`_his_groupes_attendus` adds `self.env["his.standin"]._his_groups_for(user)` for employee accounts; `HrEmployee._his_appliquer_roles_du_poste` reconciles with `user._his_groupes_attendus()` instead of the post groups alone)
- Modify: `__manifest__.py` (version `19.0.2.1.0`, files), `security/ir.model.access.csv` (read for all internal users on their own records via rule, full for `base.group_erp_manager`), a record rule (holder or stand-in sees their own records)
- Test: `his_access_base/tests/test_standin.py`

**Interfaces:**
- Produces: model `his.standin`: `holder_id`, `standin_id` (res.users, required), `role_ids` (his.role, default = roles of the holder's post), `date_from`, `date_to` (Date, required, `date_from <= date_to`), `designation` (Binary, attachment) + `designation_name`, `note`, `state` (`draft, active, ended, cancelled`, tracked), `mail.thread`.
- `action_activate()` (requires `designation`; activates now if today is within dates, else stays `draft` and the cron activates it), `action_end()`, `action_cancel()`; `@api.model _cron_sync()` (activate due drafts, end expired actives); each state change calls `(holder|standin)._his_reconcilier_compte()`.
- `@api.model _his_groups_for(user) -> res.groups` = groups of the roles of `active` records where `standin_id == user`.
- `@api.model _his_active_for(user, when) -> his.standin` (used by Part 2 Task 6).
- Notifications: holder and stand-in are followers; a message is posted on activation and on end.

- [ ] **Step 1: Failing tests**

```python
def test_activation_grants_roles(self):
def test_no_activation_without_designation(self):
def test_cron_ends_and_removes_roles(self):        # freeze date after date_to
def test_future_record_waits_for_cron(self):
def test_standin_is_not_access_drift(self):        # _his_controler_acces -> his_access_issue False
def test_only_access_admin_creates(self):          # AccessError for a plain user
def test_sensitive_groups_never_granted(self):     # a role carrying an admin group grants nothing sensitive
```

- [ ] **Step 2: Run, expect FAIL**
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run `his_access_base` suite (includes the policy test that forbids models open to all users), expect PASS**
- [ ] **Step 5: Commit** — `[ADD] his_access_base : interim date avec designation ecrite, roles accordes et retires automatiquement`

### Task 6: Stand-in rules on purchase files

**Files:**
- Modify: `his_purchase_finance/models/his_purchase_step.py` (fields `standin_id`, `standin_for_id` set in `_his_log` from `his.standin._his_active_for(user, now)`; `_his_check`: a user with an active stand-in record cannot log a second step of any kind in the same file)
- Create: `his_purchase_finance/models/his_standin.py` (`_inherit = "his.standin"`; constraint: refuse when a granted role carries `purchase.group_purchase_manager` or `purchase.group_purchase_user` and the stand-in is in `group_finance`)
- Modify: `views/his_purchase_step_views.xml` (filter "Done by stand-ins", columns), `__manifest__.py` version `19.0.1.3.0` + depends unchanged (`his_access_base` already a dependency through `his_purchase`; add it explicitly)
- Test: `his_purchase_finance/tests/test_standin_rules.py`

- [ ] **Step 1: Failing tests**

```python
def test_standin_logged_on_step(self):             # standin_for_id == holder
def test_standin_cannot_do_two_steps(self):        # buyer standing in as Finance Head cannot pay his own order
def test_finance_never_stands_in_for_purchasing(self):  # ValidationError
def test_filter_done_by_standins(self):            # search([("standin_id", "!=", False)]) returns the line
```

- [ ] **Step 2–4: FAIL, implement, PASS** (run `his_access_base` + `his_purchase_finance`)
- [ ] **Step 5: fr.po, lint, commit, push, PR, CI, review, merge; staging smoke: one stand-in record for a day**

---

## Part 3 — Finance's accepted changes (PR 3, branch `feature/purchase-finance-reply`)

### Task 7: Supplier kind and required documents

**Files:**
- Modify: `his_purchase_finance/models/res_partner.py` (`his_supplier_kind` selection `company, individual, auto_entrepreneur`, computed from `is_company` and stored, editable; required tuples per spec §7, RC **or** licence for companies, NIS optional for auto-entrepreneurs)
- Modify: `his_purchase_finance/models/his_supplier_document.py` (`DOC_TYPES` adds `("ae_card", "Auto-Entrepreneur or Artisan Card")`; `rib` label `"Bank Details (RIB / RIP)"`)
- Modify: `views/res_partner_views.xml`
- Test: `his_purchase_finance/tests/test_supplier_kinds.py`

- [ ] **Step 1: Failing tests**

```python
def test_company_with_licence_instead_of_rc_validates(self):
def test_company_without_rc_or_licence_blocked(self):
def test_individual_needs_tax_certificate(self):
def test_auto_entrepreneur_needs_card_not_nis(self):
```

- [ ] **Step 2–4: FAIL, implement, PASS**
- [ ] **Step 5: Commit** — `[IMP] his_purchase_finance : pieces exigees par nature de fournisseur (societe, personne physique, auto-entrepreneur)`

### Task 8: Supplier reservations

**Files:**
- Create: `his_purchase_finance/models/his_supplier_reserve.py` (`his.supplier.reserve`: `partner_id`, `description` required, `raised_by_id`/`raised_on` (defaults), `lifted_by_id`/`lifted_on`/`lift_note`, `state` computed `open/lifted`; `action_lift(note)` Finance only)
- Modify: `res_partner.py` (one2many `his_supplier_reserve_ids`; validation refused while one is open, message lists them), views, access (Finance full except unlink; Purchasing read)
- Test: `his_purchase_finance/tests/test_supplier_reserve.py`

- [ ] **Step 1: Failing tests**

```python
def test_open_reserve_blocks_validation(self):
def test_lifted_reserves_allow_validation(self):
def test_buyer_cannot_lift(self):
def test_reserve_history_is_kept(self):            # unlink refused for Finance
```

- [ ] **Step 2–5: FAIL, implement, PASS, commit** — `[ADD] his_purchase_finance : reserves du dossier fournisseur, levees une par une`

### Task 9: Purchase category chosen first on the request

**Files:**
- Modify: `his_purchase/models/his_purchase_request.py` (`his_purchase_category` selection `stock, services, fixed_assets`, tracked, required at `action_submit`; `his_purchase_type` computed from it, stored, `fixed_assets → investment`, else `usual`; buyer can change the category until approval, the existing type lock applies after)
- Modify: request line product domain by category (builder's call per spec §9: storable / service / durable goods of `his_patrimoine` if present, else storable)
- Create: `his_purchase/migrations/19.0.2.4.0/post-migrate.py` (existing requests: `investment → fixed_assets`; others left empty)
- Modify: `__manifest__.py` version `19.0.2.4.0`, views, `i18n/fr.po`
- Test: `his_purchase/tests/test_request_category.py`

- [ ] **Step 1: Failing tests**

```python
def test_submit_requires_category(self):
def test_fixed_assets_routes_to_director(self):    # approver_id == director
def test_buyer_can_correct_category_before_approval(self):
def test_category_locked_after_director_approval(self):
```

- [ ] **Step 2–5: FAIL, implement, PASS (run `his_purchase` + `his_purchase_finance`), commit** — `[IMP] his_purchase : categorie d'achat choisie des la demande`

### Task 10: Accounts and class 6 defaults

**Files:**
- Modify: `his_purchase_finance/hooks.py` (`ACCOUNTS` adds `310100 Matières premières – Copy Center`, `381100 Achats de matières premières stockées – Copy Center`, `601100 Consommation de matières premières – Copy Center`)
- Create: `his_purchase_finance/migrations/19.0.1.4.0/post-migrate.py` (call `setup_accounts(env, company)` for every company; set the class 6 expense account on service product categories that have none, per the README table)
- Modify: `his_purchase_finance/README.md` (table: service category → l10n_dz account, e.g. rent 613, maintenance 615, fees 622, training 6xx as found in the chart; "Finance edits in Inventory › Product Categories")
- Modify: `__manifest__.py` version `19.0.1.4.0`
- Test: `his_purchase_finance/tests/test_setup.py` (extend)

- [ ] **Step 1: Failing test** — `test_copy_center_raw_material_accounts_exist` (the three codes exist after `setup_accounts`)
- [ ] **Step 2–4: FAIL, implement, PASS**
- [ ] **Step 5: fr.po, lint, commit, push, PR, CI, review, merge; staging: `odoo-upgrade` runs the migrations, check the three accounts in Accounting**

## After the three PRs

- Update `docs/HANDOFF.md` (state, open items) and the memory notes; sync HIS-MEMORY.
- Prod is untouched: nothing here deploys to production.
