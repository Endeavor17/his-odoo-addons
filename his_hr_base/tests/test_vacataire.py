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
