from odoo.exceptions import UserError

from .common import HisHiringCase


class TestAssetHandover(HisHiringCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        product = cls.env["product.product"].create({"name": "Laptop", "is_storable": True, "tracking": "serial"})
        cls.lot = cls.env["stock.lot"].create({"name": "SN-HIRE-1", "product_id": product.id})

    def _lines(self, hiring, *vals):
        emp = hiring.sudo().employee_id
        return self.env["his.hr.asset.line"].create([dict(v, hiring_id=hiring.id, employee_id=emp.id) for v in vals])

    def test_hand_over_sets_lot_holder_and_requests_ack(self):
        hiring = self._sign(self._hiring())
        emp = hiring.sudo().employee_id
        lines = self._lines(hiring, {"lot_id": self.lot.id}, {"name": "Office keys"})
        self.assertEqual(lines[0].name, self.lot.product_id.name)
        hiring.with_user(self.admin_user).action_hand_over()
        self.assertEqual(self.lot.sudo().his_holder_employee_id, emp)
        self.assertTrue(all(lines.mapped("handed_on")))
        ack = hiring.sudo().handover_ack_id
        self.assertEqual(ack.employee_id, emp)
        self.assertEqual(lines.ack_id, ack)

    def test_it_can_hand_over(self):
        hiring = self._sign(self._hiring())
        hiring.with_user(self.it_user).write(
            {"asset_line_ids": [(0, 0, {"name": "Phone", "employee_id": hiring.sudo().employee_id.id})]}
        )
        hiring.with_user(self.it_user).action_hand_over()
        self.assertTrue(hiring.sudo().handover_ack_id)

    def test_it_cannot_change_the_terms(self):
        hiring = self._sign(self._hiring())
        with self.assertRaises(Exception):
            hiring.with_user(self.it_user).write({"start_date": self.today})

    def test_lot_held_by_other_is_refused(self):
        self.lot.sudo().his_holder_employee_id = self.employee
        hiring = self._sign(self._hiring())
        self._lines(hiring, {"lot_id": self.lot.id})
        with self.assertRaises(UserError):
            hiring.with_user(self.admin_user).action_hand_over()
        self.assertEqual(self.lot.sudo().his_holder_employee_id, self.employee)

    def test_hand_over_needs_a_signed_hiring(self):
        hiring = self._hiring()
        with self.assertRaises(UserError):
            hiring.with_user(self.admin_user).action_hand_over()

    def test_ack_closes_hiring(self):
        hiring = self._sign(self._hiring())
        self._lines(hiring, {"name": "Office keys"})
        hiring.with_user(self.admin_user).action_hand_over()
        hiring.sudo().handover_ack_id._his_sign(hiring.name, "10.0.0.9")
        self.assertEqual(hiring.state, "done")

    def _departure(self, emp):
        dep = self.env["his.hr.departure"].create(
            {"employee_id": emp.id, "reason": "other", "effective_date": self.today}
        )
        dep.with_user(self.admin_user).action_register()
        return dep

    def test_departure_lists_lot_once_and_free_items(self):
        hiring = self._sign(self._hiring())
        self._lines(hiring, {"lot_id": self.lot.id}, {"name": "Office keys"})
        hiring.with_user(self.admin_user).action_hand_over()
        dep = self._departure(hiring.sudo().employee_id)
        assets = dep.sudo().line_ids.filtered(lambda line: line.kind == "asset")
        self.assertEqual(len(assets), 2)
        self.assertEqual(len(assets.filtered("lot_id")), 1)

    def test_returning_free_item_dates_it(self):
        hiring = self._sign(self._hiring())
        keys, laptop = self._lines(hiring, {"name": "Office keys"}, {"lot_id": self.lot.id})
        hiring.with_user(self.admin_user).action_hand_over()
        dep = self._departure(hiring.sudo().employee_id)
        dep.sudo().line_ids.filtered(lambda line: line.kind == "asset").write({"done": True})
        self.assertEqual(keys.returned_on, self.today)
        dep.with_user(self.admin_user).action_validate_clearance()
        self.assertEqual(laptop.returned_on, self.today)
        self.assertFalse(self.lot.sudo().his_holder_employee_id)

    def test_attendance_form_has_no_asset_page(self):
        # web_read lit les lignes du One2many sans repli : le pointage n'a pas acces au materiel
        views = self.env["his.hr.hiring"].with_user(self.attendance_user).get_views([(False, "form")])
        self.assertNotIn("asset_line_ids", views["views"]["form"]["arch"])
        hiring = self._sign(self._hiring())
        self._lines(hiring, {"name": "Office keys"})
        fields_spec = {f: {} for f in ("name", "state", "start_date")}
        self.assertTrue(hiring.with_user(self.attendance_user).web_read(fields_spec))

    def test_departure_skips_items_never_handed_over(self):
        hiring = self._sign(self._hiring())
        self._lines(hiring, {"name": "Office keys"})
        hiring.with_user(self.admin_user).action_hand_over()
        self._lines(hiring, {"name": "Parking card (never handed over)"})
        dep = self._departure(hiring.sudo().employee_id)
        names = dep.sudo().line_ids.filtered(lambda line: line.kind == "asset").mapped("name")
        self.assertEqual(names, ["Office keys"])
