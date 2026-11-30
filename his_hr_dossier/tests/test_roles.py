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

    def test_head_holds_training(self):
        self.assertTrue(self.head_user.has_group("his_hr_dossier.group_hr_training"))

    def test_attendance_officer_is_not_hr(self):
        # le pointage ne voit que l'horaire et les dates de visite (spec 6.2)
        self.assertFalse(self.attendance_user.has_group("hr.group_hr_user"))

    def test_role_holder_fallback_training(self):
        company = self.env.company
        company.his_hr_training_user_id = False
        # la Responsable RH est aussi membre du groupe Formation : le premier cree gagne
        self.assertEqual(company._his_hr_user("training"), self.head_user)
        self.assertEqual(company._his_hr_user("attendance"), self.attendance_user)

    def test_role_holder_fallback_director(self):
        self.assertEqual(self.env.company._his_hr_user("director"), self.director_user)
        # la direction ne voit que les exceptions : pas un groupe RH
        self.assertFalse(self.director_user.has_group("hr.group_hr_user"))

    def test_lang_env_follows_user(self):
        self.env["res.lang"]._activate_lang("fr_FR")
        self.it_user.lang = "fr_FR"
        self.assertEqual(self.it_user._his_lang_env().lang, "fr_FR")
