from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestVacataire(TransactionCase):
    def _employee(self, xmlid):
        return self.env["hr.employee"].create(
            {"name": f"Employe {xmlid}", "contract_type_id": self.env.ref(f"his_hr_base.{xmlid}").id}
        )

    def test_vacataire_version_sets_flag(self):
        self.assertTrue(self._employee("contract_type_dz_vacataire").his_is_vacataire)

    def test_staff_member_is_not_vacataire(self):
        self.assertFalse(self._employee("contract_type_dz_cdi").his_is_vacataire)

    def test_flag_follows_the_contract_type(self):
        employee = self._employee("contract_type_dz_cdi")
        employee.current_version_id.contract_type_id = self.env.ref("his_hr_base.contract_type_dz_vacataire")
        self.assertTrue(employee.his_is_vacataire)
        self.assertEqual(employee.search([("his_is_vacataire", "=", True), ("id", "=", employee.id)]), employee)

    def test_new_version_today_counts_future_one_waits(self):
        from datetime import timedelta

        from odoo import fields

        vacataire = self.env.ref("his_hr_base.contract_type_dz_vacataire")
        today = fields.Date.today()
        later = self._employee("contract_type_dz_cdi")
        later.create_version({"date_version": today + timedelta(days=30), "contract_type_id": vacataire.id})
        self.assertFalse(later.his_is_vacataire, "a version that starts later does not count yet")
        now = self._employee("contract_type_dz_cdi")
        # the core returns the existing version for a date that already has one: start it earlier
        now.current_version_id.date_version = today - timedelta(days=60)
        now.create_version({"date_version": today, "contract_type_id": vacataire.id})
        self.assertTrue(now.his_is_vacataire)
