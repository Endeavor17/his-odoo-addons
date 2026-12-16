# Part of Odoo. See LICENSE file for full copyright and licensing details.
from lxml import etree
from odoo import fields
from odoo.addons.his_access_base.models.separation import SEPARATION_DES_TACHES
from odoo.addons.his_access_base.tests.common import before_the_pairs
from odoo.addons.his_meal_management.models.meal_subscription import LEDGER
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

ROLE = "his_control.group_controller"


@tagged("post_install", "-at_install")
class TestController(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # A colleague like any other: they also ask for purchases.
        cls.controller = new_test_user(
            cls.env, login="controller", groups=f"base.group_user,his_purchase.group_requester,{ROLE}"
        )
        cls.partner = cls.env["res.partner"].create({"name": "Supplier C", "is_company": True})

    def _as(self, model):
        return self.env[model].with_user(self.controller)

    def _actions(self):
        menus = self.env["ir.ui.menu"].search([("id", "child_of", self.env.ref("his_control.menu_control").id)])
        return [menu.action for menu in menus if menu.action]

    def test_every_screen_opens(self):
        visible = self.env["ir.ui.menu"].with_user(self.controller)._visible_menu_ids()
        self.assertIn(self.env.ref("his_control.menu_control").id, visible)
        actions = self._actions()
        self.assertEqual(len(actions), 16)
        for menu in self.env["ir.ui.menu"].search([("id", "child_of", self.env.ref("his_control.menu_control").id)]):
            self.assertIn(menu.id, visible, menu.name)
        for action in actions:
            if action._name != "ir.actions.act_window":
                continue
            views = [(v.view_id.id, v.view_mode) for v in action.view_ids]
            Model = self._as(action.res_model)
            found = Model.get_views([*views, (action.search_view_id.id, "search")])["views"]
            for _view, mode in views:
                arch = etree.fromstring(found[mode]["arch"])
                names = {node.get("name") for node in arch.iter("field")} & set(Model._fields)
                with self.subTest(f"{action.name} {mode}"):
                    Model.search([], limit=20).read(sorted(names))
            search = etree.fromstring(found["search"]["arch"])
            for node in search.iter("field"):  # what typing in the search box does
                with self.subTest(f"{action.name} search {node.get('name')}"):
                    if Model._fields[node.get("name")].type != "date":
                        Model.search([(node.get("name"), "ilike", "a")], limit=1)

    def test_standin_screen_names_the_roles(self):
        role = self.env["his.role"].create({"name": "Lent role"})
        job = self.env["hr.job"].create({"name": "Holder's post", "role_ids": [(6, 0, role.ids)]})
        holder, standin = (new_test_user(self.env, login=login, groups="base.group_user") for login in ("h1", "s1"))
        self.env["hr.employee"].create({"name": "Holder", "user_id": holder.id, "job_id": job.id})
        today = fields.Date.today()
        record = self.env["his.standin"].create(
            {"holder_id": holder.id, "standin_id": standin.id, "date_from": today, "date_to": today}
        )
        shown = record.with_user(self.controller).web_read({"role_ids": {"fields": {"display_name": {}}}})
        self.assertEqual(shown[0]["role_ids"][0]["display_name"], "Lent role")

    def test_the_role_only_reads(self):
        rights = self.env["ir.model.access"].search([("group_id", "=", self.env.ref(ROLE).id)])
        self.assertGreater(len(rights), 10)
        self.assertFalse(rights.filtered(lambda r: r.perm_write or r.perm_create or r.perm_unlink))
        for model in rights.model_id.mapped("model"):
            if model in ("his.purchase.request", "his.purchase.request.line"):
                continue  # their own requests, like every colleague
            for operation in ("write", "create", "unlink"):
                self.assertFalse(self._as(model).has_access(operation), f"{model}: {operation}")

    def test_another_persons_request_is_read_not_changed(self):
        employee = self.env["hr.employee"].create({"name": "Somebody"})
        request = self.env["his.purchase.request"].create({"requester_id": employee.id, "justification": "Paper"})
        mine = request.with_user(self.controller)
        self.assertEqual(mine.justification, "Paper")
        with self.assertRaises(AccessError):
            mine.justification = "Other"

    def test_supplier_side_only(self):
        Move = self.env["account.move"]
        line = [(0, 0, {"name": "x", "price_unit": 100})]
        bill, invoice = Move.create(
            [
                {"move_type": kind, "partner_id": self.partner.id, "invoice_line_ids": line}
                for kind in ("in_invoice", "out_invoice")
            ]
        )
        self.assertEqual(self._as("account.move").search([("id", "in", (bill | invoice).ids)]), bill)
        self.assertEqual(bill.with_user(self.controller).invoice_line_ids.price_unit, 100)
        with self.assertRaises(AccessError):
            invoice.with_user(self.controller).read(["amount_total"])
        bank = self.env["account.journal"].search([("type", "=", "bank")], limit=1)
        out, received = self.env["account.payment"].create(
            [
                {"payment_type": kind, "partner_type": who, "partner_id": self.partner.id, "journal_id": bank.id}
                for kind, who in (("outbound", "supplier"), ("inbound", "customer"))
            ]
        )
        self.assertEqual(self._as("account.payment").search([("id", "in", (out | received).ids)]), out)

    def test_hours_without_health(self):
        employee = self.env["hr.employee"].create({"name": "Somebody"})
        sheet = self.env["his.hr.pay.sheet"].create({"month": fields.Date.to_date("2027-01-01")})
        items = self.env["his.hr.pay.item"].search([])
        self.env["his.hr.pay.line"].sudo().create(
            [{"sheet_id": sheet.id, "employee_id": employee.id, "item_id": item.id, "quantity": 1} for item in items]
        )
        seen = self._as("his.hr.pay.line").search([("sheet_id", "=", sheet.id)]).sudo().item_id
        self.assertEqual(set(seen.mapped("code")), {"WORKED", "LATE", "ABS_UNJUST", "OT150", "OT200"})

    def test_what_stays_closed(self):
        for model in (
            "his.acad.pay.run",
            "his.acad.contract",
            "his.hr.pay.export",
            "his.hr.pay.issue",
            "his.hr.document",
            "his.hr.time.anomaly",
            "hr.applicant",
            "hr.version",
            "his.person",
            "pos.order",
        ):
            if model in self.env:
                self.assertFalse(self._as(model).has_access("read"), model)
        employee = self.env["hr.employee"].create({"name": "Somebody"})
        with self.assertRaises(AccessError):
            employee.with_user(self.controller).read(["wage"])

    def test_only_corrections_of_meal_credits(self):
        vals = {"partner_id": self.partner.id, "credits": 1, "balance_after": 1}
        Transaction = self.env["his.meal.transaction"].with_context(his_meal_ledger=LEDGER)
        meal, fix = Transaction.create([{**vals, "type": "consume"}, {**vals, "type": "adjust"}])
        self.assertEqual(self._as("his.meal.transaction").search([("id", "in", (meal | fix).ids)]), fix)

    def test_nothing_is_said_to_the_supplier(self):
        bill = self.env["account.move"].create({"move_type": "in_invoice", "partner_id": self.partner.id})
        mine = bill.with_user(self.controller)
        with self.assertRaises(AccessError):
            mine.message_post(body="Hello", partner_ids=self.partner.ids)
        with self.assertRaises(AccessError):
            mine.activity_schedule("mail.mail_activity_data_todo", user_id=self.controller.id)

    def test_the_reason_of_an_absence_stays_private(self):
        field = self.env["his.standin"]._fields["note"]
        self.assertFalse(self._as("his.standin")._has_field_access(field, "read"))

    def test_incompatible_roles_are_listed(self):
        groups = "his_meal_management.group_meal_officer,point_of_sale.group_pos_user"
        with before_the_pairs():
            both = new_test_user(self.env, login="both", groups=f"base.group_user,{groups}")
        action = self.env.ref("his_control.action_overlap").with_user(self.controller).run()
        rows = self._as("his.control.overlap").search(action["domain"])
        row = rows.filtered(lambda r: r.user_id == both)
        self.assertEqual(len(row), 1)
        self.assertIn("meal credits", row.reason)
        with self.assertRaises(AccessError):
            self.env["his.control.overlap"].with_user(both).action_his_open()

    def test_the_role_is_held_alone(self):
        role = self.env.ref("his_control.role_controller")
        self.assertEqual(role.group_ids, self.env.ref(ROLE))
        others = [second for first, second, _why in SEPARATION_DES_TACHES if first == ROLE]
        self.assertGreater(len(others), 20)
        for xmlid in others:
            group = self.env.ref(xmlid, raise_if_not_found=False)
            if not group:  # only a module that is not installed explains it: a typo would switch the pair off
                module = self.env["ir.module.module"].search([("name", "=", xmlid.split(".")[0])])
                self.assertNotEqual(module.state, "installed", xmlid)
                continue
            with self.subTest(xmlid), self.assertRaisesRegex(ValidationError, "incompatible"), self.cr.savepoint():
                self.controller.group_ids |= group
