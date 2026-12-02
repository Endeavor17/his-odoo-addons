from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisQvpCase


@tagged("post_install", "-at_install")
class TestAccess(HisQvpCase):
    def test_pos_cashier_still_loads_employees(self):
        """La lecon pos_hr : un champ ajoute a hr.employee (ou au contact) sans
        groups= casse la caisse des caissiers sans droits RH."""
        public = self.env["hr.employee.public"]._fields
        for model in ("hr.employee", "res.partner", "his.hr.hiring"):
            for name, field in self.env[model]._fields.items():
                if field._module == "his_hr_qvp":
                    self.assertTrue(field.groups or name in public, "%s.%s has no groups=" % (model, name))
        cashier = self.env["res.users"].create(
            {
                "name": "Caissier (test)",
                "login": "cashier.qvp@his.test",
                "group_ids": [
                    (6, 0, [self.env.ref("point_of_sale.group_pos_user").id, self.env.ref("base.group_user").id])
                ],
            }
        )
        self.env["hr.employee"].with_user(cashier).search_read([], ["name", "user_id"], limit=5)
        for model in ("his.hr.qvp.answer", "his.hr.qvp.rating", "his.hr.retention.case", "his.hr.turnover.report"):
            with self.assertRaises(AccessError):
                self.env[model].with_user(cashier).search([])

    def test_employee_answers_through_token_only(self):
        """Le salarie repond par son lien ; il ne lit pas son resultat dans le back-office."""
        campaign = self._campaign(self.employee)
        answer = self._answer_of(campaign, self.employee)
        with self.assertRaises(AccessError):
            self.env["his.hr.qvp.answer"].with_user(self.employee_user).browse(answer.id).read(["score"])
        inp = answer.sudo().user_input_id
        self.assertIn(inp.access_token, inp.get_start_url())
