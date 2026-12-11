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

    def test_vacataire_moved_to_staff_contract_is_back_on(self):
        from datetime import timedelta

        from odoo import fields

        employee = self._employee("contract_type_dz_vacataire")
        employee.current_version_id.date_version = fields.Date.today() - timedelta(days=60)
        cdi = self.env.ref("his_hr_base.contract_type_dz_cdi")
        new = employee.create_version({"date_version": fields.Date.today(), "contract_type_id": cdi.id})
        self.assertTrue(new.his_on_pay_sheet)
        self.assertTrue(new.his_time_tracked)
        in_place = self._employee("contract_type_dz_vacataire").current_version_id
        in_place.contract_type_id = cdi
        self.assertTrue(in_place.his_on_pay_sheet and in_place.his_time_tracked)

    def test_type_given_as_record(self):
        version = self._employee("contract_type_dz_cdd").current_version_id
        version.write({"contract_type_id": self.env.ref("his_hr_base.contract_type_dz_vacataire")})
        self.assertFalse(version.his_on_pay_sheet)

    def test_install_hook_switches_existing_vacataires_off(self):
        from odoo.addons.his_hr_academic.hooks import post_init_hook

        version = self._employee("contract_type_dz_vacataire").current_version_id
        version.write({"his_on_pay_sheet": True, "his_time_tracked": True})  # as before the module
        staff = self._employee("contract_type_dz_cdi").current_version_id
        post_init_hook(self.env)
        self.assertFalse(version.his_on_pay_sheet or version.his_time_tracked)
        self.assertTrue(staff.his_on_pay_sheet and staff.his_time_tracked)

    def test_hiring_still_works_if_the_type_was_deleted(self):
        self.env.ref("his_hr_base.contract_type_dz_vacataire").unlink()
        employee = self.env["hr.employee"].create(
            {"name": "After deletion", "contract_type_id": self.env.ref("his_hr_base.contract_type_dz_cdi").id}
        )
        employee.current_version_id.contract_type_id = self.env.ref("his_hr_base.contract_type_dz_cdd")
        self.assertTrue(employee.current_version_id.his_on_pay_sheet)
        from odoo.addons.his_hr_academic.hooks import post_init_hook

        post_init_hook(self.env)
