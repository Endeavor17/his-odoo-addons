from odoo.tests import tagged

from .common import HisAcadCase


@tagged("post_install", "-at_install")
class TestVacataireVersion(HisAcadCase):
    def _employee(self, xmlid):
        return self.env["hr.employee"].create(
            {"name": f"Version {xmlid}", "contract_type_id": self.env.ref(f"his_hr_base.{xmlid}").id}
        )

    def test_vacataire_version_off_pay_and_time(self):
        version = self._employee("contract_type_dz_vacataire").current_version_id
        self.assertFalse(version.his_on_pay_sheet)
        self.assertFalse(version.his_time_tracked)

    def test_staff_version_untouched(self):
        version = self._employee("contract_type_dz_cdi").current_version_id
        self.assertTrue(version.his_on_pay_sheet)
        self.assertTrue(version.his_time_tracked)

    def test_type_changed_to_vacataire_later(self):
        version = self._employee("contract_type_dz_cdd").current_version_id
        version.contract_type_id = self.env.ref("his_hr_base.contract_type_dz_vacataire")
        self.assertFalse(version.his_on_pay_sheet)
        self.assertFalse(version.his_time_tracked)
