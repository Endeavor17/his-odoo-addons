# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged

from .common import HisPurchaseCase


@tagged("post_install", "-at_install")
class TestRequestCategory(HisPurchaseCase):
    def test_submit_requires_category(self):
        request = self._request(his_purchase_category=False)
        with self.assertRaisesRegex(ValidationError, "Purchase Category"):
            request.with_user(self.requester).action_submit()

    def test_fixed_assets_routes_to_director(self):
        request = self._request(his_purchase_category="fixed_assets")
        self.assertEqual(request.his_purchase_type, "investment")
        request.with_user(self.requester).action_submit()
        self.assertEqual(request.approver_id, self.director)

    def test_stock_and_services_are_usual(self):
        for category in ("stock", "services"):
            self.assertEqual(self._request(his_purchase_category=category).his_purchase_type, "usual")

    def test_buyer_can_correct_category_before_approval(self):
        request = self._request(his_purchase_category="stock")
        request.with_user(self.requester).action_submit()
        request.with_user(self.officer).his_purchase_category = "fixed_assets"
        self.assertEqual(request.his_purchase_type, "investment")

    def test_category_locked_after_director_approval(self):
        request = self._approved_request("investment", his_purchase_category="fixed_assets")
        with self.assertRaises(UserError):
            request.with_user(self.officer).his_purchase_category = "stock"

    def test_buyer_cannot_make_fixed_assets_usual(self):
        request = self._request(his_purchase_category="fixed_assets")
        request.action_submit()
        with self.assertRaisesRegex(UserError, "only the executive director"):
            request.with_user(self.officer).his_purchase_type = "usual"
        self.assertEqual(request.his_purchase_type, "investment")

    def test_type_investment_moves_category_to_fixed_assets(self):
        request = self._request()
        request.action_submit()
        request.with_user(self.officer).his_purchase_type = "investment"
        self.assertEqual(request.his_purchase_category, "fixed_assets")

    def test_request_without_category_still_saves_after_draft(self):
        request = self._approved_request("usual")
        request.sudo().his_purchase_category = False  # created before the category existed
        form = Form(request.with_user(self.officer))
        form.save()  # every form button saves first: an empty required field would block them all
        self.assertFalse(request.his_purchase_category)
