# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Le magasinier approuve ses propres demandes courantes ; l'acheteur est prevenu (2026-12-24)."""

from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, new_test_user, tagged

from .common import HisPurchaseCase


@tagged("post_install", "-at_install")
class TestDirectRequest(HisPurchaseCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.keeper = new_test_user(
            cls.env,
            login="his_keeper",
            name="Omar Keeper",
            groups="stock.group_stock_user,his_purchase.group_direct_request",
            email="keeper@example.com",
        )
        cls.keeper_emp = cls.env["hr.employee"].create(
            {"name": "Omar Keeper", "user_id": cls.keeper.id, "department_id": cls.restaurant.id}
        )
        Category = cls.env["product.category"]
        parent = Category.create({"name": "Counters", "his_direct_request": True})
        cls.tomatoes.categ_id = Category.create({"name": "Vegetables", "parent_id": parent.id})
        cls.toner.categ_id = Category.create({"name": "IT"})

    def _direct(self, product=None, price=100, **vals):
        line = {"product_id": (product or self.tomatoes).id, "product_qty": 5, "estimated_price_unit": price}
        vals.setdefault("his_supplier_id", self.supplier_a.id)
        return self._request(user=self.keeper, employee=self.keeper_emp, lines=[line], **vals)

    def test_approved_on_submit_and_officer_told(self):
        request = self._direct()
        self.assertEqual(request.his_direct_state, "yes")
        request.action_submit()
        self.assertEqual((request.state, request.approved_by_id), ("approved", self.keeper))
        self.assertTrue(request.his_direct)
        self.assertEqual(request.user_id, self.officer)
        note = request.message_ids.filtered(lambda m: "Supplier A" in (m.body or "") and "Tomatoes" in m.body)
        self.assertEqual(len(note), 1)
        self.assertIn(self.officer.partner_id, note.partner_ids)
        # L'acheteur fait la commande, chez le fournisseur propose.
        action = request.with_user(self.officer).action_open_source()
        with Form(self.env[action["res_model"]].with_user(self.officer).with_context(action["context"])) as wizard:
            self.assertEqual(wizard.partner_id, self.supplier_a)
        with self.assertRaises(AccessError):
            request.with_user(self.keeper).action_open_source()

    def test_anything_else_goes_to_the_officer(self):
        cases = {
            "other family": {"product": self.toner},
            "no price": {"price": 0},
            "no supplier": {"his_supplier_id": False},
            "service": {"his_purchase_category": "services"},
            "investment": {"his_purchase_category": "fixed_assets"},
        }
        for label, vals in cases.items():
            with self.subTest(label):
                request = self._direct(**vals)
                self.assertEqual(request.his_direct_state, "no")
                request.action_submit()
                self.assertEqual(request.state, "submitted")
                self.assertFalse(request.his_direct)
                with self.assertRaises(AccessError):
                    request.action_approve()

    def test_mixed_lines_go_to_the_officer(self):
        lines = [
            {"product_id": p.id, "product_qty": 1, "estimated_price_unit": 10} for p in (self.tomatoes, self.toner)
        ]
        request = self._request(
            user=self.keeper, employee=self.keeper_emp, lines=lines, his_supplier_id=self.supplier_a.id
        )
        request.action_submit()
        self.assertEqual(request.state, "submitted")

    def test_not_for_somebody_else(self):
        """Un autre demandeur n'a pas ce droit, et le magasinier n'approuve pas pour lui."""
        line = {"product_id": self.tomatoes.id, "product_qty": 5, "estimated_price_unit": 100}
        request = self._request(lines=[line], his_supplier_id=self.supplier_a.id)
        self.assertFalse(request.his_direct_state)
        request.action_submit()
        self.assertEqual(request.state, "submitted")
        with self.assertRaises(AccessError):
            request.with_user(self.keeper).action_approve()

    def test_flag_is_not_writable(self):
        request = self._direct()
        for vals in ({"his_direct": True}, {"state": "approved"}):
            with self.assertRaises(AccessError):
                request.write(vals)

    def test_line_not_moved_into_an_approved_request(self):
        approved, draft = self._direct(), self._direct(product=self.toner)
        approved.action_submit()
        with self.assertRaises(UserError):
            draft.line_ids.write({"request_id": approved.id})

    def test_not_after_submission(self):
        """Chez l'acheteur, meme completee par lui, la demande attend sa decision."""
        request = self._direct(price=0)
        request.action_submit()
        request.line_ids.with_user(self.officer).estimated_price_unit = 100
        self.assertEqual(request.his_direct_state, "yes")
        with self.assertRaises(AccessError):
            request.action_approve()

    def test_flag_cleared_when_the_approval_falls(self):
        investment, cancelled = self._direct(), self._direct()
        (investment | cancelled).action_submit()
        investment.with_user(self.officer).his_purchase_type = "investment"
        self.assertEqual((investment.state, investment.his_direct), ("submitted", False))
        cancelled.with_user(self.officer).action_cancel()
        cancelled.action_draft()
        self.assertFalse(cancelled.his_direct)

    def test_storekeeper_does_not_open_a_family(self):
        """Meme avec le role Catalogue ; l'acheteur, lui, le peut."""
        self.keeper.sudo().group_ids |= self.env.ref("his_purchase.group_catalogue")
        it, direct = self.toner.categ_id, self.tomatoes.categ_id
        for vals in ({"his_direct_request": True}, {"parent_id": direct.id}):
            with self.assertRaises(AccessError), self.cr.savepoint():
                it.with_user(self.keeper).write(vals)
        with self.assertRaises(AccessError), self.cr.savepoint():
            it.with_user(self.keeper).create({"name": "Laptops", "his_direct_request": True})
        direct.with_user(self.keeper).name = "Fresh vegetables"
        self.manager.group_ids |= self.env.ref("product.group_product_manager")
        it.with_user(self.manager).his_direct_request = True

    def test_form(self):
        with Form(self.env["his.purchase.request"].with_user(self.keeper)) as form:
            form.his_purchase_category = "stock"
            form.justification = "Weekly vegetables"
            form.date_required = "2099-01-01"
            self.assertEqual(form.his_direct_state, "no")
            form.his_supplier_id = self.supplier_a
            with form.line_ids.new() as line:
                line.product_id = self.tomatoes
                line.estimated_price_unit = 100
            self.assertEqual(form.his_direct_state, "yes")
