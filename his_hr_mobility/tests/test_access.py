from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisMobilityCase


@tagged("post_install", "-at_install")
class TestAccess(HisMobilityCase):
    def test_pos_cashier_still_loads_employees(self):
        """La lecon pos_hr : un champ ajoute a hr.employee (ou au contact, ou au
        poste) sans groups= casse la caisse des caissiers sans droits RH."""
        public = self.env["hr.employee.public"]._fields
        for model in ("hr.employee", "res.partner", "hr.job"):
            for name, field in self.env[model]._fields.items():
                if field._module == "his_hr_mobility" and field.store:
                    self.assertTrue(field.groups or name in public, "%s.%s has no groups=" % (model, name))
        cashier = self.env["res.users"].create(
            {
                "name": "Caissier (test)",
                "login": "cashier.mobility@his.test",
                "group_ids": [
                    (6, 0, [self.env.ref("point_of_sale.group_pos_user").id, self.env.ref("base.group_user").id])
                ],
            }
        )
        self.env["hr.employee"].with_user(cashier).search_read([], ["name", "user_id"], limit=5)
        self.env["hr.job"].with_user(cashier).search_read([], ["name"], limit=5)
        with self.assertRaises(AccessError):
            self.env["his.hr.mobility.request"].with_user(cashier).search([])
