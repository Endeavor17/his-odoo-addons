from .common import HisHrCase


class TestRoles(HisHrCase):
    def test_head_holds_every_hr_group(self):
        for xmlid in ("group_hr_admin", "group_hr_talent", "group_hr_payroll"):
            self.assertTrue(self.head_user.has_group(f"his_hr_dossier.{xmlid}"))

    def test_admin_reads_contract_dates(self):
        # trial_date_end est groups=hr.group_hr_manager dans le coeur
        self.assertTrue(self.admin_user.has_group("hr.group_hr_manager"))

    def test_team_manager_is_not_hr(self):
        self.assertFalse(self.manager_user.has_group("hr.group_hr_user"))

    def test_role_holder_fallback(self):
        company = self.env.company
        company.his_hr_head_user_id = False
        # seul membre du groupe hors administrateurs livres par Odoo
        self.assertEqual(company._his_hr_user("head"), self.head_user)

    def test_role_holder_configured_wins(self):
        self.assertEqual(self.env.company._his_hr_user("payroll"), self.payroll_user)
